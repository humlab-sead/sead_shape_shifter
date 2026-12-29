"""Tests for a complete run of the workbook checks."""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from loguru import logger

from src.excel_bootstrap import CheckedSheet, CheckResult, ColumnReference, build_project, check_workbook
from src.issues import CoreIssue
from tests.excel_bootstrap.workbook_builder import target_model, write_workbook


def run(tmp_path: Path, sheets: dict[str, list[list[Any]]], options: str | None = None, **entities: dict[str, Any]) -> CheckResult:
    options_path: Path | None = None
    if options is not None:
        options_path = tmp_path / "options.yml"
        options_path.write_text(options, encoding="utf-8")
    return check_workbook(write_workbook(tmp_path, sheets), target_model(**entities), options_path)


def found(issues: list[CoreIssue]) -> list[tuple[str | None, Any, str | None]]:
    return [(issue.code, issue.metadata.get("sheet"), issue.column) for issue in issues]


def codes(issues: list[CoreIssue]) -> list[str | None]:
    return [issue.code for issue in issues]


@pytest.fixture(name="logged")
def fixture_logged():
    """Collects the messages logged as warnings during one test."""
    messages: list[str] = []
    sink: int = logger.add(lambda message: messages.append(message.record["message"]), level="WARNING", filter="src.excel_bootstrap")
    yield messages
    logger.remove(sink)


def test_valid_workbook_returns_every_sheet_with_unchanged_values(tmp_path: Path) -> None:
    sampled: datetime = datetime(2024, 12, 19)
    sheets: dict[str, list[list[Any]]] = {
        "tbl_physical_samples": [
            ["system_id", "physical_sample_id", None, "site_id", "taken", "mixed"],
            [1, 2000.0, None, 1, sampled, "007"],
            [2, None, "  ", None, None, 7],
        ],
        "sites": [["system_id ", " name"], [1, " Site A "]],
        "tbl_notes": [["system_id"]],
    }

    result = run(tmp_path, sheets, "sheets:\n  sites: tbl_sites\n")

    assert not result.errors
    assert not result.warnings
    assert not result.is_blocked
    assert result.sheets == [
        CheckedSheet(
            sheet_name="tbl_physical_samples",
            entity_name="sample",
            public_id="physical_sample_id",
            columns=["system_id", "physical_sample_id", "site_id", "taken", "mixed"],
            rows=[[1, 2000, 1, sampled, "007"], [2, None, None, None, 7]],
            row_numbers=[2, 3],
            references=[ColumnReference(column="site_id", referenced_entity="site", in_workbook=True, kind="direct_foreign_key")],
        ),
        CheckedSheet(
            sheet_name="sites",
            entity_name="site",
            public_id="site_id",
            columns=["system_id", "name"],
            rows=[[1, " Site A "]],
            row_numbers=[2],
            references=[],
        ),
        CheckedSheet(
            sheet_name="tbl_notes",
            entity_name="note",
            public_id="note_id",
            columns=["system_id"],
            rows=[],
            row_numbers=[],
            references=[],
        ),
    ]


def test_sheet_and_wildcard_ignores_are_omitted_from_the_project(tmp_path: Path, logged: list[str]) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [
            ["system_id", "site_id", "region_id", "name", "review_note", "helper_note"],
            [1, 10, 1, "Site A", "check later", "private"],
        ],
        "region": [["system_id", "region_id", "review_note"], [1, 20, "check later"]],
    }
    options: str = "ignore:\n  columns:\n    site: [helper_note]\n    wildcard: [review_note]\n"

    result = run(tmp_path, sheets, options)

    assert not result.errors
    assert codes(result.warnings) == ["COLUMN_IGNORED", "COLUMN_IGNORED", "COLUMN_IGNORED"]
    assert [sheet.columns for sheet in result.sheets] == [
        ["system_id", "site_id", "region_id", "name"],
        ["system_id", "region_id"],
    ]
    assert [sheet.rows for sheet in result.sheets] == [[[1, 10, 1, "Site A"]], [[1, 20]]]
    site = next(entity for entity in build_project(result.sheets, target_model()) if entity.name == "site")
    assert site.columns == ["system_id", "site_id", "region_id", "name"]
    assert logged == [f"{issue.code}: {issue.message}" for issue in result.warnings]


