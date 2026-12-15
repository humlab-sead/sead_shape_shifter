"""Target-model rules for curated values on reconciliation decisions."""

import math
from dataclasses import dataclass
from datetime import date, datetime
from numbers import Integral, Real
from typing import Any, Mapping

import pandas as pd

from src.target_model.models import EntitySpec, TargetModel


@dataclass(frozen=True)
class CurationIssue:
    """One invalid curated value or effective target row value."""

    field: str
    code: str
    message: str


def editable_columns(entity_spec: EntitySpec, target_model: TargetModel) -> dict[str, Any]:
    """Return target columns reviewers may set for a new row."""
    excluded = {"system_id", entity_spec.public_id}
    for foreign_key in entity_spec.foreign_keys:
        if foreign_key.via is not None:
            continue
        parent = target_model.entities.get(foreign_key.entity)
        if parent is not None and parent.public_id:
            excluded.add(parent.public_id)

    return {name: column for name, column in entity_spec.columns.items() if name not in excluded and not column.generated}


def effective_values(source_values: Mapping[str, Any], curated_values: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return a copy of source values with explicit curated overrides applied."""
    values = dict(source_values)
    if curated_values:
        values.update(curated_values)
    return values


def validate_curated_row(
    entity_name: str,
    entity_spec: EntitySpec,
    target_model: TargetModel,
    source_values: Mapping[str, Any],
    curated_values: Mapping[str, Any] | None,
) -> list[CurationIssue]:
    """Validate overrides and the effective eligible values for one target row."""
    columns = editable_columns(entity_spec, target_model)
    issues: list[CurationIssue] = []
    overrides = curated_values or {}

    for name, raw_value in overrides.items():
        if name not in columns:
            issues.append(CurationIssue(name, "ineligible_column", f"Column '{name}' cannot be curated for entity '{entity_name}'."))
            continue
        value = _native_scalar(raw_value)
        if not _is_scalar(value):
            issues.append(CurationIssue(name, "invalid_value", f"Curated value for column '{name}' must be a scalar."))
            continue
        type_issue = _type_issue(name, value, columns[name].type)
        if type_issue:
            issues.append(CurationIssue(name, "invalid_type", type_issue))
            continue
        allowed_values = columns[name].allowed_values
        if (
            value is not None
            and allowed_values
            and not any(type(value) is type(allowed) and value == allowed for allowed in allowed_values)
        ):
            issues.append(CurationIssue(name, "value_not_allowed", f"Value for column '{name}' is not allowed by the target model."))

    values = effective_values(source_values, overrides)
    for name, column in columns.items():
        if name not in values:
            if column.required:
                issues.append(CurationIssue(name, "missing_required_value", f"Required target column '{name}' has no value."))
            continue

        value = _native_scalar(values[name])
        if _is_missing(value):
            if not column.nullable and (column.required or column.nullable is False):
                issues.append(CurationIssue(name, "null_not_allowed", f"Target column '{name}' does not allow NULL values."))
            continue

        type_issue = _type_issue(name, value, column.type)
        if type_issue:
            issues.append(CurationIssue(name, "invalid_type", type_issue))
            continue
        if column.allowed_values and not any(type(value) is type(allowed) and value == allowed for allowed in column.allowed_values):
            issues.append(CurationIssue(name, "value_not_allowed", f"Value for column '{name}' is not allowed by the target model."))

    return issues


def complete_unique_set_values(columns: list[str], values: Mapping[str, Any]) -> tuple[tuple[str, Any], ...] | None:
    """Return a typed tuple for a complete unique set, or ``None`` when it is incomplete."""
    normalized: list[tuple[str, Any]] = []
    for column in columns:
        if column not in values:
            return None
        value = _native_scalar(values[column])
        if _is_missing(value):
            return None
        if isinstance(value, (date, datetime)):
            normalized.append((type(value).__name__, value.isoformat()))
        elif _is_scalar(value):
            normalized.append((type(value).__name__, value))
        else:
            return None
    return tuple(normalized)


def _native_scalar(value: Any) -> Any:
    """Convert common NumPy and pandas scalar wrappers to Python values."""
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    item = getattr(value, "item", None)
    if callable(item) and not isinstance(value, (str, bytes, bytearray)):
        try:
            return item()
        except (TypeError, ValueError):
            return value
    return value


def _is_scalar(value: Any) -> bool:
    if value is None or isinstance(value, (str, int, bool)):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return isinstance(missing, bool) and missing


def _type_issue(column: str, value: Any, declared_type: str | None) -> str | None:
    if declared_type is None or value is None:
        return None

    normalized_type = declared_type.lower()
    valid = True
    if normalized_type == "integer":
        valid = isinstance(value, Integral) and not isinstance(value, bool)
    elif normalized_type in {"float", "number"}:
        valid = isinstance(value, Real) and not isinstance(value, bool)
    elif normalized_type in {"string", "text"}:
        valid = isinstance(value, str)
    elif normalized_type == "boolean":
        valid = isinstance(value, bool)
    elif normalized_type == "date":
        valid = isinstance(value, date) or _is_iso_date(value)
    elif normalized_type == "datetime":
        valid = isinstance(value, datetime) or _is_iso_datetime(value)

    if valid:
        return None
    return f"Value for column '{column}' is incompatible with target model type '{declared_type}'."


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_iso_datetime(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True
