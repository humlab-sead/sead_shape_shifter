"""Test data for new tracked rows: their SIMS UUIDs and the submission that records them.

A run that adds tracked rows needs a ``public_uuid`` column on each tracked entity and a
``submission`` entity in the target model. A model with that entity also needs a trusted
project context and a confirmed provider row.
"""

from copy import deepcopy
from typing import Any
from uuid import NAMESPACE_OID, uuid5

from ingesters.sead_change_request.contracts import (
    FIXED_PROVIDER_TARGET_TABLE,
    ChangeRowState,
    TrustedProjectContext,
)
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import EntitySpec, TargetModel

EXISTING_SUBMISSION_ID = 9001
"""Submission ID used when a test is not about the submission row, so that no row is added for it."""

PROVIDER_CODE = "SEAD"
PROVIDER_ID = 51

SUBMISSION_ENTITIES: dict[str, dict[str, Any]] = {
    "submission_state": {"role": "classifier", "public_id": "submission_state_id", "target_table": "tbl_submission_states"},
    "data_provider": {"role": "lookup", "public_id": "data_provider_id", "target_table": "tbl_data_providers"},
    "submission": {"role": "fact", "public_id": "submission_id", "target_table": "tbl_submissions", "public_uuid": "submission_uuid"},
}


# The columns of the submission row that the ingester builds. A model that writes the row must list them.
SUBMISSION_COLUMNS: dict[str, dict[str, Any]] = {
    name: {}
    for name in (
        "submission_state_id biblio_id upload_date submission_date submission_identifier issue_identifier author notes "
        "data_provider_id submission_name source_name data_types"
    ).split()
}


def tracked_uuid(entity_name: str, target_id: object) -> str:
    """Return the fixed UUID that a SIMS double issues for one entity and target ID."""
    return str(uuid5(NAMESPACE_OID, f"{entity_name}:{target_id}"))


def with_public_uuids(model: dict[str, Any] | TargetModel) -> dict[str, Any]:
    """Return a copy of a target model payload that names a UUID column on every tracked entity."""
    model = model.model_dump(exclude_unset=True) if isinstance(model, TargetModel) else deepcopy(model)
    for entity_name, entity in model["entities"].items():
        if resolve_effective_identity(EntitySpec.model_validate(entity)).identity_tracking in {"tracked", "reconciled"}:
            entity.setdefault("public_uuid", f"{entity_name}_uuid")
    return model


class ProviderRowChecker:
    """Target lookup that knows only the provider row and has no other rows."""

    # pylint: disable=unused-argument

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        return table_name == FIXED_PROVIDER_TARGET_TABLE and filters.get("data_provider_id") == PROVIDER_ID

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool:
        return False


def with_tracked_rows(extra: dict[str, Any]) -> dict[str, Any]:
    """Return ingester ``extra`` settings that allow the run to add tracked rows.

    Names the UUID columns, and gives UUIDs to new rows supplied as ``identity_assignments``.
    When the target model has no ``submission`` entity, adds the submission entities and
    states that the submission already exists, so the run adds no extra rows. A supplied
    ``FakeCollisionChecker`` is given the provider row.
    """
    extra = dict(extra)
    model = with_public_uuids(extra["target_model"])
    assignments = {entity_name: _with_uuids(entity_name, rows) for entity_name, rows in extra.get("identity_assignments", {}).items()}

    if "submission" not in model["entities"]:
        model["entities"] = {**SUBMISSION_ENTITIES, **model["entities"]}
        assignments["submission"] = {0: {"state": ChangeRowState.EXISTING_ENTITY, "target_id": EXISTING_SUBMISSION_ID}}
        context = extra.get("trusted_project_context") or _trusted_context(extra["submission_context"])
        extra["trusted_project_context"] = context
        checker = extra.get("collision_checker")
        if checker is None:
            extra["collision_checker"] = ProviderRowChecker()
        else:
            checker.rows.add(
                (
                    FIXED_PROVIDER_TARGET_TABLE,
                    (("data_provider_code", context.provider_code), ("data_provider_id", context.data_provider_id)),
                )
            )

    extra["target_model"] = model
    if assignments:
        extra["identity_assignments"] = assignments
    return extra


def _with_uuids(entity_name: str, rows: dict[object, dict[str, Any]]) -> dict[object, dict[str, Any]]:
    """Return the assignments of one entity with a UUID on each newly allocated row."""
    return {
        row_index: (
            {"tracked_identity_uuid": tracked_uuid(entity_name, assignment.get("target_id")), **assignment}
            if assignment.get("state") == ChangeRowState.NEWLY_ALLOCATED_ENTITY
            else assignment
        )
        for row_index, assignment in rows.items()
    }


def _trusted_context(submission_context: dict[str, Any]) -> TrustedProjectContext:
    """Return the trusted project context that matches a test's submission context."""
    return TrustedProjectContext(
        project_name=str(submission_context["project_name"]),
        provider_code=PROVIDER_CODE,
        provider_schema="test-pilot",
        scope_name=str(submission_context.get("scope_name") or "provider://mal/test-pilot"),
        data_provider_id=PROVIDER_ID,
    )
