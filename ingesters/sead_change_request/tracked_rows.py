"""Rules for the tracked rows that a change request adds to SEAD.

A *tracked insert* is a packaged row in state ``NEWLY_ALLOCATED_ENTITY`` whose entity has
effective identity ``tracked`` or ``reconciled`` and a ``target_table``. SIMS issues its UUID,
and SEAD records which submission added it.
"""

import pandas as pd

from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRowState,
    IdentityResolutionResult,
    PlannedRowAction,
    PlannedTable,
)
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import EntitySpec, TargetModel

SUBMISSION_ENTITY = "submission"


def has_tracked_rows(spec: EntitySpec) -> bool:
    """Return ``True`` when new rows of the entity are tracked inserts."""
    return bool(spec.target_table) and resolve_effective_identity(spec).identity_tracking in {"tracked", "reconciled"}


def tracked_insert_mask(spec: EntitySpec, row_states: pd.Series) -> pd.Series:
    """Return the packaged rows that are tracked inserts."""
    if not has_tracked_rows(spec):
        return pd.Series(False, index=row_states.index)
    return row_states == ChangeRowState.NEWLY_ALLOCATED_ENTITY


def write_tracked_uuids(
    spec: EntitySpec,
    frame: pd.DataFrame,
    row_states: pd.Series,
    tracked_identity_uuids: pd.Series | None,
    row_column_presence: dict[object, frozenset[str]] | None,
) -> dict[object, frozenset[str]] | None:
    """Write the SIMS UUID to the ``public_uuid`` column of each tracked insert.

    Changes ``frame`` in place and returns the row column presence with that column added.
    A value supplied by the project is replaced, and is cleared when SIMS gave no UUID.
    """
    mask = tracked_insert_mask(spec, row_states)
    column = spec.public_uuid
    if not column or not mask.any():
        return row_column_presence

    frame[column] = frame[column].astype(object) if column in frame.columns else pd.Series(None, index=frame.index, dtype="object")
    for row_index in frame.index[mask]:
        uuid = None if tracked_identity_uuids is None else tracked_identity_uuids.at[row_index]
        frame.at[row_index, column] = None if pd.isna(uuid) else uuid

    if row_column_presence is None:
        return None
    tracked_indexes = set(frame.index[mask])
    return {
        row_index: columns | {column} if row_index in tracked_indexes else columns for row_index, columns in row_column_presence.items()
    }


def resolve_submission_id(identity_result: IdentityResolutionResult) -> int | None:
    """Return the target ID of the run's submission, whether it is new or already in SEAD."""
    submission_table = identity_result.tables.get(SUBMISSION_ENTITY)
    if submission_table is None:
        return None
    target_ids = submission_table.resolved_target_ids.dropna().unique()
    return int(target_ids[0]) if len(target_ids) == 1 else None


def tracked_model_diagnostics(planned_tables: list[PlannedTable], target_model: TargetModel) -> list[str]:
    """Return the reasons the target model cannot add the planned tracked rows.

    Needs no SIMS result, so a run stops before any ID is used.
    """
    diagnostics: list[str] = []
    adds_tracked_rows = False
    for planned_table in planned_tables:
        spec = target_model.entities.get(planned_table.entity_name)
        if spec is None or not has_tracked_rows(spec) or not (planned_table.planned_actions == PlannedRowAction.ALLOCATE).any():
            continue
        adds_tracked_rows = True
        if not spec.public_uuid:
            diagnostics.append(f"Entity '{planned_table.entity_name}' adds tracked rows but the target model gives it no public_uuid")

    if adds_tracked_rows and SUBMISSION_ENTITY not in target_model.entities:
        diagnostics.append(
            f"The target model has no '{SUBMISSION_ENTITY}' entity, so SEAD cannot record which submission adds the tracked rows"
        )
    return diagnostics


def tracked_row_diagnostics(change_package: ChangeRequestPackage, target_model: TargetModel) -> list[str]:
    """Return the tracked inserts in a package that cannot be written and recorded correctly."""
    diagnostics: list[str] = []
    for entity_name, package_table in change_package.tables.items():
        spec = target_model.entities[entity_name]
        mask = tracked_insert_mask(spec, package_table.row_states)
        if not mask.any():
            continue

        for row_index in package_table.frame.index[mask]:
            if not spec.public_uuid or pd.isna(package_table.frame.at[row_index, spec.public_uuid]):
                diagnostics.append(f"Entity '{entity_name}' row '{row_index}' is a new tracked row without a SIMS UUID")
        if change_package.submission_id is None:
            diagnostics.append(
                f"Entity '{entity_name}' adds tracked rows, but the change request has no submission ID to record them under"
            )
    return diagnostics
