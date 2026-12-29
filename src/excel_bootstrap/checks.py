"""The checks on sheet layout, column names, identity values and references between sheets."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from src.excel_bootstrap.models import ColumnReference, ReferenceKind, workbook_issue
from src.excel_bootstrap.naming import NamingResult, SheetNames
from src.excel_bootstrap.reader import SheetColumn, SheetData, SheetRow
from src.issues import CoreIssue
from src.target_model.models import EntitySpec, TargetModel
from src.types.fixed_entity_types import is_missing_fixed_entity_value as is_blank

HEADER_ROW_NUMBER: int = 1

INTEGER_RANGE: range = range(-(2**63), 2**63)  # Signed 64-bit integers, the largest a project column holds.

# A decimal number holds every whole number exactly up to this size. Core loads an integer column with blank cells
# as decimal numbers, so a larger ID would be rounded.
LARGEST_EXACT_INTEGER: int = 2**53

# A repeated name means the column could refer to either of two sheets.
AMBIGUOUS: Literal["ambiguous"] = "ambiguous"


@dataclass(slots=True)
class SheetLayout:
    """The part of a sheet that the value checks read: the loaded columns and the first block of data rows.

    `columns` maps each column with a valid name to its position in the values of a row. Its headers have no
    surrounding whitespace.
    """

    names: SheetNames
    columns: dict[int, SheetColumn]
    rows: list[SheetRow]
    unsaved_formulas: set[tuple[int, int]]
    has_header_row: bool

    def positions(self, header: str) -> list[int]:
        """Returns the positions of all columns with this header."""
        return [position for position, column in self.columns.items() if column.header == header]

    def is_repeated(self, header: str) -> bool:
        """Returns true when several columns have this header, so its values are not checked."""
        return len(self.positions(header)) > 1

    def cells(self, position: int) -> Iterator[tuple[int, Any]]:
        """Yields (Excel row number, value) for a column. Leaves out formulas without a saved result."""
        for row in self.rows:
            if (row.number, position) not in self.unsaved_formulas:
                yield row.number, row.values[position]


@dataclass(slots=True)
class IdentityValues:
    """The integer identity values of a sheet that other sheets are matched against.

    A set is None when it cannot be determined because the column header is repeated.
    `system_ids` holds positive integers only.
    """

    system_ids: set[int] | None
    public_ids: set[int] | None


def as_integer(value: Any) -> int | None:
    """Returns the value as an integer, or None if it is not one.

    Integers and decimal numbers without a fraction are integers, within the signed 64-bit range.
    Text, booleans and dates are not.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    integer: int = int(value)
    return integer if integer in INTEGER_RANGE else None


def as_id(value: Any) -> int | None:
    """Returns the value as an ID, or None if it is not an integer from -2^53 to 2^53."""
    integer: int | None = as_integer(value)
    return integer if integer is not None and abs(integer) <= LARGEST_EXACT_INTEGER else None


def is_valid_column_name(name: str) -> bool:
    """Returns true when the name starts with a letter or `_` and continues with letters, `_` or the digits 0-9."""
    return bool(name) and all(
        character.isalpha() or character == "_" or (position > 0 and character in "0123456789") for position, character in enumerate(name)
    )


def format_rows(rows: list[int]) -> str:
    """Lists every row number, without truncation."""
    return f"{'row' if len(rows) == 1 else 'rows'} {', '.join(str(row) for row in rows)}"


def sheet_issue(code: str, message: str, names: SheetNames, *, column: str | None = None, **metadata: Any) -> CoreIssue:
    """Creates a finding for one sheet."""
    return workbook_issue(code, message, entity=names.entity_name, column=column, sheet=names.sheet_name, **metadata)


