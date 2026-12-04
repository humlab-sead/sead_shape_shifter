"""Tests for reconciliation curation and unique-set helpers."""

from src.reconciliation.curation import complete_unique_set_values, editable_columns, validate_curated_row
from src.target_model import TargetModel


def _target_model() -> TargetModel:
    return TargetModel.model_validate(
        {
            "model": {"name": "curation test", "version": "1"},
            "entities": {
                "parent": {
                    "public_id": "parent_id",
                    "target_table": "public.parent",
                    "columns": {"parent_id": {"type": "integer", "generated": True}},
                },
                "sample": {
                    "public_id": "sample_id",
                    "target_table": "public.sample",
                    "columns": {
                        "system_id": {"type": "integer"},
                        "sample_id": {"type": "integer", "generated": True},
                        "parent_id": {"type": "integer"},
                        "sample_type": {"type": "string", "required": True, "allowed_values": ["soil", "water"]},
                        "count": {"type": "integer", "nullable": True},
                        "active": {"type": "boolean", "nullable": True},
                        "name": {"type": "string", "nullable": True},
                        "generated_value": {"type": "string", "generated": True},
                        "via_parent": {"type": "integer"},
                    },
                    "foreign_keys": [
                        {"entity": "parent"},
                        {"entity": "parent", "via": "sample_parent"},
                    ],
                    "unique_sets": [["name", "sample_type"]],
                },
            },
        }
    )


def test_editable_columns_exclude_ids_generated_columns_and_direct_foreign_keys():
    model = _target_model()
    columns = editable_columns(model.entities["sample"], model)

    assert set(columns) == {"sample_type", "count", "active", "name", "via_parent"}


def test_curated_values_enforce_target_types_choices_and_nullability():
    model = _target_model()
    spec = model.entities["sample"]

    assert (
        validate_curated_row(
            "sample",
            spec,
            model,
            {"sample_type": "soil", "count": None, "active": False, "name": ""},
            {"count": 0, "active": True},
        )
        == []
    )

    issues = validate_curated_row(
        "sample",
        spec,
        model,
        {"sample_type": "soil"},
        {"sample_type": False, "count": None},
    )

    assert {(issue.field, issue.code) for issue in issues} == {("sample_type", "invalid_type")}
    null_issues = validate_curated_row("sample", spec, model, {"sample_type": None}, None)
    assert {(issue.field, issue.code) for issue in null_issues} == {("sample_type", "null_not_allowed")}


def test_curated_values_reject_forbidden_and_unlisted_values():
    model = _target_model()
    issues = validate_curated_row(
        "sample",
        model.entities["sample"],
        model,
        {"sample_type": "soil"},
        {"sample_id": 8, "parent_id": 3, "generated_value": "x", "sample_type": "rock"},
    )

    assert {(issue.field, issue.code) for issue in issues} == {
        ("sample_id", "ineligible_column"),
        ("parent_id", "ineligible_column"),
        ("generated_value", "ineligible_column"),
        ("sample_type", "value_not_allowed"),
    }


def test_unique_set_values_keep_false_zero_and_empty_string_and_require_complete_non_null_tuples():
    values = {"name": "", "count": 0, "active": False}

    assert complete_unique_set_values(["name", "count", "active"], values) == (
        ("str", ""),
        ("int", 0),
        ("bool", False),
    )
    assert complete_unique_set_values(["name", "missing"], values) is None
    assert complete_unique_set_values(["name", "count"], {"name": "", "count": None}) is None
