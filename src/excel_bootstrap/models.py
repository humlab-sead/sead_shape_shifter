"""Result types returned by the Excel bootstrap checks."""

from dataclasses import dataclass, field
from typing import Any, Literal

from src.issues import CoreIssue

ReferenceKind = Literal["direct_foreign_key", "public_id_name"]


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
    """The content of one sheet that passed all checks.

    `columns` holds the headers as written, in sheet order. `rows` holds the saved cell values, unchanged,
    in the order of `columns`. `row_numbers` holds the Excel row number of each row.
    """

    sheet_name: str
    entity_name: str
    public_id: str
    in_target_model: bool
    columns: list[str]
    rows: list[list[Any]]
    row_numbers: list[int]
    references: list[ColumnReference]


@dataclass(slots=True, kw_only=True)
class CheckResult:
    """The result of checking a workbook: either every checked sheet, or every blocking error."""

    errors: list[CoreIssue] = field(default_factory=list)
    sheets: list[CheckedSheet] = field(default_factory=list)

    @property
    def is_blocked(self) -> bool:
        """Returns true when there is at least one blocking error."""
        return bool(self.errors)


def blocking_error(code: str, message: str, *, entity: str | None = None, column: str | None = None, **metadata: Any) -> CoreIssue:
    """Creates a blocking error. Extra keyword arguments become the issue's `metadata`."""
    return CoreIssue(severity="error", code=code, message=message, entity=entity, column=column, metadata=metadata)
