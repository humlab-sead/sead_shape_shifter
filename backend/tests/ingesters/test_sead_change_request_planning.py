"""Tests for SEAD change request row planning."""

from typing import Literal

import numpy as np
import pandas as pd
import pytest

from ingesters.sead_change_request import PlannedRowAction, plan_table
from ingesters.sead_change_request.contracts import (
    ChangeRowState,
    IdentityResolutionResult,
    ResolvedIdentityTable,
    classify_submission_outcomes,
)
from ingesters.sead_change_request.planning import staging_scope_errors
from src.reconciliation.mapping_model import encode_local_key
from src.target_model.effective_identity import apply_identity_overrides
from src.target_model.models import EntitySpec, TargetModel


class TestPlanTable:
    """Tests for deterministic MVP Delivery work planning."""

    def test_fact_rows_split_between_reference_and_allocate(self):
        """Fact rows should use public_id presence to separate reference-only rows from allocation candidates."""
        frame = pd.DataFrame(
            {
                "sample_id": [101, None, "", 104],
                "sample_name": ["A", "B", "C", "D"],
            }
        )
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        plan = plan_table("sample", frame, entity_spec)

        assert not plan.diagnostics
        assert plan.planned_actions.tolist() == [
            PlannedRowAction.REFERENCE_EXISTING,
            PlannedRowAction.ALLOCATE,
            PlannedRowAction.ALLOCATE,
            PlannedRowAction.REFERENCE_EXISTING,
        ]

    def test_project_override_keeps_existing_ids_as_references_and_allocates_blank_ids(self):
        target_model = TargetModel.model_validate(
            {
                "model": {"name": "SEAD Test Model", "version": "0.1.0"},
                "entities": {
                    "sample": {
                        "role": "lookup",
                        "identity_tracking": "reconciled",
                        "reconciliation": "reconcile-exact",
                        "public_id": "sample_id",
                        "public_uuid": "sample_uuid",
                        "target_table": "tbl_samples",
                    }
                },
            }
        )
        effective_model = apply_identity_overrides(
            target_model,
            {"sample": {"identity_tracking": "tracked", "reconciliation": "allocate"}},
        )
        frame = pd.DataFrame(
            {
                "sample_id": pd.Series([101, None], dtype=object),
                "sample_name": ["Existing sample", "New sample"],
            }
        )

        plan = plan_table("sample", frame, effective_model.entities["sample"])

        assert plan.planned_actions.tolist() == [
            PlannedRowAction.REFERENCE_EXISTING,
            PlannedRowAction.ALLOCATE,
        ]
        assert plan.frame.loc[0, "sample_id"] == 101

    def test_classifier_rows_without_approval_plan_for_a_block(self):
        """Classifier rows without public_id must not select reconciliation candidates."""
        frame = pd.DataFrame({"class_id": [None, ""], "name": ["A", "B"]})
        entity_spec = EntitySpec(role="classifier", public_id="class_id")

        plan = plan_table("abundance_class", frame, entity_spec)

        assert plan.planned_actions.tolist() == [
            PlannedRowAction.BLOCK_RECONCILIATION,
            PlannedRowAction.BLOCK_RECONCILIATION,
        ]
        assert set(plan.blocked_row_reasons) == {0, 1}

    def test_database_sequence_public_ids_plan_for_target_reservation(self):
        """Explicitly non-tracked entities can reserve public IDs from a database sequence."""
        frame = pd.DataFrame({"submission_id": [None], "submission_name": ["Submission A"]})
        entity_spec = EntitySpec(
            role="fact",
            public_id="submission_id",
            public_id_generation="database_sequence",
            target_table="tbl_submissions",
            identity_tracking="derived",
            reconciliation="derive",
        )

        plan = plan_table("submission", frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.RESERVE_DATABASE_ID]
        assert not plan.diagnostics

    def test_database_sequence_public_id_requires_target_table(self):
        """Database sequence allocation must fail planning when the target table is unknown."""
        frame = pd.DataFrame({"submission_id": [None]})
        entity_spec = EntitySpec(
            role="fact",
            public_id="submission_id",
            public_id_generation="database_sequence",
            identity_tracking="derived",
            reconciliation="derive",
        )

        with pytest.raises(ValueError, match="has no target_table"):
            plan_table("submission", frame, entity_spec)

    @pytest.mark.parametrize("identity_tracking", [None, "tracked"])
    def test_database_sequence_requires_explicit_non_tracked_identity(self, identity_tracking):
        """Tracked and implicitly tracked entities must use SIMS rather than a target sequence."""
        frame = pd.DataFrame({"submission_id": [None]})
        entity_spec = EntitySpec(
            role="fact",
            public_id="submission_id",
            public_id_generation="database_sequence",
            target_table="tbl_submissions",
            identity_tracking=identity_tracking,
        )

        with pytest.raises(ValueError, match="must explicitly declare a non-tracked identity_tracking value"):
            plan_table("submission", frame, entity_spec)

    def test_fact_rows_treat_numpy_missing_public_ids_as_missing(self):
        """NumPy-backed missing public_id values should not be treated as existing references."""
        frame = pd.DataFrame(
            {
                "sample_id": pd.Series([np.int64(101), np.float64(np.nan), np.int64(104)], dtype="object"),
                "sample_name": ["A", "B", "C"],
            }
        )
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        plan = plan_table("sample", frame, entity_spec)

        assert plan.planned_actions.tolist() == [
            PlannedRowAction.REFERENCE_EXISTING,
            PlannedRowAction.ALLOCATE,
            PlannedRowAction.REFERENCE_EXISTING,
        ]

    def test_bridge_rows_plan_for_bridge_evaluation(self):
        """Bridge rows should be evaluated independently from public_id presence."""
        frame = pd.DataFrame({"sample_id": [1], "taxon_id": [2]})
        entity_spec = EntitySpec(role="bridge", unique_sets=[["sample_id", "taxon_id"]])

        plan = plan_table("sample_taxon", frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.EVALUATE_BRIDGE]
        assert not plan.diagnostics

    @pytest.mark.parametrize(
        ("entity_name", "entity_spec", "frame"),
        [
            (
                "dataset",
                EntitySpec(
                    role="lookup",
                    public_id="dataset_id",
                    identity_tracking="tracked",
                    reconciliation="allocate",
                ),
                pd.DataFrame({"dataset_id": [None], "dataset_name": ["New dataset"]}),
            ),
            (
                "analysis_entity",
                EntitySpec(
                    role="bridge",
                    public_id="analysis_entity_id",
                    identity_tracking="tracked",
                    reconciliation="allocate",
                ),
                pd.DataFrame(
                    {
                        "analysis_entity_id": [None],
                        "physical_sample_id": [10],
                        "dataset_id": [20],
                    }
                ),
            ),
        ],
    )
    def test_tracked_allocations_are_not_routed_by_entity_role(self, entity_name, entity_spec, frame):
        """Tracked entities explicitly marked for allocation use SIMS even when their role is bridge."""
        plan = plan_table(entity_name, frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.ALLOCATE]
        assert not plan.diagnostics

    def test_lookup_rows_without_approval_are_blocked(self):
        """A lookup entity missing its public ID must not allocate without an exported approval."""
        frame = pd.DataFrame({"site_id": [None], "site_name": ["Nordic Site"]})
        entity_spec = EntitySpec(role="lookup", public_id="site_id")

        plan = plan_table("site", frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.BLOCK_RECONCILIATION]
        assert "No exported local-only approval" in plan.blocked_row_reasons[0]
        assert not plan.diagnostics

    @pytest.mark.parametrize(
        ("mode", "approved", "expected_action"),
        [
            ("reconcile-exact", False, PlannedRowAction.BLOCK_RECONCILIATION),
            ("reconcile-exact", True, PlannedRowAction.ALLOCATE),
            ("reconcile-fuzzy", False, PlannedRowAction.BLOCK_RECONCILIATION),
            ("reconcile-fuzzy", True, PlannedRowAction.ALLOCATE),
            ("lookup-only", False, PlannedRowAction.BLOCK_RECONCILIATION),
            ("lookup-only", True, PlannedRowAction.BLOCK_RECONCILIATION),
            ("lookup-extensible", False, PlannedRowAction.BLOCK_RECONCILIATION),
            ("lookup-extensible", True, PlannedRowAction.BLOCK_RECONCILIATION),
        ],
    )
    def test_reconciled_rows_allocate_only_for_approved_allocation_modes(self, mode, approved, expected_action):
        frame = pd.DataFrame({"site_id": [None], "site_name": ["Nordic Site"]})
        entity_spec = EntitySpec(
            role="lookup",
            public_id="site_id",
            identity_tracking="reconciled",
            reconciliation=mode,
        )
        approved_keys = {encode_local_key("site_name", "Nordic Site")} if approved else set()

        plan = plan_table(
            "site",
            frame,
            entity_spec,
            local_key_columns=("site_name",),
            approved_local_only_keys=approved_keys,
        )

        assert plan.planned_actions.tolist() == [expected_action]
        if expected_action == PlannedRowAction.BLOCK_RECONCILIATION:
            assert plan.blocked_row_reasons[0]

    def test_existing_id_keeps_reference_path_even_when_approval_key_is_supplied(self):
        frame = pd.DataFrame({"site_id": [501], "site_name": ["Nordic Site"]})
        entity_spec = EntitySpec(role="lookup", public_id="site_id")

        plan = plan_table(
            "site",
            frame,
            entity_spec,
            local_key_columns=("site_name",),
            approved_local_only_keys={encode_local_key("site_name", "Nordic Site")},
        )

        assert plan.planned_actions.tolist() == [PlannedRowAction.REFERENCE_EXISTING]

    def test_child_rows_route_to_aggregate_inheritance(self):
        """A child entity missing its public ID should inherit from its aggregate parent, not allocate."""
        frame = pd.DataFrame({"sample_dimension_id": [None], "sample_id": [10]})
        entity_spec = EntitySpec(role="fact", public_id="sample_dimension_id", aggregate_parent="sample")

        plan = plan_table("sample_dimension", frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.INHERIT_AGGREGATE]
        assert not plan.diagnostics

    def test_bridge_rows_report_missing_uniqueness_metadata(self):
        """Bridge rows should surface missing uniqueness metadata as an early diagnostic."""
        frame = pd.DataFrame({"sample_id": [1], "taxon_id": [2]})
        entity_spec = EntitySpec(role="bridge")

        plan = plan_table("sample_taxon", frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.EVALUATE_BRIDGE]
        assert plan.diagnostics == [
            "Bridge entity 'sample_taxon' has no unique_sets metadata; MVP Delivery uniqueness checks will be blocked"
        ]

    def test_non_bridge_entities_require_public_id_metadata(self):
        """Non-bridge planning should fail when the target model does not expose public_id metadata."""
        frame = pd.DataFrame({"sample_name": ["A"]})
        entity_spec = EntitySpec(role="fact")

        with pytest.raises(ValueError, match="missing target-model public_id metadata"):
            plan_table("sample", frame, entity_spec)

    def test_non_bridge_entities_require_public_id_column_in_frame(self):
        """Non-bridge planning should fail when the source bundle is missing the declared public_id column."""
        frame = pd.DataFrame({"sample_name": ["A"]})
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        with pytest.raises(ValueError, match="missing public_id column 'sample_id'"):
            plan_table("sample", frame, entity_spec)

    def test_existing_rows_route_to_update_candidate_when_mutable_field_changes(self):
        """Existing rows should become update candidates when configured mutable fields differ from baseline."""
        frame = pd.DataFrame(
            {
                "sample_id": [101, 102],
                "sample_name": ["A", "B updated"],
                "sample_name__existing": ["A", "B"],
            }
        )
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        plan = plan_table("sample", frame, entity_spec, mutable_fields=["sample_name"])

        assert plan.planned_actions.tolist() == [
            PlannedRowAction.REFERENCE_EXISTING,
            PlannedRowAction.UPDATE_EXISTING_CANDIDATE,
        ]
        assert not plan.diagnostics

    def test_existing_rows_blocked_when_mutable_baseline_columns_are_missing(self):
        """Existing-row update planning should block rows when configured mutable baseline columns are missing."""
        frame = pd.DataFrame(
            {
                "sample_id": [101],
                "sample_name": ["A changed"],
            }
        )
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        plan = plan_table("sample", frame, entity_spec, mutable_fields=["sample_name"])

        assert plan.planned_actions.tolist() == [PlannedRowAction.BLOCK_EXISTING_UPDATE]
        assert any("blocked existing-row update planning" in diagnostic for diagnostic in plan.diagnostics)

    def test_existing_rows_blocked_outside_first_slice_scope(self):
        """Entities outside the first-slice allowlist should keep existing-row updates blocked."""
        frame = pd.DataFrame(
            {
                "sample_id": [101],
                "sample_name": ["A changed"],
                "sample_name__existing": ["A"],
            }
        )
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        plan = plan_table(
            "sample",
            frame,
            entity_spec,
            mutable_fields=["sample_name"],
            existing_row_update_entities={"other_entity"},
        )

        assert plan.planned_actions.tolist() == [PlannedRowAction.BLOCK_EXISTING_UPDATE]
        assert any("outside the first existing-row update slice" in diagnostic for diagnostic in plan.diagnostics)

    def test_existing_rows_outside_first_slice_keep_no_op_rows_unblocked(self):
        """Unchanged rows outside the first-slice allowlist should remain reference-only."""
        frame = pd.DataFrame(
            {
                "sample_id": [101],
                "sample_name": ["A"],
                "sample_name__existing": ["A"],
            }
        )
        entity_spec = EntitySpec(role="fact", public_id="sample_id")

        plan = plan_table(
            "sample",
            frame,
            entity_spec,
            mutable_fields=["sample_name"],
            existing_row_update_entities={"other_entity"},
        )

        assert plan.planned_actions.tolist() == [PlannedRowAction.REFERENCE_EXISTING]
        assert not plan.diagnostics


