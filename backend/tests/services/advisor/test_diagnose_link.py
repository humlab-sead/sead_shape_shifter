"""Tests for the Advisor tool that diagnoses links, called through the agent as the model would call it.

The projects have only fixed entities, so the real data check and the real troubleshooters can process them.
"""

import asyncio
import copy
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
import yaml
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.exceptions import ProjectedBudgetExceeded
from backend.app.models.integrity_troubleshooter import IntegrityTroubleshootResponse
from backend.app.models.link_troubleshooter import LinkExperimentContextResponse
from backend.app.models.project import Project, ProjectMetadata
from backend.app.services import integrity_troubleshooter_context_store, link_experiment_context_store, validation_service
from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.tools import AdvisorDeps, AdvisorSource, base, diagnose_link
from backend.app.services.integrity_troubleshooter_service import IntegrityTroubleshooterService
from backend.app.services.link_troubleshooter_service import LinkTroubleshooterService
from backend.app.services.validation_service import ValidationService

TOOL = "diagnose_link"


def fixed(columns: list[str], values: list[list[Any]], **settings: Any) -> dict[str, Any]:
    """Return a fixed entity whose first column is its key."""
    return {"type": "fixed", "keys": columns[:1], "columns": columns, "values": values, **settings}


def link(entity: str, local_key: str, remote_key: str, **settings: Any) -> dict[str, Any]:
    """Return a link that compares one column with one column of the parent."""
    return {"entity": entity, "local_keys": [local_key], "remote_keys": [remote_key], **settings}


# Data checks run only for a project with a registered provider pair and this entity.
DATA_PROVIDER = fixed(["data_provider_code", "data_provider_id"], [["test-provider", 1]], public_id="data_provider_id")

# A left join keeps all rows, so that only the values are reported.
KEEP_ROWS = {"how": "left", "constraints": {"allow_unmatched_left": True}}

CUSTOMERS = fixed(["code", "name"], [["C1", "Alpha"], ["C2", "Beta"]], public_id="customer_id")
ORDER_VALUES = [["O1", "C1"], ["O2", "C2"], ["O3", "missing"], ["O4", "missing"], ["O5", "other"]]

UNMATCHED_VALUES: dict[str, Any] = {
    "orders": fixed(
        ["order_code", "customer_code"],
        ORDER_VALUES,
        public_id="order_id",
        foreign_keys=[link("customers", "customer_code", "code", **KEEP_ROWS)],
    ),
    "customers": CUSTOMERS,
}

# An inner join that loses the rows without a match, and repeats the row with two matches. The link column is dropped
# from the comparison of values, because all values that are left have a match.
CHANGED_ROWS: dict[str, Any] = {
    "orders": fixed(
        ["order_code", "customer_code"],
        ORDER_VALUES,
        public_id="order_id",
        foreign_keys=[link("customers", "customer_code", "code", constraints={"allow_row_decrease": True})],
    ),
    "customers": fixed(["name", "code"], [["Alpha", "C1"], ["Beta", "C2"], ["Gamma", "C2"]], public_id="customer_id"),
}


@pytest.fixture(autouse=True)
def no_model_requests() -> Iterator[None]:
    """Fail when a test would contact a real model."""
    with models.override_allow_model_requests(False):
        yield


