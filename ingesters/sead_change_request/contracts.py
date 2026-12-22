"""Internal data structures for the SEAD change request ingester.

These types describe the data shapes used inside this package. The public
ingester protocol still accepts source files and config values, and the code
converts those inputs into this DataFrame-based workflow.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

import pandas as pd

from src.reconciliation.mapping_model import LinkOwner, LocalOnlyApproval

APPROVED_DATATYPES: frozenset[str] = frozenset(
    {
        "mal",
        "archaeobotany",
        "dendrochronology",
        "adna",
        "bugs",
        "isotope",
        "ceramics",
        "radiocarbon",
    }
)

FIXED_PROVIDER_TARGET_TABLE = "tbl_data_providers"
"""SEAD table that holds the operator-reconciled data provider row."""

CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE = (
    "SEAD Change Request file input is retired; it no longer accepts workbooks or file paths. "
    "Normalized tables must reach the ingester in memory."
)
"""Caller-facing reason returned when a retired Change Request file entry point is used."""


class DatabaseSequenceReservationError(RuntimeError):
    """Raised when the target database cannot reserve an ID from a declared sequence."""


class ChangeRowState(StrEnum):
    """Resolved row states used when building a change request."""

    EXISTING_ENTITY = "existing_entity"
    NEWLY_ALLOCATED_ENTITY = "newly_allocated_entity"
    RECONCILED_CLASSIFIER = "reconciled_classifier"
    DERIVED_BRIDGE_ROW = "derived_bridge_row"
    PENDING_DEPLOYMENT_ID = "pending_deployment_id"
    BLOCKED_UNRESOLVED = "blocked_unresolved"


class PlannedRowAction(StrEnum):
    """Planned row actions before identity work is carried out."""

    REFERENCE_EXISTING = "reference_existing"
    UPDATE_EXISTING_CANDIDATE = "update_existing_candidate"
    BLOCK_EXISTING_UPDATE = "block_existing_update"
    ALLOCATE = "allocate"
    RESERVE_DATABASE_ID = "reserve_database_id"
    BLOCK_RECONCILIATION = "block_reconciliation"
    SHARE_PARENT_IDENTITY = "share_parent_identity"
    EVALUATE_BRIDGE = "evaluate_bridge"
    INHERIT_AGGREGATE = "inherit_aggregate"
    DEFER_TO_DEPLOYMENT = "defer_to_deployment"


class LifecycleVersionState(StrEnum):
    """Lifecycle states for versioned logical records."""

    LIVE = "live"
    SUPERSEDED = "superseded"
    PENDING_REVIEW = "pending_review"
    BLOCKED = "blocked"


class SubmissionOutcome(StrEnum):
    """Outcome classes used by phase-2 submission planning."""

    NEW_DATA = "new_data"
    NO_OP = "no_op"
    ALLOWED_UPDATE = "allowed_update"
    PENDING_REVIEW = "pending_review"
    BLOCKED = "blocked"


@dataclass(slots=True)
class SourceTableBundle:
    """Normalized table bundle handed to the ingester core."""

    tables: dict[str, pd.DataFrame]
    source_name: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class SubmissionContext:
    """Submission metadata used to build change-package output."""

    submission_name: str
    project_name: str
    timestamp: datetime
    binding_set_uuid: str | None = None
    change_request_name: str | None = None
    run_id: str | None = None
    datatype: str | None = None
    identifier: str | None = None
    description: str | None = None
    issue_identifier: str | None = None
    author: str | None = None
    data_provider_code: str | None = None
    scope_name: str | None = None
    dry_run: bool = False
    """Whether new IDs are placeholders, so the deploy file must fail. Set only from ``IngesterConfig.extra``."""


@dataclass(frozen=True, slots=True)
class TrustedProjectContext:
    """Backend-owned project facts for one Change Request run.

    The backend builds this value from the authorized saved project, after checking the
    registered provider-schema pair and the fixed provider row. It carries the values the
    ingester must not take from caller input:

    - ``scope_name`` is the registered SIMS scope for the saved pair;
    - ``data_provider_id`` is the operator-reconciled SEAD provider ID from the project's
      fixed row;
    - ``business_keys`` maps each tracked entity to its ordered ``EntityConfig.keys``.
    - ``nullable_keys`` maps each entity that declares ``nullable_keys`` to those key columns. A
      missing value in one of them is allowed and gets a ``null`` part in the business ID. It is
      not part of the SIMS contract, which stays the ordered key list.
    - ``mapping_project_name``, ``local_key_columns_by_entity``, and
      ``local_only_approvals`` carry committed approvals from the normalized sidecar.
    - ``verified_local_only_approval_owners`` records each approval owner after the backend
      confirms the matching reconciliation specification and local-only decision.
    - ``verified_reconciliation_links`` carries accepted target IDs whose owner and current
      accepted decision the backend verified.
    - ``verified_local_only_aliases`` maps each entity's grouped child keys to their parent
      key, for aliases whose group and New parent decision the backend verified.

    The ingester rejects conflicting caller values and never derives these values from
    request metadata.
    """

    project_name: str
    provider_code: str
    provider_schema: str
    scope_name: str
    data_provider_id: int
    business_keys: dict[str, tuple[str, ...]] = field(default_factory=dict)
    nullable_keys: dict[str, tuple[str, ...]] = field(default_factory=dict)
    mapping_project_name: str | None = None
    local_key_columns_by_entity: dict[str, tuple[str, ...]] = field(default_factory=dict)
    local_only_approvals: dict[str, dict[str, LocalOnlyApproval]] = field(default_factory=dict)
    verified_local_only_approval_owners: dict[str, dict[str, LinkOwner]] = field(default_factory=dict)
    verified_reconciliation_links: dict[str, dict[str, int]] = field(default_factory=dict)
    verified_local_only_aliases: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(slots=True)
class SimsResolveItem:
    """One row of SIMS work collected for a single resolve batch.

    ``shares_identity_with`` is the zero-based position, in the same batch, of the item
    whose identity this item shares.
    """

    entity_name: str
    row: dict[str, Any]
    approved_aggregate_id: int | None = None
    shares_identity_with: int | None = None


@dataclass(slots=True)
class PlannedTable:
    """Per-table work plan derived from the target model."""

    entity_name: str
    frame: pd.DataFrame
    planned_actions: pd.Series
    mutable_fields: list[str] | None = None
    diagnostics: list[str] = field(default_factory=list)
    blocked_row_reasons: dict[object, str] = field(default_factory=dict)
    group_parent_rows: dict[object, object] = field(default_factory=dict)
    """Maps each row planned ``SHARE_PARENT_IDENTITY`` to its parent's row index in this table."""


