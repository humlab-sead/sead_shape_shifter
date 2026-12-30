"""Tests for SEAD change request in-memory package building."""

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
import yaml

from ingesters.sead_change_request import (
    ChangeRowState,
    DirectForeignKey,
    PlannedRowAction,
    PlannedTable,
    build_change_request_package,
    project_target_ids,
)
from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRequestTable,
    IdentityResolutionResult,
    ProjectedTable,
    ResolvedIdentityTable,
    SubmissionContext,
    TargetProjectionResult,
)
from ingesters.sead_change_request.package_builder import build_staging_package
from ingesters.sead_change_request.sql_builder import build_deploy_artifact
from ingesters.sead_change_request.tracked_rows import tracked_row_diagnostics
from src.reconciliation.mapping_model import LinkOwner, LocalOnlyApproval, encode_local_key
from src.target_model.models import TargetModel


def conditional_location_target_model() -> TargetModel:
    """Build a target model with a conditional location -> location_type foreign key."""
    return TargetModel.model_validate(
        {
            "model": {"name": "SEAD Test Model", "version": "0.1.0"},
            "entities": {
                "location_type": {"role": "lookup", "public_id": "location_type_id"},
                "location": {
                    "role": "fact",
                    "public_id": "location_id",
                    "columns": {"location_type_id": {"type": "integer", "nullable": False}},
                    "foreign_keys": [{"entity": "location_type", "required_when": {"has_new_rows": "location"}}],
                },
            },
            "constraints": [],
        }
    )


