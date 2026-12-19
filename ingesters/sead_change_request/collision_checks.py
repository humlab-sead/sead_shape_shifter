"""Target-side collision checks for the SEAD change request ingester."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

import pandas as pd
import psycopg

from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRowState,
    IdentityResolutionResult,
    PlannedTable,
    ResolvedIdentityTable,
    TargetProjectionResult,
)
from ingesters.sead_change_request.staging_eligibility import PendingDeploymentMap
from src.reconciliation.curation import complete_unique_set_values
from src.reconciliation.mapping_model import LocalOnlyApproval, encode_local_key
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import EntitySpec, TargetModel

GENERATION_TIME_ROW_STATES: set[ChangeRowState] = {
    ChangeRowState.NEWLY_ALLOCATED_ENTITY,
    ChangeRowState.DERIVED_BRIDGE_ROW,
}
STAGED_ROW_STATES: set[ChangeRowState] = {
    ChangeRowState.NEWLY_ALLOCATED_ENTITY,
    ChangeRowState.DERIVED_BRIDGE_ROW,
    ChangeRowState.PENDING_DEPLOYMENT_ID,
}


class TargetCollisionChecker(Protocol):
    """Read-only checker used to detect target-side collisions before SQL generation."""

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool: ...

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool: ...


@dataclass(slots=True)
class CollisionCheckResult:
    """Collision diagnostics collected before change-package generation."""

    diagnostics: list[str] = field(default_factory=list)

    @property
    def has_conflicts(self) -> bool:
        return bool(self.diagnostics)


async def check_projected_collisions(
    projection_result: TargetProjectionResult,
    identity_result: IdentityResolutionResult,
    target_model: TargetModel,
    collision_checker: TargetCollisionChecker | None,
    pending: PendingDeploymentMap | None = None,
    *,
    change_package: ChangeRequestPackage | None = None,
    planned_tables: list[PlannedTable] | None = None,
    local_key_columns_by_entity: dict[str, tuple[str, ...]] | None = None,
    local_only_approvals: dict[str, dict[str, LocalOnlyApproval]] | None = None,
    known_target_id_results: Mapping[tuple[str, str, int], bool] | None = None,
) -> CollisionCheckResult:
    """Run target-side collision checks for rows that would be inserted.

    Bridge rows are checked on their complete unique sets, whether or not the
    bridge has an aggregate parent. A ``derived`` bridge must declare a unique set.
    Known target IDs are checked for every entity that is not ``derived``. With
    ``pending``, values that only exist after deployment are deferred to the
    deployment checks instead of being reported as misses.
    """
    diagnostics: list[str] = []
    row_states = STAGED_ROW_STATES if pending is not None else GENERATION_TIME_ROW_STATES

    for entity_name, projected_table in projection_result.tables.items():
        resolved_table: ResolvedIdentityTable | None = identity_result.tables.get(entity_name)
        entity_spec: EntitySpec | None = target_model.entities.get(entity_name)
        if resolved_table is None or entity_spec is None:
            continue

        insert_mask: pd.Series = resolved_table.row_states.isin(row_states)
        if pending is not None:
            insert_mask = insert_mask & ~_pending_row_mask(pending, entity_name, insert_mask.index)
        if not bool(insert_mask.any()):
            continue

        insert_frame: pd.DataFrame = projected_table.frame.loc[insert_mask]
        table_name: str = entity_spec.target_table or entity_name

        is_derived: bool = resolve_effective_identity(entity_spec).identity_tracking == "derived"
        is_keyed_bridge: bool = entity_spec.role == "bridge" and bool(entity_spec.unique_sets)
        if collision_checker is not None and (is_derived or is_keyed_bridge):
            diagnostics.extend(
                await _check_bridge_collisions(entity_name, table_name, entity_spec, insert_frame, collision_checker, pending)
            )
        if is_derived:
            continue

        if collision_checker is not None:
            diagnostics.extend(
                await _check_target_id_collisions(
                    entity_name,
                    table_name,
                    entity_spec,
                    insert_frame,
                    collision_checker,
                    known_target_id_results,
                )
            )

    if change_package is not None:
        diagnostics.extend(
            await _check_approved_new_unique_sets(
                change_package,
                projection_result,
                target_model,
                collision_checker,
                pending,
                planned_tables or [],
                local_key_columns_by_entity or {},
                local_only_approvals or {},
            )
        )

    return CollisionCheckResult(diagnostics=diagnostics)


async def _check_target_id_collisions(
    entity_name: str,
    table_name: str,
    entity_spec: EntitySpec,
    insert_frame: pd.DataFrame,
    collision_checker: TargetCollisionChecker,
    known_target_id_results: Mapping[tuple[str, str, int], bool] | None = None,
) -> list[str]:
    diagnostics: list[str] = []
    public_id_column: str | None = entity_spec.public_id

    if not public_id_column:
        return [f"Entity '{entity_name}' cannot run collision checks because public_id metadata is missing"]
    if public_id_column not in insert_frame.columns:
        return [f"Entity '{entity_name}' cannot run collision checks because '{public_id_column}' is missing from the projected frame"]

    for row_index, row in insert_frame.iterrows():
        target_id = row[public_id_column]
        if pd.isna(target_id):
            diagnostics.append(
                f"Entity '{entity_name}' row '{row_index}' cannot run collision checks because '{public_id_column}' is unresolved"
            )
            continue

        normalized_target_id = int(target_id)
        exists = (known_target_id_results or {}).get((table_name, public_id_column, normalized_target_id))
        if exists is None:
            exists = await collision_checker.target_id_exists(table_name, public_id_column, normalized_target_id)
        if exists:
            diagnostics.append(
                f"Entity '{entity_name}' row '{row_index}' collides "
                f"with existing target ID {normalized_target_id} in '{table_name}.{public_id_column}'"
            )

    return diagnostics


async def _check_bridge_collisions(
    entity_name: str,
    table_name: str,
    entity_spec: EntitySpec,
    insert_frame: pd.DataFrame,
    collision_checker: TargetCollisionChecker,
    pending: PendingDeploymentMap | None = None,
) -> list[str]:
    diagnostics: list[str] = []

    if not entity_spec.unique_sets:
        return [f"Bridge entity '{entity_name}' cannot run collision checks because unique_sets metadata is missing"]

    for row_index, row in insert_frame.iterrows():
        evaluable_sets = []
        deferred_sets = 0
        for unique_set in entity_spec.unique_sets:
            if any(column not in insert_frame.columns for column in unique_set):
                continue
            if any(pd.isna(row[column]) for column in unique_set):
                if pending is not None and any(pending.is_pending_foreign_key(entity_name, column, row_index) for column in unique_set):
                    deferred_sets += 1
                continue
            evaluable_sets.append(unique_set)

        if not evaluable_sets:
            if deferred_sets:
                continue
            diagnostics.append(
                f"Bridge entity '{entity_name}' row '{row_index}' cannot run collision checks "
                "because no complete unique_set is projected"
            )
            continue

        for unique_set in evaluable_sets:
            filters = {column: row[column] for column in unique_set}
            if await collision_checker.row_exists(table_name, filters):
                diagnostics.append(
                    f"Bridge entity '{entity_name}' row '{row_index}' collides with an existing "
                    f"target row in '{table_name}' on unique_set {unique_set}"
                )
                break

    return diagnostics


def _pending_row_mask(pending: PendingDeploymentMap, entity_name: str, index: pd.Index) -> pd.Series:
    """Return a mask of rows whose target ID is pending deployment."""
    mask = pending.pending_row_mask.get(entity_name)
    if mask is None:
        return pd.Series(False, index=index)
    return mask.reindex(index).fillna(False).astype(bool)


async def _check_approved_new_unique_sets(
    change_package: ChangeRequestPackage,
    projection_result: TargetProjectionResult,
    target_model: TargetModel,
    collision_checker: TargetCollisionChecker | None,
    pending: PendingDeploymentMap | None,
    planned_tables: list[PlannedTable],
    local_key_columns_by_entity: dict[str, tuple[str, ...]],
    local_only_approvals: dict[str, dict[str, LocalOnlyApproval]],
) -> list[str]:
    """Check complete unique sets for approved New inserts after applying curation."""
    diagnostics: list[str] = []
    planned_by_entity = {table.entity_name: table for table in planned_tables}
    insert_states = {ChangeRowState.NEWLY_ALLOCATED_ENTITY, ChangeRowState.PENDING_DEPLOYMENT_ID}

    for entity_name, package_table in change_package.tables.items():
        entity_spec = target_model.entities.get(entity_name)
        planned_table = planned_by_entity.get(entity_name)
        key_columns = local_key_columns_by_entity.get(entity_name, ())
        approvals = local_only_approvals.get(entity_name, {})
        projected_table = projection_result.tables.get(entity_name)
        if entity_spec is None or planned_table is None or not key_columns or not approvals or not entity_spec.unique_sets:
            continue

        target_table = entity_spec.target_table or entity_name
        if change_package.target_schema:
            target_table = f"{change_package.target_schema}.{target_table}"
        fk_columns = {
            parent.public_id
            for foreign_key in entity_spec.foreign_keys
            if (parent := target_model.entities.get(foreign_key.entity)) is not None and parent.public_id
        }
        seen: dict[tuple[tuple[str, ...], tuple[tuple[str, object], ...]], str] = {}

        for row_index in package_table.frame.index:
            if row_index not in package_table.row_states.index or package_table.row_states.at[row_index] not in insert_states:
                continue
            if row_index not in planned_table.frame.index or any(column not in planned_table.frame for column in key_columns):
                continue
            encoded_key = encode_local_key(
                list(key_columns),
                [planned_table.frame.at[row_index, column] for column in key_columns],
            )
            if encoded_key not in approvals:
                continue

            present_columns = package_table.columns_present_for_row(row_index)
            source_row = planned_table.frame.loc[row_index]
            business_key = ", ".join(f"{column}={source_row[column]!r}" for column in key_columns)
            business_key_label = f"business key {{{business_key}}}"
            package_row = package_table.frame.loc[row_index]
            projected_row = projected_table.frame.loc[row_index] if projected_table is not None else package_row

            for unique_set in entity_spec.unique_sets:
                values: dict[str, object] = {}
                deferred = False
                for column in unique_set:
                    if column == "system_id" or column not in present_columns:
                        break
                    if pending is not None and column in fk_columns and pending.is_pending_foreign_key(entity_name, column, row_index):
                        deferred = True
                        break
                    if column in fk_columns and column in projected_row.index:
                        values[column] = projected_row[column]
                    elif column in package_row.index:
                        values[column] = package_row[column]
                    else:
                        break
                else:
                    typed_values = complete_unique_set_values(unique_set, values)
                    if typed_values is None:
                        continue
                    batch_key = (tuple(unique_set), typed_values)
                    previous_key = seen.get(batch_key)
                    if previous_key is not None:
                        diagnostics.append(
                            f"Approved New inserts for '{entity_name}' have duplicate {business_key_label} and "
                            f"{previous_key} in target table '{target_table}' on unique_set {unique_set}"
                        )
                        continue
                    seen[batch_key] = business_key_label
                    filters = {column: values[column] for column in unique_set}
                    if collision_checker is None:
                        diagnostics.append(
                            f"Could not verify {business_key_label} in target table '{target_table}' on unique_set "
                            f"{unique_set}: target database checker is unavailable"
                        )
                        continue
                    try:
                        exists = await collision_checker.row_exists(target_table, filters)
                    except psycopg.Error as error:
                        diagnostics.append(
                            f"Could not verify {business_key_label} in target table '{target_table}' on unique_set "
                            f"{unique_set}: {error}"
                        )
                        continue
                    if exists:
                        diagnostics.append(
                            f"Approved New insert for {business_key_label} collides with target table "
                            f"'{target_table}' on unique_set {unique_set}"
                        )
                if deferred:
                    continue

    return diagnostics
