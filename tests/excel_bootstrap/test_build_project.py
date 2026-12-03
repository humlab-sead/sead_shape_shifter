"""Tests for turning checked sheets into project entities."""

from copy import deepcopy
from datetime import datetime, time
from typing import Any

import pytest

from src.excel_bootstrap import CheckedSheet, ColumnReference, ProjectEntity, build_project
from src.target_model.models import TargetModel
from tests.excel_bootstrap.workbook_builder import target_model


def sheet(
    entity: str, columns: list[str], rows: list[list[Any]], references: list[str] | None = None, model: TargetModel | None = None
) -> CheckedSheet:
    return CheckedSheet(
        sheet_name=entity,
        entity_name=entity,
        public_id=str((model or target_model()).entities[entity].public_id),
        columns=columns,
        rows=rows,
        row_numbers=list(range(2, 2 + len(rows))),
        references=[
            ColumnReference(column=name, referenced_entity="x", in_workbook=False, kind="public_id_name") for name in references or []
        ],
    )


def build(*sheets: CheckedSheet, model: TargetModel | None = None) -> dict[str, ProjectEntity]:
    return {entity.name: entity for entity in build_project(list(sheets), model or target_model())}


def values_of(*values: Any, column: str = "value", model_type: str | None = None) -> tuple[str, list[Any]]:
    """Returns the type and written values of one column holding these values."""
    entity: dict[str, Any] = {"public_id": "item_id"}
    if model_type:
        entity["columns"] = {column: {"type": model_type}}
    model: TargetModel = target_model(item=entity)
    rows: list[list[Any]] = [[number, value] for number, value in enumerate(values, start=1)]
    item: ProjectEntity = build(sheet("item", ["system_id", column], rows, model=model), model=model)["item"]
    return item.column_types[column], item.data[column]


# Column types and values


def test_id_columns_are_integers() -> None:
    rows: list[list[Any]] = [[2.0, None, 7.0, "  "], [0, 5, None, -3], [2.0, 5, 1, 4]]

    site = build(sheet("site", ["system_id", "site_id", "region_id", "other"], rows, references=["other"]))["site"]

    assert site.column_types == {"system_id": "int", "site_id": "int", "region_id": "int", "other": "int"}
    assert site.data == {"system_id": [2, 0, 2], "site_id": [None, 5, 5], "region_id": [7, None, 1], "other": [None, -3, 4]}
    assert all(isinstance(value, int) for values in site.data.values() for value in values if value is not None)


def test_id_column_stays_an_integer_column_when_the_model_types_it_as_text() -> None:
    model = target_model(item={"public_id": "item_id", "columns": {"item_id": {"type": "string"}}})

    item = build(sheet("item", ["system_id", "item_id"], [[1, 4]], model=model), model=model)["item"]

    assert item.column_types["item_id"] == "int"


@pytest.mark.parametrize("column, expected", [("value", "string"), ("other_id", "int"), ("other_ID", "string")])
def test_columns_without_values_are_typed_by_name(column: str, expected: str) -> None:
    assert values_of(None, "  ", column=column) == (expected, [None, None])


@pytest.mark.parametrize(
    "values, expected",
    [
        pytest.param((True, None, False), ("bool", [True, None, False]), id="booleans"),
        pytest.param((1, None, 2.0, -(2**63), 2**63 - 1), ("int", [1, None, 2, -(2**63), 2**63 - 1]), id="integers"),
        pytest.param((1, 1.5, None, 2**53, -(2**53)), ("float", [1.0, 1.5, None, float(2**53), float(-(2**53))]), id="decimals"),
        pytest.param((1.5, 2**53 + 1), ("string", ["1.5", "9007199254740993"]), id="whole-number-too-large-for-float"),
        pytest.param((1, 2**63), ("string", ["1", "9223372036854775808"]), id="whole-number-beyond-both-limits"),
        pytest.param((True, 1), ("string", ["True", "1"]), id="booleans-and-integers"),
        pytest.param((True, 1.5), ("string", ["True", "1.5"]), id="booleans-and-decimals"),
        pytest.param(
            (datetime(2024, 11, 5), None, datetime(2024, 12, 31, 23, 59, 1)), ("date", ["2024-11-05", None, "2024-12-31"]), id="dates"
        ),
        pytest.param((datetime(2024, 11, 5), 2024), ("string", ["2024-11-05 00:00:00", "2024"]), id="dates-and-numbers"),
        pytest.param((time(13, 30),), ("string", ["13:30:00"]), id="time-without-a-date"),
        pytest.param((" a ", None, "  ", "007"), ("string", [" a ", None, None, "007"]), id="text"),
    ],
)
def test_other_columns_are_typed_by_their_values(values: tuple[Any, ...], expected: tuple[str, list[Any]]) -> None:
    column_type, written = values_of(*values)

    assert (column_type, written) == expected
    assert [type(value) for value in written] == [type(value) for value in expected[1]]