class TestBuildChangeRequestPackage:
    """Tests for selecting insertable rows into the first in-memory package."""

    def test_includes_only_insertable_row_states(self):
        """Only newly allocated entities and derived bridge rows should enter the MVP Delivery package."""
        sample_frame = pd.DataFrame(
            {
                "system_id": [1, 2, 3],
                "sample_id": [101, 102, 103],
                "sample_name": ["existing", "new", "classifier"],
            }
        )
        bridge_frame = pd.DataFrame({"sample_taxon_id": [5001], "sample_id": [101], "taxon_id": [9001]})
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=sample_frame,
                    row_states=pd.Series(
                        [
                            ChangeRowState.EXISTING_ENTITY,
                            ChangeRowState.NEWLY_ALLOCATED_ENTITY,
                            ChangeRowState.RECONCILED_CLASSIFIER,
                        ],
                        index=sample_frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([101, 102, 103], index=sample_frame.index, dtype="Int64", name="_target_id"),
                ),
                "sample_taxon": ResolvedIdentityTable(
                    entity_name="sample_taxon",
                    frame=bridge_frame,
                    row_states=pd.Series([ChangeRowState.DERIVED_BRIDGE_ROW], index=bridge_frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([5001], index=bridge_frame.index, dtype="Int64", name="_target_id"),
                ),
            }
        )
        projection_result = TargetProjectionResult(
            tables={
                "sample": ProjectedTable(entity_name="sample", frame=sample_frame.copy()),
                "sample_taxon": ProjectedTable(entity_name="sample_taxon", frame=bridge_frame.copy()),
            }
        )
        planned_tables = [
            PlannedTable(
                entity_name="sample",
                frame=sample_frame,
                planned_actions=pd.Series(
                    [
                        PlannedRowAction.REFERENCE_EXISTING,
                        PlannedRowAction.ALLOCATE,
                        PlannedRowAction.BLOCK_RECONCILIATION,
                    ],
                    index=sample_frame.index,
                    name="_planned_action",
                ),
            ),
            PlannedTable(
                entity_name="sample_taxon",
                frame=bridge_frame,
                planned_actions=pd.Series(
                    [PlannedRowAction.EVALUATE_BRIDGE],
                    index=bridge_frame.index,
                    name="_planned_action",
                ),
            ),
        ]

        package = build_change_request_package(projection_result, identity_result, planned_tables)

        assert set(package.tables) == {"sample", "sample_taxon"}
        assert package.tables["sample"].frame["sample_name"].tolist() == ["new"]
        assert package.tables["sample"].row_states.tolist() == [ChangeRowState.NEWLY_ALLOCATED_ENTITY]
        assert package.tables["sample"].planned_actions is not None
        assert package.tables["sample"].planned_actions.tolist() == [PlannedRowAction.ALLOCATE]
        assert package.tables["sample_taxon"].frame["sample_taxon_id"].tolist() == [5001]
        assert package.tables["sample_taxon"].row_states.tolist() == [ChangeRowState.DERIVED_BRIDGE_ROW]

    def test_skips_tables_without_insertable_rows(self):
        """Reference-only or reconciled-only tables should not enter the package."""
        frame = pd.DataFrame({"site_id": [101], "site_name": ["existing"]})
        identity_result = IdentityResolutionResult(
            tables={
                "site": ResolvedIdentityTable(
                    entity_name="site",
                    frame=frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([101], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(tables={"site": ProjectedTable(entity_name="site", frame=frame.copy())})

        package = build_change_request_package(projection_result, identity_result)

        assert not package.tables

    def test_includes_update_candidates_when_planned_tables_are_provided(self):
        """Accepted existing-row update candidates should be included alongside insertable rows."""
        frame = pd.DataFrame(
            {
                "system_id": [1, 2],
                "sample_id": [101, 102],
                "sample_name": ["existing", "changed"],
                "sample_name__existing": ["existing", "old"],
            }
        )
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=frame,
                    row_states=pd.Series(
                        [ChangeRowState.EXISTING_ENTITY, ChangeRowState.EXISTING_ENTITY], index=frame.index, name="_row_state"
                    ),
                    resolved_target_ids=pd.Series([101, 102], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(tables={"sample": ProjectedTable(entity_name="sample", frame=frame.copy())})
        planned_tables = [
            PlannedTable(
                entity_name="sample",
                frame=frame,
                planned_actions=pd.Series(
                    [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.UPDATE_EXISTING_CANDIDATE],
                    index=frame.index,
                    name="_planned_action",
                ),
            )
        ]

        package = build_change_request_package(projection_result, identity_result, planned_tables)

        assert package.tables["sample"].frame["sample_name"].tolist() == ["changed"]
        assert package.tables["sample"].planned_actions is not None
        assert package.tables["sample"].planned_actions.tolist() == [PlannedRowAction.UPDATE_EXISTING_CANDIDATE]

    def test_update_candidate_keeps_projected_conditional_foreign_key_value(self):
        """An accepted update candidate should carry its projected conditional FK value into the package."""
        frame = pd.DataFrame({"system_id": [10, 11], "location_id": [None, None], "location_type_id": [99, 1]})
        identity_result = IdentityResolutionResult(
            tables={
                "location": ResolvedIdentityTable(
                    entity_name="location",
                    frame=frame,
                    row_states=pd.Series(
                        [ChangeRowState.EXISTING_ENTITY, ChangeRowState.EXISTING_ENTITY], index=frame.index, name="_row_state"
                    ),
                    resolved_target_ids=pd.Series([501, 502], index=frame.index, dtype="Int64", name="_target_id"),
                ),
                "location_type": ResolvedIdentityTable(
                    entity_name="location_type",
                    frame=pd.DataFrame({"system_id": [1], "location_type_id": [None]}),
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=[0], name="_row_state"),
                    resolved_target_ids=pd.Series([901], index=[0], dtype="Int64", name="_target_id"),
                ),
            }
        )
        planned_tables = [
            PlannedTable(
                entity_name="location",
                frame=frame,
                planned_actions=pd.Series(
                    [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.UPDATE_EXISTING_CANDIDATE],
                    index=frame.index,
                    name="_planned_action",
                ),
            )
        ]

        projection_result = project_target_ids(identity_result, conditional_location_target_model(), planned_tables)
        package = build_change_request_package(projection_result, identity_result, planned_tables)

        assert set(package.tables) == {"location"}
        assert package.tables["location"].frame["location_id"].tolist() == [502]
        assert package.tables["location"].frame["location_type_id"].tolist() == [901]
        assert package.tables["location"].planned_actions is not None
        assert package.tables["location"].planned_actions.tolist() == [PlannedRowAction.UPDATE_EXISTING_CANDIDATE]


class TestBuildStagingPackage:
    """Tests for the pre-projection staging package and its reference mappings."""

    def _staging_model(self) -> TargetModel:
        return TargetModel.model_validate(
            {
                "model": {"name": "SEAD Test Model", "version": "0.1.0"},
                "entities": {
                    "site": {"role": "lookup", "public_id": "site_id", "target_table": "tbl_sites"},
                    "dataset": {
                        "role": "lookup",
                        "identity_tracking": "tracked",
                        "reconciliation": "allocate",
                        "public_id": "dataset_id",
                        "target_table": "tbl_datasets",
                        "foreign_keys": [{"entity": "site", "required": True}],
                    },
                    "analysis_entity": {
                        "role": "fact",
                        "public_id": "analysis_entity_id",
                        "target_table": "tbl_analysis_entities",
                        "aggregate_parent": "dataset",
                        "foreign_keys": [{"entity": "dataset", "required": True}],
                    },
                },
                "constraints": [],
            }
        )

    def test_staging_rows_keep_local_keys_and_known_reference_mappings(self):
        """Staged rows keep local values while reference-only parents become mappings."""
        site_frame = pd.DataFrame({"system_id": [1], "site_id": [7001]})
        dataset_frame = pd.DataFrame({"system_id": [10], "dataset_id": [None], "site_id": [1]})
        analysis_frame = pd.DataFrame({"system_id": [100], "analysis_entity_id": [None], "dataset_id": [10]})
        identity_result = IdentityResolutionResult(
            tables={
                "site": ResolvedIdentityTable(
                    entity_name="site",
                    frame=site_frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=site_frame.index),
                    resolved_target_ids=pd.Series([7001], index=site_frame.index, dtype="Int64"),
                ),
                "dataset": ResolvedIdentityTable(
                    entity_name="dataset",
                    frame=dataset_frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=dataset_frame.index),
                    resolved_target_ids=pd.Series([900], index=dataset_frame.index, dtype="Int64"),
                ),
                "analysis_entity": ResolvedIdentityTable(
                    entity_name="analysis_entity",
                    frame=analysis_frame,
                    row_states=pd.Series([ChangeRowState.PENDING_DEPLOYMENT_ID], index=analysis_frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=analysis_frame.index, dtype="Int64"),
                ),
            }
        )
        planned_tables = [
            PlannedTable(
                entity_name=name,
                frame=identity_result.tables[name].frame,
                planned_actions=pd.Series([PlannedRowAction.DEFER_TO_DEPLOYMENT] * len(identity_result.tables[name].frame.index)),
            )
            for name in ("site", "dataset", "analysis_entity")
        ]

        package = build_staging_package(identity_result, planned_tables, self._staging_model(), "public")

        assert package.is_staging is True
        assert package.target_schema == "public"
        assert set(package.tables) == {"dataset", "analysis_entity"}
        assert package.tables["analysis_entity"].frame["dataset_id"].tolist() == [10]
        assert package.tables["analysis_entity"].frame["system_id"].tolist() == [100]
        assert {(mapping.entity_name, mapping.system_id, mapping.target_id) for mapping in package.known_id_mappings} == {
            ("site", 1, 7001),
            ("dataset", 10, 900),
        }

    def test_direct_package_has_no_staging_fields(self):
        """A direct package carries no target schema and no mappings."""
        frame = pd.DataFrame({"sample_taxon_id": [5001], "sample_id": [101], "taxon_id": [9001]})
        identity_result = IdentityResolutionResult(
            tables={
                "sample_taxon": ResolvedIdentityTable(
                    entity_name="sample_taxon",
                    frame=frame,
                    row_states=pd.Series([ChangeRowState.DERIVED_BRIDGE_ROW], index=frame.index),
                    resolved_target_ids=pd.Series([5001], index=frame.index, dtype="Int64"),
                )
            }
        )
        projection_result = TargetProjectionResult(tables={"sample_taxon": ProjectedTable(entity_name="sample_taxon", frame=frame.copy())})
        planned_tables = [
            PlannedTable(
                entity_name="sample_taxon",
                frame=frame,
                planned_actions=pd.Series([PlannedRowAction.EVALUATE_BRIDGE], index=frame.index),
            )
        ]

        package = build_change_request_package(projection_result, identity_result, planned_tables)

        assert package.is_staging is False
        assert not package.known_id_mappings

    def test_direct_fk_is_not_added_to_the_local_mapping_list(self):
        target_model = TargetModel.model_validate(
            {
                "model": {"name": "SEAD Test Model", "version": "0.1.0"},
                "entities": {
                    "site": {"role": "lookup", "public_id": "site_id", "target_table": "tbl_sites"},
                    "location_type": {"role": "lookup", "public_id": "location_type_id", "target_table": "tbl_location_types"},
                    "location": {
                        "role": "fact",
                        "public_id": "location_id",
                        "target_table": "tbl_locations",
                        "foreign_keys": [
                            {"entity": "site", "required": True},
                            {"entity": "location_type", "required": True},
                        ],
                    },
                },
                "constraints": [],
            }
        )
        site_frame = pd.DataFrame({"system_id": [1], "site_id": [7001]})
        location_frame = pd.DataFrame({"system_id": [2], "location_id": [None], "site_id": [1], "location_type_id": [1]})
        identity_result = IdentityResolutionResult(
            tables={
                "site": ResolvedIdentityTable(
                    entity_name="site",
                    frame=site_frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=site_frame.index),
                    resolved_target_ids=pd.Series([7001], index=site_frame.index, dtype="Int64"),
                ),
                "location": ResolvedIdentityTable(
                    entity_name="location",
                    frame=location_frame,
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=location_frame.index),
                    resolved_target_ids=pd.Series([601], index=location_frame.index, dtype="Int64"),
                ),
            }
        )
        planned_tables = [
            PlannedTable(
                entity_name="location",
                frame=location_frame,
                planned_actions=pd.Series([PlannedRowAction.ALLOCATE], index=location_frame.index),
            )
        ]

        package = build_staging_package(
            identity_result,
            planned_tables,
            target_model,
            "public",
            foreign_key_value_sources={"location": {"location_type": "public_id"}},
        )

        assert package.tables["location"].frame["location_type_id"].tolist() == [1]
        assert package.direct_foreign_keys == [DirectForeignKey("location", "location_type", "location_type_id")]
        assert [(item.entity_name, item.system_id, item.target_id) for item in package.known_id_mappings] == [("site", 1, 7001)]