@pytest.fixture(autouse=True)
def no_progress_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not wait for a page that shows the progress."""
    monkeypatch.setattr(diagnose_link, "PROGRESS_PAUSE_SECONDS", 0)


@pytest.fixture(name="serve")
def fixture_serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """Return a function that serves a project with the given entities to the tool and to the services behind it."""

    def serve(entities: dict[str, dict[str, Any]]) -> Project:
        entities = {**entities, "data_provider": DATA_PROVIDER}
        project = Project(
            entities={name: {"name": name, **configuration} for name, configuration in copy.deepcopy(entities).items()},
            options={},
            metadata=ProjectMetadata(
                name="demo",
                entity_count=len(entities),
                file_path=str(tmp_path / "demo" / "shapeshifter.yml"),
                data_provider_code="test-provider",
                provider_schema="schema-one",
            ),
        )
        service = MagicMock()
        service.load_project.side_effect = lambda name: project.model_copy(deep=True)
        for module in (base, diagnose_link, validation_service):
            monkeypatch.setattr(module, "get_project_service", lambda: service)
        return project

    return serve


async def call_tool(**arguments: Any) -> tuple[str, AdvisorDeps, list[str]]:
    """Let a scripted model call the tool once, and return the text that it got back."""
    received: list[str] = []
    progress: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        returned = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        assert all(part.outcome == "success" for part in returned)
        received.extend(str(part.content) for part in returned)
        return ModelResponse(parts=[TextPart("done") if received else ToolCallPart(TOOL, arguments)])

    deps = AdvisorDeps(project_name="demo", report=progress.append)
    await build_agent(FunctionModel(respond)).run("question", deps=deps)
    return received[0], deps, progress


async def diagnose(**arguments: Any) -> tuple[dict[str, Any], AdvisorDeps, list[str]]:
    """Let a scripted model call the tool once, and return the result as a mapping."""
    text, deps, progress = await call_tool(**arguments)
    return yaml.safe_load(text), deps, progress


def check_source(label: str) -> AdvisorSource:
    """Return a source that names a check."""
    return AdvisorSource(kind="check", label=label)


@pytest.mark.asyncio
async def test_values_without_a_match(serve: Any) -> None:
    """The result says what is compared, and how many values and rows are affected out of how many."""
    serve(UNMATCHED_VALUES)

    result, deps, progress = await diagnose(entity_name="orders")

    assert result["ran"] is True
    [diagnosed] = result["links"]
    assert diagnosed["parent"] == "customers"
    assert (diagnosed["local_keys"], diagnosed["remote_keys"], diagnosed["how"]) == (["customer_code"], ["code"], "left")
    assert diagnosed["compares_with_local_identity"] is False
    assert diagnosed["row_count_checked"] is True
    [warning] = diagnosed["warnings"]
    assert warning["code"] == "FK_DATA_INTEGRITY"
    assert "2 foreign key value(s) not found in 'customers'" in warning["message"]
    assert warning["reproduced"] is True
    assert (warning["values_compared"], warning["values_without_match"]) == (4, 2)
    assert (warning["rows_compared"], warning["rows_without_match"]) == (5, 3)
    assert warning["unmatched_values"] == [
        {"value": {"customer_code": "missing"}, "rows": 2},
        {"value": {"customer_code": "other"}, "rows": 1},
    ]
    assert deps.sources == [check_source("Diagnosed the link from `orders` to `customers`, all rows")]
    assert progress == ["Checking all rows of `orders`", "Diagnosing the link from `orders` to `customers`"]


@pytest.mark.asyncio
async def test_rows_that_a_link_changes(serve: Any) -> None:
    """The result explains the new row count with the rows that have no match and those that have several."""
    serve(CHANGED_ROWS)

    result, deps, _ = await diagnose(entity_name="orders", parent_entity="customers")

    [diagnosed] = result["links"]
    assert diagnosed["how"] == "inner"
    [warning] = diagnosed["warnings"]
    assert warning["code"] == "ROW_COUNT_MISMATCH"
    assert "before=5, after=3" in warning["message"]
    assert warning["reproduced"] is True
    assert (warning["rows_before"], warning["rows_after"]) == (5, 3)
    assert (warning["rows_without_match"], warning["rows_with_several_matches"]) == (3, 1)
    assert warning["examples_without_match"] == [{"customer_code": "missing"}, {"customer_code": "other"}]
    assert warning["examples_with_several_matches"] == [{"customer_code": "C2"}]
    assert deps.sources == [check_source("Diagnosed the link from `orders` to `customers`, all rows")]


@pytest.mark.asyncio
@pytest.mark.parametrize("remote_key", ["system_id", "ecocode_definition_id"])
async def test_values_that_match_by_chance(serve: Any, remote_key: str) -> None:
    """Codes that equal a local number match the wrong row. Only the last code is reported, but all rows are affected."""
    serve(
        {
            "ecocode": fixed(
                ["ecocode_name", "code"],
                [["a", 2], ["b", 3], ["c", 3], ["d", 20]],
                public_id="ecocode_id",
                foreign_keys=[link("ecocode_definition", "code", remote_key, **KEEP_ROWS)],
            ),
            "ecocode_definition": fixed(
                ["label", "system_id", "ecocode_definition_id", "code"],
                [["x", 1, 1, 2], ["y", 2, 2, 3], ["z", 3, 3, 20]],
                public_id="ecocode_definition_id",
            ),
        }
    )

    result, _, _ = await diagnose(entity_name="ecocode")

    [diagnosed] = result["links"]
    assert diagnosed["compares_with_local_identity"] is True
    [warning] = diagnosed["warnings"]
    assert (warning["values_compared"], warning["values_without_match"]) == (3, 1)
    assert (warning["rows_compared"], warning["rows_without_match"]) == (4, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings, row_count_checked",
    [
        pytest.param({"how": "left", "constraints": {"cardinality": "many_to_one"}}, True, id="with constraints"),
        pytest.param({}, False, id="without constraints"),
    ],
)
async def test_link_without_a_warning(serve: Any, settings: dict[str, Any], row_count_checked: bool) -> None:
    """Core does not check the row count of a link without constraints, so no warning does not mean that no row is lost."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    entities["orders"]["values"] = ORDER_VALUES if not settings else ORDER_VALUES[:2]
    entities["orders"]["foreign_keys"] = [link("customers", "customer_code", "code", **settings)]
    serve(entities)

    result, deps, progress = await diagnose(entity_name="orders")

    assert result["ran"] is True
    [diagnosed] = result["links"]
    assert diagnosed["warnings"] == []
    assert diagnosed["row_count_checked"] is row_count_checked
    assert deps.sources == [check_source("Checked `orders`: data checks, complete mode")]
    assert progress == ["Checking all rows of `orders`"]


