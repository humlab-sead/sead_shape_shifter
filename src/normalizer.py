"""
Normalize data from various data sources into structured tables
and write them as CSVs or sheets in a single Excel file.

"""

from pathlib import Path
from typing import Any, Self

import pandas as pd
from loguru import logger

from src.business_keys import find_missing_key_values, is_missing_key_value, is_provider_bound, normalize_missing_key_values
from src.dispatch import Dispatcher, Dispatchers
from src.exceptions import MissingBusinessKeyError
from src.extract import SubsetService
from src.loaded_text import trim_loaded_text
from src.loaders import DataLoader
from src.loaders.base_loader import DataLoaders, LoaderType
from src.loaders.duckdb_loader import DuckDbWorkspace
from src.model import DataSourceConfig, ShapeShiftProject, TableConfig
from src.output_expectations import OutputExpectationEvaluation
from src.path_resolution import resolve_managed_file_path
from src.process_state import ProcessState
from src.reconciliation.mapping_manager import MappingManager
from src.reconciliation.mapping_model import Link, LinkSource, MappingCatalog, encode_local_key
from src.table_store import TableStore
from src.transforms.branch import process_merged_branch
from src.transforms.drop import drop_duplicate_rows, drop_empty_rows
from src.transforms.extra_columns import ExtraColumnEvaluator
from src.transforms.filter import apply_filters
from src.transforms.link import ForeignKeyLinker, LinkPass
from src.transforms.translate import translate
from src.transforms.unnest import UnnestSkippedError, unnest
from src.transforms.utility import add_system_id

INTERNAL_DATA_SOURCE = "@internal"


class LoaderInstanceSet:
    """Simple cache for DataLoader instances keyed by data source or table type."""

    def __init__(self, table_store: TableStore, duckdb_workspace: DuckDbWorkspace, project: ShapeShiftProject) -> None:
        self._cache: dict[str, DataLoader] = {}
        self.table_store: TableStore = table_store
        self.duckdb_workspace: DuckDbWorkspace = duckdb_workspace
        self.project: ShapeShiftProject = project

    def close_all(self) -> None:
        for loader in self._cache.values():
            loader.close()
        self._cache.clear()

    def resolve_loader(self, table_cfg: TableConfig) -> DataLoader | None:
        context = {"workspace": self.duckdb_workspace, "table_store": self.table_store}

        if table_cfg.data_source:
            cache_key = f"ds:{table_cfg.data_source}"
            if cache_key not in self._cache:
                if table_cfg.data_source == INTERNAL_DATA_SOURCE:
                    self._cache[cache_key] = DataLoaders.get(key="duckdb").create(data_source=None, **context)
                else:
                    data_source: DataSourceConfig = self.project.get_data_source(table_cfg.data_source)
                    self._cache[cache_key] = DataLoaders.get(key=data_source.driver).create(data_source=data_source, **context)
            return self._cache[cache_key]

        if table_cfg.type and table_cfg.type in DataLoaders.items:
            cache_key = f"type:{table_cfg.type}"
            if cache_key not in self._cache:
                self._cache[cache_key] = DataLoaders.get(key=table_cfg.type).create(data_source=None, **context)
            return self._cache[cache_key]

        return None

    def apply_local_file_options(self, table_cfg: TableConfig, loader: DataLoader) -> None:
        """Resolve `location: local` file paths relative to the project file directory."""
        if loader.loader_type() != LoaderType.FILE:
            return

        project_filename: str | None = self.project.filename
        if not project_filename:
            return

        options: dict[str, Any] = dict(table_cfg.options or {})
        filename: str | None = options.get("filename")
        location: str | None = options.get("location")

        if location != "local" or not isinstance(filename, str) or not filename.strip():
            return

        file_path = Path(filename)
        if file_path.is_absolute():
            return

        project_dir = Path(project_filename).resolve().parent
        options["filename"] = str(resolve_managed_file_path(filename, location="local", local_root=project_dir))
        table_cfg.entity_cfg["options"] = options