class TestSubmissionOutcomeClassification:
    """Tests for phase-2 submission outcome classification."""

    def test_classification_reports_matched_allocate_rows_referenced_in_sead(self):
        """A matched New row that references SEAD should appear in the outcome summary."""
        planned_table = plan_table(
            "sample",
            pd.DataFrame({"sample_id": [None], "sample_name": ["Sample A"]}),
            EntitySpec(role="fact", public_id="sample_id"),
        )
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=planned_table.frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=planned_table.frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([501], index=planned_table.frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )

        summary = classify_submission_outcomes([planned_table], identity_result, has_pending_review=False)

        assert summary.new_data_rows == 0
        assert any("1 New row references an existing SEAD row" in diagnostic for diagnostic in summary.diagnostics)
        assert not any("No existing-row references detected" in diagnostic for diagnostic in summary.diagnostics)

    def test_classification_reports_all_outcome_classes(self):
        """Classification should count new/no-op/allowed/pending-review/blocked rows."""
        planned = [
            plan_table(
                "sample",
                pd.DataFrame(
                    {
                        "sample_id": [101, 102],
                        "sample_name": ["A", "B"],
                        "sample_name__existing": ["A", "B-old"],
                    }
                ),
                EntitySpec(role="fact", public_id="sample_id"),
            ),
            plan_table(
                "sample_taxon",
                pd.DataFrame({"sample_id": [1], "taxon_id": [2]}),
                EntitySpec(role="bridge", unique_sets=[["sample_id", "taxon_id"]]),
            ),
            plan_table(
                "abundance_class",
                pd.DataFrame({"class_id": [None]}),
                EntitySpec(role="classifier", public_id="class_id"),
            ),
            plan_table(
                "sample_missing",
                pd.DataFrame({"sample_id": [None]}),
                EntitySpec(role="fact", public_id="sample_id"),
            ),
        ]

        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=planned[0].frame,
                    row_states=pd.Series(
                        [ChangeRowState.EXISTING_ENTITY, ChangeRowState.EXISTING_ENTITY],
                        index=planned[0].frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([101, 102], index=planned[0].frame.index, dtype="Int64", name="_target_id"),
                ),
                "sample_taxon": ResolvedIdentityTable(
                    entity_name="sample_taxon",
                    frame=planned[1].frame,
                    row_states=pd.Series(
                        [ChangeRowState.DERIVED_BRIDGE_ROW],
                        index=planned[1].frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([pd.NA], index=planned[1].frame.index, dtype="Int64", name="_target_id"),
                ),
                "abundance_class": ResolvedIdentityTable(
                    entity_name="abundance_class",
                    frame=planned[2].frame,
                    row_states=pd.Series(
                        [ChangeRowState.RECONCILED_CLASSIFIER],
                        index=planned[2].frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([501], index=planned[2].frame.index, dtype="Int64", name="_target_id"),
                ),
                "sample_missing": ResolvedIdentityTable(
                    entity_name="sample_missing",
                    frame=planned[3].frame,
                    row_states=pd.Series(
                        [ChangeRowState.BLOCKED_UNRESOLVED],
                        index=planned[3].frame.index,
                        name="_row_state",
                    ),
                    resolved_target_ids=pd.Series([pd.NA], index=planned[3].frame.index, dtype="Int64", name="_target_id"),
                ),
            }
        )

        summary = classify_submission_outcomes(planned, identity_result, has_pending_review=True)

        assert summary.new_data_rows == 2
        assert summary.no_op_rows == 1
        assert summary.allowed_update_rows == 1
        assert summary.pending_review_rows == 1
        assert summary.blocked_rows == 0
        assert any("Outcome classification:" in diagnostic for diagnostic in summary.diagnostics)

    def test_classification_uses_configured_mutable_fields_scope(self):
        """Configured mutable fields should control no-op detection for existing rows."""
        planned = [
            plan_table(
                "sample",
                pd.DataFrame(
                    {
                        "sample_id": [101],
                        "sample_name": ["A"],
                        "sample_name__existing": ["A"],
                        "sample_note": ["changed"],
                        "sample_note__existing": ["old"],
                    }
                ),
                EntitySpec(role="fact", public_id="sample_id"),
            )
        ]
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=planned[0].frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=planned[0].frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([101], index=planned[0].frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )

        summary = classify_submission_outcomes(
            planned,
            identity_result,
            has_pending_review=False,
            mutable_fields_by_entity={"sample": ["sample_name"]},
        )

        assert summary.no_op_rows == 1
        assert summary.allowed_update_rows == 0

    def test_classification_treats_row_as_allowed_update_when_configured_mutable_field_differs(self):
        """Configured mutable fields should mark existing rows as allowed_update when any scoped field changes."""
        planned = [
            plan_table(
                "sample",
                pd.DataFrame(
                    {
                        "sample_id": [101],
                        "sample_name": ["A changed"],
                        "sample_name__existing": ["A"],
                    }
                ),
                EntitySpec(role="fact", public_id="sample_id"),
            )
        ]
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=planned[0].frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=planned[0].frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([101], index=planned[0].frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )

        summary = classify_submission_outcomes(
            planned,
            identity_result,
            has_pending_review=False,
            mutable_fields_by_entity={"sample": ["sample_name"]},
        )

        assert summary.no_op_rows == 0
        assert summary.allowed_update_rows == 1

    def test_classification_reports_missing_baseline_columns_when_existing_rows_cannot_be_compared(self):
        """Classification should explain when existing rows have no mutable baseline columns."""
        planned = [
            plan_table(
                "sample",
                pd.DataFrame({"sample_id": [101], "sample_name": ["A"]}),
                EntitySpec(role="fact", public_id="sample_id"),
            )
        ]
        identity_result = IdentityResolutionResult(
            tables={
                "sample": ResolvedIdentityTable(
                    entity_name="sample",
                    frame=planned[0].frame,
                    row_states=pd.Series([ChangeRowState.EXISTING_ENTITY], index=planned[0].frame.index, name="_row_state"),
                    resolved_target_ids=pd.Series([101], index=planned[0].frame.index, dtype="Int64", name="_target_id"),
                )
            }
        )

        summary = classify_submission_outcomes(planned, identity_result, has_pending_review=False)

        assert summary.no_op_rows == 0
        assert summary.allowed_update_rows == 1
        assert any("No mutable baseline columns were provided" in diagnostic for diagnostic in summary.diagnostics)