def test_local_only_overrides_keep_per_row_column_presence_and_source_keys():
    source_frame = pd.DataFrame(
        {
            "system_id": [1, 2, 3],
            "site_code": ["A", "B", "C"],
            "site_id": [None, None, None],
        }
    )
    projected_frame = source_frame.copy()
    projected_frame["site_id"] = [101, 102, 103]
    row_states = pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY] * 3, index=source_frame.index)
    identity_result = IdentityResolutionResult(
        tables={
            "site": ResolvedIdentityTable(
                entity_name="site",
                frame=source_frame.copy(),
                row_states=row_states,
                resolved_target_ids=pd.Series([101, 102, 103], index=source_frame.index, dtype="Int64"),
            )
        }
    )
    planned_tables = [
        PlannedTable(
            entity_name="site",
            frame=source_frame,
            planned_actions=pd.Series([PlannedRowAction.ALLOCATE] * 3, index=source_frame.index),
        )
    ]
    owner = LinkOwner(entity_name="site", target_field="site_name")
    approvals = {
        encode_local_key(["site_code"], ["A"]): LocalOnlyApproval(owner=owner, curated_values={"optional_note": "provided"}),
        encode_local_key(["site_code"], ["B"]): LocalOnlyApproval(owner=owner, curated_values={"optional_note": None}),
        encode_local_key(["site_code"], ["C"]): LocalOnlyApproval(owner=owner),
    }

    package = build_change_request_package(
        TargetProjectionResult(tables={"site": ProjectedTable(entity_name="site", frame=projected_frame)}),
        identity_result,
        planned_tables,
        local_key_columns_by_entity={"site": ("site_code",)},
        local_only_approvals={"site": approvals},
    )

    table = package.tables["site"]
    assert table.frame["site_code"].tolist() == ["A", "B", "C"]
    assert table.frame["optional_note"].tolist()[:2] == ["provided", None]
    assert "optional_note" not in source_frame.columns
    assert "optional_note" in table.columns_present_for_row(0)
    assert "optional_note" in table.columns_present_for_row(1)
    assert "optional_note" not in table.columns_present_for_row(2)


