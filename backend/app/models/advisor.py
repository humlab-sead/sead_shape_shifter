"""API models for the AI Project Advisor."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.models.validation import ValidationCategory

MAX_QUESTION_LENGTH = 4_000
MAX_MESSAGE_LENGTH = 4_000
MAX_MESSAGE_FIELD_LENGTH = 1_000


class AdvisorStatus(BaseModel):
    """Whether the Advisor can be used in this deployment."""

    enabled: bool = Field(description="True when a model server is configured")


class AdvisorValidationMessage(BaseModel):
    """A validation message that the user has selected, with the text that was shown.

    Refuses the message's metadata, because it can contain source values.
    """

    model_config = ConfigDict(extra="forbid")

    severity: Literal["error", "warning", "info"]
    category: ValidationCategory | None = None
    entity: str | None = Field(default=None, max_length=MAX_MESSAGE_FIELD_LENGTH)
    field: str | None = Field(default=None, max_length=MAX_MESSAGE_FIELD_LENGTH)
    code: str | None = Field(default=None, max_length=MAX_MESSAGE_FIELD_LENGTH)
    message: str = Field(max_length=MAX_MESSAGE_LENGTH)
    suggestion: str | None = Field(default=None, max_length=MAX_MESSAGE_LENGTH)


class AdvisorQuestionRequest(BaseModel):
    """A question about the saved version of a project."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]
    conversation_id: str | None = Field(default=None, description="The conversation to continue. A new one is opened without it")
    entity_name: str | None = Field(default=None, max_length=255, description="The entity that the user has selected")
    validation_message: AdvisorValidationMessage | None = Field(
        default=None, description="The validation message that the user has selected. Its entity is read when entity_name is not given"
    )


class AdvisorQuestionResponse(BaseModel):
    """The IDs of a question that is being answered.

    `GET /operations/{operation_id}/stream` shows the progress. Its last event has the answer and sources in `metadata`.
    """

    operation_id: str
    conversation_id: str
