"""API endpoints for entity reconciliation."""

import asyncio
import json
from pathlib import Path
from typing import Annotated, Any

import yaml as pyyaml
from fastapi import APIRouter, Body, Depends, Query
from fastapi.params import Path as PathParam
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import ValidationError

from backend.app.authorization.dependencies import declare_authenticated_route, require_operation, require_project
from backend.app.authorization.models import Action, AuthorizedResource
from backend.app.clients.reconciliation_client import ReconciliationClient
from backend.app.core.config import settings
from backend.app.core.operation_manager import OperationProgress, operation_manager
from backend.app.core.state_manager import get_app_state_manager
from backend.app.mappers.reconciliation_mapper import ReconciliationMapper
from backend.app.models import reconciliation as api
from backend.app.services.reconciliation import ReconciliationService
from backend.app.services.reconciliation.mapping_manager import has_catalog_curated_values, has_catalog_groups, validate_catalog_version
from backend.app.utils.error_handlers import handle_endpoint_errors
from backend.app.utils.exceptions import BadRequestError, NotFoundError
from src.reconciliation import model as core

router = APIRouter()


async def get_reconciliation_service() -> ReconciliationService:
    """Dependency to get reconciliation service instance."""

    # Get reconciliation service URL from settings or use default
    service_url: Any | str = getattr(settings, "RECONCILIATION_SERVICE_URL", "http://localhost:8000")

    logger.debug(f"Using reconciliation service URL: {service_url}")

    reconciliation_client = ReconciliationClient(base_url=service_url, api_token=settings.authority_service_token)

    return ReconciliationService(config_dir=Path(settings.PROJECTS_DIR), reconciliation_client=reconciliation_client)


@router.get("/reconciliation/health")
@declare_authenticated_route
@handle_endpoint_errors
async def check_reconciliation_service_health(service: ReconciliationService = Depends(get_reconciliation_service)) -> dict:
    """
    Check if the reconciliation service is available.

    Returns:
        Status information about the reconciliation service
    """
    return await service.reconciliation_client.check_health()


@router.get("/reconciliation/manifest")
@declare_authenticated_route
@handle_endpoint_errors
async def get_reconciliation_service_manifest(service: ReconciliationService = Depends(get_reconciliation_service)) -> dict:
    """
    Get reconciliation service manifest.

    Returns:
        Full service manifest including available entity types, properties, and configuration
    """
    return await service.reconciliation_client.get_service_manifest()


