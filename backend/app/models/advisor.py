"""API models for the AI Project Advisor."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.models.validation import ValidationCategory

MAX_QUESTION_LENGTH = 4_000
MAX_MESSAGE_LENGTH = 4_000
MAX_MESSAGE_FIELD_LENGTH = 1_000

IssueSeverity = Literal["error", "warning", "info"]


class AdvisorStatus(BaseModel):
    """Whether the Advisor can be used in this deployment."""

    enabled: bool = Field(description="True when a model server is configured")


class AdvisorValidationMessage(BaseModel):
    """A validation message that the user has selected, with the text that was shown.

    Refuses the message's metadata, because it can contain source values.
    """

    model_config = ConfigDict(extra="forbid")

    severity: IssueSeverity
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

    `GET /operations/{operation_id}/stream` shows the progress. Its last event has `answer`, `sources` and `suggestion` in
    `metadata`. The suggestion is an `AdvisorSuggestion`, or null.
    """

    operation_id: str
    conversation_id: str


class AdvisorSuggestionMessage(BaseModel):
    """An issue that an entity has with a suggested change."""

    severity: IssueSeverity
    text: str


class AdvisorSuggestion(BaseModel):
    """A checked change to one saved entity. Nothing is saved until the user saves it in the entity editor."""

    entity_name: str
    base_etag: str = Field(description="The `etag` of the saved entity that was changed. The suggestion is outdated when it differs")
    configuration: dict[str, Any] = Field(description="The whole entity with the change, without its name")
    changed_settings: list[str] = Field(description="Names of the settings that differ from the saved entity, including removed ones")
    removed_settings: list[str] = Field(description="Paths of what the change removes, such as `foreign_keys[sample_type].constraints`")
    difference: str = Field(description="Unified diff of the saved and the changed entity as YAML, without the fixed rows")
    rows_before: int | None = Field(description="Number of rows of the saved entity. Empty when it cannot be previewed")
    rows_after: int
    messages: list[AdvisorSuggestionMessage] = Field(description="Issues that the entity still has, errors first")
    not_checked: list[str]
