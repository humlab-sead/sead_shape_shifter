"""Tests for the service that answers Advisor questions in the background."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any
from unittest.mock import MagicMock

import httpx2
import pytest
from loguru import logger
from pydantic_ai import models
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelRequestRejectedError,
    UnexpectedModelBehavior,
)
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.core.config import settings
from backend.app.core.operation_manager import OperationProgress, OperationStatus, operation_manager
from backend.app.exceptions import ResourceConflictError, ResourceNotFoundError
from backend.app.models.advisor import AdvisorValidationMessage
from backend.app.models.project import Project, ProjectMetadata
from backend.app.services import validation_service
from backend.app.services.advisor.agent import build_model
from backend.app.services.advisor.conversation_store import ConversationStore
from backend.app.services.advisor.service import AdvisorService, StartedQuestion
from backend.app.services.advisor.tools import base, suggest_entity_change
from backend.app.services.shapeshift_service import ShapeShiftService

Respond = Callable[[list[ModelMessage], AgentInfo], ModelResponse | Awaitable[ModelResponse]]

OVERVIEW_SOURCE = {"kind": "project", "label": "Read project overview"}


@pytest.fixture(autouse=True)
def no_model_requests() -> Iterator[None]:
    """Fail when a test would contact a real model."""
    with models.override_allow_model_requests(False):
        yield


@pytest.fixture(name="project_service", autouse=True)
def fixture_project_service(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Serve a project with two entities from a mocked project service."""
    project = Project(
        entities={
            "site": {
                "name": "site",
                "type": "fixed",
                "public_id": "site_id",
                "keys": ["site_name"],
                "columns": ["site_name"],
                "values": [["Umeå"]],
            },
            "sample": {
                "name": "sample",
                "type": "entity",
                "source": "site",
                "public_id": "sample_id",
                "columns": ["site_name"],
                "keys": ["site_name"],
            },
        },
        options={},
        metadata=ProjectMetadata(name="demo", entity_count=2),
    )
    service = MagicMock()
    service.load_project.side_effect = lambda name: project.model_copy(deep=True)
    monkeypatch.setattr(base, "get_project_service", lambda: service)
    return service


@pytest.fixture(name="make_service")
async def fixture_make_service() -> AsyncIterator[Callable[..., AdvisorService]]:
    """Return a function that starts a service with a scripted model. All services are stopped after the test."""
    services: list[AdvisorService] = []

    def make(respond: Respond, **options: Any) -> AdvisorService:
        model = FunctionModel(respond)  # pyright: ignore[reportArgumentType, reportCallIssue]
        service = AdvisorService(model=model, **{"cancel_check_seconds": 0.01, **options})
        services.append(service)
        return service

    yield make
    for service in services:
        await service.stop()
    for operation in operation_manager.list_operations("advisor_question"):
        operation_manager.cleanup_operation(operation.operation_id)


def answer(text: str = "An answer") -> ModelResponse:
    """Return a final answer from the model."""
    return ModelResponse(parts=[TextPart(text)])


def last_prompt(messages: list[ModelMessage]) -> str:
    """Return the text of the most recent question that the model received."""
    return [str(part.content) for message in messages for part in message.parts if isinstance(part, UserPromptPart)][-1]


