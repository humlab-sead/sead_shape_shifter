"""Tests for project-level effective target-model identity strategies."""

from __future__ import annotations

import pytest

from src.target_model.effective_identity import IdentityOverrideError, apply_identity_overrides, resolve_effective_identity
from src.target_model.models import TargetModel


def _model(entities: dict) -> TargetModel:
    return TargetModel.model_validate({"model": {"name": "Test Model", "version": "1.0.0"}, "entities": entities})


def _override() -> dict[str, str]:
    return {"identity_tracking": "tracked", "reconciliation": "allocate"}


def test_override_applies_to_a_copy_and_preserves_other_entities() -> None:
    source = _model({"term": {"role": "lookup"}, "site": {"role": "lookup"}})

    effective = apply_identity_overrides(source, {"term": _override()})

    assert effective is not source
    assert effective.entities["term"].identity_tracking == "tracked"
    assert effective.entities["term"].reconciliation == "allocate"
    assert source.entities["term"].identity_tracking is None
    assert source.entities["term"].reconciliation is None
    assert resolve_effective_identity(effective.entities["site"]).identity_tracking == "reconciled"


def test_empty_overrides_return_the_shared_model_unchanged() -> None:
    source = _model({"term": {"role": "lookup"}})

    assert apply_identity_overrides(source, None) is source
    assert apply_identity_overrides(source, {}) is source


@pytest.mark.parametrize(
    ("overrides", "code", "entity"),
    [
        ({"missing": _override()}, "IDENTITY_OVERRIDE_UNKNOWN_ENTITY", "missing"),
        ({"term": {"identity_tracking": "tracked"}}, "IDENTITY_OVERRIDE_INVALID", "term"),
        (
            {"term": {"identity_tracking": "reconciled", "reconciliation": "allocate"}},
            "IDENTITY_OVERRIDE_INVALID_STRATEGY",
            "term",
        ),
    ],
)
def test_invalid_or_unknown_override_is_rejected(overrides: dict, code: str, entity: str) -> None:
    source = _model({"term": {"role": "lookup"}})

    with pytest.raises(IdentityOverrideError) as error:
        apply_identity_overrides(source, overrides)

    assert error.value.issues[0].code == code
    assert error.value.issues[0].entity == entity
    assert source.entities["term"].identity_tracking is None


def test_aggregate_child_cannot_be_overridden() -> None:
    source = _model({"root": {"role": "fact"}, "child": {"role": "lookup", "aggregate_parent": "root"}})

    with pytest.raises(IdentityOverrideError) as error:
        apply_identity_overrides(source, {"child": _override()})

    assert error.value.issues[0].code == "IDENTITY_OVERRIDE_AGGREGATE_CHILD"
    assert error.value.issues[0].entity == "child"


def test_database_sequence_conflict_is_reported_by_target_model_validation() -> None:
    source = _model(
        {
            "term": {
                "role": "lookup",
                "identity_tracking": "reconciled",
                "reconciliation": "reconcile-exact",
                "public_id_generation": "database_sequence",
            }
        }
    )

    with pytest.raises(IdentityOverrideError) as error:
        apply_identity_overrides(source, {"term": _override()})

    assert any(issue.code == "DATABASE_SEQUENCE_REQUIRES_EXPLICIT_NON_TRACKED_IDENTITY" for issue in error.value.issues)
    assert source.entities["term"].identity_tracking == "reconciled"
