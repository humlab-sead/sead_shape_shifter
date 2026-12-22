"""Thin client orchestration for SEAD change request identity resolution."""

from dataclasses import dataclass, field
from typing import Any, Protocol

import pandas as pd

from ingesters.sead_change_request.contracts import (
    ChangeRowState,
    DatabaseSequenceReservationError,
    IdentityAssignment,
    PlannedRowAction,
    PlannedTable,
    SimsResolveItem,
    SubmissionContext,
)
from src.target_model.models import EntitySpec

SIMS_AGGREGATE_ID_CAPABILITY_NOTE = "SIMS allocation could not complete target projection because no SIMS aggregate ID was returned"


@dataclass(slots=True)
class IdentityOrchestrationResult:
    """Assignments and Binding Set state produced by client orchestration."""

    assignments: dict[str, dict[object, IdentityAssignment]] = field(default_factory=dict)
    binding_set_uuid: str | None = None
    binding_set_state: str | None = None
    referenced_existing_rows: dict[str, dict[object, int]] = field(default_factory=dict)
    target_id_existence_results: dict[tuple[str, str, int], bool] = field(default_factory=dict)
    assignments_if_confirmed: dict[str, dict[object, IdentityAssignment]] | None = None
    """Assignments before rows were blocked for an unconfirmed Binding Set; None when the set is confirmed or absent."""
    run_id_conflict: bool = False
    """Whether SIMS refused the request with HTTP 409, so a run ID that was used before cannot be used again."""


class BindingSetRunInterrupted(Exception):
    """An error after SIMS returned a Binding Set; carries the set so the caller can reject it."""

    def __init__(self, binding_set_uuid: str | None, binding_set_state: str | None) -> None:
        super().__init__(
            f"Identity orchestration failed after SIMS returned Binding Set '{binding_set_uuid}' (state '{binding_set_state}')"
        )
        self.binding_set_uuid = binding_set_uuid
        self.binding_set_state = binding_set_state


def binding_set_confirmation_note(binding_set_uuid: str | None, binding_set_state: str | None) -> str:
    """Returns the note that blocks a row until its Binding Set is confirmed."""
    return f"Binding Set '{binding_set_uuid}' is in state '{binding_set_state}' and must be confirmed before generation"


class SimsClientPort(Protocol):
    """Thin SIMS client seam used by the ingester orchestration layer."""

    async def allocate_entity(self, entity_name: str, row: dict[str, Any], submission_context: SubmissionContext) -> dict[str, Any]: ...

    async def bind_existing_entity(
        self,
        entity_name: str,
        row: dict[str, Any],
        approved_aggregate_id: int,
        submission_context: SubmissionContext,
    ) -> dict[str, Any]: ...

    async def derive_bridge_row(self, entity_name: str, row: dict[str, Any], submission_context: SubmissionContext) -> dict[str, Any]: ...

    async def get_binding_set_state(self, binding_set_uuid: str) -> str: ...

    async def get_capabilities(self) -> Any: ...

    async def resolve_batch(self, items: list[Any], submission_context: SubmissionContext) -> dict[str, Any]: ...

    async def reject_binding_set(self, binding_set_uuid: str) -> str: ...

    async def associate_change_request(self, binding_set_uuid: str, change_request_name: str) -> None: ...


class DatabaseSequenceIdReserver(Protocol):
    """Target database operation used to reserve IDs before SIMS allocations."""

    async def reserve_database_id(self, table_name: str, public_id_column: str) -> int: ...


class TargetRowLookup(Protocol):
    """Check whether a target ID already exists in the target database."""

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool: ...