def test_missing_named_sheet_and_column_block_but_wildcard_columns_may_be_absent(tmp_path: Path) -> None:
    workbook = {"site": [["system_id", "site_id", "name"], [1, 10, "Site A"]]}
    missing_entries = run(
        tmp_path,
        workbook,
        "ignore:\n  columns:\n    missing: [review_note]\n    site: [unknown_column]\n",
    )

    assert codes(missing_entries.errors) == ["OPTIONS_UNKNOWN_SHEET", "OPTIONS_UNKNOWN_COLUMN"]

    wildcard_absent = run(tmp_path, workbook, "ignore:\n  columns:\n    wildcard: [review_note]\n")

    assert not wildcard_absent.errors
    assert wildcard_absent.sheets[0].columns == ["system_id", "site_id", "name"]


def test_protected_columns_cannot_be_ignored(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        {"site": [["system_id", "site_id", "region_id", "method_id"], [1, 10, 20, 30]]},
        "ignore:\n  columns:\n    site: [system_id, site_id, region_id, method_id]\n",
    )

    assert codes(result.errors) == ["OPTIONS_PROTECTED_COLUMN"] * 4
    assert [issue.column for issue in result.errors] == ["system_id", "site_id", "region_id", "method_id"]


def test_required_target_model_column_cannot_be_ignored(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        {"site": [["system_id", "site_id", "required_note"], [1, 10, "keep"]]},
        "ignore:\n  columns:\n    site: [required_note]\n",
        site={
            "target_table": "tbl_sites",
            "public_id": "site_id",
            "columns": {"required_note": {"required": True}},
        },
    )

    assert codes(result.errors) == ["OPTIONS_REQUIRED_COLUMN"]
    assert result.errors[0].column == "required_note"


def test_wildcard_sheet_conflicts_with_global_wildcard_option(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        {"wildcard": [["system_id", "wildcard_id", "name"], [1, 10, "a"]]},
        "ignore:\n  columns:\n    wildcard: [review_note]\n",
        wildcard={"target_table": "tbl_wildcard", "public_id": "wildcard_id"},
    )

    assert codes(result.errors) == ["OPTIONS_WILDCARD_SHEET"]


BROKEN_SHEETS: dict[str, list[list[Any]]] = {
    "site": [["system_id", "region_id", "name", "name"], [1, 9, "a", "b"], [None, 1, "c", "d"], [None], [3]],
    "unknown": [["system_id"], [0]],
    "region": [["system_id", "region_id"], [1, 5], [1, 5]],
}


def test_one_run_returns_errors_and_warnings_from_all_sheets_in_a_stable_order(tmp_path: Path, logged: list[str]) -> None:
    options: str = "sheets:\n  gone: tbl_sites\n"

    result = run(tmp_path, BROKEN_SHEETS, options)

    assert found(result.errors) == [
        ("OPTIONS_UNKNOWN_SHEET", "gone", None),
        ("DUPLICATE_HEADER", "site", "name"),
        ("DATA_AFTER_EMPTY_ROW", "site", None),
    ]
    assert found(result.warnings) == [
        ("SYSTEM_ID_MISSING", "site", "system_id"),
        ("REFERENCE_UNMATCHED", "site", "region_id"),
        ("ENTITY_SKIPPED", "unknown", None),
        ("SYSTEM_ID_DUPLICATE", "region", "system_id"),
        ("PUBLIC_ID_DUPLICATE", "region", "region_id"),
    ]
    assert result.is_blocked
    assert not result.sheets
    assert all(issue.severity == "error" and issue.message for issue in result.errors)
    assert all(issue.severity == "warning" and issue.message for issue in result.warnings)
    assert logged == [f"{issue.code}: {issue.message}" for issue in result.warnings]

    again = check_workbook(tmp_path / "workbook.xlsx", target_model(), tmp_path / "options.yml")
    for first, second in ((result.errors, again.errors), (result.warnings, again.warnings)):
        assert [(issue.message, issue.metadata) for issue in first] == [(issue.message, issue.metadata) for issue in second]


