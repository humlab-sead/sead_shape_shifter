"""Types returned by the Excel bootstrap checks, and the severity of each finding."""

from dataclasses import dataclass, field
from typing import Any, Literal

from src.issues import CoreIssue

ReferenceKind = Literal["direct_foreign_key", "public_id_name"]
Severity = Literal["error", "warning"]

# A finding is an error only when no loadable project can be created, or data would be lost or IDs invented without notice.
ISSUE_SEVERITIES: dict[str, Severity] = {
    "WORKBOOK_UNREADABLE": "error",
    "OPTIONS_INVALID": "error",
    "OPTIONS_UNKNOWN_SHEET": "error",
    "OPTIONS_UNKNOWN_COLUMN": "error",
    "OPTIONS_PROTECTED_COLUMN": "error",
    "OPTIONS_REQUIRED_COLUMN": "error",
    "OPTIONS_WILDCARD_SHEET": "error",
    "DUPLICATE_HEADER": "error",
    "DUPLICATE_ENTITY_NAME": "error",
    "DUPLICATE_PUBLIC_ID_NAME": "error",
    "PUBLIC_ID_NAME_MISSING": "error",
    "PUBLIC_ID_NAME_INVALID": "error",
    "ID_VALUE_NOT_INTEGER": "error",
    "SYSTEM_ID_COLUMN_MISSING": "error",
    "HEADER_ROW_MISSING": "error",
    "DATA_AFTER_EMPTY_ROW": "error",
    "DATA_WITHOUT_HEADER": "error",
    "FORMULA_WITHOUT_VALUE": "error",
    "SYSTEM_ID_MISSING": "warning",
    "SYSTEM_ID_INVALID": "warning",
    "SYSTEM_ID_DUPLICATE": "warning",
    "PUBLIC_ID_DUPLICATE": "warning",
    "REFERENCE_UNMATCHED": "warning",
    "ENTITY_SKIPPED": "warning",
    "COLUMN_IGNORED": "warning",
}


@dataclass(slots=True, kw_only=True)
class ColumnReference:
    """A column whose values refer to rows of an entity.

    When `in_workbook` is true, the values are `system_id` values of that entity's sheet.
    Otherwise they were only checked to be integers.
    """

    column: str
    referenced_entity: str
    in_workbook: bool
    kind: ReferenceKind


@dataclass(slots=True, kw_only=True)
class CheckedSheet:
    """The content of one loaded sheet in a workbook without blocking errors.

    `columns` holds the headers without surrounding whitespace, in sheet order. Ignored columns are left out.
    `rows` holds the saved cell values, unchanged, in the order of `columns`. `row_numbers` holds the Excel
    row number of each row.
    """

    sheet_name: str
    entity_name: str
    public_id: str
    columns: list[str]
    rows: list[list[Any]]
    row_numbers: list[int]
    references: list[ColumnReference]


@dataclass(slots=True, kw_only=True)
class ProjectEntity:
    """A `fixed` entity of the project to be written.

    `columns` is the final column order. `column_types` and `data` have one entry per column, and `data` holds the
    values converted to that type, with None for a blank cell.
    """

    name: str
    public_id: str
    columns: list[str]
    column_types: dict[str, str]
    data: dict[str, list[Any]]
    foreign_keys: list[dict[str, Any]] = field(default_factory=list)
    foreign_key_value_sources: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True, kw_only=True)
class ProjectSettings:
    """The project metadata that the caller supplies."""

    name: str
    data_provider_code: str
    provider_schema: str


@dataclass(slots=True, kw_only=True)
class CheckResult:
    """The result of checking a workbook.

    `errors` holds the blocking errors and `warnings` the other findings, both in workbook order. `sheets` holds
    every loaded sheet, and is empty when there is a blocking error.
    """

    errors: list[CoreIssue] = field(default_factory=list)
    warnings: list[CoreIssue] = field(default_factory=list)
    sheets: list[CheckedSheet] = field(default_factory=list)

    @property
    def is_blocked(self) -> bool:
        """Returns true when there is at least one blocking error."""
        return bool(self.errors)


def workbook_issue(code: str, message: str, *, entity: str | None = None, column: str | None = None, **metadata: Any) -> CoreIssue:
    """Creates a finding with the severity of its code. Extra keyword arguments become the issue's `metadata`."""
    return CoreIssue(severity=ISSUE_SEVERITIES[code], code=code, message=message, entity=entity, column=column, metadata=metadata)


def blocking_error(code: str, message: str) -> CoreIssue:
    """Creates the error for input that cannot be read. The severity comes from the code, as for every finding."""
    return workbook_issue(code, message)
