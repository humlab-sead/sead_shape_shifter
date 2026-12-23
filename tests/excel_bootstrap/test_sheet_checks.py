"""Tests for the layout and identity checks of a single sheet."""

from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
import pytest

from src.excel_bootstrap.checks import IdentityValues, SheetLayout, check_identities, check_layout, is_valid_column_name
from src.excel_bootstrap.naming import SheetNames
from src.excel_bootstrap.reader import read_workbook
from src.issues import CoreIssue
from tests.excel_bootstrap.workbook_builder import save_exact_integer, save_formula_result, write_workbook

NAMES = SheetNames(sheet_name="s", entity_name="site", public_id="site_id")


def layout_of(path: Path) -> tuple[SheetLayout, list[CoreIssue]]:
    sheets = read_workbook(path)
    assert isinstance(sheets, list)
    return check_layout(sheets[0], NAMES)


def check_sheet(tmp_path: Path, rows: list[list[Any]]) -> tuple[SheetLayout, IdentityValues, list[CoreIssue]]:
    layout, issues = layout_of(write_workbook(tmp_path, {"s": rows}))
    identities, identity_issues = check_identities(layout)
    return layout, identities, issues + identity_issues


def details(issues: list[CoreIssue], *keys: str) -> list[tuple[Any, ...]]:
    return [(issue.code, *(issue.metadata.get(key) for key in keys)) for issue in issues]


# Layout


def test_valid_sheet_has_no_issues(tmp_path: Path) -> None:
    layout, identities, issues = check_sheet(tmp_path, [["system_id", "site_id", "name"], [1, 10, "a"], [2, None, "b"]])

    assert not issues
    assert [column.header for column in layout.columns.values()] == ["system_id", "site_id", "name"]
    assert [row.number for row in layout.rows] == [2, 3]
    assert identities == IdentityValues(system_ids={1, 2}, public_ids={10})


@pytest.mark.parametrize("rows", [[], [[None, None], [1, "a"]], [["  ", None], [1, "a"]]])
def test_blank_header_row_is_reported(tmp_path: Path, rows: list[list[Any]]) -> None:
    _, identities, issues = check_sheet(tmp_path, rows)

    assert issues[0].code == "HEADER_ROW_MISSING"
    assert not [issue for issue in issues if issue.code and issue.code.startswith("SYSTEM_ID")]
    assert identities == IdentityValues(system_ids=set(), public_ids=set())


def test_header_without_rows_is_valid(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["name"]])

    assert not issues


@pytest.mark.parametrize("empty_rows", [1, 3])
def test_data_after_empty_rows_is_reported_and_not_checked(tmp_path: Path, empty_rows: int) -> None:
    rows: list[list[Any]] = [["system_id", "site_id"], [1, 10]] + [[None, None]] * empty_rows
    rows += [["x", 10], [None, None], [1, "y"]]

    layout, identities, issues = check_sheet(tmp_path, rows)

    first_extra: int = 3 + empty_rows
    assert details(issues, "sheet", "rows") == [("DATA_AFTER_EMPTY_ROW", "s", [first_extra, first_extra + 2])]
    assert str(first_extra + 2) in issues[0].message
    assert [row.number for row in layout.rows] == [2]
    assert identities == IdentityValues(system_ids={1}, public_ids={10})
    assert issues[0].severity == "error"


def test_empty_row_directly_below_the_header_makes_all_data_extra(tmp_path: Path) -> None:
    layout, _, issues = check_sheet(tmp_path, [["system_id"], [None], [1], [2]])

    assert details(issues, "rows") == [("DATA_AFTER_EMPTY_ROW", [3, 4])]
    assert not layout.rows


def test_trailing_empty_rows_are_valid(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["system_id"], [1]]})
    workbook = openpyxl.load_workbook(path)
    workbook["s"]["A5"] = "   "
    workbook.save(path)

    _, issues = layout_of(path)

    assert not issues


def test_empty_column_without_header_is_skipped(tmp_path: Path) -> None:
    layout, _, issues = check_sheet(tmp_path, [["system_id", None, "name"], [1, "  ", "a"]])

    assert not issues
    assert [(column.header, column.letter) for column in layout.columns.values()] == [("system_id", "A"), ("name", "C")]


