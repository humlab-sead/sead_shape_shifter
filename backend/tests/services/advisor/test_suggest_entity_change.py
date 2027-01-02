"""Tests for the Advisor tool that checks a change to one entity, called through the agent as the model would call it."""

import asyncio
import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, create_autospec

import pytest
import yaml
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.advisor import AdvisorSuggestion
from backend.app.models.project import Project, ProjectMetadata
from backend.app.models.shapeshift import PreviewResult
from backend.app.models.validation import ValidationResult
from backend.app.services import validation_service
from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.tools import AdvisorDeps, AdvisorSource, base, suggest_entity_change
from backend.app.services.project.entity_operations import compute_entity_etag
from backend.app.services.shapeshift_service import ShapeShiftService
from backend.app.services.validation_service import ValidationService
from backend.tests.services.advisor.test_tools import ENTITIES, TARGET_MODEL

TOOL = "suggest_entity_change"
LINK = ENTITIES["sample"]["foreign_keys"][0]
ALL_CHECKS = "structural checks, target model checks, preview"

# Entities without a data source, so that the real preview service can process them.
PLACES: dict[str, dict[str, Any]] = {
    "region": {
        "type": "fixed",
        "public_id": "region_id",
        "keys": ["region_name"],
        "columns": ["region_name"],
        "values": [["North"], ["South"]],
    },
    "raw_place": {
        "type": "fixed",
        "public_id": "raw_place_id",
        "keys": ["place_name"],
        "columns": ["place_name", "region_name", "note"],
        "values": [["A", "North", "x"], ["B", "South", None], ["C", "West", "y"]],
    },
    "place": {
        "type": "entity",
        "source": "raw_place",
        "public_id": "place_id",
        "keys": ["place_name"],
        "columns": ["place_name", "region_name", "note"],
        "foreign_keys": [
            {
                "entity": "region",
                "local_keys": ["region_name"],
                "remote_keys": ["region_name"],
                "how": "left",
                "constraints": {"allow_unmatched_left": True, "cardinality": "many_to_one"},
            }
        ],
        "extra_columns": {"kind": "place", "label": "place_name", "origin": "note"},
    },
    "place_note": {"type": "entity", "source": "place", "public_id": "place_note_id", "keys": ["place_name"], "columns": ["place_name"]},
}


@pytest.fixture(autouse=True)
def no_model_requests() -> Iterator[None]:
    """Fail when a test would contact a real model."""
    with models.override_allow_model_requests(False):
        yield


def serve(monkeypatch: pytest.MonkeyPatch, entities: dict[str, dict[str, Any]], folder: Path) -> Project:
    """Serve a project from a mocked project service, and process it with real validation and preview services."""
    project = Project(
        entities={name: {"name": name, **configuration} for name, configuration in copy.deepcopy(entities).items()},
        options={},
        metadata=ProjectMetadata(name="demo", entity_count=len(entities), file_path=str(folder / "demo" / "shapeshifter.yml")),
    )
    service = MagicMock()
    service.load_project.side_effect = lambda name: project.model_copy(deep=True)
    previews = ShapeShiftService(project_service=service)
    monkeypatch.setattr(base, "get_project_service", lambda: service)
    monkeypatch.setattr(validation_service, "get_project_service", lambda: service)
    monkeypatch.setattr(suggest_entity_change, "get_shapeshift_service", lambda: previews)
    return project


