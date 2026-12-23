"""Validation and ingestion result builders for the SEAD change request ingester."""

from dataclasses import dataclass
from typing import Any

from loguru import logger

from backend.app.ingesters.protocol import IngestionResult, ValidationResult
from ingesters.sead_change_request.input_resolution import InputResolutionError
from ingesters.sead_change_request.orchestration import SIMS_AGGREGATE_ID_CAPABILITY_NOTE
from ingesters.sead_change_request.package_builder import skipped_column_warnings
from ingesters.sead_change_request.preparation import PreparationResult


def build_validation_result(preparation: PreparationResult) -> ValidationResult:
    """Build the protocol validation result from a shared preparation output."""
    validation_errors = (
        preparation.planned.errors
        + preparation.projection_result.diagnostics
        + preparation.direct_fk_diagnostics
        + preparation.tracked_row_diagnostics
    )
    if preparation.preflight_result is not None:
        validation_errors = validation_errors + preparation.preflight_result.diagnostics
    warnings = list(preparation.planned.warnings)
    if preparation.change_package is not None:
        warnings.extend(skipped_column_warnings(preparation.change_package))

    if preparation.resolution_result.blocked_rows:
        validation_errors.extend(preparation.resolution_result.diagnostics)
    else:
        warnings.extend(preparation.resolution_result.diagnostics)
    validation_errors.extend(preparation.binding_set_diagnostics)

    return ValidationResult(
        is_valid=len(validation_errors) == 0,
        errors=validation_errors,
        warnings=warnings,
        infos=build_validation_infos(preparation),
        pending_confirmation_report=preparation.pending_confirmation_report,
        run_id_conflict=preparation.orchestration_result.run_id_conflict,
    )


def build_validation_infos(preparation: PreparationResult) -> list[str]:
    """Build the informational validation messages from a shared preparation output."""
    total_rows = sum(len(frame.index) for frame in preparation.inputs.bundle.tables.values())
    infos: list[str] = [
        f"Validated DataFrame-first handoff with {len(preparation.inputs.bundle.tables)} table(s)",
        f"Validated {total_rows} row(s) across the source bundle",
        f"Validated target model with {len(preparation.inputs.target_model.entities)} entity definition(s)",
        (
            f"Validated submission context for '{preparation.inputs.submission_context.submission_name}' "
            f"in project '{preparation.inputs.submission_context.project_name}'"
        ),
    ]

    if preparation.inputs.bundle.source_name:
        infos.append(f"Source bundle name: {preparation.inputs.bundle.source_name}")

    if preparation.inputs.submission_context.datatype:
        infos.append(f"Submission context datatype: {preparation.inputs.submission_context.datatype}")

    infos.extend(
        [f"Submission timestamp: {preparation.inputs.submission_context.timestamp.isoformat()}"]
        + (
            [f"Binding Set UUID: {preparation.inputs.submission_context.binding_set_uuid}"]
            if preparation.inputs.submission_context.binding_set_uuid
            else []
        )
        + (
            [f"Requested CR name: {preparation.inputs.submission_context.change_request_name}"]
            if preparation.inputs.submission_context.change_request_name
            else []
        )
        + preparation.planned.infos
        + summarize_identity_work(preparation)
        + preparation.outcome_summary.diagnostics
        + [
            f"Resolved identity tables: {len(preparation.resolution_result.tables)}",
            f"Blocked rows after identity resolution: {preparation.resolution_result.blocked_rows}",
            f"Projected tables: {len(preparation.projection_result.tables)}",
        ]
    )
    if preparation.inputs.submission_context.dry_run:
        infos.append(
            "Identity resolution used a local SIMS stand-in. Validate did not check whether SIMS would reuse existing "
            "identities, accept the business-key contract or batch, or require Binding Set confirmation."
        )
    return infos


def summarize_identity_work(preparation: PreparationResult) -> list[str]:
    """Summarize the planned identity work for validation reporting."""
    work_plan = preparation.planned.work_plan
    group_children = f", {work_plan.total_group_child_rows} group_child" if work_plan.total_group_child_rows > 0 else ""
    return [
        (
            "Identity work queues: "
            f"{work_plan.total_existing_rows} existing, "
            f"{work_plan.total_update_candidate_rows} update_candidate, "
            f"{work_plan.total_blocked_existing_update_rows} blocked_existing_update, "
            f"{work_plan.total_allocation_rows} allocation, "
            f"{work_plan.total_blocked_reconciliation_rows} blocked_reconciliation, "
            f"{work_plan.total_bridge_rows} bridge, "
            f"{work_plan.total_inherit_rows} inherit"
            f"{group_children}"
        )
    ]