@pytest.mark.parametrize("model_type", ["string", "uuid", "numrange"])
@pytest.mark.parametrize(
    "values, expected",
    [
        pytest.param((1, 2), ["1", "2"], id="integers"),
        pytest.param((True, False), ["True", "False"], id="booleans"),
        pytest.param((datetime(2024, 11, 5),), ["2024-11-05 00:00:00"], id="dates"),
        pytest.param((None, "  "), [None, None], id="no-values"),
    ],
)
def test_model_text_columns_are_always_text(model_type: str, values: tuple[Any, ...], expected: list[Any]) -> None:
    assert values_of(*values, model_type=model_type) == ("string", expected)


@pytest.mark.parametrize("model_type", [None, "string"])
def test_text_columns_keep_every_value_in_full(model_type: str | None) -> None:
    values: tuple[Any, ...] = (
        datetime(2024, 11, 5),
        datetime(2024, 11, 5, 13, 30),
        datetime(2024, 11, 5, 13, 30, 1, 250000),
        time(13, 30, 0, 5),
        12,
        2.5,
        3.0,
        True,
        "  padded\ttext \n",
        "${HOME}",
    )

    column_type, written = values_of(*values, model_type=model_type)

    assert column_type == "string"
    assert written == [value if isinstance(value, str) else str(value) for value in values]
    assert written[0] == "2024-11-05 00:00:00"
    assert written[2] == "2024-11-05 13:30:01.250000"


def test_other_model_types_do_not_decide_the_column_type() -> None:
    assert values_of("x", model_type="integer") == ("string", ["x"])
    assert values_of(1, model_type="date") == ("int", [1])


# Added columns


def columns_model() -> TargetModel:
    return target_model(
        item={
            "public_id": "item_id",
            "columns": {
                "item_name": {"required": True, "type": "string"},
                "made_at": {"required": True, "generated": True},
                "note": {"type": "string"},
                "parent_id": {"required": True, "type": "integer"},
            },
        }
    )


def item_columns(columns: list[str], rows: list[list[Any]]) -> ProjectEntity:
    model: TargetModel = columns_model()
    return build(sheet("item", columns, rows, model=model), model=model)["item"]


def test_sheet_with_all_public_ids_gets_the_missing_required_columns() -> None:
    item = item_columns(["system_id", "item_id"], [[1, 10], [2, 11]])

    assert item.columns == ["system_id", "item_id", "item_name", "parent_id"]
    assert (item.data["item_name"], item.data["parent_id"]) == ([None, None], [None, None])
    assert (item.column_types["item_name"], item.column_types["parent_id"]) == ("string", "int")


@pytest.mark.parametrize(
    "columns, rows",
    [
        pytest.param(["system_id", "item_id"], [[1, 10], [2, None]], id="one-new-row"),
        pytest.param(["system_id", "item_id"], [[1, "  "]], id="blank-public-id"),
    ],
)
def test_sheet_with_a_new_row_gets_no_required_columns(columns: list[str], rows: list[list[Any]]) -> None:
    assert item_columns(columns, rows).columns == columns


def test_missing_public_id_column_is_added_after_the_sheet_columns() -> None:
    item = item_columns(["system_id", "extra"], [[1, "a"]])

    assert item.columns == ["system_id", "extra", "item_id"]
    assert (item.data["item_id"], item.column_types["item_id"], item.public_id) == ([None], "int", "item_id")


def test_sheet_without_rows_gets_the_public_id_and_required_columns() -> None:
    item = item_columns(["note"], [])

    assert item.columns == ["note", "item_id", "item_name", "parent_id"]
    assert all(values == [] for values in item.data.values())


def test_required_columns_that_are_present_are_not_added_again() -> None:
    item = item_columns(["parent_id", "system_id", "item_name", "item_id"], [[3, 1, "a", 10]])

    assert item.columns == ["parent_id", "system_id", "item_name", "item_id"]
    assert item.data["item_name"] == ["a"]


def test_input_sheets_are_not_changed() -> None:
    checked = sheet("site", ["system_id", "taken"], [[1.0, datetime(2024, 1, 1, 5)]])
    before = deepcopy(checked)

    build(checked)

    assert checked == before


def test_rows_keep_their_order_and_count() -> None:
    region = build(sheet("region", ["system_id", "region_id"], [[9, 1], [None, 1], [-1, None], [9, 2]]))["region"]

    assert region.data["system_id"] == [9, None, -1, 9]
    assert region.data["region_id"] == [1, 1, None, 2]


# Created entities and declarations


def link(entity: str, column: str) -> dict[str, Any]:
    return {"entity": entity, "local_keys": [column], "remote_keys": ["system_id"]}


def declarations(entity: ProjectEntity) -> tuple[list[dict[str, Any]], dict[str, str]]:
    return entity.foreign_keys, entity.foreign_key_value_sources