async def orchestrate_identity_assignments(
    planned_tables: list[PlannedTable],
    submission_context: SubmissionContext,
    *,
    sims_client: SimsClientPort | None = None,
    database_sequence_reserver: DatabaseSequenceIdReserver | None = None,
    target_row_lookup: TargetRowLookup | None = None,
    target_model_entities: dict[str, EntitySpec] | None = None,
    fallback_assignments: dict[str, dict[object, IdentityAssignment]] | None = None,
    approved_existing_target_ids: dict[str, dict[object, int]] | None = None,
) -> IdentityOrchestrationResult:
    """Build identity assignments using planned actions and the injected SIMS client."""
    assignments: dict[str, dict[object, IdentityAssignment]] = {
        entity_name: dict(entity_assignments) for entity_name, entity_assignments in (fallback_assignments or {}).items()
    }
    sims_items: list[SimsResolveItem] = []
    sims_targets: list[tuple[str, object]] = []
    sims_assigned_rows: list[tuple[str, object]] = []
    group_children: list[tuple[PlannedTable, object, dict[str, Any]]] = []
    referenced_existing_rows: dict[str, dict[object, int]] = {}
    target_id_existence_results: dict[tuple[str, str, int], bool] = {}
    binding_set_uuid: str | None = submission_context.binding_set_uuid
    binding_set_state: str | None = None
    sequence_reservation_failed = False
    run_id_conflict = False
    assignments_if_confirmed: dict[str, dict[object, IdentityAssignment]] | None = None

    for planned_table in planned_tables:
        entity_assignments = assignments.setdefault(planned_table.entity_name, {})
        for row_index, planned_action in planned_table.planned_actions.items():
            if planned_action != PlannedRowAction.RESERVE_DATABASE_ID or row_index in entity_assignments:
                continue

            entity_spec = (target_model_entities or {}).get(planned_table.entity_name)
            if entity_spec is None or not entity_spec.target_table or not entity_spec.public_id:
                raise ValueError(
                    f"Entity '{planned_table.entity_name}' requires database-sequence ID metadata with target_table and public_id"
                )

            if database_sequence_reserver is None:
                entity_assignments[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=(f"Target database sequence reservation is unavailable for '{planned_table.entity_name}' " f"row '{row_index}'"),
                )
                sequence_reservation_failed = True
                continue

            try:
                target_id = await database_sequence_reserver.reserve_database_id(entity_spec.target_table, entity_spec.public_id)
            except DatabaseSequenceReservationError as exc:
                entity_assignments[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=(f"Database-sequence ID reservation failed for '{planned_table.entity_name}' " f"row '{row_index}': {exc}"),
                )
                sequence_reservation_failed = True
                continue

            if isinstance(target_id, bool) or not isinstance(target_id, int):
                entity_assignments[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=(
                        f"Database-sequence ID reservation returned an invalid ID for " f"'{planned_table.entity_name}' row '{row_index}'"
                    ),
                )
                sequence_reservation_failed = True
                continue

            entity_assignments[row_index] = IdentityAssignment(
                state=ChangeRowState.NEWLY_ALLOCATED_ENTITY,
                target_id=target_id,
            )

    for planned_table in planned_tables:
        entity_assignments: dict[object, IdentityAssignment] = assignments.setdefault(planned_table.entity_name, {})
        entity_spec: EntitySpec | None = (target_model_entities or {}).get(planned_table.entity_name)
        for row_index, planned_action in planned_table.planned_actions.items():
            if planned_action in {PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.UPDATE_EXISTING_CANDIDATE}:
                approved_target_id = (approved_existing_target_ids or {}).get(planned_table.entity_name, {}).get(row_index)
                if approved_target_id is None:
                    continue
                if entity_spec is None or not entity_spec.public_id:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note=f"Verified reconciliation link for '{planned_table.entity_name}' has no target-model public ID",
                    )
                    continue
                row_payload = {
                    str(column_name): value for column_name, value in planned_table.frame.loc[[row_index]].iloc[0].to_dict().items()
                }
                normalized_target_id = row_payload.get(entity_spec.public_id)
                if pd.isna(normalized_target_id) or normalized_target_id != approved_target_id:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note=(
                            f"Verified reconciliation link for '{planned_table.entity_name}' row '{row_index}' "
                            f"does not match normalized target ID '{entity_spec.public_id}'"
                        ),
                    )
                    continue
                if sims_client is None:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note=f"SIMS is unavailable to bind the verified '{planned_table.entity_name}' reconciliation link",
                    )
                    continue
                sims_items.append(
                    SimsResolveItem(
                        entity_name=planned_table.entity_name,
                        row=row_payload,
                        approved_aggregate_id=approved_target_id,
                    )
                )
                sims_targets.append((planned_table.entity_name, row_index))
                continue
            if planned_action == PlannedRowAction.BLOCK_EXISTING_UPDATE:
                entity_assignments[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=(
                        f"Existing-row update for '{planned_table.entity_name}' row '{row_index}' "
                        "is blocked until mutable-field boundaries are complete"
                    ),
                )
                continue
            if planned_action == PlannedRowAction.BLOCK_RECONCILIATION:
                entity_assignments[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=planned_table.blocked_row_reasons.get(
                        row_index,
                        "No exported local-only approval authorizes allocation for this business key",
                    ),
                )
                continue
            if row_index in entity_assignments:
                continue

            row_payload = {str(column_name): value for column_name, value in planned_table.frame.loc[[row_index]].iloc[0].to_dict().items()}

            if planned_action == PlannedRowAction.RESERVE_DATABASE_ID:
                entity_assignments[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=f"Database-sequence ID for '{planned_table.entity_name}' row '{row_index}' was not resolved",
                )
                continue

            if planned_action == PlannedRowAction.SHARE_PARENT_IDENTITY:
                # Without a SIMS client a child stays unassigned, as an ALLOCATE row does.
                if sims_client is None:
                    continue
                if sequence_reservation_failed:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note="SIMS allocation was skipped because a database-sequence ID could not be reserved",
                    )
                    continue
                group_children.append((planned_table, row_index, row_payload))
                continue

            if planned_action == PlannedRowAction.ALLOCATE and sims_client is not None:
                if sequence_reservation_failed:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note="SIMS allocation was skipped because a database-sequence ID could not be reserved",
                    )
                    continue
                sims_items.append(
                    SimsResolveItem(
                        entity_name=planned_table.entity_name,
                        row=row_payload,
                        approved_aggregate_id=None,
                    )
                )
                sims_targets.append((planned_table.entity_name, row_index))
                continue

            if planned_action == PlannedRowAction.EVALUATE_BRIDGE and sims_client is not None:
                if sequence_reservation_failed:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note="SIMS bridge resolution was skipped because a database-sequence ID could not be reserved",
                    )
                    continue
                bridge = await sims_client.derive_bridge_row(planned_table.entity_name, row_payload, submission_context)
                bridge_state = bridge.get("state")
                note = bridge.get("note")
                if bridge_state == ChangeRowState.DERIVED_BRIDGE_ROW.value:
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.DERIVED_BRIDGE_ROW,
                        note=note,
                    )
                else:
                    blocking_note = f"Bridge derivation for '{planned_table.entity_name}' could not determine whether the row is insertable"
                    if note:
                        blocking_note = f"{blocking_note}: {note}"
                    entity_assignments[row_index] = IdentityAssignment(
                        state=ChangeRowState.BLOCKED_UNRESOLVED,
                        note=blocking_note,
                    )
                continue

    # Children are added after every other item, so each parent's batch position is known.
    target_positions: dict[tuple[str, object], int] = {target: position for position, target in enumerate(sims_targets)}
    parent_targets: dict[tuple[str, object], tuple[str, object]] = {}
    for planned_table, row_index, row_payload in group_children:
        entity_name = planned_table.entity_name
        parent_row = planned_table.group_parent_rows[row_index]
        parent_position = target_positions.get((entity_name, parent_row))
        if parent_position is None:
            assignments[entity_name][row_index] = IdentityAssignment(
                state=ChangeRowState.BLOCKED_UNRESOLVED,
                note=(
                    f"Grouped row '{row_index}' of '{entity_name}' was not sent to SIMS "
                    f"because its parent row '{parent_row}' was not sent"
                ),
            )
            continue
        sims_items.append(SimsResolveItem(entity_name=entity_name, row=row_payload, shares_identity_with=parent_position))
        sims_targets.append((entity_name, row_index))
        parent_targets[(entity_name, row_index)] = (entity_name, parent_row)

    if sims_items and sims_client is not None:
        batch = await sims_client.resolve_batch(sims_items, submission_context)
        batch_error = batch.get("error")
        run_id_conflict = bool(batch.get("run_id_conflict"))
        if batch_error is not None:
            for entity_name, row_index in sims_targets:
                assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=batch_error,
                )
        else:
            outcomes: list[dict[str, Any]] = batch.get("outcomes", [])
            binding_set_uuid = batch.get("binding_set_uuid") or binding_set_uuid
            binding_set_state = batch.get("binding_set_state") or binding_set_state

            try:
                for outcome_index, (entity_name, row_index) in enumerate(sims_targets):
                    if outcome_index >= len(outcomes):
                        assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                            state=ChangeRowState.BLOCKED_UNRESOLVED,
                            note=f"SIMS returned no identity outcome for '{entity_name}' row '{row_index}'",
                        )
                        continue
                    item = sims_items[outcome_index]
                    outcome = outcomes[outcome_index]
                    target_id = outcome.get("target_id")
                    outcome_entity_spec = (target_model_entities or {}).get(entity_name)
                    if item.approved_aggregate_id is not None:
                        if target_id != item.approved_aggregate_id:
                            assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                                state=ChangeRowState.BLOCKED_UNRESOLVED,
                                note=(f"SIMS did not bind '{entity_name}' to approved aggregate ID {item.approved_aggregate_id}"),
                            )
                        else:
                            assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                                state=ChangeRowState.RECONCILED_CLASSIFIER,
                                target_id=target_id,
                                note=(f"Bound {entity_name} to approved aggregate ID {item.approved_aggregate_id}"),
                            )
                    elif item.shares_identity_with is not None:
                        parent_name, parent_row = parent_targets[(entity_name, row_index)]
                        assignments.setdefault(entity_name, {})[row_index] = _group_child_assignment(
                            entity_name, row_index, target_id, parent_row, assignments[parent_name][parent_row]
                        )
                    elif target_id is None:
                        assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                            state=ChangeRowState.BLOCKED_UNRESOLVED,
                            note=SIMS_AGGREGATE_ID_CAPABILITY_NOTE,
                        )
                    else:
                        tracked_identity_uuid = outcome.get("tracked_identity_uuid")
                        sims_outcome = outcome.get("outcome")
                        if sims_outcome is None:
                            sims_outcome = "new"

                        if (
                            sims_outcome == "matched"
                            and target_row_lookup is not None
                            and outcome_entity_spec is not None
                            and outcome_entity_spec.public_id
                        ):
                            table_name = outcome_entity_spec.target_table or entity_name
                            public_id_column = outcome_entity_spec.public_id
                            try:
                                normalized_target_id = int(target_id)
                                target_exists = await target_row_lookup.target_id_exists(
                                    table_name,
                                    public_id_column,
                                    normalized_target_id,
                                )
                                target_id_existence_results[(table_name, public_id_column, normalized_target_id)] = target_exists
                            except Exception as exc:  # pylint: disable=broad-exception-caught
                                assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                                    note=(
                                        f"Could not check whether target ID {target_id} exists in "
                                        f"'{table_name}.{public_id_column}': {exc}"
                                    ),
                                )
                            else:
                                if target_exists:
                                    assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                                        state=ChangeRowState.EXISTING_ENTITY,
                                        target_id=target_id,
                                        note=(
                                            f"SIMS matched an earlier binding to target ID {target_id}, which exists in "
                                            f"'{table_name}.{outcome_entity_spec.public_id}'; the row is referenced and not inserted"
                                        ),
                                    )
                                    referenced_existing_rows.setdefault(entity_name, {})[row_index] = int(target_id)
                                else:
                                    assignments.setdefault(entity_name, {})[row_index] = _new_entity_assignment(
                                        entity_name,
                                        row_index,
                                        target_id,
                                        tracked_identity_uuid,
                                        note=(
                                            f"Allocated {entity_name}; SIMS matched an earlier binding to target ID {target_id} "
                                            "that is not yet in SEAD, so the row is inserted"
                                        ),
                                    )
                        else:
                            assignments.setdefault(entity_name, {})[row_index] = _new_entity_assignment(
                                entity_name, row_index, target_id, tracked_identity_uuid, note=f"Allocated {entity_name}"
                            )
                    sims_assigned_rows.append((entity_name, row_index))
            except Exception as exc:  # pylint: disable=broad-exception-caught
                raise BindingSetRunInterrupted(binding_set_uuid, binding_set_state) from exc

    if sims_client is not None and binding_set_uuid:
        if not binding_set_state:
            try:
                binding_set_state = await sims_client.get_binding_set_state(binding_set_uuid)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                raise BindingSetRunInterrupted(binding_set_uuid, None) from exc

        if binding_set_state != "confirmed":
            assignments_if_confirmed = {entity_name: dict(entity_assignments) for entity_name, entity_assignments in assignments.items()}
            for entity_name, row_index in sims_assigned_rows:
                assignments.setdefault(entity_name, {})[row_index] = IdentityAssignment(
                    state=ChangeRowState.BLOCKED_UNRESOLVED,
                    note=binding_set_confirmation_note(binding_set_uuid, binding_set_state),
                )
                referenced_rows = referenced_existing_rows.get(entity_name)
                if referenced_rows is not None:
                    referenced_rows.pop(row_index, None)
                    if not referenced_rows:
                        referenced_existing_rows.pop(entity_name)

    return IdentityOrchestrationResult(
        assignments=assignments,
        binding_set_uuid=binding_set_uuid,
        binding_set_state=binding_set_state,
        referenced_existing_rows=referenced_existing_rows,
        target_id_existence_results=target_id_existence_results,
        assignments_if_confirmed=assignments_if_confirmed,
        run_id_conflict=run_id_conflict,
    )


