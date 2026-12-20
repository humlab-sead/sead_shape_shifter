"""PK/FK target projection for the SEAD change request ingester."""

import pandas as pd

from ingesters.sead_change_request.contracts import (
    IdentityResolutionResult,
    PlannedRowAction,
    PlannedTable,
    ProjectedTable,
    ResolvedIdentityTable,
    TargetProjectionResult,
)
from ingesters.sead_change_request.package_builder import INSERTABLE_ROW_STATES, REFERENCE_ROW_STATES
from ingesters.sead_change_request.staging_eligibility import PendingDeploymentMap
from ingesters.sead_change_request.submission_tables import DERIVED_REFERENCE_TABLES
from src.target_model.models import EntitySpec, ForeignKeySpec, TargetModel

UNWRITTEN_ACTIONS: frozenset[PlannedRowAction] = frozenset({PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.SHARE_PARENT_IDENTITY})
"""Planned actions of rows that only supply an ID for links. The change request never writes these rows."""


def project_target_ids(
    identity_result: IdentityResolutionResult,
    target_model: TargetModel,
    planned_tables: list[PlannedTable] | None = None,
    pending: PendingDeploymentMap | None = None,
    foreign_key_value_sources: dict[str, dict[str, str]] | None = None,
) -> TargetProjectionResult:
    """Replace local identity values with target-facing PK/FK values.

    Required values and unresolved foreign keys are only reported for rows that can be written.
    Rows that only refer to an existing target ID may lack them.

    Conditional foreign keys are evaluated from the final reconciled row states, so
    ``planned_tables`` carries the planned row actions that distinguish an accepted
    existing-row update from a reference-only match.

    ``pending`` marks values that are only available after deployment. Those values
    are left unresolved without adding a diagnostic, because they are intentional
    rather than missing. Deployment validates them after allocation.
    """
    tables: dict[str, ProjectedTable] = {}
    diagnostics: list[str] = []
    planned_table_lookup: dict[str, PlannedTable] = {planned_table.entity_name: planned_table for planned_table in planned_tables or []}
    direct_fk_targets = _direct_fk_targets(foreign_key_value_sources)

    for entity_name, resolved_table in identity_result.tables.items():
        entity_spec: EntitySpec = target_model.entities[entity_name]
        frame: pd.DataFrame = resolved_table.frame.copy()
        table_diagnostics: list[str] = []

        if entity_spec.public_id:
            frame[entity_spec.public_id] = resolved_table.resolved_target_ids.astype("Int64")
            unresolved_pk_mask = frame[entity_spec.public_id].isna()
            if pending is not None:
                unresolved_pk_mask = unresolved_pk_mask & ~_pending_row_mask(pending, entity_name, frame.index)
            unresolved_pk_count = int(unresolved_pk_mask.sum())
            if unresolved_pk_count:
                table_diagnostics.append(
                    f"Entity '{entity_name}' has {unresolved_pk_count} row(s) without a resolved target ID for '{entity_spec.public_id}'"
                )

        checked_mask = _checked_row_mask(planned_table_lookup.get(entity_name), resolved_table)
        table_diagnostics.extend(_required_column_diagnostics(entity_name, entity_spec, frame.loc[checked_mask], target_model))

        for foreign_key in entity_spec.foreign_keys:
            if foreign_key.entity in direct_fk_targets.get(entity_name, set()):
                continue
            if foreign_key.required_when is not None:
                table_diagnostics.extend(
                    _project_conditional_foreign_key(
                        entity_name,
                        foreign_key,
                        resolved_table,
                        frame,
                        target_model,
                        identity_result,
                        planned_table_lookup.get(entity_name),
                        pending,
                    )
                )
                continue

            remote_entity = foreign_key.entity
            remote_spec = target_model.entities.get(remote_entity)
            if remote_spec is None or not remote_spec.public_id:
                table_diagnostics.append(
                    f"Entity '{entity_name}' cannot project foreign key to '{remote_entity}' because the target public_id is undefined"
                )
                continue

            fk_column = remote_spec.public_id
            missing_fk_diagnostic = _missing_required_fk_diagnostic(entity_name, foreign_key, fk_column, frame.loc[checked_mask])
            if missing_fk_diagnostic is not None:
                table_diagnostics.append(missing_fk_diagnostic)
            if fk_column not in frame.columns:
                continue
            if not bool(frame[fk_column].notna().any()):
                continue

            has_checked_value = bool(frame.loc[checked_mask, fk_column].notna().any())
            remote_table = identity_result.tables.get(remote_entity)
            if remote_table is None:
                if has_checked_value:
                    table_diagnostics.append(
                        f"Entity '{entity_name}' cannot project foreign key '{fk_column}' because "
                        f"resolved table '{remote_entity}' is missing"
                    )
                continue

            if "system_id" not in remote_table.frame.columns:
                if has_checked_value:
                    table_diagnostics.append(
                        f"Entity '{entity_name}' cannot project foreign key '{fk_column}' "
                        f"because resolved table '{remote_entity}' has no system_id column"
                    )
                continue

            remote_mapping = _build_remote_id_mapping(remote_table.frame["system_id"], remote_table.resolved_target_ids)
            projected_fk = frame[fk_column].map(remote_mapping).astype("Int64")
            deferred_mask = _pending_foreign_key_mask(pending, entity_name, fk_column, frame.index)
            unresolved_fk_count = int((checked_mask & frame[fk_column].notna() & projected_fk.isna() & ~deferred_mask).sum())
            frame[fk_column] = projected_fk
            if unresolved_fk_count:
                table_diagnostics.append(f"Entity '{entity_name}' has {unresolved_fk_count} unresolved FK value(s) for '{fk_column}'")

        tables[entity_name] = ProjectedTable(entity_name=entity_name, frame=frame, diagnostics=table_diagnostics)
        diagnostics.extend(table_diagnostics)

    return TargetProjectionResult(tables=tables, diagnostics=diagnostics)


