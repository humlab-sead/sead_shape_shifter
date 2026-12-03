"""Reads the sheets of a workbook without changing values.

pandas is not used because it renames repeated headers, for example `name` to `name.1`.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from src.excel_bootstrap.models import blocking_error
from src.issues import CoreIssue
from src.types.fixed_entity_types import is_missing_fixed_entity_value as is_blank


@dataclass(slots=True)
class SheetColumn:
    """A column position. `header` is the header cell as text, or None when that cell is blank."""

    letter: str
    header: str | None


@dataclass(slots=True)
class SheetRow:
    """A data row with its Excel row number and one saved value per column."""

    number: int
    values: list[Any]


@dataclass(slots=True)
class SheetData:
    """The content of one worksheet.

    Row 1 is the header row and `rows` starts at row 2. Trailing empty rows, and trailing empty columns without
    a header, are left out. `unsaved_formulas` holds (Excel row number, column index) for each formula cell
    that has no saved result.
    """

    name: str
    columns: list[SheetColumn]
    rows: list[SheetRow]
    unsaved_formulas: set[tuple[int, int]]


def read_workbook(workbook_path: Path) -> list[SheetData] | CoreIssue:
    """Reads every worksheet, in workbook order. Does not write to the file.

    Returns a `WORKBOOK_UNREADABLE` issue if the file is missing or is not a valid workbook.
    """
    try:
        # One load shows which cells hold formulas; the other gives the values saved in the file.
        formulas: Workbook = openpyxl.load_workbook(workbook_path, data_only=False)
        values: Workbook = openpyxl.load_workbook(workbook_path, data_only=True)
    except Exception as ex:  # pylint: disable=broad-exception-caught  # openpyxl raises many types for a damaged file
        return blocking_error("WORKBOOK_UNREADABLE", f"Cannot read the workbook '{workbook_path}': {type(ex).__name__}: {ex}")

    return [_read_sheet(worksheet, values[worksheet.title]) for worksheet in formulas.worksheets]


def _read_sheet(formula_sheet: Worksheet, value_sheet: Worksheet) -> SheetData:
    grid: list[list[Any]] = []
    unsaved_formulas: set[tuple[int, int]] = set()
    row_count: int = 0
    column_count: int = 0

    for row_number, cells in enumerate(formula_sheet.iter_rows(min_row=1, min_col=1), start=1):
        row_values: list[Any] = []
        for column_index, cell in enumerate(cells):
            value_cell = value_sheet.cell(row=row_number, column=column_index + 1)
            value: Any = value_cell.value
            # openpyxl reads a saved empty text result as no value, but keeps the cell's "str" type.
            is_unsaved_formula: bool = cell.data_type == "f" and value is None and value_cell.data_type != "str"
            if is_unsaved_formula:
                unsaved_formulas.add((row_number, column_index))
            if is_unsaved_formula or not is_blank(value):
                row_count = row_number
                column_count = max(column_count, column_index + 1)
            row_values.append(value)
        grid.append(row_values)

    if row_count == 0:
        return SheetData(name=formula_sheet.title, columns=[], rows=[], unsaved_formulas=set())

    columns: list[SheetColumn] = [
        SheetColumn(letter=get_column_letter(index + 1), header=None if is_blank(header) else str(header))
        for index, header in enumerate(grid[0][:column_count])
    ]
    rows: list[SheetRow] = [SheetRow(number=number, values=grid[number - 1][:column_count]) for number in range(2, row_count + 1)]

    return SheetData(name=formula_sheet.title, columns=columns, rows=rows, unsaved_formulas=unsaved_formulas)