class TestStagingPlanning:
    """Tests for planning rows under the inline staging strategy."""

    def test_aggregate_child_is_deferred_when_staging(self):
        """A staging child should defer its target ID instead of inheriting or reserving one."""
        frame = pd.DataFrame({"system_id": [10], "analysis_value_id": [None], "analysis_entity_id": [1]})
        entity_spec = EntitySpec(role="fact", aggregate_parent="analysis_entity", public_id="analysis_value_id")

        plan = plan_table("analysis_value", frame, entity_spec, staging=True)

        assert plan.planned_actions.tolist() == [PlannedRowAction.DEFER_TO_DEPLOYMENT]

    def test_direct_planning_keeps_inherited_aggregate_action(self):
        """Direct planning keeps the current inherit action for an aggregate child."""
        frame = pd.DataFrame({"system_id": [10], "analysis_value_id": [None], "analysis_entity_id": [1]})
        entity_spec = EntitySpec(role="fact", aggregate_parent="analysis_entity", public_id="analysis_value_id")

        plan = plan_table("analysis_value", frame, entity_spec)

        assert plan.planned_actions.tolist() == [PlannedRowAction.INHERIT_AGGREGATE]

    def test_reference_existing_rows_stay_referenced_when_staging(self):
        """Rows that already carry a target ID keep the reference action."""
        frame = pd.DataFrame({"system_id": [10, 11], "analysis_value_id": [55, None], "analysis_entity_id": [1, 1]})
        entity_spec = EntitySpec(role="fact", aggregate_parent="analysis_entity", public_id="analysis_value_id")

        plan = plan_table("analysis_value", frame, entity_spec, staging=True)

        assert plan.planned_actions.tolist() == [PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.DEFER_TO_DEPLOYMENT]

    def test_tracked_root_still_allocates_when_staging(self):
        """A tracked root keeps normal SIMS allocation under staging."""
        frame = pd.DataFrame({"system_id": [1], "dataset_id": [None]})
        entity_spec = EntitySpec(role="lookup", identity_tracking="tracked", reconciliation="allocate", public_id="dataset_id")

        plan = plan_table("dataset", frame, entity_spec, staging=True)

        assert plan.planned_actions.tolist() == [PlannedRowAction.ALLOCATE]

    def test_database_sequence_child_is_deferred_when_staging(self):
        """Staging eligibility does not depend on the public_id_generation opt-in."""
        frame = pd.DataFrame({"system_id": [10], "sample_note_id": [None], "physical_sample_id": [1]})
        entity_spec = EntitySpec(
            role="fact",
            aggregate_parent="sample",
            identity_tracking="child",
            public_id="sample_note_id",
            public_id_generation="database_sequence",
            target_table="tbl_sample_notes",
        )

        plan = plan_table("sample_note", frame, entity_spec, staging=True)

        assert plan.planned_actions.tolist() == [PlannedRowAction.DEFER_TO_DEPLOYMENT]

    def test_staging_rejects_existing_row_updates(self):
        """Existing-row updates stay outside the isolated staging strategy."""
        frame = pd.DataFrame({"system_id": [10], "sample_id": [5], "sample_name": ["A"]})
        planned = plan_table(
            "sample",
            frame,
            EntitySpec(role="fact", public_id="sample_id"),
            mutable_fields=["sample_name"],
            staging=True,
        )
        planned.frame["sample_name__existing"] = ["B"]
        planned.planned_actions = pd.Series([PlannedRowAction.UPDATE_EXISTING_CANDIDATE], index=frame.index)

        errors = staging_scope_errors([planned])

        assert errors == [
            "Entity 'sample' has 1 existing-row update row(s); the inline staging strategy does not support existing-row updates"
        ]

    def test_staging_accepts_purely_inserted_rows(self):
        """No scope error is reported when every planned row is inserted."""
        frame = pd.DataFrame({"system_id": [10], "sample_id": [None], "sample_name": ["A"]})
        planned = plan_table("sample", frame, EntitySpec(role="fact", public_id="sample_id"), staging=True)

        assert not staging_scope_errors([planned])