def test_warnings_alone_do_not_block(tmp_path: Path, logged: list[str]) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id", "a note"], [0, 9, "x"], [None, 9, None]],
        "other": [["system_id"], ["not checked"], [None], [1]],
    }

    result = run(tmp_path, sheets)

    assert not result.is_blocked
    assert not result.errors
    assert codes(result.warnings) == ["COLUMN_IGNORED", "SYSTEM_ID_MISSING", "SYSTEM_ID_INVALID", "ENTITY_SKIPPED"]
    (sheet,) = result.sheets
    assert (sheet.columns, sheet.rows) == (["system_id", "region_id"], [[0, 9], [None, 9]])
    assert len(logged) == 4


def test_log_lists_every_row_of_a_long_warning(tmp_path: Path, logged: list[str]) -> None:
    sites: list[list[Any]] = [["system_id", "region_id"]] + [[number, 99] for number in range(1, 151)]

    run(tmp_path, {"site": sites, "region": [["system_id"], [1]]})

    (message,) = logged
    assert message.startswith("REFERENCE_UNMATCHED: ")
    assert ", ".join(str(row) for row in range(2, 152)) in message


def test_braces_in_names_are_logged_as_written(tmp_path: Path, logged: list[str]) -> None:
    run(tmp_path, {"{0} {missing}": [["system_id"]], "site": [["system_id", "{x}"], [1, 2]]})

    assert [message.split(":")[0] for message in logged] == ["ENTITY_SKIPPED", "COLUMN_IGNORED"]
    assert "'{0} {missing}'" in logged[0]
    assert "'{x}'" in logged[1]


def test_workbook_where_every_sheet_is_skipped(tmp_path: Path) -> None:
    result = run(tmp_path, {"a": [["system_id"], ["x"]], "b": []})

    assert not result.is_blocked
    assert not result.sheets
    assert codes(result.warnings) == ["ENTITY_SKIPPED", "ENTITY_SKIPPED"]


def test_mapping_to_an_unmatched_name_skips_the_sheet_without_blocking(tmp_path: Path) -> None:
    result = run(tmp_path, {"site": [["name", "name"], ["a", "b"]]}, "sheets:\n  site: tbl_missing\n")

    assert not result.errors
    assert codes(result.warnings) == ["ENTITY_SKIPPED"]


def test_public_ids_in_the_options_file_are_rejected(tmp_path: Path) -> None:
    result = run(tmp_path, {"site": [["system_id"]]}, "public_ids:\n  site: x_id\n")

    assert codes(result.errors) == ["OPTIONS_INVALID"]


def test_run_creates_no_files(tmp_path: Path) -> None:
    run(tmp_path, BROKEN_SHEETS)

    assert [path.name for path in tmp_path.iterdir()] == ["workbook.xlsx"]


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


def test_missing_public_id_name_skips_public_id_checks_and_references_through_it(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "unnamed": [["system_id", "unnamed_id"], [0, "x"], [1, "x"]],
        "site": [["system_id", "unnamed_id", "region_id"], [1, 55, "y"]],
    }

    result = run(tmp_path, sheets, unnamed={})

    assert found(result.errors) == [("PUBLIC_ID_NAME_MISSING", "unnamed", None), ("ID_VALUE_NOT_INTEGER", "site", "region_id")]
    assert found(result.warnings) == [("SYSTEM_ID_INVALID", "unnamed", "system_id")]