def check_layout(sheet: SheetData, names: SheetNames, explicitly_ignored: set[str] | None = None) -> tuple[SheetLayout, list[CoreIssue]]:
    """Trims headers, ignores columns with invalid names, and checks the header row, columns, empty rows and formulas.

    Explicitly ignored columns are treated like columns with invalid names: they are not checked, and their cells
    do not make a row non-empty.
    """
    has_header_row: bool = any(
        column.header is not None or (HEADER_ROW_NUMBER, position) in sheet.unsaved_formulas
        for position, column in enumerate(sheet.columns)
    )
    columns, ignored, configured = _select_columns(sheet, explicitly_ignored or set())
    block, extra_rows = _split_at_first_empty_row(sheet, ignored)
    layout = SheetLayout(names=names, columns=columns, rows=block, unsaved_formulas=sheet.unsaved_formulas, has_header_row=has_header_row)

    issues: list[CoreIssue] = []
    if not has_header_row:
        issues.append(sheet_issue("HEADER_ROW_MISSING", f"Sheet '{names.sheet_name}' has no headers in row 1.", names))
    issues.extend(_report_ignored_columns(sheet, names, ignored, configured))
    issues.extend(_check_repeated_headers(layout))
    issues.extend(_check_columns_without_header(sheet, names))
    if extra_rows:
        issues.append(
            sheet_issue(
                "DATA_AFTER_EMPTY_ROW",
                f"Sheet '{names.sheet_name}' has data after an empty row in {format_rows(extra_rows)}. "
                "A sheet holds one block of data; these rows are not checked further.",
                names,
                rows=extra_rows,
            )
        )
    issues.extend(_check_formulas(sheet, layout, ignored))

    return layout, issues


def _select_columns(sheet: SheetData, explicitly_ignored: set[str]) -> tuple[dict[int, SheetColumn], dict[int, SheetColumn], set[int]]:
    """Returns the loaded columns, ignored columns and configured ignores by position, with trimmed headers."""
    columns: dict[int, SheetColumn] = {}
    ignored: dict[int, SheetColumn] = {}
    configured: set[int] = set()

    for position, column in enumerate(sheet.columns):
        if column.header is None:
            continue
        header: str = column.header.strip()
        if header in explicitly_ignored:
            ignored[position] = SheetColumn(letter=column.letter, header=header)
            configured.add(position)
        elif is_valid_column_name(header):
            columns[position] = SheetColumn(letter=column.letter, header=header)
        else:
            ignored[position] = SheetColumn(letter=column.letter, header=header)

    return columns, ignored, configured


def _report_ignored_columns(sheet: SheetData, names: SheetNames, ignored: dict[int, SheetColumn], configured: set[int]) -> list[CoreIssue]:
    issues: list[CoreIssue] = []

    for position, column in ignored.items():
        count: int = sum(1 for row in sheet.rows if _has_data(sheet, row, position))
        if position in configured:
            message: str = (
                f"Sheet '{names.sheet_name}' column {column.letter} ('{column.header}') is ignored by the options file, "
                f"with {count} non-blank {'cell' if count == 1 else 'cells'}."
            )
        else:
            message = (
                f"Sheet '{names.sheet_name}' column {column.letter} ('{column.header}') is ignored, with {count} non-blank "
                f"{'cell' if count == 1 else 'cells'}. A column name starts with a letter or '_' and continues with letters, "
                "'_' or the digits 0-9."
            )
        issues.append(
            sheet_issue("COLUMN_IGNORED", message, names, column=column.header, value=column.header, column_letters=[column.letter])
        )

    return issues


def _has_data(sheet: SheetData, row: SheetRow, position: int) -> bool:
    """A cell with a formula is never blank."""
    return (row.number, position) in sheet.unsaved_formulas or not is_blank(row.values[position])


def _split_at_first_empty_row(sheet: SheetData, ignored: dict[int, SheetColumn]) -> tuple[list[SheetRow], list[int]]:
    """Returns the rows before the first empty row, and the numbers of later rows that hold data."""
    block: list[SheetRow] = []
    extra_rows: list[int] = []
    found_empty_row: bool = False

    for row in sheet.rows:
        if not any(_has_data(sheet, row, position) for position in range(len(row.values)) if position not in ignored):
            found_empty_row = True
        elif found_empty_row:
            extra_rows.append(row.number)
        else:
            block.append(row)

    return block, extra_rows


