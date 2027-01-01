"""API endpoints for validation and dependency analysis."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger

from backend.app.authorization.dependencies import require_project
from backend.app.authorization.models import Action, AuthorizedResource
from backend.app.models.fix import FixResult, FixSuggestion
from backend.app.models.project import Project
from backend.app.models.validation import (
    DATA_VALIDATOR_KEYS,
    DEFAULT_SAMPLE_SIZE,
    MAX_SAMPLE_SIZE,
    DataValidationMode,
    DataValidatorKey,
    ValidationError,
    ValidationResult,
)
from backend.app.services.auto_fix_service import AutoFixService
from backend.app.services.dependency_service import DependencyGraph, DependencyService, get_dependency_service
from backend.app.services.project_service import ProjectService, get_project_service
from backend.app.services.validation_service import ValidationService, get_validation_service
from backend.app.utils.error_handlers import handle_endpoint_errors

router = APIRouter()


def _parse_validator_keys(value: str | None) -> list[DataValidatorKey] | None:
    """Parse the optional comma-separated selectable-check list.

    Args:
        value: Raw query value. Omitted means every selectable check runs; an
            empty string means none of them run.

    Returns:
        The requested checks, or ``None`` when the caller did not choose.

    Raises:
        HTTPException: 422 when a name is not a selectable check.
    """
    if value is None:
        return None

    requested: list[str] = [item.strip() for item in value.split(",") if item.strip()]
    unknown: list[str] = [item for item in requested if item not in DATA_VALIDATOR_KEYS]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=(f"Unknown validator key(s): {', '.join(unknown)}. " f"Selectable checks are: {', '.join(DATA_VALIDATOR_KEYS)}."),
        )

    return [item for item in DATA_VALIDATOR_KEYS if item in requested]


@router.post("/projects/{name}/validate/data", response_model=ValidationResult)
@handle_endpoint_errors
async def validate_project_data(
    name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    entity_names: list[str] | None = None,
    validation_mode: DataValidationMode = DataValidationMode.COMPLETE,
    validators: str | None = None,
    sample_size: int = Query(
        default=DEFAULT_SAMPLE_SIZE, ge=1, le=MAX_SAMPLE_SIZE, description="Largest number of rows read for each entity in SAMPLE mode"
    ),
) -> ValidationResult:
    """
    Run data-aware validation on project.

    This validates actual data (not just project structure):
    - Checks configured columns exist in data
    - Verifies natural keys are unique
    - Confirms entities return data
    - Validates foreign key data integrity

    Args:
        name: Project name
        entity_names: Optional list of entity names to validate, sent as the JSON request body (None = all entities)
        validation_mode: Validation mode (default: COMPLETE):
            - COMPLETE: Full validation using complete normalized dataset (slower but comprehensive)
            - SAMPLE: Fast validation using preview samples (up to ``sample_size`` rows per entity); foreign-key
              warnings from sample data can name values that exist outside the sample
            - SINGLE_PASS: Full validation from one project-wide normalization pass; entities that
              cannot be produced are reported individually and only their dependents are skipped
        validators: Optional comma-separated selectable checks to run. Omit to run every
            selectable check. An empty string runs none of them. Foreign-key checks always run.
        sample_size: Largest number of rows read for each entity in SAMPLE mode. Ignored in the other modes.

    Returns:
        Validation result with data-specific errors and warnings

    Raises:
        HTTPException: 422 when ``validators`` names a check that is not selectable.
    """
    validation_service: ValidationService = get_validation_service()
    result: ValidationResult = await validation_service.validate_project_data(
        authorized_project.resource.locator,
        entity_names,
        validation_mode=validation_mode,
        validators=_parse_validator_keys(validators),
        sample_size=sample_size,
    )

    logger.info(
        f"Data validation for '{name}' completed (mode={validation_mode.value}): "
        f"valid={result.is_valid}, errors={result.error_count}, warnings={result.warning_count}"
    )
    return result


@router.post("/projects/{name}/entities/{entity_name}/validate", response_model=ValidationResult)
@handle_endpoint_errors
async def validate_entity(
    name: str,
    entity_name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
) -> ValidationResult:
    """
    Validate specific entity within a project (structural validation only).

    Args:
        name: Project name
        entity_name: Entity name to validate

    Returns:
        Validation result with entity-specific errors and warnings
    """

    project_service: ProjectService = get_project_service()
    validation_service: ValidationService = get_validation_service()

    project: Project = project_service.load_project(authorized_project.resource.locator)
    result: ValidationResult = validation_service.validate_entity(project, entity_name)

    logger.info(f"Validated entity '{entity_name}' in project '{name}': " f"valid={result.is_valid}, errors={result.error_count}")

    return result


@router.post("/projects/{name}/validate/target-model", response_model=ValidationResult)
@handle_endpoint_errors
async def validate_target_model(
    name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
) -> ValidationResult:
    """
    Run target-model conformance validation for a project.

    Checks that the project's entities conform to the target model specification
    declared in ``metadata.target_model``.  If the project has no target model,
    returns an empty valid result.

    Args:
        name: Project name

    Returns:
        Validation result with conformance issues grouped by severity.
        ``is_valid`` is True when there are zero conformance issues.
    """
    validation_service: ValidationService = get_validation_service()
    result: ValidationResult = validation_service.validate_target_model(authorized_project.resource.locator)

    logger.info(f"Target-model conformance for '{name}': valid={result.is_valid}, errors={result.error_count}")
    return result


@router.get("/projects/{name}/dependencies")
@handle_endpoint_errors
async def get_dependencies(
    name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
) -> dict[str, Any]:
    """
    Get dependency graph for configuration.

    Analyzes entity dependencies including:
    - Source dependencies
    - Explicit depends_on declarations
    - Foreign key relationships

    Args:
        name: Project name

    Returns:
        Dependency graph with nodes, edges, cycles, and topological order
    """
    project_service: ProjectService = get_project_service()
    dependency_service: DependencyService = get_dependency_service()

    project: Project = project_service.load_project(authorized_project.resource.locator)
    graph: DependencyGraph = dependency_service.analyze_dependencies(project)
    logger.debug(f"Retrieved dependency graph for '{name}': " f"{len(graph['nodes'])} nodes, {len(graph['edges'])} edges")

    return dict(graph)


@router.post("/projects/{name}/dependencies/check")
@handle_endpoint_errors
async def check_dependencies(
    name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
) -> dict[str, Any]:
    """
    Check for circular dependencies in project.

    Args:
        name: Project name

    Returns:
        Dictionary with has_cycles flag, list of cycles, and cycle count
    """
    project_service: ProjectService = get_project_service()
    dependency_service: DependencyService = get_dependency_service()

    project: Project = project_service.load_project(authorized_project.resource.locator)
    result = dependency_service.check_circular_dependencies(project)

    logger.info(f"Checked circular dependencies for '{name}': " f"has_cycles={result['has_cycles']}, cycles={result['cycle_count']}")

    return result


@router.post("/projects/{name}/fixes/preview")
@handle_endpoint_errors
async def preview_fixes(
    name: str,  # pylint: disable=unused-argument
    errors: list[dict[str, Any]],
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
) -> dict[str, Any]:
    """
    Preview automatic fixes for validation errors.

    Args:
        name: Project name
        errors: List of validation errors to generate fixes for

    Returns:
        Preview of fixes that would be applied
    """

    project_service: ProjectService = get_project_service()
    auto_fix_service = AutoFixService(project_service)

    validation_errors: list[ValidationError] = [ValidationError(**error) for error in errors]
    suggestions: list[FixSuggestion] = auto_fix_service.generate_fix_suggestions(validation_errors)
    preview: dict[str, Any] = await auto_fix_service.preview_fixes(authorized_project.resource.locator, suggestions)

    return preview


@router.post("/projects/{name}/fixes/apply")
@handle_endpoint_errors
async def apply_fixes(
    name: str,
    errors: list[dict[str, Any]],
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
) -> dict[str, Any]:
    """
    Apply automatic fixes to project.

    This will:
    1. Create a backup of the project
    2. Apply suggested fixes
    3. Save the updated project
    4. Return the result

    Args:
        name: Project name
        errors: List of validation errors to fix

    Returns:
        Result of applying fixes including backup path
    """

    project_service: ProjectService = get_project_service()
    auto_fix_service = AutoFixService(project_service)

    validation_errors: list[ValidationError] = [ValidationError(**error) for error in errors]
    suggestions: list[FixSuggestion] = auto_fix_service.generate_fix_suggestions(validation_errors)
    result: FixResult = await auto_fix_service.apply_fixes(authorized_project.resource.locator, suggestions)

    if result.success:
        logger.info(f"Applied {result.fixes_applied} fixes to '{name}', backup at {result.backup_path}")
    else:
        logger.warning(f"Failed to apply fixes to '{name}': {result.errors}")

    return result.model_dump()