class ShapeShifter:
    def __init__(
        self,
        project: ShapeShiftProject | str,
        default_entity: str | None = None,
        table_store: TableStore | None = None,
        target_entities: set[str] | None = None,
        enforce_business_keys: bool = True,
    ) -> None:
        """Creates a normalizer for one project.

        Args:
            enforce_business_keys: When True, a missing business key value in a provider-bound
                project raises ``MissingBusinessKeyError``. When False, the finding is only
                logged as a warning, so validation and preview can show every row and report
                the finding themselves.
        """
        if not project or not isinstance(project, (ShapeShiftProject, str)):
            raise ValueError("A valid configuration must be provided")

        self.default_entity: str | None = default_entity
        self.enforce_business_keys: bool = enforce_business_keys

        self.table_store: TableStore = table_store if isinstance(table_store, TableStore) else TableStore(table_store or {})
        self.duckdb_workspace: DuckDbWorkspace = DuckDbWorkspace(database=":memory:")

        self.table_store.add_on_set_hook(self.duckdb_workspace.register_entity, replay=True)
        self.table_store.add_on_delete_hook(self.duckdb_workspace.unregister_entity)

        self.project: ShapeShiftProject = ShapeShiftProject.from_source(project)
        self.state: ProcessState = ProcessState(project=self.project, table_store=self.table_store, target_entities=target_entities)
        self.linker: ForeignKeyLinker = ForeignKeyLinker(table_store=self.table_store, project=self.project)
        self.extra_col_evaluator: ExtraColumnEvaluator = ExtraColumnEvaluator()
        self.unresolved_extra_columns: dict[str, dict[str, dict[str, Any]]] = {}
        self.incomplete_entities: dict[str, str] = {}
        self.output_expectation_evaluation: OutputExpectationEvaluation | None = None
        self.mapping_manager: MappingManager = MappingManager()
        self.mapping_catalog: MappingCatalog | None = None

        self.loaders: LoaderInstanceSet = LoaderInstanceSet(
            table_store=self.table_store, duckdb_workspace=self.duckdb_workspace, project=self.project
        )

    async def resolve_source(self, table_cfg: TableConfig) -> pd.DataFrame:
        """Resolve the source DataFrame for the given entity based on its configuration."""
        logger.trace(f"Resolving source for entity '{table_cfg.entity_name}'")
        loader: DataLoader | None = self.loaders.resolve_loader(table_cfg=table_cfg)
        if loader:
            self.loaders.apply_local_file_options(table_cfg, loader)
            loader.require_allowed_files(table_cfg, self.project.file_roots)
            logger.trace(f"{table_cfg.entity_name}[source]: Loading data using loader '{loader.__class__.__name__}'...")
            data = await loader.load(entity_name=table_cfg.entity_name, table_cfg=table_cfg)
            if table_cfg.trim_strings:
                data = trim_loaded_text(data, entity_name=table_cfg.entity_name)
            return data

        source_table: str | None = table_cfg.source or self.default_entity
        if source_table and source_table in self.table_store:
            logger.trace(f"{table_cfg.entity_name}[source]: Using source table '{source_table}' from table_store...")
            return self.table_store[source_table]

        raise ValueError(f"Unable to resolve source for entity '{table_cfg.entity_name}'")

    async def get_subset(self, subset_service: SubsetService, entity: str, table_cfg: TableConfig) -> pd.DataFrame:
        dfs: list[pd.DataFrame] = []

        for sub_table_cfg in table_cfg.get_sub_table_configs():
            # logger.debug(f"{entity}[normalizing]: Processing sub-table '{sub_table_cfg.entity_name}'...")
            sub_source: pd.DataFrame = await self.resolve_source(table_cfg=sub_table_cfg)
            sub_data: pd.DataFrame = subset_service.get_subset(
                source=sub_source,
                table_cfg=sub_table_cfg,
                drop_empty=False,
                raise_if_missing=False,
            )
            # Apply column renaming for append items (align_by_position or column_mapping)
            # Pass parent's columns for align_by_position
            sub_data = sub_table_cfg.apply_column_renaming(sub_data, parent_columns=table_cfg.columns)

            # Special processing for merged entity branches
            if table_cfg.type == "merged":
                sub_data = process_merged_branch(entity, table_cfg, sub_table_cfg, sub_data)

            dfs.append(sub_data)

        # Concatenate all dataframes while excluding all-NA columns from dtype inference.
        # The dropped columns are restored afterward to preserve the expected schema.
        non_empty_dfs: list[pd.DataFrame] = [df for df in dfs if not df.empty]
        if not non_empty_dfs:
            logger.warning(f"{entity}[normalizing]: All sub-tables are empty after processing.")

        concat_columns: list[str] = list(dict.fromkeys(col for df in non_empty_dfs for col in df.columns))
        sanitized_dfs: list[pd.DataFrame] = [df.dropna(axis=1, how="all") for df in non_empty_dfs]

        data: pd.DataFrame = (
            pd.concat(sanitized_dfs, ignore_index=True).reindex(columns=concat_columns)
            if non_empty_dfs
            else pd.DataFrame(columns=table_cfg.keys_columns_and_fks) if len(dfs) == 0 else dfs[0]
        )
        return data

    async def normalize(self, continue_on_error: bool = False) -> Self:
        """Extract all configured entities and store them.

        Args:
            continue_on_error: When True, an entity that fails to process is recorded in
                ``incomplete_entities`` and skipped instead of aborting the whole run.
                Dependent entities are marked incomplete by the dependency check below.
                When False (default), the first entity failure stops normalization.
        """
        subset_service: SubsetService = SubsetService()
        self.mapping_catalog = self.mapping_manager.load(self.project.filename)

        try:
            while self.state.unprocessed_entities:
                entity: str | None = self.state.get_next_entity_to_process()

                if entity is None:
                    blocked_entities: dict[str, str] = {}
                    for blocked_entity in self.state.unprocessed_entities:
                        failed_dependencies = self.state.get_unmet_dependencies(blocked_entity) & self.incomplete_entities.keys()
                        if failed_dependencies:
                            dependency = sorted(failed_dependencies)[0]
                            blocked_entities[blocked_entity] = (
                                f"Skipped because prerequisite entity '{dependency}' is incomplete: {self.incomplete_entities[dependency]}"
                            )
                    if blocked_entities:
                        for blocked_entity, reason in blocked_entities.items():
                            self.incomplete_entities[blocked_entity] = reason
                            self.state.mark_incomplete(blocked_entity)
                        continue

                    self.state.log_unmet_dependencies()
                    raise ValueError(f"Circular or unresolved dependencies detected: {self.state.unprocessed_entities}")

                try:
                    await self._process_entity(entity, subset_service)
                except Exception as e:  # pylint: disable=broad-exception-caught
                    self.incomplete_entities[entity] = str(e)
                    self.table_store.pop(entity, None)
                    if not continue_on_error:
                        raise
                    logger.error(f"Entity '{entity}' failed and was skipped: {e}")
                    self.state.mark_incomplete(entity)

            self._link_deferred_foreign_keys()
        finally:
            self.duckdb_workspace.close()
            self.loaders.close_all()
        return self

    async def _process_entity(self, entity: str, subset_service: SubsetService) -> None:
        """Extract, transform, and store a single entity through the full pipeline."""
        table_cfg: TableConfig = self.project.get_table(entity)

        if not all(isinstance(col, str) for col in table_cfg.columns):
            raise ValueError(f"Invalid columns configuration for entity '{entity}': all columns must be strings")

        # Process all configured tables (base + append items)
        data: pd.DataFrame = await self.get_subset(subset_service, entity, table_cfg)

        deferred_extra_columns: dict[str, Any] = {}

        # Evaluate extra_columns immediately after loading (before FK linking)
        # This ensures columns added via extra_columns (including key columns) are available for FK validation
        if table_cfg.extra_columns:
            data, deferred_extra_columns = self.extra_col_evaluator.evaluate_extra_columns(
                df=data,
                extra_columns=table_cfg.extra_columns,
                entity_name=entity,
                defer_missing=True,  # Defer columns until their input columns are available.
            )
            if deferred_extra_columns:
                logger.trace(f"{entity}[extra_columns]: Deferred {len(deferred_extra_columns)} columns until their inputs are available")

        if table_cfg.filters:
            data = apply_filters(name=entity, df=data, cfg=table_cfg, data_store=self.table_store, stage="extract")

        delay_drop_duplicates: bool = table_cfg.is_drop_duplicate_dependent_on_unnesting()
        # Apply post-concatenation deduplication if append_mode is "distinct"
        # if table_cfg.has_append and table_cfg.append_mode == "distinct" and not delay_drop_duplicates:
        if table_cfg.drop_duplicates and not delay_drop_duplicates:
            data = self.drop_duplicates(entity, table_cfg, data)
            # logger.info(f"{entity}[append]: Applied UNION DISTINCT, rows after dedup: {len(data)}")

        self.table_store[entity] = data

        self._link_entity(entity_name=entity, link_pass="initial")

        # Re-evaluate deferred extra_columns after FK linking (in case they reference FK-added columns)
        deferred_extra_columns = self._evaluate_deferred_extra_columns(entity, deferred_extra_columns)

        if table_cfg.filters:
            self.table_store[entity] = apply_filters(
                name=entity,
                df=self.table_store[entity],
                cfg=table_cfg,
                data_store=self.table_store,
                stage="after_link",
            )

        drop_empty_rows_applied: bool = False
        if table_cfg.unnest:
            try:
                self.unnest_entity(entity=entity)
            except UnnestSkippedError:
                self.table_store.pop(entity, None)
                self.state.mark_incomplete(entity)
                return
            deferred_extra_columns = self._evaluate_deferred_extra_columns(entity, deferred_extra_columns)
            drop_empty_rows_applied = self._drop_empty_rows_if_ready(entity, table_cfg)
            self._link_entity(entity_name=entity, link_pass="after_unnest")
            # Re-evaluate formulas that depend on columns added by foreign-key linking.
            deferred_extra_columns = self._evaluate_deferred_extra_columns(entity, deferred_extra_columns)

            if table_cfg.filters:
                self.table_store[entity] = apply_filters(
                    name=entity,
                    df=self.table_store[entity],
                    cfg=table_cfg,
                    data_store=self.table_store,
                    stage="after_unnest",
                )

        if delay_drop_duplicates and table_cfg.drop_duplicates:
            self.table_store[entity] = self.drop_duplicates(entity, table_cfg, self.table_store[entity])

        if table_cfg.drop_empty_rows and not drop_empty_rows_applied:
            self.table_store[entity] = drop_empty_rows(data=self.table_store[entity], entity_name=entity, subset=table_cfg.drop_empty_rows)

        self._check_duplicate_keys(entity, table_cfg)

        # Add system_id if requested and not present (always uses "system_id" column name)
        if table_cfg.system_id and table_cfg.system_id not in self.table_store[entity].columns:
            self.table_store[entity] = add_system_id(self.table_store[entity], table_cfg.system_id)

        # An expression for public_id that is still deferred was never evaluated. The column is added empty below.
        unresolved_public_id: bool = table_cfg.public_id in deferred_extra_columns

        # Add public_id column immediately so downstream merged entities see a complete source table
        self.table_store[entity] = table_cfg.add_public_id_column(self.table_store[entity])
        self._apply_mapping_sidecar_links(entity, table_cfg)

        self.retry_linking()

        # Verify extra_columns were evaluated for this entity
        if table_cfg.extra_columns:
            extra_columns_to_verify = table_cfg.extra_columns
            if table_cfg.unnest:
                consumed_value_vars = set(table_cfg.unnest.value_vars)
                extra_columns_to_verify = {
                    column: value for column, value in table_cfg.extra_columns.items() if column not in consumed_value_vars
                }

            evaluated_data: pd.DataFrame = self.table_store[entity]
            if unresolved_public_id:
                evaluated_data = evaluated_data[[column for column in evaluated_data.columns if column != table_cfg.public_id]]

            unresolved_extra_columns = self.extra_col_evaluator.get_unresolved_extra_columns(
                evaluated_data,
                extra_columns_to_verify,
            )

            if unresolved_extra_columns:
                self.unresolved_extra_columns[entity] = unresolved_extra_columns
            else:
                self.unresolved_extra_columns.pop(entity, None)

            self.extra_col_evaluator.verify_extra_columns(evaluated_data, extra_columns_to_verify, entity)

        # Reorder columns immediately so each entity is fully formed before downstream entities process it
        self.table_store[entity] = self.project.reorder_columns(entity, self.table_store[entity])

    def _link_deferred_foreign_keys(self, max_retries: int = 5) -> None:
        """Perform additional linking passes for any entities with deferred foreign key dependencies."""
        # Enhanced final linking pass for deferred FK dependencies
        # Retry linking for entities with deferred FKs (e.g., circular references)
        if not self.linker.deferred_tracker.deferred:
            return

        logger.info(f"Starting final linking pass for deferred FK dependencies: {self.linker.deferred_tracker.deferred}")

        for _ in range(max_retries):
            if not self.linker.deferred_tracker.deferred:
                break

            self.retry_linking()

        if self.linker.deferred_tracker.deferred:
            logger.warning(f"Entities with unresolved deferred links after normalization: {self.linker.deferred_tracker.deferred}")
        else:
            logger.info("Final linking pass successful: All deferred FK dependencies resolved")

    def drop_duplicates(self, entity_name: str, table_cfg: TableConfig, data: pd.DataFrame) -> pd.DataFrame:
        return drop_duplicate_rows(
            data=data,
            columns=table_cfg.drop_duplicates if table_cfg.drop_duplicates else True,
            entity_name=entity_name,
            fd_check=table_cfg.check_functional_dependency,
            strict_fd_check=table_cfg.strict_functional_dependency,
        )

    def _check_duplicate_keys(self, entity: str, table_cfg: TableConfig) -> None:
        """Check that processed output contains every configured business key, with a value in every row and no repeated key combination.

        The managed identity columns (system_id and public_id) are permitted as
        keys even though they are added to the output after this check runs, so
        they never count as missing. This matches the structural validator,
        which treats them as produced columns.

        This runs after `drop_empty_rows`, so rows the project drops are not checked.
        """

        if not table_cfg.keys:
            return

        keys: set[str] = set(table_cfg.keys) if table_cfg.keys else set()
        managed_keys: set[str] = set(table_cfg.identity_columns)
        missing_keys: set[str] = keys - set(self.table_store[entity].columns) - managed_keys

        if missing_keys:
            raise MissingBusinessKeyError(
                f"Entity '{entity}': key column(s) {sorted(missing_keys)} are missing from processed output. "
                "'keys' do not create output columns. Add the missing fields to 'columns' or configure the producer "
                "(extra_columns, foreign_keys, or unnest) that creates them.",
                entity_name=entity,
                missing_keys=sorted(missing_keys),
            )

        # Only keys already present in the processed output can be scanned for
        # duplicates. Managed identity columns are system-generated (system_id is
        # unique by construction) and public_id is filled in later, so they carry
        # no duplicate information and are excluded. Composite keys that mix a
        # managed identity column with a produced business column are therefore
        # scanned over just the produced columns instead of raising a KeyError on
        # the not-yet-added identity column.
        available_keys: list[str] = [key for key in table_cfg.keys if key not in managed_keys and key in self.table_store[entity].columns]

        if not available_keys:
            return

        data: pd.DataFrame = self.table_store[entity]

        # Missing values in declared nullable columns are kept as NULL. Every kind of missing value
        # (None, NaN, empty text, whitespace) becomes NA, so the repeated-key check below sees one value.
        declared: list[str] = [key for key in table_cfg.nullable_keys if key in available_keys]
        if declared:
            normalized = normalize_missing_key_values(data, declared)
            data = normalized
            self.table_store[entity] = data

        for missing in find_missing_key_values(data, available_keys):
            if missing.column in declared:
                logger.info(
                    f"Entity '{entity}': nullable key column '{missing.column}' has a missing value in {missing.row_count} row(s); "
                    "the rows keep NULL."
                )
                continue
            message: str = (
                f"Entity '{entity}': key column '{missing.column}' has a missing or blank value in {missing.row_count} row(s), "
                f"first at row {missing.first_row}. Every business key value must be present: fill in the source value "
                "or choose keys that are always populated."
            )
            if not (self.enforce_business_keys and self._is_provider_bound()):
                logger.warning(f"{message} This is only a warning because the project is not enforcing business keys.")
                continue
            raise MissingBusinessKeyError(message, entity_name=entity, missing_keys=[missing.column])

        if declared:
            self._check_rows_with_no_key_value(entity, data, available_keys)

        if bool(data.duplicated(subset=available_keys).any()):
            if self.enforce_business_keys and self._is_provider_bound():
                raise MissingBusinessKeyError(
                    f"Entity '{entity}': more than one row has the same value for keys {available_keys}. "
                    "Each row must be identified by a unique key combination: remove the repeated rows "
                    "or add a key column that tells them apart.",
                    entity_name=entity,
                    missing_keys=[],
                )
            logger.error(f"{entity}[keys]: DUPLICATE KEYS FOUND FOR KEYS {table_cfg.keys}.")

    def _check_rows_with_no_key_value(self, entity: str, data: pd.DataFrame, available_keys: list[str]) -> None:
        """Reports rows in which every key column is missing.

        A row needs at least one key value to be identified. Raises `MissingBusinessKeyError` when the project
        enforces business keys and is provider bound; otherwise logs a warning.
        """
        all_missing: pd.Series = pd.Series(True, index=data.index)
        for column in available_keys:
            all_missing &= data[column].map(is_missing_key_value).astype(bool)
        if not all_missing.any():
            return

        message: str = (
            f"Entity '{entity}': {int(all_missing.sum())} row(s) have no value in any key column {available_keys}, "
            f"first at row {data.index[all_missing.to_numpy()][0]}. At least one key column must have a value."
        )
        if not (self.enforce_business_keys and self._is_provider_bound()):
            logger.warning(f"{message} This is only a warning because the project is not enforcing business keys.")
            return
        raise MissingBusinessKeyError(message, entity_name=entity, missing_keys=list(available_keys))

    def _is_provider_bound(self) -> bool:
        """Returns True when the project metadata names both a data provider code and a provider schema.

        Business keys of a bound project identify rows in SIMS, so missing and repeated key values are errors there.
        Unbound projects, such as older projects not yet migrated, only get a warning.
        """
        return is_provider_bound(self.project.cfg.get("metadata"))

    def _drop_empty_rows_if_ready(self, entity: str, table_cfg: TableConfig) -> bool:
        """Drop configured empty rows before post-unnest FK validation when the subset is available."""
        subset: bool | list[str] | dict[str, Any] = table_cfg.drop_empty_rows
        if not subset or not isinstance(subset, (list, dict)):
            return False

        subset_columns = subset.keys() if isinstance(subset, dict) else subset
        data: pd.DataFrame = self.table_store[entity]
        if not set(subset_columns).issubset(data.columns):
            return False

        self.table_store[entity] = drop_empty_rows(data=data, entity_name=entity, subset=subset)
        return True

    def _evaluate_deferred_extra_columns(self, entity_name: str, deferred_extra_columns: dict[str, Any]) -> dict[str, Any]:
        """Re-evaluate extra_columns that were deferred because their source columns were unavailable.

        This handles interpolated strings that reference columns added by FK linking
        (e.g., extra_columns from remote FK tables) or by unnesting operations.

        Args:
            entity_name: Name of entity to process deferred columns for
            deferred_extra_columns: Extra columns deferred during the previous evaluation pass

        """
        if not deferred_extra_columns:
            return {}

        df: pd.DataFrame = self.table_store[entity_name]

        result, still_deferred = self.extra_col_evaluator.evaluate_extra_columns(
            df=df,
            extra_columns=deferred_extra_columns,
            entity_name=entity_name,
            defer_missing=True,  # Allow re-deferral if columns still missing
        )

        # Update table store with newly evaluated columns
        self.table_store[entity_name] = result

        # Log status
        if still_deferred:
            logger.trace(f"{entity_name}[deferred]: Still waiting for columns: {list(still_deferred.keys())}")
        else:
            logger.trace(f"{entity_name}[deferred]: Successfully evaluated all deferred extra_columns")
        return still_deferred

    def retry_linking(self) -> None:
        """Retry linking only for entities currently in deferred set."""
        for entity_name in list(self.linker.deferred_tracker.deferred):  # Create copy to avoid mutation during iteration
            self._link_entity(entity_name=entity_name, link_pass="deferred_retry")

    def _link_entity(self, entity_name: str, link_pass: LinkPass) -> None:
        """Run one linking pass for an entity and record which pass raised any issue.

        The linker carries the pass name while it links the entity and returns to
        the initial pass afterwards, even when linking raises.

        Args:
            entity_name: Name of the entity whose foreign keys are linked.
            link_pass: Name of the linking pass now running.
        """
        self.linker.link_pass = link_pass
        try:
            self.linker.link_entity(entity_name=entity_name)
        finally:
            self.linker.link_pass = "initial"

    def store(self, target: str, mode: str) -> Self:
        """Write to specified target based on the specified mode."""
        dispatcher_cls: type[Dispatcher] = Dispatchers.get(mode)
        if dispatcher_cls:
            dispatcher = dispatcher_cls(self.project)  # type: ignore
            dispatcher.dispatch(target=target, data=self.table_store)
        else:
            raise ValueError(f"Unsupported dispatch mode: {mode}")
        return self

    def unnest_all(self) -> Self:
        """Unnest dataframes based on configuration."""
        for entity in self.table_store:
            self.table_store[entity] = self.unnest_entity(entity=entity)
        return self

    def unnest_entity(self, *, entity: str) -> pd.DataFrame:
        try:
            table_cfg: TableConfig = self.project.get_table(entity)
            if table_cfg.unnest:
                self.table_store[entity] = unnest(entity=entity, table=self.table_store[entity], table_cfg=table_cfg)
        except UnnestSkippedError as e:
            self.incomplete_entities[entity] = str(e)
            raise
        except Exception as e:  # ldtype: ignore ; pylint: disable=broad-except
            self.incomplete_entities[entity] = str(e)
            logger.exception(f"Error unnesting entity {entity}: {e}")
            raise
        return self.table_store[entity]

    def translate(self, translations_map: dict[str, str]) -> Self:
        """Translate column names using translation from config."""
        self.table_store = translate(self.table_store, translations_map=translations_map)
        return self

    def drop_foreign_key_columns(self) -> Self:
        """Drop foreign key columns used for linking that are no longer needed after linking. Keep if in columns list."""
        for entity_name in self.table_store.keys():
            if entity_name not in self.project.table_names:
                continue
            table_cfg: TableConfig = self.project.get_table(entity_name=entity_name)
            self.table_store[entity_name] = table_cfg.drop_fk_columns(table=self.table_store[entity_name])
        return self

    def add_system_id_columns(self) -> Self:
        """Add auto-incrementing 'system_id' column to each entity table."""
        for entity_name in self.table_store.keys():
            if entity_name not in self.project.table_names:
                continue
            table_cfg: TableConfig = self.project.get_table(entity_name=entity_name)
            self.table_store[entity_name] = table_cfg.add_system_id_column(table=self.table_store[entity_name])
        return self

    def add_public_id_columns(self) -> Self:
        """Add 'public_id' column to each entity table that has one configured."""
        for entity_name in self.table_store.keys():
            if entity_name not in self.project.table_names:
                continue
            table_cfg: TableConfig = self.project.get_table(entity_name=entity_name)
            self.table_store[entity_name] = table_cfg.add_public_id_column(table=self.table_store[entity_name])
        return self

    def move_keys_to_front(self) -> Self:
        """Reorder columns in this order: primary key, foreign key column, extra columns, other columns."""
        for entity_name in self.table_store.keys():
            if entity_name not in self.project.table_names:
                continue
            self.table_store[entity_name] = self.project.reorder_columns(entity_name, self.table_store[entity_name])
        return self

    def map_to_remote(self, link_cfgs: dict[str, dict[str, Any]]) -> Self:
        """Deprecated no-op kept for compatibility with older callers."""
        if link_cfgs:
            logger.warning("options.mappings is deprecated and ignored during normalization; use shapeshifter.mapping.yml instead")
        return self

    def _apply_mapping_sidecar_links(self, entity_name: str, table_cfg: TableConfig) -> None:
        """Apply committed sidecar links to the entity's public_id column.

        Sidecar links are loaded once per normalization run and applied after the
        entity's public_id column exists. Only committed links are applied.
        When multiple links exist for a key over time, precedence is determined by
        source order: manual, reconciliation, import.
        """
        if not self.mapping_catalog or not table_cfg.public_id:
            return

        entity_mapping = self.mapping_catalog.entities.get(entity_name)
        if entity_mapping is None:
            return

        data = self.table_store[entity_name]
        local_key = entity_mapping.local_key
        key_columns = [local_key] if isinstance(local_key, str) else local_key

        if any(column not in data.columns for column in key_columns):
            logger.warning(
                f"{entity_name}[mapping]: Skipping sidecar link application because local_key columns are missing: {key_columns}"
            )
            return

        committed_links: dict[str, Link] = self.mapping_catalog.committed_links_by_entity(entity_name)
        if not committed_links:
            return

        source_priority: dict[LinkSource, int] = {
            LinkSource.MANUAL: 0,
            LinkSource.RECONCILIATION: 1,
            LinkSource.IMPORT: 2,
        }
        prioritized_links: dict[str, Link] = {}
        for encoded_key, link in committed_links.items():
            current = prioritized_links.get(encoded_key)
            if current is None or source_priority[link.source] < source_priority[current.source]:
                prioritized_links[encoded_key] = link

        def resolve_target_id(row: pd.Series) -> Any:
            values = row[local_key] if isinstance(local_key, str) else [row[column] for column in key_columns]
            encoded_key = encode_local_key(local_key, values)
            link = prioritized_links.get(encoded_key)
            if link is None or link.committed_at is None:
                return row[table_cfg.public_id]
            return link.target_id

        self.table_store[entity_name] = data.copy()
        self.table_store[entity_name][table_cfg.public_id] = data.apply(resolve_target_id, axis=1)

    def log_shapes(self, target: str) -> Self:
        """Log the shape of each table as a TSV in same folder as target."""
        try:
            folder: str = target if Path(target).is_dir() else str(Path(target).parent)
            tsv_filename: Path = Path(folder) / "table_shapes.tsv"
            with open(tsv_filename, "w", encoding="utf-8") as f:
                f.write("entity\tnum_rows\tnum_columns\n")
                for name, table in self.table_store.items():
                    f.write(f"{name}\t{table.shape[0]}\t{table.shape[1]}\n")
            logger.info(f"Table shapes written to {tsv_filename}")
        except Exception as e:  # type: ignore ; pylint: disable=broad-except
            logger.error(f"Failed to write table shapes to TSV: {e}")
        return self

    def finalize(self) -> Self:
        """Finalize processing by performing final transformations."""
        # self.drop_foreign_key_columns()
        # self.add_system_id_columns()
        # self.move_keys_to_front()
        # drops = self.config.options.get("finally.drops")
        return self