def _required_fk_columns(entity_spec: EntitySpec, target_model: TargetModel) -> set[str]:
    """Return the FK column names of required foreign keys that have a target public_id."""
    return {
        remote_spec.public_id
        for foreign_key in entity_spec.foreign_keys
        if foreign_key.required and (remote_spec := target_model.entities.get(foreign_key.entity)) is not None and remote_spec.public_id
    }


def _required_column_diagnostics(
    entity_name: str,
    entity_spec: EntitySpec,
    frame: pd.DataFrame,
    target_model: TargetModel,
) -> list[str]:
    """Return diagnostics for required target columns that are absent or hold null values.

    Skips nullable and generated columns, the entity's own public ID, and the columns of required foreign keys.
    Skips the reference tables that the ingester derives for a submission, which hold an existing ID and no row data.
    Reads only the frame; does not call SIMS.
    """
    diagnostics: list[str] = []
    if "submission" in target_model.entities and entity_name in DERIVED_REFERENCE_TABLES:
        return diagnostics
    required_fk_columns = _required_fk_columns(entity_spec, target_model)
    for column_name, column_spec in entity_spec.columns.items():
        if (
            frame.empty  # pylint: disable=too-many-boolean-expressions
            or not column_spec.required
            or column_spec.nullable is True
            or column_spec.generated
            or column_name == entity_spec.public_id
            or column_name in required_fk_columns
        ):
            continue
        if column_name not in frame.columns:
            diagnostics.append(f"Entity '{entity_name}' is missing required target column '{column_name}'")
            continue
        missing_value_count = int(frame[column_name].isna().sum())
        if missing_value_count:
            diagnostics.append(f"Entity '{entity_name}' has {missing_value_count} null value(s) in required target column '{column_name}'")
    return diagnostics


def _missing_required_fk_diagnostic(
    entity_name: str,
    foreign_key: ForeignKeySpec,
    fk_column: str,
    frame: pd.DataFrame,
) -> str | None:
    """Return a diagnostic when a required FK column is absent or holds null values, otherwise None."""
    if not foreign_key.required:
        return None
    if fk_column not in frame.columns:
        if frame.empty:
            return None
        return f"Entity '{entity_name}' is missing required FK column '{fk_column}' for '{foreign_key.entity}'"
    missing_required_fk_count = int(frame[fk_column].isna().sum())
    if missing_required_fk_count:
        return f"Entity '{entity_name}' has {missing_required_fk_count} missing required FK value(s) for '{fk_column}'"
    return None


