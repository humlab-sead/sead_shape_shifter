"""Answers the Advisor's questions in the background.

Each question is an operation, which the browser follows through the route that streams an operation's progress.
The answer, its sources, and a suggested change are put in the operation's metadata.

The log gets the operation ID, tool names, duration, token counts and the type of an error. It never gets the
question, the selected validation message, the answer, or the text of an exception, which can contain any of them.
"""

import asyncio
import re
import time
from dataclasses import asdict, dataclass
from typing import cast

from loguru import logger
from pydantic_ai import Agent, ModelRetry, RunContext, capture_run_messages
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelContextWindowExceededError,
    ModelNotFoundError,
    ModelRequestRejectedError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage, UsageLimits

from backend.app.core.config import settings
from backend.app.core.operation_manager import OperationStatus, operation_manager
from backend.app.models.advisor import AdvisorSuggestion, AdvisorValidationMessage
from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.conversation_store import Conversation, ConversationStore
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools import AdvisorDeps, AdvisorSource
from backend.app.services.advisor.tools.project_overview import project_overview
from backend.app.services.advisor.tools.read_entity import read_entity

OPERATION_TYPE = "advisor_question"

CANCEL_CHECK_SECONDS = 0.5
"""How often a running question checks whether anyone still waits for its answer."""

UNREAD_ANSWER_SECONDS = 60.0
"""How long the operation of a finished question is kept when no browser reads it."""

USAGE_LIMITS = UsageLimits(request_limit=22, tool_calls_limit=20)
"""How many model responses and tool calls one question may use."""

FOLLOW_UP_NOTE = (
    "The project may have changed since the earlier messages, so what they say about it can be out of date. "
    "Call the tools again for everything that you need to answer this question."
)
"""Sent with each follow-up question. Without it the model sometimes answers from what it read earlier."""

VALIDATION_MESSAGE_NOTE = (
    "The validation message that the author has selected. It was shown earlier, so the project may have changed since. Run the "
    "matching check again before you answer: diagnose_link for the codes FK_DATA_INTEGRITY and ROW_COUNT_MISMATCH, target_model "
    "for the category conformance, and otherwise structural or data. If a sample does not show the problem, a full check is "
    "needed (full_data) before you say that the problem is gone."
)
"""Sent before a selected validation message."""

CANCEL_WAIT_SECONDS = 5.0
"""How long a cancel request waits for the question to stop."""

TOO_MANY_STEPS = "The Advisor needed too many steps. Ask a narrower question."
TOO_SLOW = "The Advisor took too long. Ask a narrower question."
TOO_LONG = "The conversation is too long for the model. Start a new chat or ask a narrower question."
MODEL_UNAVAILABLE = "The model service is not available. Try again later."
NO_ANSWER = "The Advisor could not answer this question."

_CONTEXT_EXCEEDED = re.compile(r"(?i)exceed[^.]{0,40}context")
"""Finds a rejection such as "request exceeds the context window". Pydantic AI recognizes only some other texts."""


@dataclass(frozen=True)
class StartedQuestion:
    """The IDs that the browser needs to follow a question and to ask the next one."""

    operation_id: str
    conversation_id: str


@dataclass(frozen=True)
class _Answer:
    """The model's answer, what the tools looked at, a change that passed the checks, and the conversation's new history."""

    text: str
    sources: list[AdvisorSource]
    suggestion: AdvisorSuggestion | None
    messages: list[ModelMessage]


