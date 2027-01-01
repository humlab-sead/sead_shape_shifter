"""API endpoints for the AI Project Advisor.

Progress and the answer are read from `GET /operations/{operation_id}/stream`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from backend.app.authorization.dependencies import require_operation, require_project
from backend.app.authorization.models import Action, AuthorizedResource
from backend.app.core.config import settings
from backend.app.core.operation_manager import OperationProgress
from backend.app.models.advisor import AdvisorQuestionRequest, AdvisorQuestionResponse, AdvisorStatus
from backend.app.services.advisor.service import OPERATION_TYPE, get_advisor_service
from backend.app.utils.error_handlers import handle_endpoint_errors

router = APIRouter()


@router.get("/projects/{project_name}/advisor", response_model=AdvisorStatus)
@handle_endpoint_errors
async def get_advisor_status(
    project_name: str,  # pylint: disable=unused-argument
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],  # pylint: disable=unused-argument
) -> AdvisorStatus:
    """Return whether the Advisor is configured. Does not contact the model server."""
    return AdvisorStatus(enabled=settings.advisor_enabled)


@router.post("/projects/{project_name}/advisor/questions", response_model=AdvisorQuestionResponse, status_code=202)
@handle_endpoint_errors
async def ask_advisor(
    project_name: str,  # pylint: disable=unused-argument
    request: AdvisorQuestionRequest,
    authorized_project: Annotated[AuthorizedResource, Depends(require_project(Action.READ))],
) -> AdvisorQuestionResponse:
    """Start answering a question about the saved project, and return without waiting for the answer.

    Returns 404 when the conversation is not available, 409 when it is already answering a question or has
    reached its limit, and 503 when the Advisor is not configured.
    """
    if not settings.advisor_enabled:
        raise HTTPException(status_code=503, detail="The Advisor is not configured")

    started = get_advisor_service().ask(
        request.question,
        owner_principal_id=authorized_project.principal.principal_id,
        project_resource_id=str(authorized_project.resource.resource_id),
        project_name=authorized_project.resource.locator,
        conversation_id=request.conversation_id,
        entity_name=request.entity_name,
        validation_message=request.validation_message,
    )
    return AdvisorQuestionResponse(operation_id=started.operation_id, conversation_id=started.conversation_id)


@router.post("/advisor/questions/{operation_id}/cancel", status_code=204)
@handle_endpoint_errors
async def cancel_advisor_question(
    operation_id: str,
    operation: Annotated[OperationProgress, Depends(require_operation(Action.READ))],
) -> None:
    """Cancel a question. Needs only read access, unlike the general route that cancels an operation."""
    if operation.operation_type != OPERATION_TYPE:
        raise HTTPException(status_code=404, detail="Operation not found")
    await get_advisor_service().cancel(operation_id)
