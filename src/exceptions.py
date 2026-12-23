"""Core exception types for Shape Shifter domain/runtime errors.

These exceptions live in `src/` so core logic can raise typed errors
without depending on backend API/domain exception classes.
"""

from typing import Any


class ShapeShifterCoreError(Exception):
    """Base class for core-layer runtime/validation errors."""


class FunctionalDependencyError(ValueError, ShapeShifterCoreError):
    """Raised when functional dependency validation fails."""

    def __init__(
        self,
        message: str,
        *,
        entity_name: str | None = None,
        determinant_columns: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.entity_name = entity_name
        self.determinant_columns = determinant_columns or []
        self.details = details or {}


class MissingBusinessKeyError(ValueError, ShapeShifterCoreError):
    """Raised when an entity's business keys are not produced by its output.

    Carries the offending entity and the missing key names so callers can report
    a structured business-key error rather than a generic failure.
    """

    def __init__(
        self,
        message: str,
        *,
        entity_name: str | None = None,
        missing_keys: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.entity_name = entity_name
        self.missing_keys = missing_keys or []


class SQLColumnMismatchError(ValueError, ShapeShifterCoreError):
    """Raised when a SQL query omits configured query-backed columns."""

    def __init__(
        self,
        *,
        entity_name: str,
        configured_columns: list[str],
        missing_columns: list[str],
        detected_columns: list[str],
    ) -> None:
        self.entity_name = entity_name
        self.configured_columns = list(configured_columns)
        self.missing_columns = list(missing_columns)
        self.detected_columns = list(detected_columns)
        message = (
            f"SQL query result for entity '{entity_name}' is missing configured query-backed columns "
            f"{self.missing_columns}. Correct the query to return these columns, or update the entity's saved columns "
            "to match the query result."
        )
        super().__init__(message)
        self.message = message


class UnnestConfigurationError(ValueError, ShapeShifterCoreError):
    """Raised when an unnest configuration omits its output column names."""

    def __init__(self, *, missing_fields: list[str], entity_name: str | None = None) -> None:
        self.entity_name = entity_name
        self.missing_fields = list(missing_fields)
        entity_context = f" for entity '{entity_name}'" if entity_name else ""
        fields = ", ".join(self.missing_fields)
        self.message = f"Invalid unnest configuration{entity_context}: missing required field(s): {fields}"
        super().__init__(self.message)
