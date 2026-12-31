"""Tests for the in-memory Advisor conversations."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from backend.app.exceptions import ResourceConflictError, ResourceNotFoundError
from backend.app.services.advisor.conversation_store import MAX_QUESTIONS, Conversation, ConversationStore

HISTORY: list[ModelMessage] = [ModelRequest(parts=[UserPromptPart("Question")]), ModelResponse(parts=[TextPart("Answer")])]


class StubClock:
    """A clock that a test moves forward."""

    def __init__(self) -> None:
        self.current = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **duration: float) -> None:
        """Move the clock forward."""
        self.current += timedelta(**duration)


@pytest.fixture(name="clock")
def fixture_clock() -> StubClock:
    """Return a clock that stands still until a test moves it."""
    return StubClock()


@pytest.fixture(name="store")
def fixture_store(clock: StubClock) -> ConversationStore:
    """Return an empty store that uses the test's clock."""
    return ConversationStore(clock=clock)


def begin(store: ConversationStore, conversation_id: str | None = None, *, owner: str = "alice", project: str = "demo") -> Conversation:
    """Start a question, in a new conversation unless an ID is given."""
    return store.begin_question(conversation_id, owner_principal_id=owner, project_locator=project)


def ask(store: ConversationStore, conversation_id: str | None = None) -> Conversation:
    """Start a question and end it with an answer."""
    conversation = begin(store, conversation_id)
    store.end_question(conversation, HISTORY)
    return conversation


def test_follow_up_question_continues_the_conversation(store: ConversationStore) -> None:
    """The second question gets the messages of the first."""
    first = ask(store)

    second = begin(store, first.conversation_id)

    assert second.conversation_id == first.conversation_id
    assert second.messages == HISTORY


def test_each_new_conversation_starts_empty(store: ConversationStore) -> None:
    """Conversations do not share messages."""
    first = ask(store)

    second = begin(store)

    assert second.conversation_id != first.conversation_id
    assert second.messages == []


def test_failed_question_keeps_the_earlier_messages(store: ConversationStore) -> None:
    """Ending a question without messages leaves the history as it was."""
    conversation = ask(store)

    store.end_question(begin(store, conversation.conversation_id))

    assert begin(store, conversation.conversation_id).messages == HISTORY


def test_conversation_expires_two_hours_after_the_last_question(store: ConversationStore, clock: StubClock) -> None:
    """The conversation is gone when nobody has asked for two hours."""
    conversation = ask(store)
    clock.advance(hours=2)

    with pytest.raises(ResourceNotFoundError):
        begin(store, conversation.conversation_id)
    assert len(store) == 0


def test_each_question_extends_the_expiry(store: ConversationStore, clock: StubClock) -> None:
    """Two hours count from the last question, not from the first."""
    conversation = ask(store)
    clock.advance(hours=1, minutes=59)
    ask(store, conversation.conversation_id)
    clock.advance(hours=1, minutes=59)

    assert begin(store, conversation.conversation_id).messages == HISTORY


def test_sweep_removes_only_expired_conversations(store: ConversationStore, clock: StubClock) -> None:
    """A conversation that is still answering is kept, however long that takes."""
    ask(store)
    running = begin(store)
    clock.advance(hours=2)
    recent = ask(store)

    assert store.sweep() == 1

    store.end_question(running, HISTORY)
    assert len(store) == 2
    assert begin(store, recent.conversation_id).messages == HISTORY


def test_unavailable_conversations_give_the_same_error(store: ConversationStore, clock: StubClock) -> None:
    """The response must not show whether a conversation of another user or project exists."""
    expired = ask(store)
    clock.advance(hours=2)
    existing = ask(store)

    attempts: list[Callable[[], Conversation]] = [
        lambda: begin(store, "unknown"),
        lambda: begin(store, expired.conversation_id),
        lambda: begin(store, existing.conversation_id, owner="bob"),
        lambda: begin(store, existing.conversation_id, project="other"),
    ]
    errors = []
    for attempt in attempts:
        with pytest.raises(ResourceNotFoundError) as error:
            attempt()
        errors.append(error.value.to_dict())

    assert all(error == errors[0] for error in errors)


def test_second_question_waits_for_the_first(store: ConversationStore) -> None:
    """A conversation answers one question at a time."""
    conversation = begin(store)

    with pytest.raises(ResourceConflictError, match="already answering"):
        begin(store, conversation.conversation_id)

    store.end_question(conversation)
    assert begin(store, conversation.conversation_id) is conversation


def test_question_limit(store: ConversationStore) -> None:
    """The limit is per conversation and the message says what to do."""
    conversation = ask(store)
    for _ in range(MAX_QUESTIONS - 1):
        ask(store, conversation.conversation_id)

    with pytest.raises(ResourceConflictError, match="Start a new chat"):
        begin(store, conversation.conversation_id)
    begin(store)


@pytest.mark.asyncio
async def test_background_task_removes_expired_conversations(clock: StubClock) -> None:
    """Conversations that nobody returns to are removed as well."""
    store = ConversationStore(clock=clock, cleanup_interval_seconds=0.01)
    await store.start()
    try:
        ask(store)
        clock.advance(hours=2)
        async with asyncio.timeout(2):
            while len(store):
                await asyncio.sleep(0.01)
    finally:
        await store.stop()


@pytest.mark.asyncio
async def test_stop_removes_all_conversations(store: ConversationStore) -> None:
    """Nothing is kept when the application stops."""
    await store.start()
    ask(store)

    await store.stop()

    assert len(store) == 0
