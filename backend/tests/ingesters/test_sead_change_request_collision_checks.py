"""Tests for SEAD change request target-side collision checks."""

import pandas as pd
import psycopg
import pytest

from ingesters.sead_change_request import ChangeRowState, PlannedRowAction, check_projected_collisions
from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRequestTable,
    IdentityResolutionResult,
    PlannedTable,
    ProjectedTable,
    ResolvedIdentityTable,
    TargetProjectionResult,
)
from ingesters.sead_change_request.staging_eligibility import PendingDeploymentMap
from src.reconciliation.mapping_model import LinkOwner, LocalOnlyApproval, encode_local_key
from src.target_model.models import TargetModel


def minimal_target_model(**extra_entities: dict) -> TargetModel:
    return TargetModel.model_validate(
        {
            "model": {"name": "SEAD Test Model", "version": "0.1.0"},
            "entities": extra_entities,
            "constraints": [],
        }
    )


class FakeCollisionChecker:
    """Minimal async collision checker for pure ingester tests."""

    def __init__(
        self,
        *,
        target_ids: set[tuple[str, str, int]] | None = None,
        rows: set[tuple[str, tuple[tuple[str, object], ...]]] | None = None,
        row_error: Exception | None = None,
    ) -> None:
        self.target_ids = target_ids or set()
        self.rows = rows or set()
        self.row_error = row_error
        self.row_calls: list[tuple[str, dict[str, object]]] = []

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool:
        return (table_name, public_id_column, target_id) in self.target_ids

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        self.row_calls.append((table_name, filters.copy()))
        if self.row_error is not None:
            raise self.row_error
        return (table_name, tuple(sorted(filters.items()))) in self.rows