async def never_answer(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Wait until the question is cancelled."""
    await asyncio.Event().wait()
    raise AssertionError("unreachable")


def ask(service: AdvisorService, question: str = "Why?", **options: Any) -> StartedQuestion:
    """Ask a question as Alice about the demo project."""
    return service.ask(question, **{"owner_principal_id": "alice", "project_resource_id": "1", "project_name": "demo", **options})


def progress_of(started: StartedQuestion) -> OperationProgress:
    """Return the operation of a question, which must still exist."""
    progress = operation_manager.get_progress(started.operation_id)
    assert progress is not None
    return progress


async def wait_until(condition: Callable[[], bool]) -> None:
    """Wait a short time for something that happens in the background."""
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(0.005)


async def finished(started: StartedQuestion) -> OperationProgress:
    """Return the operation of a question after it has ended."""
    await wait_until(lambda: progress_of(started).completed_at is not None)
    return progress_of(started)


async def test_answer_and_sources_are_put_in_the_operation(make_service: Callable[..., AdvisorService]) -> None:
    """The browser reads the answer from the operation, which must be possible to write as JSON."""

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            return answer()
        return ModelResponse(parts=[ToolCallPart("read_entity", {"entity_name": "sample"})])

    progress = await finished(ask(make_service(respond)))

    assert (progress.status, progress.message) == (OperationStatus.COMPLETED, "Answer ready")
    assert (progress.operation_type, progress.owner_principal_id, progress.project_resource_id) == ("advisor_question", "alice", "1")
    assert json.loads(json.dumps(progress.to_dict()))["metadata"] == {
        "answer": "An answer",
        "sources": [OVERVIEW_SOURCE, {"kind": "entity", "label": "Read `sample`: saved configuration"}],
        "suggestion": None,
    }


def call_tools(*calls: ToolCallPart, then: Callable[[], ModelResponse] = lambda: ModelResponse(parts=[TextPart("An answer")])) -> Respond:
    """Return a model that makes one tool call after the other, and then ends the question."""
    remaining = iter(calls)

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        call = next(remaining, None)
        return ModelResponse(parts=[call]) if call else then()

    return respond


def suggest(change: dict[str, Any], entity_name: str = "sample") -> ToolCallPart:
    """Return a call that suggests a change."""
    return ToolCallPart("suggest_entity_change", {"entity_name": entity_name, "settings": change})


@pytest.fixture(name="checked_services")
def fixture_checked_services(project_service: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """Let the real validation and preview services read the same project as the Advisor."""
    previews = ShapeShiftService(project_service=project_service)
    monkeypatch.setattr(validation_service, "get_project_service", lambda: project_service)
    monkeypatch.setattr(suggest_entity_change, "get_shapeshift_service", lambda: previews)


@pytest.mark.usefixtures("checked_services")
async def test_suggestion_is_sent_with_the_answer(make_service: Callable[..., AdvisorService]) -> None:
    """A draft that is refused later does not remove the accepted one. The browser gets it as JSON."""
    calls = [suggest({"drop_duplicates": ["site_name"]}), suggest({"type": "sql"})]

    progress = await finished(ask(make_service(call_tools(*calls))))

    assert progress.status == OperationStatus.COMPLETED, progress.error
    suggestion = json.loads(json.dumps(progress.to_dict()))["metadata"]["suggestion"]
    assert suggestion["entity_name"] == "sample"
    assert suggestion["changed_settings"] == ["drop_duplicates"]
    assert suggestion["configuration"]["drop_duplicates"] == ["site_name"]
    assert (suggestion["rows_before"], suggestion["rows_after"]) == (1, 1)


@pytest.mark.usefixtures("checked_services")
async def test_suggestion_belongs_to_one_question(make_service: Callable[..., AdvisorService]) -> None:
    """The answer to a follow-up question does not repeat it, and starts with three new attempts."""
    refused = suggest({"type": "sql"})
    accepted = suggest({"drop_duplicates": ["site_name"]})
    answers = iter([answer(), answer()])
    responses = iter([refused, refused, accepted, None, None])

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        call = next(responses)
        return ModelResponse(parts=[call]) if call else next(answers)

    service = make_service(respond)
    first = ask(service)
    with_suggestion = await finished(first)
    follow_up = await finished(ask(service, conversation_id=first.conversation_id))

    assert with_suggestion.metadata["suggestion"]["entity_name"] == "sample"
    assert follow_up.metadata["suggestion"] is None


@pytest.mark.usefixtures("checked_services")
async def test_refused_drafts_still_lead_to_an_answer(make_service: Callable[..., AdvisorService]) -> None:
    """Pydantic AI ends a question when a tool asks for another call twice in a row, so a refusal is an ordinary result."""
    calls = [suggest({"type": "sql"}), suggest({"keys": ["a"]}, "unknown"), suggest({"foreign_keys": "site"}), suggest({"keys": ["a"]})]

    progress = await finished(ask(make_service(call_tools(*calls))))

    assert (progress.status, progress.metadata["answer"]) == (OperationStatus.COMPLETED, "An answer")
    assert progress.metadata["suggestion"] is None


@pytest.mark.usefixtures("checked_services")
async def test_failed_question_has_no_suggestion(make_service: Callable[..., AdvisorService]) -> None:
    """The author gets the question back and asks again, so nothing of the first attempt is shown."""

    def fail() -> ModelResponse:
        raise ModelConnectionError("test-model", "no connection")

    progress = await finished(ask(make_service(call_tools(suggest({"drop_duplicates": ["site_name"]}), then=fail))))

    assert (progress.status, progress.metadata) == (OperationStatus.FAILED, {})


@pytest.mark.usefixtures("checked_services")
async def test_cancelled_question_has_no_suggestion(make_service: Callable[..., AdvisorService]) -> None:
    """The suggestion exists already when the user cancels."""
    checked = asyncio.Event()

    async def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if not any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            return ModelResponse(parts=[suggest({"drop_duplicates": ["site_name"]})])
        checked.set()
        return await never_answer(messages, _info)

    service = make_service(respond)
    started = ask(service)
    await wait_until(checked.is_set)
    await service.cancel(started.operation_id)

    assert (progress_of(started).status, progress_of(started).metadata) == (OperationStatus.CANCELLED, {})


async def test_first_question_starts_with_overview_and_selected_entity(make_service: Callable[..., AdvisorService]) -> None:
    """The model gets the overview, the entity and the question, without credentials."""
    prompts: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        prompts.append(last_prompt(messages))
        return answer()

    started = ask(make_service(respond), "What is this? password=hunter2", entity_name="sample")
    progress = await finished(started)

    assert "project: demo" in prompts[0]
    assert "source: site" in prompts[0]
    assert "What is this?" in prompts[0]
    assert "hunter2" not in prompts[0]
    assert progress.metadata["sources"] == [OVERVIEW_SOURCE, {"kind": "entity", "label": "Read `sample`: saved configuration"}]


async def test_selected_entity_that_is_not_saved(make_service: Callable[..., AdvisorService]) -> None:
    """An entity that exists only as an unsaved edit does not end the question. The model is told about it."""
    prompts: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        prompts.append(last_prompt(messages))
        return answer()

    progress = await finished(ask(make_service(respond), entity_name="new_entity"))

    assert progress.status == OperationStatus.COMPLETED
    assert "There is no entity named 'new_entity'" in prompts[0]
    assert progress.metadata["sources"] == [OVERVIEW_SOURCE]


def selected_message(**fields: Any) -> AdvisorValidationMessage:
    """Return a validation message about the entity `sample`, as the browser sends it."""
    message = {"severity": "warning", "category": "data", "entity": "sample", "message": "2 foreign key value(s) not found in 'site'"}
    return AdvisorValidationMessage.model_validate({**message, **fields})


async def _prompt_and_sources(
    make_service: Callable[..., AdvisorService], message: AdvisorValidationMessage, **options: Any
) -> tuple[str, list[dict[str, str]]]:
    """Ask about a validation message, and return what the model received and the sources of the answer."""
    prompts: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        prompts.append(last_prompt(messages))
        return answer()

    progress = await finished(ask(make_service(respond), validation_message=message, **options))
    assert progress.status == OperationStatus.COMPLETED, progress.error
    return prompts[0], progress.metadata["sources"]


async def test_selected_validation_message_is_sent_with_its_entity(make_service: Callable[..., AdvisorService]) -> None:
    """The model gets the message and the entity that it names, and is told that the message can be out of date."""
    message = selected_message(field="site_id", code="FK_DATA_INTEGRITY", suggestion="Compare the key columns")

    prompt, sources = await _prompt_and_sources(make_service, message)

    for text in ("severity: warning", "category: data", "entity: sample", "field: site_id", "code: FK_DATA_INTEGRITY"):
        assert text in prompt
    assert "2 foreign key value(s) not found in 'site'" in prompt
    assert "suggestion: Compare the key columns" in prompt
    assert "shown earlier" in prompt
    assert "full_data" in prompt
    assert "diagnose_link for the codes FK_DATA_INTEGRITY and ROW_COUNT_MISMATCH" in prompt
    assert "source: site" in prompt
    assert sources == [OVERVIEW_SOURCE, {"kind": "entity", "label": "Read `sample`: saved configuration"}]


async def test_validation_message_without_an_entity(make_service: Callable[..., AdvisorService]) -> None:
    """Some messages are about the whole project. Fields without a value are left out."""
    prompt, sources = await _prompt_and_sources(make_service, selected_message(entity=None, category=None))

    assert "not found in 'site'" in prompt
    assert "null" not in prompt
    assert sources == [OVERVIEW_SOURCE]


async def test_validation_message_about_an_entity_that_is_not_saved(make_service: Callable[..., AdvisorService]) -> None:
    """The message can name an entity that has been renamed or removed since it was shown."""
    prompt, sources = await _prompt_and_sources(make_service, selected_message(entity="old_entity"))

    assert "There is no entity named 'old_entity'" in prompt
    assert "not found in 'site'" in prompt
    assert sources == [OVERVIEW_SOURCE]


async def test_selected_entity_is_read_instead_of_the_entity_of_the_message(make_service: Callable[..., AdvisorService]) -> None:
    """An entity that is given with the message is the selected one."""
    _, sources = await _prompt_and_sources(make_service, selected_message(), entity_name="site")

    assert sources == [OVERVIEW_SOURCE, {"kind": "entity", "label": "Read `site`: saved configuration"}]


@pytest.mark.parametrize("field", ["message", "suggestion", "code"])
@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Login failed: password=hunter2", id="plain"),
        # A line break makes YAML put the text in quotation marks, which changes those around the password.
        pytest.param('Login failed\npassword = "hunter2 hunter2"', id="quoted after a line break"),
    ],
)
async def test_validation_message_is_sent_without_credentials(make_service: Callable[..., AdvisorService], field: str, text: str) -> None:
    """A message can repeat the error text of a data source."""
    prompt, _ = await _prompt_and_sources(make_service, selected_message(**{field: text}))

    assert "Login failed" in prompt
    assert "hunter2" not in prompt


async def test_follow_up_question_has_the_earlier_messages(make_service: Callable[..., AdvisorService]) -> None:
    """The model sees the first question and answer, but the overview is not sent again."""
    received: list[list[ModelMessage]] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        received.append(list(messages))
        return answer(f"Answer {len(received)}")

    service = make_service(respond)
    first = ask(service, "First question")
    await finished(first)
    second = ask(service, "Second question", conversation_id=first.conversation_id)
    progress = await finished(second)

    assert second.conversation_id == first.conversation_id
    assert progress.metadata["answer"] == "Answer 2"
    assert "First question" in str(received[1][0])
    assert "Answer 1" in str(received[1][1])
    assert "Second question" in last_prompt(received[1])
    assert "project: demo" not in last_prompt(received[1])
    assert "may have changed" in last_prompt(received[1])
    assert "may have changed" not in last_prompt(received[0])


def _call_tools_forever(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart("project_overview", {})])


def _raise(error: Exception) -> Respond:
    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise error

    return respond


TOO_MANY_STEPS = "The Advisor needed too many steps. Ask a narrower question."
TOO_SLOW = "The Advisor took too long. Ask a narrower question."
TOO_LONG = "The conversation is too long for the model. Start a new chat or ask a narrower question."
UNAVAILABLE = "The model service is not available. Try again later."
NO_ANSWER = "The Advisor could not answer this question."


@pytest.mark.parametrize(
    "respond, expected",
    [
        pytest.param(_call_tools_forever, TOO_MANY_STEPS, id="limit"),
        pytest.param(never_answer, TOO_SLOW, id="time limit"),
        pytest.param(_raise(ModelAPIError("test-model", "secret detail")), UNAVAILABLE, id="redirect"),
        pytest.param(_raise(ModelConnectionError("test-model", "secret detail")), UNAVAILABLE, id="no connection"),
        pytest.param(_raise(ModelAuthenticationError("test-model", "secret detail")), UNAVAILABLE, id="wrong key"),
        pytest.param(_raise(ModelContextWindowExceededError("test-model", "secret detail")), TOO_LONG, id="too much text"),
        pytest.param(_raise(ModelRequestRejectedError("test-model", "secret detail")), NO_ANSWER, id="rejected request"),
        pytest.param(_raise(UnexpectedModelBehavior("secret detail")), NO_ANSWER, id="unusable response"),
        pytest.param(_raise(KeyError("secret detail")), NO_ANSWER, id="unexpected error"),
    ],
)
async def test_failure_messages(
    make_service: Callable[..., AdvisorService], monkeypatch: pytest.MonkeyPatch, respond: Respond, expected: str
) -> None:
    """Each kind of failure gives the user a message, without the text of the exception."""
    if respond is never_answer:
        monkeypatch.setattr(settings, "ADVISOR_TIMEOUT_SECONDS", 0.05)

    progress = await finished(ask(make_service(respond)))

    assert (progress.status, progress.error) == (OperationStatus.FAILED, expected)
    assert progress.metadata == {}


async def test_question_may_use_twenty_tool_calls(make_service: Callable[..., AdvisorService]) -> None:
    """Advice on how to fix an entity needs several tools, and some of them more than once."""
    calls = 0

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        nonlocal calls
        if calls == 20:
            return answer()
        calls += 1
        return ModelResponse(parts=[ToolCallPart("project_overview", {})])

    progress = await finished(ask(make_service(respond)))

    assert progress.status == OperationStatus.COMPLETED, progress.error


@pytest.mark.parametrize(
    "message, expected",
    [
        pytest.param(
            "request exceeds the context window: prompt (1048600 tokens) + max tokens (1000) exceeds the context (1048576)",
            TOO_LONG,
            id="too much text",
        ),
        pytest.param("unsupported value for reasoning_effort: none", NO_ANSWER, id="unsupported setting"),
    ],
)
async def test_rejection_by_a_server_without_an_error_code(monkeypatch: pytest.MonkeyPatch, message: str, expected: str) -> None:
    """The model server in use describes a request that is too long only in its error message, which the library does not recognize."""
    monkeypatch.setattr(settings, "ADVISOR_BASE_URL", "http://model.test/v1")
    monkeypatch.setattr(settings, "ADVISOR_MODEL", "test-model")
    response = {"error": {"type": "invalid_request_error", "message": message}}
    service = AdvisorService(model=build_model(httpx2.MockTransport(lambda _request: httpx2.Response(400, json=response))))

    # The transport answers without a network.
    with models.override_allow_model_requests(True):
        progress = await finished(ask(service))
    await service.stop()
    operation_manager.cleanup_operation(progress.operation_id)

    assert (progress.status, progress.error) == (OperationStatus.FAILED, expected)


async def test_wrong_entity_name_twice_ends_the_question(make_service: Callable[..., AdvisorService]) -> None:
    """A model that keeps asking for an entity that does not exist cannot answer."""

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[ToolCallPart("read_entity", {"entity_name": "unknown"})])

    progress = await finished(ask(make_service(respond)))

    assert progress.error == NO_ANSWER


async def test_project_that_cannot_be_loaded(make_service: Callable[..., AdvisorService], project_service: MagicMock) -> None:
    """The project can be deleted or become unreadable during a conversation."""
    project_service.load_project.side_effect = ResourceNotFoundError("secret detail")

    progress = await finished(ask(make_service(lambda _messages, _info: answer())))

    assert progress.error == NO_ANSWER


async def test_failed_question_keeps_the_earlier_history(make_service: Callable[..., AdvisorService]) -> None:
    """The conversation continues from the last answer."""
    received: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        received.append(str(messages))
        if "Second" in last_prompt(messages):
            raise ModelConnectionError("test-model", "no connection")
        return answer("Answer to the first")

    service = make_service(respond)
    first = ask(service, "First question")
    await finished(first)
    await finished(ask(service, "Second question", conversation_id=first.conversation_id))
    await finished(ask(service, "Third question", conversation_id=first.conversation_id))

    assert "Answer to the first" in received[2]
    assert "Second question" not in received[2]


async def test_cancel_stops_the_question(make_service: Callable[..., AdvisorService]) -> None:
    """The model request is stopped and the conversation can be used at once."""
    requested, stopped = asyncio.Event(), asyncio.Event()

    async def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if "Second" in last_prompt(messages):
            return answer()
        requested.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()
        raise AssertionError("unreachable")

    service = make_service(respond, unread_answer_seconds=60)
    first = ask(service, "First question")
    # The question is already running before the model is called.
    await wait_until(requested.is_set)

    await service.cancel(first.operation_id)

    assert stopped.is_set()
    assert progress_of(first).status == OperationStatus.CANCELLED
    assert progress_of(first).error is None
    second = await finished(ask(service, "Second question", conversation_id=first.conversation_id))
    assert second.status == OperationStatus.COMPLETED


async def test_cancel_before_the_question_has_started(make_service: Callable[..., AdvisorService]) -> None:
    """The conversation is not left waiting for a question that never ran."""
    service = make_service(lambda _messages, _info: answer())
    first = ask(service)
    await service.cancel(first.operation_id)

    second = await finished(ask(service, conversation_id=first.conversation_id))

    assert progress_of(first).status == OperationStatus.CANCELLED
    assert second.status == OperationStatus.COMPLETED


async def test_cancel_through_the_operation_stops_the_question(make_service: Callable[..., AdvisorService]) -> None:
    """The general cancel route sets only the operation's status."""
    service = make_service(never_answer)
    started = ask(service)
    await wait_until(lambda: progress_of(started).status == OperationStatus.RUNNING)

    operation_manager.cancel_operation(started.operation_id)

    await wait_until(lambda: service.running_questions == 0)
    assert progress_of(started).status == OperationStatus.CANCELLED


async def test_cancel_after_the_answer_keeps_the_answer(make_service: Callable[..., AdvisorService]) -> None:
    """A late cancel request does not turn a finished question into a cancelled one."""
    service = make_service(lambda _messages, _info: answer())
    started = ask(service)
    await finished(started)

    await service.cancel(started.operation_id)

    assert progress_of(started).status == OperationStatus.COMPLETED


async def test_question_stops_when_nobody_waits_for_it(make_service: Callable[..., AdvisorService]) -> None:
    """The operation is deleted when the browser disconnects."""
    service = make_service(never_answer)
    started = ask(service)
    await wait_until(lambda: progress_of(started).status == OperationStatus.RUNNING)

    operation_manager.cleanup_operation(started.operation_id)

    await wait_until(lambda: service.running_questions == 0)
    assert operation_manager.get_progress(started.operation_id) is None


async def test_answer_that_arrives_after_the_browser_left(make_service: Callable[..., AdvisorService]) -> None:
    """The user never saw this answer, so it does not become part of the conversation."""
    received: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        received.append(str(messages))
        if len(received) == 1:
            operation_manager.cleanup_operation(first.operation_id)
        return answer(f"Answer {len(received)}")

    service = make_service(respond)
    first = ask(service)
    await wait_until(lambda: service.running_questions == 0)
    await finished(ask(service, conversation_id=first.conversation_id))

    assert "Answer 1" not in received[1]


async def test_questions_wait_for_a_free_slot(make_service: Callable[..., AdvisorService], monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the configured number of questions runs at the same time, and waiting does not use up the time limit."""
    monkeypatch.setattr(settings, "ADVISOR_MAX_CONCURRENT_QUESTIONS", 1)
    release = asyncio.Event()

    async def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        await release.wait()
        return answer()

    service = make_service(respond)
    first, second = ask(service), ask(service)
    await wait_until(lambda: progress_of(first).status == OperationStatus.RUNNING)
    await wait_until(lambda: progress_of(second).message == "Waiting for a free slot")
    assert progress_of(second).status == OperationStatus.PENDING

    release.set()

    assert (await finished(first)).status == OperationStatus.COMPLETED
    assert (await finished(second)).status == OperationStatus.COMPLETED


async def test_waiting_question_can_be_cancelled(make_service: Callable[..., AdvisorService], monkeypatch: pytest.MonkeyPatch) -> None:
    """Cancelling while waiting does not take or lose a slot."""
    monkeypatch.setattr(settings, "ADVISOR_MAX_CONCURRENT_QUESTIONS", 1)
    service = make_service(lambda messages, info: never_answer(messages, info) if "Block" in last_prompt(messages) else _async_answer())
    blocking, waiting = ask(service, "Block"), ask(service)
    await wait_until(lambda: progress_of(waiting).message == "Waiting for a free slot")

    await service.cancel(waiting.operation_id)
    assert service.running_questions == 1
    await service.cancel(blocking.operation_id)

    assert (await finished(ask(service))).status == OperationStatus.COMPLETED


async def test_cancelled_question_that_gets_a_slot_stays_cancelled(
    make_service: Callable[..., AdvisorService], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The slot can become free before the next check for cancellation. The stream ends only with a final status."""
    monkeypatch.setattr(settings, "ADVISOR_MAX_CONCURRENT_QUESTIONS", 1)
    service = make_service(never_answer, cancel_check_seconds=0.1)
    blocking, waiting = ask(service), ask(service)
    await wait_until(lambda: progress_of(waiting).message == "Waiting for a free slot")

    operation_manager.cancel_operation(waiting.operation_id)
    await service.cancel(blocking.operation_id)
    await wait_until(lambda: service.running_questions == 0)

    assert progress_of(waiting).status == OperationStatus.CANCELLED


async def _async_answer() -> ModelResponse:
    return answer()


async def test_second_question_while_one_is_running(make_service: Callable[..., AdvisorService]) -> None:
    """The second question is refused and does not create an operation."""
    service = make_service(never_answer)
    started = ask(service)

    with pytest.raises(ResourceConflictError, match="already answering"):
        ask(service, conversation_id=started.conversation_id)

    assert len(operation_manager.list_operations("advisor_question")) == 1


async def test_progress_shows_the_running_tool(make_service: Callable[..., AdvisorService]) -> None:
    """The user sees what the Advisor is reading."""
    shown: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        shown.append(progress_of(started).message)
        if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            return answer()
        return ModelResponse(parts=[ToolCallPart("read_entity", {"entity_name": "sample"})])

    started = ask(make_service(respond))
    await finished(started)

    assert shown == ["Thinking", "Reading `sample`"]


async def test_unread_answer_is_removed(make_service: Callable[..., AdvisorService]) -> None:
    """An answer does not stay in memory when no browser reads it."""
    service = make_service(lambda _messages, _info: answer(), unread_answer_seconds=0.05)
    started = ask(service)
    await finished(started)

    await wait_until(lambda: operation_manager.get_progress(started.operation_id) is None)


async def test_stop_ends_running_questions() -> None:
    """The application does not wait for the model when it shuts down."""
    conversations = ConversationStore()
    service = AdvisorService(model=FunctionModel(never_answer), conversations=conversations)
    await service.start()
    started = ask(service)
    await wait_until(lambda: progress_of(started).status == OperationStatus.RUNNING)

    await service.stop()

    assert service.running_questions == 0
    assert len(conversations) == 0
    operation_manager.cleanup_operation(started.operation_id)


@pytest.mark.parametrize("fails", [False, True])
async def test_log_has_no_text_from_the_question_or_answer(make_service: Callable[..., AdvisorService], fails: bool) -> None:
    """The log has the operation, tools, duration, tokens and type of error, also at the lowest level."""

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        returned = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        if not returned:
            return ModelResponse(parts=[ToolCallPart("read_entity", {"entity_name": "sample"})])
        if fails:
            # The model can also put text from the question in a tool argument, which is then shown as progress.
            return ModelResponse(parts=[ToolCallPart("read_entity", {"entity_name": "private question"})])
        return answer("private answer")

    lines: list[str] = []
    sink = logger.add(lines.append, level="TRACE", format="{level} {message} {exception}")
    try:
        message = selected_message(message="private message", suggestion="private suggestion")
        started = ask(make_service(respond), "private question", validation_message=message)
        progress = await finished(started)
        await wait_until(lambda: any("Advisor question" in line for line in lines))
    finally:
        logger.remove(sink)

    log = "\n".join(lines)
    assert "private" not in log
    summary = next(line for line in lines if "Advisor question" in line)
    assert started.operation_id in summary
    assert "read_entity" in summary
    assert "tokens" in summary
    if fails:
        assert progress.error == NO_ANSWER
        assert "ToolRetriesExceeded" in summary


@pytest.mark.usefixtures("checked_services")
@pytest.mark.parametrize(
    "change, fails, accepted",
    [
        pytest.param({"extra_columns": {"private": "site_name"}}, False, True, id="accepted"),
        pytest.param({"private": "private"}, False, False, id="refused"),
        pytest.param({"extra_columns": {"private": "site_name"}}, True, False, id="error in a check"),
    ],
)
async def test_advisor_does_not_log_a_suggested_change(
    make_service: Callable[..., AdvisorService],
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, Any],
    fails: bool,
    accepted: bool,
) -> None:
    """The Advisor logs the type of an error. The services that it calls write the same lines as for any other preview."""
    if fails:
        monkeypatch.setattr(suggest_entity_change, "run_structural_checks", MagicMock(side_effect=ValueError("private")))
    lines: list[str] = []
    sink = logger.add(lines.append, level="TRACE", filter="backend.app.services.advisor", format="{message} {exception}")
    try:
        progress = await finished(ask(make_service(call_tools(suggest(change)))))
        await wait_until(lambda: any("Advisor question" in line for line in lines))
    finally:
        logger.remove(sink)

    assert (progress.metadata["suggestion"] is not None) is accepted
    assert "private" not in "\n".join(lines)
    assert any("suggest_entity_change" in line for line in lines)
    assert any("ValueError" in line for line in lines) is fails