@router.get("/projects/{project_name}/reconciliation")
@handle_endpoint_errors
async def get_entity_mapping_registry(
    project_name: str,  # pylint: disable=unused-argument
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """
    Get entity resolution catalog for a project.

    Returns the entity resolution catalog including entity mappings and settings.
    Maps domain model to DTO at API boundary.
    """
    # Service returns domain model
    domain_registry: core.EntityResolutionCatalog = await service.catalog_manager.load_catalog_async(authorized_project.resource.locator)

    # Map to DTO for API response
    return ReconciliationMapper.registry_to_dto(domain_registry)


@router.put("/projects/{project_name}/reconciliation")
@handle_endpoint_errors
async def update_entity_mapping_registry(
    project_name: str,  # pylint: disable=unused-argument
    recon_config: api.EntityResolutionCatalog,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """
    Update entire entity resolution catalog.

    Maps DTO to domain model at API boundary.
    """
    # Map DTO to domain model
    try:
        payload = recon_config.model_dump()
        validate_catalog_version(recon_config.version, has_catalog_curated_values(payload), has_catalog_groups(payload))
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    domain_config: core.EntityResolutionCatalog = ReconciliationMapper.registry_to_domain(recon_config)
    saved = service.replace_catalog(authorized_project.resource.locator, domain_config)
    return ReconciliationMapper.registry_to_dto(saved)


@router.put("/projects/{project_name}/reconciliation/raw")
@handle_endpoint_errors
async def update_entity_resolution_catalog_raw(
    project_name: str,  # pylint: disable=unused-argument
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    yaml_content: str = Body(..., media_type="text/plain"),
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """
    Update entity resolution catalog from raw YAML content.

    Parses the YAML content, validates it, and saves to the project's reconciliation file.
    Maps between DTO and domain at API boundary.
    """

    try:
        # Parse YAML
        config_dict = pyyaml.safe_load(yaml_content)

        if not isinstance(config_dict, dict):
            raise BadRequestError("Reconciliation catalog must be a YAML mapping")
        try:
            validate_catalog_version(config_dict.get("version"), has_catalog_curated_values(config_dict), has_catalog_groups(config_dict))
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

        catalog: api.EntityResolutionCatalog = api.EntityResolutionCatalog(**config_dict)

        # Map DTO → Domain for service
        domain_config: core.EntityResolutionCatalog = ReconciliationMapper.registry_to_domain(catalog)

        saved = service.replace_catalog(authorized_project.resource.locator, domain_config)
        return ReconciliationMapper.registry_to_dto(saved)
    except pyyaml.YAMLError as e:
        raise BadRequestError(f"Invalid YAML: {str(e)}") from e
    except ValidationError as e:
        raise BadRequestError(f"Invalid entity resolution catalog: {str(e)}") from e


@router.get("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/preview")
@handle_endpoint_errors
async def get_reconciliation_preview(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> list[dict[str, Any]]:
    """
    Get preview data for an entity with reconciliation mappings applied.

    Returns source data enriched with reconciliation status (target_id, confidence, etc.)
    """
    return await service.get_reconciliation_preview(authorized_project.resource.locator, entity_name, target_field)


@router.get(
    "/projects/{project_name}/reconciliation/{entity_name}/{target_field}/curation-options",
    response_model=api.CurationOptionsResponse,
)
@handle_endpoint_errors
async def get_reconciliation_curation_options(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.CurationOptionsResponse:
    """Return editable target-model columns for reconciliation New decisions."""
    return await service.get_curation_options(authorized_project.resource.locator, entity_name, target_field)


@router.post("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/auto-reconcile")
@handle_endpoint_errors
async def auto_reconcile_entity(
    project_name: str,
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    threshold: float = Query(0.95, ge=0.0, le=1.0),
    review_threshold: float | None = Query(None, ge=0.0, le=1.0),
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> dict[str, str]:
    """
    Start candidate matching for an entity (async with progress tracking).

    Returns an operation_id that can be used to track progress via SSE.

    Args:
        project_name: Project name
        entity_name: Entity to reconcile
        target_field: Target field to reconcile
        threshold: Legacy score threshold (does not accept candidates)
        review_threshold: Review threshold (default uses entity spec value)

    Returns:
        Dictionary with operation_id for tracking progress
    """
    # Load entity resolution catalog (service returns domain model)
    catalog: core.EntityResolutionCatalog = await service.catalog_manager.load_catalog_async(authorized_project.resource.locator)

    entity_mapping: core.EntityResolutionSet | None = catalog.get(entity_name, target_field)
    if entity_mapping is None:
        raise NotFoundError(f"No entity resolution catalog entry for entity '{entity_name}' target '{target_field}'")

    entity_mapping.metadata.update_thresholds(threshold=threshold, review_threshold=review_threshold)

    if get_app_state_manager().is_dirty(project_name):
        raise BadRequestError(f"Project '{project_name}' has unsaved changes. Save or discard changes before starting reconciliation.")

    service.catalog_manager.require_entity_business_keys(
        authorized_project.resource.locator,
        entity_name,
    )

    # Create operation for progress tracking
    operation_id: str = operation_manager.create_operation(
        operation_type="auto_reconcile",
        owner_principal_id=authorized_project.principal.principal_id,
        project_resource_id=str(authorized_project.resource.resource_id),
        total=0,
        message=f"Starting reconciliation for {entity_name}...",
        metadata={"project": project_name, "entity": entity_name, "threshold": threshold},
    )

    # Start reconciliation in background task
    async def run_reconciliation():
        try:
            await service.auto_reconcile_entity(
                project_name=authorized_project.resource.locator,
                entity_name=entity_name,
                target_field=target_field,
                entity_mapping=entity_mapping,
                operation_id=operation_id,
            )
        except Exception as e:  # pylint: disable=broad-except
            if operation_manager.is_cancelled(operation_id):
                logger.info(f"Reconciliation cancelled: {e}")
            else:
                logger.error(f"Reconciliation failed: {e}")
                operation_manager.fail_operation(operation_id, str(e))

    # Run in background
    asyncio.create_task(run_reconciliation())

    logger.info(f"Started auto-reconciliation operation {operation_id} for {entity_name}")
    return {"operation_id": operation_id, "message": f"Reconciliation started for {entity_name}"}


@router.get("/operations/{operation_id}/progress")
async def get_operation_progress(
    operation_id: str,  # pylint: disable=unused-argument
    operation_progress: Annotated[OperationProgress, Depends(require_operation(Action.READ))],
) -> dict[str, Any]:
    """
    Get current progress for an operation.

    Args:
        operation_id: Operation ID

    Returns:
        Progress information
    """
    return operation_progress.to_dict()


@router.get("/operations/{operation_id}/stream")
async def stream_operation_progress(
    operation_id: str,
    operation_progress: Annotated[OperationProgress, Depends(require_operation(Action.READ))],  # pylint: disable=unused-argument
) -> StreamingResponse:
    """
    Stream real-time progress updates via Server-Sent Events (SSE).

    Args:
        operation_id: Operation ID

    Returns:
        SSE stream of progress updates
    """

    async def event_generator():
        """Generate SSE events for operation progress."""
        try:
            while True:
                progress: OperationProgress | None = operation_manager.get_progress(operation_id)
                if not progress:
                    break

                # Send progress update as SSE event
                data: str = json.dumps(progress.to_dict())
                yield f"data: {data}\n\n"

                # Check if operation is complete
                if progress.status in ("completed", "failed", "cancelled"):
                    break

                # Wait before next update
                await asyncio.sleep(0.5)

        except asyncio.CancelledError:
            logger.debug(f"SSE stream cancelled for operation {operation_id}")
        finally:
            # Cleanup operation after stream ends
            operation_manager.cleanup_operation(operation_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )


@router.post("/operations/{operation_id}/cancel")
@handle_endpoint_errors
async def cancel_operation(
    operation_id: str,
    operation_progress: Annotated[  # pylint: disable=unused-argument
        OperationProgress, Depends(require_operation(Action.EDIT))  # pylint: disable=unused-argument
    ],
) -> dict[str, str]:
    """
    Cancel a running operation.

    Args:
        operation_id: Operation ID to cancel

    Returns:
        Cancellation status
    """
    operation_manager.cancel_operation(operation_id)

    return {"operation_id": operation_id, "status": "cancelled", "message": "Cancellation requested"}


# Keep the original endpoint for backward compatibility (synchronous version)
@router.post("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/auto-reconcile-sync")
@handle_endpoint_errors
async def auto_reconcile_entity_sync(
    project_name: str,
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    threshold: float = Query(0.95, ge=0.0, le=1.0),
    review_threshold: float | None = Query(None, ge=0.0, le=1.0),
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.AutoReconcileResult:
    """
    Find candidates for an entity (synchronous - blocks until complete).

    This is the original endpoint kept for backward compatibility.
    For progress tracking, use POST /auto-reconcile instead.

    Args:
        project_name: Project name
        entity_name: Entity to reconcile
        target_field: Target field to reconcile
        threshold: Legacy score threshold (does not accept candidates)
        review_threshold: Review threshold (default uses entity spec value)

    Returns:
        AutoReconcileResult with counts and candidates
    """
    # Load reconciliation config (service returns domain model)
    catalog: core.EntityResolutionCatalog = await service.catalog_manager.load_catalog_async(authorized_project.resource.locator)

    # Get entity mapping using domain model method
    resolution_set: core.EntityResolutionSet | None = catalog.get(entity_name, target_field)
    if resolution_set is None:
        raise NotFoundError(f"No reconciliation registry for entity '{entity_name}' target '{target_field}'")

    resolution_set.metadata.update_thresholds(threshold=threshold, review_threshold=review_threshold)

    if get_app_state_manager().is_dirty(authorized_project.resource.locator):
        raise BadRequestError(f"Project '{project_name}' has unsaved changes. Save or discard changes before starting reconciliation.")

    service.catalog_manager.require_entity_business_keys(
        authorized_project.resource.locator,
        entity_name,
    )

    logger.info(f"Starting auto-reconciliation for {entity_name}.{target_field} with threshold {threshold}")
    result: api.AutoReconcileResult = await service.auto_reconcile_entity(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        entity_mapping=resolution_set,  # Pass domain model
        operation_id=None,  # No progress tracking for sync version
    )

    return result


@router.get("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/suggest")
@handle_endpoint_errors
async def suggest_entities(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],  # pylint: disable=unused-argument
    query: str = Query(..., min_length=2),
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> list[api.ReconciliationCandidate]:
    """
    Get entity suggestions for autocomplete.

    Args:
        project_name: Project name
        entity_name: Entity type
        target_field: Target field to reconcile
        query: Search query (minimum 2 characters)

    Returns:
        list of matching candidates with scores
    """
    # Get entity spec to resolve service type (service returns domain model)
    catalog: core.EntityResolutionCatalog = await service.catalog_manager.load_catalog_async(authorized_project.resource.locator)

    # Use domain model method
    resolution_set: core.EntityResolutionSet | None = catalog.get(entity_name, target_field)
    if resolution_set is None:
        raise NotFoundError(f"No entity resolution set for entity '{entity_name}' target '{target_field}'")

    # Get service type from entity spec
    if not resolution_set.metadata.remote.service_type:
        raise BadRequestError(f"Entity '{entity_name}' has no service_type configured")

    await service.ensure_reconciliation_eligibility(
        resolution_set.metadata.remote.service_type,
        resolution_set.metadata.property_mappings,
    )

    candidates: list[api.ReconciliationCandidate] = await service.reconciliation_client.suggest_entities(
        prefix=query, entity_type=resolution_set.metadata.remote.service_type.lower(), limit=10
    )

    return candidates


@router.get("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/selection/capabilities")
@handle_endpoint_errors
async def get_record_selection_capabilities(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.RecordSelectionCapabilities:
    """Discover the record-selection capabilities of the specification's configured type.

    The type comes from the stored catalog, never from the caller. Each capability
    flag is independent, and a missing or malformed extension is an error rather
    than an empty capability list.
    """
    return await service.get_selection_capabilities(
        authorized_project.resource.locator,
        entity_name,
        target_field,
        fresh=True,
    )


@router.post("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/selection/search")
@handle_endpoint_errors
async def search_record_selection(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    request: api.RecordSelectionSearchRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.RecordSelectionSearchResult:
    """Run bounded ranked search, or an exact type-scoped lookup for 'id: <target ID>'.

    Text that starts with 'id:' is never sent to fuzzy matching, so a malformed
    identifier is an input error and an unknown identifier returns no record.
    Declared context is passed as ranking hints only.
    """
    return await service.search_selection(
        authorized_project.resource.locator,
        entity_name,
        target_field,
        request,
    )


@router.get("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/selection/browse")
@handle_endpoint_errors
async def browse_record_selection(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.RecordSelectionBrowseResult:
    """Return the complete record list for the configured type, or an explicit too-large error.

    The list is never partial: filtering and sorting happen in the browser over the
    complete response.
    """
    return await service.browse_selection(authorized_project.resource.locator, entity_name, target_field)


@router.get("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/selection/records/{target_id}")
@handle_endpoint_errors
async def get_selection_record(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    target_id: Annotated[int, PathParam(ge=0, le=2147483647)],
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.ReconciliationRecordDetails:
    """Return the values of one record of the specification's configured type.

    Works for types without record selection support. Reading a record writes nothing.
    """
    return await service.get_record_values(authorized_project.resource.locator, entity_name, target_field, target_id)


@router.post("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/mapping")
@handle_endpoint_errors
async def update_mapping(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    decision: api.DecisionUpdateRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """Persist an explicit operator decision for an encoded business key."""
    domain_registry: core.EntityResolutionCatalog = await service.update_mapping(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        local_key_value=decision.local_key_value,
        status=core.DecisionStatus(decision.status),
        target_id=decision.target_id,
        notes=decision.notes,
        candidate_id=decision.candidate_id,
        curated_values=decision.curated_values,
        expected_curated_values=decision.expected_curated_values,
    )

    # Map to DTO for API response
    return ReconciliationMapper.registry_to_dto(domain_registry)


@router.post("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/decisions")
@handle_endpoint_errors
async def save_decision_batch(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    request: api.DecisionBatchRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.DecisionBatchResult:
    """Save a batch of accepted, local-only (New) and rejected decisions, checking only the submitted source rows."""
    return await service.save_decision_batch(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        drafts=request.drafts,
    )


@router.delete("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/mapping")
@handle_endpoint_errors
async def delete_mapping(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    request: api.DecisionDiscardRequest | None = Body(default=None),
    local_key_value: str = Query(..., min_length=1),
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """Delete a decision by encoded business key."""
    catalog: core.EntityResolutionCatalog = service.delete_decision(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        local_key_value=local_key_value,
        expected_curated_values=request.expected_curated_values if request else None,
    )

    # Map to DTO for API response
    return ReconciliationMapper.registry_to_dto(catalog)


@router.post(
    "/projects/{project_name}/reconciliation/{entity_name}/{target_field}/export-to-mapping",
    response_model=api.ExportToMappingResult,
)
@handle_endpoint_errors
async def export_reconciliation_to_mapping(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.ExportToMappingResult:
    """Verify accepted candidates and export their links into the mapping sidecar."""
    return await service.export_to_mapping(authorized_project.resource.locator, entity_name, target_field)


@router.post("/projects/{project_name}/reconciliation/{entity_name}/{target_field}/mark-unmatched")
@handle_endpoint_errors
async def mark_as_unmatched(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    local_key_value: str = Query(..., min_length=1),
    notes: str | None = None,
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """
    Mark an entity as "will not match" - local-only entity with no mapping.

    Args:
        project_name: Project name
        entity_name: Entity name
        target_field: Target field to reconcile
        local_key_value: Encoded business key
        notes: Optional reason/notes for why it won't match

    Returns:
        Updated entity resolution catalog
    """
    # Service returns domain model
    catalog: core.EntityResolutionCatalog = await service.mark_as_unmatched(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        local_key_value=local_key_value,
        notes=notes,
    )

    # Map to DTO for API response
    return ReconciliationMapper.registry_to_dto(catalog)


# Specification management endpoints


@router.get("/projects/{project_name}/reconciliation/mapping-registry")
@handle_endpoint_errors
async def list_entity_mappings(
    project_name: str,  # pylint: disable=unused-argument
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> list[api.EntityResolutionListItem]:
    """
    Report of all entity resolutions for a project.

    Returns a flattened list where each item represents an entity + target field combination.

    Args:
        project_name: Project name

    Returns:
        List of entity resolution items with metadata
    """

    catalog: core.EntityResolutionCatalog = await service.catalog_manager.load_catalog_async(authorized_project.resource.locator)
    return service.catalog_manager.list_entity_mappings(authorized_project.resource.locator, catalog)


@router.post("/projects/{project_name}/reconciliation/mapping-registry", status_code=201)
@handle_endpoint_errors
async def create_registry(
    project_name: str,  # pylint: disable=unused-argument
    request: api.EntityResolutionCatalogCreateRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """
    Create a new entity resolution catalog for this project.

    Args:
        project_name: Project name
        request: Mapping registry create request containing entity, target field, and spec

    Returns:
        Updated entity resolution catalog

    Raises:
        BadRequestError: If entity resolution catalog already exists or entity doesn't exist
    """
    # Map DTO → Domain for service
    entity_mapping_domain: core.EntityResolutionSet = ReconciliationMapper.entity_mapping_to_domain(request.spec)

    # Service returns domain model
    catalog: core.EntityResolutionCatalog = service.create_specification(
        project_name=authorized_project.resource.locator,
        entity_name=request.entity_name,
        target_field=request.target_field,
        entity_mapping=entity_mapping_domain,
    )

    # Map to DTO for API response
    return ReconciliationMapper.registry_to_dto(catalog)


@router.put("/projects/{project_name}/reconciliation/mapping-registry/{entity_name}/{target_field}")
@handle_endpoint_errors
async def update_catalog(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    request: api.EntityResolutionCatalogUpdateRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalog:
    """
    Update an existing entity resolution catalog.

    Note: Entity name, target field, and existing mappings are preserved.

    Args:
        project_name: Project name
        entity_name: Entity name (from URL, cannot be changed)
        target_field: Target field name (from URL, cannot be changed)
        request: Entity resolution catalog update request with editable fields

    Returns:
        Updated entity resolution catalog

    Raises:
        NotFoundError: If catalog doesn't exist
    """
    # Map DTO → Domain for service
    # Source can be: None, str (entity name), or ReconciliationSource (SQL query)
    source_domain: str | core.ResolutionSource | None = None
    if request.source is not None:
        if isinstance(request.source, str):
            source_domain = request.source  # Entity name stays as string
        else:
            # It's ReconciliationSource, map to domain
            source_domain = ReconciliationMapper.source_to_domain(request.source)

    remote_domain: core.ResolutionTarget = ReconciliationMapper.remote_to_domain(request.remote)

    # Service returns domain model
    catalog: core.EntityResolutionCatalog = service.update_specification(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        source=source_domain,
        property_mappings=request.property_mappings,
        remote=remote_domain,
        auto_accept_threshold=request.auto_accept_threshold,
        review_threshold=request.review_threshold,
    )

    # Map to DTO for API response
    return ReconciliationMapper.registry_to_dto(catalog)


@router.delete("/projects/{project_name}/reconciliation/mapping-registry/{entity_name}/{target_field}")
@handle_endpoint_errors
async def delete_catalog(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    force: bool = Query(False, description="Force delete even if mappings exist"),
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> api.EntityResolutionCatalogDeleteResult:
    """
    Delete a entity resolution catalog.

    Args:
        project_name: Project name
        entity_name: Entity name
        target_field: Target field name
        force: If True, delete even if catalog has mappings for entity

    Returns:
        Updated entity resolution catalog

    Raises:
        NotFoundError: If catalog doesn't exist
        BadRequestError: If catalog has mappings and force=False
    """
    # Service returns domain model
    catalog, removed_owned_links, removed_owned_approvals, removed_owned_aliases = service.delete_specification(
        project_name=authorized_project.resource.locator,
        entity_name=entity_name,
        target_field=target_field,
        force=force,
    )

    # Map to DTO for API response
    catalog_dto = ReconciliationMapper.registry_to_dto(catalog)
    return api.EntityResolutionCatalogDeleteResult(
        **catalog_dto.model_dump(),
        removed_owned_links=removed_owned_links,
        removed_owned_approvals=removed_owned_approvals,
        removed_owned_aliases=removed_owned_aliases,
    )


@router.get("/projects/{project_name}/reconciliation/available-fields/{entity_name}")
@handle_endpoint_errors
async def get_available_target_fields(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> list[str]:
    """
    Get available target fields for an entity (from entity preview schema).

    Args:
        project_name: Project name
        entity_name: Entity name

    Returns:
        List of column names available in the entity

    Raises:
        NotFoundError: If entity doesn't exist
    """
    return await service.get_available_target_fields(authorized_project.resource.locator, entity_name)


@router.get("/projects/{project_name}/reconciliation/mapping-registry/{entity_name}/{target_field}/mapping-count")
@handle_endpoint_errors
async def get_mapping_count(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    target_field: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: ReconciliationService = Depends(get_reconciliation_service),
) -> dict[str, int]:
    """
    Get the number of mappings for an entity in the entity resolution catalog.

    Args:
        project_name: Project name
        entity_name: Entity name
        target_field: Target field name

    Returns:
        Dictionary with mapping count

    Raises:
        NotFoundError: If catalog doesn't exist
    """
    count: int = service.get_mapping_count(authorized_project.resource.locator, entity_name, target_field)
    return {"count": count}