def test_repeated_names_skip_matching_of_references_that_could_mean_either_sheet(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "tbl_regions": [["system_id"], [1]],
        "region": [["system_id"], [2]],
        "sample": [["system_id", "region_id", "method_id"], [1, 40, "x"]],
        "site": [["system_id", "region_id"], [1, 41]],
    }

    result = run(tmp_path, sheets)

    assert found(result.errors) == [
        ("DUPLICATE_ENTITY_NAME", None, None),
        ("DUPLICATE_PUBLIC_ID_NAME", None, "region_id"),
        ("ID_VALUE_NOT_INTEGER", "sample", "method_id"),
    ]
    assert not result.warnings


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
    assert found(result.errors) == [
        ("DUPLICATE_ENTITY_NAME", None, None),
        ("DUPLICATE_PUBLIC_ID_NAME", None, "region_id"),
        ("ID_VALUE_NOT_INTEGER", referencing_sheet, "region_id"),
    ]
    assert not result.warnings
    assert result.errors[-1].metadata["rows"] == [2, 4]


def test_repeated_public_id_name_does_not_skip_a_direct_foreign_key_to_one_sheet(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "region": [["system_id"], [1]],
        "note": [["system_id"], [1]],
        "site": [["system_id", "region_id"], [1, 41]],
        "sample": [["system_id", "region_id"], [1, 42]],
    }

    result = run(tmp_path, sheets, note={"public_id": "region_id"})

    # `site` has a direct foreign key to `region`, so its value is matched. For `sample` the column could mean either sheet.
    assert found(result.errors) == [("DUPLICATE_PUBLIC_ID_NAME", None, "region_id")]
    assert found(result.warnings) == [("REFERENCE_UNMATCHED", "site", "region_id")]


def test_repeated_header_skips_checks_on_that_column_only(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id", "region_id", "method_id"], [1, "x", 99, "y"]],
        "region": [["system_id"], [1]],
    }

    result = run(tmp_path, sheets)

    assert found(result.errors) == [("DUPLICATE_HEADER", "site", "region_id"), ("ID_VALUE_NOT_INTEGER", "site", "method_id")]
    assert not result.warnings


def test_repeated_system_id_header_skips_matching_but_not_the_integer_check(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 99], [2, "x"]],
        "region": [["system_id", "system_id", "region_id"], [1, 1, "y"]],
    }

    result = run(tmp_path, sheets)

    assert found(result.errors) == [
        ("ID_VALUE_NOT_INTEGER", "site", "region_id"),
        ("DUPLICATE_HEADER", "region", "system_id"),
        ("ID_VALUE_NOT_INTEGER", "region", "region_id"),
    ]
    assert not result.warnings


def test_repeated_public_id_header_leaves_the_public_id_match_unknown(tmp_path: Path) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 99]],
        "region": [["system_id", "region_id", "region_id"], [1, 99, 99]],
    }

    result = run(tmp_path, sheets)

    (unmatched,) = result.warnings
    assert (unmatched.code, unmatched.metadata["matches_public_id"]) == ("REFERENCE_UNMATCHED", None)
    assert "could not be checked" in unmatched.message
    assert codes(result.errors) == ["DUPLICATE_HEADER"]


@pytest.mark.parametrize("referenced_rows", [[["=1+0"], [2]], [["=1+0"]]])
def test_unsaved_formula_in_a_referenced_system_id_column_keeps_reference_checks(tmp_path: Path, referenced_rows: list[list[Any]]) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id"], [1, 1]],
        "region": [["system_id"], *referenced_rows],
    }

    result = run(tmp_path, sheets)

    assert found(result.errors) == [("FORMULA_WITHOUT_VALUE", "region", "system_id")]
    assert found(result.warnings) == [("REFERENCE_UNMATCHED", "site", "region_id")]
