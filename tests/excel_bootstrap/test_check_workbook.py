"""Tests for a complete run of the workbook checks."""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from src.excel_bootstrap import CheckedSheet, CheckResult, ColumnReference, check_workbook
from src.issues import CoreIssue
from tests.excel_bootstrap.workbook_builder import target_model, write_workbook


def run(tmp_path: Path, sheets: dict[str, list[list[Any]]], options: str | None = None) -> CheckResult:
    options_path: Path | None = None
    if options is not None:
        options_path = tmp_path / "options.yml"
        options_path.write_text(options, encoding="utf-8")
    return check_workbook(write_workbook(tmp_path, sheets), target_model(), options_path)


def found(result: CheckResult) -> list[tuple[str | None, Any, str | None]]:
    return [(issue.code, issue.metadata.get("sheet"), issue.column) for issue in result.errors]


def test_valid_workbook_returns_every_sheet_with_unchanged_values(tmp_path: Path) -> None:
    sampled: datetime = datetime(2024, 12, 19)
    sheets: dict[str, list[list[Any]]] = {
        "tbl_physical_samples": [
            ["system_id", "physical_sample_id", None, "site_id", "taken", "mixed"],
            [1, 2000.0, None, 1, sampled, "007"],
            [2, None, "  ", None, None, 7],
        ],
        "sites": [["system_id", "name"], [1, " Site A "]],
        "notes": [["system_id"]],
    }

    result = run(tmp_path, sheets, "sheets:\n  sites: tbl_sites\npublic_ids:\n  notes: note_id\n")

    assert not result.errors
    assert not result.is_blocked
    assert result.sheets == [
        CheckedSheet(
            sheet_name="tbl_physical_samples",
            entity_name="sample",
            public_id="physical_sample_id",
            in_target_model=True,
            columns=["system_id", "physical_sample_id", "site_id", "taken", "mixed"],
            rows=[[1, 2000, 1, sampled, "007"], [2, None, None, None, 7]],
            row_numbers=[2, 3],
            references=[ColumnReference(column="site_id", referenced_entity="site", in_workbook=True, kind="direct_foreign_key")],
        ),
        CheckedSheet(
            sheet_name="sites",
            entity_name="site",
            public_id="site_id",
            in_target_model=True,
            columns=["system_id", "name"],
            rows=[[1, " Site A "]],
            row_numbers=[2],
            references=[],
        ),
        CheckedSheet(
            sheet_name="notes",
            entity_name="notes",
            public_id="note_id",
            in_target_model=False,
            columns=["system_id"],
            rows=[],
            row_numbers=[],
            references=[],
        ),
    ]


BROKEN_SHEETS: dict[str, list[list[Any]]] = {
    "site": [["system_id", "region_id", "name", "name"], [1, 9, "a", "b"], [None, 1, "c", "d"], [None], [3]],
    "unknown": [["system_id"], [0]],
    "region": [["system_id", "region_id"], [1, 5], [1, 5]],
}


def test_one_run_returns_errors_from_all_sheets_in_a_stable_order(tmp_path: Path) -> None:
    options: str = "sheets:\n  gone: tbl_sites\n"

    result = run(tmp_path, BROKEN_SHEETS, options)

    assert found(result) == [
        ("OPTIONS_UNKNOWN_SHEET", "gone", None),
        ("DUPLICATE_HEADER", "site", "name"),
        ("DATA_AFTER_EMPTY_ROW", "site", None),
        ("SYSTEM_ID_MISSING", "site", "system_id"),
        ("REFERENCE_UNMATCHED", "site", "region_id"),
        ("PUBLIC_ID_NAME_MISSING", "unknown", None),
        ("SYSTEM_ID_INVALID", "unknown", "system_id"),
        ("SYSTEM_ID_DUPLICATE", "region", "system_id"),
        ("PUBLIC_ID_DUPLICATE", "region", "region_id"),
    ]
    assert result.is_blocked
    assert not result.sheets
    assert all(issue.severity == "error" and issue.message for issue in result.errors)

    again = check_workbook(tmp_path / "workbook.xlsx", target_model(), tmp_path / "options.yml")
    assert [(issue.message, issue.metadata) for issue in again.errors] == [(issue.message, issue.metadata) for issue in result.errors]


def test_run_creates_no_files(tmp_path: Path) -> None:
    run(tmp_path, BROKEN_SHEETS)

    assert [path.name for path in tmp_path.iterdir()] == ["workbook.xlsx"]


def codes(issues: list[CoreIssue]) -> list[str | None]:
    return [issue.code for issue in issues]


def test_unreadable_workbook_is_the_only_issue(tmp_path: Path) -> None:
    result = check_workbook(tmp_path / "missing.xlsx", target_model())

    assert codes(result.errors) == ["WORKBOOK_UNREADABLE"]
    assert not result.sheets


def test_invalid_options_are_the_only_issue(tmp_path: Path) -> None:
    result = run(tmp_path, BROKEN_SHEETS, "skip: [site]\n")

    assert codes(result.errors) == ["OPTIONS_INVALID"]


def test_invalid_options_and_unreadable_workbook_are_both_returned(tmp_path: Path) -> None:
    result = check_workbook(tmp_path / "missing.xlsx", target_model(), tmp_path / "missing.yml")

    assert codes(result.errors) == ["OPTIONS_INVALID", "WORKBOOK_UNREADABLE"]


