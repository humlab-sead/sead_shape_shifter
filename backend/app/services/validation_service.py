"""Validation service for project validation."""

from typing import TYPE_CHECKING, Any, Callable, Protocol, Sequence

import psycopg
from loguru import logger

from backend.app.core.config import get_settings
from backend.app.exceptions import DomainException
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.mappers.validation_mapper import ValidationMapper
from backend.app.models.project import Project
from backend.app.models.validation import (
    DEFAULT_SAMPLE_SIZE,
    DataValidationMode,
    DataValidationStatus,
    DataValidatorKey,
    EntityDataValidationResult,
    EntityDataValidationStatus,
    ValidationCategory,
    ValidationError,
    ValidationPriority,
    ValidationResult,
)
from backend.app.services.identity_override_guard import IdentityOverrideGuard, IdentityOverrideGuardError
from backend.app.services.project_data_provider_service import (
    FIXED_PROVIDER_ENTITY,
    FIXED_PROVIDER_FIELD_PREFIX,
    FIXED_PROVIDER_KEY,
    FIXED_PROVIDER_PUBLIC_ID,
    ProjectDataProviderError,
    ProjectDataProviderService,
)
from backend.app.services.project_provider_binding_service import ProjectProviderBindingService
from backend.app.services.project_service import ProjectService, get_project_service
from backend.app.services.shapeshift_service import ShapeShiftService
from ingesters.sead_change_request.contracts import FIXED_PROVIDER_TARGET_TABLE
from src.configuration import resolve_directives
from src.model import ShapeShiftProject
from src.sidecars.expectations import load_expectations_sidecar
from src.specifications import CompositeProjectSpecification, SpecificationIssue
from src.validation_messages import format_validation_message_with_context
from src.validators.data_validators import DataValidationIssue

if TYPE_CHECKING:
    from backend.app.validators.data_validation_orchestrator import DataFetchStrategy, DataValidationOrchestrator

# pylint: disable=unused-argument


def _direct_fk_target_model_error(project: Project, reason: str) -> ValidationResult | None:
    """Return a validation error when direct FK values have no resolved target model."""
    entities = getattr(project, "entities", {})
    if not isinstance(entities, dict):
        return None

    source_entities = [
        entity_name
        for entity_name, entity_cfg in entities.items()
        if isinstance(entity_cfg, dict)
        and isinstance(entity_cfg.get("foreign_key_value_sources"), dict)
        and entity_cfg["foreign_key_value_sources"]
    ]
    if not source_entities:
        return None

    sorted_entities = sorted(source_entities)
    entity_list = ", ".join(sorted_entities)
    error = ValidationError(
        severity="error",
        entity=sorted_entities[0],
        field="metadata.target_model",
        message=(
            f"Project entity declaration(s) {entity_list} use foreign_key_value_sources, " f"but the target model is unavailable: {reason}"
        ),
        code="DIRECT_FK_TARGET_MODEL_UNAVAILABLE",
        suggestion="Configure a readable target model in metadata.target_model and verify its referenced file exists.",
        category=ValidationCategory.CONFORMANCE,
    )
    return ValidationResult(is_valid=False, errors=[error])


def _project_load_warnings(project: Project) -> list[ValidationError]:
    """Convert load-time normalization messages to validation warnings."""
    return [
        ValidationError(
            severity="warning",
            message=warning,
            code="FIXED_ENTITY_VALUE_NORMALIZED",
            suggestion="The project file is updated the next time you open and save the named entity.",
            category=ValidationCategory.STRUCTURAL,
        )
        for warning in getattr(project, "load_warnings", [])
    ]


