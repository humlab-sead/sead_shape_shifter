"""Tests for the Advisor agent and its connection to the model server."""

import json
import os
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import httpx2
import pytest
from pydantic import SecretStr
from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.core.config import settings
from backend.app.services.advisor.agent import build_agent, build_model
from backend.app.services.advisor.tools import AdvisorDeps, Tools, ToolsRegistry

HOST = "model.test"


@pytest.fixture(autouse=True)
def advisor_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure a model server that does not exist."""
    monkeypatch.setattr(settings, "ADVISOR_BASE_URL", f"http://{HOST}/v1")
    monkeypatch.setattr(settings, "ADVISOR_MODEL", "test-model")
    monkeypatch.setattr(settings, "ADVISOR_API_KEY", None)
    monkeypatch.setattr(settings, "ADVISOR_REASONING_EFFORT", "low")


def make_deps() -> AdvisorDeps:
    """Return dependencies for a question that needs no tool."""
    return AdvisorDeps(project_name="demo", report=lambda _message: None, sources=[])


def completion(text: str) -> httpx2.Response:
    """Return a minimal chat completion."""
    message = {"role": "assistant", "content": text}
    return httpx2.Response(
        200,
        json={
            "id": "1",
            "object": "chat.completion",
            "created": 1,
            "model": "test-model",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        },
    )


async def ask(respond: Callable[[httpx2.Request], httpx2.Response]) -> tuple[str, list[httpx2.Request]]:
    """Ask one question through a transport that records requests instead of sending them."""
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return respond(request)

    result = await build_agent(build_model(httpx2.MockTransport(handle))).run("question", deps=make_deps())
    return result.output, requests


@pytest.mark.asyncio
async def test_request_goes_to_the_configured_server_with_the_configured_model() -> None:
    """The URL, model and reasoning effort come from the settings."""
    answer, requests = await ask(lambda _request: completion("An answer"))

    assert answer == "An answer"
    assert [str(request.url) for request in requests] == [f"http://{HOST}/v1/chat/completions"]
    body: dict[str, Any] = json.loads(requests[0].content)
    assert body["model"] == "test-model"
    assert body["reasoning_effort"] == "low"


@pytest.mark.asyncio
async def test_redirect_is_not_followed() -> None:
    """A redirect could send project content to another server."""
    requests: list[httpx2.Request] = []

    def redirect(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(307, headers={"location": "http://elsewhere.test/v1/chat/completions"})

    with pytest.raises(ModelAPIError):
        await ask(redirect)

    assert {request.url.host for request in requests} == {HOST}


@pytest.mark.asyncio
async def test_failed_request_is_retried_once() -> None:
    """A short interruption is retried, but the user does not wait for many attempts."""
    requests: list[httpx2.Request] = []

    def fail(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(503, headers={"retry-after-ms": "1"})

    with pytest.raises(ModelAPIError):
        await ask(fail)

    assert len(requests) == 2


@pytest.mark.asyncio
async def test_openai_key_from_the_environment_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The OpenAI client uses OPENAI_API_KEY by default, which belongs to another service."""
    monkeypatch.setenv("OPENAI_API_KEY", "key-for-openai")
    monkeypatch.setenv("OPENAI_ADMIN_KEY", "admin-key-for-openai")

    _, requests = await ask(lambda _request: completion("An answer"))

    assert not any("for-openai" in value for value in requests[0].headers.values())


@pytest.mark.asyncio
async def test_configured_key_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A server that needs a key gets the one from the Advisor settings."""
    monkeypatch.setattr(settings, "ADVISOR_API_KEY", SecretStr("advisor-key"))

    _, requests = await ask(lambda _request: completion("An answer"))

    assert requests[0].headers["authorization"] == "Bearer advisor-key"


def test_proxy_settings_from_the_environment_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy variable must not route project content through another server."""
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.test:3128")

    http_client = build_model().client._client  # pylint: disable=protected-access

    assert http_client.trust_env is False
    assert http_client.follow_redirects is False


@pytest.mark.parametrize("name", ["ADVISOR_BASE_URL", "ADVISOR_MODEL"])
def test_model_is_not_built_without_configuration(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Without a URL the OpenAI client would use the public OpenAI service."""
    monkeypatch.setattr(settings, name, " ")

    with pytest.raises(ValueError, match="not configured"):
        build_model()


@pytest.mark.asyncio
async def test_agent_offers_tools_without_a_project_argument() -> None:
    """The application chooses the project, so the model must not be able to name one."""
    offered: list[AgentInfo] = []

    def respond(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.append(info)
        return ModelResponse(parts=[TextPart("done")])

    await build_agent(FunctionModel(respond)).run("question", deps=make_deps())

    arguments = {tool.name: list(tool.parameters_json_schema["properties"]) for tool in offered[0].function_tools}
    assert arguments == {
        "project_overview": [],
        "read_entity": ["entity_name"],
        "run_checks": ["check", "entity_name", "full_data"],
    }
    assert "tool results" in (offered[0].instructions or "")


@pytest.mark.asyncio
async def test_agent_offers_each_registered_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    """Registering a tool is enough to offer it. The order is fixed, so that each request lists the tools alike."""
    monkeypatch.setattr(ToolsRegistry, "items", dict(Tools.items))
    offered: list[AgentInfo] = []

    @Tools.register()
    async def count_entities(_ctx: RunContext[AdvisorDeps]) -> str:
        """Count the entities in the project."""
        return "3"

    def respond(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.append(info)
        return ModelResponse(parts=[TextPart("done")])

    await build_agent(FunctionModel(respond)).run("question", deps=make_deps())

    tools = offered[0].function_tools
    assert [tool.name for tool in tools] == ["project_overview", "read_entity", "run_checks", "count_entities"]
    assert tools[-1].description == "Count the entities in the project."
    assert await count_entities(MagicMock()) == "3"


@pytest.mark.asyncio
async def test_model_is_told_to_refer_to_the_user_guide_for_help_with_the_application() -> None:
    """No tool reads the documentation. Without this rule the model made up a procedure from the project's settings."""
    _, requests = await ask(lambda _request: completion("An answer"))

    messages: list[dict[str, Any]] = json.loads(requests[0].content)["messages"]
    instructions = " ".join(message["content"] for message in messages if message["role"] != "user")
    assert "You cannot read the Shape Shifter documentation." in instructions
    assert "user guide under **Help**" in instructions


def test_banner_and_version_check_are_off() -> None:
    """Pydantic AI must not contact its own server to look for updates."""
    assert "PYDANTIC_AI_NO_BANNER" in os.environ
    assert "PYDANTIC_AI_NO_VERSION_CHECK" in os.environ
