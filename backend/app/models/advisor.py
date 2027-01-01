"""API models for the AI Project Advisor."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

MAX_QUESTION_LENGTH = 4_000


class AdvisorStatus(BaseModel):
    """Whether the Advisor can be used in this deployment."""

    enabled: bool = Field(description="True when a model server is configured")


class AdvisorQuestionRequest(BaseModel):
    """A question about the saved version of a project."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]
    conversation_id: str | None = Field(default=None, description="The conversation to continue. A new one is opened without it")
    entity_name: str | None = Field(default=None, max_length=255, description="The entity that the user has selected")


class AdvisorQuestionResponse(BaseModel):
    """The IDs of a question that is being answered.

    `GET /operations/{operation_id}/stream` shows the progress. Its last event has the answer and sources in `metadata`.
    """

    operation_id: str
    conversation_id: str