def _project_preparation_issue(error: Exception, category: ValidationCategory) -> ValidationError:
    """Convert a project preparation exception to an actionable validation issue."""
    if isinstance(error, FileNotFoundError):
        error_code = "PROJECT_REFERENCE_NOT_FOUND"
        suggestion = "Check that every referenced include and target-model file exists and is readable."
    elif isinstance(error, DomainException):
        error_code = error.code
        suggestion = "; ".join(error.tips) or "Correct the project configuration and retry validation."
    else:
        error_code = "PROJECT_PREPARATION_FAILED"
        suggestion = "Review the project configuration and its referenced files, then retry validation."

    context = getattr(error, "context", {})
    if not isinstance(context, dict):
        context = {}

    return ValidationError(
        severity="error",
        entity=context.get("entity") or getattr(error, "entity_name", None),
        message=getattr(error, "message", str(error)),
        code=error_code,
        suggestion=suggestion,
        category=category,
        metadata={"exception_type": type(error).__name__, **context},
    )


def _preparation_failure_result(
    error: Exception,
    *,
    category: ValidationCategory,
    project: Project,
    validation_mode: DataValidationMode | None = None,
    entity_names: list[str] | None = None,
    warnings: list[ValidationError] | None = None,
) -> ValidationResult:
    """Return a failed validation result when project preparation cannot complete."""
    issue = _project_preparation_issue(error, category)
    entity_statuses: dict[str, EntityDataValidationResult] = {}
    if validation_mode is not None:
        names = entity_names if entity_names is not None else list(getattr(project, "entities", {}))
        entity_statuses = {
            name: EntityDataValidationResult(status=EntityDataValidationStatus.FAILED, reason=issue.message) for name in names
        }

    return ValidationResult(
        is_valid=False,
        errors=[issue],
        warnings=warnings or [],
        validation_mode=validation_mode,
        status=DataValidationStatus.FAILED if validation_mode is not None else None,
        status_reason=issue.message if validation_mode is not None else _structure_not_checked(issue.message),
        entity_statuses=entity_statuses,
    )


def _target_model_not_compared(errors: list[ValidationError], warnings: list[ValidationError]) -> ValidationResult:
    """Return the result of a target-model check that stopped before the project was compared with its target model.

    Sets no status, because the Validate tab shows a result with a status as a data validation run.
    """
    reason = f"The project was not compared with its target model: {errors[0].message}"
    return ValidationResult(is_valid=False, errors=errors, warnings=warnings, status_reason=reason)


def _structure_not_checked(cause: str) -> str:
    """Return the reason for the result of a structural check that stopped before the configuration was checked."""
    return f"The configuration was not checked: {cause}"


def _unfinished_run_errors(
    status: DataValidationStatus,
    status_reason: str | None,
    entity_statuses: dict[str, EntityDataValidationResult],
    reported_errors: list[ValidationError],
) -> list[ValidationError]:
    """Return errors for a data-validation run that did not complete.

    Without them a failed run can have an empty error list, which a reader of the error
    count takes as a pass. Returns one error for each failed entity that has none yet.
    Entities that failed for the same reason share one error without an entity name. A run
    that did not complete and has no error at all gets one error with the run's reason.
    """
    if status == DataValidationStatus.COMPLETED:
        return []

    reported_entities: set[str | None] = {error.entity for error in reported_errors}
    entities_by_reason: dict[str, list[str]] = {}
    for name, outcome in entity_statuses.items():
        if outcome.status == EntityDataValidationStatus.FAILED and name not in reported_entities:
            entities_by_reason.setdefault(outcome.reason or status_reason or "No reason was reported.", []).append(name)

    def error(entity: str | None, message: str) -> ValidationError:
        return ValidationError(
            severity="error",
            entity=entity,
            field=None,
            message=message,
            code="DATA_VALIDATION_NOT_RUN",
            category=ValidationCategory.DATA,
            priority=ValidationPriority.HIGH,
        )

    errors: list[ValidationError] = [
        (
            error(names[0], f"Data validation could not check entity '{names[0]}': {reason}")
            if len(names) == 1
            else error(None, f"Data validation could not check {len(names)} entities: {reason}")
        )
        for reason, names in entities_by_reason.items()
    ]
    if not errors and not reported_errors:
        errors.append(error(None, f"Data validation did not complete: {status_reason or 'No reason was reported.'}"))
    return errors


