"""Backend orchestrator for data validation - handles data fetching and coordination.

This orchestrator:
1. Fetches data using injected strategy (preview, full, or table_store)
2. Calls pure domain validators from src/validators/
3. Returns domain ValidationIssues (consumer decides how to transform)
"""

from abc import ABC, abstractmethod
from typing import Any, Collection

import pandas as pd
from loguru import logger

from backend.app import models as api
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.mappers.validation_mapper import ValidationMapper
from backend.app.models.validation import (
    DEFAULT_SAMPLE_SIZE,
    DataValidationStatus,
    DataValidatorKey,
    EntityDataValidationResult,
    EntityDataValidationStatus,
)
from backend.app.services.project_service import ProjectService
from backend.app.services.shapeshift_service import ProjectNormalizationResult, ShapeShiftService
from src.business_keys import is_provider_bound
from src.model import ForeignKeyConfig, ShapeShiftProject
from src.normalizer import ShapeShifter
from src.specifications.constraints import ConstraintIssue
from src.table_store import TableStore
from src.target_model.data_validators import (
    AllowedValuesConformanceValidator,
    FKReferentialIntegrityConformanceValidator,
    NullabilityConformanceValidator,
    TypeCompatibilityConformanceValidator,
)
from src.target_model.models import TargetModel
from src.validators.data_validators import (
    BusinessKeyProducedValidator,
    BusinessKeyValuesValidator,
    ColumnExistsValidator,
    DataTypeCompatibilityValidator,
    DataValidationIssue,
    ForeignKeyDataValidator,
    ForeignKeyIntegrityValidator,
    NaturalKeyUniquenessValidator,
    NonEmptyResultValidator,
    UnresolvedExtraColumnsValidator,
)


class DataFetchStrategy(ABC):
    """Strategy interface for fetching entity data."""

    @abstractmethod
    async def fetch(self, project_name: str, entity_name: str) -> pd.DataFrame:
        """Fetch data for an entity."""
        raise NotImplementedError

    async def get_additional_issues(
        self, project_name: str, entity_name: str  # pylint: disable=unused-argument
    ) -> list[DataValidationIssue]:
        """Return strategy-specific validation issues for an entity."""
        return []

    async def prepare(self, _project_name: str) -> None:
        """Prepare data for validation before any entity checks run."""
        return None


class PreviewDataFetchStrategy(DataFetchStrategy):
    """Strategy for fetching preview sample data.

    ``limit`` is the largest number of rows read for each entity.
    """

    def __init__(self, preview_service: ShapeShiftService, limit: int = DEFAULT_SAMPLE_SIZE) -> None:
        self.preview_service: ShapeShiftService = preview_service
        self.limit: int = limit
        self._preview_issues: dict[tuple[str, str], list[DataValidationIssue]] = {}

    async def fetch(self, project_name: str, entity_name: str) -> pd.DataFrame:
        """Fetch preview sample data."""
        preview_result: api.PreviewResult = await self.preview_service.preview_entity(
            project_name=project_name,
            entity_name=entity_name,
            limit=self.limit,
        )

        self._preview_issues[(project_name, entity_name)] = [
            ValidationMapper.from_preview_issue_payload(issue) for issue in preview_result.validation_issues
        ]

        if not preview_result.rows:
            return pd.DataFrame()

        return pd.DataFrame(preview_result.rows)

    async def get_additional_issues(self, project_name: str, entity_name: str) -> list[DataValidationIssue]:
        """Return structured issues found while producing the entity preview."""
        return list(self._preview_issues.get((project_name, entity_name), []))


def _get_normalizer_additional_issues(normalizer: ShapeShifter, entity_name: str) -> list[DataValidationIssue]:
    """Return structured validation issues recorded during normalization for one entity."""
    issues: list[DataValidationIssue] = []
    unresolved_extra_columns = normalizer.unresolved_extra_columns.get(entity_name, {})
    issues.extend(UnresolvedExtraColumnsValidator.validate(unresolved_extra_columns, entity_name))

    for validator in normalizer.linker.validators:
        for issue in getattr(validator, "issues", []):
            if isinstance(issue, ConstraintIssue) and issue.local_entity == entity_name:
                issues.append(ValidationMapper.from_linker_issue(issue))

    return issues


