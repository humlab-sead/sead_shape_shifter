"""Tests for SEAD change request identity work partitioning."""

import pandas as pd

from ingesters.sead_change_request import PlannedRowAction, PlannedTable, build_identity_work_plan


class TestBuildIdentityWorkPlan:
    """Tests for partitioning planned rows into identity work queues."""

    def test_partitions_rows_by_planned_action(self):
        """Rows should be split into the MVP Delivery queues without re-deriving actions."""
        sample_frame = pd.DataFrame({"sample_id": [1, None], "sample_name": ["A", "B"]})
        sample_actions = pd.Series(
            [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.ALLOCATE],
            index=sample_frame.index,
            name="_planned_action",
        )
        classifier_frame = pd.DataFrame({"class_id": [None], "name": ["class-a"]})
        classifier_actions = pd.Series([PlannedRowAction.BLOCK_RECONCILIATION], index=classifier_frame.index, name="_planned_action")
        bridge_frame = pd.DataFrame({"sample_id": [1], "taxon_id": [2]})
        bridge_actions = pd.Series([PlannedRowAction.EVALUATE_BRIDGE], index=bridge_frame.index, name="_planned_action")

        work_plan = build_identity_work_plan(
            [
                PlannedTable(entity_name="sample", frame=sample_frame, planned_actions=sample_actions),
                PlannedTable(entity_name="abundance_class", frame=classifier_frame, planned_actions=classifier_actions),
                PlannedTable(entity_name="sample_taxon", frame=bridge_frame, planned_actions=bridge_actions),
            ]
        )

        assert work_plan.total_existing_rows == 1
        assert work_plan.total_allocation_rows == 1
        assert work_plan.total_blocked_reconciliation_rows == 1
        assert work_plan.total_bridge_rows == 1
        assert work_plan.existing_rows["sample"]["sample_name"].tolist() == ["A"]
        assert work_plan.allocation_rows["sample"]["sample_name"].tolist() == ["B"]
        assert work_plan.blocked_reconciliation_rows["abundance_class"]["name"].tolist() == ["class-a"]
        assert work_plan.bridge_rows["sample_taxon"]["taxon_id"].tolist() == [2]

    def test_partitions_phase3_existing_row_update_queues(self):
        """Existing-row update candidates and blocked rows should have dedicated Issue 3A queues."""
        sample_frame = pd.DataFrame({"sample_id": [101, 102], "sample_name": ["A", "B"]})
        sample_actions = pd.Series(
            [PlannedRowAction.UPDATE_EXISTING_CANDIDATE, PlannedRowAction.BLOCK_EXISTING_UPDATE],
            index=sample_frame.index,
            name="_planned_action",
        )

        work_plan = build_identity_work_plan(
            [
                PlannedTable(entity_name="sample", frame=sample_frame, planned_actions=sample_actions),
            ]
        )

        assert work_plan.total_update_candidate_rows == 1
        assert work_plan.total_blocked_existing_update_rows == 1
        assert work_plan.update_candidate_rows["sample"]["sample_id"].tolist() == [101]
        assert work_plan.blocked_existing_update_rows["sample"]["sample_id"].tolist() == [102]

    def test_partitions_child_rows_into_inherit_queue(self):
        """Child rows should be grouped into the aggregate-inheritance queue, not allocation."""
        frame = pd.DataFrame({"sample_dimension_id": [None], "sample_id": [10]})
        actions = pd.Series([PlannedRowAction.INHERIT_AGGREGATE], index=frame.index, name="_planned_action")

        work_plan = build_identity_work_plan([PlannedTable(entity_name="sample_dimension", frame=frame, planned_actions=actions)])

        assert work_plan.total_inherit_rows == 1
        assert work_plan.total_allocation_rows == 0
        assert work_plan.inherit_rows["sample_dimension"]["sample_id"].tolist() == [10]

    def test_group_children_have_their_own_queue(self):
        """Grouped children must not replace their parent in the allocation queue."""
        frame = pd.DataFrame({"feature_type_id": [None, None], "feature_type_name": ["P", "C"]})
        actions = pd.Series([PlannedRowAction.ALLOCATE, PlannedRowAction.SHARE_PARENT_IDENTITY], index=frame.index)

        work_plan = build_identity_work_plan([PlannedTable(entity_name="feature_type", frame=frame, planned_actions=actions)])

        assert work_plan.allocation_rows["feature_type"]["feature_type_name"].tolist() == ["P"]
        assert work_plan.group_child_rows["feature_type"]["feature_type_name"].tolist() == ["C"]
        assert work_plan.total_group_child_rows == 1