@pytest.mark.asyncio
async def test_row_count_of_a_cross_join_is_not_checked(serve: Any) -> None:
    """A cross join always changes the number of rows, so Core does not compare it, with or without constraints."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    entities["orders"]["foreign_keys"] = [{"entity": "customers", "how": "cross", "constraints": {"allow_row_decrease": True}}]
    serve(entities)

    result, _, _ = await diagnose(entity_name="orders")

    assert result["ran"] is True, result
    assert result["links"][0]["row_count_checked"] is False


@pytest.mark.asyncio
async def test_two_links_to_the_same_parent(serve: Any) -> None:
    """Each warning is shown with the link that raised it, and the other link stays without one."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    orders = entities["orders"]
    orders["columns"] = ["order_code", "customer_code", "payer_code"]
    orders["values"] = [["O1", "C1", "C1"], ["O2", "C2", "nobody"]]
    orders["foreign_keys"] = [link("customers", "customer_code", "code", **KEEP_ROWS), link("payers", "payer_code", "code", **KEEP_ROWS)]
    orders["foreign_keys"].append(link("customers", "payer_code", "code", drop_remote_id=True, **KEEP_ROWS))
    entities["payers"] = fixed(["code"], [["C1"], ["nobody"]], public_id="payer_id")
    serve(entities)

    result, deps, _ = await diagnose(entity_name="orders", parent_entity="customers")

    assert [diagnosed["local_keys"] for diagnosed in result["links"]] == [["customer_code"], ["payer_code"]]
    assert result["links"][0]["warnings"] == []
    [warning] = result["links"][1]["warnings"]
    assert warning["unmatched_values"] == [{"value": {"payer_code": "nobody"}, "rows": 1}]
    assert deps.sources == [check_source("Diagnosed the link from `orders` to `customers`, all rows")]


@pytest.mark.asyncio
async def test_only_five_warnings_are_diagnosed(serve: Any) -> None:
    """The sixth warning is not lost: its link says that the warning was not examined."""
    parents = [f"parent_{number}" for number in range(6)]
    entities = {name: fixed([f"{name}_code"], [["A"]], public_id=f"{name}_id") for name in parents}
    links = [link(name, f"code_{number}", f"{name}_code", **KEEP_ROWS) for number, name in enumerate(parents)]
    columns = ["child_code", *(f"code_{number}" for number in range(6))]
    entities["child"] = fixed(columns, [["X", *("B" * 6)]], public_id="child_id", foreign_keys=links)
    serve(entities)

    result, deps, _ = await diagnose(entity_name="child")

    warnings = [diagnosed["warnings"][0] for diagnosed in result["links"]]
    assert [warning.get("reproduced") for warning in warnings] == [True] * 5 + [None]
    assert "first 5 warnings" in warnings[5]["not_examined"]
    assert result["warnings_not_diagnosed"] == 1
    assert len(deps.sources) == 5

    result, _, _ = await diagnose(entity_name="child", parent_entity="parent_5")

    assert result["links"][0]["warnings"][0]["reproduced"] is True
    assert "warnings_not_diagnosed" not in result


