"""Tests for the Advisor tools, called through the agent as the model would call them."""

import asyncio
import copy
from collections.abc import Iterator
from datetime import date
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, create_autospec

import numpy as np
import pandas as pd
import pytest
import yaml
from httpx import AsyncClient
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.exceptions import ConfigurationError, DataIntegrityError
from backend.app.models.project import Project, ProjectIdentityOverride, ProjectMetadata
from backend.app.models.shapeshift import ColumnInfo, PreviewResult
from backend.app.models.validation import (
    DataValidationMode,
    DataValidationStatus,
    EntityDataValidationResult,
    EntityDataValidationStatus,
    ValidationCategory,
    ValidationError,
    ValidationResult,
)
from backend.app.services import project_service, validation_service
from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.tools import (
    AdvisorDeps,
    AdvisorSource,
    base,
    preview_entity,
    project_overview,
    read_entity,
    run_checks,
)
from backend.app.services.shapeshift_service import ShapeShiftService
from backend.app.services.validation_service import ValidationService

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

# The project has site and sample. The other entities exist only in the target model.
TARGET_MODEL: dict[str, Any] = {
    "model": {"name": "Small Model", "version": "1.0.0"},
    "entities": {
        "location": {"role": "lookup", "required": True, "target_table": "tbl_locations", "public_id": "location_id"},
        "site_location": {"role": "bridge", "public_id": "site_location_id", "foreign_keys": [{"entity": "site"}, {"entity": "location"}]},
        "site": {"role": "fact", "required": True, "target_table": "tbl_sites", "public_id": "site_id"},
        "method": {"role": "lookup", "target_table": "tbl_methods", "public_id": "method_id"},
        "sample": {
            "role": "fact",
            "description": "A physical sample.",
            "target_table": "tbl_samples",
            "public_id": "physical_sample_id",
            "columns": {
                "sample_name": {"required": True, "type": "string", "nullable": False},
                "note": {"required": False, "type": "string"},
            },
            "unique_sets": [["sample_name"]],
            "foreign_keys": [
                {"entity": "site", "required": True},
                {"entity": "method"},
                {"entity": "location", "required": True, "via": "site_location"},
                {"entity": "location", "required_when": {"has_new_rows": "sample"}},
            ],
        },
    },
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
    monkeypatch.setattr(base, "get_project_service", lambda: service)
    monkeypatch.setattr(validation_service, "get_project_service", lambda: service)
    return project


@pytest.fixture(name="target_project")
def fixture_target_project(project: Project) -> Project:
    """Give the project a target model."""
    assert project.metadata is not None
    project.metadata.target_model = copy.deepcopy(TARGET_MODEL)
    return project


@pytest.fixture(name="checks")
def fixture_checks(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the validation service with one that returns the results a test sets."""
    checks = create_autospec(ValidationService, instance=True)
    monkeypatch.setattr(run_checks, "get_validation_service", lambda: checks)
    return checks


@pytest.fixture(name="previews")
def fixture_previews(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the preview service with one that returns the results a test sets."""
    previews = create_autospec(ShapeShiftService, instance=True)
    monkeypatch.setattr(preview_entity, "get_shapeshift_service", lambda: previews)
    return previews


def make_preview(rows: list[dict[str, Any]], total_rows: int | None = None) -> PreviewResult:
    """Return a preview of `sample` with these rows, in which the first column is a key."""
    columns = [ColumnInfo(name=name, data_type="text", is_key=position == 0) for position, name in enumerate(rows[0])]
    return PreviewResult(
        entity_name="sample",
        rows=rows,
        columns=columns,
        total_rows_in_preview=len(rows),
        estimated_total_rows=len(rows) if total_rows is None else total_rows,
        execution_time_ms=1,
    )


def make_issue(entity: str | None = None, severity: Any = "error", **details: Any) -> ValidationError:
    """Return a validation issue with a message that names its entity."""
    return ValidationError(severity=severity, entity=entity, **{"message": f"Problem in {entity}", **details})


def completed_data_check(**result: Any) -> ValidationResult:
    """Return the result of a data check that ran."""
    return ValidationResult(is_valid=not result.get("errors"), status=DataValidationStatus.COMPLETED, **result)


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

    monkeypatch.setattr(read_entity, "prepare_for_model", record)
    monkeypatch.setattr(base, "prepare_for_model", record)

    found, _, _ = await call_tool("read_entity", {"entity_name": "site"})
    unknown, _, _ = await call_tool("read_entity", {"entity_name": "nothing"})

    assert found.content == "prepared text"
    assert unknown.content == "prepared text"
    assert len(prepared) == 2


@pytest.mark.asyncio
async def test_project_overview_describes_the_project(project: Project) -> None:
    """The result has each entity's type and dependencies, the target model and the provider pair."""
    assert project.metadata is not None
    project.metadata.target_model = "@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml"
    project.metadata.data_provider_code = "test-provider"
    project.metadata.provider_schema = "schema-one"

    result, deps, progress = await call_tool("project_overview", {})

    assert result.outcome == "success"
    assert yaml.safe_load(str(result.content)) == {
        "project": "demo",
        "target_model": "@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml",
        "data_provider_code": "test-provider",
        "provider_schema": "schema-one",
        "cycles": [],
        "entities": {
            "site": {"type": "fixed", "depends_on": []},
            "sample": {"type": "sql", "depends_on": ["site"]},
            "sample_note": {"type": "entity", "depends_on": ["sample"]},
        },
    }
    assert deps.sources == [AdvisorSource(kind="project", label="Read project overview")]
    assert progress == ["Reading the project overview"]


@pytest.mark.asyncio
async def test_project_overview_names_an_inline_target_model(project: Project) -> None:
    """A target model written in the project is shown by name, without its content."""
    assert project.metadata is not None
    project.metadata.target_model = {"model": {"name": "Small Model", "version": "1.0.0"}, "entities": {"location": {"role": "lookup"}}}

    result, _, _ = await call_tool("project_overview", {})

    assert yaml.safe_load(str(result.content))["target_model"] == "Small Model"
    assert "location" not in str(result.content)


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_project_overview_says_what_is_not_set() -> None:
    """An empty YAML value is easy to misread, so missing settings are written out."""
    result, _, _ = await call_tool("project_overview", {})

    content = yaml.safe_load(str(result.content))
    assert [content[key] for key in ("target_model", "data_provider_code", "provider_schema")] == ["not set"] * 3


@pytest.mark.asyncio
async def test_project_overview_lists_cycles(project: Project) -> None:
    """The entities of a cycle are shown in order."""
    project.entities["site"]["depends_on"] = ["sample_note"]

    result, _, _ = await call_tool("project_overview", {})

    content = yaml.safe_load(str(result.content))
    assert content["cycles"] == [["site", "sample_note", "sample", "site"]]
    assert content["entities"]["site"]["depends_on"] == ["sample_note"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "configuration",
    [
        pytest.param({"foreign_keys": "@value: entities.sample.foreign_keys"}, id="directive instead of a list"),
        pytest.param({"source": ["sample"]}, id="list instead of a name"),
    ],
)
async def test_project_overview_without_dependencies(project: Project, configuration: dict[str, Any]) -> None:
    """One entity that cannot be analyzed must not hide the rest of the project."""
    project.entities["site"].update(configuration)

    result, deps, _ = await call_tool("project_overview", {})

    content = yaml.safe_load(str(result.content))
    assert content["entities"] == {"site": {"type": "fixed"}, "sample": {"type": "sql"}, "sample_note": {"type": "entity"}}
    assert content["dependencies"].startswith("unavailable")
    assert "cycles" not in content
    assert len(deps.sources) == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_project_overview_when_the_project_cannot_be_analyzed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The error that the dependency service raises on purpose is handled the same way."""
    service = MagicMock()
    service.analyze_dependencies.side_effect = DataIntegrityError(message="Failed to initialize project")
    monkeypatch.setattr(project_overview, "get_dependency_service", lambda: service)

    result, _, _ = await call_tool("project_overview", {})

    assert yaml.safe_load(str(result.content))["dependencies"].startswith("unavailable")


@pytest.mark.asyncio
async def test_project_overview_leaves_out_connection_settings(project: Project) -> None:
    """The project options can hold connection settings, which are never sent."""
    project.options["data_sources"]["field_data"]["options"]["host"] = "database.internal"

    result, _, _ = await call_tool("project_overview", {})

    assert result.outcome == "success"
    for text in ("options", "field_data", "database.internal", "hunter2"):
        assert text not in str(result.content)


@pytest.mark.asyncio
async def test_project_overview_leaves_out_planned_entities(project: Project) -> None:
    """The dependency graph includes entities from the task list that do not exist yet."""
    project.task_list = {"todo": ["planned_entity"]}

    result, _, _ = await call_tool("project_overview", {})

    assert list(yaml.safe_load(str(result.content))["entities"]) == list(ENTITIES)


@pytest.mark.asyncio
async def test_project_overview_accepts_an_invalid_dependency_name(project: Project) -> None:
    """A number in depends_on is an error in the project, not in the overview."""
    project.entities["site"]["depends_on"] = [7, "other"]

    result, _, _ = await call_tool("project_overview", {})

    assert yaml.safe_load(str(result.content))["entities"]["site"]["depends_on"] == [7, "other"]


@pytest.mark.asyncio
async def test_structural_check_matches_the_validation_route(monkeypatch: pytest.MonkeyPatch, authorized_client: AsyncClient) -> None:
    """The Advisor reports the same errors and warnings as the Validate tab."""
    monkeypatch.setattr(project_service, "_project_service", None)
    monkeypatch.setattr(validation_service, "_validation_service", None)
    created = await authorized_client.post(
        "/api/v1/projects",
        json={
            "name": "demo",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": {**ENTITIES, "sample_note": {**ENTITIES["sample_note"], "source": "missing_entity"}},
        },
    )
    assert created.status_code == 201, created.text
    route_result = (await authorized_client.post("/api/v1/projects/demo/validate")).json()

    result, deps, progress = await call_tool("run_checks", {"check": "structural"})

    content = yaml.safe_load(str(result.content))
    shown = ("severity", "entity", "field", "code", "message", "suggestion")
    assert route_result["errors"]
    assert content["issues"] == [
        {key: issue[key] for key in shown if issue[key]} for issue in route_result["errors"] + route_result["warnings"]
    ]
    assert (content["errors"], content["warnings"]) == (route_result["error_count"], route_result["warning_count"])
    assert (content["check"], content["scope"], content["ran"]) == ("structural", "whole project", True)
    assert deps.sources == [AdvisorSource(kind="check", label="Checked the project: structural checks")]
    assert progress == ["Running structural checks for the project"]


@pytest.mark.asyncio
async def test_structural_check_includes_errors_from_loading(project: Project) -> None:
    """Errors found while loading are part of the current state of the project."""
    project.load_errors = [make_issue("site", code="LOAD_ERROR")]

    result, _, _ = await call_tool("run_checks", {"check": "structural"})

    assert yaml.safe_load(str(result.content))["issues"][0]["code"] == "LOAD_ERROR"


@pytest.mark.asyncio
async def test_structural_check_of_one_entity(project: Project) -> None:
    """Problems in other entities are not reported for this one."""
    project.entities["sample"]["foreign_keys"][0]["entity"] = "missing_parent"
    project.entities["sample_note"]["source"] = "missing_source"

    result, deps, _ = await call_tool("run_checks", {"check": "structural", "entity_name": "sample"})

    content = yaml.safe_load(str(result.content))
    assert content["scope"] == "entity 'sample'"
    assert content["ran"] is True
    assert content["errors"] > 0
    assert "missing_parent" in str(content["issues"])
    assert "missing_source" not in str(content["issues"])
    assert deps.sources == [AdvisorSource(kind="check", label="Checked `sample`: structural checks")]


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_name, subject", [(None, "the project"), ("sample", "`sample`")])
async def test_structural_check_that_could_not_start(project: Project, entity_name: str | None, subject: str) -> None:
    """A file that cannot be read stops the check, so the rest of the configuration has not been checked."""
    project.entities["site"]["values"] = "@include: no_such_file.yml"

    result, deps, _ = await call_tool("run_checks", {"check": "structural", "entity_name": entity_name})

    content = yaml.safe_load(str(result.content))
    assert content["ran"] is False
    assert "no_such_file.yml" in content["reason"]
    assert "no_such_file.yml" in str(content["issues"])
    assert deps.sources == [AdvisorSource(kind="check", label=f"Could not check {subject}: structural checks")]


@pytest.mark.asyncio
async def test_structural_check_of_one_entity_stops_at_a_loading_error(project: Project) -> None:
    """The service does not check an entity when the project has errors from loading."""
    project.load_errors = [make_issue("site")]

    result, deps, _ = await call_tool("run_checks", {"check": "structural", "entity_name": "sample"})

    content = yaml.safe_load(str(result.content))
    assert (content["ran"], content["errors"]) == (False, 1)
    assert "Problem in site" in content["reason"]
    assert deps.sources == [AdvisorSource(kind="check", label="Could not check `sample`: structural checks")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_target_model_check_without_a_target_model_did_not_run() -> None:
    """The service reports a valid result here, which must not look like a passed check."""
    result, deps, _ = await call_tool("run_checks", {"check": "target_model"})

    content = yaml.safe_load(str(result.content))
    assert content["ran"] is False
    assert "no target model" in content["reason"]
    assert deps.sources == [AdvisorSource(kind="check", label="Could not check the project: target model checks")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "target_model, load_errors, problem",
    [
        pytest.param("@load: no_such_model.yml", [], "could not be loaded", id="missing target model file"),
        pytest.param(
            {"model": {"name": "demo"}, "entities": {}}, [make_issue("site")], "Problem in site", id="error while loading the project"
        ),
    ],
)
async def test_target_model_check_that_could_not_start(
    project: Project, target_model: Any, load_errors: list[ValidationError], problem: str
) -> None:
    """One error that stops the check must not look like the full result of the comparison."""
    assert project.metadata is not None
    project.metadata.target_model = target_model
    project.load_errors = load_errors

    result, deps, _ = await call_tool("run_checks", {"check": "target_model"})

    content = yaml.safe_load(str(result.content))
    assert (content["ran"], content["errors"]) == (False, 1)
    assert problem in content["reason"]
    assert problem in content["issues"][0]["message"]
    assert deps.sources == [AdvisorSource(kind="check", label="Could not check the project: target model checks")]


@pytest.mark.asyncio
async def test_target_model_check_covers_the_project_and_starts_with_the_entity(project: Project, checks: MagicMock) -> None:
    """An error that stops the check can name another entity, so no issue is left out."""
    assert project.metadata is not None
    project.metadata.target_model = "@load: model.yml"
    checks.validate_target_model.return_value = ValidationResult(
        is_valid=False,
        errors=[make_issue("site"), make_issue("sample")],
        warnings=[make_issue("sample", "warning")],
        info=[make_issue("site", "info")],
    )

    result, deps, progress = await call_tool("run_checks", {"check": "target_model", "entity_name": "sample"})

    checks.validate_target_model.assert_called_once_with("demo")
    content = yaml.safe_load(str(result.content))
    assert (content["scope"], content["ran"], content["errors"], content["warnings"]) == ("whole project", True, 2, 1)
    assert [(issue["entity"], issue["severity"]) for issue in content["issues"]] == [
        ("sample", "error"),
        ("sample", "warning"),
        ("site", "error"),
        ("site", "info"),
    ]
    assert deps.sources == [AdvisorSource(kind="check", label="Checked the project: target model checks")]
    assert progress == ["Running target model checks for the project"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_page_gets_the_progress_message_before_the_check_starts(checks: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """The check keeps the server busy, so a message that is not read before it would be shown when it is done."""
    monkeypatch.setattr(base, "PROGRESS_PAUSE_SECONDS", 0.2)
    reported: list[str] = []
    shown: list[str] = []
    shown_at_start: list[str] = []

    async def read_as_the_stream_does() -> None:
        while True:
            shown.extend(reported[-1:])
            await asyncio.sleep(0.1)

    async def validate(*_args: Any, **_kwargs: Any) -> ValidationResult:
        shown_at_start.extend(shown[-1:])
        return completed_data_check()

    checks.validate_project_data.side_effect = validate
    ctx: Any = SimpleNamespace(deps=AdvisorDeps(project_name="demo", report=reported.append, sources=[]))

    page = asyncio.create_task(read_as_the_stream_does())
    await run_checks.run_checks(ctx, "data", "sample")
    page.cancel()

    assert shown_at_start == ["Running data checks for `sample`"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
@pytest.mark.parametrize(
    ("arguments", "mode", "label"),
    [
        ({}, DataValidationMode.SAMPLE, "Checked `sample`: data checks, sample mode"),
        ({"full_data": True}, DataValidationMode.COMPLETE, "Checked `sample`: data checks, complete mode"),
    ],
)
async def test_data_check_of_one_entity(checks: MagicMock, arguments: dict[str, Any], mode: DataValidationMode, label: str) -> None:
    """A sample is used unless the model asks for all data, and the result says which."""
    checks.validate_project_data.return_value = completed_data_check(errors=[make_issue("sample", code="DUPLICATE_KEY")])

    result, deps, progress = await call_tool("run_checks", {"check": "data", "entity_name": "sample", **arguments})

    checks.validate_project_data.assert_awaited_once_with("demo", ["sample"], validation_mode=mode)
    content = yaml.safe_load(str(result.content))
    assert content == {
        "check": "data",
        "scope": "entity 'sample'",
        "mode": mode.value,
        "ran": True,
        "status": "completed",
        "errors": 1,
        "warnings": 0,
        "issues": [{"severity": "error", "entity": "sample", "code": "DUPLICATE_KEY", "message": "Problem in sample"}],
    }
    assert deps.sources == [AdvisorSource(kind="check", label=label)]
    assert progress == ["Running data checks for `sample`"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_data_check_leaves_out_structural_warnings_of_other_entities(checks: MagicMock) -> None:
    """The service adds the structural warnings of the whole project to the result for one entity."""
    checks.validate_project_data.return_value = completed_data_check(
        warnings=[
            make_issue("site", "warning"),
            make_issue(None, "warning"),
            make_issue("sample", "warning"),
            make_issue("site", "warning", category=ValidationCategory.DATA),
        ]
    )

    result, _, _ = await call_tool("run_checks", {"check": "data", "entity_name": "sample"})

    content = yaml.safe_load(str(result.content))
    assert content["warnings"] == 3
    assert [issue.get("entity") for issue in content["issues"]] == ["sample", None, "site"]


@pytest.mark.asyncio
async def test_data_check_is_skipped_because_of_structural_errors(project: Project) -> None:
    """The error that prevents the check is shown, also when it is in another entity."""
    project.entities["sample_note"]["source"] = "missing_source"

    result, deps, _ = await call_tool("run_checks", {"check": "data", "entity_name": "site"})

    content = yaml.safe_load(str(result.content))
    assert (content["ran"], content["status"]) == (False, "skipped")
    assert "Structural errors prevent data validation" in content["reason"]
    assert "missing_source" in str(content["issues"])
    assert deps.sources == [AdvisorSource(kind="check", label="Could not check `site`: data checks, sample mode")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_failed_data_check_gives_the_reason_for_the_entity(checks: MagicMock) -> None:
    """The reason for the whole run only says that something failed."""
    checks.validate_project_data.return_value = ValidationResult(
        is_valid=False,
        status=DataValidationStatus.FAILED,
        status_reason="One or more entity checks failed or were skipped.",
        entity_statuses={"sample": EntityDataValidationResult(status=EntityDataValidationStatus.FAILED, reason="Table not found")},
    )

    result, _, _ = await call_tool("run_checks", {"check": "data", "entity_name": "sample"})

    content = yaml.safe_load(str(result.content))
    assert (content["ran"], content["status"], content["reason"]) == (False, "failed", "Table not found")


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"check": "data"}, "one entity at a time"),
        ({"check": "data", "entity_name": "sampel"}, "no entity named 'sampel'"),
        ({"check": "structural", "entity_name": "sampel"}, "no entity named 'sampel'"),
        ({"check": "target_model", "entity_name": "sampel"}, "no entity named 'sampel'"),
    ],
)
async def test_check_that_needs_another_entity_name(checks: MagicMock, arguments: dict[str, Any], message: str) -> None:
    """The services report an unknown entity as valid, so the tool asks for another name before it runs a check."""
    result, deps, _ = await call_tool("run_checks", arguments)

    assert result.outcome == "retried"
    assert message in str(result.content)
    for name in ENTITIES:
        assert name in str(result.content)
    assert checks.mock_calls == []
    assert deps.sources == []


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_check_shows_fifty_issues_and_counts_all(checks: MagicMock) -> None:
    """Errors come first, so that only less important issues are left out."""
    checks.validate_entity.return_value = ValidationResult(
        is_valid=False,
        errors=[make_issue("site", code=f"E{number}") for number in range(2)],
        warnings=[make_issue("site", "warning", code=f"W{number}") for number in range(58)],
    )

    result, _, _ = await call_tool("run_checks", {"check": "structural", "entity_name": "site"})

    content = yaml.safe_load(str(result.content))
    assert (content["errors"], content["warnings"], content["issues_left_out"]) == (2, 58, 10)
    assert len(content["issues"]) == 50
    assert [issue["code"] for issue in content["issues"][:3]] == ["E0", "E1", "W0"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_check_result_has_no_issue_metadata_or_credentials(checks: MagicMock) -> None:
    """Metadata can hold source values, and an error message can hold a connection URL or a quoted password."""
    message = 'Failed: postgresql://reader:hunter2@db/sead\npassword = "first hunter2"'
    checks.validate_project_data.return_value = completed_data_check(
        errors=[make_issue("sample", message=message, metadata={"values": ["Private value"]})]
    )

    result, _, _ = await call_tool("run_checks", {"check": "data", "entity_name": "sample"})

    assert "Failed: postgresql://" in str(result.content)
    assert "Private value" not in str(result.content)
    assert "hunter2" not in str(result.content)


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_preview_shows_twenty_rows_and_counts_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """The entity has 25 rows. The real service prepares them, and the columns come before the rows."""
    service = ShapeShiftService(project_service=base.get_project_service())
    monkeypatch.setattr(preview_entity, "get_shapeshift_service", lambda: service)

    result, deps, progress = await call_tool("preview_entity", {"entity_name": "site"})

    assert result.outcome == "success"
    content = yaml.safe_load(str(result.content))
    assert list(content) == ["entity", "ran", "total_rows", "rows_shown", "columns", "rows"]
    assert (content["entity"], content["ran"], content["total_rows"], content["rows_shown"]) == ("site", True, 25, 20)
    assert {"name": "site_name", "type": "text", "is_key": True} in content["columns"]
    assert [row["site_name"] for row in content["rows"]] == [f"Site {number}" for number in range(1, 21)]
    assert deps.sources == [AdvisorSource(kind="preview", label="Previewed `site`: 20 of 25 rows")]
    assert progress == ["Previewing `site`"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_preview_asks_the_service_for_twenty_rows(previews: MagicMock) -> None:
    """The label groups the digits of a large row count."""
    previews.preview_entity.return_value = make_preview([{"sample_name": f"S{number}"} for number in range(20)], total_rows=1234)

    _, deps, _ = await call_tool("preview_entity", {"entity_name": "sample"})

    previews.preview_entity.assert_awaited_once_with("demo", "sample", limit=20)
    assert deps.sources == [AdvisorSource(kind="preview", label="Previewed `sample`: 20 of 1,234 rows")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
@pytest.mark.parametrize(
    "column_count, value_length, fewest, most",
    [
        # Each row has at least 60 * (9 + 30) = 2,340 characters, and at most 60 * (9 + 30 + 10) = 2,940.
        pytest.param(60, 30, 12, 17, id="some rows fit"),
        # One row alone has more than 300 * 190 = 57,000 characters.
        pytest.param(300, 190, 0, 0, id="no row fits"),
    ],
)
async def test_preview_counts_only_the_rows_that_the_model_gets(
    previews: MagicMock, column_count: int, value_length: int, fewest: int, most: int
) -> None:
    """Long rows are left out as a whole, so that the row count and the source are true."""
    rows = [{f"column{column:03}": f"{row:02}".ljust(value_length, "x") for column in range(column_count)} for row in range(20)]
    previews.preview_entity.return_value = make_preview(rows, total_rows=134)

    result, deps, _ = await call_tool("preview_entity", {"entity_name": "sample"})

    assert "[Cut:" not in str(result.content)
    content = yaml.safe_load(str(result.content))
    shown = content["rows_shown"]
    assert fewest <= shown <= most
    assert content["rows"] == rows[:shown]
    assert content["total_rows"] == 134
    assert len(content["columns"]) == column_count
    assert deps.sources == [AdvisorSource(kind="preview", label=f"Previewed `sample`: {shown} of 134 rows")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
@pytest.mark.parametrize(
    "value, shown",
    [
        pytest.param(None, None, id="None"),
        pytest.param(float("nan"), None, id="NaN"),
        pytest.param(pd.NaT, None, id="NaT"),
        pytest.param(pd.NA, None, id="NA"),
        pytest.param("", "", id="empty text"),
        pytest.param(0, 0, id="zero"),
        pytest.param(np.int64(7), "7", id="NumPy integer"),
        pytest.param(pd.Timestamp("2026-05-04"), "2026-05-04 00:00:00", id="Timestamp"),
        pytest.param(date(2026, 5, 4), "2026-05-04", id="date"),
        pytest.param(["a", None], ["a", None], id="list"),
        pytest.param("x" * 200, "x" * 200, id="longest text"),
        pytest.param("x" * 201, "x" * 200 + "…", id="long text"),
    ],
)
async def test_preview_values(previews: MagicMock, value: Any, shown: Any) -> None:
    """Missing values are empty, and long values are cut. Two rows have the same value, which YAML could write as a reference."""
    previews.preview_entity.return_value = make_preview([{"sample_name": "S1", "found": value}, {"sample_name": "S2", "found": value}])

    result, _, _ = await call_tool("preview_entity", {"entity_name": "sample"})

    assert yaml.safe_load(str(result.content))["rows"] == [{"sample_name": "S1", "found": shown}, {"sample_name": "S2", "found": shown}]
    assert "&id" not in str(result.content)


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
@pytest.mark.parametrize(
    "column, value",
    [
        pytest.param("password", "hunter2 with spaces", id="credential column"),
        pytest.param("note", "See postgresql://reader:hunter2@db/sead", id="connection URL"),
        pytest.param("note", 'Login failed\npassword = "first hunter2"', id="quoted password after a line break"),
        # The pattern for a URL needs the text after the password, so the value must be cleaned before it is cut.
        pytest.param("note", "x" * 160 + " postgresql://reader:hunter2" + "-secret" * 5 + "@db/sead", id="connection URL at the cut"),
        pytest.param("note", {"password": "hunter2", "text": "x" * 300}, id="credential field in a long value"),
    ],
)
async def test_preview_has_no_credentials(previews: MagicMock, column: str, value: Any) -> None:
    """The source data can contain credentials."""
    previews.preview_entity.return_value = make_preview([{"sample_name": "S1", column: value}])

    result, _, _ = await call_tool("preview_entity", {"entity_name": "sample"})

    assert f"name: {column}" in str(result.content)
    assert "hunter2" not in str(result.content)


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_failed_preview_gives_the_reason_without_credentials(previews: MagicMock) -> None:
    """Loaders raise many types of error, and a database driver can put the connection URL in the text."""
    error = RuntimeError("ShapeShift failed")
    error.__cause__ = ConnectionError("cannot connect to postgresql://reader:hunter2@db/sead")
    previews.preview_entity.side_effect = error

    result, deps, _ = await call_tool("preview_entity", {"entity_name": "sample"})

    assert result.outcome == "success"
    content = yaml.safe_load(str(result.content))
    assert list(content) == ["entity", "ran", "reason"]
    assert content["ran"] is False
    assert "ConnectionError: cannot connect to" in content["reason"]
    assert "hunter2" not in str(result.content)
    assert deps.sources == [AdvisorSource(kind="preview", label="Could not preview `sample`")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_preview_of_an_unknown_entity(previews: MagicMock) -> None:
    """The model gets the names so that it can correct itself, and nothing is processed."""
    result, deps, _ = await call_tool("preview_entity", {"entity_name": "sampel"})

    assert result.outcome == "retried"
    assert "Entities in this project: sample, sample_note, site" in str(result.content)
    assert previews.mock_calls == []
    assert deps.sources == []


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
async def test_read_target_entity_returns_requirements_and_links() -> None:
    """The result has the entity as written in the model, its identity, and what each link points to."""
    result, deps, progress = await call_tool("read_target_entity", {"entity_name": "sample"})

    assert result.outcome == "success"
    assert yaml.safe_load(str(result.content)) == {
        "available": True,
        "target_model": "Small Model",
        "entity": "sample",
        "identity": {"identity_tracking": "tracked", "reconciliation": "allocate", "aggregate_parent": None},
        "definition": {
            "role": "fact",
            "description": "A physical sample.",
            "target_table": "tbl_samples",
            "public_id": "physical_sample_id",
            "columns": {"sample_name": {"required": True, "type": "string", "nullable": False}, "note": {"type": "string"}},
            "unique_sets": [["sample_name"]],
            "foreign_keys": [
                {"entity": "site", "required": True, "public_id": "site_id", "in_project": True},
                {"entity": "method", "public_id": "method_id", "in_project": False},
                {"entity": "location", "required": True, "via": "site_location", "public_id": "location_id", "in_project": False},
                {"entity": "location", "required_when": {"has_new_rows": "sample"}, "public_id": "location_id", "in_project": False},
            ],
        },
    }
    assert deps.sources == [AdvisorSource(kind="target_model", label="Read target entity `sample`")]
    assert progress == ["Reading target entity `sample`"]


@pytest.mark.asyncio
async def test_read_target_entity_uses_identity_overrides(target_project: Project) -> None:
    """A project can allocate identities for an entity that the model reconciles."""
    shared, _, _ = await call_tool("read_target_entity", {"entity_name": "location"})
    assert target_project.metadata is not None
    target_project.metadata.identity_overrides = {
        "location": ProjectIdentityOverride(identity_tracking="tracked", reconciliation="allocate")
    }

    overridden, _, _ = await call_tool("read_target_entity", {"entity_name": "location"})

    identities = [yaml.safe_load(str(result.content))["identity"] for result in (shared, overridden)]
    assert [identity["identity_tracking"] for identity in identities] == ["reconciled", "tracked"]
    assert [identity["reconciliation"] for identity in identities] == ["reconcile-exact", "allocate"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
async def test_read_target_entity_without_a_name_lists_the_entities() -> None:
    """A required entity that the project lacks is not hidden among the optional ones."""
    result, deps, progress = await call_tool("read_target_entity", {})

    assert yaml.safe_load(str(result.content)) == {
        "available": True,
        "target_model": "Small Model",
        "in_project": ["sample", "site"],
        "required_but_missing": ["location"],
        "other": ["method", "site_location"],
    }
    assert deps.sources == [AdvisorSource(kind="target_model", label="Read the entity names in the target model")]
    assert progress == ["Reading the target model"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
async def test_unknown_target_entity_lists_the_names_in_the_target_model() -> None:
    """An entity of the project can have another name in the target model, or no target entity at all."""
    result, deps, _ = await call_tool("read_target_entity", {"entity_name": "sample_note"})

    assert result.outcome == "success"
    assert yaml.safe_load(str(result.content)) == {
        "available": True,
        "target_model": "Small Model",
        "entity": "sample_note",
        "found": False,
        "in_project": ["sample", "site"],
        "required_but_missing": ["location"],
        "other": ["method", "site_location"],
    }
    assert deps.sources == [AdvisorSource(kind="target_model", label="Read the entity names in the target model")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
@pytest.mark.parametrize("name, similar", [("samples", "sample"), ("site_locations", "site_location"), ("raw_sample", None)])
async def test_unknown_target_entity_names_a_similar_one(name: str, similar: str | None) -> None:
    """The names often differ only in singular and plural, which is easy to miss in a long list."""
    result, _, _ = await call_tool("read_target_entity", {"entity_name": name})

    content = yaml.safe_load(str(result.content))
    assert content["found"] is False
    assert content.get("similar_target_entity") == similar


@pytest.mark.asyncio
@pytest.mark.parametrize("name, similar", [("samples", "sample"), ("raw_sample", None)])
async def test_target_model_check_says_when_it_does_not_cover_the_entity(target_project: Project, name: str, similar: str | None) -> None:
    """An entity without a target entity has no issues, which must not look like a passed check."""
    target_project.entities[name] = {**target_project.entities["sample"], "name": name}

    result, _, _ = await call_tool("run_checks", {"check": "target_model", "entity_name": name})

    content = yaml.safe_load(str(result.content))
    assert content["ran"] is True
    assert content["entity_not_covered"] == f"The target model has no entity named '{name}', so this check says nothing about it."
    assert content.get("similar_target_entity") == similar


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
@pytest.mark.parametrize("arguments", [{"entity_name": "sample"}, {}])
async def test_target_model_check_that_covers_the_entity(arguments: dict[str, Any]) -> None:
    """Nothing is added for an entity in the target model, or when no entity is named."""
    result, _, _ = await call_tool("run_checks", {"check": "target_model", **arguments})

    content = yaml.safe_load(str(result.content))
    assert content["ran"] is True
    assert not {"entity_not_covered", "similar_target_entity"} & set(content)


@pytest.mark.asyncio
@pytest.mark.usefixtures("project")
async def test_target_model_check_of_an_entity_without_a_target_model() -> None:
    """Without a target model, nothing is known about the names in it."""
    result, _, _ = await call_tool("run_checks", {"check": "target_model", "entity_name": "sample"})

    content = yaml.safe_load(str(result.content))
    assert content["ran"] is False
    assert not {"entity_not_covered", "similar_target_entity"} & set(content)


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
async def test_question_is_answered_after_several_unknown_target_entities() -> None:
    """Many entities of a project have no target entity. Asking about them one after the other must not end the question."""
    calls = iter([ToolCallPart("read_target_entity", {"entity_name": name}) for name in ("sample_note", "raw_sample", "raw_site")])

    def respond(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[next(calls, TextPart("An answer"))])

    deps = AdvisorDeps(project_name="demo", report=lambda _message: None, sources=[])
    result = await build_agent(FunctionModel(respond)).run("question", deps=deps)

    assert result.output == "An answer"


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{}, {"entity_name": "sample"}])
@pytest.mark.parametrize(
    "target_model, reason",
    [
        pytest.param(None, "not set", id="no target model"),
        pytest.param("@load: no_such_model.yml", "could not be loaded", id="missing file"),
        pytest.param({"model": {"name": "Broken"}, "entities": {}}, "could not be loaded", id="invalid target model"),
    ],
)
async def test_target_model_that_is_not_available(project: Project, arguments: dict[str, Any], target_model: Any, reason: str) -> None:
    """The model must be able to say why its advice is not based on a target model."""
    assert project.metadata is not None
    project.metadata.target_model = target_model

    result, deps, _ = await call_tool("read_target_entity", arguments)

    assert result.outcome == "success"
    content = yaml.safe_load(str(result.content))
    assert list(content) == ["available", "reason"]
    assert content["available"] is False
    assert [text for text in ("not set", "could not be loaded") if text in content["reason"]] == [reason]
    assert deps.sources == [AdvisorSource(kind="target_model", label="Could not read the target model")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("target_project")
async def test_target_model_of_a_project_that_cannot_be_converted(monkeypatch: pytest.MonkeyPatch) -> None:
    """An error in another part of the project, such as the mapping file, also stops the target model from loading."""
    error = ConfigurationError(message="Mapping file is invalid: password=hunter2 in line 3")
    monkeypatch.setattr("backend.app.services.target_model_entity_options_service.ProjectMapper.to_core", MagicMock(side_effect=error))

    result, deps, _ = await call_tool("read_target_entity", {"entity_name": "sample"})

    content = yaml.safe_load(str(result.content))
    assert content["available"] is False
    assert "could not be loaded: Mapping file is invalid" in content["reason"]
    assert "hunter2" not in str(result.content)
    assert deps.sources == [AdvisorSource(kind="target_model", label="Could not read the target model")]
