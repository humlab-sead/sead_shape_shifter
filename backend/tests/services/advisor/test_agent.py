"""Tests for the Advisor agent and its connection to the model server."""

import json
import os
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import httpx2
import pytest
import yaml
from pydantic import SecretStr
from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.core.config import settings
from backend.app.services.advisor.agent import RULES_FILE, build_agent, build_model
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


def read_instructions(request: httpx2.Request) -> str:
    """Return the instructions in a request to the model, as one line."""
    messages: list[dict[str, Any]] = json.loads(request.content)["messages"]
    return " ".join(" ".join(message["content"] for message in messages if message["role"] != "user").split())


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
        "diagnose_link": ["entity_name", "parent_entity"],
        "preview_entity": ["entity_name"],
        "project_overview": [],
        "read_check_source": ["message", "function_name"],
        "read_entity": ["entity_name"],
        "read_target_entity": ["entity_name"],
        "run_checks": ["check", "entity_name", "full_data"],
        "search_documentation": ["query"],
        "suggest_entity_change": ["entity_name", "settings", "remove"],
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
    assert [tool.name for tool in tools] == [
        "preview_entity",
        "run_checks",
        "diagnose_link",  # Its file imports the two files above.
        "project_overview",
        "read_check_source",
        "read_entity",
        "read_target_entity",
        "search_documentation",
        "suggest_entity_change",
        "count_entities",
    ]
    assert tools[-1].description == "Count the entities in the project."
    assert await count_entities(MagicMock()) == "3"


@pytest.mark.asyncio
async def test_model_is_told_to_search_the_documentation_for_help_with_the_application() -> None:
    """Without this rule the model made up a procedure from the project's settings."""
    _, requests = await ask(lambda _request: completion("An answer"))

    instructions = read_instructions(requests[0])
    assert "call search_documentation" in instructions
    assert "user guide under **Help**" in instructions
    assert "cannot read the Shape Shifter documentation" not in instructions


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rule",
    [
        "you can suggest a change to one saved entity. The author reviews the change and decides whether to save it.",
        "Call suggest_entity_change when the author asks for a change or a fix, not when the question only asks for an explanation.",
        "Read the entity with read_entity first.",
        "Send a setting that changes completely, including the parts that stay the same.",
        "A change always applies to the saved entity, not to your earlier suggestion.",
        "Do not repeat the YAML.",
        "Never say that the change is made or saved.",
        "Never present a refused draft as checked.",
        "A link without how is an inner join. It drops rows that have no match in the parent, whatever the constraints say.",
    ],
)
async def test_model_is_told_how_to_suggest_a_change(rule: str) -> None:
    """The author sees the difference next to the answer, and nothing is saved until they save it."""
    _, requests = await ask(lambda _request: completion("An answer"))

    assert rule in read_instructions(requests[0])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rule",
    [
        "Call diagnose_link when the author asks whether a warning about a link is real, how many rows it affects, or why rows disappear.",
        "Use it instead of run_checks for a message with the code FK_DATA_INTEGRITY or ROW_COUNT_MISMATCH",
        "Before you explain a diagnosis, read both entities of the link with read_entity. Say how many rows were compared",
        "the local column holds codes from the source, the other values match only by chance. Then the whole link is wrong",
        "suggest the column of the parent that holds the same codes as the remote key. Never suggest the parent's public_id for this",
        "the link and the data check both compare the local values with the parent's system_id, not with its public_id.",
        "If they are system_id values of the parent, say that the link itself works and finds its rows",
        "If they are public IDs, say that the link finds the wrong rows or none",
        "When a warning was not examined, say why. That does not make it a false alarm.",
        "row_count_checked is false, say that the link can lose or repeat rows without a warning.",
        "Call read_check_source when the author doubts a message, or asks which check reports it or what a check does.",
        "Name the check in your answer",
        "Call a message a false alarm only when both the code of the check and the project's data or settings show that it is wrong.",
        "ask the author to report it to a maintainer. Otherwise, say that you could not confirm that it is a false alarm.",
    ],
)
async def test_model_is_told_how_to_investigate_a_message(rule: str) -> None:
    """The author acts on the answer, so a real problem must not be called a false alarm."""
    _, requests = await ask(lambda _request: completion("An answer"))

    assert rule in read_instructions(requests[0])


@pytest.mark.asyncio
async def test_request_has_the_reviewed_rules() -> None:
    """Each rule is sent with its title, its caveats, and a note when it is provisional."""
    _, requests = await ask(lambda _request: completion("An answer"))

    instructions = read_instructions(requests[0])
    rules = yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))["rules"]
    assert [rule["id"] for rule in rules] == [
        "shapeshifter.validation.check-coverage",
        "shapeshifter.config.directives",
        "shapeshifter.identity.core-foreign-key",
        "shapeshifter.target-model.conformance",
        "shapeshifter.provider.binding",
        "shapeshifter.materialized.sidecar",
        "sims.identity.responsibilities",
        "reconciliation.types.live-manifest",
    ]
    for rule in rules:
        for text in (rule["title"], rule["rule"], *rule["caveats"]):
            assert " ".join(text.split()) in instructions
    assert "SIMS identity design and reconciliation responsibilities (provisional)" in instructions
    assert instructions.count("(provisional)") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["at the actual read", "caches manifests by default", "logs the response body", "Phase 1"])
async def test_request_has_no_caveats_about_the_application_code(text: str) -> None:
    """These caveats were written for the developers of the Advisor, not for its users."""
    _, requests = await ask(lambda _request: completion("An answer"))

    assert text not in read_instructions(requests[0])


def test_banner_and_version_check_are_off() -> None:
    """Pydantic AI must not contact its own server to look for updates."""
    assert "PYDANTIC_AI_NO_BANNER" in os.environ
    assert "PYDANTIC_AI_NO_VERSION_CHECK" in os.environ