def _check_repeated_headers(layout: SheetLayout) -> list[CoreIssue]:
    letters: dict[str, list[str]] = {}
    for column in layout.columns.values():
        letters.setdefault(str(column.header), []).append(column.letter)

    return [
        sheet_issue(
            "DUPLICATE_HEADER",
            f"Sheet '{layout.names.sheet_name}' has the header '{header}' in columns {', '.join(found)}.",
            layout.names,
            column=header,
            value=header,
            column_letters=found,
        )
        for header, found in letters.items()
        if len(found) > 1
    ]


def _check_columns_without_header(sheet: SheetData, names: SheetNames) -> list[CoreIssue]:
    """Reports each column without a header that holds data anywhere in the sheet."""
    issues: list[CoreIssue] = []

    for position, column in enumerate(sheet.columns):
        if column.header is not None or (HEADER_ROW_NUMBER, position) in sheet.unsaved_formulas:
            continue
        rows: list[int] = [row.number for row in sheet.rows if _has_data(sheet, row, position)]
        if rows:
            issues.append(
                sheet_issue(
                    "DATA_WITHOUT_HEADER",
                    f"Sheet '{names.sheet_name}' has data in column {column.letter}, which has no header, in {format_rows(rows)}.",
                    names,
                    column_letters=[column.letter],
                    rows=rows,
                )
            )

    return issues


def _check_formulas(sheet: SheetData, layout: SheetLayout, ignored: dict[int, SheetColumn]) -> list[CoreIssue]:
    """Reports formulas without a saved result in the header row and the first block of data."""
    checked_rows: list[int] = [HEADER_ROW_NUMBER] + [row.number for row in layout.rows]
    issues: list[CoreIssue] = []

    for position, sheet_column in enumerate(sheet.columns):
        if position in ignored:
            continue
        column: SheetColumn = layout.columns.get(position, sheet_column)  # The loaded column has the trimmed header.
        rows: list[int] = [row for row in checked_rows if (row, position) in sheet.unsaved_formulas]
        if rows:
            label: str = f"column {column.letter}" + (f" ('{column.header}')" if column.header is not None else "")
            issues.append(
                sheet_issue(
                    "FORMULA_WITHOUT_VALUE",
                    f"Sheet '{layout.names.sheet_name}' {label} has formulas without a saved result in {format_rows(rows)}. "
                    "Open the workbook in a spreadsheet program, recalculate it and save it.",
                    layout.names,
                    column=column.header,
                    column_letters=[column.letter],
                    rows=rows,
                )
            )

    return issues


def check_identities(layout: SheetLayout) -> tuple[IdentityValues, list[CoreIssue]]:
    """Checks the `system_id` and public ID values of a sheet.

    A sheet without a header row has no values to check.
    """
    if not layout.has_header_row:
        return IdentityValues(system_ids=set(), public_ids=set()), []

    system_ids, issues = _check_system_ids(layout)
    public_ids, public_id_issues = _check_public_ids(layout)

    return IdentityValues(system_ids=system_ids, public_ids=public_ids), issues + public_id_issues


def read_integers(layout: SheetLayout, position: int) -> tuple[list[tuple[int, int]], list[tuple[int, Any]]]:
    """Returns (row number, integer) for each integer cell, and (row number, value) for each other non-blank cell."""
    integers: list[tuple[int, int]] = []
    invalid: list[tuple[int, Any]] = []

    for row, value in layout.cells(position):
        if is_blank(value):
            continue
        integer: int | None = as_id(value)
        if integer is None:
            invalid.append((row, value))
        else:
            integers.append((row, integer))

    return integers, invalid


def _list_values(cells: list[tuple[int, Any]]) -> str:
    """Lists each row number with its value. Marks text, which can look like a number in the sheet."""
    return "; ".join(f"row {row}: {value!r}{' (text)' if isinstance(value, str) else ''}" for row, value in cells)


def not_integer_error(layout: SheetLayout, column: str, invalid: list[tuple[int, Any]]) -> CoreIssue:
    """Creates the error for ID values that are not integers, from (row number, value) pairs."""
    return sheet_issue(
        "ID_VALUE_NOT_INTEGER",
        f"Sheet '{layout.names.sheet_name}' column '{column}' has values that are not integers from -2^53 to 2^53 "
        f"({_list_values(invalid)}).",
        layout.names,
        column=column,
        rows=[row for row, _ in invalid],
    )


