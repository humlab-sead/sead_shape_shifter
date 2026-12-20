"""Checks the SEAD target models against the SEAD schema reference ``docs/sead/columns.csv``."""

import csv
from pathlib import Path

import pytest
import yaml

from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import TargetModel

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
COLUMNS_CSV: Path = REPO_ROOT / "docs" / "sead" / "columns.csv"
MODEL_FILES: list[str] = ["sead_standard_model.yml", "sead_taxa_tree_model.yml"]

# These entities declare a foreign key to themselves, so the key column is the table's own primary key.
SELF_REFERENCING_ENTITIES: frozenset[str] = frozenset({"value_class", "dataset"})

# The taxa model has no location entity, and the ingester never writes a contact row.
COLUMNS_LEFT_OUT: frozenset[tuple[str, str, str]] = frozenset({("sead_taxa_tree_model.yml", "contact", "location_id")})


@pytest.fixture(scope="module", name="sead_columns")
def fixture_sead_columns() -> dict[tuple[str, str], dict[str, str]]:
    """Return the schema reference rows of schema ``public``, keyed by (table, column)."""
    with COLUMNS_CSV.open(encoding="utf-8", newline="") as stream:
        return {(row["table_name"], row["column_name"]): row for row in csv.DictReader(stream) if row["table_schema"] == "public"}


def load_model(file_name: str) -> TargetModel:
    path: Path = REPO_ROOT / "resources" / "target_models" / file_name
    return TargetModel.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("file_name", MODEL_FILES)
def test_tracked_entities_declare_a_not_null_uuid_column(file_name: str, sead_columns: dict) -> None:
    problems: list[str] = []
    for name, spec in load_model(file_name).entities.items():
        if resolve_effective_identity(spec).identity_tracking not in ("tracked", "reconciled") or not spec.target_table:
            continue
        column = sead_columns.get((spec.target_table, spec.public_uuid or ""))
        if column is None or column["data_type"] != "uuid" or column["is_nullable"] != "NO":
            problems.append(f"{name}: {spec.target_table}.{spec.public_uuid}")

    assert not problems, problems


@pytest.mark.parametrize("file_name", MODEL_FILES)
def test_reference_entity_columns_exist_without_a_foreign_key(file_name: str, sead_columns: dict) -> None:
    problems: list[str] = []
    for name, spec in load_model(file_name).entities.items():
        for column_name, column_spec in spec.columns.items():
            if column_spec.reference_entity is None:
                continue
            column = sead_columns.get((spec.target_table or "", column_name))
            if column is None or column["is_fk"] != "NO":
                problems.append(f"{name}: {spec.target_table}.{column_name}")

    assert not problems, problems


@pytest.mark.parametrize("file_name", MODEL_FILES)
def test_model_foreign_keys_without_a_database_constraint_declare_reference_entity(file_name: str, sead_columns: dict) -> None:
    model: TargetModel = load_model(file_name)
    problems: list[str] = []
    for name, spec in model.entities.items():
        for foreign_key in spec.foreign_keys:
            if foreign_key.entity == name and name in SELF_REFERENCING_ENTITIES:
                continue
            column_name: str = model.entities[foreign_key.entity].public_id or ""
            column = sead_columns.get((spec.target_table or "", column_name))
            if column is None or column["is_fk"] != "NO":
                continue
            column_spec = spec.columns.get(column_name)
            if column_spec is None or column_spec.reference_entity != foreign_key.entity:
                problems.append(f"{name}: {spec.target_table}.{column_name} -> {foreign_key.entity}")

    assert not problems, problems


@pytest.mark.parametrize("file_name", MODEL_FILES)
def test_entities_list_every_column_of_their_table(file_name: str, sead_columns: dict) -> None:
    """The change request ingester does not write a column that the model leaves out."""
    model: TargetModel = load_model(file_name)
    problems: list[str] = []
    for name, spec in model.entities.items():
        listed: set[str | None] = {*spec.columns, spec.public_id, spec.public_uuid}
        for table_name, column_name in sead_columns:
            if table_name != spec.target_table or column_name in listed or (file_name, name, column_name) in COLUMNS_LEFT_OUT:
                continue
            problems.append(f"{name}: {table_name}.{column_name}")

    assert not problems, problems