@dataclass(slots=True)
class IdentityWorkPlan:
    """Groups of planned rows organized by the identity work they need."""

    existing_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    update_candidate_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    blocked_existing_update_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    allocation_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    blocked_reconciliation_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    bridge_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    group_child_rows: dict[str, pd.DataFrame] = field(default_factory=dict)
    inherit_rows: dict[str, pd.DataFrame] = field(default_factory=dict)

    @property
    def total_existing_rows(self) -> int:
        return sum(len(frame.index) for frame in self.existing_rows.values())

    @property
    def total_update_candidate_rows(self) -> int:
        return sum(len(frame.index) for frame in self.update_candidate_rows.values())

    @property
    def total_blocked_existing_update_rows(self) -> int:
        return sum(len(frame.index) for frame in self.blocked_existing_update_rows.values())

    @property
    def total_allocation_rows(self) -> int:
        return sum(len(frame.index) for frame in self.allocation_rows.values())

    @property
    def total_blocked_reconciliation_rows(self) -> int:
        return sum(len(frame.index) for frame in self.blocked_reconciliation_rows.values())

    @property
    def total_bridge_rows(self) -> int:
        return sum(len(frame.index) for frame in self.bridge_rows.values())

    @property
    def total_group_child_rows(self) -> int:
        return sum(len(frame.index) for frame in self.group_child_rows.values())

    @property
    def total_inherit_rows(self) -> int:
        return sum(len(frame.index) for frame in self.inherit_rows.values())