def _new_entity_assignment(
    entity_name: str,
    row_index: object,
    target_id: int,
    tracked_identity_uuid: object,
    *,
    note: str,
) -> IdentityAssignment:
    """Return the assignment for a row that SIMS gave a new identity; blocks the row when SIMS returned no UUID."""
    if not tracked_identity_uuid:
        return IdentityAssignment(
            state=ChangeRowState.BLOCKED_UNRESOLVED,
            note=f"SIMS returned no tracked identity UUID for '{entity_name}' row '{row_index}' with target ID {target_id}",
        )
    return IdentityAssignment(
        state=ChangeRowState.NEWLY_ALLOCATED_ENTITY,
        target_id=target_id,
        note=note,
        tracked_identity_uuid=str(tracked_identity_uuid),
    )


def _group_child_assignment(
    entity_name: str,
    row_index: object,
    target_id: int | None,
    parent_row: object,
    parent_assignment: IdentityAssignment,
) -> IdentityAssignment:
    """Return a grouped child's assignment from its parent's assignment and the child's SIMS target ID.

    A resolved child references the parent's target ID, so only the parent row can be inserted.
    """
    if parent_assignment.state not in {ChangeRowState.NEWLY_ALLOCATED_ENTITY, ChangeRowState.EXISTING_ENTITY}:
        return IdentityAssignment(
            state=ChangeRowState.BLOCKED_UNRESOLVED,
            note=f"Grouped row '{row_index}' of '{entity_name}' is blocked because its parent row '{parent_row}' is blocked",
        )
    if target_id is None or target_id != parent_assignment.target_id:
        return IdentityAssignment(
            state=ChangeRowState.BLOCKED_UNRESOLVED,
            note=(
                f"SIMS returned target ID {target_id} for grouped row '{row_index}' of '{entity_name}', "
                f"not its parent's ID {parent_assignment.target_id}"
            ),
        )
    return IdentityAssignment(state=ChangeRowState.EXISTING_ENTITY, target_id=target_id)