class TestTrackedRowUuids:
    """New tracked rows carry the SIMS UUID in both package builders."""

    SIMS_UUID = "11111111-2222-5333-8444-555555555555"

    @staticmethod
    def _model() -> TargetModel:
        return TargetModel.model_validate(
            {
                "model": {"name": "SEAD Test Model", "version": "0.1.0"},
                "entities": {
                    "site": {
                        "role": "fact",
                        "public_id": "site_id",
                        "public_uuid": "site_uuid",
                        "target_table": "tbl_sites",
                        "columns": {"site_name": {}},
                    },
                    "submission": {"role": "fact", "public_id": "submission_id", "target_table": "tbl_submissions"},
                },
                "constraints": [],
            }
        )

    def _identity(
        self, frame: pd.DataFrame, states: list[ChangeRowState], *, submission_state: ChangeRowState = ChangeRowState.EXISTING_ENTITY
    ) -> IdentityResolutionResult:
        submission_frame = pd.DataFrame({"system_id": [1], "submission_id": [None]})
        return IdentityResolutionResult(
            tables={
                "site": ResolvedIdentityTable(
                    entity_name="site",
                    frame=frame,
                    row_states=pd.Series(states, index=frame.index),
                    resolved_target_ids=pd.Series([501] * len(frame.index), index=frame.index, dtype="Int64"),
                    tracked_identity_uuids=pd.Series([self.SIMS_UUID] * len(frame.index), index=frame.index, dtype="object"),
                ),
                "submission": ResolvedIdentityTable(
                    entity_name="submission",
                    frame=submission_frame,
                    row_states=pd.Series([submission_state], index=submission_frame.index),
                    resolved_target_ids=pd.Series([77], index=submission_frame.index, dtype="Int64"),
                ),
            }
        )

    @staticmethod
    def _planned(frame: pd.DataFrame, action: PlannedRowAction, mutable_fields: list[str] | None = None) -> list[PlannedTable]:
        return [
            PlannedTable(
                entity_name="site",
                frame=frame,
                planned_actions=pd.Series([action] * len(frame.index), index=frame.index),
                mutable_fields=mutable_fields,
            )
        ]

    @pytest.mark.parametrize("supplied", [{}, {"site_uuid": ["a-project-value"]}], ids=["no-column", "project-value"])
    @pytest.mark.parametrize("builder", ["direct", "staging"])
    def test_writes_the_sims_uuid_to_a_new_tracked_row(self, builder: str, supplied: dict):
        frame = pd.DataFrame({"system_id": [1], "site_id": [501], **supplied})
        identity = self._identity(frame, [ChangeRowState.NEWLY_ALLOCATED_ENTITY])
        planned = self._planned(frame, PlannedRowAction.ALLOCATE)

        if builder == "staging":
            package = build_staging_package(identity, planned, self._model(), "public")
        else:
            projection = TargetProjectionResult(tables={"site": ProjectedTable(entity_name="site", frame=frame.copy())})
            package = build_change_request_package(projection, identity, planned, target_model=self._model())

        assert package.tables["site"].frame["site_uuid"].tolist() == [self.SIMS_UUID]
        assert package.submission_id == 77

    def test_update_does_not_write_the_uuid_column(self):
        frame = pd.DataFrame(
            {
                "system_id": [1],
                "site_id": [501],
                "site_name": ["New name"],
                "site_name__existing": ["Old name"],
                "site_uuid": ["a-project-value"],
                "site_uuid__existing": ["the-stored-value"],
            }
        )
        identity = self._identity(frame, [ChangeRowState.EXISTING_ENTITY])
        planned = self._planned(frame, PlannedRowAction.UPDATE_EXISTING_CANDIDATE, ["site_name", "site_uuid"])
        projection = TargetProjectionResult(tables={"site": ProjectedTable(entity_name="site", frame=frame.copy())})

        package = build_change_request_package(projection, identity, planned, target_model=self._model())
        artifact = build_deploy_artifact(package, self._model(), SubmissionContext("s", "p", datetime(2026, 1, 1)))

        assert "site_uuid" not in artifact.deploy_sql
        assert "\"site_name\" = 'New name'" in artifact.deploy_sql