@dataclass(slots=True)
class CapabilityPreflightResult:
    """Result of comparing planned identity work against SIMS capabilities."""

    model_name: str
    model_version: str
    checked_entities: list[str] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)

    @property
    def has_blockers(self) -> bool:
        return bool(self.diagnostics)


@dataclass(slots=True)
class IdentityAssignment:
    """Resolved identity decision for a single planned row."""

    state: ChangeRowState
    target_id: int | None = None
    note: str | None = None
    tracked_identity_uuid: str | None = None
    """UUID that SIMS issued for the row's identity; written to the ``public_uuid`` column of a new tracked row."""


@dataclass(slots=True)
class LogicalRecordVersion:
    """Version metadata for one logical record entry."""

    logical_record_key: str
    version_key: str
    lifecycle_state: LifecycleVersionState
    supersedes_version_key: str | None = None
    submitted_at: datetime | None = None


@dataclass(slots=True)
class SubmissionOutcomeSummary:
    """Row-count summary for phase-2 outcome classification."""

    new_data_rows: int = 0
    no_op_rows: int = 0
    allowed_update_rows: int = 0
    pending_review_rows: int = 0
    blocked_rows: int = 0
    diagnostics: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ResolvedIdentityTable:
    """Per-table resolved identity state after orchestration."""

    entity_name: str
    frame: pd.DataFrame
    row_states: pd.Series
    resolved_target_ids: pd.Series
    diagnostics: list[str] = field(default_factory=list)
    tracked_identity_uuids: pd.Series | None = None


@dataclass(slots=True)
class IdentityResolutionResult:
    """Resolved identity state across all planned tables."""

    tables: dict[str, ResolvedIdentityTable] = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)

    @property
    def blocked_rows(self) -> int:
        return sum(int((table.row_states == ChangeRowState.BLOCKED_UNRESOLVED).sum()) for table in self.tables.values())


@dataclass(slots=True)
class ProjectedTable:
    """Output-ready table with target-facing PK/FK values projected."""

    entity_name: str
    frame: pd.DataFrame
    diagnostics: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TargetProjectionResult:
    """Projected target-facing tables and diagnostics."""

    tables: dict[str, ProjectedTable] = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PendingConfirmationReport:
    """Operator-facing report for blocked Binding Set confirmation."""

    submission_name: str
    project_name: str
    binding_set_uuid: str | None
    binding_set_state: str | None
    blocked_entities: list[str] = field(default_factory=list)
    blocked_rows: int = 0
    outstanding_step: str = ""
    operator_action: str = ""
    rerun_instruction: str = ""

    @staticmethod
    def create(
        submission_context: SubmissionContext, identity_result: IdentityResolutionResult, *, binding_set_state: str | None
    ) -> "PendingConfirmationReport":
        """Build the pending-confirmation report for operator action."""
        blocked_entities: list[str] = []
        blocked_rows: int = 0

        for entity_name, resolved_table in identity_result.tables.items():
            entity_blocked_rows: int = int((resolved_table.row_states == ChangeRowState.BLOCKED_UNRESOLVED).sum())
            if not entity_blocked_rows:
                continue
            blocked_entities.append(entity_name)
            blocked_rows += entity_blocked_rows

        run_id_instruction = f" with run ID '{submission_context.run_id}'" if submission_context.run_id else ""
        return PendingConfirmationReport(
            submission_name=submission_context.submission_name,
            project_name=submission_context.project_name,
            binding_set_uuid=submission_context.binding_set_uuid,
            binding_set_state=binding_set_state,
            blocked_entities=blocked_entities,
            blocked_rows=blocked_rows,
            outstanding_step="Confirm the Binding Set before change-package generation can continue",
            operator_action="Confirm the Binding Set in SIMS, then rerun the ingester with the same submission context",
            rerun_instruction=(
                f"Rerun submission '{submission_context.submission_name}' for project '{submission_context.project_name}' "
                f"after the Binding Set is confirmed{run_id_instruction}"
            ),
        )


