"""API endpoints for mapping sidecar CRUD operations."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.authorization.dependencies import require_project
from backend.app.authorization.models import Action, AuthorizedResource
from backend.app.models import mapping as api
from backend.app.models.mapping_sync import MappingSyncPending, MappingSyncRetryResult
from backend.app.services.fixed_entity_mapping_retry_service import (
    FixedEntityMappingRetryService,
    get_fixed_entity_mapping_retry_service,
)
from backend.app.services.mapping_service import MappingService
from backend.app.services.project_service import get_project_service
from backend.app.utils.error_handlers import handle_endpoint_errors
from src.reconciliation.mapping_model import EntityMapping, Link

router = APIRouter()


def get_mapping_service() -> MappingService:
    """Create a mapping service bound to the current project service."""
    return MappingService(get_project_service())


def _to_link_response(link: Link, protected: bool | None = None) -> api.MappingLinkResponse:
    """Convert a domain mapping link to API response shape."""
    return api.MappingLinkResponse(
        target_id=link.target_id,
        source=link.source.value,
        confidence=link.confidence,
        created_at=link.created_at,
        committed_at=link.committed_at,
        owner=api.MappingLinkOwner(entity_name=link.owner.entity_name, target_field=link.owner.target_field) if link.owner else None,
        verified_at=link.verified_at,
        notes=link.notes,
        created_by=link.created_by,
        reviewed_by=link.reviewed_by,
        protected=protected,
    )


def _to_entity_response(
    entity_name: str,
    entity_mapping: EntityMapping,
    target_field: str | None = None,
) -> api.MappingEntityResponse:
    """Convert a domain entity mapping to API response shape."""
    return api.MappingEntityResponse(
        entity_name=entity_name,
        local_key=entity_mapping.local_key,
        public_id=entity_mapping.public_id,
        entity_type=entity_mapping.entity_type.value,
        description=entity_mapping.description,
        links={
            key: _to_link_response(
                link,
                protected=(
                    bool(MappingService.protected_entry_reasons(entity_name, target_field, link=link)) if target_field is not None else None
                ),
            )
            for key, link in entity_mapping.links.items()
        },
        local_only_approvals={
            key: api.MappingLocalOnlyApprovalResponse(
                owner=api.MappingLinkOwner(
                    entity_name=approval.owner.entity_name,
                    target_field=approval.owner.target_field,
                ),
                committed_at=approval.committed_at,
                protected=(
                    bool(MappingService.protected_entry_reasons(entity_name, target_field, approval=approval))
                    if target_field is not None
                    else None
                ),
            )
            for key, approval in entity_mapping.local_only_approvals.items()
        },
        aliases={
            key: api.MappingAliasResponse(
                parent_key=alias.parent_key,
                owner=api.MappingLinkOwner(entity_name=alias.owner.entity_name, target_field=alias.owner.target_field),
                committed_at=alias.committed_at,
                protected=(
                    bool(MappingService.protected_entry_reasons(entity_name, target_field, alias=alias))
                    if target_field is not None
                    else None
                ),
            )
            for key, alias in entity_mapping.aliases.items()
        },
        protection_target_field=target_field,
    )


# ----------------------------------------------------------------------
# Fixed-entity pending mapping retry
# ----------------------------------------------------------------------


@router.patch(
    "/projects/{project_name}/mapping/retry-fixed-entity/{entity_name}",
    response_model=MappingSyncRetryResult,
)
@handle_endpoint_errors
async def retry_fixed_entity_mapping(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    request: MappingSyncPending,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: FixedEntityMappingRetryService = Depends(get_fixed_entity_mapping_retry_service),
) -> MappingSyncRetryResult:
    """Apply the mapping changes recorded by a partial fixed-row save.

    The route does not recompute changes from the current rows. It validates
    that the pending payload matches the request project and entity, applies
    only the remaining changes under the project lock, and returns HTTP 409
    with the changed keys when review is required.
    """
    if request.project != authorized_project.resource.locator or request.entity != entity_name:
        raise HTTPException(
            status_code=422,
            detail="Pending mapping payload does not match the request project and entity.",
        )
    return service.retry(authorized_project.resource.locator, entity_name, request)


@router.get("/projects/{project_name}/mapping/{entity_name}", response_model=api.MappingEntityResponse)
@handle_endpoint_errors
async def get_entity_mapping(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    target_field: str | None = Query(default=None, min_length=1),
    service: MappingService = Depends(get_mapping_service),
) -> api.MappingEntityResponse:
    """Return all mapping links and sidecar metadata for one entity."""
    entity_mapping = service.get_entity_mapping(authorized_project.resource.locator, entity_name)
    return _to_entity_response(entity_name, entity_mapping, target_field)


@router.get("/projects/{project_name}/mapping/{entity_name}/{local_key_value:path}", response_model=api.MappingLinkRecordResponse)
@handle_endpoint_errors
async def get_mapping_link(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    local_key_value: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
    service: MappingService = Depends(get_mapping_service),
) -> api.MappingLinkRecordResponse:
    """Return one mapping link for an entity and local-key pair."""
    entity_mapping, link = service.get_link(authorized_project.resource.locator, entity_name, local_key_value)
    return api.MappingLinkRecordResponse(
        entity_name=entity_name,
        local_key_value=local_key_value,
        local_key=entity_mapping.local_key,
        public_id=entity_mapping.public_id,
        link=_to_link_response(link),
    )


@router.put("/projects/{project_name}/mapping/{entity_name}/{local_key_value:path}", response_model=api.MappingLinkRecordResponse)
@handle_endpoint_errors
async def put_mapping_link(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    local_key_value: str,
    request: api.MappingLinkUpsertRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: MappingService = Depends(get_mapping_service),
) -> api.MappingLinkRecordResponse:
    """Create or update one manual mapping link."""
    entity_mapping, link = service.put_link(
        authorized_project.resource.locator,
        entity_name,
        local_key_value,
        target_id=request.target_id,
        confidence=request.confidence,
        notes=request.notes,
    )
    return api.MappingLinkRecordResponse(
        entity_name=entity_name,
        local_key_value=local_key_value,
        local_key=entity_mapping.local_key,
        public_id=entity_mapping.public_id,
        link=_to_link_response(link),
    )


@router.delete("/projects/{project_name}/mapping/{entity_name}", response_model=api.MappingEntryDeleteResponse)
@handle_endpoint_errors
async def delete_mapping_entry(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    local_key_value: str = Query(..., min_length=1),
    target_field: str = Query(..., min_length=1),
    confirm_protected: bool = Query(False),
    service: MappingService = Depends(get_mapping_service),
) -> api.MappingEntryDeleteResponse:
    """Delete mapping links and local-only approvals for one encoded key."""
    deleted_link, deleted_approval, deleted_alias = service.delete_entry(
        authorized_project.resource.locator,
        entity_name,
        local_key_value,
        target_field,
        confirm_protected,
    )
    return api.MappingEntryDeleteResponse(
        entity_name=entity_name,
        local_key_value=local_key_value,
        deleted_link=deleted_link,
        deleted_local_only_approval=deleted_approval,
        deleted_alias=deleted_alias,
    )


@router.delete("/projects/{project_name}/mapping/{entity_name}/{local_key_value:path}", response_model=api.MappingDeleteResponse)
@handle_endpoint_errors
async def delete_mapping_link(
    project_name: str,  # pylint: disable=unused-argument
    entity_name: str,
    local_key_value: str,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.EDIT))],
    service: MappingService = Depends(get_mapping_service),
) -> api.MappingDeleteResponse:
    """Delete one mapping link for an entity and local-key pair."""
    service.delete_link(authorized_project.resource.locator, entity_name, local_key_value)
    return api.MappingDeleteResponse(entity_name=entity_name, local_key_value=local_key_value, deleted=True)