class TestTrackedRowDiagnostics:
    """A package that cannot write or record its tracked rows is reported."""

    def test_reports_a_missing_uuid_and_a_missing_submission_id(self):
        frame = pd.DataFrame({"site_id": [501], "site_uuid": [None]})
        package = ChangeRequestPackage(
            tables={
                "site": ChangeRequestTable(
                    name="site", frame=frame, row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=frame.index)
                )
            }
        )

        assert tracked_row_diagnostics(package, TestTrackedRowUuids._model()) == [
            "Entity 'site' row '0' is a new tracked row without a SIMS UUID",
            "Entity 'site' adds tracked rows, but the change request has no submission ID to record them under",
        ]


class TestColumnsOutsideTheTargetModel:
    """Both package builders leave out columns that the target model does not list for the entity."""

    @staticmethod
    def _model() -> TargetModel:
        return TargetModel.model_validate(
            {
                "model": {"name": "SEAD Test Model", "version": "0.1.0"},
                "entities": {
                    "genus": {"role": "classifier", "public_id": "genus_id", "target_table": "tbl_genera"},
                    "region": {"role": "lookup", "public_id": "region_id", "target_table": "tbl_regions"},
                    "taxa": {
                        "role": "classifier",
                        "public_id": "taxon_id",
                        "public_uuid": "taxon_uuid",
                        "target_table": "tbl_taxa",
                        "columns": {"species": {"type": "string"}, "notes": {"type": "string"}},
                        "foreign_keys": [{"entity": "genus"}, {"entity": "region", "via": "taxa_region"}],
                    },
                },
            }
        )

    def _build(
        self,
        builder: str,
        frame: pd.DataFrame,
        *,
        action: PlannedRowAction = PlannedRowAction.ALLOCATE,
        state: ChangeRowState = ChangeRowState.NEWLY_ALLOCATED_ENTITY,
        approvals: dict[str, LocalOnlyApproval] | None = None,
    ) -> ChangeRequestPackage:
        identity = IdentityResolutionResult(
            tables={
                "taxa": ResolvedIdentityTable(
                    entity_name="taxa",
                    frame=frame,
                    row_states=pd.Series([state] * len(frame.index), index=frame.index),
                    resolved_target_ids=frame["taxon_id"].astype("Int64"),
                    tracked_identity_uuids=pd.Series(["a-sims-uuid"] * len(frame.index), index=frame.index, dtype="object"),
                )
            }
        )
        planned = [
            PlannedTable(
                entity_name="taxa",
                frame=frame,
                planned_actions=pd.Series([action] * len(frame.index), index=frame.index),
                mutable_fields=None,
            )
        ]
        curation: dict = {"local_key_columns_by_entity": {"taxa": ("pcode",)}, "local_only_approvals": {"taxa": approvals or {}}}
        if builder == "staging":
            return build_staging_package(identity, planned, self._model(), "public", **curation)
        projection = TargetProjectionResult(tables={"taxa": ProjectedTable(entity_name="taxa", frame=frame.copy())})
        return build_change_request_package(projection, identity, planned, target_model=self._model(), **curation)

    @pytest.mark.parametrize("builder", ["direct", "staging"])
    def test_keeps_model_columns_and_reports_the_rest(self, builder: str):
        frame = pd.DataFrame(
            {
                "system_id": [1],
                "taxon_id": [501],
                "genus_id": [7],
                "species": ["sp."],
                "pcode": ["ARNE"],
                "helper_id": [3],
                "_row_note": ["internal"],
            }
        )

        package = self._build(builder, frame)

        assert set(package.tables["taxa"].frame.columns) == {"system_id", "taxon_id", "genus_id", "species", "taxon_uuid", "_row_note"}
        assert package.skipped_columns == {"taxa": ["pcode", "helper_id"]}
        assert "pcode" in frame.columns

    @pytest.mark.parametrize("builder", ["direct", "staging"])
    def test_skips_the_column_of_a_link_that_goes_through_a_bridge_table(self, builder: str):
        frame = pd.DataFrame({"system_id": [1], "taxon_id": [501], "region_id": [4], "pcode": ["ARNE"]})

        package = self._build(builder, frame)

        assert "region_id" not in package.tables["taxa"].frame.columns
        assert package.skipped_columns == {"taxa": ["region_id", "pcode"]}

    @pytest.mark.parametrize("builder", ["direct", "staging"])
    def test_a_skipped_key_column_still_selects_the_curated_values(self, builder: str):
        frame = pd.DataFrame({"system_id": [1], "taxon_id": [501], "species": ["sp."], "pcode": ["ARNE"]})
        approval = LocalOnlyApproval(
            owner=LinkOwner(entity_name="taxa", target_field="species"), curated_values={"notes": "checked", "unknown": "x"}
        )

        package = self._build(builder, frame, approvals={encode_local_key(["pcode"], ["ARNE"]): approval})

        assert package.tables["taxa"].frame["notes"].tolist() == ["checked"]
        assert package.skipped_columns == {"taxa": ["pcode", "unknown"]}

    def test_an_update_keeps_the_stored_values_and_does_not_set_a_skipped_column(self):
        frame = pd.DataFrame(
            {
                "system_id": [1],
                "taxon_id": [501],
                "species": ["new"],
                "species__existing": ["old"],
                "pcode": ["ARNE"],
                "pcode__existing": ["ARNI"],
            }
        )

        package = self._build("direct", frame, action=PlannedRowAction.UPDATE_EXISTING_CANDIDATE, state=ChangeRowState.EXISTING_ENTITY)
        artifact = build_deploy_artifact(package, self._model(), SubmissionContext("s", "p", datetime(2026, 1, 1)))

        assert "\"species\" = 'new'" in artifact.deploy_sql
        assert "pcode" not in artifact.deploy_sql

    def test_reports_nothing_when_every_column_is_in_the_model(self):
        package = self._build("direct", pd.DataFrame({"system_id": [1], "taxon_id": [501], "species": ["sp."]}))

        assert not package.skipped_columns