@pytest.mark.asyncio
async def test_other_messages_of_the_entity_are_listed(serve: Any) -> None:
    """A warning about another link, or about the configuration, can explain the link that the question is about."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    orders = entities["orders"]
    orders["columns"] = ["order_code", "customer_code", "region_code"]
    orders["values"] = [["O1", "missing", "R9"], ["O1", "C1", "R1"]]
    orders["foreign_keys"].append(link("regions", "region_code", "code", **KEEP_ROWS))
    entities["regions"] = fixed(["code"], [["R1"], ["R1"]], public_id="region_id")
    serve(entities)

    result, _, _ = await diagnose(entity_name="orders", parent_entity="customers")

    other = result["other_messages"]
    assert {issue["entity"] for issue in other["issues"]} == {"orders"}
    codes = [issue.get("code") for issue in other["issues"]]
    assert "NON_UNIQUE_KEYS" in codes
    assert [issue["message"] for issue in other["issues"] if issue.get("code") == "FK_DATA_INTEGRITY"] == [
        "1 foreign key value(s) not found in 'regions' (R9)"
    ]


@pytest.mark.asyncio
async def test_data_check_that_does_not_run(serve: Any) -> None:
    """Nothing is said about the links when the project cannot be checked, and the cause is listed."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    entities["orders"]["foreign_keys"][0]["entity"] = "clients"
    serve(entities)

    result, deps, progress = await diagnose(entity_name="orders")

    assert result["ran"] is False
    assert "Structural errors prevent data validation" in result["reason"]
    assert any("clients" in issue["message"] for issue in result["issues"])
    assert "links" not in result
    assert deps.sources == [check_source("Could not diagnose the links of `orders`")]
    assert progress == ["Checking all rows of `orders`"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, reason, reproduced",
    [
        ("not_reproduced", "count_changed", False),
        ("not_reproduced", "no_unmatched_values", False),
        ("not_reproduced", "remote_empty", False),
        ("not_reproduced", "normalization_failed", None),
        ("not_reproduced", "project_unmappable", None),
        ("not_reproduced", "invalid_input", None),
        ("not_reproduced", "orders_incomplete", None),
        ("ineligible", "signature_mismatch", None),
    ],
)
async def test_integrity_diagnosis_that_does_not_reproduce(
    serve: Any, monkeypatch: pytest.MonkeyPatch, status: Any, reason: str, reproduced: bool | None
) -> None:
    """A diagnosis that could not run must not look like a warning that is gone."""
    serve(UNMATCHED_VALUES)

    async def inspect(_self: Any, **_arguments: Any) -> IntegrityTroubleshootResponse:
        return IntegrityTroubleshootResponse(status=status, reason=reason, message="What happened")

    monkeypatch.setattr(IntegrityTroubleshooterService, "inspect", inspect)

    result, deps, _ = await diagnose(entity_name="orders")

    [warning] = result["links"][0]["warnings"]
    assert warning.get("reproduced") is reproduced
    assert warning["not_examined" if reproduced is None else "reason"] == "What happened"
    assert "values_compared" not in warning
    label = "Checked `orders`: data checks, complete mode"
    if reproduced is not None:
        label = "Diagnosed the link from `orders` to `customers`, all rows"
    assert deps.sources == [check_source(label)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, reason, reproduced",
    [
        ("not_reproduced", "warning_not_raised", False),
        ("not_reproduced", "warning_changed", False),
        ("not_reproduced", "replay_failed", None),
        ("not_reproduced", "link_deferred", None),
        ("ineligible", "unsupported_join", None),
    ],
)
async def test_row_count_diagnosis_that_does_not_reproduce(
    serve: Any, monkeypatch: pytest.MonkeyPatch, status: Any, reason: str, reproduced: bool | None
) -> None:
    """The warning itself still gives the number of rows before and after."""
    serve(CHANGED_ROWS)

    async def open_context(_self: Any, **_arguments: Any) -> LinkExperimentContextResponse:
        return LinkExperimentContextResponse(status=status, reason=reason, message="What happened")

    monkeypatch.setattr(LinkTroubleshooterService, "open_context", open_context)

    result, _, _ = await diagnose(entity_name="orders")

    [warning] = result["links"][0]["warnings"]
    assert warning.get("reproduced") is reproduced
    assert warning["not_examined" if reproduced is None else "reason"] == "What happened"
    assert (warning["rows_before"], warning["rows_after"]) == (5, 3)
    assert "rows_without_match" not in warning


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [ProjectedBudgetExceeded("The link needs 900 MiB"), RuntimeError("password=hunter2")])
async def test_row_count_diagnosis_that_raises_an_error(serve: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    """The warning and its row counts are kept, and the reason has no credentials."""
    serve(CHANGED_ROWS)
    monkeypatch.setattr(LinkTroubleshooterService, "open_context", MagicMock(side_effect=error))

    text, deps, _ = await call_tool(entity_name="orders")

    assert "reproduced" not in text
    assert f"not_examined: '{type(error).__name__}: " in text
    assert "hunter2" not in text
    assert "rows_before: 5, rows_after: 3" in text
    assert deps.sources == [check_source("Checked `orders`: data checks, complete mode")]


@pytest.mark.asyncio
async def test_details_that_need_too_much_memory(serve: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A warning can be reproduced although the affected rows could not be counted."""
    serve(CHANGED_ROWS)
    monkeypatch.setattr(
        LinkTroubleshooterService, "_configured_diagnostics", MagicMock(side_effect=ProjectedBudgetExceeded("The link needs 900 MiB"))
    )

    result, _, _ = await diagnose(entity_name="orders")

    [warning] = result["links"][0]["warnings"]
    assert warning["reproduced"] is True
    assert (warning["rows_before"], warning["rows_after"]) == (5, 3)
    assert "900 MiB" in warning["details_missing"]
    assert "rows_without_match" not in warning


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments, reason, names",
    [
        pytest.param(
            {"entity_name": "order"}, "no entity named 'order'", {"entities": ["customers", "data_provider", "orders"]}, id="unknown entity"
        ),
        pytest.param(
            {"entity_name": "orders", "parent_entity": "clients"}, "no link to 'clients'", {"links_to": ["customers"]}, id="unknown parent"
        ),
        pytest.param({"entity_name": "customers"}, "has no links", {"entities_with_links": ["orders"]}, id="no links"),
    ],
)
async def test_names_that_do_not_fit(serve: Any, arguments: dict[str, Any], reason: str, names: dict[str, Any]) -> None:
    """The model gets the valid names in a normal result, because a second wrong call would end the question."""
    serve(UNMATCHED_VALUES)

    result, _, _ = await diagnose(**arguments)

    assert reason in result["reason"]
    assert {key: result[key] for key in names} == names
    assert "links" not in result


@pytest.mark.asyncio
async def test_twenty_affected_values_are_shown(serve: Any) -> None:
    """The values in most rows come first, and the others are only counted."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    codes = [f"X{number:02}" for number in range(21)]
    rows = [[f"O{number}", code] for number, code in enumerate([*codes, codes[-1]])]
    entities["orders"]["values"] = rows
    serve(entities)

    result, _, _ = await diagnose(entity_name="orders")

    [warning] = result["links"][0]["warnings"]
    shown = warning["unmatched_values"]
    assert [shown[0], shown[1]] == [{"value": {"customer_code": "X20"}, "rows": 2}, {"value": {"customer_code": "X00"}, "rows": 1}]
    assert len(shown) == 20
    assert warning["unmatched_values_left_out"] == 1
    assert (warning["values_without_match"], warning["rows_without_match"]) == (21, 22)


@pytest.mark.asyncio
async def test_twenty_examples_of_changed_rows_are_shown(serve: Any) -> None:
    """Repeated values are listed once, so that they do not hide the others."""
    entities = copy.deepcopy(CHANGED_ROWS)
    codes = ["A"] * 150 + [f"X{number:02}" for number in range(25)]
    entities["orders"]["values"] = [[f"O{number}", code] for number, code in enumerate([*codes, "C1"])]
    serve(entities)

    result, _, _ = await diagnose(entity_name="orders")

    [warning] = result["links"][0]["warnings"]
    assert warning["rows_without_match"] == 175
    assert warning["examples_without_match"] == [{"customer_code": code} for code in ["A", *(f"X{number:02}" for number in range(19))]]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entities, shown",
    [
        pytest.param(UNMATCHED_VALUES, "1 foreign key value(s) not found in 'regions'", id="values"),
        pytest.param(CHANGED_ROWS, "examples_without_match: [api_key: [REDACTED]]", id="rows"),
    ],
)
async def test_values_of_a_credential_column_are_not_sent(serve: Any, entities: dict[str, Any], shown: str) -> None:
    """The name of the column shows that it holds credentials, also in the message, which lists the values."""
    entities = copy.deepcopy(entities)
    orders = entities["orders"]
    orders["columns"] = ["order_code", "api_key"]
    orders["values"] = [["O1", "C1"], ["O2", "hunter2"]]
    orders["foreign_keys"][0]["local_keys"] = ["api_key"]
    entities["regions"] = fixed(["code"], [["C1"]], public_id="region_id")
    orders["foreign_keys"].append(link("regions", "api_key", "code", **KEEP_ROWS))
    serve(entities)

    text, _, _ = await call_tool(entity_name="orders", parent_entity="customers")
    text = " ".join(text.split())  # YAML breaks long lines.

    assert "reproduced: true" in text
    assert "api_key: [REDACTED]" in text
    assert shown in text
    assert "hunter2" not in text


@pytest.mark.asyncio
async def test_long_values_are_cut(serve: Any) -> None:
    """A value is cut as in a preview, after a password in it has been removed."""
    entities = copy.deepcopy(UNMATCHED_VALUES)
    url = f"postgresql://{'u' * 150}:hunter2hunter2@host/{'x' * 200}"
    entities["orders"]["values"] = [["O1", "C1"], ["O2", url]]
    serve(entities)

    result, _, _ = await diagnose(entity_name="orders")

    [warning] = result["links"][0]["warnings"]
    value = warning["unmatched_values"][0]["value"]["customer_code"]
    assert value.endswith("…")
    assert len(value) == 201
    assert "hunter2" not in str(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("entities", [UNMATCHED_VALUES, CHANGED_ROWS], ids=["values", "rows"])
async def test_diagnosis_leaves_nothing_behind(serve: Any, monkeypatch: pytest.MonkeyPatch, entities: dict[str, Any]) -> None:
    """The stores that the Troubleshoot link dialog uses stay empty, and the project is not changed."""
    links = link_experiment_context_store.LinkExperimentContextStore()
    values = integrity_troubleshooter_context_store.IntegrityTroubleshooterContextStore()
    monkeypatch.setattr(link_experiment_context_store, "_store", links)
    monkeypatch.setattr(integrity_troubleshooter_context_store, "_store", values)
    project = serve(entities)
    before = project.model_dump()

    result, _, _ = await diagnose(entity_name="orders")

    assert result["links"][0]["warnings"][0]["reproduced"] is True
    assert len(links) == 0
    assert not values._contexts  # pylint: disable=protected-access
    assert project.model_dump() == before


@pytest.mark.asyncio
async def test_page_gets_each_progress_message_before_the_work_starts(serve: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The checks keep the server busy, so a message that is not read before them would be shown when they are done."""
    serve(UNMATCHED_VALUES)
    monkeypatch.setattr(diagnose_link, "PROGRESS_PAUSE_SECONDS", 0.2)
    reported: list[str] = []
    shown: list[str] = []
    shown_at_start: list[str] = []

    async def read_as_the_stream_does() -> None:
        while True:
            shown.extend(reported[-1:])
            await asyncio.sleep(0.1)

    def note_what_is_shown(function: Any) -> Any:
        async def call(*args: Any, **kwargs: Any) -> Any:
            shown_at_start.extend(shown[-1:])
            return await function(*args, **kwargs)

        return call

    for owner, name in ((ValidationService, "validate_project_data"), (diagnose_link, "_diagnose_warning")):
        monkeypatch.setattr(owner, name, note_what_is_shown(getattr(owner, name)))
    ctx: Any = SimpleNamespace(deps=AdvisorDeps(project_name="demo", report=reported.append))

    page = asyncio.create_task(read_as_the_stream_does())
    await diagnose_link.diagnose_link(ctx, "orders")
    page.cancel()

    assert shown_at_start == ["Checking all rows of `orders`", "Diagnosing the link from `orders` to `customers`"]


@pytest.mark.asyncio
async def test_quick_tool_in_the_same_step_does_not_replace_the_progress_message(serve: Any) -> None:
    """The model often reads the parent entity and diagnoses the link in one step. The user waits for the diagnosis."""
    serve(UNMATCHED_VALUES)
    progress: list[str] = []
    calls = [ToolCallPart(TOOL, {"entity_name": "orders"}), ToolCallPart("read_entity", {"entity_name": "customers"})]

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        answered = any(isinstance(part, ToolReturnPart) for part in messages[-1].parts)
        return ModelResponse(parts=[TextPart("done")] if answered else calls)

    await build_agent(FunctionModel(respond)).run("question", deps=AdvisorDeps(project_name="demo", report=progress.append))

    assert progress == [
        "Reading `customers`",
        "Checking all rows of `orders`",
        "Diagnosing the link from `orders` to `customers`",
    ]