def test_missing_submission_and_data_provider_are_created_without_rows() -> None:
    entities = build(sheet("region", ["system_id"], [[1]]))

    assert list(entities) == ["region", "submission", "data_provider"]
    submission, provider = entities["submission"], entities["data_provider"]
    assert submission.public_id == "submission_id"
    assert submission.columns == [
        "system_id",
        "submission_id",
        "submission_state_id",
        "data_provider_id",
        "submission_name",
        "submission_uuid",
        "upload_date",
    ]
    assert submission.column_types == {
        "system_id": "int",
        "submission_id": "int",
        "submission_state_id": "int",
        "data_provider_id": "int",
        "submission_name": "string",
        "submission_uuid": "string",
        "upload_date": "string",
    }
    assert provider.columns == ["system_id", "data_provider_id", "data_provider_code", "notes", "method_id"]
    assert all(values == [] for values in [*submission.data.values(), *provider.data.values()])


def test_both_created_entities_are_linked_and_excluded_targets_have_no_value_source() -> None:
    entities = build()

    assert declarations(entities["submission"]) == ([link("data_provider", "data_provider_id")], {})
    assert declarations(entities["data_provider"]) == ([], {"method": "public_id"})


def test_a_sheet_replaces_the_created_entity_and_links_from_it_to_a_created_one_are_not_declared() -> None:
    columns: list[str] = ["system_id", "data_provider_id", "submission_state_id"]

    entities = build(sheet("submission", columns, [[1, 5, 6]], references=["data_provider_id", "submission_state_id"]))

    assert list(entities) == ["submission", "data_provider"]
    assert declarations(entities["submission"]) == ([], {})


def test_created_entity_links_to_sheets() -> None:
    entities = build(sheet("data_provider", ["system_id"], [[1]]), sheet("method", ["system_id"], [[1]]))

    assert list(entities) == ["data_provider", "method", "submission"]
    assert declarations(entities["submission"]) == ([link("data_provider", "data_provider_id")], {})
    # The sheet gets no new column, because its row has no public ID.
    assert declarations(entities["data_provider"]) == ([], {})


def test_no_entity_is_created_when_both_sheets_are_present() -> None:
    entities = build(
        sheet("submission", ["system_id", "data_provider_id"], [[1, 1]]),
        sheet("data_provider", ["system_id", "method_id"], [[1, 3]]),
    )

    assert list(entities) == ["submission", "data_provider"]
    assert declarations(entities["submission"]) == ([link("data_provider", "data_provider_id")], {})
    assert declarations(entities["data_provider"]) == ([], {"method": "public_id"})


def test_submission_data_provider_and_submission_state_get_no_value_source() -> None:
    targets: list[str] = ["submission", "data_provider", "submission_state"]
    model = target_model(item={"public_id": "item_id", "foreign_keys": [{"entity": name} for name in targets]})
    columns: list[str] = ["system_id", *(f"{name}_id" for name in targets)]

    item = build(sheet("item", columns, [[1, 2, 3, 4]], model=model), model=model)["item"]

    assert declarations(item) == ([], {})


def test_declarations_for_sheet_targets_and_missing_targets() -> None:
    entities = build(
        sheet("sample", ["system_id", "site_id", "method_id"], [[1, 1, 900]], references=["site_id", "method_id"]),
        sheet("site", ["system_id"], [[1]]),
    )

    assert declarations(entities["sample"]) == ([link("site", "site_id")], {"method": "public_id"})
    assert entities["sample"].column_types["method_id"] == "int"


def test_added_columns_are_declared() -> None:
    model = target_model(
        item={
            "public_id": "item_id",
            "columns": {"site_id": {"required": True}, "method_id": {"required": True, "type": "string"}},
            "foreign_keys": [{"entity": "site"}, {"entity": "method"}],
        }
    )

    entities = build(
        sheet("item", ["system_id", "item_id"], [[1, 2]], model=model), sheet("site", ["system_id"], [[1]], model=model), model=model
    )

    item = entities["item"]
    assert declarations(item) == ([link("site", "site_id")], {"method": "public_id"})
    assert (item.column_types["site_id"], item.column_types["method_id"]) == ("int", "int")


def test_only_direct_foreign_keys_with_a_column_are_declared() -> None:
    columns: list[str] = ["system_id", "value_class_id", "region_id", "location_id"]

    entities = build(
        sheet("value_class", columns[:3], [[1, 1, 1]], references=["region_id"]),  # self-reference and a name-only column
        sheet("site", ["system_id", "location_id"], [[1, 1]], references=["location_id"]),  # `via`, and no `region_id` column
        sheet("region", ["system_id"], [[1]]),
        sheet("location", ["system_id"], [[1]]),
    )

    assert declarations(entities["value_class"]) == ([], {})
    assert declarations(entities["site"]) == ([], {})


def test_entities_the_model_does_not_define_are_not_created() -> None:
    model = target_model()
    del model.entities["submission"]
    del model.entities["data_provider"]

    assert list(build(sheet("region", ["system_id"], []), model=model)) == ["region"]