def _check_repeated_values(layout: SheetLayout, column: str, code: str, integers: list[tuple[int, int]]) -> list[CoreIssue]:
    rows_by_value: dict[int, list[int]] = {}
    for row, value in integers:
        rows_by_value.setdefault(value, []).append(row)

    return [
        sheet_issue(
            code,
            f"Sheet '{layout.names.sheet_name}' column '{column}' repeats the value {value} in {format_rows(rows)}.",
            layout.names,
            column=column,
            value=value,
            rows=rows,
        )
        for value, rows in rows_by_value.items()
        if len(rows) > 1
    ]


def _check_system_ids(layout: SheetLayout) -> tuple[set[int] | None, list[CoreIssue]]:
    sheet_name: str = layout.names.sheet_name
    if layout.is_repeated("system_id"):
        return None, []

    positions: list[int] = layout.positions("system_id")
    if not positions:
        rows: list[int] = [row.number for row in layout.rows]
        if not rows:
            return set(), []
        message: str = f"Sheet '{sheet_name}' has no 'system_id' column, so no row has a system_id: {format_rows(rows)}."
        return set(), [sheet_issue("SYSTEM_ID_COLUMN_MISSING", message, layout.names, column="system_id", rows=rows)]

    integers: list[tuple[int, int]] = []
    missing_rows: list[int] = []
    not_integers: list[tuple[int, Any]] = []
    non_positive: list[tuple[int, Any]] = []

    for row, value in layout.cells(positions[0]):
        if is_blank(value):
            missing_rows.append(row)
            continue
        integer: int | None = as_id(value)
        if integer is None:
            not_integers.append((row, value))
            continue
        integers.append((row, integer))
        if integer <= 0:
            non_positive.append((row, value))

    issues: list[CoreIssue] = []
    if missing_rows:
        message = f"Sheet '{sheet_name}' has no system_id in {format_rows(missing_rows)}."
        issues.append(sheet_issue("SYSTEM_ID_MISSING", message, layout.names, column="system_id", rows=missing_rows))
    if not_integers:
        issues.append(not_integer_error(layout, "system_id", not_integers))
    if non_positive:
        message = f"Sheet '{sheet_name}' has system_id values that are not positive ({_list_values(non_positive)})."
        issues.append(sheet_issue("SYSTEM_ID_INVALID", message, layout.names, column="system_id", rows=[row for row, _ in non_positive]))
    issues.extend(_check_repeated_values(layout, "system_id", "SYSTEM_ID_DUPLICATE", integers))

    return {value for _, value in integers if value > 0}, issues


def _check_public_ids(layout: SheetLayout) -> tuple[set[int] | None, list[CoreIssue]]:
    public_id: str | None = layout.names.public_id
    if public_id is None:
        return set(), []
    if layout.is_repeated(public_id):
        return None, []

    positions: list[int] = layout.positions(public_id)
    if not positions:
        return set(), []

    integers, invalid = read_integers(layout, positions[0])
    issues: list[CoreIssue] = [not_integer_error(layout, public_id, invalid)] if invalid else []
    issues.extend(_check_repeated_values(layout, public_id, "PUBLIC_ID_DUPLICATE", integers))

    return {value for _, value in integers}, issues


@dataclass(slots=True)
class _ReferenceTarget:
    """What a column refers to. `sheet_position` is None when the entity is not in the workbook."""

    entity_name: str
    kind: ReferenceKind
    sheet_position: int | None


