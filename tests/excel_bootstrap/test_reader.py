"""Tests for reading workbook sheets without changing values."""

from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.styles import Font
from openpyxl.worksheet.formula import ArrayFormula

from src.excel_bootstrap.reader import SheetData, read_workbook
from src.issues import CoreIssue
from tests.excel_bootstrap.workbook_builder import save_formula_result, write_workbook


def read_sheets(path: Path) -> list[SheetData]:
    sheets = read_workbook(path)
    assert isinstance(sheets, list)
    return sheets


def test_headers_are_returned_in_order_with_column_letters(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"b": [["z", "a", None, "m"], [1, 2, 3, 4]], "a": [["x"]]})

    first, second = read_sheets(path)

    assert (first.name, second.name) == ("b", "a")
    assert [(column.letter, column.header) for column in first.columns] == [("A", "z"), ("B", "a"), ("C", None), ("D", "m")]


def test_values_and_types_are_unchanged(tmp_path: Path) -> None:
    values = [5, 1.5, " text ", "", datetime(2024, 12, 19, 10, 30), True, "007"]
    path: Path = write_workbook(tmp_path, {"s": [list("abcdefg"), values]})

    (sheet,) = read_sheets(path)

    (row,) = sheet.rows
    assert row.number == 2
    assert row.values[:3] == values[:3]
    # openpyxl writes empty text without content and reads it back as no value.
    assert row.values[3] is None
    assert row.values[4:] == values[4:]
    assert [type(value) for value in row.values[4:]] == [datetime, bool, str]


def test_repeated_headers_are_kept_as_written(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["name", "name", " name"], [1, 2, 3]]})

    (sheet,) = read_sheets(path)

    assert [column.header for column in sheet.columns] == ["name", "name", " name"]


def test_non_text_header_is_read_as_text_and_whitespace_header_is_no_header(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [[12, "  ", "c"], [1, 2, 3]]})

    (sheet,) = read_sheets(path)

    assert [column.header for column in sheet.columns] == ["12", None, "c"]


def test_styled_trailing_rows_and_columns_are_ignored(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a"], [1]]})
    workbook = openpyxl.load_workbook(path)
    workbook["s"]["E9"].font = Font(bold=True)
    workbook["s"]["F10"] = "   "
    workbook.save(path)

    (sheet,) = read_sheets(path)

    assert [column.letter for column in sheet.columns] == ["A"]
    assert [row.number for row in sheet.rows] == [2]


def test_empty_rows_between_data_rows_are_kept(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a"], [1], [None], [2]]})

    (sheet,) = read_sheets(path)

    assert [(row.number, row.values) for row in sheet.rows] == [(2, [1]), (3, [None]), (4, [2])]


def test_empty_sheet_has_no_columns_or_rows(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": []})

    (sheet,) = read_sheets(path)

    assert (sheet.columns, sheet.rows, sheet.unsaved_formulas) == ([], [], set())


def test_hidden_sheet_is_read(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"shown": [["a"]], "hidden": [["b"], [1]]})
    workbook = openpyxl.load_workbook(path)
    workbook["hidden"].sheet_state = "hidden"
    workbook.save(path)

    assert [sheet.name for sheet in read_sheets(path)] == ["shown", "hidden"]


def test_formula_with_saved_result_returns_the_result(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a", "b"], ["=1+1", '="x"&"y"']]})
    save_formula_result(path, "s", "A2", 2)
    save_formula_result(path, "s", "B2", "xy")

    (sheet,) = read_sheets(path)

    assert sheet.rows[0].values == [2, "xy"]
    assert sheet.unsaved_formulas == set()


def test_formula_with_saved_empty_text_result_is_a_blank_cell(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a", "b"], [1, '=IF(1=1,"","x")']]})
    save_formula_result(path, "s", "B2", "")

    (sheet,) = read_sheets(path)

    assert sheet.rows[0].values == [1, None]
    assert sheet.unsaved_formulas == set()


def test_formula_without_saved_result_is_reported_by_position(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a", "=1+1"], [1, "=A2*2"]]})

    (sheet,) = read_sheets(path)

    assert sheet.unsaved_formulas == {(1, 1), (2, 1)}


def test_array_formula_without_saved_result_is_reported(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a", "b"], [1]]})
    workbook = openpyxl.load_workbook(path)
    workbook["s"]["B2"] = ArrayFormula("B2:B2", "=A2:A2*2")
    workbook.save(path)

    (sheet,) = read_sheets(path)

    assert sheet.unsaved_formulas == {(2, 1)}


def test_row_with_only_an_unsaved_formula_is_kept(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a"], [1], ["=A2"]]})

    (sheet,) = read_sheets(path)

    assert [row.number for row in sheet.rows] == [2, 3]


def test_missing_file_is_unreadable(tmp_path: Path) -> None:
    issue = read_workbook(tmp_path / "missing.xlsx")

    assert isinstance(issue, CoreIssue)
    assert (issue.severity, issue.code) == ("error", "WORKBOOK_UNREADABLE")


def test_invalid_file_is_unreadable(tmp_path: Path) -> None:
    path: Path = tmp_path / "broken.xlsx"
    path.write_text("not a workbook", encoding="utf-8")

    issue = read_workbook(path)

    assert isinstance(issue, CoreIssue)
    assert issue.code == "WORKBOOK_UNREADABLE"
    assert str(path) in issue.message


def test_reading_does_not_change_the_file(tmp_path: Path) -> None:
    path: Path = write_workbook(tmp_path, {"s": [["a"], ["=1+1"]]})
    before: bytes = path.read_bytes()

    read_sheets(path)

    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]
