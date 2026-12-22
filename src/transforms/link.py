from typing import Any, Literal, cast

import pandas as pd
from loguru import logger

from src.model import ForeignKeyConfig, ForeignKeyMergeSetup, ShapeShiftProject, TableConfig
from src.process_state import DeferredLinkingTracker
from src.specifications import ForeignKeyDataSpecification
from src.specifications.constraints import ForeignKeyConstraintValidator, ForeignKeyRuntimeOptions
from src.table_store import TableStore
from src.transforms.utility import merge_with_nonmatching_null_keys

LinkPass = Literal["initial", "after_unnest", "deferred_retry"]
"""Which linking pass raised a validation issue."""


def _is_lookup_fk_enrichment(fk: ForeignKeyConfig, remote_cfg: TableConfig) -> bool:
    if fk.how != "left":
        return False

    identity_key_sets: list[list[str]] = [[remote_cfg.system_id]]
    if remote_cfg.public_id:
        identity_key_sets.append([remote_cfg.public_id])

    return fk.remote_keys not in identity_key_sets


def _resolve_fk_runtime_options(fk: ForeignKeyConfig, remote_cfg: TableConfig) -> ForeignKeyRuntimeOptions:
    if fk.constraints.null_keys_equal:
        return ForeignKeyRuntimeOptions.from_constraints(fk.constraints)

    if fk.constraints.allow_null_keys_is_explicit:
        return ForeignKeyRuntimeOptions.from_constraints(fk.constraints)

    if _is_lookup_fk_enrichment(fk, remote_cfg):
        return ForeignKeyRuntimeOptions(enforce_strict_null_keys=False, prevent_null_key_matches=True)

    return ForeignKeyRuntimeOptions.from_constraints(fk.constraints)


def _build_fk_validator(
    local_entity: TableConfig,
    fk: ForeignKeyConfig,
    remote_entity: TableConfig,
    runtime_options: ForeignKeyRuntimeOptions,
) -> ForeignKeyConstraintValidator:
    validator_cls: Any = ForeignKeyConstraintValidator

    try:
        return validator_cls(
            local_entity=local_entity,
            fk=fk,
            remote_entity=remote_entity,
            runtime_options=runtime_options,
        )
    except TypeError as exc:
        if "unexpected keyword argument 'local_entity'" not in str(exc):
            raise

        # Preserve compatibility with simpler test doubles that still accept
        # the older entity-name positional form.
        return validator_cls(local_entity.entity_name, fk, runtime_options=runtime_options)  # pylint: disable=missing-kwoa


class ForeignKeyLinker:
    def __init__(self, project: ShapeShiftProject, table_store: TableStore) -> None:
        self.project: ShapeShiftProject = project
        self.table_store: TableStore = table_store
        self.validators: list[ForeignKeyConstraintValidator] = []
        self.deferred_tracker: DeferredLinkingTracker = DeferredLinkingTracker()
        self.link_pass: LinkPass = "initial"

    def link_foreign_key(
        self,
        local_df: pd.DataFrame,
        fk: ForeignKeyConfig,
        remote_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """Link foreign key between local and remote dataframes with optional constraint validation.

        Args:
            local_df: Local dataframe to link from
            fk: Foreign key configuration
            remote_df: Remote dataframe to link to

        Returns:
            Linked dataframe with foreign key column added

        Raises:
            ForeignKeyConstraintViolation: If any constraints are violated
        """

        local_entity: TableConfig = self.project.get_table(entity_name=fk.local_entity)
        remote_entity: TableConfig = self.project.get_table(entity_name=fk.remote_entity)
        runtime_options: ForeignKeyRuntimeOptions = _resolve_fk_runtime_options(fk, remote_entity)

        validator: ForeignKeyConstraintValidator = _build_fk_validator(
            local_entity=local_entity,
            fk=fk,
            remote_entity=remote_entity,
            runtime_options=runtime_options,
        )
        validator.link_pass = self.link_pass
        validator.validate_before_merge(local_df, remote_df)

        # Store validator to collect issues later
        self.validators.append(validator)

        link_setup: ForeignKeyMergeSetup = fk.generate_link_setup(remote_df.columns.tolist(), remote_entity)

        # Build column list: system_id + remote_columns (avoid duplicates)
        cols_to_select: list[str] = [remote_entity.system_id]
        cols_to_select.extend([col for col in link_setup.remote_columns if col != remote_entity.system_id])

        remote_df = cast(pd.DataFrame, remote_df.loc[:, cols_to_select]).copy()
        remote_df = remote_df.rename(columns=cast(Any, link_setup.rename_map))

        opts: dict[str, Any] = self._resolve_link_opts(fk, validator)

        # Map remote_keys through rename_map since columns were renamed
        if "right_on" in opts:
            opts["right_on"] = [link_setup.rename_map.get(key, key) for key in opts["right_on"]]

        try:
            linked_df: pd.DataFrame = merge_with_nonmatching_null_keys(
                local_df=local_df,
                remote_df=remote_df,
                allow_null_keys=fk.constraints.allow_null_keys,
                prevent_null_key_matches=runtime_options.prevent_null_key_matches,
                **opts,
            )
        except Exception as e:
            raise ValueError(
                f"Failed to link '{fk.local_entity}' to '{fk.remote_entity}' " f"on keys {fk.local_keys} -> {fk.remote_keys}: {e}"
            ) from e

        validator.validate_after_merge(local_df, remote_df, linked_df, merge_indicator_col=validator.merge_indicator_col)

        if validator.merge_indicator_col:
            linked_df = linked_df.drop(columns=[validator.merge_indicator_col], errors="ignore")

        if fk.extra_columns and fk.drop_remote_id:
            linked_df = linked_df.drop(columns=[remote_entity.public_id], errors="ignore")

        logger.debug(
            f"{fk.local_entity}[linking]: Linked '{fk.remote_entity}' using keys {fk.local_keys}"
            f" -> {fk.remote_keys} with method '{opts['how']}'"
        )

        return linked_df

    def _resolve_link_opts(self, fk: ForeignKeyConfig, validator: ForeignKeyConstraintValidator):
        opts: dict[str, Any] = {"how": fk.how or "inner", "suffixes": ("", f"_{fk.remote_entity}")}
        opts |= {"left_on": fk.local_keys, "right_on": fk.remote_keys} if fk.how != "cross" else {}
        opts |= validator.validate_merge_opts()
        return opts

    def link_entity(self, entity_name: str) -> bool:
        """Link foreign keys for the specified entity in the data store."""

        table_cfg: TableConfig = self.project.get_table(entity_name=entity_name)
        local_df: pd.DataFrame = self.table_store[entity_name]
        deferred: bool = False

        for fk in table_cfg.foreign_keys:
            specification: ForeignKeyDataSpecification = ForeignKeyDataSpecification(cfg=self.project, table_store=self.table_store)

            satisfied: bool | None = specification.is_satisfied_by(fk_cfg=fk)

            # Check if FK should be deferred before treating as error
            if specification.deferred:
                deferred = True
                continue

            if not satisfied:
                logger.error(f"{entity_name}[linking]: {specification.get_report()}")
                continue

            if specification.is_already_linked(fk_cfg=fk):
                continue

            local_df = self.link_foreign_key(local_df, fk, self.table_store[fk.remote_entity])

            # Update table_store immediately after each FK link so subsequent FKs can
            # see columns added via extra_columns from previous FKs
            self.table_store[entity_name] = local_df

        self.deferred_tracker.track(entity_name=entity_name, deferred=deferred)

        return deferred