class AdvisorService:
    """Runs questions in the background and keeps the conversations they belong to."""

    def __init__(
        self,
        *,
        model: Model | None = None,
        conversations: ConversationStore | None = None,
        cancel_check_seconds: float = CANCEL_CHECK_SECONDS,
        unread_answer_seconds: float = UNREAD_ANSWER_SECONDS,
    ) -> None:
        """Create a service that uses the configured model, unless a test passes another one."""
        self._model = model
        self._agent: Agent[AdvisorDeps, str] | None = None
        self._conversations = conversations or ConversationStore()
        self._slots = asyncio.Semaphore(settings.ADVISOR_MAX_CONCURRENT_QUESTIONS)
        self._cancel_check_seconds = cancel_check_seconds
        self._unread_answer_seconds = unread_answer_seconds
        self._tasks: dict[str, asyncio.Task[_Answer]] = {}

    @property
    def running_questions(self) -> int:
        """Return how many questions are being answered or wait for a free slot."""
        return len(self._tasks)

    async def start(self) -> None:
        """Start removing expired conversations."""
        await self._conversations.start()

    async def stop(self) -> None:
        """Cancel all running questions and remove all conversations."""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._conversations.stop()

    def ask(
        self,
        question: str,
        *,
        owner_principal_id: str,
        project_resource_id: str,
        project_name: str,
        conversation_id: str | None = None,
        entity_name: str | None = None,
        validation_message: AdvisorValidationMessage | None = None,
    ) -> StartedQuestion:
        """Start answering a question about one project and return without waiting for the answer.

        Args:
            question: The user's question.
            owner_principal_id: The user, who is the only one that can read the answer.
            project_resource_id: ID of the project in the authorization store.
            project_name: Name of the project that the tools read.
            conversation_id: The conversation to continue. A new one is opened when it is not given.
            entity_name: The entity that the user has selected.
            validation_message: The validation message that the user has selected. The entity that it names is
                read as the selected one when `entity_name` is not given.

        Raises:
            ResourceNotFoundError: If the conversation is not available to this user and project.
            ResourceConflictError: If the conversation is already answering a question or has reached its limit.
        """
        conversation = self._conversations.begin_question(
            conversation_id, owner_principal_id=owner_principal_id, project_locator=project_name
        )
        operation_id = operation_manager.create_operation(
            operation_type=OPERATION_TYPE,
            owner_principal_id=owner_principal_id,
            project_resource_id=project_resource_id,
            message="Starting",
        )
        if validation_message and not entity_name:
            entity_name = validation_message.entity
        task = asyncio.create_task(self._run(operation_id, conversation, question, entity_name, validation_message))
        self._tasks[operation_id] = task
        task.add_done_callback(lambda ended: self._end(operation_id, conversation, ended))
        return StartedQuestion(operation_id=operation_id, conversation_id=conversation.conversation_id)

    async def cancel(self, operation_id: str) -> None:
        """Cancel a question, and wait until its conversation is ready for the next one.

        Does nothing when the question has already ended.
        """
        task = self._tasks.get(operation_id)
        if task is not None and not task.done():
            operation_manager.cancel_operation(operation_id)
            task.cancel()
            await asyncio.wait({task}, timeout=CANCEL_WAIT_SECONDS)

    def _end(self, operation_id: str, conversation: Conversation, task: asyncio.Task[_Answer]) -> None:
        """Make the conversation ready for the next question and give the result to the user.

        Runs in one step when the task is done, so that a user who sees the result can ask again at once.
        """
        del self._tasks[operation_id]
        error = None if task.cancelled() else task.exception()
        if task.cancelled() or _is_abandoned(operation_id):
            self._conversations.end_question(conversation)
        elif error:
            self._conversations.end_question(conversation)
            operation_manager.fail_operation(operation_id, _describe_failure(error))
        else:
            answer = task.result()
            self._conversations.end_question(conversation, answer.messages)
            _publish(operation_id, answer)
        # The route that streams progress removes the operation as soon as a browser has read the result.
        asyncio.get_running_loop().call_later(self._unread_answer_seconds, operation_manager.cleanup_operation, operation_id)

    async def _run(
        self,
        operation_id: str,
        conversation: Conversation,
        question: str,
        entity_name: str | None,
        validation_message: AdvisorValidationMessage | None,
    ) -> _Answer:
        """Return the answer to one question, after waiting for a free slot."""
        started_at = time.monotonic()
        outcome = "answered"
        usage = RunUsage()
        history = conversation.messages
        deps = AdvisorDeps(project_name=conversation.project_locator, report=lambda message: _show(operation_id, message))
        watcher = asyncio.create_task(self._cancel_when_abandoned(operation_id))

        with capture_run_messages() as messages:
            try:
                if self._slots.locked():
                    deps.report("Waiting for a free slot")
                async with self._slots:
                    operation = operation_manager.get_progress(operation_id)
                    # A question can be cancelled while it waits. Its status must stay as it is, or the stream never ends.
                    if operation and operation.status == OperationStatus.PENDING:
                        operation.status = OperationStatus.RUNNING
                    # The limit starts here. A long wait is not a reason to ask a narrower question.
                    async with asyncio.timeout(settings.ADVISOR_TIMEOUT_SECONDS):
                        return await self._answer(deps, question, entity_name, validation_message, history, usage)
            except asyncio.CancelledError:
                outcome = "cancelled"
                raise
            except Exception as error:
                outcome = f"failed with {type(error).__name__}"
                raise
            finally:
                watcher.cancel()
                logger.info(
                    "Advisor question {} {} after {:.1f} s: tools [{}], {} input tokens, {} output tokens",
                    operation_id,
                    outcome,
                    time.monotonic() - started_at,
                    ", ".join(_name_tools(messages[len(history) :])),
                    usage.input_tokens,
                    usage.output_tokens,
                )

    async def _answer(
        self,
        deps: AdvisorDeps,
        question: str,
        entity_name: str | None,
        validation_message: AdvisorValidationMessage | None,
        history: list[ModelMessage],
        usage: RunUsage,
    ) -> _Answer:
        """Let the model answer with the Advisor's tools. Adds the used tokens to `usage`."""
        if self._agent is None:
            self._agent = build_agent(self._model)
        # The tools use only the dependencies. The model and usage are required fields.
        context = RunContext(deps=deps, model=cast(Model, self._agent.model), usage=RunUsage())
        prompt = await _compose_prompt(context, question, entity_name, validation_message, is_first_question=not history)
        deps.report("Thinking")
        result = await self._agent.run(prompt, deps=deps, message_history=history, usage=usage, usage_limits=USAGE_LIMITS)
        return _Answer(text=result.output, sources=deps.sources, suggestion=deps.suggestion, messages=result.all_messages())

    async def _cancel_when_abandoned(self, operation_id: str) -> None:
        """Cancel the question when its operation is cancelled, or removed because the browser disconnected."""
        while not _is_abandoned(operation_id):
            await asyncio.sleep(self._cancel_check_seconds)
        if task := self._tasks.get(operation_id):
            task.cancel()


