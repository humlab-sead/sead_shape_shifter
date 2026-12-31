"""Tests for SEAD change request PK/FK target projection."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from ingesters.sead_change_request import ChangeRowState, project_target_ids
from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRequestTable,
    DirectForeignKey,
    IdentityResolutionResult,
    PlannedRowAction,
    PlannedTable,
    ResolvedIdentityTable,
)
from ingesters.sead_change_request.direct_fk_validation import validate_direct_foreign_keys
from ingesters.sead_change_request.staging_eligibility import PendingDeploymentMap
from ingesters.sead_change_request.target_projection import known_required_value_diagnostics
from src.model import ShapeShiftProject
from src.target_model.conformance import TargetModelConformanceValidator
from src.target_model.models import TargetModel


@pytest.fixture(scope="module", name="standard_model")
def _standard_model() -> TargetModel:
    path = Path(__file__).resolve().parents[3] / "resources" / "target_models" / "sead_standard_model.yml"
    return TargetModel.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    ("owner", "target", "column"),
    [
        ("feature", "feature_type", "feature_type_id"),
        ("ecocode_group", "ecocode_system", "ecocode_system_id"),
        ("ecocode_definition", "ecocode_group", "ecocode_group_id"),
        ("coordinate_method_dimension", "dimension", "dimension_id"),
        ("value_class", "value_type", "value_type_id"),
        ("coordinate_method_dimension", "method", "method_id"),
        ("colour", "method", "method_id"),
        ("value_class", "method", "method_id"),
        ("horizon", "method", "method_id"),
        ("rdb_system", "citation", "biblio_id"),
        ("rdb_system", "location", "location_id"),
    ],
)
def test_standard_model_foreign_key_is_required_only_for_new_rows(
    standard_model: TargetModel, owner: str, target: str, column: str
) -> None:
    public_id = standard_model.entities[owner].public_id
    assert public_id is not None
    project = ShapeShiftProject(
        cfg={
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {owner: {"public_id": public_id, "columns": []}},
        }
    )
    issues = TargetModelConformanceValidator().validate(standard_model, project)
    assert not [
        issue
        for issue in issues
        if issue.entity == owner
        and (
            (issue.code == "MISSING_REQUIRED_COLUMN" and f"'{column}'" in issue.message)
            or (issue.code == "MISSING_REQUIRED_FOREIGN_KEY_TARGET" and f"'{target}'" in issue.message)
        )
    ]

    frame = pd.DataFrame({"system_id": [1], public_id: [None]})
    for row_state in (ChangeRowState.EXISTING_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY):
        resolved = make_resolved_table(owner, frame, [row_state], [101])
        diagnostics = project_target_ids(IdentityResolutionResult(tables={owner: resolved}), standard_model).diagnostics
        missing_fk = f"Entity '{owner}' is missing conditional FK column '{column}' for '{target}'"
        assert (missing_fk in diagnostics) is (row_state == ChangeRowState.NEWLY_ALLOCATED_ENTITY)


def test_standard_model_citation_is_optional_but_required_by_sample_group_references(standard_model: TargetModel) -> None:
    project = ShapeShiftProject(
        cfg={
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {"sample_group_reference": {"public_id": "sample_group_reference_id", "columns": []}},
        }
    )
    issues = TargetModelConformanceValidator().validate(standard_model, project)

    assert not [issue for issue in issues if issue.code == "MISSING_REQUIRED_ENTITY" and issue.entity == "citation"]
    assert any(
        issue.code == "MISSING_REQUIRED_FOREIGN_KEY_TARGET" and issue.entity == "sample_group_reference" and "'citation'" in issue.message
        for issue in issues
    )
    assert any(issue.code == "MISSING_REQUIRED_ENTITY" and issue.entity == "location" for issue in issues)


def test_standard_model_conditional_feature_fk_projects_new_rows_in_mixed_batch(standard_model: TargetModel) -> None:
    features = pd.DataFrame(
        {"system_id": [1, 2], "feature_id": [None, None], "feature_name": ["existing", "new"], "feature_type_id": [None, 7]}
    )
    feature_types = pd.DataFrame({"system_id": [7], "feature_type_id": [None]})
    identity_result = IdentityResolutionResult(
        tables={
            "feature": make_resolved_table(
                "feature", features, [ChangeRowState.EXISTING_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY], [11, 12]
            ),
            "feature_type": make_resolved_table("feature_type", feature_types, [ChangeRowState.EXISTING_ENTITY], [71]),
        }
    )

    result = project_target_ids(identity_result, standard_model)

    assert not result.diagnostics
    projected = result.tables["feature"].frame["feature_type_id"]
    assert projected.isna().tolist() == [True, False]
    assert projected.iloc[1] == 71


@pytest.mark.asyncio
@pytest.mark.parametrize("is_new", [False, True])
async def test_standard_model_conditional_nullable_direct_fk_requires_value_for_new_rows(standard_model: TargetModel, is_new: bool) -> None:
    table = ChangeRequestTable(
        name="ecocode_group",
        frame=pd.DataFrame({"ecocode_system_id": [None]}),
        row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY if is_new else ChangeRowState.EXISTING_ENTITY]),
    )
    package = ChangeRequestPackage(
        tables={"ecocode_group": table},
        direct_foreign_keys=[DirectForeignKey("ecocode_group", "ecocode_system", "ecocode_system_id")],
    )

    diagnostics = await validate_direct_foreign_keys(package, standard_model, checker=None)

    message = "Entity 'ecocode_group' row '0' is missing direct FK value for column 'ecocode_system_id'"
    assert (message in diagnostics) is is_new


@pytest.mark.parametrize("include_optional", [False, True], ids=["omitted", "null"])
def test_standard_model_dataset_allows_optional_foreign_key_values(standard_model: TargetModel, include_optional: bool) -> None:
    frame = pd.DataFrame({"dataset_name": ["dataset"], "data_type_id": [1], "submission_id": [2]})
    if include_optional:
        for column in ("method_id", "master_set_id", "project_id"):
            frame[column] = None
    table = make_planned_table("dataset", frame, [PlannedRowAction.ALLOCATE])

    assert not known_required_value_diagnostics([table], standard_model)


@pytest.mark.parametrize("column", ["data_type_id", "submission_id"])
def test_standard_model_dataset_still_requires_mandatory_foreign_key_values(standard_model: TargetModel, column: str) -> None:
    frame = pd.DataFrame({"dataset_name": ["dataset"], "data_type_id": [1], "submission_id": [2]})
    frame[column] = None
    table = make_planned_table("dataset", frame, [PlannedRowAction.ALLOCATE])

    diagnostics = known_required_value_diagnostics([table], standard_model)

    assert f"Entity 'dataset' has 1 missing required FK value(s) for '{column}'" in diagnostics


@pytest.mark.parametrize(("column", "parent"), [("method_id", "method"), ("master_set_id", "master_dataset"), ("project_id", "project")])
def test_standard_model_dataset_rejects_unresolvable_optional_foreign_keys(standard_model: TargetModel, column: str, parent: str) -> None:
    frame = pd.DataFrame({"system_id": [1], "dataset_id": [None], "dataset_name": ["dataset"], column: [99]})
    identity_result = IdentityResolutionResult(
        tables={"dataset": make_resolved_table("dataset", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [601])}
    )

    result = project_target_ids(identity_result, standard_model)

    assert f"Entity 'dataset' cannot project foreign key '{column}' because resolved table '{parent}' is missing" in result.diagnostics


@pytest.mark.parametrize(
    ("entity", "column"),
    [("sample_group", "site_id"), ("sample_group_reference", "sample_group_id")],
)
def test_standard_model_still_requires_foreign_key_values(standard_model: TargetModel, entity: str, column: str) -> None:
    table = make_planned_table(entity, pd.DataFrame({column: [None]}), [PlannedRowAction.ALLOCATE])

    diagnostics = known_required_value_diagnostics([table], standard_model)

    assert f"Entity '{entity}' has 1 missing required FK value(s) for '{column}'" in diagnostics


@pytest.mark.parametrize(("sample_group_id", "expect_error"), [(None, True), (7, False)])
def test_standard_model_description_requires_sample_group_id(
    standard_model: TargetModel, sample_group_id: int | None, expect_error: bool
) -> None:
    frame = pd.DataFrame({"sample_group_id": [sample_group_id], "sample_group_description_type_id": [1]})
    table = make_planned_table("sample_group_description", frame, [PlannedRowAction.ALLOCATE])

    diagnostics = known_required_value_diagnostics([table], standard_model)

    message = "Entity 'sample_group_description' has 1 null value(s) in required target column 'sample_group_id'"
    assert (message in diagnostics) is expect_error


@pytest.mark.asyncio
@pytest.mark.parametrize("entity", ["sample_group_description", "sample_group_reference"])
@pytest.mark.parametrize("is_update", [False, True])
async def test_standard_model_sample_group_direct_id_rejects_null(standard_model: TargetModel, entity: str, is_update: bool) -> None:
    table = ChangeRequestTable(
        name=entity,
        frame=pd.DataFrame({"sample_group_id": [None], "sample_group_id__existing": [7]}),
        row_states=pd.Series([ChangeRowState.EXISTING_ENTITY if is_update else ChangeRowState.NEWLY_ALLOCATED_ENTITY]),
        planned_actions=pd.Series([PlannedRowAction.UPDATE_EXISTING_CANDIDATE]) if is_update else None,
        mutable_fields=["sample_group_id"] if is_update else None,
    )
    package = ChangeRequestPackage(
        tables={entity: table},
        direct_foreign_keys=[DirectForeignKey(entity, "sample_group", "sample_group_id")],
    )

    diagnostics = await validate_direct_foreign_keys(package, standard_model, checker=None)

    assert diagnostics == [f"Entity '{entity}' row '0' is missing direct FK value for column 'sample_group_id'"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("is_update", "assigned", "expect_error"),
    [(False, False, True), (True, True, True), (True, False, False)],
)
async def test_standard_model_dating_age_type_direct_id_null(
    standard_model: TargetModel, is_update: bool, assigned: bool, expect_error: bool
) -> None:
    table = ChangeRequestTable(
        name="analysis_dating_range",
        frame=pd.DataFrame({"age_type_id": [None], "age_type_id__existing": [7]}),
        row_states=pd.Series([ChangeRowState.EXISTING_ENTITY if is_update else ChangeRowState.NEWLY_ALLOCATED_ENTITY]),
        planned_actions=pd.Series([PlannedRowAction.UPDATE_EXISTING_CANDIDATE]) if is_update else None,
        mutable_fields=(["age_type_id"] if assigned else []) if is_update else None,
    )
    package = ChangeRequestPackage(
        tables={"analysis_dating_range": table},
        direct_foreign_keys=[DirectForeignKey("analysis_dating_range", "age_type", "age_type_id")],
    )

    diagnostics = await validate_direct_foreign_keys(package, standard_model, checker=None)

    expected = ["Entity 'analysis_dating_range' row '0' is missing direct FK value for column 'age_type_id'"] if expect_error else []
    assert diagnostics == expected


def _staging_model() -> TargetModel:
    """Build an aggregate chain used by the pending-deployment projection tests."""
    return minimal_target_model(
        analysis_entity={
            "role": "fact",
            "public_id": "analysis_entity_id",
            "target_table": "tbl_analysis_entities",
            "aggregate_parent": "dataset",
            "foreign_keys": [{"entity": "dataset", "required": True}],
        },
        analysis_value={
            "role": "fact",
            "public_id": "analysis_value_id",
            "target_table": "tbl_analysis_values",
            "aggregate_parent": "analysis_entity",
            "foreign_keys": [{"entity": "analysis_entity", "required": True}],
        },
        dataset={"role": "lookup", "public_id": "dataset_id", "target_table": "tbl_datasets"},
    )


def minimal_target_model(**extra_entities: dict) -> TargetModel:
    """Build a minimal TargetModel for target projection tests."""
    return TargetModel.model_validate(
        {
            "model": {"name": "SEAD Test Model", "version": "0.1.0"},
            "entities": extra_entities,
            "constraints": [],
        }
    )


def conditional_location_target_model() -> TargetModel:
    """Build a target model with a conditional location -> location_type foreign key."""
    return minimal_target_model(
        location_type={"role": "lookup", "public_id": "location_type_id"},
        location={
            "role": "fact",
            "public_id": "location_id",
            "columns": {"location_type_id": {"type": "integer", "nullable": False}},
            "foreign_keys": [{"entity": "location_type", "required_when": {"has_new_rows": "location"}}],
        },
    )


def make_resolved_table(
    entity_name: str,
    frame: pd.DataFrame,
    row_states: list[ChangeRowState],
    resolved_target_ids: list[int | None],
) -> ResolvedIdentityTable:
    """Build a resolved identity table with aligned row states and target IDs."""
    return ResolvedIdentityTable(
        entity_name=entity_name,
        frame=frame,
        row_states=pd.Series(row_states, index=frame.index, name="_row_state"),
        resolved_target_ids=pd.Series(resolved_target_ids, index=frame.index, dtype="Int64", name="_target_id"),
    )


def make_planned_table(entity_name: str, frame: pd.DataFrame, planned_actions: list[PlannedRowAction]) -> PlannedTable:
    """Build a planned table with the given planned row actions."""
    return PlannedTable(
        entity_name=entity_name,
        frame=frame,
        planned_actions=pd.Series(planned_actions, index=frame.index, name="_planned_action"),
    )


def make_location_type_table(system_id: int = 1, resolved_target_id: int = 901) -> ResolvedIdentityTable:
    """Build a resolved location_type lookup table used by the conditional FK."""
    frame = pd.DataFrame({"system_id": [system_id], "location_type_id": [None]})
    return make_resolved_table("location_type", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [resolved_target_id])


class TestProjectTargetIds:
    """Tests for PK/FK target projection from resolved identities."""

    def test_projects_entity_public_id_from_resolved_target_ids(self):
        """A table's own public_id column should be rewritten from resolved target IDs."""
        frame = pd.DataFrame({"system_id": [1, 2], "sample_id": [None, None], "sample_name": ["A", "B"]})
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=frame,
                    row_states=pd.Series(
                        [ChangeRowState.NEWLY_ALLOCATED_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY],
                        index=frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([101, 102], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )

        result = project_target_ids(identity_result, minimal_target_model(sample={"role": "fact", "public_id": "sample_id"}))

        assert result.tables["sample"].frame["sample_id"].tolist() == [101, 102]
        assert not result.diagnostics

    def test_projects_foreign_keys_from_parent_system_id_mapping(self):
        """FK columns should be rewritten from parent local system_id values to parent resolved target IDs."""
        parent_frame = pd.DataFrame({"system_id": [1, 2], "site_id": [None, None], "site_name": ["A", "B"]})
        child_frame = pd.DataFrame({"system_id": [10, 11], "sample_id": [None, None], "site_id": [1, 2]})
        identity_result = IdentityResolutionResult(
            tables={
                "site": ResolvedIdentityTable(
                    entity_name="site",
                    frame=parent_frame,
                    row_states=pd.Series(
                        [ChangeRowState.NEWLY_ALLOCATED_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY],
                        index=parent_frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([501, 502], index=parent_frame.index, dtype="Int64", name="_target_id"),
                ),
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=child_frame,
                    row_states=pd.Series(
                        [ChangeRowState.NEWLY_ALLOCATED_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY],
                        index=child_frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([601, 602], index=child_frame.index, dtype="Int64", name="_target_id"),
                ),
            }
        )
        target_model = minimal_target_model(
            site={"role": "lookup", "public_id": "site_id"},
            sample={"role": "fact", "public_id": "sample_id", "foreign_keys": [{"entity": "site"}]},
        )

        result = project_target_ids(identity_result, target_model)

        assert result.tables["sample"].frame["sample_id"].tolist() == [601, 602]
        assert result.tables["sample"].frame["site_id"].tolist() == [501, 502]
        assert not result.diagnostics

        explicit_local_result = project_target_ids(
            identity_result,
            target_model,
            foreign_key_value_sources={"sample": {"site": "system_id"}},
        )
        assert explicit_local_result.tables["sample"].frame["site_id"].tolist() == [501, 502]
        assert explicit_local_result.diagnostics == result.diagnostics

    def test_direct_foreign_key_keeps_the_target_id_without_a_parent_table(self):
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": ["00042"]})
        identity_result = IdentityResolutionResult(
            tables={"location": make_resolved_table("location", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [601])}
        )
        target_model = minimal_target_model(
            location_type={"role": "lookup", "public_id": "location_type_id", "target_table": "tbl_location_types"},
            location={
                "role": "fact",
                "public_id": "location_id",
                "foreign_keys": [{"entity": "location_type", "required": True}],
            },
        )

        result = project_target_ids(
            identity_result,
            target_model,
            foreign_key_value_sources={"location": {"location_type": "public_id"}},
        )

        assert result.tables["location"].frame["location_type_id"].tolist() == ["00042"]
        assert result.tables["location"].frame["location_id"].tolist() == [601]
        assert not result.diagnostics

    def test_direct_conditional_fk_skips_projection_diagnostics_for_unselected_malformed_rows(self):
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": ["bad"]})
        identity_result = IdentityResolutionResult(
            tables={"location": make_resolved_table("location", frame, [ChangeRowState.EXISTING_ENTITY], [601])}
        )
        target_model = conditional_location_target_model()

        result = project_target_ids(
            identity_result,
            target_model,
            foreign_key_value_sources={"location": {"location_type": "public_id"}},
        )

        assert result.tables["location"].frame["location_type_id"].tolist() == ["bad"]
        assert not result.diagnostics

    def test_reports_unresolved_foreign_keys_when_parent_mapping_missing(self):
        """Unmapped FK values should become null and produce a diagnostic."""
        parent_frame = pd.DataFrame({"system_id": [1], "site_id": [None]})
        child_frame = pd.DataFrame({"system_id": [10], "sample_id": [None], "site_id": [99]})
        identity_result = IdentityResolutionResult(
            tables={
                "site": ResolvedIdentityTable(
                    entity_name="site",
                    frame=parent_frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=parent_frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([501], index=parent_frame.index, dtype="Int64", name="_target_id"),
                ),
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=child_frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=child_frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([601], index=child_frame.index, dtype="Int64", name="_target_id"),
                ),
            }
        )
        target_model = minimal_target_model(
            site={"role": "lookup", "public_id": "site_id"},
            sample={"role": "fact", "public_id": "sample_id", "foreign_keys": [{"entity": "site"}]},
        )

        result = project_target_ids(identity_result, target_model)

        assert result.tables["sample"].frame["site_id"].isna().tolist() == [True]
        assert result.diagnostics == ["Entity 'sample' has 1 unresolved FK value(s) for 'site_id'"]

    def test_reports_missing_required_sample_foreign_keys(self):
        """Required sample group and type references must not project as null."""
        frame = pd.DataFrame(
            {
                "system_id": [10],
                "physical_sample_id": [None],
                "sample_group_id": [None],
                "sample_type_id": [None],
            }
        )
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([601], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        target_model = minimal_target_model(
            sample_group={"role": "fact", "public_id": "sample_group_id"},
            sample_type={"role": "lookup", "public_id": "sample_type_id"},
            sample={
                "role": "fact",
                "public_id": "physical_sample_id",
                "foreign_keys": [
                    {"entity": "sample_group", "required": True},
                    {"entity": "sample_type", "required": True},
                ],
            },
        )

        result = project_target_ids(identity_result, target_model)

        assert result.diagnostics == [
            "Entity 'sample' has 1 missing required FK value(s) for 'sample_group_id'",
            "Entity 'sample' has 1 missing required FK value(s) for 'sample_type_id'",
        ]

    def test_skips_parent_resolution_for_entirely_null_foreign_key(self):
        """A nullable FK with no values should not require its parent table in the bundle."""
        submission_frame = pd.DataFrame({"system_id": [1], "submission_id": [None], "biblio_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={
                "submission": ResolvedIdentityTable(
                    entity_name="submission",
                    frame=submission_frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=submission_frame.index),
                    resolved_target_ids=pd.Series([701], index=submission_frame.index, dtype="Int64"),
                )
            }
        )
        target_model = minimal_target_model(
            citation={"role": "lookup", "public_id": "biblio_id"},
            submission={"role": "fact", "public_id": "submission_id", "foreign_keys": [{"entity": "citation"}]},
        )

        result = project_target_ids(identity_result, target_model)

        assert result.tables["submission"].frame["submission_id"].tolist() == [701]
        assert not result.diagnostics


class TestProjectConditionalForeignKeys:
    """Tests for conditional foreign keys evaluated from final reconciled row states."""

    def test_conditional_foreign_key_adds_no_error_for_matched_rows(self):
        """A matched row must not trigger the condition, even when its FK value cannot be resolved."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [99]})
        identity_result = IdentityResolutionResult(
            tables={"location": make_resolved_table("location", frame, [ChangeRowState.EXISTING_ENTITY], [501])}
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert not result.diagnostics
        assert result.tables["location"].frame["location_type_id"].tolist() == [99]

    def test_conditional_foreign_key_adds_no_error_for_matched_rows_with_null_value(self):
        """A matched row with a null FK value must not trigger the missing-value check."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table("location", frame, [ChangeRowState.EXISTING_ENTITY], [501]),
                "location_type": make_location_type_table(),
            }
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert not result.diagnostics

    def test_conditional_foreign_key_adds_no_error_for_matched_rows_without_fk_column(self):
        """A matched-only submission must not fail when the conditional FK column is absent."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table("location", frame, [ChangeRowState.EXISTING_ENTITY], [501]),
                "location_type": make_location_type_table(),
            }
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert not result.diagnostics

    def test_conditional_foreign_key_adds_no_error_for_reference_only_planned_rows(self):
        """A reference-only planned row must not trigger the condition when planned actions are supplied."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [99]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table("location", frame, [ChangeRowState.EXISTING_ENTITY], [501]),
                "location_type": make_location_type_table(),
            }
        )
        planned_tables = [make_planned_table("location", frame, [PlannedRowAction.REFERENCE_EXISTING])]

        result = project_target_ids(identity_result, conditional_location_target_model(), planned_tables)

        assert not result.diagnostics

    def test_reports_missing_conditional_foreign_key_column_for_inserted_rows(self):
        """An inserted row without the target-facing FK column must report the missing project link."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={"location": make_resolved_table("location", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [601])}
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert result.diagnostics == ["Entity 'location' is missing conditional FK column 'location_type_id' for 'location_type'"]
        assert result.tables["location"].frame["location_id"].tolist() == [601]

    def test_reports_missing_conditional_foreign_key_lookup_for_inserted_rows(self):
        """An inserted row whose FK value cannot be projected must report the missing lookup table."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [1]})
        identity_result = IdentityResolutionResult(
            tables={"location": make_resolved_table("location", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [601])}
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert result.diagnostics == [
            "Entity 'location' cannot project conditional foreign key 'location_type_id' because resolved table 'location_type' is missing"
        ]

    def test_reports_null_conditional_foreign_key_value_for_inserted_rows(self):
        """An inserted row must report a null conditional FK value."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table("location", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [601]),
                "location_type": make_location_type_table(),
            }
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert result.diagnostics == ["Entity 'location' has 1 missing conditional FK value(s) for 'location_type_id'"]

    def test_reports_unresolved_conditional_foreign_key_value_for_inserted_rows(self):
        """An inserted row whose FK value has no target mapping must report the unresolved value."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [99]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table("location", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY], [601]),
                "location_type": make_location_type_table(),
            }
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert result.diagnostics == ["Entity 'location' has 1 unresolved conditional FK value(s) for 'location_type_id'"]
        assert result.tables["location"].frame["location_type_id"].isna().tolist() == [True]

    def test_conditional_foreign_key_evaluates_inserted_rows_only_in_mixed_tables(self):
        """Only inserted rows should count for the condition when matched and inserted rows are mixed."""
        frame = pd.DataFrame({"system_id": [10, 11], "location_id": [None, None], "location_type_id": [99, 1]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table(
                    "location",
                    frame,
                    [ChangeRowState.EXISTING_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY],
                    [501, 601],
                ),
                "location_type": make_location_type_table(),
            }
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert not result.diagnostics
        assert result.tables["location"].frame.loc[1, "location_type_id"] == 901

    def test_does_not_activate_condition_for_blocked_rows(self):
        """A blocked row must not activate the condition; its existing resolution error remains separate."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={"location": make_resolved_table("location", frame, [ChangeRowState.BLOCKED_UNRESOLVED], [None])}
        )

        result = project_target_ids(identity_result, conditional_location_target_model())

        assert result.diagnostics == ["Entity 'location' has 1 row(s) without a resolved target ID for 'location_id'"]

    def test_projects_conditional_foreign_key_for_update_candidate(self):
        """An accepted update candidate keeps its projected FK value without failing the condition."""
        frame = pd.DataFrame({"system_id": [10, 11], "location_id": [None, None], "location_type_id": [99, 1]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table(
                    "location",
                    frame,
                    [ChangeRowState.EXISTING_ENTITY, ChangeRowState.EXISTING_ENTITY],
                    [501, 502],
                ),
                "location_type": make_location_type_table(),
            }
        )
        planned_tables = [
            make_planned_table("location", frame, [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.UPDATE_EXISTING_CANDIDATE])
        ]

        result = project_target_ids(identity_result, conditional_location_target_model(), planned_tables)

        assert not result.diagnostics
        assert result.tables["location"].frame.loc[1, "location_type_id"] == 901

    def test_reports_unresolved_conditional_foreign_key_value_used_by_update_candidate(self):
        """An update candidate whose FK value has no target mapping must still report the unresolved value."""
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [99]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": make_resolved_table("location", frame, [ChangeRowState.EXISTING_ENTITY], [501]),
                "location_type": make_location_type_table(),
            }
        )
        planned_tables = [make_planned_table("location", frame, [PlannedRowAction.UPDATE_EXISTING_CANDIDATE])]

        result = project_target_ids(identity_result, conditional_location_target_model(), planned_tables)

        assert result.diagnostics == ["Entity 'location' has 1 unresolved conditional FK value(s) for 'location_type_id'"]


class TestProjectPendingDeploymentValues:
    """Deployment-time values are deferred instead of reported as missing."""

    def test_pending_child_id_is_not_reported(self):
        """A row whose target ID is allocated at deployment should not report an unresolved PK."""
        parent_frame = pd.DataFrame({"system_id": [1], "analysis_entity_id": [None], "dataset_id": [701]})
        frame = pd.DataFrame({"system_id": [10], "analysis_value_id": [None], "analysis_entity_id": [1]})
        dataset_frame = pd.DataFrame({"system_id": [1], "dataset_id": [701]})
        identity_result = IdentityResolutionResult(
            tables={
                "dataset": ResolvedIdentityTable(
                    entity_name="dataset",
                    frame=dataset_frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=dataset_frame.index),
                    resolved_target_ids=pd.Series([701], index=dataset_frame.index, dtype="Int64"),
                ),
                "analysis_entity": ResolvedIdentityTable(
                    entity_name="analysis_entity",
                    frame=parent_frame,
                    row_states=pd.Series([ChangeRowState.PENDING_DEPLOYMENT_ID], index=parent_frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=parent_frame.index, dtype="Int64"),
                ),
                "analysis_value": ResolvedIdentityTable(
                    entity_name="analysis_value",
                    frame=frame,
                    row_states=pd.Series([ChangeRowState.PENDING_DEPLOYMENT_ID], index=frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=frame.index, dtype="Int64"),
                ),
            }
        )
        pending = PendingDeploymentMap(
            pending_row_mask={
                "analysis_entity": pd.Series([True], index=parent_frame.index),
                "analysis_value": pd.Series([True], index=frame.index),
            },
            pending_fk_mask={
                "analysis_entity": {"dataset_id": pd.Series([True], index=parent_frame.index)},
                "analysis_value": {"analysis_entity_id": pd.Series([True], index=frame.index)},
            },
        )

        result = project_target_ids(identity_result, _staging_model(), pending=pending)

        assert not result.diagnostics

    def test_pending_foreign_key_is_not_reported(self):
        """A foreign key that points at a pending row should be deferred."""
        parent_frame = pd.DataFrame({"system_id": [1], "analysis_entity_id": [None], "dataset_id": [701]})
        child_frame = pd.DataFrame({"system_id": [10], "analysis_value_id": [None], "analysis_entity_id": [1]})
        dataset_frame = pd.DataFrame({"system_id": [1], "dataset_id": [701]})
        identity_result = IdentityResolutionResult(
            tables={
                "dataset": ResolvedIdentityTable(
                    entity_name="dataset",
                    frame=dataset_frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=dataset_frame.index),
                    resolved_target_ids=pd.Series([701], index=dataset_frame.index, dtype="Int64"),
                ),
                "analysis_entity": ResolvedIdentityTable(
                    entity_name="analysis_entity",
                    frame=parent_frame,
                    row_states=pd.Series([ChangeRowState.PENDING_DEPLOYMENT_ID], index=parent_frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=parent_frame.index, dtype="Int64"),
                ),
                "analysis_value": ResolvedIdentityTable(
                    entity_name="analysis_value",
                    frame=child_frame,
                    row_states=pd.Series([ChangeRowState.PENDING_DEPLOYMENT_ID], index=child_frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=child_frame.index, dtype="Int64"),
                ),
            }
        )
        pending = PendingDeploymentMap(
            pending_row_mask={
                "analysis_entity": pd.Series([True], index=parent_frame.index),
                "analysis_value": pd.Series([True], index=child_frame.index),
            },
            pending_fk_mask={
                "analysis_value": {"analysis_entity_id": pd.Series([True], index=child_frame.index)},
                "analysis_entity": {"dataset_id": pd.Series([True], index=parent_frame.index)},
            },
        )

        result = project_target_ids(identity_result, _staging_model(), pending=pending)

        assert not result.diagnostics

    def test_known_values_are_still_reported(self):
        """Deferral must not hide a genuine missing value."""
        parent_frame = pd.DataFrame({"system_id": [1], "analysis_entity_id": [701], "dataset_id": [701]})
        frame = pd.DataFrame({"system_id": [10], "analysis_value_id": [None], "analysis_entity_id": [99]})
        dataset_frame = pd.DataFrame({"system_id": [1], "dataset_id": [701]})
        identity_result = IdentityResolutionResult(
            tables={
                "dataset": ResolvedIdentityTable(
                    entity_name="dataset",
                    frame=dataset_frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=dataset_frame.index),
                    resolved_target_ids=pd.Series([701], index=dataset_frame.index, dtype="Int64"),
                ),
                "analysis_entity": ResolvedIdentityTable(
                    entity_name="analysis_entity",
                    frame=parent_frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=parent_frame.index),
                    resolved_target_ids=pd.Series([701], index=parent_frame.index, dtype="Int64"),
                ),
                "analysis_value": ResolvedIdentityTable(
                    entity_name="analysis_value",
                    frame=frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=frame.index),
                    resolved_target_ids=pd.Series([501], index=frame.index, dtype="Int64"),
                ),
            }
        )

        result = project_target_ids(identity_result, _staging_model(), pending=PendingDeploymentMap())

        assert "Entity 'analysis_value' has 1 unresolved FK value(s) for 'analysis_entity_id'" in result.diagnostics


def _sample_model_with_required_columns() -> TargetModel:
    """Build a sample entity with a required column and two required foreign keys."""
    return minimal_target_model(
        sample_group={"role": "fact", "public_id": "sample_group_id"},
        sample_type={"role": "lookup", "public_id": "sample_type_id"},
        sample={
            "role": "fact",
            "public_id": "physical_sample_id",
            "columns": {"sample_name": {"type": "string", "required": True, "nullable": False}},
            "foreign_keys": [
                {"entity": "sample_group", "required": True},
                {"entity": "sample_type", "required": True},
            ],
        },
    )


def _planned_sample(frame: pd.DataFrame) -> PlannedTable:
    return make_planned_table("sample", frame, [PlannedRowAction.ALLOCATE] * len(frame))


def _resolved_sample(frame: pd.DataFrame) -> IdentityResolutionResult:
    return IdentityResolutionResult(
        tables={"sample": make_resolved_table("sample", frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY] * len(frame), [601] * len(frame))}
    )


class TestKnownRequiredValueDiagnostics:
    """Tests for the required-value check that runs before any SIMS call."""

    def test_matches_value_diagnostics_of_project_target_ids(self):
        frame = pd.DataFrame(
            {"system_id": [10], "physical_sample_id": [None], "sample_name": [None], "sample_group_id": [None], "sample_type_id": [None]}
        )
        model = _sample_model_with_required_columns()

        early = known_required_value_diagnostics([_planned_sample(frame)], model)
        projected = project_target_ids(_resolved_sample(frame), model).diagnostics

        assert early
        assert early == projected

    def test_reports_null_required_column(self):
        frame = pd.DataFrame({"system_id": [10, 11], "sample_name": ["a", None], "sample_group_id": [1, 1], "sample_type_id": [1, 1]})

        result = known_required_value_diagnostics([_planned_sample(frame)], _sample_model_with_required_columns())

        assert result == ["Entity 'sample' has 1 null value(s) in required target column 'sample_name'"]

    def test_reports_absent_required_fk_column(self):
        frame = pd.DataFrame({"system_id": [10], "sample_name": ["a"], "sample_type_id": [1]})

        result = known_required_value_diagnostics([_planned_sample(frame)], _sample_model_with_required_columns())

        assert result == ["Entity 'sample' is missing required FK column 'sample_group_id' for 'sample_group'"]

    def test_direct_fk_target_with_null_value_is_not_reported(self):
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [None]})
        model = minimal_target_model(
            location_type={"role": "lookup", "public_id": "location_type_id"},
            location={"role": "fact", "public_id": "location_id", "foreign_keys": [{"entity": "location_type", "required": True}]},
        )
        planned = make_planned_table("location", frame, [PlannedRowAction.ALLOCATE])

        result = known_required_value_diagnostics([planned], model, foreign_key_value_sources={"location": {"location_type": "public_id"}})

        assert not result

    def test_conditional_fk_with_null_value_is_not_reported(self):
        frame = pd.DataFrame({"system_id": [10], "location_id": [None], "location_type_id": [None]})
        planned = make_planned_table("location", frame, [PlannedRowAction.ALLOCATE])

        assert not known_required_value_diagnostics([planned], conditional_location_target_model())

    def test_present_core_link_is_not_reported(self):
        frame = pd.DataFrame({"system_id": [10], "sample_name": ["a"], "sample_group_id": [1], "sample_type_id": [2]})

        assert not known_required_value_diagnostics([_planned_sample(frame)], _sample_model_with_required_columns())

    def test_empty_frame_is_not_reported(self):
        frame = pd.DataFrame({"system_id": []})

        assert not known_required_value_diagnostics([_planned_sample(frame)], _sample_model_with_required_columns())

    @pytest.mark.parametrize("with_submission", [True, False], ids=["derived", "supplied-by-the-project"])
    def test_provider_columns_are_required_only_when_the_project_supplies_the_table(self, with_submission: bool):
        provider = {
            "role": "lookup",
            "public_id": "data_provider_id",
            "columns": {"data_provider_name": {"type": "string", "required": True, "nullable": False}},
        }
        submission = {"submission": {"role": "fact", "public_id": "submission_id"}} if with_submission else {}
        model = minimal_target_model(data_provider=provider, **submission)
        frame = pd.DataFrame({"system_id": [1], "data_provider_id": [51]})
        planned = make_planned_table("data_provider", frame, [PlannedRowAction.ALLOCATE])

        result = known_required_value_diagnostics([planned], model)

        expected = [] if with_submission else ["Entity 'data_provider' is missing required target column 'data_provider_name'"]
        assert result == expected


class TestRequiredValuesOfRowsThatAreNotWritten:
    """Required values are only demanded for rows that the change request writes."""

    @staticmethod
    def _frame(**columns: list) -> pd.DataFrame:
        """Return an existing row with only its ID and a new row with all values, or the given columns."""
        values: dict[str, list] = {
            "system_id": [10, 11],
            "physical_sample_id": [601, None],
            "sample_name": [None, "new"],
            "sample_group_id": [None, 1],
            "sample_type_id": [None, 2],
        }
        return pd.DataFrame({**values, **columns})

    @staticmethod
    def _project(frame: pd.DataFrame, actions: list[PlannedRowAction], states: list[ChangeRowState]) -> list[str]:
        parents = {
            "sample_group": make_resolved_table(
                "sample_group", pd.DataFrame({"system_id": [1], "sample_group_id": [801]}), [ChangeRowState.EXISTING_ENTITY], [801]
            ),
            "sample_type": make_resolved_table(
                "sample_type", pd.DataFrame({"system_id": [2], "sample_type_id": [901]}), [ChangeRowState.EXISTING_ENTITY], [901]
            ),
        }
        identity = IdentityResolutionResult(tables={**parents, "sample": make_resolved_table("sample", frame, states, [601, 602])})
        planned = [make_planned_table("sample", frame, actions)]
        return project_target_ids(identity, _sample_model_with_required_columns(), planned_tables=planned).diagnostics

    @pytest.mark.parametrize("action", [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.SHARE_PARENT_IDENTITY])
    def test_a_row_that_is_not_written_may_lack_required_values(self, action: PlannedRowAction):
        frame = self._frame()
        actions = [action, PlannedRowAction.ALLOCATE]

        early = known_required_value_diagnostics([make_planned_table("sample", frame, actions)], _sample_model_with_required_columns())
        projected = self._project(frame, actions, [ChangeRowState.RECONCILED_CLASSIFIER, ChangeRowState.NEWLY_ALLOCATED_ENTITY])

        assert not early
        assert not projected

    def test_only_the_written_rows_are_counted(self):
        frame = self._frame(sample_name=[None, None], sample_group_id=[None, None])
        actions = [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.ALLOCATE]
        expected = [
            "Entity 'sample' has 1 null value(s) in required target column 'sample_name'",
            "Entity 'sample' has 1 missing required FK value(s) for 'sample_group_id'",
        ]

        early = known_required_value_diagnostics([make_planned_table("sample", frame, actions)], _sample_model_with_required_columns())
        projected = self._project(frame, actions, [ChangeRowState.EXISTING_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY])

        assert early == expected
        assert projected == expected

    def test_absent_required_columns_are_accepted_when_no_row_is_written(self):
        frame = pd.DataFrame({"system_id": [10, 11], "physical_sample_id": [601, 602]})
        actions = [PlannedRowAction.REFERENCE_EXISTING] * 2

        early = known_required_value_diagnostics([make_planned_table("sample", frame, actions)], _sample_model_with_required_columns())

        assert not early
        assert not self._project(frame, actions, [ChangeRowState.EXISTING_ENTITY] * 2)

    def test_an_update_of_an_existing_row_is_still_checked(self):
        frame = self._frame()
        actions = [PlannedRowAction.UPDATE_EXISTING_CANDIDATE, PlannedRowAction.ALLOCATE]

        early = known_required_value_diagnostics([make_planned_table("sample", frame, actions)], _sample_model_with_required_columns())
        projected = self._project(frame, actions, [ChangeRowState.EXISTING_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY])

        assert "Entity 'sample' has 1 null value(s) in required target column 'sample_name'" in early
        assert early == projected

    def test_a_row_that_is_not_written_may_refer_to_an_unresolved_parent(self):
        frame = self._frame(sample_group_id=[99, 1])
        actions = [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.ALLOCATE]

        assert not self._project(frame, actions, [ChangeRowState.EXISTING_ENTITY, ChangeRowState.NEWLY_ALLOCATED_ENTITY])

    def test_foreign_keys_of_rows_that_are_not_written_are_still_translated(self):
        """Existing rows must not keep local row numbers in a column that otherwise holds target IDs."""
        frame = pd.DataFrame({"system_id": [10], "sample_id": [601], "site_id": [1]})
        parent = make_resolved_table("site", pd.DataFrame({"system_id": [1], "site_id": [801]}), [ChangeRowState.EXISTING_ENTITY], [801])
        child = make_resolved_table("sample", frame, [ChangeRowState.EXISTING_ENTITY], [601])
        model = minimal_target_model(
            site={"role": "lookup", "public_id": "site_id"},
            sample={"role": "fact", "public_id": "sample_id", "foreign_keys": [{"entity": "site"}]},
        )

        result = project_target_ids(IdentityResolutionResult(tables={"site": parent, "sample": child}), model)

        assert result.tables["sample"].frame["site_id"].tolist() == [801]
        assert not result.diagnostics

    def test_a_missing_parent_table_is_only_reported_for_written_rows(self):
        model = minimal_target_model(
            site={"role": "lookup", "public_id": "site_id"},
            sample={"role": "fact", "public_id": "sample_id", "foreign_keys": [{"entity": "site"}]},
        )

        def project(state: ChangeRowState) -> list[str]:
            frame = pd.DataFrame({"system_id": [10], "sample_id": [None], "site_id": [1]})
            return project_target_ids(
                IdentityResolutionResult(tables={"sample": make_resolved_table("sample", frame, [state], [601])}), model
            ).diagnostics

        assert not project(ChangeRowState.EXISTING_ENTITY)
        assert len(project(ChangeRowState.NEWLY_ALLOCATED_ENTITY)) == 1