class FullDataFetchStrategy(DataFetchStrategy):
    """Strategy for fetching full normalized datasets."""

    def __init__(self, project_service: ProjectService) -> None:
        self.project_service: ProjectService = project_service
        self._normalizer_cache: dict[str, ShapeShifter] = {}
        self._normalization_errors: dict[str, Exception] = {}
        self._normalization_attempted: set[str] = set()
        self.failed_entity: str | None = None

    async def prepare(self, project_name: str) -> None:
        """Normalize the full project once and fail before exposing partial tables."""
        if project_name in self._normalization_attempted:
            if project_name in self._normalization_errors:
                raise self._normalization_errors[project_name]
            normalizer = self._normalizer_cache[project_name]
            if normalizer.incomplete_entities:
                entity_name, reason = next(iter(normalizer.incomplete_entities.items()))
                self.failed_entity = entity_name
                error = RuntimeError(f"Entity '{entity_name}' is incomplete: {reason}")
                self._normalization_errors[project_name] = error
                raise error
            return

        self._normalization_attempted.add(project_name)
        normalizer: ShapeShifter | None = None
        try:
            project: api.Project = self.project_service.load_project(project_name)
            core_project: ShapeShiftProject = ProjectMapper.to_core(project)
            normalizer = ShapeShifter(core_project, enforce_business_keys=False)
            self._normalizer_cache[project_name] = normalizer
            await normalizer.normalize()
        except Exception as e:
            self.failed_entity = getattr(e, "entity_name", None)
            if self.failed_entity is None and normalizer is not None:
                self.failed_entity = next(iter(normalizer.incomplete_entities), None)
            self._normalization_errors[project_name] = e
            raise

        if normalizer.incomplete_entities:
            entity_name, reason = next(iter(normalizer.incomplete_entities.items()))
            self.failed_entity = entity_name
            error = RuntimeError(f"Entity '{entity_name}' is incomplete: {reason}")
            self._normalization_errors[project_name] = error
            raise error

    async def fetch(self, project_name: str, entity_name: str) -> pd.DataFrame:
        """Fetch full normalized dataset."""
        await self.prepare(project_name)

        normalizer: ShapeShifter = self._normalizer_cache[project_name]

        if entity_name not in normalizer.table_store:
            raise KeyError(f"Entity '{entity_name}' was not produced by full normalization")

        return normalizer.table_store[entity_name]

    async def get_additional_issues(self, project_name: str, entity_name: str) -> list[DataValidationIssue]:
        """Return validation issues discovered only after full normalization."""
        normalizer = self._normalizer_cache.get(project_name)
        if normalizer is None:
            return []

        return _get_normalizer_additional_issues(normalizer, entity_name)


class SinglePassDataFetchStrategy(DataFetchStrategy):
    """Normalizes the whole project once and serves every entity from that result.

    One project-wide pass replaces the per-entity preview fetches used by
    ``PreviewDataFetchStrategy``. Entities that fail to normalize are reported with their
    failure reason, and entities that depend on them are skipped by the orchestrator, so one
    broken entity does not hide results for the rest of the project.
    """

    def __init__(self, preview_service: ShapeShiftService) -> None:
        self.preview_service: ShapeShiftService = preview_service
        self._results: dict[str, ProjectNormalizationResult] = {}

    async def prepare(self, project_name: str) -> None:
        """Normalize every configured entity in one pass."""
        self._results[project_name] = await self.preview_service.normalize_project(project_name)

    async def fetch(self, project_name: str, entity_name: str) -> pd.DataFrame:
        """Return the normalized data for one entity."""
        result: ProjectNormalizationResult | None = self._results.get(project_name)
        if result is None:
            raise RuntimeError(f"Project '{project_name}' was not normalized before data validation")
        if entity_name in result.incomplete_entities:
            raise RuntimeError(f"Entity '{entity_name}' could not be normalized: {result.incomplete_entities[entity_name]}")
        if entity_name not in result.table_store:
            raise RuntimeError(f"Entity '{entity_name}' was not produced by project normalization")
        return result.table_store[entity_name]

    async def get_additional_issues(self, project_name: str, entity_name: str) -> list[DataValidationIssue]:
        """Return issues recorded while normalizing the entity."""
        result: ProjectNormalizationResult | None = self._results.get(project_name)
        if result is None:
            return []

        return _get_normalizer_additional_issues(result.normalizer, entity_name)


