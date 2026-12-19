import pytest
from pydantic import ValidationError

from src.target_model.models import TargetModel


def test_target_model_parses_minimal_payload() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {
                "name": "SEAD Clearinghouse",
                "version": "2.0.0",
            },
            "entities": {},
            "constraints": [],
        }
    )

    assert target_model.model.name == "SEAD Clearinghouse"
    assert target_model.model.format_version == "1"
    assert target_model.entities == {}
    assert target_model.constraints == []


def test_target_model_parses_richer_entity_payload() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {
                "name": "SEAD Clearinghouse",
                "format_version": "1",
                "version": "2.0.0",
            },
            "entities": {
                "location": {
                    "role": "lookup",
                    "required": True,
                    "domains": ["core", "spatial"],
                    "target_table": "tbl_locations",
                    "public_id": "location_id",
                    "columns": {
                        "location_name": {"required": True, "type": "string", "nullable": False},
                        "location_type_id": {"required": True, "generated": True, "type": "integer", "nullable": False},
                        "location_kind": {"type": "enum", "allowed_values": ["site", "trench"]},
                    },
                    "unique_sets": [["location_type_id", "location_name"]],
                    "foreign_keys": [{"entity": "location_type", "required": True}],
                },
                "location_type": {
                    "role": "classifier",
                    "columns": {"location_type": {"required": True}},
                },
            },
            "naming": {"public_id_suffix": "_id"},
            "constraints": [{"type": "no_circular_dependencies"}],
        }
    )

    location = target_model.entities["location"]
    assert location.domains == ["core", "spatial"]
    assert list(location.columns) == ["location_name", "location_type_id", "location_kind"]
    assert location.columns["location_name"].required is True
    assert location.columns["location_type_id"].generated is True
    assert location.columns["location_kind"].allowed_values == ["site", "trench"]
    assert location.unique_sets == [["location_type_id", "location_name"]]


def test_target_model_parses_and_round_trips_conditional_foreign_key() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {"name": "SEAD Clearinghouse", "version": "2.0.0"},
            "entities": {
                "location": {
                    "foreign_keys": [
                        {
                            "entity": "location_type",
                            "required_when": {"has_new_rows": "location"},
                        }
                    ]
                },
                "static_location": {"foreign_keys": [{"entity": "location_type"}]},
                "location_type": {"public_id": "location_type_id"},
            },
        }
    )

    foreign_key = target_model.entities["location"].foreign_keys[0]
    assert foreign_key.required_when is not None
    assert foreign_key.required_when.has_new_rows == "location"

    serialized = target_model.model_dump(mode="json")
    assert "required" not in serialized["entities"]["location"]["foreign_keys"][0]
    assert serialized["entities"]["static_location"]["foreign_keys"][0]["required"] is False

    round_tripped = TargetModel.model_validate(serialized)
    assert round_tripped == target_model


@pytest.mark.parametrize(
    "required_when",
    [{}, {"has_new_rows": 1}, {"has_new_rows": "location", "unexpected": True}],
)
def test_target_model_rejects_malformed_required_when(required_when: object) -> None:
    with pytest.raises(ValidationError):
        TargetModel.model_validate(
            {
                "model": {"name": "SEAD Clearinghouse", "version": "2.0.0"},
                "entities": {
                    "location": {"foreign_keys": [{"entity": "location_type", "required_when": required_when}]},
                    "location_type": {"public_id": "location_type_id"},
                },
            }
        )


def test_target_model_parses_database_sequence_public_id_generation() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {"name": "SEAD Clearinghouse", "version": "2.0.0"},
            "entities": {
                "submission": {
                    "role": "fact",
                    "target_table": "tbl_submissions",
                    "public_id": "submission_id",
                    "public_id_generation": "database_sequence",
                }
            },
        }
    )

    assert target_model.entities["submission"].public_id_generation == "database_sequence"


def test_target_model_rejects_removed_sequence_synchronization_flag() -> None:
    """SIMS-allocated tables have no sequence to advance, so the old flag is no longer accepted."""
    with pytest.raises(ValidationError, match="synchronize_sequence_after_insert"):
        TargetModel.model_validate(
            {
                "model": {"name": "SEAD Clearinghouse", "version": "2.0.0"},
                "entities": {
                    "submission": {
                        "role": "fact",
                        "identity_tracking": "tracked",
                        "reconciliation": "allocate",
                        "target_table": "tbl_submissions",
                        "public_id": "submission_id",
                        "synchronize_sequence_after_insert": True,
                    }
                },
            }
        )


def test_target_model_rejects_unknown_model_fields() -> None:
    with pytest.raises(ValidationError):
        TargetModel.model_validate(
            {
                "model": {
                    "name": "SEAD Clearinghouse",
                    "version": "2.0.0",
                    "unknown_field": "nope",
                },
                "entities": {},
            }
        )


def test_target_model_round_trip_preserves_format_version() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {
                "name": "SEAD Clearinghouse",
                "format_version": "1",
                "version": "2.0.0",
            },
            "entities": {
                "location_type": {
                    "role": "classifier",
                    "columns": {"location_type": {"required": True}},
                }
            },
        }
    )

    round_tripped = TargetModel.model_validate(target_model.model_dump(mode="json"))

    assert round_tripped == target_model


def test_target_model_constraint_parses_strict_required_mode() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {
                "name": "SEAD Clearinghouse",
                "version": "2.0.0",
            },
            "constraints": [{"type": "no_orphan_facts", "required": "strict"}],
        }
    )

    assert target_model.constraints[0].type == "no_orphan_facts"
    assert target_model.constraints[0].required == "strict"


def test_target_model_round_trips_public_uuid_and_reference_entity() -> None:
    target_model = TargetModel.model_validate(
        {
            "model": {"name": "SEAD Clearinghouse", "version": "2.0.0"},
            "entities": {
                "season": {"public_id": "season_id", "public_uuid": "season_uuid"},
                "dendro_date": {"columns": {"season_id": {"type": "integer", "reference_entity": "season"}}},
            },
        }
    )

    reloaded = TargetModel.model_validate(target_model.model_dump())

    assert reloaded.entities["season"].public_uuid == "season_uuid"
    assert reloaded.entities["dendro_date"].columns["season_id"].reference_entity == "season"
    assert reloaded.entities["dendro_date"].public_uuid is None
    assert reloaded.entities["season"].columns == {}
