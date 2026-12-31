"""Checks the SEAD target models against the SEAD schema reference ``docs/sead/columns.csv``."""

import csv
from pathlib import Path

import pandas as pd
import pytest
import yaml

from src.model import ShapeShiftProject
from src.reconciliation.curation import validate_curated_row
from src.target_model.conformance import TargetModelConformanceValidator
from src.target_model.data_validators import NullabilityConformanceValidator
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import TargetModel

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
COLUMNS_CSV: Path = REPO_ROOT / "docs" / "sead" / "columns.csv"
MODEL_FILES: list[str] = ["sead_standard_model.yml", "sead_taxa_tree_model.yml"]

# These entities declare a foreign key to themselves, so the key column is the table's own primary key.
SELF_REFERENCING_ENTITIES: frozenset[str] = frozenset({"value_class", "dataset"})

# The database generates both age ranges; the taxa model does not write contacts.
COLUMNS_LEFT_OUT: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("sead_standard_model.yml", "analysis_entity_age", "age_range"),
        ("sead_standard_model.yml", "dendro_date", "age_range"),
        ("sead_taxa_tree_model.yml", "contact", "location_id"),
    }
)
NULLABILITY_EXCEPTIONS: frozenset[tuple[str, str]] = frozenset(
    {("sample_group_description", "sample_group_id"), ("sample_group_reference", "sample_group_id")}
)


@pytest.fixture(scope="module", name="sead_columns")
def fixture_sead_columns() -> dict[tuple[str, str], dict[str, str]]:
    """Return the schema reference rows of schema ``public``, keyed by (table, column)."""
    with COLUMNS_CSV.open(encoding="utf-8", newline="") as stream:
        return {(row["table_name"], row["column_name"]): row for row in csv.DictReader(stream) if row["table_schema"] == "public"}


def load_model(file_name: str) -> TargetModel:
    path: Path = REPO_ROOT / "resources" / "target_models" / file_name
    return TargetModel.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_standard_model_explicit_nullability_matches_schema_except_recorded_differences(sead_columns: dict) -> None:
    model = load_model("sead_standard_model.yml")
    problems: list[str] = []
    differences: set[tuple[str, str]] = set()
    for name, spec in model.entities.items():
        if not spec.target_table:
            continue
        for column_name, column_spec in spec.columns.items():
            if column_spec.nullable is None:
                continue
            column = sead_columns.get((spec.target_table, column_name))
            if column is None:
                problems.append(f"{name}: {spec.target_table}.{column_name}")
            elif column_spec.nullable != (column["is_nullable"] == "YES"):
                differences.add((name, column_name))

    assert not problems, problems
    assert differences == NULLABILITY_EXCEPTIONS


@pytest.mark.parametrize(
    ("entity", "column"),
    [
        ("sample_group", "site_id"),
        ("sample_group_description", "sample_group_id"),
        ("sample_group_reference", "sample_group_id"),
    ],
)
def test_standard_model_keeps_project_required_columns(entity: str, column: str) -> None:
    model = load_model("sead_standard_model.yml")

    assert model.entities[entity].columns[column].required is True


@pytest.mark.parametrize("entity", ["sample_group_description", "sample_group_reference"])
def test_sample_group_children_require_non_null_sample_group_id(entity: str) -> None:
    model = load_model("sead_standard_model.yml")
    spec = model.entities[entity]
    project = ShapeShiftProject(
        cfg={
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {entity: {"columns": []}},
        }
    )
    issues = TargetModelConformanceValidator().validate(model, project)
    assert any(issue.code == "MISSING_REQUIRED_COLUMN" and "'sample_group_id'" in issue.message for issue in issues)

    invalid = pd.DataFrame({spec.public_id: [None], "sample_group_id": [None]})
    issues = NullabilityConformanceValidator.validate(invalid, spec, entity)
    assert ("sample_group_id", "NULL_IN_REQUIRED_COLUMN") in {(issue.field, issue.code) for issue in issues}

    valid = pd.DataFrame({spec.public_id: [None, 42], "sample_group_id": [7, None]})
    issues = NullabilityConformanceValidator.validate(valid, spec, entity)
    assert not [issue for issue in issues if issue.field == "sample_group_id"]


def test_standard_model_nullable_dating_high_value_passes_new_row_validation() -> None:
    model = load_model("sead_standard_model.yml")
    frame = pd.DataFrame({"analysis_dating_range_id": [None], "high_value": [None]})

    issues = NullabilityConformanceValidator.validate(frame, model.entities["analysis_dating_range"], "analysis_dating_range")

    assert not [issue for issue in issues if issue.field == "high_value"]


def test_standard_model_non_nullable_sort_order_rejects_curated_null() -> None:
    model = load_model("sead_standard_model.yml")
    spec = model.entities["sample_group_sampling_context"]

    issues = validate_curated_row("sample_group_sampling_context", spec, model, {"sort_order": None}, None)

    assert ("sort_order", "null_not_allowed") in {(issue.field, issue.code) for issue in issues}


@pytest.mark.parametrize(("value", "accepted"), [("2026-12-30", True), ("2026-12-30T12:34:56", False)])
def test_chronology_date_prepared_curated_strings_are_date_only(value: str, accepted: bool) -> None:
    model = load_model("sead_standard_model.yml")
    spec = model.entities["chronology"]

    issues = validate_curated_row("chronology", spec, model, {"date_prepared": value}, None)

    assert (("date_prepared", "invalid_type") not in {(issue.field, issue.code) for issue in issues}) is accepted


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
def test_uuid_columns_use_the_schema_type(file_name: str, sead_columns: dict) -> None:
    problems: list[str] = []
    for name, spec in load_model(file_name).entities.items():
        for column_name, column_spec in spec.columns.items():
            column = sead_columns.get((spec.target_table or "", column_name))
            if column and column["data_type"] == "uuid" and column_spec.type != "uuid":
                problems.append(f"{name}: {spec.target_table}.{column_name}")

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
