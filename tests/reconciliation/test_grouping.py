"""Tests for the grouping rules of reconciliation specifications."""

import numpy as np
import pytest

from src.reconciliation import model as core
from src.reconciliation.grouping import foreign_key_differences, grouping_foreign_key_columns
from src.target_model.models import TargetModel


def _target_model() -> TargetModel:
    return TargetModel.model_validate(
        {
            "model": {"name": "test", "version": "1.0"},
            "entities": {
                "method": {"public_id": "method_id", "columns": {"method_id": {"type": "integer"}}},
                "unit": {"public_id": "unit_id", "columns": {"unit_id": {"type": "integer"}}},
                "colour": {
                    "role": "classifier",
                    "public_id": "colour_id",
                    "columns": {"colour_name": {"type": "string"}, "method_id": {"type": "integer"}},
                    "foreign_keys": [{"entity": "method"}, {"entity": "unit", "via": "method"}],
                },
                "feature_type": {
                    "role": "classifier",
                    "public_id": "feature_type_id",
                    "columns": {"feature_type_name": {"type": "string"}},
                },
            },
        }
    )


def _set(**groups: list[str]) -> core.EntityResolutionSet:
    return core.EntityResolutionSet(
        metadata=core.EntityResolutionMetadata(remote=core.ResolutionTarget(service_type="feature_type")), groups=dict(groups)
    )


def _decision(key: str, status: core.DecisionStatus, notes: str | None = None) -> core.ResolvedEntityPair:
    return core.ResolvedEntityPair(local_key_value=key, source_value=key, status=status, notes=notes)


@pytest.mark.parametrize("entity, expected", [("colour", ["method_id"]), ("feature_type", [])])
def test_grouping_foreign_key_columns_are_the_direct_parent_ids(entity: str, expected: list[str]):
    model = _target_model()

    assert grouping_foreign_key_columns(model.entities[entity], model) == expected


@pytest.mark.parametrize(
    "first, second, differs",
    [
        ({}, {"method_id": None}, False),
        ({"method_id": float("nan")}, {}, False),
        ({"method_id": 1}, {"method_id": np.int64(1)}, False),
        ({"method_id": 1}, {"method_id": 1.0}, False),
        ({"method_id": None}, {"method_id": 0}, True),
        ({}, {"method_id": ""}, True),
        ({"method_id": 1}, {"method_id": 2}, True),
        ({"method_id": 1}, {"method_id": "1"}, True),
    ],
)
def test_foreign_key_differences_treat_missing_and_null_alike(first: dict, second: dict, differs: bool):
    assert foreign_key_differences({"a": first, "b": second}, ["method_id"]) == (["method_id"] if differs else [])


def test_foreign_key_differences_keep_declared_order():
    rows = {"a": {"x": 1, "y": 1, "z": 1}, "b": {"x": 2, "y": 1, "z": 2}}

    assert foreign_key_differences(rows, ["z", "y", "x"]) == ["z", "x"]


@pytest.mark.parametrize(
    "groups, decisions",
    [
        ({" ": ["b"]}, []),
        ({"a": [""]}, []),
        ({"a": []}, []),
        ({"a": ["a"]}, []),
        ({"a": ["b", "b"]}, []),
        ({"a": ["b"], "c": ["b"]}, []),
        ({"a": ["b"], "b": ["c"]}, []),
        ({"a": ["b"]}, [_decision("b", core.DecisionStatus.LOCAL_ONLY)]),
        ({"a": ["b"]}, [_decision("a", core.DecisionStatus.REJECTED)]),
    ],
)
def test_invalid_group_shapes_are_rejected(groups: dict, decisions: list):
    with pytest.raises(ValueError):
        core.EntityResolutionSet(metadata=core.EntityResolutionMetadata(remote=core.ResolutionTarget()), links=decisions, groups=groups)


def test_group_removes_the_child_decision_and_ungroup_leaves_it_undecided():
    resolution_set = _set()
    resolution_set.add(_decision("b", core.DecisionStatus.LOCAL_ONLY, notes="check"))

    removed = resolution_set.group("a", "b")
    resolution_set.group("a", "c")

    assert removed is not None and removed.notes == "check"
    assert resolution_set.groups == {"a": ["b", "c"]}
    assert resolution_set.parent_of("b") == "a"
    assert resolution_set.get("b") is None

    resolution_set.ungroup("a", "b")
    assert resolution_set.parent_of("b") is None
    assert resolution_set.get("b") is None
    resolution_set.ungroup("a", "c")
    assert resolution_set.groups == {}


@pytest.mark.parametrize(
    "parent, child",
    [("a", "a"), ("b", "c"), ("x", "a"), ("x", "b"), ("rejected", "c")],
)
def test_group_enforces_two_levels_and_a_usable_parent(parent: str, child: str):
    resolution_set = _set(a=["b"])
    resolution_set.add(_decision("rejected", core.DecisionStatus.REJECTED))

    with pytest.raises(ValueError):
        resolution_set.group(parent, child)

    assert resolution_set.groups == {"a": ["b"]}


def test_ungroup_requires_the_current_parent():
    resolution_set = _set(a=["b"])

    with pytest.raises(ValueError):
        resolution_set.ungroup("x", "b")

    assert resolution_set.parent_of("b") == "a"


def test_add_rejects_a_child_decision_and_a_rejected_parent():
    resolution_set = _set(a=["b"])

    with pytest.raises(ValueError, match="ungroup this row first"):
        resolution_set.add(_decision("b", core.DecisionStatus.LOCAL_ONLY))
    with pytest.raises(ValueError, match="ungroup them"):
        resolution_set.add(_decision("a", core.DecisionStatus.REJECTED))

    resolution_set.add(_decision("a", core.DecisionStatus.LOCAL_ONLY))
    assert resolution_set.get("a") is not None


def test_removing_empty_proposals_keeps_groups():
    resolution_set = _set(a=["b"])
    resolution_set.add(_decision("a", core.DecisionStatus.PROPOSED))

    resolution_set.remove_empty_proposals()

    assert resolution_set.links == []
    assert resolution_set.groups == {"a": ["b"]}


def test_groups_count_as_specification_content():
    resolution_set = _set(a=["b", "c"])

    assert not resolution_set.is_empty()
    assert resolution_set.count() == 2

    resolution_set.add(_decision("a", core.DecisionStatus.LOCAL_ONLY))

    assert resolution_set.count() == 3