@pytest.mark.parametrize("builder", ["direct", "staging"])
@pytest.mark.parametrize(("entity", "public_id"), [("dendro_date", "dendro_date_id"), ("analysis_entity_age", "analysis_entity_age_id")])
def test_generated_age_range_is_not_written(builder: str, entity: str, public_id: str) -> None:
    path = Path(__file__).resolve().parents[3] / "resources" / "target_models" / "sead_standard_model.yml"
    model = TargetModel.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    frame = pd.DataFrame({"system_id": [1], public_id: [501], "age_older": [20], "age_younger": [10], "age_range": ["[20,10]"]})
    resolved = ResolvedIdentityTable(
        entity_name=entity,
        frame=frame,
        row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY]),
        resolved_target_ids=pd.Series([501], dtype="Int64"),
    )
    identity = IdentityResolutionResult(tables={entity: resolved})
    planned = [
        PlannedTable(
            entity_name=entity,
            frame=frame,
            planned_actions=pd.Series([PlannedRowAction.ALLOCATE]),
        )
    ]

    if builder == "staging":
        package = build_staging_package(identity, planned, model, "public")
    else:
        projection = TargetProjectionResult(tables={entity: ProjectedTable(entity_name=entity, frame=frame.copy())})
        package = build_change_request_package(projection, identity, planned, target_model=model)
        artifact = build_deploy_artifact(package, model, SubmissionContext("s", "p", datetime(2026, 1, 1)))
        assert '"age_range"' not in artifact.deploy_sql
        assert '"age_older"' in artifact.deploy_sql
        assert '"age_younger"' in artifact.deploy_sql

    assert "age_range" not in package.tables[entity].frame.columns
    assert {"age_older", "age_younger"} <= set(package.tables[entity].frame.columns)
    assert package.skipped_columns == {entity: ["age_range"]}


