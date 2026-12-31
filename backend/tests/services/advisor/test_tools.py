"""Tests for the Advisor tools, called through the agent as the model would call them."""

import copy
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock

import pytest
import yaml
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.models.project import Project, ProjectMetadata
from backend.app.services.advisor import tools
from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.tools import AdvisorDeps, AdvisorSource

ENTITIES: dict[str, dict[str, Any]] = {
    "site": {
        "type": "fixed",
        "public_id": "site_id",
        "keys": ["site_name"],
        "columns": ["site_name"],
        "values": [[f"Site {number}"] for number in range(1, 26)],
    },
    "sample": {
        "type": "sql",
        "data_source": "field_data",
        "public_id": "sample_id",
        "keys": ["sample_name"],
        "columns": ["sample_name", "site_name"],
        "query": "select sample_name, site_name\nfrom samples",
        "foreign_keys": [{"entity": "site", "local_keys": ["site_name"], "remote_keys": ["site_name"]}],
    },
    "sample_note": {"type": "entity", "source": "sample", "columns": ["sample_name"], "keys": ["sample_name"]},
}


@pytest.fixture(autouse=True)
def no_model_requests() -> Iterator[None]:
    """Fail when a test would contact a real model."""
    with models.override_allow_model_requests(False):
        yield


@pytest.fixture(name="project")
def fixture_project(monkeypatch: pytest.MonkeyPatch) -> Project:
    """Serve a small project from a mocked project service. Loading a project adds a name to each entity."""
    project = Project(
        entities={name: {"name": name, **configuration} for name, configuration in copy.deepcopy(ENTITIES).items()},
        options={"data_sources": {"field_data": {"options": {"password": "hunter2"}}}},
        metadata=ProjectMetadata(name="demo", entity_count=len(ENTITIES)),
    )
    service = MagicMock()
    service.load_project.side_effect = lambda name: project.model_copy(deep=True)
    monkeypatch.setattr(tools, "get_project_service", lambda: service)
    return project


async def call_tool(name: str, arguments: dict[str, Any]) -> tuple[ToolReturnPart, AdvisorDeps, list[str]]:
    """Let a scripted model call one tool, and return what the model got back."""
    received: list[ToolReturnPart] = []
    progress: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        received.extend(part for part in messages[-1].parts if isinstance(part, ToolReturnPart))
        return ModelResponse(parts=[TextPart("done") if received else ToolCallPart(name, arguments)])

    deps = AdvisorDeps(project_name="demo", report=progress.append, sources=[])
    await build_agent(FunctionModel(respond)).run("question", deps=deps)
    return received[0], deps, progress


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_read_entity_returns_configuration_and_relationships() -> None:
    """The result has the saved configuration, the foreign keys and the entities that use it."""
    result, deps, progress = await call_tool("read_entity", {"entity_name": "sample"})

    assert result.outcome == "success"
    content = yaml.safe_load(str(result.content))
    assert content["entity"] == "sample"
    assert content["configuration"] == ENTITIES["sample"]
    assert content["foreign_keys"] == [{"entity": "site", "local_keys": ["site_name"], "remote_keys": ["site_name"]}]
    assert content["used_by"] == ["sample_note"]
    assert deps.sources == [AdvisorSource(kind="entity", label="Read `sample`: saved configuration")]
    assert progress == ["Reading `sample`"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_read_entity_limits_fixed_rows() -> None:
    """Twenty rows are shown and the number left out is stated."""
    result, _, _ = await call_tool("read_entity", {"entity_name": "site"})

    content = yaml.safe_load(str(result.content))
    assert content["configuration"]["values"] == ENTITIES["site"]["values"][:20]
    assert content["rows_left_out"] == 5
    assert content["used_by"] == ["sample"]


@pytest.mark.asyncio
async def test_read_entity_limits_rows_in_append(project: Project) -> None:
    """Fixed rows can also be listed in an append item."""
    project.entities["site"]["append"] = [{"type": "fixed", "values": [[f"Extra {number}"] for number in range(23)]}, {"source": "sample"}]

    result, _, _ = await call_tool("read_entity", {"entity_name": "site"})

    content = yaml.safe_load(str(result.content))
    assert len(content["configuration"]["append"][0]["values"]) == 20
    assert content["configuration"]["append"][1] == {"source": "sample"}
    assert content["rows_left_out"] == 5 + 3


@pytest.mark.asyncio
async def test_relationships_are_kept_when_a_large_configuration_is_cut(project: Project) -> None:
    """Only the configuration is shortened, so the model still sees what the entity links to."""
    project.entities["sample"]["query"] = "select " + "x" * 50_000

    result, _, _ = await call_tool("read_entity", {"entity_name": "sample"})

    text = str(result.content)
    assert "[Cut:" in text
    assert "used_by: [sample_note]" in text
    assert "- entity: site" in text


@pytest.mark.asyncio
async def test_read_entity_keeps_directives_as_written(project: Project) -> None:
    """A directive can replace a list, also in an entity that other checks reject."""
    project.entities["site"].update({"values": "@load: sites.csv", "foreign_keys": "@value: entities.sample.foreign_keys"})

    result, _, _ = await call_tool("read_entity", {"entity_name": "site"})

    content = yaml.safe_load(str(result.content))
    assert content["configuration"]["values"] == "@load: sites.csv"
    assert content["foreign_keys"] == "@value: entities.sample.foreign_keys"
    assert "rows_left_out" not in content


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_unknown_entity_lists_the_available_names() -> None:
    """The model gets the names so that it can correct itself, and no source is added."""
    result, deps, _ = await call_tool("read_entity", {"entity_name": "sampel"})

    assert result.outcome == "retried"
    for name in ENTITIES:
        assert name in str(result.content)
    assert deps.sources == []


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_reading_an_entity_twice_adds_one_source() -> None:
    """The user sees each source once."""
    deps = AdvisorDeps(project_name="demo", report=lambda _message: None, sources=[])

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if len(messages) > 1:
            return ModelResponse(parts=[TextPart("done")])
        return ModelResponse(
            parts=[ToolCallPart("read_entity", {"entity_name": "site"}), ToolCallPart("read_entity", {"entity_name": "site"})]
        )

    await build_agent(FunctionModel(respond)).run("question", deps=deps)

    assert len(deps.sources) == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_tool_results_are_filtered(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every result goes through the function that prepares text for the model."""
    prepared: list[object] = []

    def record(value: object) -> str:
        prepared.append(value)
        return "prepared text"

    monkeypatch.setattr(tools, "prepare_for_model", record)

    found, _, _ = await call_tool("read_entity", {"entity_name": "site"})
    unknown, _, _ = await call_tool("read_entity", {"entity_name": "nothing"})

    assert found.content == "prepared text"
    assert unknown.content == "prepared text"
    assert len(prepared) == 2