@dataclass(slots=True)
class ChangeRequestTable:
    """Prepared table plus per-row state annotations."""

    name: str
    frame: pd.DataFrame
    row_states: pd.Series
    planned_actions: pd.Series | None = None
    mutable_fields: list[str] | None = None
    row_column_presence: dict[object, frozenset[str]] | None = None

    def columns_present_for_row(self, row_index: object) -> frozenset[str]:
        """Return the columns that should be written for one row."""
        if self.row_column_presence is None:
            return frozenset(str(column) for column in self.frame.columns)
        return self.row_column_presence.get(row_index, frozenset(str(column) for column in self.frame.columns))


@dataclass(slots=True)
class KnownIdMapping:
    """One local reference resolved to an existing or generated target ID.

    Staging keeps these records as rows, not as a dictionary, so duplicate or
    conflicting local keys can be reported instead of silently overwritten.
    """

    entity_name: str
    system_id: int
    target_id: int


@dataclass(frozen=True, slots=True)
class DirectForeignKey:
    """A target-model FK column whose source value is already a target ID."""

    source_entity: str
    target_entity: str
    column_name: str


@dataclass(slots=True)
class ChangeRequestPackage:
    """Generated change-request payload before artifact rendering.

    ``tables`` holds target-write rows for every strategy. Staging packages also
    carry ``known_id_mappings`` for parent rows that must not be written, and the
    explicit ``target_schema`` that qualified rendering requires.
    """

    tables: dict[str, ChangeRequestTable] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    infos: list[str] = field(default_factory=list)
    known_id_mappings: list[KnownIdMapping] = field(default_factory=list)
    direct_foreign_keys: list[DirectForeignKey] = field(default_factory=list)
    target_schema: str | None = None
    submission_id: int | None = None
    """Target ID of the submission that the package's new tracked rows belong to."""
    skipped_columns: dict[str, list[str]] = field(default_factory=dict)
    """Columns left out of ``tables`` because the target model does not list them, per entity."""

    @property
    def is_staging(self) -> bool:
        """Return ``True`` when this package was built for deployment-time staging."""
        return self.target_schema is not None


@dataclass(slots=True)
class DeployArtifact:
    """In-memory deploy artifact plus its metadata."""

    deploy_sql: str
    statements: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    revert_sql: str = ""
    verify_sql: str = ""
    metadata_artifact: dict[str, Any] = field(default_factory=dict)
    bundle_files: dict[str, str] = field(default_factory=dict)


def validate_one_live_version(records: list[LogicalRecordVersion]) -> list[str]:
    """Return invariant violations when a logical record has multiple live versions."""
    live_counts: dict[str, int] = {}
    violations: list[str] = []

    for record in records:
        if record.lifecycle_state != LifecycleVersionState.LIVE:
            continue
        live_counts[record.logical_record_key] = live_counts.get(record.logical_record_key, 0) + 1

    for logical_record_key, count in live_counts.items():
        if count <= 1:
            continue
        violations.append(f"Logical record '{logical_record_key}' has {count} live versions; expected at most one live version")

    return violations


