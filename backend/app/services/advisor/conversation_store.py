"""Keeps the Advisor's conversations in memory.

A conversation belongs to one user and one project. Nothing is written to disk, so a restart removes all
conversations.
"""

import asyncio
import contextlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from loguru import logger
from pydantic_ai.messages import ModelMessage

from backend.app.exceptions import ResourceConflictError, ResourceNotFoundError

CONVERSATION_TTL = timedelta(hours=2)
"""How long a conversation is kept after its last question."""

MAX_QUESTIONS = 20
"""How many questions one conversation can have, including those that failed or were cancelled."""

CLEANUP_INTERVAL_SECONDS = 60.0


@dataclass
class Conversation:
    """The questions and answers of one user about one project."""

    conversation_id: str
    owner_principal_id: str
    project_locator: str
    last_question_at: datetime
    question_count: int = 0
    is_answering: bool = False
    messages: list[ModelMessage] = field(default_factory=list)
    """Everything exchanged with the model so far, including tool results."""


class ConversationStore:
    """Holds the conversations of one application process.

    The methods that read or change conversations do not wait for anything, so two requests cannot change a
    conversation at the same time.
    """

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        cleanup_interval_seconds: float = CLEANUP_INTERVAL_SECONDS,
    ) -> None:
        """Create an empty store. Tests pass a clock that they control."""
        self._clock: Callable[[], datetime] = clock or (lambda: datetime.now(UTC))
        self._cleanup_interval_seconds = cleanup_interval_seconds
        self._conversations: dict[str, Conversation] = {}
        self._cleanup_task: asyncio.Task[None] | None = None

    def __len__(self) -> int:
        """Return how many conversations the store holds."""
        return len(self._conversations)

    async def start(self) -> None:
        """Start the background task that removes expired conversations."""
        if self._cleanup_task is None:
            self._cleanup_task = asyncio.create_task(self._remove_expired_periodically())

    async def stop(self) -> None:
        """Stop the background task and remove all conversations."""
        cleanup_task, self._cleanup_task = self._cleanup_task, None
        if cleanup_task is not None:
            cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cleanup_task
        self._conversations.clear()

    def begin_question(self, conversation_id: str | None, *, owner_principal_id: str, project_locator: str) -> Conversation:
        """Return the conversation for a new question, and mark it as answering until `end_question` is called.

        Opens a new conversation when no ID is given.

        Raises:
            ResourceNotFoundError: If the conversation is unknown, has expired, or belongs to another user or project.
                The error is the same in each case, so that it does not show whether the conversation exists.
            ResourceConflictError: If the conversation is already answering a question or has reached its limit.
        """
        if conversation_id is None:
            conversation = Conversation(uuid4().hex, owner_principal_id, project_locator, last_question_at=self._clock())
            self._conversations[conversation.conversation_id] = conversation
        else:
            conversation = self._find(conversation_id, owner_principal_id, project_locator)

        if conversation.is_answering:
            raise ResourceConflictError(
                "The Advisor is already answering a question in this conversation.",
                tips=["Wait for the answer, or cancel the question."],
            )
        if conversation.question_count >= MAX_QUESTIONS:
            raise ResourceConflictError(
                f"This conversation has reached its limit of {MAX_QUESTIONS} questions. Start a new chat.",
                tips=["Start a new chat to ask more questions."],
            )

        conversation.is_answering = True
        conversation.question_count += 1
        conversation.last_question_at = self._clock()
        return conversation

    def end_question(self, conversation: Conversation, messages: list[ModelMessage] | None = None) -> None:
        """Make the conversation ready for its next question.

        Args:
            conversation: The conversation returned by `begin_question`.
            messages: The full history after a successful answer. Without it, the earlier history is kept.
        """
        conversation.is_answering = False
        if messages is not None:
            conversation.messages = messages

    def sweep(self) -> int:
        """Remove every expired conversation and return how many were removed."""
        expired = [conversation_id for conversation_id, conversation in self._conversations.items() if self._is_expired(conversation)]
        for conversation_id in expired:
            del self._conversations[conversation_id]
        return len(expired)

    def _find(self, conversation_id: str, owner_principal_id: str, project_locator: str) -> Conversation:
        """Return one conversation of this user and project."""
        self.sweep()
        conversation = self._conversations.get(conversation_id)
        if conversation is None or (conversation.owner_principal_id, conversation.project_locator) != (owner_principal_id, project_locator):
            raise ResourceNotFoundError(
                "This conversation is no longer available. Start a new chat.",
                tips=["Start a new chat. Conversations are removed two hours after the last question."],
            )
        return conversation

    def _is_expired(self, conversation: Conversation) -> bool:
        """Return whether the lifetime has passed. A conversation that is answering a question does not expire."""
        return not conversation.is_answering and self._clock() - conversation.last_question_at >= CONVERSATION_TTL

    async def _remove_expired_periodically(self) -> None:
        """Remove expired conversations until the store is stopped."""
        while True:
            await asyncio.sleep(self._cleanup_interval_seconds)
            if removed := self.sweep():
                logger.info("Removed {} expired Advisor conversation(s)", removed)