class TestCheckProjectedCollisions:
    """Tests for MVP Delivery target-side collision checks."""

    @pytest.mark.asyncio
    async def test_reports_entity_target_id_collision(self):
        frame = pd.DataFrame({"system_id": [1], "sample_id": [501], "sample_name": ["A"]})
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([501], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(tables={"sample": ProjectedTable(entity_name="sample", frame=frame.copy())})

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(sample={"role": "fact", "public_id": "sample_id", "target_table": "tbl_sample"}),
            FakeCollisionChecker(target_ids={("tbl_sample", "sample_id", 501)}),
        )

        assert result.has_conflicts is True
        assert result.diagnostics == ["Entity 'sample' row '0' collides with existing target ID 501 in 'tbl_sample.sample_id'"]

    @pytest.mark.asyncio
    async def test_bridge_with_a_parent_is_checked_for_unique_set_and_target_id_collisions(self):
        frame = pd.DataFrame({"site_location_id": [5001], "site_id": [101], "location_id": [9001]})
        identity_result = IdentityResolutionResult(
            tables={
                "site_location": ResolvedIdentityTable(
                    entity_name="site_location",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([5001], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(
            tables={"site_location": ProjectedTable(entity_name="site_location", frame=frame.copy())}
        )

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(
                site={"role": "lookup", "public_id": "site_id"},
                site_location={
                    "role": "bridge",
                    "aggregate_parent": "site",
                    "public_id": "site_location_id",
                    "unique_sets": [["site_id", "location_id"]],
                },
            ),
            FakeCollisionChecker(
                target_ids={("site_location", "site_location_id", 5001)},
                rows={("site_location", (("location_id", 9001), ("site_id", 101)))},
            ),
        )

        assert result.diagnostics == [
            "Bridge entity 'site_location' row '0' collides with an existing "
            "target row in 'site_location' on unique_set ['site_id', 'location_id']",
            "Entity 'site_location' row '0' collides with existing target ID 5001 in 'site_location.site_location_id'",
        ]

    @pytest.mark.asyncio
    async def test_reports_bridge_unique_set_collision(self):
        frame = pd.DataFrame({"sample_taxon_id": [5001], "sample_id": [101], "taxon_id": [9001]})
        identity_result = IdentityResolutionResult(
            tables={
                "sample_taxon": ResolvedIdentityTable(
                    entity_name="sample_taxon",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.DERIVED_BRIDGE_ROW], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([5001], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(tables={"sample_taxon": ProjectedTable(entity_name="sample_taxon", frame=frame.copy())})

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(sample_taxon={"role": "bridge", "unique_sets": [["sample_id", "taxon_id"]]}),
            FakeCollisionChecker(rows={("sample_taxon", (("sample_id", 101), ("taxon_id", 9001)))}),
        )

        assert result.has_conflicts is True
        assert result.diagnostics == [
            "Bridge entity 'sample_taxon' row '0' collides with an existing "
            "target row in 'sample_taxon' on unique_set ['sample_id', 'taxon_id']"
        ]

    @pytest.mark.asyncio
    async def test_reports_missing_bridge_uniqueness_metadata(self):
        frame = pd.DataFrame({"sample_taxon_id": [5001], "sample_id": [101], "taxon_id": [9001]})
        identity_result = IdentityResolutionResult(
            tables={
                "sample_taxon": ResolvedIdentityTable(
                    entity_name="sample_taxon",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.DERIVED_BRIDGE_ROW], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([5001], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(tables={"sample_taxon": ProjectedTable(entity_name="sample_taxon", frame=frame.copy())})

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(sample_taxon={"role": "bridge"}),
            FakeCollisionChecker(),
        )

        assert result.has_conflicts is True
        assert result.diagnostics == ["Bridge entity 'sample_taxon' cannot run collision checks because unique_sets metadata is missing"]

    @pytest.mark.asyncio
    async def test_tracked_allocated_bridge_checks_its_public_id(self):
        frame = pd.DataFrame({"analysis_entity_id": [223430], "physical_sample_id": [63876], "dataset_id": [91925]})
        identity_result = IdentityResolutionResult(
            tables={
                "analysis_entity": ResolvedIdentityTable(
                    entity_name="analysis_entity",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY], index=frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([223430], index=frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )
        projection_result = TargetProjectionResult(
            tables={"analysis_entity": ProjectedTable(entity_name="analysis_entity", frame=frame.copy())}
        )

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(
                analysis_entity={
                    "role": "bridge",
                    "identity_tracking": "tracked",
                    "reconciliation": "allocate",
                    "public_id": "analysis_entity_id",
                    "target_table": "tbl_analysis_entities",
                }
            ),
            FakeCollisionChecker(target_ids={("tbl_analysis_entities", "analysis_entity_id", 223430)}),
        )

        assert result.has_conflicts is True
        assert result.diagnostics == [
            "Entity 'analysis_entity' row '0' collides with existing target ID 223430 in 'tbl_analysis_entities.analysis_entity_id'"
        ]


class TestPendingDeploymentCollisions:
    """Collision checks defer values that only exist after deployment."""

    @pytest.mark.asyncio
    async def test_pending_rows_are_deferred(self):
        """A row with a pending target ID is not checked for an ID collision."""
        frame = pd.DataFrame({"system_id": [1], "analysis_entity_id": [None]})
        identity_result = IdentityResolutionResult(
            tables={
                "analysis_entity": ResolvedIdentityTable(
                    entity_name="analysis_entity",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.PENDING_DEPLOYMENT_ID], index=frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=frame.index, dtype="Int64"),
                )
            }
        )
        projection_result = TargetProjectionResult(
            tables={"analysis_entity": ProjectedTable(entity_name="analysis_entity", frame=frame.copy())}
        )
        pending = PendingDeploymentMap(pending_row_mask={"analysis_entity": pd.Series([True], index=frame.index)})

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(
                analysis_entity={"role": "fact", "public_id": "analysis_entity_id", "target_table": "tbl_analysis_entities"}
            ),
            FakeCollisionChecker(),
            pending=pending,
        )

        assert result.has_conflicts is False

    @pytest.mark.asyncio
    async def test_bridge_set_with_a_pending_foreign_key_is_deferred(self):
        """An incomplete set caused only by a pending foreign key waits for deployment."""
        frame = pd.DataFrame({"system_id": [1], "abundance_id": [None], "identification_level_id": [9]})
        identity_result = IdentityResolutionResult(
            tables={
                "abundance_ident_level": ResolvedIdentityTable(
                    entity_name="abundance_ident_level",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.DERIVED_BRIDGE_ROW], index=frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=frame.index, dtype="Int64"),
                )
            }
        )
        projection_result = TargetProjectionResult(
            tables={"abundance_ident_level": ProjectedTable(entity_name="abundance_ident_level", frame=frame.copy())}
        )
        pending = PendingDeploymentMap(pending_fk_mask={"abundance_ident_level": {"abundance_id": pd.Series([True], index=frame.index)}})

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(
                abundance_ident_level={
                    "role": "bridge",
                    "public_id": "abundance_ident_level_id",
                    "target_table": "tbl_abundance_ident_levels",
                    "unique_sets": [["abundance_id", "identification_level_id"]],
                }
            ),
            FakeCollisionChecker(),
            pending=pending,
        )

        assert result.has_conflicts is False

    @pytest.mark.asyncio
    async def test_missing_unique_sets_metadata_is_still_reported(self):
        """Deferral does not hide a missing unique_sets declaration."""
        frame = pd.DataFrame({"system_id": [1], "abundance_id": [None], "identification_level_id": [9]})
        identity_result = IdentityResolutionResult(
            tables={
                "abundance_ident_level": ResolvedIdentityTable(
                    entity_name="abundance_ident_level",
                    frame=frame.copy(),
                    row_states=pd.Series([ChangeRowState.DERIVED_BRIDGE_ROW], index=frame.index),
                    resolved_target_ids=pd.Series([pd.NA], index=frame.index, dtype="Int64"),
                )
            }
        )
        projection_result = TargetProjectionResult(
            tables={"abundance_ident_level": ProjectedTable(entity_name="abundance_ident_level", frame=frame.copy())}
        )

        result = await check_projected_collisions(
            projection_result,
            identity_result,
            minimal_target_model(
                abundance_ident_level={
                    "role": "bridge",
                    "public_id": "abundance_ident_level_id",
                    "target_table": "tbl_abundance_ident_levels",
                }
            ),
            FakeCollisionChecker(),
            pending=PendingDeploymentMap(),
        )

        assert result.diagnostics == [
            "Bridge entity 'abundance_ident_level' cannot run collision checks because unique_sets metadata is missing"
        ]


def _approved_new_collision_inputs(
    *,
    local_method_ids: list[int],
    projected_method_ids: list[int | None],
    item_names: list[str],
    row_state: ChangeRowState = ChangeRowState.NEWLY_ALLOCATED_ENTITY,
    target_schema: str | None = None,
):
    source_frame = pd.DataFrame(
        {
            "system_id": [index + 1 for index in range(len(item_names))],
            "local_code": [chr(ord("A") + index) for index in range(len(item_names))],
            "method_id": local_method_ids,
            "item_name": [f"source-{name}" for name in item_names],
        }
    )
    projected_frame = pd.DataFrame(
        {
            "system_id": source_frame["system_id"],
            "item_id": [901 + index for index in range(len(item_names))],
            "method_id": projected_method_ids,
            "item_name": item_names,
        }
    )
    row_states = pd.Series([row_state] * len(item_names), index=source_frame.index)
    approvals = {
        encode_local_key(["local_code"], [source_frame.at[index, "local_code"]]): LocalOnlyApproval(
            owner=LinkOwner(entity_name="item", target_field="item_name"),
            curated_values={"item_name": item_names[index]},
        )
        for index in source_frame.index
    }
    package_table = ChangeRequestTable(
        name="item",
        frame=pd.DataFrame(
            {
                "system_id": source_frame["system_id"],
                "item_id": projected_frame["item_id"],
                "method_id": local_method_ids,
                "item_name": item_names,
            }
        ),
        row_states=row_states.copy(),
    )
    package = ChangeRequestPackage(tables={"item": package_table}, target_schema=target_schema)
    identity_result = IdentityResolutionResult(
        tables={
            "item": ResolvedIdentityTable(
                entity_name="item",
                frame=source_frame.copy(),
                row_states=row_states.copy(),
                resolved_target_ids=pd.Series(projected_frame["item_id"], index=source_frame.index, dtype="Int64"),
            )
        }
    )
    projection_result = TargetProjectionResult(tables={"item": ProjectedTable(entity_name="item", frame=projected_frame)})
    planned_tables = [
        PlannedTable(
            entity_name="item",
            frame=source_frame,
            planned_actions=pd.Series([PlannedRowAction.ALLOCATE] * len(item_names), index=source_frame.index),
        )
    ]
    target_model = minimal_target_model(
        method={"role": "lookup", "public_id": "method_id", "target_table": "tbl_methods"},
        item={
            "role": "fact",
            "identity_tracking": "reconciled",
            "reconciliation": "allocate",
            "public_id": "item_id",
            "target_table": "tbl_items",
            "foreign_keys": [{"entity": "method", "required": True}],
            "unique_sets": [["method_id", "item_name"]],
            "columns": {
                "item_id": {"type": "integer"},
                "method_id": {"type": "integer"},
                "item_name": {"type": "string"},
            },
        },
    )
    return (
        projection_result,
        identity_result,
        target_model,
        package,
        planned_tables,
        {"item": ("local_code",)},
        {"item": approvals},
    )


class TestApprovedNewUniqueSetCollisions:
    @pytest.mark.asyncio
    async def test_checks_projected_curated_values_in_the_package_schema(self):
        inputs = _approved_new_collision_inputs(
            local_method_ids=[10],
            projected_method_ids=[501],
            item_names=["curated"],
            target_schema="sandbox",
        )
        checker = FakeCollisionChecker(rows={("sandbox.tbl_items", (("item_name", "curated"), ("method_id", 501)))})

        result = await check_projected_collisions(
            *inputs[:3],
            checker,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals=inputs[6],
        )

        assert result.has_conflicts
        assert "business key {local_code='A'}" in result.diagnostics[0]
        assert "'sandbox.tbl_items'" in result.diagnostics[0]
        assert "['method_id', 'item_name']" in result.diagnostics[0]
        assert checker.row_calls == [("sandbox.tbl_items", {"method_id": 501, "item_name": "curated"})]

    @pytest.mark.asyncio
    async def test_reports_same_batch_duplicates_after_fk_projection(self):
        inputs = _approved_new_collision_inputs(
            local_method_ids=[10, 11],
            projected_method_ids=[501, 501],
            item_names=["same", "same"],
        )
        checker = FakeCollisionChecker()

        result = await check_projected_collisions(
            *inputs[:3],
            checker,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals=inputs[6],
        )

        assert result.has_conflicts
        assert len(result.diagnostics) == 1
        assert "business key {local_code='A'}" in result.diagnostics[0]
        assert "business key {local_code='B'}" in result.diagnostics[0]
        assert checker.row_calls == [("tbl_items", {"method_id": 501, "item_name": "same"})]

    @pytest.mark.asyncio
    async def test_reports_missing_or_failing_checker_for_checkable_sets(self):
        inputs = _approved_new_collision_inputs(
            local_method_ids=[10],
            projected_method_ids=[501],
            item_names=["curated"],
        )

        missing_result = await check_projected_collisions(
            *inputs[:3],
            None,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals=inputs[6],
        )
        failing_checker = FakeCollisionChecker(row_error=psycopg.OperationalError("database unavailable"))
        failing_result = await check_projected_collisions(
            *inputs[:3],
            failing_checker,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals=inputs[6],
        )

        assert "checker is unavailable" in missing_result.diagnostics[0]
        assert "database unavailable" in failing_result.diagnostics[0]

    @pytest.mark.asyncio
    async def test_defers_a_unique_set_with_a_pending_staging_fk(self):
        inputs = _approved_new_collision_inputs(
            local_method_ids=[10],
            projected_method_ids=[None],
            item_names=["curated"],
            row_state=ChangeRowState.PENDING_DEPLOYMENT_ID,
            target_schema="sandbox",
        )
        pending = PendingDeploymentMap(
            pending_row_mask={"item": pd.Series([True], index=[0])},
            pending_fk_mask={"item": {"method_id": pd.Series([True], index=[0])}},
        )
        checker = FakeCollisionChecker()

        result = await check_projected_collisions(
            *inputs[:3],
            checker,
            pending=pending,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals=inputs[6],
        )

        assert result.has_conflicts is False
        assert not checker.row_calls

    @pytest.mark.asyncio
    async def test_does_not_require_checker_without_a_local_only_approval(self):
        inputs = _approved_new_collision_inputs(
            local_method_ids=[10],
            projected_method_ids=[501],
            item_names=["source"],
        )

        result = await check_projected_collisions(
            *inputs[:3],
            None,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals={"item": {}},
        )

        assert result.has_conflicts is False

    @pytest.mark.asyncio
    async def test_does_not_probe_a_partial_unique_set_when_a_column_was_omitted(self):
        inputs = _approved_new_collision_inputs(
            local_method_ids=[10],
            projected_method_ids=[501],
            item_names=["curated"],
        )
        package_table = inputs[3].tables["item"]
        package_table.frame["optional_note"] = None
        package_table.row_column_presence = {0: frozenset(column for column in package_table.frame.columns if column != "optional_note")}
        inputs[2].entities["item"].unique_sets = [["method_id", "item_name", "optional_note"]]

        result = await check_projected_collisions(
            *inputs[:3],
            None,
            change_package=inputs[3],
            planned_tables=inputs[4],
            local_key_columns_by_entity=inputs[5],
            local_only_approvals=inputs[6],
        )

        assert result.has_conflicts is False