def test_data_in_columns_without_header_is_reported_per_column(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", None, "name"], [1, "x", "a", None], [2, None, "b", "y"], [None], [None, "z"]]

    _, _, issues = check_sheet(tmp_path, rows)

    assert details(issues, "column_letters", "rows") == [
        ("DATA_WITHOUT_HEADER", ["B"], [2, 5]),
        ("DATA_WITHOUT_HEADER", ["D"], [3]),
        ("DATA_AFTER_EMPTY_ROW", None, [5]),
    ]


def test_repeated_header_is_reported_even_when_one_column_is_empty(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id", "name", "x", "name", "name"], [1, "a", None, None, "c"]])

    assert details(issues, "sheet", "value", "column_letters") == [("DUPLICATE_HEADER", "s", "name", ["B", "D", "E"])]
    assert issues[0].column == "name"
    assert "B, D, E" in issues[0].message


def test_headers_that_differ_in_case_are_not_repeats(tmp_path: Path) -> None:
    layout, _, issues = check_sheet(tmp_path, [["system_id", "name", "Name", "NAME"], [1, "a", "b", "c"]])

    assert not issues
    assert [column.header for column in layout.columns.values()] == ["system_id", "name", "Name", "NAME"]


def test_whitespace_around_headers_is_removed(tmp_path: Path) -> None:
    rows: list[list[Any]] = [[" system_id ", "\tsite_id", "name\u00a0", "other\n"], [1, 10, " a ", "b"]]

    layout, identities, issues = check_sheet(tmp_path, rows)

    assert not issues
    assert [column.header for column in layout.columns.values()] == ["system_id", "site_id", "name", "other"]
    assert identities == IdentityValues(system_ids={1}, public_ids={10})
    assert layout.rows[0].values == [1, 10, " a ", "b"]


def test_headers_that_are_equal_after_trimming_are_repeats(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id", "name", "name ", " name"], [1, "a", None, "c"]])

    assert details(issues, "value", "column_letters") == [("DUPLICATE_HEADER", "name", ["B", "C", "D"])]


@pytest.mark.parametrize("name", ["name", "_", "_x", "x_1", "A9", "höjd", "Ålder_2", "ñ", "名前"])
def test_valid_column_names(name: str) -> None:
    assert is_valid_column_name(name)


@pytest.mark.parametrize("name", ["", "dataset name", "name (m)", "a-b", "1a", "5", "1.5", "${HOME}", "@value: x", "a.b", "a²", "x١"])
def test_invalid_column_names(name: str) -> None:
    assert not is_valid_column_name(name)


def test_column_with_an_invalid_name_is_ignored_with_a_warning(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", " bad name ", 5, "name"], [1, "x", None, "a"], [2, None, None, "b"], [3, "y", 7, "c"]]

    layout, _, issues = check_sheet(tmp_path, rows)

    assert [column.header for column in layout.columns.values()] == ["system_id", "name"]
    assert details(issues, "sheet", "value", "column_letters") == [
        ("COLUMN_IGNORED", "s", "bad name", ["B"]),
        ("COLUMN_IGNORED", "s", "5", ["C"]),
    ]
    assert [(issue.severity, issue.column) for issue in issues] == [("warning", "bad name"), ("warning", "5")]
    for part in ("'s'", "column B", "'bad name'", "2 non-blank cells"):
        assert part in issues[0].message
    assert "1 non-blank cell" in issues[1].message


def test_ignored_columns_have_no_duplicate_formula_or_value_checks(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "a b", "a b", "c d"], [1, "=1+0", "x", "=1+0"]]

    _, _, issues = check_sheet(tmp_path, rows)

    assert [issue.code for issue in issues] == ["COLUMN_IGNORED"] * 3


def test_configured_ignored_columns_skip_duplicate_and_formula_checks(tmp_path: Path) -> None:
    sheets = read_workbook(write_workbook(tmp_path, {"s": [["system_id", "review_note", "review_note"], [1, "=1+0", "text"]]}))
    assert isinstance(sheets, list)

    layout, issues = check_layout(sheets[0], NAMES, {"review_note"})

    assert [column.header for column in layout.columns.values()] == ["system_id"]
    assert [issue.code for issue in issues] == ["COLUMN_IGNORED", "COLUMN_IGNORED"]
    assert all("options file" in issue.message for issue in issues)


def test_row_with_data_only_in_an_ignored_column_is_empty(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "a note"], [1, "x"], [None, "only here"], [None, "=1+0"]]

    layout, _, issues = check_sheet(tmp_path, rows)

    assert [row.number for row in layout.rows] == [2]
    assert [issue.code for issue in issues] == ["COLUMN_IGNORED"]


def test_data_after_a_row_that_only_holds_ignored_data_is_extra(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id", "a note"], [1, None], [None, "x"], [2, None]])

    assert details(issues, "rows") == [("COLUMN_IGNORED", None), ("DATA_AFTER_EMPTY_ROW", [4])]


def test_header_row_with_only_invalid_names_is_not_missing(tmp_path: Path) -> None:
    layout, _, issues = check_sheet(tmp_path, [["a b", "c d"], [1, 2]])

    assert [issue.code for issue in issues] == ["COLUMN_IGNORED", "COLUMN_IGNORED"]
    assert not layout.columns
    assert not layout.rows


def test_unsaved_formulas_are_reported_per_column(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "name", "other"], [1, "=A2", "=A2"], [2, "=A3", 3]]

    _, _, issues = check_sheet(tmp_path, rows)

    assert details(issues, "column_letters", "rows") == [
        ("FORMULA_WITHOUT_VALUE", ["B"], [2, 3]),
        ("FORMULA_WITHOUT_VALUE", ["C"], [2]),
    ]
    assert [issue.column for issue in issues] == ["name", "other"]


def test_formula_with_a_saved_result_is_checked_as_its_result(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["system_id"], [1], ["=A2"]]})
    save_formula_result(path, "s", "A3", 1)

    layout, issues = layout_of(path)
    _, identity_issues = check_identities(layout)

    assert not issues
    assert details(identity_issues, "value", "rows") == [("SYSTEM_ID_DUPLICATE", 1, [2, 3])]