@pytest.mark.parametrize("builder", ["direct", "staging"])
def test_site_preservation_status_keeps_author_reference_without_contact_fk(builder: str) -> None:
    path = Path(__file__).resolve().parents[3] / "resources" / "target_models" / "sead_standard_model.yml"
    model = TargetModel.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    entity = "site_preservation_status"
    frame = pd.DataFrame(
        {"system_id": [1], "site_preservation_status_id": [501], "site_id": [7], "assessment_author_contact_id": [12], "contact_id": [12]}
    )
    resolved = ResolvedIdentityTable(
        entity_name=entity,
        frame=frame,
        row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY]),
        resolved_target_ids=pd.Series([501], dtype="Int64"),
    )
    identity = IdentityResolutionResult(tables={entity: resolved})
    planned = [PlannedTable(entity_name=entity, frame=frame, planned_actions=pd.Series([PlannedRowAction.ALLOCATE]))]

    if builder == "staging":
        package = build_staging_package(identity, planned, model, "public")
    else:
        projection = TargetProjectionResult(tables={entity: ProjectedTable(entity_name=entity, frame=frame.copy())})
        package = build_change_request_package(projection, identity, planned, target_model=model)
        artifact = build_deploy_artifact(package, model, SubmissionContext("s", "p", datetime(2026, 1, 1)))
        insert = next(statement for statement in artifact.statements if statement.startswith('INSERT INTO "tbl_site_preservation_status"'))
        assert '"assessment_author_contact_id"' in insert
        assert '"contact_id"' not in insert
        assert 'FROM "tbl_contacts" AS target WHERE target."contact_id" = referenced."assessment_author_contact_id"' in artifact.deploy_sql

    assert model.entities[entity].columns["assessment_author_contact_id"].reference_entity == "contact"
    assert package.tables[entity].frame["assessment_author_contact_id"].tolist() == [12]
    assert "contact_id" not in package.tables[entity].frame.columns
    assert package.skipped_columns == {entity: ["contact_id"]}
