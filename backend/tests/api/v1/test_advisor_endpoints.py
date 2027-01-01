"""Tests for the Advisor routes, from the question to the streamed answer."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.authorization.dependencies import get_authorization_service
from backend.app.authorization.models import Grant, ResourceType
from backend.app.core.config import settings
from backend.app.core.operation_manager import operation_manager
from backend.app.main import app
from backend.app.services import project_service, validation_service
from backend.app.services.advisor import agent

PROJECT = "advised"
OTHER_PROJECT = "other"
QUESTIONS = f"/api/v1/projects/{PROJECT}/advisor/questions"
ENTITIES = {
    "site": {
        "type": "fixed",
        "public_id": "site_id",
        "keys": ["site_name"],
        "columns": ["system_id", "site_id", "site_name"],
        "values": [[1, None, "Umeå"]],
    }
}

Model = Callable[[Any], None]


def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Run the structural checks once, and then answer."""
    if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
        return ModelResponse(parts=[TextPart("The project has no errors.")])
    return ModelResponse(parts=[ToolCallPart("run_checks", {"check": "structural"})])


async def never_answer(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
    """Wait until the question is cancelled."""
    await asyncio.Event().wait()
    raise AssertionError("unreachable")


@pytest.fixture(autouse=True)
def reset_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use services that read the projects folder of this test."""
    monkeypatch.setattr(project_service, "_project_service", None)
    monkeypatch.setattr(validation_service, "_validation_service", None)


@pytest.fixture(name="use_model", autouse=True)
def fixture_use_model(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Turn the Advisor on with a scripted model. A test can choose another script before its first question."""
    monkeypatch.setattr(settings, "ADVISOR_BASE_URL", "http://model.test/v1")
    monkeypatch.setattr(settings, "ADVISOR_MODEL", "test-model")

    def use(script: Any) -> None:
        monkeypatch.setattr(agent, "build_model", lambda: FunctionModel(script))

    use(respond)
    with models.override_allow_model_requests(False):
        yield use
    # The operation manager is shared by all tests in the process.
    for operation in operation_manager.list_operations("advisor_question"):
        operation_manager.cleanup_operation(operation.operation_id)


@asynccontextmanager
async def client_for(principal_id: str) -> AsyncIterator[AsyncClient]:
    """Open a client for another user of the running application."""

    async def authenticated_app(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            scope.setdefault("state", {})["authenticated_user"] = principal_id
        await app(scope, receive, send)

    async with AsyncClient(transport=ASGITransport(app=authenticated_app), base_url="http://testserver") as client:
        yield client


async def grant(principal_id: str, project_name: str, role: str) -> None:
    """Give a user a role in one project."""
    repository = (await app.dependency_overrides[get_authorization_service]()).repository
    resource = repository.get_resource_by_locator(ResourceType.PROJECT, project_name)
    repository.add_grant(Grant(principal_id, resource.resource_id, role, datetime.now(UTC), "test-user"))


@pytest.fixture(name="viewer")
async def fixture_viewer(authorized_client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Create two projects and return a client for a user who may only read them."""
    for name in (PROJECT, OTHER_PROJECT):
        project = {"name": name, "data_provider_code": "test-provider", "provider_schema": "schema-one", "entities": ENTITIES}
        response = await authorized_client.post("/api/v1/projects", json=project)
        assert response.status_code == 201, response.text
        await grant("viewer", name, "viewer")
    async with client_for("viewer") as client:
        yield client


async def ask(client: AsyncClient, question: str = "Is my project correct?", **options: Any) -> dict[str, str]:
    """Start a question that must be accepted."""
    response = await client.post(QUESTIONS, json={"question": question, **options})
    assert response.status_code == 202, response.text
    return response.json()


async def read_result(client: AsyncClient, operation_id: str) -> dict[str, Any]:
    """Read the stream to its end and return the last event."""
    response = await client.get(f"/api/v1/operations/{operation_id}/stream")
    assert response.status_code == 200
    events = [line.removeprefix("data: ") for line in response.text.splitlines() if line.startswith("data: ")]
    return json.loads(events[-1])


def read_files(folder: Path) -> dict[str, bytes]:
    """Return the content of every file in a folder."""
    return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


async def test_viewer_gets_an_answer_and_the_project_is_unchanged(viewer: AsyncClient, tmp_path: Path) -> None:
    """Read access is enough, and asking does not change any project file."""
    before = read_files(tmp_path / PROJECT)
    assert before

    started = await ask(viewer, entity_name="site")
    result = await read_result(viewer, started["operation_id"])

    assert (result["status"], result["message"]) == ("completed", "Answer ready")
    assert result["metadata"] == {
        "answer": "The project has no errors.",
        "sources": [
            {"kind": "project", "label": "Read project overview"},
            {"kind": "entity", "label": "Read `site`: saved configuration"},
            {"kind": "check", "label": "Checked the project: structural checks"},
        ],
    }
    assert read_files(tmp_path / PROJECT) == before


async def test_viewer_can_ask_a_follow_up_question(viewer: AsyncClient) -> None:
    """The second question continues the same conversation."""
    first = await ask(viewer)
    await read_result(viewer, first["operation_id"])

    second = await ask(viewer, "And now?", conversation_id=first["conversation_id"])

    assert second["conversation_id"] == first["conversation_id"]
    assert (await read_result(viewer, second["operation_id"]))["status"] == "completed"


async def test_viewer_can_cancel(viewer: AsyncClient, use_model: Model) -> None:
    """The general cancel route needs edit access, so the Advisor has its own."""
    use_model(never_answer)
    started = await ask(viewer)
    operation_id = started["operation_id"]

    assert (await viewer.post(f"/api/v1/operations/{operation_id}/cancel")).status_code == 404
    assert (await viewer.post(f"/api/v1/advisor/questions/{operation_id}/cancel")).status_code == 204

    assert (await read_result(viewer, operation_id))["status"] == "cancelled"
    await ask(viewer, conversation_id=started["conversation_id"])


async def test_failure_is_streamed_with_a_clear_message(viewer: AsyncClient, use_model: Model) -> None:
    """The user sees a message without the text of the exception."""

    def fail(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise RuntimeError("secret detail")

    use_model(fail)
    started = await ask(viewer)

    result = await read_result(viewer, started["operation_id"])

    assert (result["status"], result["error"]) == ("failed", "The Advisor could not answer this question.")
    assert "secret detail" not in json.dumps(result)


async def test_user_without_access_gets_404(viewer: AsyncClient) -> None:
    """The response does not show whether the project or the question exists."""
    started = await ask(viewer)
    async with client_for("stranger") as stranger:
        responses = [
            await stranger.get(f"/api/v1/projects/{PROJECT}/advisor"),
            await stranger.post(QUESTIONS, json={"question": "What is this?"}),
            await stranger.get(f"/api/v1/operations/{started['operation_id']}/stream"),
            await stranger.post(f"/api/v1/advisor/questions/{started['operation_id']}/cancel"),
        ]

    assert [response.status_code for response in responses] == [404] * 4


async def test_conversation_belongs_to_one_user_and_project(viewer: AsyncClient, use_model: Model) -> None:
    """Another reader of the project cannot use the conversation or the question."""
    use_model(never_answer)
    started = await ask(viewer)
    await grant("colleague", PROJECT, "editor")
    follow_up = {"question": "And now?", "conversation_id": started["conversation_id"]}

    async with client_for("colleague") as colleague:
        conversation: Response = await colleague.post(QUESTIONS, json=follow_up)
        stream = await colleague.get(f"/api/v1/operations/{started['operation_id']}/stream")
        cancel = await colleague.post(f"/api/v1/advisor/questions/{started['operation_id']}/cancel")
        unknown = await colleague.post(QUESTIONS, json={**follow_up, "conversation_id": "unknown"})
    other_project = await viewer.post(f"/api/v1/projects/{OTHER_PROJECT}/advisor/questions", json=follow_up)

    assert [response.status_code for response in (conversation, stream, cancel, other_project)] == [404] * 4
    assert conversation.json() == unknown.json() == other_project.json()


async def test_cancel_accepts_only_advisor_questions(viewer: AsyncClient) -> None:
    """A viewer must not be able to cancel another kind of operation."""
    repository = (await app.dependency_overrides[get_authorization_service]()).repository
    resource = repository.get_resource_by_locator(ResourceType.PROJECT, PROJECT)
    operation_id = operation_manager.create_operation("auto_reconcile", "viewer", str(resource.resource_id))
    try:
        response = await viewer.post(f"/api/v1/advisor/questions/{operation_id}/cancel")

        assert response.status_code == 404
        assert not operation_manager.is_cancelled(operation_id)
    finally:
        operation_manager.cleanup_operation(operation_id)


async def test_busy_conversation_gives_409(viewer: AsyncClient, use_model: Model) -> None:
    """A conversation answers one question at a time."""
    use_model(never_answer)
    started = await ask(viewer)

    response = await viewer.post(QUESTIONS, json={"question": "And now?", "conversation_id": started["conversation_id"]})

    assert response.status_code == 409
    assert "already answering" in response.json()["detail"]["message"]


@pytest.mark.parametrize(
    "question, status",
    [
        pytest.param("x" * 4000, 202, id="longest"),
        pytest.param("x" * 4001, 422, id="too long"),
        pytest.param("", 422, id="empty"),
        pytest.param(" \n ", 422, id="blank"),
    ],
)
async def test_question_length(viewer: AsyncClient, question: str, status: int) -> None:
    """A question has 1 to 4,000 characters."""
    response = await viewer.post(QUESTIONS, json={"question": question})

    assert response.status_code == status


async def test_advisor_that_is_not_configured(viewer: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The browser hides the Advisor, and a question is refused."""
    assert (await viewer.get(f"/api/v1/projects/{PROJECT}/advisor")).json() == {"enabled": True}
    monkeypatch.setattr(settings, "ADVISOR_BASE_URL", " ")

    status = await viewer.get(f"/api/v1/projects/{PROJECT}/advisor")
    question = await viewer.post(QUESTIONS, json={"question": "Is my project correct?"})

    assert (status.status_code, status.json()) == (200, {"enabled": False})
    assert question.status_code == 503
    assert operation_manager.list_operations("advisor_question") == []
