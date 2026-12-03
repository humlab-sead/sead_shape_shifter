"""Builds the entities of a new project from checked sheets. Reads and writes no files.

Each entity gets its columns first, with their types and values. Foreign keys are declared after all entities exist.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from src.excel_bootstrap.checks import LARGEST_EXACT_INTEGER, as_integer
from src.excel_bootstrap.models import CheckedSheet, ProjectEntity
from src.target_model.models import EntitySpec, ForeignKeySpec, TargetModel
from src.types.fixed_entity_types import is_missing_fixed_entity_value as is_blank

# Entities that are created, without rows, when no sheet holds them.
CREATED_ENTITIES: tuple[str, ...] = ("submission", "data_provider")

# The change request ingester creates these tables, so their values are never declared as SEAD IDs.
NO_PUBLIC_ID_SOURCE: frozenset[str] = frozenset({"submission", "data_provider", "submission_state"})

MODEL_TEXT_TYPES: frozenset[str] = frozenset({"string", "uuid", "numrange"})


@dataclass(slots=True)
class _Draft:
    """An entity before its column types, values and foreign keys are decided. `data` holds the cell values as read."""

    name: str
    spec: EntitySpec
    columns: list[str]
    data: dict[str, list[Any]]
    id_columns: set[str]
    is_created: bool


def build_project(sheets: list[CheckedSheet], target_model: TargetModel) -> list[ProjectEntity]:
    """Returns the entities of the project: one per sheet in the given order, then each missing created entity.

    The sheets must come from a workbook without blocking errors. They are not changed. Rows keep their order and
    ID values stay numerically equal.
    """
    drafts: list[_Draft] = [_sheet_draft(sheet, target_model.entities[sheet.entity_name]) for sheet in sheets]
    present: set[str] = {draft.name for draft in drafts}
    drafts += [_created_draft(name, target_model) for name in CREATED_ENTITIES if name in target_model.entities and name not in present]

    by_name: dict[str, _Draft] = {draft.name: draft for draft in drafts}
    return [_entity(draft, by_name, target_model) for draft in drafts]


def _public_id(spec: EntitySpec) -> str:
    assert spec.public_id is not None, "An entity without a public ID name has a blocking error"
    return spec.public_id


def _direct_foreign_keys(name: str, spec: EntitySpec, target_model: TargetModel) -> list[tuple[str, str]]:
    """Returns (target entity, column) for each foreign key that is not a self-reference and has no `via`."""
    found: dict[str, str] = {}
    foreign_key: ForeignKeySpec
    for foreign_key in spec.foreign_keys:
        if foreign_key.via is not None or foreign_key.entity == name:
            continue
        target: EntitySpec | None = target_model.entities.get(foreign_key.entity)
        if target is not None and target.public_id is not None:
            found[foreign_key.entity] = target.public_id
    return list(found.items())


def _add_column(draft: _Draft, column: str, row_count: int) -> None:
    if column not in draft.columns:
        draft.columns.append(column)
        draft.data[column] = [None] * row_count


def _sheet_draft(sheet: CheckedSheet, spec: EntitySpec) -> _Draft:
    """Takes the sheet's columns and adds a missing public ID column.

    When every row has a public ID, missing required columns that the database does not generate are added too.
    """
    draft = _Draft(
        name=sheet.entity_name,
        spec=spec,
        columns=list(sheet.columns),
        data={column: [row[position] for row in sheet.rows] for position, column in enumerate(sheet.columns)},
        id_columns={"system_id", sheet.public_id, *(reference.column for reference in sheet.references)},
        is_created=False,
    )

    row_count: int = len(sheet.rows)
    _add_column(draft, sheet.public_id, row_count)

    if not any(is_blank(value) for value in draft.data[sheet.public_id]):
        for column, column_spec in spec.columns.items():
            if column_spec.required and not column_spec.generated:
                _add_column(draft, column, row_count)

    return draft


def _created_draft(name: str, target_model: TargetModel) -> _Draft:
    """Creates an entity without rows from the target model."""
    spec: EntitySpec = target_model.entities[name]
    draft = _Draft(name=name, spec=spec, columns=[], data={}, id_columns={"system_id", _public_id(spec)}, is_created=True)

    model_columns: list[str] = [column for column, column_spec in spec.columns.items() if not column_spec.generated]
    foreign_key_columns: list[str] = [column for _, column in _direct_foreign_keys(name, spec, target_model)]

    for column in ["system_id", _public_id(spec), *model_columns, *foreign_key_columns]:
        _add_column(draft, column, 0)

    return draft


def _entity(draft: _Draft, drafts: dict[str, _Draft], target_model: TargetModel) -> ProjectEntity:
    entity = ProjectEntity(name=draft.name, public_id=_public_id(draft.spec), columns=draft.columns, column_types={}, data={})

    id_columns: set[str] = set(draft.id_columns)
    for target_name, column in _direct_foreign_keys(draft.name, draft.spec, target_model):
        if column in draft.columns and _declare(entity, draft, target_name, column, drafts.get(target_name)):
            id_columns.add(column)

    for column in draft.columns:
        column_spec = draft.spec.columns.get(column)
        is_text: bool = column_spec is not None and column_spec.type in MODEL_TEXT_TYPES
        column_type, values = _typed_column(column, draft.data[column], is_id=column in id_columns, is_model_text=is_text)
        entity.column_types[column] = column_type
        entity.data[column] = values

    return entity


def _declare(entity: ProjectEntity, draft: _Draft, target_name: str, column: str, target: _Draft | None) -> bool:
    """Declares the foreign key in `column`, using the first rule that matches. Returns false when nothing is declared.

    1. The target is a sheet, or both entities are created: a link to the target's `system_id`.
    2. The target is created and the source is a sheet: nothing.
    3. The target is one that never gets a `public_id` value source: nothing.
    4. Otherwise the values are SEAD IDs: a `public_id` value source.
    """
    if target is not None and (not target.is_created or draft.is_created):
        entity.foreign_keys.append({"entity": target_name, "local_keys": [column], "remote_keys": ["system_id"]})
    elif target is None and target_name not in NO_PUBLIC_ID_SOURCE:
        entity.foreign_key_value_sources[target_name] = "public_id"
    else:
        return False
    return True


def _is_integer(value: Any) -> bool:
    return as_integer(value) is not None


def _is_exact_float(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    is_whole: bool = isinstance(value, int) or value.is_integer()
    return not is_whole or abs(value) <= LARGEST_EXACT_INTEGER


# Column type, test that every non-blank value must pass, and conversion of one value. The first match applies.
VALUE_TYPES: tuple[tuple[str, Callable[[Any], bool], Callable[[Any], Any]], ...] = (
    ("bool", lambda value: isinstance(value, bool), bool),
    ("int", _is_integer, as_integer),
    ("float", _is_exact_float, float),
    ("date", lambda value: isinstance(value, date), lambda value: value.isoformat()[:10]),
)


def _typed_column(column: str, cells: list[Any], *, is_id: bool, is_model_text: bool) -> tuple[str, list[Any]]:
    """Chooses the type of a column and converts its values. A blank cell becomes None.

    Text is never changed: in a `string` column, text is kept as read and any other value is written as `str(value)`.
    Only a `date` column loses the time of day.
    """
    present: list[Any] = [value for value in cells if not is_blank(value)]
    column_type: str = "string"
    convert: Callable[[Any], Any] = str

    if is_id:
        column_type, convert = "int", as_integer
    elif not is_model_text:
        if not present:
            column_type = "int" if column.endswith("_id") else "string"
        else:
            for candidate, accepts, conversion in VALUE_TYPES:
                if all(accepts(value) for value in present):
                    column_type, convert = candidate, conversion
                    break

    return column_type, [None if is_blank(value) else convert(value) for value in cells]