class TargetRowChecker(Protocol):
    """Checks whether the target database has a row with the given column values."""

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        """Return True when one or more rows of the table match every filter value."""
        ...


def _default_target_row_checker() -> TargetRowChecker | None:
    """Return a checker for the configured ingestion target database, or None when none is configured.

    Uses the same ``INGEST_TARGET_*`` settings as project ingestion, so validation checks the
    database that a later Change Request ingestion checks.
    """
    settings = get_settings()
    if not settings.INGEST_TARGET_HOST or not settings.INGEST_TARGET_DBNAME or not settings.INGEST_TARGET_USER:
        return None

    # Imported here: the ingester runtime pulls in the SIMS client and ingester modules.
    from backend.app.services.ingester_runtime import (  # pylint: disable=import-outside-toplevel
        SeadChangeRequestTargetCollisionChecker,
    )

    return SeadChangeRequestTargetCollisionChecker(
        host=settings.INGEST_TARGET_HOST,
        port=settings.INGEST_TARGET_PORT,
        dbname=settings.INGEST_TARGET_DBNAME,
        user=settings.INGEST_TARGET_USER,
    )


class ValidationService:
    """Service for validating projects using existing specifications."""

    def __init__(
        self,
        data_orchestrator_factory: Callable[[], "DataValidationOrchestrator"] | None = None,
        project_provider_binding_service: ProjectProviderBindingService | None = None,
        project_data_provider_service: ProjectDataProviderService | None = None,
        target_row_checker_factory: Callable[[], TargetRowChecker | None] | None = None,
    ) -> None:
        """
        Initialize validation service.

        Args:
            data_orchestrator_factory: Optional factory function to create DataValidationOrchestrator.
                                      If None, uses default factory (lazy import to avoid circular dependency).
            target_row_checker_factory: Optional factory for the checker that looks up the fixed data provider
                                      row in the target database. If None, uses the ``INGEST_TARGET_*`` settings.
                                      A factory that returns None means no target database is configured.
        """
        self._data_orchestrator_factory = data_orchestrator_factory
        self._project_provider_binding_service = project_provider_binding_service or ProjectProviderBindingService()
        self._project_data_provider_service = project_data_provider_service or ProjectDataProviderService(
            binding_service=self._project_provider_binding_service
        )
        self._target_row_checker_factory = target_row_checker_factory or _default_target_row_checker

    async def validate_project_data(
        self,
        project_name: str,
        entity_names: list[str] | None = None,
        validation_mode: DataValidationMode = DataValidationMode.COMPLETE,
        validators: Sequence[DataValidatorKey] | None = None,
        sample_size: int = DEFAULT_SAMPLE_SIZE,
    ) -> ValidationResult:
        """
        Run data-aware validation on project.

        Args:
            project_name: Project name
            entity_names: Optional list of entity names to validate (None = all)
            validation_mode: Validation mode (default: COMPLETE):
                - COMPLETE: full normalization, aborts when any entity cannot be produced
                - SAMPLE: preview data, one preview fetch per entity; foreign-key warnings from
                  truncated samples can name values that exist outside the sample
                - SINGLE_PASS: full normalization from one project-wide pass, reporting each
                  entity that cannot be produced and skipping only its dependents
            validators: Selectable data checks to run; None runs every selectable check.
            sample_size: Largest number of rows read for each entity in SAMPLE mode. The other
                modes always read all rows.

        Returns:
            ValidationResult with data validation errors and warnings
        """
        use_full_data = validation_mode == DataValidationMode.COMPLETE
        use_single_pass = validation_mode == DataValidationMode.SINGLE_PASS
        logger.debug(f"Running data validation for project: {project_name} (mode={validation_mode.value})")

        # Load and resolve project (convert directives to concrete values)
        project_service: ProjectService = get_project_service()
        api_project: Project = project_service.load_project(project_name)

        structural_result = self.validate_project(api_project.model_dump(mode="python"), source_path=api_project.filename)
        load_warnings = _project_load_warnings(api_project)
        load_errors: list[ValidationError] = list(getattr(api_project, "load_errors", []))
        if structural_result.errors or load_errors:
            errors = load_errors + structural_result.errors
            status = DataValidationStatus.FAILED if load_errors else DataValidationStatus.SKIPPED
            status_reason = (
                f"Project preparation failed: {load_errors[0].message}"
                if load_errors
                else f"Structural errors prevent data validation for this project: {structural_result.errors[0].message}"
            )
            logger.warning(f"Data validation skipped for '{project_name}': {status_reason}")
            entity_status = EntityDataValidationStatus.FAILED if load_errors else EntityDataValidationStatus.SKIPPED
            entity_statuses = {
                name: EntityDataValidationResult(status=entity_status, reason=status_reason)
                for name in (entity_names if entity_names is not None else list(api_project.entities))
            }
            return ValidationResult(
                is_valid=False,
                errors=errors,
                warnings=load_warnings + structural_result.warnings,
                info=structural_result.info,
                validation_mode=validation_mode,
                status=status,
                status_reason=status_reason,
                entity_statuses=entity_statuses,
            )

        try:
            core_project: ShapeShiftProject = ProjectMapper.to_core(api_project)
        except (DomainException, FileNotFoundError, ValueError) as error:
            logger.exception("Could not prepare project '{}' for data validation", project_name)
            return _preparation_failure_result(
                error,
                category=ValidationCategory.STRUCTURAL,
                project=api_project,
                validation_mode=validation_mode,
                entity_names=entity_names,
                warnings=load_warnings,
            )

        # Use injected factory or default factory
        if self._data_orchestrator_factory:
            orchestrator = self._data_orchestrator_factory()
        else:
            # Default factory - import here to avoid circular dependency
            from backend.app.services.shapeshift_service import (  # pylint: disable=import-outside-toplevel
                get_shapeshift_service,
            )
            from backend.app.validators.data_validation_orchestrator import (  # pylint: disable=import-outside-toplevel
                DataValidationOrchestrator,
                FullDataFetchStrategy,
                PreviewDataFetchStrategy,
                SinglePassDataFetchStrategy,
            )

            # Use shared singleton cache (not a new instance)
            shapeshift_service: ShapeShiftService = get_shapeshift_service()

            # Create appropriate strategy based on the requested validation mode
            fetch_strategy: DataFetchStrategy
            if use_full_data:
                fetch_strategy = FullDataFetchStrategy(project_service)
            elif use_single_pass:
                fetch_strategy = SinglePassDataFetchStrategy(shapeshift_service)
            else:
                fetch_strategy = PreviewDataFetchStrategy(shapeshift_service, limit=sample_size)

            # Inject strategy into orchestrator
            orchestrator = DataValidationOrchestrator(fetch_strategy=fetch_strategy)

        # Orchestrator returns domain issues - convert to API errors
        issues_list: list[DataValidationIssue] = await orchestrator.validate_all_entities(
            core_project=core_project,
            project_name=project_name,
            entity_names=entity_names,
            validators=validators,
        )

        errors_list: list[ValidationError] = [ValidationMapper.to_api_error(issue) for issue in issues_list]
        errors_list += await self._provider_row_target_issues(api_project, core_project, entity_names)

        errors: list[ValidationError] = [e for e in errors_list if e.severity == "error"]
        errors += _unfinished_run_errors(orchestrator.status, orchestrator.status_reason, orchestrator.entity_statuses, errors)
        warnings: list[ValidationError] = load_warnings + structural_result.warnings + [e for e in errors_list if e.severity == "warning"]
        info: list[ValidationError] = structural_result.info + [e for e in errors_list if e.severity == "info"]

        result = ValidationResult(
            is_valid=len(errors) == 0 and orchestrator.status == DataValidationStatus.COMPLETED,
            errors=errors,
            warnings=warnings,
            info=info,
            error_count=len(errors),
            warning_count=len(warnings),
            validation_mode=validation_mode,
            status=orchestrator.status,
            status_reason=orchestrator.status_reason,
            entity_statuses=orchestrator.entity_statuses,
        )

        logger.info(
            f"Data validation run finished: status={orchestrator.status.value}, "
            f"{result.error_count} errors, {result.warning_count} warnings"
        )

        return result

    def validate_project(self, project_cfg: dict[str, Any], *, source_path: str | None = None) -> ValidationResult:
        """
        Validate project using CompositeConfigSpecification.

        Args:
            project_cfg: Configuration dictionary with entities and options (will be resolved)

        Returns:
            ValidationResult with errors and warnings. status_reason says why when a directive stopped the check
            before the configuration was checked, and is None otherwise.
        """
        logger.debug("Validating project")
        provider_errors = self._project_provider_binding_service.validation_errors((project_cfg or {}).get("metadata"))

        # Resolve directives before validation (Core layer requirement)
        # Specifications expect fully resolved config

        try:
            settings = get_settings()
            project_name: str = str(((project_cfg or {}).get("metadata") or {}).get("name") or "")

            # Same folder and environment variable limits as when the project is mapped to run.
            project_cfg = resolve_directives(
                project_cfg,
                source_path=source_path,
                env_prefix=settings.env_prefix,
                runtime_root=settings.application_root,
                try_without_prefix=True,
                allowed_roots=ProjectMapper.directive_roots(ProjectMapper.project_folder(project_name, source_path)),
                allowed_vars=settings.resolver_allowed_env_vars,
            )
        except ValueError as e:
            return ValidationResult(
                is_valid=False,
                errors=provider_errors
                + [
                    ValidationError(
                        severity="error",
                        entity=None,
                        field=None,
                        message=str(e),
                        code="CONFIG_DIRECTIVE_REFUSED",
                        suggestion="Use files in the project folder or a shared data folder.",
                    )
                ],
                status_reason=_structure_not_checked(str(e)),
                error_count=len(provider_errors) + 1,
            )
        except FileNotFoundError as e:
            # Missing /@load file should be reported as a normal validation error,
            # not as a 500 internal server error.
            return ValidationResult(
                is_valid=False,
                errors=provider_errors
                + [
                    ValidationError(
                        severity="error",
                        entity=None,
                        field=None,
                        message=str(e),
                        code="CONFIG_INCLUDE_NOT_FOUND",
                        suggestion="Ensure the referenced include file exists and the path is relative to the project YAML file.",
                    )
                ],
                status_reason=_structure_not_checked(str(e)),
            )

        expectations_sidecar = load_expectations_sidecar(source_path)
        specification = CompositeProjectSpecification(project_cfg, expectations_sidecar=expectations_sidecar)
        specification.is_satisfied_by()
        provider_errors = provider_errors + self._data_provider_errors(project_cfg, provider_errors)
        validation_errors = [self._map_issue(error) for error in specification.errors] + provider_errors

        result = ValidationResult(
            is_valid=not validation_errors,
            errors=validation_errors,
            warnings=[self._map_issue(warning) for warning in specification.warnings],
            error_count=len(specification.errors),
            warning_count=len(specification.warnings),
        )

        if result.is_valid:
            logger.info("Configuration validation passed")
        else:
            error_count: int = len(specification.errors)
            warning_count: int = len(specification.warnings)
            parts = []
            if error_count > 0:
                parts.append(f"{error_count} error(s)")
            if warning_count > 0:
                parts.append(f"{warning_count} warning(s)")
            logger.warning(f"Configuration validation failed with {', '.join(parts)}")

        return result

    def _data_provider_errors(self, project_cfg: dict[str, Any], binding_errors: list[ValidationError]) -> list[ValidationError]:
        """Return fixed provider-row errors for a project that already has a registered pair.

        A project without a complete, registered provider-schema pair keeps receiving only
        the binding errors from the first check. The fixed-row rule therefore applies to
        bound projects and stays independent of any live target-database call.
        """
        if binding_errors:
            return []
        return self._project_data_provider_service.fixed_row_errors(project_cfg)

    async def _provider_row_target_issues(
        self,
        api_project: Project,
        core_project: ShapeShiftProject,
        entity_names: list[str] | None,
    ) -> list[ValidationError]:
        """Return issues when the fixed data provider row does not identify one SEAD provider row.

        Looks up ``tbl_data_providers`` for a row with both the declared ``data_provider_id`` and
        ``data_provider_code``, as Change Request ingestion does before it builds a package. Runs when
        the whole project is validated or ``data_provider`` is among the requested entities, and skips
        projects whose provider row structural validation already rejects.

        Returns an error when no SEAD row matches, an info item when no target database is configured,
        and a warning when the target database cannot be reached. Does not write to the database.
        """
        if entity_names is not None and FIXED_PROVIDER_ENTITY not in entity_names:
            return []

        metadata = api_project.metadata
        provider_code = getattr(metadata, "data_provider_code", None) if metadata is not None else None
        if not isinstance(provider_code, str) or not provider_code.strip():
            return []

        try:
            fixed_row = self._project_data_provider_service.require_fixed_row(core_project, provider_code.strip())
        except ProjectDataProviderError:
            # Structural validation reports an unusable provider row; there is no ID and code to look up.
            return []

        field = f"{FIXED_PROVIDER_FIELD_PREFIX}.values"
        checker = self._target_row_checker_factory()
        if checker is None:
            return [
                ValidationError(
                    severity="info",
                    entity=FIXED_PROVIDER_ENTITY,
                    field=field,
                    message="The data provider row was not checked against SEAD because no ingestion target database is configured.",
                    code="PROJECT_DATA_PROVIDER_NOT_CHECKED",
                    category=ValidationCategory.DATA,
                    priority=ValidationPriority.LOW,
                )
            ]

        filters: dict[str, object] = {
            FIXED_PROVIDER_PUBLIC_ID: fixed_row.data_provider_id,
            FIXED_PROVIDER_KEY: fixed_row.data_provider_code,
        }
        try:
            exists = await checker.row_exists(FIXED_PROVIDER_TARGET_TABLE, filters)
        except (psycopg.Error, OSError):
            logger.exception("Could not check the fixed data provider row against the target database")
            return [
                ValidationError(
                    severity="warning",
                    entity=FIXED_PROVIDER_ENTITY,
                    field=field,
                    message="The data provider row could not be checked against SEAD because the target database is unavailable.",
                    code="PROJECT_DATA_PROVIDER_NOT_CHECKED",
                    category=ValidationCategory.DATA,
                    priority=ValidationPriority.MEDIUM,
                )
            ]

        if exists:
            return []
        return [
            ValidationError(
                severity="error",
                entity=FIXED_PROVIDER_ENTITY,
                field=field,
                message=(
                    f"No SEAD data provider row has {FIXED_PROVIDER_PUBLIC_ID} {fixed_row.data_provider_id} "
                    f"and {FIXED_PROVIDER_KEY} '{fixed_row.data_provider_code}'."
                ),
                code="PROJECT_DATA_PROVIDER_NOT_IN_TARGET",
                suggestion=(
                    f"Set {FIXED_PROVIDER_PUBLIC_ID} to the ID of the '{fixed_row.data_provider_code}' row in "
                    f"{FIXED_PROVIDER_TARGET_TABLE}, or add that row to SEAD through a change request."
                ),
                category=ValidationCategory.DATA,
                priority=ValidationPriority.HIGH,
            )
        ]

    def _map_issue(self, issue: SpecificationIssue) -> ValidationError:
        """Parse error message to extract entity and field information."""
        field_name = issue.entity_field or issue.column_name
        message = issue.message
        branch_name = issue.kwargs.get("branch_name")
        branch_source = issue.kwargs.get("branch_source")

        if field_name and field_name.startswith("extra_columns"):
            message = format_validation_message_with_context(
                message=message,
                entity=issue.entity_name,
                field=field_name,
                expression=issue.kwargs.get("expression"),
            )

        code = issue.kwargs.get("code")
        if code is None:
            excluded_metadata = {"field", "column", "branch_name", "branch_source", "expression"}
            fallback_values = [str(v) for k, v in issue.kwargs.items() if k not in excluded_metadata]
            code = ", ".join(fallback_values)

        return ValidationError(
            severity=issue.severity,  # type: ignore[arg-type]
            entity=issue.entity_name,
            branch_name=branch_name,
            branch_source=branch_source,
            field=field_name,
            message=message,
            code=code,
        )

    def validate_entity(self, project: Project, entity_name: str) -> ValidationResult:
        """
        Validate a single entity within a project.

        Args:
            project: Project object
            entity_name: Name of entity to validate

        Returns:
            ValidationResult with errors and warnings for this entity. status_reason says why when an error in the
            project stopped the check before the entity was checked, and is None otherwise.
        """

        load_warnings = _project_load_warnings(project)
        load_errors: list[ValidationError] = list(getattr(project, "load_errors", []))
        if load_errors:
            issues = [error for error in load_errors if error.entity == entity_name or error.entity is None]
            if not issues:
                issues = load_errors
            return ValidationResult(
                is_valid=False, errors=issues, warnings=load_warnings, status_reason=_structure_not_checked(issues[0].message)
            )

        try:
            core_project: ShapeShiftProject = ProjectMapper.to_core(project)
        except (DomainException, FileNotFoundError, ValueError) as error:
            logger.exception("Could not prepare project '{}' for entity validation", project.metadata.name if project.metadata else "")
            return _preparation_failure_result(
                error,
                category=ValidationCategory.STRUCTURAL,
                project=project,
                warnings=load_warnings,
            )

        result: ValidationResult = self.validate_project(core_project.cfg, source_path=project.filename)

        # Filter to only errors/warnings for this entity
        entity_errors: list[ValidationError] = [e for e in result.errors if e.entity == entity_name or e.entity is None]
        entity_warnings: list[ValidationError] = load_warnings + [w for w in result.warnings if w.entity == entity_name or w.entity is None]

        return ValidationResult(
            is_valid=len(entity_errors) == 0, errors=entity_errors, warnings=entity_warnings, status_reason=result.status_reason
        )

    def validate_target_model(self, project_name: str, *, project: Project | None = None) -> ValidationResult:
        """
        Run target-model conformance validation for a project.

        Loads the saved project unless one is given, resolves it to the core model (which
        expands any @load: reference in metadata.target_model), then runs
        TargetModelConformanceValidator against the resolved spec.

        If the project has no metadata.target_model, returns an empty valid result.

        Args:
            project_name: Project name to validate.
            project: A version of this project in memory, such as one with unsaved changes. It is checked instead of
                the saved one, and is not changed.

        Returns:
            ValidationResult with conformance issues grouped by severity.
            is_valid is True only when there are zero conformance errors.
            status_reason says why when the project was not compared with a target model, and is None otherwise.
        """
        from backend.app.validators.target_model_validator import TargetModelValidator  # pylint: disable=import-outside-toplevel

        project_service: ProjectService = get_project_service()
        api_project: Project = project_service.load_project(project_name) if project is None else project
        load_warnings = _project_load_warnings(api_project)
        load_errors: list[ValidationError] = list(getattr(api_project, "load_errors", []))
        if load_errors:
            return _target_model_not_compared(load_errors, load_warnings)

        project_metadata = getattr(api_project, "metadata", None)
        identity_overrides = getattr(project_metadata, "identity_overrides", None) if project_metadata else None
        try:
            core_project: ShapeShiftProject = ProjectMapper.to_core(api_project, validate_mapping_sidecar=not bool(identity_overrides))
        except (DomainException, FileNotFoundError, ValueError) as error:
            logger.exception("Could not prepare project '{}' for target-model validation", project_name)
            direct_fk_result = _direct_fk_target_model_error(api_project, "the configured target model could not be loaded")
            if direct_fk_result is not None:
                return _target_model_not_compared(direct_fk_result.errors, load_warnings)
            if isinstance(error, FileNotFoundError):
                issue = ValidationError(
                    severity="error",
                    field="metadata.target_model",
                    message=f"Target-model validation could not load a configured project reference: {error}",
                    code="TARGET_MODEL_LOAD_FAILED",
                    suggestion="Check that the configured @load: file exists and is readable from the project directory.",
                    category=ValidationCategory.CONFORMANCE,
                )
                return _target_model_not_compared([issue], load_warnings)
            return _target_model_not_compared([_project_preparation_issue(error, ValidationCategory.CONFORMANCE)], load_warnings)

        if identity_overrides:
            try:
                IdentityOverrideGuard(project_service, project_service.projects_dir).validate_saved_state(
                    project_name,
                    project_service._resolve_project_file_path(project_name),
                    identity_overrides,
                )
            except IdentityOverrideGuardError as exc:
                issue = ValidationError(
                    severity="error",
                    entity=exc.entity,
                    field="metadata.identity_overrides",
                    message=str(exc),
                    code="IDENTITY_OVERRIDE_STATE_CONFLICT",
                    suggestion="Resolve or remove the saved reconciliation state before enabling this override.",
                    category=ValidationCategory.CONFORMANCE,
                    priority=ValidationPriority.HIGH,
                )
                return _target_model_not_compared([issue], load_warnings)

        target_model_data: dict | None = core_project.metadata.target_model

        if not target_model_data or not isinstance(target_model_data, dict):
            logger.debug(f"Project '{project_name}' has no resolved target_model — skipping conformance")
            direct_fk_result = _direct_fk_target_model_error(api_project, "metadata.target_model is missing or unresolved")
            if direct_fk_result is not None:
                return _target_model_not_compared(direct_fk_result.errors, load_warnings)
            project_metadata = getattr(api_project, "metadata", None)
            configured_target_model = getattr(project_metadata, "target_model", None)
            if configured_target_model is None:
                return ValidationResult(
                    is_valid=True,
                    warnings=load_warnings,
                    status_reason="The project has no target model: metadata.target_model is not set.",
                )
            is_load_reference = isinstance(configured_target_model, str) and configured_target_model.lstrip().startswith("@load:")
            issue = ValidationError(
                severity="error",
                field="metadata.target_model",
                message=(
                    "The configured target-model reference could not be loaded."
                    if is_load_reference
                    else "The configured target model is missing or could not be resolved."
                ),
                code="TARGET_MODEL_LOAD_FAILED" if is_load_reference else "TARGET_MODEL_UNAVAILABLE",
                suggestion=(
                    "Check that the configured @load: file exists and is readable from the project directory."
                    if is_load_reference
                    else "Set metadata.target_model to a valid inline model or a readable @load: file."
                ),
                category=ValidationCategory.CONFORMANCE,
            )
            return _target_model_not_compared([issue], load_warnings)

        logger.debug(f"Running target-model conformance for project: {project_name}")
        issues: list[ValidationError] = TargetModelValidator().validate(target_model_data, core_project)

        errors: list[ValidationError] = [issue for issue in issues if issue.severity == "error"]
        warnings: list[ValidationError] = [issue for issue in issues if issue.severity == "warning"]
        info: list[ValidationError] = [issue for issue in issues if issue.severity == "info"]

        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=load_warnings + warnings,
            info=info,
        )


# Singleton instance
_validation_service: ValidationService | None = None  # pylint: disable=invalid-name


def get_validation_service() -> ValidationService:
    """Get singleton ValidationService instance."""
    global _validation_service  # pylint: disable=global-statement
    if _validation_service is None:
        _validation_service = ValidationService()
    return _validation_service
