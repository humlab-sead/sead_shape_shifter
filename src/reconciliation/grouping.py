"""Target-model rules for grouping reconciliation rows that share one new target row."""

from typing import Any, Mapping

from src.reconciliation.curation import _is_missing, _native_scalar
from src.target_model.models import EntitySpec, TargetModel


def grouping_foreign_key_columns(entity_spec: EntitySpec, target_model: TargetModel) -> list[str]:
    """Returns the columns that every member of a group must agree on.

    These are the parent `public_id` columns of the entity's direct foreign keys (those without
    `via`), in declared order.
    """
    columns: list[str] = []
    for foreign_key in entity_spec.foreign_keys:
        if foreign_key.via is not None:
            continue
        parent = target_model.entities.get(foreign_key.entity)
        if parent is not None and parent.public_id and parent.public_id not in columns:
            columns.append(parent.public_id)
    return columns


def foreign_key_differences(rows_by_key: Mapping[str, Mapping[str, Any]], columns: list[str]) -> list[str]:
    """Returns the columns whose values differ between the member rows, in the order given.

    A missing column and a null value are equal to each other and differ from every value.
    """
    return [column for column in columns if len({_comparable(row.get(column)) for row in rows_by_key.values()}) > 1]


def _comparable(value: Any) -> tuple[str, str] | None:
    value = _native_scalar(value)
    if _is_missing(value):
        return None
    # Integers and floats with the same value are the same reference, for example 3 and 3.0.
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return (type(value).__name__, repr(value))