@pytest.fixture(name="places")
def fixture_places(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Project:
    """Serve the project with places."""
    return serve(monkeypatch, PLACES, tmp_path)


@pytest.fixture(name="project")
def fixture_project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Project:
    """Serve the project that the other tools are tested with."""
    return serve(monkeypatch, ENTITIES, tmp_path)


@pytest.fixture(name="previews")
def fixture_previews(project: Project, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the preview service with one that finds seven rows, because `sample` needs a database."""
    assert project.metadata is not None
    previews = create_autospec(ShapeShiftService, instance=True)
    previews.preview_entity.return_value = make_preview(7)
    monkeypatch.setattr(suggest_entity_change, "get_shapeshift_service", lambda: previews)
    return previews


def make_preview(rows: int, **fields: Any) -> PreviewResult:
    """Return a preview of an entity with this number of rows."""
    return PreviewResult(entity_name="sample", rows=[], columns=[], total_rows_in_preview=rows, execution_time_ms=1, **fields)


async def suggest(*calls: dict[str, Any]) -> tuple[list[dict[str, Any]], AdvisorDeps, list[str]]:
    """Let a scripted model call the tool once for each argument, and return what it got back."""
    received: list[dict[str, Any]] = []
    progress: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        returned = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        assert all(part.outcome == "success" for part in returned)
        received.extend(yaml.safe_load(str(part.content)) for part in returned)
        return ModelResponse(parts=[TextPart("done") if len(received) == len(calls) else ToolCallPart(TOOL, calls[len(received)])])

    deps = AdvisorDeps(project_name="demo", report=progress.append)
    await build_agent(FunctionModel(respond)).run("question", deps=deps)
    return received, deps, progress


async def suggest_one(entity_name: str, settings: dict[str, Any], remove: list[str] | None = None) -> tuple[dict[str, Any], AdvisorDeps]:
    """Call the tool once."""
    results, deps, _ = await suggest({"entity_name": entity_name, "settings": settings, "remove": remove})
    return results[0], deps


async def suggest_at_once(*calls: dict[str, Any]) -> tuple[list[dict[str, Any]], AdvisorDeps]:
    """Let a scripted model make all calls in one response, and return what it got back."""
    received: list[dict[str, Any]] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        received.extend(yaml.safe_load(str(part.content)) for part in messages[-1].parts if isinstance(part, ToolReturnPart))
        return ModelResponse(parts=[TextPart("done")] if received else [ToolCallPart(TOOL, call) for call in calls])

    deps = AdvisorDeps(project_name="demo", report=lambda _message: None)
    await build_agent(FunctionModel(respond)).run("question", deps=deps)
    return received, deps


def accepted(deps: AdvisorDeps) -> AdvisorSuggestion:
    """Return the suggestion, which must exist."""
    assert deps.suggestion is not None
    return deps.suggestion


@pytest.mark.asyncio
async def test_accepted_change(places: Project) -> None:
    """The author gets the whole entity with the change, the difference, the check results, and what was not checked."""
    before = copy.deepcopy(places)
    link = copy.deepcopy(PLACES["place"]["foreign_keys"][0])
    del link["constraints"]["cardinality"]

    results, deps, progress = await suggest(
        {"entity_name": "place", "settings": {"foreign_keys": [link], "drop_duplicates": ["place_name"]}, "remove": ["extra_columns"]}
    )

    suggestion = accepted(deps)
    expected = {**PLACES["place"], "foreign_keys": [link], "drop_duplicates": ["place_name"]}
    del expected["extra_columns"]
    assert suggestion.configuration == expected
    assert suggestion.entity_name == "place"
    assert suggestion.base_etag == compute_entity_etag(places.entities["place"])
    assert suggestion.changed_settings == ["foreign_keys", "extra_columns", "drop_duplicates"]
    assert suggestion.removed_settings == ["foreign_keys[region].constraints.cardinality", "extra_columns"]
    assert suggestion.difference == (
        "--- saved\n+++ suggested\n@@ -16,8 +16,5 @@\n   how: left\n   constraints:\n     allow_unmatched_left: true\n"
        "-    cardinality: many_to_one\n-extra_columns:\n-  kind: place\n-  label: place_name\n-  origin: note\n"
        "+drop_duplicates:\n+- place_name"
    )
    assert (suggestion.rows_before, suggestion.rows_after) == (3, 3)
    assert suggestion.not_checked == [
        "The data checks were not run. They need the saved entity, so run them after you save.",
        "The rows of the entities that use `place` were not checked: `place_note`.",
        "The target model check did not run. The project has no target model: metadata.target_model is not set.",
    ]
    assert json.loads(json.dumps(suggestion.model_dump(mode="json")))["configuration"] == expected

    assert results[0]["accepted"] is True
    assert results[0]["removed_settings"] == suggestion.removed_settings
    assert results[0]["not_checked"] == suggestion.not_checked
    assert not {"configuration", "difference", "base_etag"} & set(results[0])
    assert deps.sources == [AdvisorSource(kind="check", label="Checked a change to `place`: structural checks, preview")]
    assert progress == ["Checking a change to `place`"]
    assert places == before


@pytest.mark.asyncio
@pytest.mark.usefixtures("places")
async def test_rows_show_the_effect_of_the_change() -> None:
    """One place has no region, so an inner join loses it."""
    link = {**PLACES["place"]["foreign_keys"][0], "how": "inner"}

    _, deps = await suggest_one("place", {"foreign_keys": [link]})

    assert (accepted(deps).rows_before, accepted(deps).rows_after) == (3, 2)


@pytest.mark.asyncio
@pytest.mark.usefixtures("places")
async def test_failed_preview_is_refused() -> None:
    """The structural checks accept this link, but it cannot be made with the data."""
    link = {**PLACES["place"]["foreign_keys"][0], "constraints": {"allow_unmatched_left": False}}

    result, deps = await suggest_one("place", {"foreign_keys": [link]})

    assert result["accepted"] is False
    assert result["reason"].startswith("The entity cannot be previewed with this change: ForeignKeyConstraintViolation")
    assert deps.suggestion is None
    assert deps.sources == [AdvisorSource(kind="check", label="Checked a change to `place`: structural checks")]


@pytest.mark.asyncio
async def test_saved_entity_that_cannot_be_previewed(places: Project) -> None:
    """The change can be the one that repairs the entity, so an unknown row count is not a reason to refuse it."""
    places.entities["place"]["foreign_keys"][0]["constraints"] = {"allow_unmatched_left": False}

    result, deps = await suggest_one("place", {"foreign_keys": PLACES["place"]["foreign_keys"]})

    assert result["accepted"] is True
    assert (accepted(deps).rows_before, accepted(deps).rows_after) == (None, 3)


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
@pytest.mark.parametrize(
    "entity_name, settings, remove, reason",
    [
        pytest.param("sampel", {"keys": ["a"]}, None, "no saved entity named 'sampel'", id="unknown entity"),
        *(
            pytest.param("sample", {name: "changed"}, None, f"cannot change these settings of an entity: {name}.", id=f"change {name}")
            for name in ("name", "type", "system_id", "surrogate_id", "values", "materialized")
        ),
        pytest.param("sample", {}, ["type"], "cannot change these settings of an entity: type.", id="remove type"),
        pytest.param("sample", {"type": None}, None, "cannot change these settings of an entity: type.", id="type without a value"),
        pytest.param("site", {"columns": ["other"]}, None, "of a fixed entity: columns.", id="columns of a fixed entity"),
        pytest.param("site", {"public_id": "place_id"}, None, "of a fixed entity: public_id.", id="public ID of a fixed entity"),
        pytest.param("sample", {}, ["public_id"], "public_id can be changed, but not removed.", id="remove public ID"),
        pytest.param("sample", {"colums": ["a"]}, None, "no settings with these names: colums.", id="unknown setting"),
        pytest.param("sample", {}, ["foreign_keys[site]"], "not of their parts", id="part of a setting"),
        pytest.param("sample", {"keys": ["site_name"]}, ["keys"], "both changed and removed: keys.", id="changed and removed"),
        pytest.param(
            "sample", {"foreign_keys": [{**LINK, "on": "a"}]}, None, "to 'site' has fields that do not exist: on.", id="link field"
        ),
        pytest.param(
            "sample",
            {"foreign_keys": [{**LINK, "constraints": {"optional": True}}]},
            None,
            "fields that do not exist: constraints.optional.",
            id="constraint",
        ),
        pytest.param("sample", {"query": "select '[REDACTED]' as a"}, None, "stands for a credential", id="credential"),
        pytest.param(
            "sample", {"filters": [{"type": "query", "x": ["[REDACTED]"]}]}, None, "stands for a credential", id="nested credential"
        ),
        pytest.param("sample", {}, None, "same as the saved entity", id="nothing"),
        pytest.param("sample", {"keys": ["sample_name"], "type": "sql", "name": "sample"}, ["filters"], "same as", id="no difference"),
    ],
)
async def test_change_that_is_refused_before_the_checks(
    previews: MagicMock, entity_name: str, settings: dict[str, Any], remove: list[str] | None, reason: str
) -> None:
    """The model gets the reason as an ordinary result, because a repeated request for another call would end the question."""
    result, deps = await suggest_one(entity_name, settings, remove)

    assert result["accepted"] is False
    assert reason in result["reason"]
    assert "Correct the draft" in result["next_step"]
    assert (deps.suggestion, deps.refused_drafts, deps.sources) == (None, 1, [])
    assert previews.mock_calls == []


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
async def test_all_problems_are_named_at_once() -> None:
    """The model has only three attempts."""
    result, _ = await suggest_one("sample", {"type": "csv", "colums": ["a"], "query": "[REDACTED]"})

    for text in ("type", "colums", "credential"):
        assert text in result["reason"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
async def test_materialized_entity_is_refused(project: Project) -> None:
    """Its configuration was made by the application from the rows at that time."""
    project.entities["sample"]["materialized"] = {"enabled": True, "source_state": {}}

    result, _ = await suggest_one("sample", {"keys": ["site_name"]})

    assert "is materialized" in result["reason"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
@pytest.mark.parametrize("settings, remove", [({"append": [{"source": "site"}]}, None), ({}, ["append"])])
@pytest.mark.parametrize("rows, is_refused", [(20, False), (21, True)])
async def test_append_with_rows_that_the_model_has_not_seen(
    project: Project, rows: int, is_refused: bool, settings: dict[str, Any], remove: list[str] | None
) -> None:
    """`read_entity` shows 20 rows, so a new list would lose the others."""
    project.entities["sample"]["append"] = [{"type": "fixed", "values": [[f"S{number}", "Site 1"] for number in range(rows)]}]

    result, _ = await suggest_one("sample", settings, remove)

    assert ("append cannot be changed" in result.get("reason", "")) is is_refused


@pytest.mark.asyncio
async def test_error_that_the_project_already_has(previews: MagicMock, project: Project) -> None:
    """An error that has nothing to do with the change is not a reason to refuse it."""
    project.entities["sample_note"]["source"] = "missing_source"

    result, deps = await suggest_one("sample", {"keys": ["sample_name", "site_name"]})

    assert result["accepted"] is True
    assert "missing_source" not in str(accepted(deps).messages)
    assert previews.preview_entity.await_count == 2


def break_column_type(project: Project) -> None:
    """Give `region` a column type that its rows do not fit. This loading error stops the target model check."""
    assert project.metadata is not None
    project.metadata.target_model = {"model": {"name": "Test", "version": "1.0.0"}, "entities": {"other": {"required": True}}}
    project.entities["region"]["column_types"] = {"region_name": "int"}
    project.load_errors = ProjectMapper.to_api_config(ProjectMapper.to_core_dict(project), "demo", project.filename).load_errors
    assert project.load_errors


@pytest.mark.asyncio
async def test_repair_that_lets_the_target_model_check_run(places: Project) -> None:
    """The project already lacked the entity `other`, but the check could not say so. The change is not the cause."""
    break_column_type(places)

    result, deps = await suggest_one("region", {"column_types": {"region_name": "string"}})

    assert result["accepted"] is True
    assert [text for text in accepted(deps).not_checked if "saved project" in text] == [
        "It is unknown whether the change adds errors to the target model checks, because they could not run on the saved project. "
        "Errors that were not found before: 1."
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("old_errors", [0, 2])
async def test_repair_that_lets_the_structural_check_run(places: Project, old_errors: int) -> None:
    """A missing file hid the errors of another entity. Without such errors there is nothing to tell."""
    places.entities["place"]["columns"] = "@include: no_such_file.yml"
    if old_errors:
        places.entities["place_note"]["source"] = "missing_source"

    result, deps = await suggest_one("place", {"columns": PLACES["place"]["columns"]})

    assert result["accepted"] is True
    limits = [text for text in accepted(deps).not_checked if "saved project" in text]
    assert [text.split(",")[0] for text in limits] == ["It is unknown whether the change adds errors to the structural checks"] * bool(
        old_errors
    )
    assert all(text.endswith(f"Errors that were not found before: {old_errors}.") for text in limits)


@pytest.mark.asyncio
async def test_repair_that_adds_an_error_to_a_check_that_could_run(places: Project) -> None:
    """Only the target model check could not run before, so the new structural error still refuses the change."""
    break_column_type(places)

    result, deps = await suggest_one("region", {"column_types": {"region_name": "string"}}, ["keys"])

    assert result["accepted"] is False
    assert [(error["entity"], error.get("field")) for error in result["errors"]] == [("region", "keys")]
    assert deps.suggestion is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings, remove, entity",
    [
        pytest.param({}, ["keys"], "place_note", id="reference to a removed setting"),
        pytest.param({"source": "place_note"}, None, "configuration", id="cycle"),
    ],
)
async def test_new_error_outside_the_entity(places: Project, settings: dict[str, Any], remove: list[str] | None, entity: str) -> None:
    """Another entity can use what the change removes, so the whole project is checked."""
    keys = "@value: entities.place.keys"
    places.entities["place_note"]["foreign_keys"] = [{"entity": "place", "local_keys": keys, "remote_keys": keys}]

    result, deps = await suggest_one("place", settings, remove)

    assert result["accepted"] is False
    assert result["reason"] == "The change adds errors that the saved project does not have."
    assert entity in {error["entity"] for error in result["errors"]}
    assert deps.suggestion is None


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
async def test_new_error_in_the_target_model_check(project: Project) -> None:
    """The target model requires the column that the change removes. The source names both checks, because both ran."""
    assert project.metadata is not None
    project.metadata.target_model = copy.deepcopy(TARGET_MODEL)

    result, deps = await suggest_one("sample", {"columns": ["site_name"], "keys": ["site_name"]})

    assert result["accepted"] is False
    assert [error for error in result["errors"] if error["entity"] == "sample" and "sample_name" in error["message"]]
    assert deps.sources == [AdvisorSource(kind="check", label="Checked a change to `sample`: structural checks, target model checks")]


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
@pytest.mark.parametrize(
    "entity_name, limits",
    [
        pytest.param("sample", [], id="covered"),
        pytest.param(
            "samples",
            ["The target model has no entity named 'samples', so this check says nothing about it. It has a similar one: `sample`."],
            id="similar name",
        ),
        pytest.param("raw", ["The target model has no entity named 'raw', so this check says nothing about it."], id="no target entity"),
    ],
)
async def test_target_model_check_that_ran(project: Project, entity_name: str, limits: list[str]) -> None:
    """A check that ran can still say nothing about this entity."""
    assert project.metadata is not None
    project.metadata.target_model = copy.deepcopy(TARGET_MODEL)
    project.entities[entity_name] = {**project.entities["sample"], "name": entity_name}

    _, deps = await suggest_one(entity_name, {"drop_duplicates": ["sample_name"]})

    assert [text for text in accepted(deps).not_checked if "target model" in text] == limits
    assert deps.sources == [AdvisorSource(kind="check", label=f"Checked a change to `{entity_name}`: {ALL_CHECKS}")]


@pytest.mark.asyncio
async def test_check_that_cannot_run_is_refused(previews: MagicMock, project: Project) -> None:
    """Without the structural check, nothing is known about the change."""
    result, deps = await suggest_one("sample", {"query": "@include: no_such_file.yml"})

    assert result["accepted"] is False
    assert "The configuration was not checked" in result["reason"]
    assert "no_such_file.yml" in result["reason"]
    assert deps.sources == []
    assert previews.mock_calls == []
    assert "query" in project.entities["sample"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
@pytest.mark.parametrize(
    "settings",
    [
        pytest.param({"foreign_keys": "site"}, id="text instead of a list of links"),
        pytest.param({"keys": {"a": 1}}, id="mapping instead of a list of names"),
        pytest.param({"extra_columns": 7}, id="number instead of a mapping"),
        pytest.param({"unnest": ["a"]}, id="list instead of a mapping"),
    ],
)
async def test_setting_with_a_wrong_type(settings: dict[str, Any]) -> None:
    """The checks can raise any error for it, which must not end the question."""
    result, deps = await suggest_one("sample", settings)

    assert result["accepted"] is False
    assert result["reason"]
    assert deps.suggestion is None


@pytest.mark.asyncio
async def test_error_text_has_no_credentials(previews: MagicMock) -> None:
    """A database driver can put the connection URL in the text."""
    previews.preview_entity.side_effect = ConnectionError("cannot connect to postgresql://reader:hunter2@db/sead")

    result, _ = await suggest_one("sample", {"keys": ["site_name"]})

    assert "ConnectionError: cannot connect to" in result["reason"]
    assert "hunter2" not in str(result)


@pytest.mark.asyncio
async def test_preview_cannot_change_the_draft(previews: MagicMock) -> None:
    """The service replaces the file name of a file entity with an absolute path."""

    async def preview_entity(_project: str, _entity: str, limit: int, override_config: dict[str, Any] | None = None) -> PreviewResult:
        assert limit == 20
        if override_config:
            override_config["query"] = "changed"
            override_config["foreign_keys"][0]["entity"] = "changed"
        return make_preview(7)

    previews.preview_entity.side_effect = preview_entity

    _, deps = await suggest_one("sample", {"keys": ["site_name"]})

    assert accepted(deps).configuration == {**ENTITIES["sample"], "keys": ["site_name"]}


@pytest.mark.asyncio
async def test_messages_are_those_of_the_entity(previews: MagicMock, project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    """The remaining issues of the checks and of linking are shown, errors first and each text once."""
    issue = {"type": "x", "severity": "warning", "remote_entity": "site", "metadata": {}}
    linking = [
        {**issue, "local_entity": "sample", "message": "From linking"},
        {**issue, "local_entity": "site", "message": "Of another entity"},
        *({**issue, "local_entity": "sample", "message": f"Number {number}"} for number in range(30)),
    ]
    previews.preview_entity.return_value = make_preview(7, validation_issues=linking)

    def check(entity: str | None, severity: str, message: str) -> Any:
        return validation_service.ValidationError(severity=severity, entity=entity, message=message)  # type: ignore[arg-type]

    checks = create_autospec(ValidationService, instance=True)
    problem = check("sample", "error", "Was there before")
    checks.validate_project.return_value = ValidationResult(
        is_valid=False, errors=[problem], warnings=[check("sample", "warning", "From checks"), check("site", "warning", "Other")]
    )
    checks.validate_target_model.return_value = ValidationResult(is_valid=False, errors=[problem], info=[check("sample", "info", "Note")])
    monkeypatch.setattr("backend.app.services.advisor.tools.run_checks.get_validation_service", lambda: checks)
    monkeypatch.setattr(suggest_entity_change, "get_validation_service", lambda: checks)

    _, deps = await suggest_one("sample", {"keys": ["site_name"]})

    messages = [(message.severity, message.text) for message in accepted(deps).messages]
    assert messages[:4] == [("error", "Was there before"), ("warning", "From checks"), ("warning", "From linking"), ("warning", "Number 0")]
    assert len(messages) == 20
    assert project.entities["sample"]["keys"] == ["sample_name"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
async def test_fourth_draft_is_not_checked() -> None:
    """The model is told to explain the change in words, so that the author still gets an answer."""
    wrong = {"entity_name": "sample", "settings": {"colums": ["a"]}}

    results, deps, progress = await suggest(wrong, wrong, wrong, {"entity_name": "sample", "settings": {"keys": ["site_name"]}})

    assert ["Correct the draft" in result.get("next_step", "") for result in results] == [True, True, False, False]
    assert "Explain the change in words" in results[2]["next_step"]
    assert "Explain the change in words" in results[3]["reason"]
    assert results[3]["accepted"] is False
    assert (deps.suggestion, deps.refused_drafts) == (None, 3)
    assert len(progress) == 3


@pytest.mark.asyncio
async def test_drafts_in_one_response_count_towards_the_limit(previews: MagicMock) -> None:
    """Each draft is checked after the one before it has been refused, so the fourth one is not previewed."""

    async def fail(_project: str, _entity: str, limit: int, override_config: dict[str, Any] | None = None) -> PreviewResult:
        await asyncio.sleep(0)
        if override_config:
            raise RuntimeError("no rows")
        return make_preview(limit)

    previews.preview_entity.side_effect = fail

    results, deps = await suggest_at_once(*[{"entity_name": "sample", "settings": {"drop_duplicates": ["sample_name"]}}] * 5)

    assert [result["accepted"] for result in results] == [False] * 5
    assert deps.refused_drafts == 3
    assert len([call for call in previews.preview_entity.await_args_list if call.kwargs.get("override_config")]) == 3


@pytest.mark.asyncio
async def test_last_draft_in_one_response_is_kept_when_the_first_one_is_slow(previews: MagicMock) -> None:
    """The order of the calls decides, not which preview ends first."""
    first, last = ["site_name"], ["sample_name", "site_name"]

    async def preview(_project: str, _entity: str, limit: int, override_config: dict[str, Any] | None = None) -> PreviewResult:
        for _ in range(50 if override_config and override_config["keys"] == first else 0):
            await asyncio.sleep(0)
        return make_preview(limit)

    previews.preview_entity.side_effect = preview

    results, deps = await suggest_at_once(*({"entity_name": "sample", "settings": {"keys": keys}} for keys in (first, last)))

    assert [result["accepted"] for result in results] == [True, True]
    assert accepted(deps).configuration["keys"] == last


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
async def test_last_accepted_change_is_kept() -> None:
    """A new accepted change replaces the first one. A refused one does not."""
    results, deps, _ = await suggest(
        {"entity_name": "sample", "settings": {"keys": ["site_name"]}},
        {"entity_name": "sample", "settings": {"keys": ["sample_name", "site_name"]}},
        {"entity_name": "sample", "settings": {"type": "csv"}},
    )

    assert [result["accepted"] for result in results] == [True, True, False]
    assert accepted(deps).configuration["keys"] == ["sample_name", "site_name"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("previews")
async def test_setting_without_a_value_is_removed() -> None:
    """The entity editor does not save empty values, so the suggestion must not have one either."""
    _, deps = await suggest_one("sample", {"foreign_keys": None, "filters": None})

    assert "foreign_keys" not in accepted(deps).configuration
    assert "filters" not in accepted(deps).configuration
    assert accepted(deps).removed_settings == ["foreign_keys"]


@pytest.mark.parametrize(
    "saved, draft, removed",
    [
        pytest.param({"a": 1, "b": 2}, {"b": 3}, ["a"], id="setting"),
        pytest.param({"a": None}, {}, [], id="empty setting"),
        pytest.param({"extra_columns": {"x": 1, "y": 2}}, {"extra_columns": {"y": 3}}, ["extra_columns.x"], id="part"),
        pytest.param({"extra_columns": {"x": None, "y": 2}}, {"extra_columns": {"y": 2}}, ["extra_columns.x"], id="column without values"),
        pytest.param({"columns": ["a", "b"]}, {"columns": ["b", "c"]}, ["columns[a]"], id="name in a list"),
        pytest.param({"columns": ["a", "b"]}, {"columns": ["b", "a"]}, [], id="other order"),
        pytest.param({"columns": ["a", "b"]}, {"columns": []}, ["columns[a]", "columns[b]"], id="empty list"),
        pytest.param({"columns": ["a", "b"]}, {"columns": "@value: x"}, ["columns[a]", "columns[b]"], id="list replaced by a directive"),
        pytest.param({"columns": "@value: x"}, {"columns": ["a"]}, ["columns[@value: x]"], id="directive replaced by a list"),
        pytest.param({"query": "a"}, {"query": "b"}, [], id="changed text"),
        pytest.param(
            {"foreign_keys": [{"entity": "p", "how": "left", "constraints": {"x": 1}}, {"entity": "q"}]},
            {"foreign_keys": [{"entity": "q"}, {"entity": "p", "how": "inner"}]},
            ["foreign_keys[p].constraints"],
            id="part of a link",
        ),
        pytest.param(
            {"foreign_keys": [{"entity": "p", "local_keys": ["a"]}, {"entity": "p", "local_keys": ["b"]}]},
            {"foreign_keys": [{"entity": "p", "local_keys": ["b"]}]},
            ["foreign_keys[p]"],
            id="one of two links to an entity",
        ),
        pytest.param(
            {"foreign_keys": [{"entity": "p", "extra_columns": {"x": "x", "y": "y"}}]},
            {"foreign_keys": [{"entity": "p", "extra_columns": ["x"]}]},
            ["foreign_keys[p].extra_columns[y]"],
            id="mapping replaced by a list",
        ),
        pytest.param({"append": [{"source": "s"}, {"type": "fixed"}]}, {"append": [{"source": "s"}]}, ["append[fixed]"], id="append item"),
        pytest.param({"branches": [{"name": "n", "source": "s"}]}, {"branches": []}, ["branches[n]"], id="branch"),
    ],
)
def test_removed_settings(saved: dict[str, Any], draft: dict[str, Any], removed: list[str]) -> None:
    """Everything that the saved entity has and the draft does not is named."""
    assert list(suggest_entity_change._find_removed_settings(saved, draft)) == removed  # pylint: disable=protected-access


def test_difference_of_a_query_and_a_long_list() -> None:
    """Each line of a query and each item of a list is compared on its own. Fixed rows are left out."""
    saved = {"query": "select a\nfrom t", "columns": list("abcdef"), "values": [["a"]] * 1000}
    draft = {"query": "select b\nfrom t", "columns": list("abcde"), "values": [["a"]] * 1000}

    difference = suggest_entity_change._describe_difference(saved, draft)  # pylint: disable=protected-access

    changed = [line for line in difference.splitlines()[3:] if line[0] in "+-"]
    assert changed == ["-  select a", "+  select b", "-- f"]
    assert "values" not in difference
