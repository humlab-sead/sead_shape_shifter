"""Row planning for the SEAD change request ingester."""

from typing import Any

import pandas as pd
from pandas import Series

from ingesters.sead_change_request.contracts import PlannedRowAction, PlannedTable, SourceTableBundle
from ingesters.sead_change_request.preparation import PlannedBundle
from src.reconciliation.mapping_model import encode_local_key
from src.target_model.effective_identity import EffectiveIdentity, resolve_effective_identity
from src.target_model.models import EntitySpec


def _has_public_id_value(value: Any) -> bool:
    """Return True when a public_id value should count as present."""
    if isinstance(value, str):
        return bool(value.strip())
    return not bool(pd.isna(value))


def _values_equal_for_existing_row_planning(left: Any, right: Any) -> bool:
    """Compare mutable-field values while routing existing-row updates."""
    if pd.isna(left) and pd.isna(right):
        return True
    if isinstance(left, str) and isinstance(right, str):
        return left.strip() == right.strip()
    return left == right


def _missing_action_for(effective: EffectiveIdentity) -> PlannedRowAction:
    """Return the planned action for rows whose public ID is unresolved."""
    if effective.identity_tracking == "tracked":
        return PlannedRowAction.ALLOCATE
    if effective.identity_tracking == "reconciled":
        return PlannedRowAction.BLOCK_RECONCILIATION
    if effective.identity_tracking == "child":
        return PlannedRowAction.INHERIT_AGGREGATE
    raise ValueError(f"Effective identity_tracking '{effective.identity_tracking}' cannot plan a missing-public-ID action")


def _block_unsupported_group_children(
    aliases: dict[str, str],
    row_keys: dict[object, str],
    planned_actions: Series,
    blocked_row_reasons: dict[object, str],
    identity_tracking: str | None,
) -> None:
    """Block grouped rows when the entity cannot share its parent's reconciled ID."""
    for row_index, child_key in row_keys.items():
        if child_key not in aliases:
            continue
        parent_key = aliases[child_key]
        planned_actions.at[row_index] = PlannedRowAction.BLOCK_RECONCILIATION
        blocked_row_reasons[row_index] = (
            f"Grouped row '{child_key}' under parent '{parent_key}' cannot be submitted: shared group IDs require "
            f"reconciled identity tracking and non-database-sequence ID generation, not '{identity_tracking}'"
        )


