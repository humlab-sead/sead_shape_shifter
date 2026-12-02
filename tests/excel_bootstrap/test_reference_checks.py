"""Tests for finding reference columns and checking their values."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from src.excel_bootstrap import CheckResult, ColumnReference, check_workbook
from src.issues import CoreIssue
from src.target_model.models import TargetModel
from tests.excel_bootstrap.workbook_builder import save_exact_integer, target_model, write_workbook


def run(tmp_path: Path, sheets: dict[str, list[list[Any]]], options: str | None = None) -> CheckResult:
    options_path: Path | None = None
    if options is not None:
        options_path = tmp_path / "options.yml"
        options_path.write_text(options, encoding="utf-8")
    return check_workbook(write_workbook(tmp_path, sheets), target_model(), options_path)


def unmatched(issue: CoreIssue) -> tuple[Any, ...]:
    keys: tuple[str, ...] = ("sheet", "referenced_sheet", "value", "rows", "matches_public_id")
    return (issue.code, issue.column, *(issue.metadata.get(key) for key in keys))


def references(result: CheckResult, sheet_name: str) -> list[ColumnReference]:
    assert not result.errors, [issue.message for issue in result.errors]
    return next(sheet.references for sheet in result.sheets if sheet.sheet_name == sheet_name)


def reference(column: str, entity: str, in_workbook: bool, kind: str = "direct_foreign_key") -> ColumnReference:
    return ColumnReference(column=column, referenced_entity=entity, in_workbook=in_workbook, kind=kind)  # type: ignore[arg-type]


STANDARD_MODEL_PATH: Path = Path(__file__).parents[2] / "resources" / "target_models" / "sead_standard_model.yml"


def found(result: CheckResult) -> list[CoreIssue]:
    return result.errors + result.warnings


REGIONS: list[list[Any]] = [["system_id", "region_id"], [1, 501], [2, 502]]


def test_matched_direct_foreign_key(tmp_path: Path) -> None:
    result = run(tmp_path, {"site": [["system_id", "region_id"], [1, 2], [2, 1.0], [3, None], [4, "  "]], "region": REGIONS})

    assert references(result, "site") == [reference("region_id", "region", True)]


def test_unmatched_direct_foreign_key_is_reported_per_value_with_all_rows(tmp_path: Path) -> None:
    sites: list[list[Any]] = [["system_id", "region_id"], [1, 501], [2, 1], [3, 77], [4, 501.0]]

    result = run(tmp_path, {"site": sites, "region": REGIONS})

    assert not result.is_blocked
    assert references(result, "site") == [reference("region_id", "region", True)]
    assert [issue.severity for issue in result.warnings] == ["warning", "warning"]
    assert [unmatched(issue) for issue in result.warnings] == [
        ("REFERENCE_UNMATCHED", "region_id", "site", "region", 501, [2, 5], True),
        ("REFERENCE_UNMATCHED", "region_id", "site", "region", 77, [4], False),
    ]
    first, second = result.warnings
    assert first.entity == "site"
    for part in ("'site'", "'region_id'", "'region'", "501", "rows 2, 5", "is a public ID"):
        assert part in first.message
    assert "is not a public ID" in second.message


def test_public_id_flag_is_false_without_a_public_id_column(tmp_path: Path) -> None:
    result = run(tmp_path, {"site": [["system_id", "region_id"], [1, 501]], "region": [["system_id"], [1]]})

    assert [issue.metadata["matches_public_id"] for issue in result.warnings] == [False]


def test_column_named_after_the_public_id_of_another_sheet(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "note_id"], [1, 1], [2, 9]],
        "note": [["system_id", "note_id"], [1, 100]],
    }

    result = run(tmp_path, sheets)

    assert [unmatched(issue) for issue in result.warnings] == [("REFERENCE_UNMATCHED", "note_id", "site", "note", 9, [3], False)]


def test_column_in_a_sheet_without_foreign_keys_named_after_another_sheet(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {"note": [["system_id", "region_id"], [1, 2], [2, 9]], "region": REGIONS}

    result = run(tmp_path, sheets)

    assert [unmatched(issue) for issue in result.warnings] == [("REFERENCE_UNMATCHED", "region_id", "note", "region", 9, [3], False)]


def test_reference_kinds_are_returned(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "sample": [["system_id", "site_id", "note_id", "region_id", "method_id"], [1, 1, 1, 600, 700]],
        "site": [["system_id"], [1]],
        "note": [["system_id", "note_id"], [1, None]],
    }

    result = run(tmp_path, sheets)

    assert references(result, "sample") == [
        reference("site_id", "site", True),
        reference("note_id", "note", True, "public_id_name"),
        reference("region_id", "region", False, "public_id_name"),
        reference("method_id", "method", False),
    ]


@pytest.mark.parametrize("column", ["region_id", "method_id"])
@pytest.mark.parametrize("sheet_name", ["site", "sample"])
def test_reference_to_the_entity_of_a_skipped_sheet_is_not_looked_up(tmp_path: Path, sheet_name: str, column: str) -> None:
    sheets: dict[str, list[list[Any]]] = {
        sheet_name: [["system_id", column], [1, 12345]],
        "altered_regions": [["system_id"], [1]],
        "altered_methods": [["system_id"], [1]],
    }

    result = run(tmp_path, sheets)

    (found_reference,) = references(result, sheet_name)
    assert (found_reference.column, found_reference.in_workbook) == (column, False)
    assert [issue.code for issue in result.warnings] == ["ENTITY_SKIPPED", "ENTITY_SKIPPED"]


def test_via_target_column_is_checked_as_a_public_id_name(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "location_id"], [1, 1]],
        "location": [["system_id", "location_id"], [1, 900]],
    }

    result = run(tmp_path, sheets)

    assert references(result, "site") == [reference("location_id", "location", True, "public_id_name")]


def test_self_references_and_unlisted_columns_are_not_checked(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "value_class_id", "parent_id", "symbol_id"], [1, 4000, 99, "text"]]

    result = run(tmp_path, {"value_class": rows})

    assert references(result, "value_class") == []


def test_entity_not_in_the_workbook_is_not_looked_up(tmp_path: Path) -> None:
    result = run(tmp_path, {"sample": [["system_id", "method_id"], [1, 12345]]})

    assert references(result, "sample") == [reference("method_id", "method", False)]


def test_submission_and_data_provider_are_not_looked_up_in_the_standard_model(tmp_path: Path) -> None:
    model = TargetModel.model_validate(yaml.safe_load(STANDARD_MODEL_PATH.read_text(encoding="utf-8")))
    path: Path = write_workbook(tmp_path, {"dataset_submission": [["system_id", "submission_id"], [1, 12345]], "submission": []})
    without_sheet: Path = write_workbook(tmp_path, {"submission": [["system_id", "data_provider_id"], [1, 678]]}, "other.xlsx")

    result = check_workbook(without_sheet, model)
    with_sheet = check_workbook(path, model)

    assert references(result, "submission") == [reference("data_provider_id", "data_provider", False)]
    assert [issue.code for issue in with_sheet.warnings] == ["REFERENCE_UNMATCHED"]
    assert [issue.code for issue in with_sheet.errors] == ["HEADER_ROW_MISSING"]


def test_non_integer_reference_to_an_entity_not_in_the_workbook(tmp_path: Path) -> None:
    result = run(tmp_path, {"sample": [["system_id", "method_id"], [1, "5"], [2, 5], [3, True]]})

    assert [(issue.code, issue.column, issue.metadata["rows"]) for issue in result.errors] == [
        ("ID_VALUE_NOT_INTEGER", "method_id", [2, 4])
    ]


def test_invalid_reference_value_is_not_also_unmatched(tmp_path: Path) -> None:
    result = run(tmp_path, {"site": [["system_id", "region_id"], [1, "1"], [2, 8]], "region": REGIONS})

    assert [(issue.code, issue.metadata["rows"]) for issue in result.errors] == [("ID_VALUE_NOT_INTEGER", [2])]
    assert [(issue.code, issue.metadata["rows"]) for issue in result.warnings] == [("REFERENCE_UNMATCHED", [3])]


@pytest.mark.parametrize("value", [2**53 + 1, -(2**53) - 1, 2**63])
def test_reference_value_beyond_2_to_the_53_blocks(tmp_path: Path, value: int) -> None:
    path: Path = write_workbook(tmp_path, {"sample": [["system_id", "method_id"], [1, 7], [2, 7]]})
    save_exact_integer(path, "sample", "B2", 2**53)
    save_exact_integer(path, "sample", "B3", value)

    result = check_workbook(path, target_model())

    assert [(issue.code, issue.metadata["rows"]) for issue in result.errors] == [("ID_VALUE_NOT_INTEGER", [3])]


@pytest.mark.parametrize(
    "regions",
    [
        pytest.param([["region_id"], [1]], id="no-system-id-column"),
        pytest.param([["system_id", "region_id"], [None, 1]], id="blank-system-ids"),
        pytest.param([["system_id"]], id="no-rows"),
        pytest.param([], id="no-header-row"),
    ],
)
def test_references_to_a_sheet_without_system_ids_are_unmatched(tmp_path: Path, regions: list[list[Any]]) -> None:
    result = run(tmp_path, {"site": [["system_id", "region_id"], [1, 1]], "region": regions})

    assert [issue.metadata["rows"] for issue in result.warnings if issue.code == "REFERENCE_UNMATCHED"] == [[2]]


def test_rows_after_an_empty_row_do_not_satisfy_references(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 2]],
        "region": [["system_id"], [1], [None], [2]],
    }

    result = run(tmp_path, sheets)

    assert [issue.code for issue in found(result)] == ["DATA_AFTER_EMPTY_ROW", "REFERENCE_UNMATCHED"]


def test_non_positive_system_id_does_not_satisfy_a_reference(tmp_path: Path) -> None:
    result = run(tmp_path, {"site": [["system_id", "region_id"], [1, 0]], "region": [["system_id"], [0]]})

    assert [issue.code for issue in result.warnings] == ["REFERENCE_UNMATCHED", "SYSTEM_ID_INVALID"]


def test_more_than_100_unmatched_rows_are_all_listed(tmp_path: Path) -> None:
    sites: list[list[Any]] = [["system_id", "region_id"]] + [[number, 99] for number in range(1, 151)]

    result = run(tmp_path, {"site": sites, "region": REGIONS})

    (issue,) = result.warnings
    assert issue.metadata["rows"] == list(range(2, 152))
    assert ", ".join(str(row) for row in range(2, 152)) in issue.message