def build_validation_input_failure(exc: InputResolutionError) -> ValidationResult:
    """Build a validation failure result for expected input-resolution errors."""
    logger.warning("SEAD change request validation failed while resolving {} input: {}", exc.scope, exc.user_message)
    return ValidationResult(is_valid=False, errors=[exc.user_message], warnings=list(exc.warnings), infos=[])


def build_ingestion_input_failure(exc: InputResolutionError) -> IngestionResult:
    """Build an ingestion failure result for expected input-resolution errors."""
    logger.warning("SEAD change request ingest failed while resolving {} input: {}", exc.scope, exc.user_message)
    return IngestionResult.create_failed_result(message=exc.ingest_message, details=exc.user_message)


@dataclass(frozen=True, slots=True)
class PreconditionFailure:
    """A preparation precondition failure with its message and diagnostics."""

    message: str
    diagnostics: list[str]
    pending_confirmation_report: dict[str, Any] | None = None


def find_precondition_failure(preparation: PreparationResult) -> PreconditionFailure | None:
    """Return the first preparation precondition failure, if any."""
    if preparation.preflight_result is not None and preparation.preflight_result.has_blockers:
        return PreconditionFailure(
            message="SIMS capability preflight failed",
            diagnostics=list(preparation.preflight_result.diagnostics + preparation.binding_set_diagnostics),
        )

    if preparation.planned.errors:
        return PreconditionFailure(
            message="Validation failed",
            diagnostics=list(preparation.planned.errors + preparation.binding_set_diagnostics),
        )

    if preparation.direct_fk_diagnostics:
        return PreconditionFailure(
            message="Direct foreign-key validation failed",
            diagnostics=list(preparation.direct_fk_diagnostics + preparation.binding_set_diagnostics),
        )

    if preparation.tracked_row_diagnostics:
        return PreconditionFailure(
            message="Tracked rows cannot be written",
            diagnostics=list(preparation.tracked_row_diagnostics + preparation.binding_set_diagnostics),
        )

    if preparation.resolution_result.blocked_rows:
        return PreconditionFailure(
            message=_identity_resolution_message(
                preparation.resolution_result.diagnostics,
                preparation.pending_confirmation_report,
            ),
            diagnostics=list(preparation.resolution_result.diagnostics + preparation.binding_set_diagnostics),
            pending_confirmation_report=preparation.pending_confirmation_report,
        )

    if preparation.projection_result.diagnostics:
        return PreconditionFailure(
            message="PK/FK projection incomplete",
            diagnostics=list(preparation.projection_result.diagnostics + preparation.binding_set_diagnostics),
        )

    return None


def check_ingestion_preconditions(preparation: PreparationResult) -> IngestionResult | None:
    """Return a failed ingestion result when preparation did not reach a deployable state."""
    failure = find_precondition_failure(preparation)
    if failure is None:
        return None
    return IngestionResult.create_failed_result(
        message=failure.message,
        details=failure_details(failure.diagnostics),
        pending_confirmation_report=failure.pending_confirmation_report,
    )


def failure_details(diagnostics: list[str]) -> str:
    """Render diagnostics into the string format expected by IngestionResult."""
    return "\n".join(diagnostics)


def _identity_resolution_message(diagnostics: list[str], pending_confirmation_report: dict[str, object] | None) -> str:
    if pending_confirmation_report is not None:
        return "Binding Set confirmation incomplete"
    if _is_sims_aggregate_id_capability_gap(diagnostics):
        return "SIMS aggregate ID allocation capability incomplete"
    return "Identity resolution incomplete"


def _is_sims_aggregate_id_capability_gap(diagnostics: list[str]) -> bool:
    """Detect when SIMS allocation returns no aggregate ID."""
    return bool(diagnostics) and all(SIMS_AGGREGATE_ID_CAPABILITY_NOTE in diagnostic for diagnostic in diagnostics)