def plan_table(
    entity_name: str,
    frame: pd.DataFrame,
    entity_spec: EntitySpec,
    *,
    mutable_fields: list[str] | None = None,
    existing_row_update_entities: set[str] | None = None,
    local_key_columns: tuple[str, ...] | None = None,
    approved_local_only_keys: set[str] | None = None,
    alias_parent_keys: dict[str, str] | None = None,
    staging: bool = False,
) -> PlannedTable:
    """Plan row actions for one entity table in a deterministic way.

    With ``staging`` enabled, an effective aggregate child is planned for
    ``DEFER_TO_DEPLOYMENT`` so no target ID is reserved during generation.
    Direct strategies keep their current actions.

    ``alias_parent_keys`` maps grouped child keys of a reconciled entity to their
    parent key. A child row is planned ``SHARE_PARENT_IDENTITY`` when its parent row
    is planned ``ALLOCATE``, and blocked otherwise.
    """
    diagnostics: list[str] = []
    effective = resolve_effective_identity(entity_spec)
    aliases = alias_parent_keys or {}
    key_columns = tuple(local_key_columns or ())
    row_keys: dict[object, str] = {}
    missing_key_columns = [column for column in key_columns if column not in frame.columns]
    if aliases:
        if not key_columns:
            raise ValueError(f"Entity '{entity_name}' has grouped rows but no local-key columns are configured")
        if missing_key_columns:
            raise ValueError(
                f"Entity '{entity_name}' cannot verify grouped rows because local-key columns are missing: "
                + ", ".join(missing_key_columns)
            )
    if key_columns and not missing_key_columns:
        row_keys = {
            row_index: encode_local_key(list(key_columns), [frame.at[row_index, column] for column in key_columns])
            for row_index in frame.index
        }
    supports_shared_group_ids = effective.identity_tracking == "reconciled" and entity_spec.public_id_generation != "database_sequence"

    if staging and effective.identity_tracking == "child":
        missing_action = PlannedRowAction.DEFER_TO_DEPLOYMENT
    elif entity_spec.public_id_generation == "database_sequence":
        if not entity_spec.target_table:
            raise ValueError(f"Entity '{entity_name}' uses database_sequence public ID generation but has no target_table")
        if entity_spec.identity_tracking is None or entity_spec.identity_tracking == "tracked":
            raise ValueError(
                f"Entity '{entity_name}' uses database_sequence public ID generation but must explicitly declare "
                "a non-tracked identity_tracking value; tracked identities must be allocated by SIMS"
            )
        missing_action = PlannedRowAction.RESERVE_DATABASE_ID
    elif effective.identity_tracking == "derived":
        if not entity_spec.unique_sets:
            diagnostics.append(f"Bridge entity '{entity_name}' has no unique_sets metadata; MVP Delivery uniqueness checks will be blocked")
        planned_actions = pd.Series([PlannedRowAction.EVALUATE_BRIDGE] * len(frame.index), index=frame.index, name="_planned_action")
        blocked_row_reasons: dict[object, str] = {}
        if aliases and not supports_shared_group_ids:
            _block_unsupported_group_children(aliases, row_keys, planned_actions, blocked_row_reasons, effective.identity_tracking)
        return PlannedTable(
            entity_name=entity_name,
            frame=frame,
            planned_actions=planned_actions,
            diagnostics=diagnostics,
            blocked_row_reasons=blocked_row_reasons,
        )
    else:
        missing_action = _missing_action_for(effective)

    public_id = entity_spec.public_id
    if not public_id:
        raise ValueError(f"Entity '{entity_name}' is missing target-model public_id metadata")
    if public_id not in frame.columns:
        raise ValueError(f"Entity '{entity_name}' is missing public_id column '{public_id}' in the source DataFrame")

    existing_mask = frame[public_id].map(_has_public_id_value)
    planned_actions = pd.Series(missing_action, index=frame.index, name="_planned_action")
    planned_actions.loc[existing_mask] = PlannedRowAction.REFERENCE_EXISTING
    blocked_row_reasons: dict[object, str] = {}
    group_parent_rows: dict[object, object] = {}

    if aliases and not supports_shared_group_ids:
        _block_unsupported_group_children(aliases, row_keys, planned_actions, blocked_row_reasons, effective.identity_tracking)

    if supports_shared_group_ids:
        approved_keys = approved_local_only_keys or set()
        allocation_allowed = effective.reconciliation in {"reconcile-exact", "reconcile-fuzzy"}

        child_rows = [row_index for row_index in frame.index if row_keys.get(row_index) in aliases]

        for row_index in frame.index[~existing_mask]:
            if row_index in child_rows:
                continue
            encoded_key = row_keys.get(row_index)
            if allocation_allowed and encoded_key in approved_keys:
                planned_actions.at[row_index] = PlannedRowAction.ALLOCATE
                continue

            planned_actions.at[row_index] = PlannedRowAction.BLOCK_RECONCILIATION
            if encoded_key in approved_keys and not allocation_allowed:
                blocked_row_reasons[row_index] = f"Local-only approval cannot allocate in reconciliation mode '{effective.reconciliation}'"
            else:
                blocked_row_reasons[row_index] = "No exported local-only approval authorizes allocation for this business key"

        # Children are planned after all other rows, because they depend on their parent row's action.
        for row_index in child_rows:
            child_key = row_keys[row_index]
            parent_key = aliases[child_key]
            if existing_mask.at[row_index]:
                planned_actions.at[row_index] = PlannedRowAction.BLOCK_RECONCILIATION
                blocked_row_reasons[row_index] = (
                    f"Grouped row '{child_key}' has its own public ID but is grouped under New parent '{parent_key}'"
                )
                continue

            parent_rows = [parent_row for parent_row, key in row_keys.items() if key == parent_key]
            if not parent_rows:
                problem = "has no current source row"
            elif len(parent_rows) > 1:
                problem = "matches more than one source row"
            elif planned_actions.at[parent_rows[0]] == PlannedRowAction.ALLOCATE:
                planned_actions.at[row_index] = PlannedRowAction.SHARE_PARENT_IDENTITY
                group_parent_rows[row_index] = parent_rows[0]
                continue
            elif parent_key not in approved_keys:
                problem = "has no committed New approval"
            else:
                problem = "is not planned for a new ID"
            planned_actions.at[row_index] = PlannedRowAction.BLOCK_RECONCILIATION
            blocked_row_reasons[row_index] = f"Grouped row '{child_key}' cannot be submitted: its parent '{parent_key}' {problem}"

        # A blocked grouped row with a public ID must not be re-planned as an existing row below.
        existing_mask = existing_mask & ~frame.index.isin(child_rows)

    if mutable_fields is not None and bool(existing_mask.any()):
        missing_requirements = _missing_mutable_field_requirements(frame, mutable_fields)
        if missing_requirements:
            planned_actions.loc[existing_mask] = PlannedRowAction.BLOCK_EXISTING_UPDATE
            diagnostics.append(
                "Entity "
                f"'{entity_name}' blocked existing-row update planning because mutable-field requirements are missing: "
                + ", ".join(missing_requirements)
            )
            return PlannedTable(
                entity_name=entity_name,
                frame=frame,
                planned_actions=planned_actions,
                mutable_fields=mutable_fields,
                diagnostics=diagnostics,
                blocked_row_reasons=blocked_row_reasons,
                group_parent_rows=group_parent_rows,
            )

        baseline_pairs = [(field_name, f"{field_name}__existing") for field_name in mutable_fields if field_name]
        update_candidate_rows: list[object] = []
        for row_index in frame.index[existing_mask]:
            is_no_op = True
            for current_column, baseline_column in baseline_pairs:
                if not _values_equal_for_existing_row_planning(
                    frame.at[row_index, current_column],
                    frame.at[row_index, baseline_column],
                ):
                    is_no_op = False
                    break

            if not is_no_op:
                update_candidate_rows.append(row_index)

        if existing_row_update_entities is not None and entity_name not in existing_row_update_entities:
            if update_candidate_rows:
                for row_index in update_candidate_rows:
                    planned_actions.at[row_index] = PlannedRowAction.BLOCK_EXISTING_UPDATE
                diagnostics.append(
                    f"Entity '{entity_name}' is outside the first existing-row update slice; existing-row updates are blocked"
                )
        else:
            for row_index in update_candidate_rows:
                planned_actions.at[row_index] = PlannedRowAction.UPDATE_EXISTING_CANDIDATE

    return PlannedTable(
        entity_name=entity_name,
        frame=frame,
        planned_actions=planned_actions,
        mutable_fields=mutable_fields,
        diagnostics=diagnostics,
        blocked_row_reasons=blocked_row_reasons,
        group_parent_rows=group_parent_rows,
    )