class TableStoreDataFetchStrategy(DataFetchStrategy):
    """Strategy for fetching from a pre-existing table store (already normalized)."""

    def __init__(self, table_store: TableStore, normalizer: ShapeShifter | None = None) -> None:
        self.table_store: TableStore = table_store
        self.normalizer: ShapeShifter | None = normalizer

    async def fetch(self, project_name: str, entity_name: str) -> pd.DataFrame:
        """Fetch from existing table store."""
        if entity_name not in self.table_store:
            raise KeyError(f"Entity '{entity_name}' is not available in the table store")
        return self.table_store[entity_name]

    async def get_additional_issues(self, project_name: str, entity_name: str) -> list[DataValidationIssue]:
        """Return structured normalization issues when the normalizer is available."""
        if self.normalizer is None:
            return []

        return _get_normalizer_additional_issues(self.normalizer, entity_name)


class DataValidationOrchestrator:
    """
    Orchestrator for data validation operations.

    Responsibilities:
    - Fetch data using injected strategy
    - Coordinate domain validators
    - Return domain ValidationIssues (consumer transforms as needed)
    """

    def __init__(self, fetch_strategy: DataFetchStrategy, target_model: TargetModel | None = None) -> None:
        """
        Initialize orchestrator with data fetch strategy.

        Args:
            fetch_strategy: Strategy for fetching entity data (preview, full, or table_store)
            target_model: Optional resolved target model for data conformance checks
                          (nullability, type compatibility, FK referential integrity).
        """
        self.fetch_strategy: DataFetchStrategy = fetch_strategy
        self.target_model: TargetModel | None = target_model
        self.enabled_validators: frozenset[str] | None = None
        self.status: DataValidationStatus = DataValidationStatus.COMPLETED
        self.status_reason: str | None = None
        self.entity_statuses: dict[str, EntityDataValidationResult] = {}
        self._reported_additional_issues: list[DataValidationIssue] = []

    async def validate_all_entities(
        self,
        core_project: ShapeShiftProject,
        project_name: str,
        entity_names: list[str] | None = None,
        validators: Collection[DataValidatorKey] | None = None,
    ) -> list[DataValidationIssue]:
        """
        Validate all or specified entities.

        Args:
            core_project: Resolved core project (with directives expanded)
            project_name: Name of project (for data fetching)
            entity_names: Optional list of entities to validate (None = all)
            validators: Selectable checks to run; None runs every selectable check.
                Checks outside the selectable set always run.

        Returns:
            List of domain validation issues (consumer converts to API models if needed)
        """
        issues: list[DataValidationIssue] = []
        self.enabled_validators = None if validators is None else frozenset(validators)
        self.status = DataValidationStatus.COMPLETED
        self.status_reason = None
        self.entity_statuses = {}
        self._reported_additional_issues = []

        # Get resolved entity configurations from core project
        resolved_entities: dict[str, Any] = core_project.cfg.get("entities", {})

        # Filter entities if specified
        if entity_names:
            resolved_entities = {name: cfg for name, cfg in resolved_entities.items() if name in entity_names}

        ordered_names = self._dependency_order(core_project, list(resolved_entities))

        try:
            await self.fetch_strategy.prepare(project_name)
        except Exception as e:  # pylint: disable=broad-exception-caught
            self._record_full_run_failure(ordered_names, e)
            return issues

        for entity_name in ordered_names:
            entity_cfg = resolved_entities[entity_name]
            failed_dependencies = [
                dependency
                for dependency in self._dependencies(core_project, entity_name)
                if dependency in self.entity_statuses and self.entity_statuses[dependency].status != EntityDataValidationStatus.COMPLETED
            ]
            if failed_dependencies:
                dependency = failed_dependencies[0]
                dependency_status = self.entity_statuses[dependency]
                reason = dependency_status.reason or f"Entity '{dependency}' could not be validated"
                self.entity_statuses[entity_name] = EntityDataValidationResult(
                    status=EntityDataValidationStatus.SKIPPED,
                    reason=f"Skipped because prerequisite entity '{dependency}' was {dependency_status.status.value}: {reason}",
                )
                continue

            try:
                entity_issues: list[DataValidationIssue] = []
                try:
                    await self._validate_entity(
                        core_project=core_project,
                        project_name=project_name,
                        entity_name=entity_name,
                        entity_cfg=entity_cfg,
                        issues=entity_issues,
                        reported_additional_issues=self._reported_additional_issues,
                    )
                finally:
                    issues.extend(entity_issues)
            except Exception as e:  # pylint: disable=broad-exception-caught
                reason = str(e)
                logger.warning(f"Data validation for entity '{entity_name}' failed: {reason}")
                self.entity_statuses[entity_name] = EntityDataValidationResult(
                    status=EntityDataValidationStatus.FAILED,
                    reason=reason,
                )
            else:
                self.entity_statuses[entity_name] = EntityDataValidationResult(status=EntityDataValidationStatus.COMPLETED)

        self._set_overall_status()

        return issues

    @staticmethod
    def _saved_foreign_keys(core_project: ShapeShiftProject, entity_name: str) -> list[ForeignKeyConfig]:
        """Return the entity's saved foreign keys in list order, when the project has them."""
        if not isinstance(core_project, ShapeShiftProject) or not core_project.has_table(entity_name):
            return []
        return core_project.get_table(entity_name).foreign_keys

    @staticmethod
    def _with_compared_keys(
        core_project: ShapeShiftProject, saved_foreign_keys: list[ForeignKeyConfig], fk_index: int, fk_config: dict[str, Any]
    ) -> dict[str, Any]:
        """Return a copy of a link's settings in which `remote_keys` names the parent columns that the link compares.

        The settings are returned unchanged when the project does not have the link or its parent.
        """
        if not 0 <= fk_index < len(saved_foreign_keys):
            return fk_config
        saved_fk: ForeignKeyConfig = saved_foreign_keys[fk_index]
        if not core_project.has_table(saved_fk.remote_entity):
            return fk_config
        return fk_config | {"remote_keys": saved_fk.compared_remote_keys(core_project.get_table(saved_fk.remote_entity))}

    @staticmethod
    def _nullable_keys(core_project: ShapeShiftProject, entity_name: str) -> list[str]:
        """Return the business key columns the entity declares in `nullable_keys`, or an empty list."""
        if not isinstance(core_project, ShapeShiftProject) or not core_project.has_table(entity_name):
            return []
        return core_project.get_table(entity_name).nullable_keys

    @staticmethod
    def _attach_saved_fk_identity(
        integrity_issues: list[DataValidationIssue],
        saved_foreign_keys: list[ForeignKeyConfig],
        fk_index: int,
    ) -> None:
        """Add the saved link position and signature to integrity issues for one entry.

        Other issue codes are left unchanged, and an entry with no matching saved
        foreign key stays without identity so it cannot be resolved later.
        """
        if not 0 <= fk_index < len(saved_foreign_keys):
            return

        saved_fk: ForeignKeyConfig = saved_foreign_keys[fk_index]
        for issue in integrity_issues:
            if issue.code != "FK_DATA_INTEGRITY":
                continue
            issue.metadata["fk_index"] = fk_index
            issue.metadata["fk_signature"] = saved_fk.identity_signature

    def _dependencies(self, core_project: ShapeShiftProject, entity_name: str) -> set[str]:
        """Return the configured dependencies for an entity."""
        if not isinstance(core_project, ShapeShiftProject) or not core_project.has_table(entity_name):
            return set()
        return core_project.get_table(entity_name).depends_on

    def _validator_enabled(self, key: DataValidatorKey) -> bool:
        """Return whether one selectable check should run for this request."""
        return self.enabled_validators is None or key in self.enabled_validators

    def _dependency_order(self, core_project: ShapeShiftProject, entity_names: list[str]) -> list[str]:
        """Order entity checks so prerequisite previews run before dependent previews."""
        allowed = set(entity_names)
        ordered: list[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(entity_name: str) -> None:
            if entity_name in visited or entity_name in visiting:
                return
            visiting.add(entity_name)
            for dependency in self._dependencies(core_project, entity_name):
                if dependency in allowed:
                    visit(dependency)
            visiting.remove(entity_name)
            visited.add(entity_name)
            ordered.append(entity_name)

        for name in entity_names:
            visit(name)
        return ordered

    def _record_full_run_failure(self, entity_names: list[str], error: Exception) -> None:
        """Record a normalization failure without running dataframe validators."""
        reason = str(error)
        logger.error(f"Full normalization failed; data validation was not run: {reason}")
        error_entity = getattr(error, "entity_name", None) or getattr(self.fetch_strategy, "failed_entity", None)
        if error_entity is None:
            self.entity_statuses = {
                name: EntityDataValidationResult(status=EntityDataValidationStatus.FAILED, reason=reason) for name in entity_names
            }
        else:
            self.entity_statuses = {
                name: EntityDataValidationResult(
                    status=EntityDataValidationStatus.FAILED if name == error_entity else EntityDataValidationStatus.SKIPPED,
                    reason=reason if name == error_entity else f"Skipped because full normalization failed for '{error_entity}': {reason}",
                )
                for name in entity_names
            }
            if error_entity not in self.entity_statuses:
                self.entity_statuses[error_entity] = EntityDataValidationResult(
                    status=EntityDataValidationStatus.FAILED,
                    reason=reason,
                )
        self.status = DataValidationStatus.FAILED
        self.status_reason = reason

    def _set_overall_status(self) -> None:
        """Set the run status from entity execution statuses."""
        if all(status.status == EntityDataValidationStatus.COMPLETED for status in self.entity_statuses.values()):
            self.status = DataValidationStatus.COMPLETED
            return

        has_completed = any(status.status == EntityDataValidationStatus.COMPLETED for status in self.entity_statuses.values())
        self.status = DataValidationStatus.PARTIAL if has_completed else DataValidationStatus.FAILED
        self.status_reason = "One or more entity checks failed or were skipped."

    async def _validate_entity(
        self,
        core_project: ShapeShiftProject,
        project_name: str,
        entity_name: str,
        entity_cfg: dict[str, Any],
        issues: list[DataValidationIssue],
        reported_additional_issues: list[DataValidationIssue],
    ) -> None:
        """
        Validate a single entity.

        Args:
            core_project: Resolved core project used to read saved foreign keys
            project_name: Project name
            entity_name: Entity name
            entity_cfg: Resolved entity configuration

        Returns:
            List of domain validation issues for this entity
        """
        df: pd.DataFrame = await self.fetch_strategy.fetch(project_name, entity_name)
        for issue in await self.fetch_strategy.get_additional_issues(project_name, entity_name):
            if issue not in reported_additional_issues:
                issues.append(issue)
                reported_additional_issues.append(issue)
        if self._validator_enabled("non_empty_result"):
            issues.extend(NonEmptyResultValidator.validate(df, entity_name))

        if df.empty:
            return

        columns: list[str] = entity_cfg.get("columns", [])
        if columns and self._validator_enabled("column_exists"):
            issues.extend(ColumnExistsValidator.validate(df, columns, entity_name, entity_cfg))

        keys: list[str] = entity_cfg.get("keys", [])
        if keys:
            nullable_keys: list[str] = self._nullable_keys(core_project, entity_name)
            issues.extend(BusinessKeyProducedValidator.validate(df, keys, entity_name))
            issues.extend(
                BusinessKeyValuesValidator.validate(
                    df,
                    keys,
                    entity_name,
                    bound=is_provider_bound(core_project.cfg.get("metadata")),
                    nullable_keys=nullable_keys,
                )
            )
            if self._validator_enabled("natural_key_uniqueness"):
                issues.extend(NaturalKeyUniquenessValidator.validate(df, keys, entity_name, nullable_keys=nullable_keys))

        fk_configs: list[dict[str, Any]] = entity_cfg.get("foreign_keys", [])
        saved_foreign_keys: list[ForeignKeyConfig] = self._saved_foreign_keys(core_project, entity_name)
        for fk_index, fk_config in enumerate(fk_configs):
            issues.extend(ForeignKeyDataValidator.validate(df, fk_config, entity_name))

            remote_entity: str | None = fk_config.get("entity")
            if remote_entity:
                remote_df: pd.DataFrame = await self.fetch_strategy.fetch(project_name, remote_entity)
                compared_config: dict[str, Any] = self._with_compared_keys(core_project, saved_foreign_keys, fk_index, fk_config)
                integrity_issues: list[DataValidationIssue] = ForeignKeyIntegrityValidator.validate(
                    df, remote_df, compared_config, entity_name
                )
                self._attach_saved_fk_identity(integrity_issues, saved_foreign_keys, fk_index)
                issues.extend(integrity_issues)
                issues.extend(DataTypeCompatibilityValidator.validate(df, remote_df, compared_config, entity_name))

        if self.target_model is not None:
            entity_spec = self.target_model.entities.get(entity_name)
            if entity_spec is not None:
                issues.extend(NullabilityConformanceValidator.validate(df, entity_spec, entity_name))
                issues.extend(TypeCompatibilityConformanceValidator.validate(df, entity_spec, entity_name))
                issues.extend(AllowedValuesConformanceValidator.validate(df, entity_spec, entity_name))

                for fk_spec in entity_spec.foreign_keys:
                    if not fk_spec.required or fk_spec.via:
                        continue
                    target_entity_spec = self.target_model.entities.get(fk_spec.entity)
                    if target_entity_spec is None or not target_entity_spec.public_id:
                        continue
                    target_df: pd.DataFrame = await self.fetch_strategy.fetch(project_name, fk_spec.entity)
                    issues.extend(
                        FKReferentialIntegrityConformanceValidator.validate(df, fk_spec, target_df, target_entity_spec, entity_name)
                    )