def classify_submission_outcomes(
    planned_tables: list[PlannedTable],
    identity_result: IdentityResolutionResult,
    *,
    has_pending_review: bool,
    mutable_fields_by_entity: dict[str, list[str]] | None = None,
) -> SubmissionOutcomeSummary:
    """Classify rows into phase-2 outcomes and return a summary."""
    unscoped_reference_existing_rows = 0
    unscoped_no_op_rows = 0
    no_op_rows = 0
    allowed_update_rows = 0
    compared_reference_rows = 0

    for planned_table in planned_tables:
        reference_mask = planned_table.planned_actions == PlannedRowAction.REFERENCE_EXISTING
        update_candidate_mask = planned_table.planned_actions == PlannedRowAction.UPDATE_EXISTING_CANDIDATE
        blocked_existing_update_mask = planned_table.planned_actions == PlannedRowAction.BLOCK_EXISTING_UPDATE

        scoped_mutable_fields = mutable_fields_by_entity.get(planned_table.entity_name) if mutable_fields_by_entity else None
        if scoped_mutable_fields is not None:
            has_phase3_existing_row_actions = bool(update_candidate_mask.any()) or bool(blocked_existing_update_mask.any())
            if has_phase3_existing_row_actions:
                scoped_reference_rows = int(reference_mask.sum())
                scoped_update_rows = int(update_candidate_mask.sum())
                no_op_rows += scoped_reference_rows
                allowed_update_rows += scoped_update_rows
                compared_reference_rows += scoped_reference_rows + scoped_update_rows
                continue

            unscoped_reference_existing_rows += int(reference_mask.sum())

            baseline_pairs = _baseline_column_pairs(
                planned_table.frame,
                mutable_fields=scoped_mutable_fields,
            )
            if not baseline_pairs:
                continue

            for row_key in planned_table.frame.index[reference_mask]:
                compared_reference_rows += 1
                if _is_no_op_row(planned_table.frame, row_key, baseline_pairs):
                    no_op_rows += 1
                    unscoped_no_op_rows += 1
            continue

        unscoped_reference_existing_rows += int(reference_mask.sum())

        baseline_pairs = _baseline_column_pairs(
            planned_table.frame,
            mutable_fields=None,
        )
        if not baseline_pairs:
            continue

        for row_key in planned_table.frame.index[reference_mask]:
            compared_reference_rows += 1
            if _is_no_op_row(planned_table.frame, row_key, baseline_pairs):
                no_op_rows += 1
                unscoped_no_op_rows += 1

    allowed_update_rows += max(unscoped_reference_existing_rows - unscoped_no_op_rows, 0)

    new_data_rows = 0
    blocked_rows = 0
    for resolved_table in identity_result.tables.values():
        row_states = resolved_table.row_states
        new_data_rows += int(
            (
                (row_states == ChangeRowState.NEWLY_ALLOCATED_ENTITY)
                | (row_states == ChangeRowState.RECONCILED_CLASSIFIER)
                | (row_states == ChangeRowState.DERIVED_BRIDGE_ROW)
            ).sum()
        )
        blocked_rows += int((row_states == ChangeRowState.BLOCKED_UNRESOLVED).sum())

    pending_review_rows = blocked_rows if has_pending_review else 0
    blocked_rows = max(blocked_rows - pending_review_rows, 0)

    diagnostics = [
        (
            "Outcome classification: "
            f"{new_data_rows} {SubmissionOutcome.NEW_DATA.value}, "
            f"{no_op_rows} {SubmissionOutcome.NO_OP.value}, "
            f"{allowed_update_rows} {SubmissionOutcome.ALLOWED_UPDATE.value}, "
            f"{pending_review_rows} {SubmissionOutcome.PENDING_REVIEW.value}, "
            f"{blocked_rows} {SubmissionOutcome.BLOCKED.value}"
        )
    ]

    referenced_allocate_rows = 0
    shared_group_rows = 0
    for planned_table in planned_tables:
        resolved_table = identity_result.tables.get(planned_table.entity_name)
        if resolved_table is None:
            continue
        allocate_mask = planned_table.planned_actions == PlannedRowAction.ALLOCATE
        existing_mask = resolved_table.row_states == ChangeRowState.EXISTING_ENTITY
        referenced_allocate_rows += int((allocate_mask & existing_mask).sum())
        group_child_mask = planned_table.planned_actions == PlannedRowAction.SHARE_PARENT_IDENTITY
        shared_group_rows += int((group_child_mask & existing_mask).sum())

    if referenced_allocate_rows == 1:
        diagnostics.append("1 New row references an existing SEAD row after a matched SIMS outcome; it will not be inserted")
    elif referenced_allocate_rows > 1:
        diagnostics.append(
            f"{referenced_allocate_rows} New rows reference existing SEAD rows after matched SIMS outcomes; they will not be inserted"
        )

    if shared_group_rows == 1:
        diagnostics.append("1 grouped New row shares the ID of its parent row; it will not be inserted")
    elif shared_group_rows > 1:
        diagnostics.append(f"{shared_group_rows} grouped New rows share the IDs of their parent rows; they will not be inserted")

    if compared_reference_rows == 0 and referenced_allocate_rows == 0 and shared_group_rows == 0:
        diagnostics.append("No existing-row references detected; no-op comparison skipped")
    elif no_op_rows == 0:
        diagnostics.append("No no-op rows detected from mutable-field comparison")

    if unscoped_reference_existing_rows and compared_reference_rows == 0:
        diagnostics.append(
            "No mutable baseline columns were provided for existing-row comparison; treated all existing references as allowed_update"
        )

    return SubmissionOutcomeSummary(
        new_data_rows=new_data_rows,
        no_op_rows=no_op_rows,
        allowed_update_rows=allowed_update_rows,
        pending_review_rows=pending_review_rows,
        blocked_rows=blocked_rows,
        diagnostics=diagnostics,
    )