def plan_bundle(
    bundle: SourceTableBundle,
    target_model_entities: dict[str, EntitySpec],
    *,
    mutable_fields_by_entity: dict[str, list[str]] | None = None,
    existing_row_update_entities: set[str] | None = None,
    local_key_columns_by_entity: dict[str, tuple[str, ...]] | None = None,
    approved_local_only_keys_by_entity: dict[str, set[str]] | None = None,
    alias_parent_keys_by_entity: dict[str, dict[str, str]] | None = None,
    staging: bool = False,
) -> PlannedBundle:
    """Plan all source tables against the target model and collect diagnostics."""
    planned_tables: list[PlannedTable] = []
    errors: list[str] = []
    warnings: list[str] = list(bundle.warnings)
    infos: list[str] = []

    for entity_name, frame in bundle.tables.items():
        entity_spec = target_model_entities.get(entity_name)
        if entity_spec is None:
            errors.append(f"Source table '{entity_name}' is not present in the target model")
            continue

        try:
            planned_table = plan_table(
                entity_name,
                frame,
                entity_spec,
                mutable_fields=(mutable_fields_by_entity or {}).get(entity_name),
                existing_row_update_entities=existing_row_update_entities,
                local_key_columns=(local_key_columns_by_entity or {}).get(entity_name),
                approved_local_only_keys=(approved_local_only_keys_by_entity or {}).get(entity_name),
                alias_parent_keys=(alias_parent_keys_by_entity or {}).get(entity_name),
                staging=staging,
            )
        except ValueError as exc:
            errors.append(str(exc))
            continue

        planned_tables.append(planned_table)
        warnings.extend(planned_table.diagnostics)

        action_counts: Series = planned_table.planned_actions.value_counts(sort=False)
        action_summary = ", ".join(f"{int(count)} {action}" for action, count in action_counts.items())
        infos.append(f"Planned '{entity_name}': {action_summary}")

    if staging:
        errors.extend(staging_scope_errors(planned_tables))

    return PlannedBundle(tables=planned_tables, errors=errors, warnings=warnings, infos=infos)


def staging_scope_errors(planned_tables: list[PlannedTable]) -> list[str]:
    """Return errors for planned work that the isolated staging strategy cannot stage.

    Existing-row updates stay outside this strategy and must not be mixed into a
    staged dependency graph, so they fail explicitly instead of being dropped.
    """
    errors: list[str] = []
    for planned_table in planned_tables:
        update_rows = int((planned_table.planned_actions == PlannedRowAction.UPDATE_EXISTING_CANDIDATE).sum())
        blocked_update_rows = int((planned_table.planned_actions == PlannedRowAction.BLOCK_EXISTING_UPDATE).sum())
        if update_rows:
            errors.append(
                f"Entity '{planned_table.entity_name}' has {update_rows} existing-row update row(s); "
                "the inline staging strategy does not support existing-row updates"
            )
        elif blocked_update_rows:
            errors.append(
                f"Entity '{planned_table.entity_name}' has {blocked_update_rows} blocked existing-row update row(s); "
                "the inline staging strategy does not support existing-row updates"
            )
    return errors


def _missing_mutable_field_requirements(frame: pd.DataFrame, mutable_fields: list[str]) -> list[str]:
    """Return missing mutable-field requirements needed for existing-row update routing."""
    missing: list[str] = []
    for field_name in mutable_fields:
        current_column = field_name.strip() if isinstance(field_name, str) else ""
        if not current_column:
            continue
        baseline_column = f"{current_column}__existing"
        if current_column not in frame.columns:
            missing.append(current_column)
            continue
        if baseline_column not in frame.columns:
            missing.append(baseline_column)
    return missing