def known_required_value_diagnostics(
    planned_tables: list[PlannedTable],
    target_model: TargetModel,
    foreign_key_value_sources: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    """Return required-value diagnostics that need no SIMS result.

    Checks required target columns and required foreign key columns in the planned
    row data, and returns the same text as ``project_target_ids``. Does not check
    identity assignment, target-ID lookup, foreign keys declared as
    ``foreign_key_value_sources: public_id``, or conditional foreign keys
    (``required_when``); those are checked after SIMS. Skips rows that are never written, such as
    references to existing SEAD rows. Does not call SIMS or change the tables.
    """
    direct_fk_targets = _direct_fk_targets(foreign_key_value_sources)
    diagnostics: list[str] = []
    for planned_table in planned_tables:
        entity_name = planned_table.entity_name
        entity_spec = target_model.entities.get(entity_name)
        if entity_spec is None:
            continue
        frame = planned_table.frame.loc[~planned_table.planned_actions.isin(UNWRITTEN_ACTIONS)]
        diagnostics.extend(_required_column_diagnostics(entity_name, entity_spec, frame, target_model))
        for foreign_key in entity_spec.foreign_keys:
            if foreign_key.entity in direct_fk_targets.get(entity_name, set()) or foreign_key.required_when is not None:
                continue
            remote_spec = target_model.entities.get(foreign_key.entity)
            if remote_spec is None or not remote_spec.public_id:
                continue
            fk_diagnostic = _missing_required_fk_diagnostic(entity_name, foreign_key, remote_spec.public_id, frame)
            if fk_diagnostic is not None:
                diagnostics.append(fk_diagnostic)
    return diagnostics


def _direct_fk_targets(foreign_key_value_sources: dict[str, dict[str, str]] | None) -> dict[str, set[str]]:
    """Return target entities whose FK values are already target IDs."""
    return {
        source_entity: {target_entity for target_entity, value_source in target_sources.items() if value_source == "public_id"}
        for source_entity, target_sources in (foreign_key_value_sources or {}).items()
    }


def _project_conditional_foreign_key(
    entity_name: str,
    foreign_key: ForeignKeySpec,
    resolved_table: ResolvedIdentityTable,
    frame: pd.DataFrame,
    target_model: TargetModel,
    identity_result: IdentityResolutionResult,
    planned_table: PlannedTable | None,
    pending: PendingDeploymentMap | None = None,
) -> list[str]:
    """Project one conditional foreign key and report only the rows that need a value.

    The condition applies only to rows finally selected for insertion. Accepted
    existing-row updates keep their projected foreign key value, and matched rows
    that stay out of the package are not evaluated.
    """
    diagnostics: list[str] = []
    insert_mask: pd.Series = resolved_table.row_states.isin(INSERTABLE_ROW_STATES)
    update_mask: pd.Series = _build_packaged_update_mask(planned_table, resolved_table)
    packaged_mask: pd.Series = insert_mask | update_mask
    has_insert_rows = bool(insert_mask.any())

    remote_entity: str = foreign_key.entity
    remote_spec: EntitySpec | None = target_model.entities.get(remote_entity)
    if remote_spec is None or not remote_spec.public_id:
        if has_insert_rows:
            diagnostics.append(
                f"Entity '{entity_name}' cannot project conditional foreign key to '{remote_entity}' "
                "because the target public_id is undefined"
            )
        return diagnostics

    fk_column: str = remote_spec.public_id
    if fk_column not in frame.columns:
        if has_insert_rows:
            diagnostics.append(f"Entity '{entity_name}' is missing conditional FK column '{fk_column}' for '{remote_entity}'")
        return diagnostics

    if not bool(packaged_mask.any()):
        return diagnostics

    missing_conditional_fk_count = int(frame.loc[insert_mask, fk_column].isna().sum())
    if missing_conditional_fk_count:
        diagnostics.append(f"Entity '{entity_name}' has {missing_conditional_fk_count} missing conditional FK value(s) for '{fk_column}'")

    values_needing_projection: pd.Series = frame.loc[packaged_mask, fk_column]
    if not bool(values_needing_projection.notna().any()):
        return diagnostics

    remote_table = identity_result.tables.get(remote_entity)
    if remote_table is None:
        diagnostics.append(
            f"Entity '{entity_name}' cannot project conditional foreign key '{fk_column}' because "
            f"resolved table '{remote_entity}' is missing"
        )
        return diagnostics

    if "system_id" not in remote_table.frame.columns:
        diagnostics.append(
            f"Entity '{entity_name}' cannot project conditional foreign key '{fk_column}' "
            f"because resolved table '{remote_entity}' has no system_id column"
        )
        return diagnostics

    remote_mapping = _build_remote_id_mapping(remote_table.frame["system_id"], remote_table.resolved_target_ids)
    projected_fk: pd.Series = frame[fk_column].map(remote_mapping).astype("Int64")
    deferred_mask: pd.Series = _pending_foreign_key_mask(pending, entity_name, fk_column, frame.index)
    unresolved_conditional_fk_count = int(
        (values_needing_projection.notna() & projected_fk.loc[packaged_mask].isna() & ~deferred_mask.loc[packaged_mask]).sum()
    )
    frame[fk_column] = projected_fk
    if unresolved_conditional_fk_count:
        diagnostics.append(
            f"Entity '{entity_name}' has {unresolved_conditional_fk_count} unresolved conditional FK value(s) for '{fk_column}'"
        )

    return diagnostics


def _checked_row_mask(planned_table: PlannedTable | None, resolved_table: ResolvedIdentityTable) -> pd.Series:
    """Return a mask of the rows whose values must be complete.

    Leaves out rows that only refer to an existing or shared target ID, because they are not written.
    Blocked rows are included, so that their missing values are reported together with the block.
    """
    return ~resolved_table.row_states.isin(REFERENCE_ROW_STATES) | _build_packaged_update_mask(planned_table, resolved_table)


def _build_packaged_update_mask(planned_table: PlannedTable | None, resolved_table: ResolvedIdentityTable) -> pd.Series:
    """Return the accepted existing-row update candidates among the resolved rows."""
    if planned_table is None:
        return pd.Series(False, index=resolved_table.frame.index)

    return planned_table.planned_actions.reindex(resolved_table.frame.index) == PlannedRowAction.UPDATE_EXISTING_CANDIDATE


def _build_remote_id_mapping(system_ids: pd.Series, resolved_target_ids: pd.Series) -> dict[object, int]:
    """Create a mapping from local system_id values to resolved target IDs."""
    mapping: dict[object, int] = {}
    for row_index in system_ids.index:
        system_id = system_ids.loc[row_index]
        target_id = resolved_target_ids.loc[row_index]
        if pd.isna(system_id) or pd.isna(target_id):
            continue
        mapping[system_id] = int(target_id)
    return mapping


def _pending_row_mask(pending: PendingDeploymentMap | None, entity_name: str, index: pd.Index) -> pd.Series:
    """Return a mask of rows whose target ID is not available during generation."""
    empty = pd.Series(False, index=index)
    if pending is None:
        return empty

    mask = empty.copy()
    for source in (pending.pending_row_mask.get(entity_name), pending.deferred_public_id_mask.get(entity_name)):
        if source is None:
            continue
        mask = mask | source.reindex(index).fillna(False).astype(bool)
    return mask


def _pending_foreign_key_mask(
    pending: PendingDeploymentMap | None,
    entity_name: str,
    column_name: str,
    index: pd.Index,
) -> pd.Series:
    """Return a mask of rows whose foreign key value is pending deployment."""
    empty = pd.Series(False, index=index)
    if pending is None:
        return empty
    mask = pending.pending_fk_mask.get(entity_name, {}).get(column_name)
    if mask is None:
        return empty
    return mask.reindex(index).fillna(False).astype(bool)