def _baseline_column_pairs(frame: pd.DataFrame, *, mutable_fields: list[str] | None = None) -> list[tuple[str, str]]:
    """Return (current, baseline) pairs using configured fields or '<field>__existing' discovery."""
    if mutable_fields is not None:
        pairs: list[tuple[str, str]] = []
        for current_column in mutable_fields:
            if not current_column or current_column.startswith("_"):
                continue
            baseline_column = f"{current_column}__existing"
            if current_column not in frame.columns:
                continue
            if baseline_column not in frame.columns:
                continue
            pairs.append((current_column, baseline_column))
        return pairs

    pairs: list[tuple[str, str]] = []
    for baseline_column in frame.columns:
        if not baseline_column.endswith("__existing"):
            continue
        current_column = baseline_column[: -len("__existing")]
        if not current_column or current_column.startswith("_"):
            continue
        if current_column not in frame.columns:
            continue
        pairs.append((current_column, baseline_column))
    return pairs


def _is_no_op_row(frame: pd.DataFrame, row_key: object, baseline_pairs: list[tuple[str, str]]) -> bool:
    """Return True when all mutable fields match their baseline values for one row."""
    for current_column, baseline_column in baseline_pairs:
        current_value = frame.at[row_key, current_column]
        baseline_value = frame.at[row_key, baseline_column]
        if not _values_equal_for_outcome_comparison(current_value, baseline_value):
            return False
    return True


def _values_equal_for_outcome_comparison(left: Any, right: Any) -> bool:
    """Compare mutable-field values for no-op outcome detection."""
    if pd.isna(left) and pd.isna(right):
        return True
    if isinstance(left, str) and isinstance(right, str):
        return left.strip() == right.strip()
    return left == right


def normalize_submission_identifier(identifier: str) -> str:
    """Normalize the change-request identifier for bundle naming."""
    return identifier.strip().upper()


def is_valid_submission_identifier(identifier: str) -> bool:
    """Return whether an identifier matches the bundle naming rules."""
    return bool(re.fullmatch(r"[A-Z0-9_]+", identifier)) and len(identifier) < 40


def resolve_bundle_name(submission_context: SubmissionContext) -> str:
    """Build the standard bundle name for a submission."""
    date_component = submission_context.timestamp.strftime("%Y%m%d")
    datatype_component = (submission_context.datatype or submission_context.project_name).strip()
    identifier_component = normalize_submission_identifier(submission_context.identifier or submission_context.submission_name)
    return f"{date_component}_DML_{datatype_component}_{identifier_component}"
