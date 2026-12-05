"""Fail-closed SIMS capability preflight for the SEAD change request ingester.

Compares the identity work planned for each entity against the SIMS capability
response before orchestration. Unsupported or incomplete operations are recorded
as blocking diagnostics that name the entity and the missing requirement. Child
and derived entities require no SIMS operation and are checked without blocking.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ingesters.sead_change_request.contracts import CapabilityPreflightResult, PlannedRowAction, PlannedTable
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import EntitySpec, TargetModel

SHARED_IDENTITY_REQUESTS = "shared_identity_requests"
"""Top-level capability flag, and required-operation name, for same-batch identity references."""


class EntityCapability(Protocol):
    """Capability entry for one entity type published by SIMS."""

    entity_type: str
    bind_existing: bool
    allocate_new: bool


class CapabilitiesSource(Protocol):
    """Versioned SIMS capability response consumed by preflight.

    Members are read-only properties so callers may pass any object whose
    ``entities`` is a sequence of capability entries, including Pydantic
    response models holding a mutable list. The top-level
    ``shared_identity_requests`` flag is read when grouped rows are planned; a
    response without it counts as not supporting them.
    """

    @property
    def version(self) -> str: ...

    @property
    def entities(self) -> Sequence[EntityCapability]: ...


def preflight_capabilities(
    planned: list[PlannedTable],
    target_model: TargetModel,
    capabilities: CapabilitiesSource,
    *,
    approved_existing_target_ids: dict[str, dict[object, int]] | None = None,
) -> CapabilityPreflightResult:
    """Return a capability check result for the planned identity work.

    Reads the target-model name and version, normalizes each planned entity's
    required SIMS operations from its effective identity mode, and records a
    blocking diagnostic when an operation is missing from the capability
    response or the entity type is not configured. Does not modify any input.
    """
    capability_by_type = {cap.entity_type: cap for cap in capabilities.entities}
    checked_entities: list[str] = []
    diagnostics: list[str] = []

    for planned_table in planned:
        entity_name = planned_table.entity_name
        entity_spec: EntitySpec | None = target_model.entities.get(entity_name)
        if entity_spec is None:
            continue

        checked_entities.append(entity_name)
        required = _required_sims_operations(
            entity_spec,
            planned_table,
            (approved_existing_target_ids or {}).get(entity_name),
        )
        if not required:
            continue

        capability = capability_by_type.get(entity_name)
        if capability is None:
            diagnostics.append(f"Entity '{entity_name}' is not configured in SIMS capabilities")
            continue

        if "allocate_new" in required and not capability.allocate_new:
            diagnostics.append(f"Operation 'allocate_new' is not supported for entity type '{entity_name}'")
        if "bind_existing" in required and not capability.bind_existing:
            diagnostics.append(f"Operation 'bind_existing' is not supported for entity type '{entity_name}'")
        if SHARED_IDENTITY_REQUESTS in required and getattr(capabilities, SHARED_IDENTITY_REQUESTS, False) is not True:
            diagnostics.append(
                f"SIMS does not support shared identity requests ('{SHARED_IDENTITY_REQUESTS}'); "
                f"grouped New rows of '{entity_name}' cannot be submitted"
            )

    return CapabilityPreflightResult(
        model_name=target_model.model.name,
        model_version=target_model.model.version,
        checked_entities=checked_entities,
        diagnostics=diagnostics,
    )


def has_sims_identity_operations(
    planned: list[PlannedTable],
    target_model: TargetModel,
    *,
    approved_existing_target_ids: dict[str, dict[object, int]] | None = None,
) -> bool:
    """Return whether planned rows require a SIMS identity operation."""
    for planned_table in planned:
        entity_spec = target_model.entities.get(planned_table.entity_name)
        approved_targets = (approved_existing_target_ids or {}).get(planned_table.entity_name)
        if entity_spec is not None and _required_sims_operations(entity_spec, planned_table, approved_targets):
            return True
    return False


def _required_sims_operations(
    spec: EntitySpec,
    planned_table: PlannedTable,
    approved_existing_target_ids: dict[object, int] | None = None,
) -> set[str]:
    """Return the SIMS operations required by the rows actually planned for an entity."""
    effective = resolve_effective_identity(spec)
    required: set[str] = set()

    if effective.identity_tracking in {"tracked", "reconciled"} and bool(
        (planned_table.planned_actions == PlannedRowAction.ALLOCATE).any()
    ):
        required.add("allocate_new")

    if bool((planned_table.planned_actions == PlannedRowAction.SHARE_PARENT_IDENTITY).any()):
        required.update({"allocate_new", SHARED_IDENTITY_REQUESTS})

    existing_actions = {PlannedRowAction.REFERENCE_EXISTING, PlannedRowAction.UPDATE_EXISTING_CANDIDATE}
    if approved_existing_target_ids and any(
        row_index in approved_existing_target_ids and action in existing_actions
        for row_index, action in planned_table.planned_actions.items()
    ):
        required.add("bind_existing")

    return required