# Skipped checks. Each case also has an unrelated error on the same sheet, which is still reported.


def test_unknown_mapped_table_skips_name_checks_only(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "mystery": [["system_id", "mystery_id", "region_id"], [0, "x", 9]],
        "region": [["system_id"], [1]],
    }

    result = run(tmp_path, sheets, "sheets:\n  mystery: tbl_missing\n")

    assert found(result) == [
        ("MAPPED_TABLE_UNKNOWN", "mystery", None),
        ("SYSTEM_ID_INVALID", "mystery", "system_id"),
        ("REFERENCE_UNMATCHED", "mystery", "region_id"),
    ]


def test_missing_public_id_name_skips_public_id_checks_and_references_through_it(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "notes": [["system_id", "note_id"], [0, "x"], [1, "x"]],
        "site": [["system_id", "note_id", "region_id"], [1, 55, "y"]],
    }

    result = run(tmp_path, sheets)

    assert found(result) == [
        ("PUBLIC_ID_NAME_MISSING", "notes", None),
        ("SYSTEM_ID_INVALID", "notes", "system_id"),
        ("ID_VALUE_NOT_INTEGER", "site", "region_id"),
    ]


def test_repeated_names_skip_matching_of_references_that_could_mean_either_sheet(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "tbl_regions": [["system_id"], [1]],
        "region": [["system_id"], [2]],
        "sample": [["system_id", "region_id", "method_id"], [1, 40, "x"]],
        "site": [["system_id", "region_id"], [1, 41]],
    }

    result = run(tmp_path, sheets)

    assert found(result) == [
        ("DUPLICATE_ENTITY_NAME", None, None),
        ("DUPLICATE_PUBLIC_ID_NAME", None, "region_id"),
        ("ID_VALUE_NOT_INTEGER", "sample", "method_id"),
    ]


@pytest.mark.parametrize(
    "referencing_sheet",
    [
        pytest.param("sample", id="repeated-public-id-name"),
        pytest.param("site", id="direct-foreign-key-to-a-repeated-entity"),
    ],
)
def test_references_that_could_mean_either_sheet_are_still_checked_for_integers(tmp_path: Path, referencing_sheet: str) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "tbl_regions": [["system_id"], [1]],
        "region": [["system_id"], [2]],
        referencing_sheet: [["system_id", "region_id"], [1, "x"], [2, 40], [3, 1.5]],
    }

    result = run(tmp_path, sheets)

    # The values cannot be matched to a sheet, so the integer 40 is not reported as unmatched.
    assert found(result) == [
        ("DUPLICATE_ENTITY_NAME", None, None),
        ("DUPLICATE_PUBLIC_ID_NAME", None, "region_id"),
        ("ID_VALUE_NOT_INTEGER", referencing_sheet, "region_id"),
    ]
    assert result.errors[-1].metadata["rows"] == [2, 4]


def test_repeated_public_id_name_does_not_skip_a_direct_foreign_key_to_one_sheet(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "region": [["system_id"], [1]],
        "notes": [["system_id"], [1]],
        "site": [["system_id", "region_id"], [1, 41]],
        "sample": [["system_id", "region_id"], [1, 42]],
    }

    result = run(tmp_path, sheets, "public_ids:\n  notes: region_id\n")

    # `site` has a direct foreign key to `region`, so its value is matched. For `sample` the column could mean either sheet.
    assert found(result) == [("DUPLICATE_PUBLIC_ID_NAME", None, "region_id"), ("REFERENCE_UNMATCHED", "site", "region_id")]


def test_repeated_header_skips_checks_on_that_column_only(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id", "region_id", "method_id"], [1, "x", 99, "y"]],
        "region": [["system_id"], [1]],
    }

    result = run(tmp_path, sheets)

    assert found(result) == [("DUPLICATE_HEADER", "site", "region_id"), ("ID_VALUE_NOT_INTEGER", "site", "method_id")]


def test_repeated_system_id_header_skips_matching_but_not_the_integer_check(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 99], [2, "x"]],
        "region": [["system_id", "system_id", "region_id"], [1, 1, "y"]],
    }

    result = run(tmp_path, sheets)

    assert found(result) == [
        ("ID_VALUE_NOT_INTEGER", "site", "region_id"),
        ("DUPLICATE_HEADER", "region", "system_id"),
        ("ID_VALUE_NOT_INTEGER", "region", "region_id"),
    ]


def test_repeated_public_id_header_leaves_the_public_id_match_unknown(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 99]],
        "region": [["system_id", "region_id", "region_id"], [1, 99, 99]],
    }

    result = run(tmp_path, sheets)

    unmatched = result.errors[0]
    assert (unmatched.code, unmatched.metadata["matches_public_id"]) == ("REFERENCE_UNMATCHED", None)
    assert "could not be checked" in unmatched.message
    assert codes(result.errors) == ["REFERENCE_UNMATCHED", "DUPLICATE_HEADER"]


@pytest.mark.parametrize("referenced_rows", [[["=1+0"], [2]], [["=1+0"]]])
def test_unsaved_formula_in_a_referenced_system_id_column_keeps_reference_checks(tmp_path: Path, referenced_rows: list[list[Any]]) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 1]],
        "region": [["system_id"], *referenced_rows],
    }

    result = run(tmp_path, sheets)

    assert found(result) == [("REFERENCE_UNMATCHED", "site", "region_id"), ("FORMULA_WITHOUT_VALUE", "region", "system_id")]