async def _compose_prompt(
    context: RunContext[AdvisorDeps],
    question: str,
    entity_name: str | None,
    validation_message: AdvisorValidationMessage | None,
    *,
    is_first_question: bool,
) -> str:
    """Return the question, after the project overview for a first question and the selected entity and validation message.

    Reads the overview and the entity with the Advisor's own tools, so that they are prepared for the model and listed
    as sources.
    """
    parts: list[str] = []
    if is_first_question:
        parts.append(f"Overview of the project:\n{await project_overview(context)}")
    else:
        parts.append(FOLLOW_UP_NOTE)
    if entity_name:
        try:
            entity = await read_entity(context, entity_name)
        except ModelRetry as error:
            # The entity can exist only as an unsaved edit. The model gets the names of the saved ones.
            entity = error.message
        parts.append(f"The entity that the author has selected:\n{entity}")
    if validation_message:
        fields = validation_message.model_dump(mode="json", exclude_none=True)
        parts.append(f"{VALIDATION_MESSAGE_NOTE}\n{prepare_for_model(fields)}")
    parts.append(f"Question from the author:\n{prepare_for_model(question)}")
    return "\n\n".join(parts)


def _is_abandoned(operation_id: str) -> bool:
    """Return whether the user cancelled the question or no longer waits for the answer."""
    return operation_manager.get_progress(operation_id) is None or operation_manager.is_cancelled(operation_id)


def _show(operation_id: str, message: str) -> None:
    """Show a progress message to the user.

    Does not use `update_progress`, which writes the message to the log. The message can contain text from the model.
    """
    if operation := operation_manager.get_progress(operation_id):
        operation.message = message


def _publish(operation_id: str, answer: _Answer) -> None:
    """Put the answer, its sources and the suggested change in the operation and mark it as completed."""
    if operation := operation_manager.get_progress(operation_id):
        operation.metadata.update(
            answer=answer.text,
            sources=[asdict(source) for source in answer.sources],
            suggestion=answer.suggestion.model_dump(mode="json") if answer.suggestion else None,
        )
        operation_manager.complete_operation(operation_id, "Answer ready")


def _describe_failure(error: BaseException) -> str:
    """Return the message that the user sees for an error."""
    if isinstance(error, UsageLimitExceeded):
        return TOO_MANY_STEPS
    if isinstance(error, TimeoutError):
        return TOO_SLOW
    # The earlier messages are kept after a failure, so the next question in this conversation would fail as well.
    if isinstance(error, ModelContextWindowExceededError) or (
        isinstance(error, ModelRequestRejectedError) and _CONTEXT_EXCEEDED.search(str(error))
    ):
        return TOO_LONG
    # The service is available when it returns an unusable response or rejects a request.
    # An unusable response is a ModelAPIError as well.
    if isinstance(error, UnexpectedModelBehavior):
        return NO_ANSWER
    if isinstance(error, ModelRequestRejectedError) and not isinstance(error, (ModelAuthenticationError, ModelNotFoundError)):
        return NO_ANSWER
    if isinstance(error, ModelAPIError):
        return MODEL_UNAVAILABLE
    return NO_ANSWER


def _name_tools(messages: list[ModelMessage]) -> list[str]:
    """Return the names of the tools that ran, in order."""
    return [part.tool_name for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]


_service: AdvisorService | None = None  # pylint: disable=invalid-name


def get_advisor_service() -> AdvisorService:
    """Return the shared service, creating one when the application has not started it."""
    global _service  # pylint: disable=global-statement
    if _service is None:
        _service = AdvisorService()
    return _service


def init_advisor_service() -> AdvisorService:
    """Replace the shared service during application startup."""
    global _service  # pylint: disable=global-statement
    _service = AdvisorService()
    return _service