def check_references(
    position: int,
    layouts: list[SheetLayout],
    identities: list[IdentityValues],
    naming: NamingResult,
    target_model: TargetModel,
) -> tuple[list[ColumnReference], list[CoreIssue]]:
    """Finds the reference columns of the sheet at `position` and checks their values.

    Every referenced column must hold integers or blanks. When the referenced entity is a sheet in the workbook,
    each value must also equal a `system_id` in that sheet. Needs the identity values of all sheets.
    Entities that are not in the workbook are not looked up. A column that could refer to either of two sheets
    is only checked to hold integers, and is not returned as a reference.
    """
    layout: SheetLayout = layouts[position]
    references: list[ColumnReference] = []
    issues: list[CoreIssue] = []

    for column_position, column in layout.columns.items():
        header: str = str(column.header)
        if header in ("system_id", layout.names.public_id) or layout.is_repeated(header):
            continue

        target = _find_reference_target(header, layout.names, naming, target_model)
        if target is None:
            continue

        integers, invalid = read_integers(layout, column_position)
        if invalid:
            issues.append(not_integer_error(layout, header, invalid))
        if target == AMBIGUOUS:
            continue

        in_workbook: bool = target.sheet_position is not None
        references.append(ColumnReference(column=header, referenced_entity=target.entity_name, in_workbook=in_workbook, kind=target.kind))

        if target.sheet_position is not None:
            referenced: str = layouts[target.sheet_position].names.sheet_name
            issues.extend(_check_matches(layout, header, integers, referenced, identities[target.sheet_position]))

    return references, issues


def _find_reference_target(
    column: str, names: SheetNames, naming: NamingResult, target_model: TargetModel
) -> _ReferenceTarget | Literal["ambiguous"] | None:
    """Returns what a column refers to, using the first rule that matches.

    1. The column is the public ID name of a direct foreign key target of the sheet's entity.
    2. The column is another entity's public ID name. A sheet in the workbook is chosen before a target model entity.

    Returns None if no rule matches, or `AMBIGUOUS` if a repeated name means the column could refer to either of two sheets.
    """
    for foreign_key in target_model.entities[names.entity_name].foreign_keys:
        if foreign_key.via is not None or foreign_key.entity == names.entity_name:
            continue
        spec: EntitySpec | None = target_model.entities.get(foreign_key.entity)
        if spec is None or spec.public_id != column:
            continue
        if foreign_key.entity in naming.repeated_entity_names:
            return AMBIGUOUS
        found: int | None = next((i for i, sheet in enumerate(naming.sheets) if sheet.entity_name == foreign_key.entity), None)
        return _ReferenceTarget(foreign_key.entity, "direct_foreign_key", found)

    if column in naming.repeated_public_ids:
        return AMBIGUOUS

    for sheet_position, sheet in enumerate(naming.sheets):
        if sheet.public_id == column and sheet.entity_name != names.entity_name:
            return _ReferenceTarget(sheet.entity_name, "public_id_name", sheet_position)

    for entity_name, spec in target_model.entities.items():
        if spec.public_id == column and entity_name != names.entity_name:
            return _ReferenceTarget(entity_name, "public_id_name", None)

    return None


def _check_matches(
    layout: SheetLayout, column: str, integers: list[tuple[int, int]], referenced_sheet: str, referenced: IdentityValues
) -> list[CoreIssue]:
    """Reports each value that is not a `system_id` in the referenced sheet, with all its rows."""
    if referenced.system_ids is None:
        return []

    rows_by_value: dict[int, list[int]] = {}
    for row, value in integers:
        if value not in referenced.system_ids:
            rows_by_value.setdefault(value, []).append(row)

    issues: list[CoreIssue] = []
    for value, rows in rows_by_value.items():
        matches_public_id: bool | None = None if referenced.public_ids is None else value in referenced.public_ids
        note: str = {
            True: "The value is a public ID in that sheet, but a reference must use the system_id.",
            False: "The value is not a public ID in that sheet.",
            None: "Whether the value is a public ID in that sheet could not be checked.",
        }[matches_public_id]
        issues.append(
            sheet_issue(
                "REFERENCE_UNMATCHED",
                f"Sheet '{layout.names.sheet_name}' column '{column}' has the value {value}, which is not a system_id "
                f"in sheet '{referenced_sheet}', in {format_rows(rows)}. {note}",
                layout.names,
                column=column,
                value=value,
                rows=rows,
                referenced_sheet=referenced_sheet,
                matches_public_id=matches_public_id,
            )
        )

    return issues