class TestGroupChildPlanning:
    """Tests for planning grouped child rows under a New parent."""

    @staticmethod
    def _plan(
        rows: list[tuple[str, int | None]],
        *,
        approved: tuple[str, ...] = ("P",),
        aliases: dict[str, str] | None = None,
        reconciliation: str = "reconcile-exact",
        mutable_fields: list[str] | None = None,
    ):
        frame = pd.DataFrame(
            {
                "feature_type_id": pd.Series([public_id for _, public_id in rows], dtype="object"),
                "feature_type_name": [name for name, _ in rows],
            }
        )
        return plan_table(
            "feature_type",
            frame,
            EntitySpec(role="classifier", public_id="feature_type_id", reconciliation=reconciliation),  # type: ignore[arg-type]
            local_key_columns=("feature_type_name",),
            approved_local_only_keys={encode_local_key("feature_type_name", name) for name in approved},
            alias_parent_keys={"C1": "P", "C2": "P"} if aliases is None else aliases,
            mutable_fields=mutable_fields,
        )

    def test_children_share_the_parent_row_identity(self):
        plan = self._plan([("C1", None), ("P", None), ("C2", None)])

        assert plan.planned_actions.tolist() == [
            PlannedRowAction.SHARE_PARENT_IDENTITY,
            PlannedRowAction.ALLOCATE,
            PlannedRowAction.SHARE_PARENT_IDENTITY,
        ]
        assert plan.group_parent_rows == {0: 1, 2: 1}
        assert not plan.blocked_row_reasons

    @pytest.mark.parametrize(
        ("rows", "approved", "reconciliation", "problem"),
        [
            ([("C1", None)], ("P",), "reconcile-exact", "has no current source row"),
            ([("P", None), ("C1", None)], (), "reconcile-exact", "has no committed New approval"),
            ([("P", 7), ("C1", None)], ("P",), "reconcile-exact", "is not planned for a new ID"),
            ([("P", None), ("C1", None)], ("P",), "lookup-only", "is not planned for a new ID"),
            ([("P", None), ("P", None), ("C1", None)], ("P",), "reconcile-exact", "matches more than one source row"),
        ],
    )
    def test_child_is_blocked_with_both_keys_named(self, rows, approved, reconciliation, problem):
        plan = self._plan(rows, approved=approved, reconciliation=reconciliation)
        child_row = len(rows) - 1

        assert plan.planned_actions.iloc[child_row] == PlannedRowAction.BLOCK_RECONCILIATION
        assert plan.blocked_row_reasons[child_row] == f"Grouped row 'C1' cannot be submitted: its parent 'P' {problem}"
        assert not plan.group_parent_rows

    @pytest.mark.parametrize("mutable_fields", [None, ["feature_type_name"]])
    def test_child_with_its_own_public_id_is_blocked(self, mutable_fields):
        plan = self._plan([("P", None), ("C1", 9)], mutable_fields=mutable_fields)

        assert plan.planned_actions.iloc[1] == PlannedRowAction.BLOCK_RECONCILIATION
        assert plan.blocked_row_reasons[1] == "Grouped row 'C1' has its own public ID but is grouped under New parent 'P'"

    @pytest.mark.parametrize(
        ("identity_tracking", "public_id_generation", "reconciliation", "parent_action"),
        [
            pytest.param("tracked", None, "allocate", PlannedRowAction.ALLOCATE, id="tracked"),
            pytest.param(
                "reconciled",
                "database_sequence",
                "reconcile-exact",
                PlannedRowAction.RESERVE_DATABASE_ID,
                id="database-sequence",
            ),
        ],
    )
    def test_child_is_blocked_when_identity_strategy_cannot_share_group_id(
        self,
        identity_tracking: Literal["tracked", "reconciled"],
        public_id_generation: Literal["database_sequence"] | None,
        reconciliation: Literal["allocate", "reconcile-exact"],
        parent_action: PlannedRowAction,
    ):
        frame = pd.DataFrame({"feature_type_id": [None, None], "feature_type_name": ["P", "C1"]})
        entity_spec = EntitySpec(
            role="classifier",
            public_id="feature_type_id",
            target_table="tbl_feature_types",
            identity_tracking=identity_tracking,
            public_id_generation=public_id_generation,
            reconciliation=reconciliation,
        )

        plan = plan_table(
            "feature_type",
            frame,
            entity_spec,
            local_key_columns=("feature_type_name",),
            approved_local_only_keys={encode_local_key("feature_type_name", "P")},
            alias_parent_keys={"C1": "P"},
        )

        assert plan.planned_actions.tolist() == [parent_action, PlannedRowAction.BLOCK_RECONCILIATION]
        assert plan.blocked_row_reasons == {
            1: (
                "Grouped row 'C1' under parent 'P' cannot be submitted: shared group IDs require reconciled "
                f"identity tracking and non-database-sequence ID generation, not '{identity_tracking}'"
            )
        }

    def test_planning_without_aliases_is_unchanged(self):
        plan = self._plan([("P", None), ("C1", None), ("C2", 9)], aliases={})

        assert plan.planned_actions.tolist() == [
            PlannedRowAction.ALLOCATE,
            PlannedRowAction.BLOCK_RECONCILIATION,
            PlannedRowAction.REFERENCE_EXISTING,
        ]
        assert plan.blocked_row_reasons == {1: "No exported local-only approval authorizes allocation for this business key"}
        assert not plan.group_parent_rows
        assert not plan.diagnostics

    @pytest.mark.parametrize(
        ("child_count", "expected"),
        [
            (1, "1 grouped New row shares the ID of its parent row; it will not be inserted"),
            (2, "2 grouped New rows share the IDs of their parent rows; they will not be inserted"),
        ],
    )
    def test_children_are_counted_separately_in_the_outcome_summary(self, child_count: int, expected: str):
        plan = self._plan([("P", None), *[(f"C{number}", None) for number in range(1, child_count + 1)]])
        states = [ChangeRowState.NEWLY_ALLOCATED_ENTITY, *[ChangeRowState.EXISTING_ENTITY] * child_count]
        result = IdentityResolutionResult(
            tables={
                "feature_type": ResolvedIdentityTable(
                    entity_name="feature_type",
                    frame=plan.frame,
                    row_states=pd.Series(states, index=plan.frame.index, dtype="object"),
                    resolved_target_ids=pd.Series([501] * len(states), index=plan.frame.index, dtype="Int64"),
                )
            }
        )

        summary = classify_submission_outcomes([plan], result, has_pending_review=False)

        assert expected in summary.diagnostics
        assert not [line for line in summary.diagnostics if "reference existing SEAD rows" in line or "references an existing" in line]
        assert "No existing-row references detected; no-op comparison skipped" not in summary.diagnostics