def test_unsaved_formula_cell_has_no_other_value_check(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "site_id"], ["=1+0", "=1+0"], [2, "x"]]

    _, identities, issues = check_sheet(tmp_path, rows)

    assert details(issues, "rows") == [
        ("FORMULA_WITHOUT_VALUE", [2]),
        ("FORMULA_WITHOUT_VALUE", [2]),
        ("ID_VALUE_NOT_INTEGER", [3]),
    ]
    assert identities.system_ids == {2}


def test_header_formula_without_saved_result_is_reported(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id", '="name"'], [1, "a"]])

    assert details(issues, "column_letters", "rows") == [("FORMULA_WITHOUT_VALUE", ["B"], [1])]


# Identity values


def test_missing_system_id_column_blocks_with_all_rows(tmp_path: Path) -> None:
    _, identities, issues = check_sheet(tmp_path, [["name"], ["a"], ["b"]])

    assert details(issues, "sheet", "rows") == [("SYSTEM_ID_COLUMN_MISSING", "s", [2, 3])]
    assert issues[0].severity == "error"
    assert "no 'system_id' column" in issues[0].message
    assert identities.system_ids == set()


def test_ignored_system_id_header_leaves_the_column_missing(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system id", "name"], [1, "a"]])

    assert [issue.code for issue in issues] == ["COLUMN_IGNORED", "SYSTEM_ID_COLUMN_MISSING"]


@pytest.mark.parametrize("rows", [[["name"]], [["system id"]]])
def test_sheet_without_rows_needs_no_system_id_column(tmp_path: Path, rows: list[list[Any]]) -> None:
    _, _, issues = check_sheet(tmp_path, rows)

    assert not [issue for issue in issues if issue.severity == "error"]


def test_blank_system_id_values_are_warnings(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id", "name"], [None, "a"], [1, "b"], ["   ", "c"]])

    assert details(issues, "rows") == [("SYSTEM_ID_MISSING", [2, 4])]
    assert issues[0].severity == "warning"


@pytest.mark.parametrize("value", [0, -1])
def test_non_positive_system_id_is_a_warning(tmp_path: Path, value: int) -> None:
    _, identities, issues = check_sheet(tmp_path, [["system_id"], [value]])

    assert details(issues, "rows") == [("SYSTEM_ID_INVALID", [2])]
    assert issues[0].severity == "warning"
    assert identities.system_ids == set()


@pytest.mark.parametrize("value", ["5", "x", True, datetime(2024, 1, 1), 1.5])
def test_non_integer_system_id_blocks(tmp_path: Path, value: Any) -> None:
    _, identities, issues = check_sheet(tmp_path, [["system_id"], [value]])

    assert details(issues, "rows") == [("ID_VALUE_NOT_INTEGER", [2])]
    assert (issues[0].severity, issues[0].column) == ("error", "system_id")
    assert identities.system_ids == set()


def test_system_id_column_can_have_non_integer_and_non_positive_values(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id"], [0], [1], ["x"], [-4]])

    assert details(issues, "rows") == [("ID_VALUE_NOT_INTEGER", [4]), ("SYSTEM_ID_INVALID", [2, 5])]
    assert "row 2: 0" in issues[1].message and "row 5: -4" in issues[1].message


@pytest.mark.parametrize("column", ["system_id", "site_id"])
def test_id_values_beyond_2_to_the_53_block(tmp_path: Path, column: str) -> None:
    values: list[int] = [2**53, -(2**53), 2**53 + 1, -(2**53) - 1, 2**63]
    cell_column: str = "A" if column == "system_id" else "B"
    rows: list[list[Any]] = [["system_id"] if column == "system_id" else ["system_id", column]]
    rows += [[7] if column == "system_id" else [number, 7] for number in range(1, len(values) + 1)]
    path: Path = write_workbook(tmp_path, {"s": rows})
    for row_number, value in enumerate(values, start=2):
        save_exact_integer(path, "s", f"{cell_column}{row_number}", value)

    layout, issues = layout_of(path)
    identities, identity_issues = check_identities(layout)
    errors = [issue for issue in issues + identity_issues if issue.severity == "error"]

    assert details(errors, "rows") == [("ID_VALUE_NOT_INTEGER", [4, 5, 6])]
    assert "2^53" in errors[0].message
    assert (identities.system_ids if column == "system_id" else identities.public_ids) == (
        {2**53} if column == "system_id" else {2**53, -(2**53)}
    )


def test_decimal_without_fraction_is_an_integer_and_stays_unchanged(tmp_path: Path) -> None:
    layout, identities, issues = check_sheet(tmp_path, [["system_id", "site_id"], [2.0, 3.0]])

    assert not issues
    assert identities == IdentityValues(system_ids={2}, public_ids={3})
    assert all(isinstance(value, int) for value in identities.system_ids)
    assert layout.rows[0].values == [2.0, 3.0]


def test_repeated_system_ids_are_reported_per_value_with_all_rows(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id"], [2], [3], [2.0], [3], [2], [4]])

    assert details(issues, "value", "rows") == [("SYSTEM_ID_DUPLICATE", 2, [2, 4, 6]), ("SYSTEM_ID_DUPLICATE", 3, [3, 5])]


def test_repeated_public_ids_are_reported_and_blanks_may_repeat(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "site_id"], [1, 7], [2, None], [3, 7], [4, "  "], [5, None]]

    _, identities, issues = check_sheet(tmp_path, rows)

    assert details(issues, "sheet", "value", "rows") == [("PUBLIC_ID_DUPLICATE", "s", 7, [2, 4])]
    assert issues[0].column == "site_id"
    assert identities.public_ids == {7}


def test_public_id_values_need_not_be_positive(tmp_path: Path) -> None:
    _, identities, issues = check_sheet(tmp_path, [["system_id", "site_id"], [1, 0], [2, -5]])

    assert not issues
    assert identities.public_ids == {0, -5}


def test_non_integer_public_ids_are_reported_in_one_issue(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "site_id"], [1, "10"], [2, True], [3, 1.5], [4, 11]]

    _, identities, issues = check_sheet(tmp_path, rows)

    assert details(issues, "rows") == [("ID_VALUE_NOT_INTEGER", [2, 3, 4])]
    assert issues[0].column == "site_id"
    assert identities.public_ids == {11}


def test_non_integer_id_error_lists_each_value_and_marks_text(tmp_path: Path) -> None:
    _, _, issues = check_sheet(tmp_path, [["system_id"], ["1"], [2], [1.5], [True]])

    assert "row 2: '1' (text); row 4: 1.5; row 5: True" in issues[0].message


def test_missing_public_id_column_is_valid(tmp_path: Path) -> None:
    _, identities, issues = check_sheet(tmp_path, [["system_id"], [1]])

    assert not issues
    assert identities.public_ids == set()


def test_repeated_identity_headers_skip_their_value_checks(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "system_id", "site_id", "site_id"], [0, "x", "y", "z"]]

    _, identities, issues = check_sheet(tmp_path, rows)

    assert [issue.code for issue in issues] == ["DUPLICATE_HEADER", "DUPLICATE_HEADER"]
    assert identities == IdentityValues(system_ids=None, public_ids=None)


def test_checks_do_not_change_values(tmp_path: Path) -> None:
    rows: list[list[Any]] = [["system_id", "site_id"], ["1", " x "], [0, 2.0]]

    layout, _, _ = check_sheet(tmp_path, rows)

    assert [row.values for row in layout.rows] == [["1", " x "], [0, 2.0]]
