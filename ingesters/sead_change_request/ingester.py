"""Main protocol adapter for the SEAD change request ingester.

This module resolves external inputs, runs the shared preparation flow, and
turns the result into validation or ingestion output.
"""

import shutil
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd
from loguru import logger

from backend.app.ingesters.protocol import IngesterConfig, IngesterMetadata, IngestionResult, ValidationResult
from backend.app.ingesters.registry import get_ingester_registry
from ingesters.sead_change_request.artifact_writer import (
    RunFolderCollisionError,
    StagedArtifactBundle,
    reserve_run_folder,
    write_artifact_bundle,
)
from ingesters.sead_change_request.binding_set_rejection import (
    BindingSetRejection,
    is_rejectable_binding_set,
    reject_binding_set,
)
from ingesters.sead_change_request.collision_checks import CollisionCheckResult, check_projected_collisions
from ingesters.sead_change_request.contracts import (
    CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE,
    FIXED_PROVIDER_TARGET_TABLE,
    ChangeRequestPackage,
    DeployArtifact,
    SourceTableBundle,
    TrustedProjectContext,
)
from ingesters.sead_change_request.input_resolution import (
    DRY_RUN_KEY,
    BusinessKeyValidationError,
    InputResolutionError,
    ReconciliationApprovalError,
    SubmissionContextError,
    TargetModelError,
    _build_source_bundle,
    resolve_inputs,
)
from ingesters.sead_change_request.package_builder import build_change_request_package, build_staging_package
from ingesters.sead_change_request.planning import plan_bundle
from ingesters.sead_change_request.preparation import PreparationResult, ResolvedInputs, prepare_change_request
from ingesters.sead_change_request.result_builders import (
    build_ingestion_input_failure,
    build_validation_input_failure,
    build_validation_result,
    failure_details,
    find_precondition_failure,
)
from ingesters.sead_change_request.sql_builder import build_deploy_artifact
from ingesters.sead_change_request.submission_tables import DERIVED_SUBMISSION_TABLES, build_submission_source_bundle
from src.business_keys import business_key_errors
from src.reconciliation.curation import validate_curated_row
from src.reconciliation.mapping_model import encode_local_key
from src.target_model.effective_identity import resolve_effective_identity


@dataclass(frozen=True, slots=True)
class PackageCheckOutcome:
    """Shared package check and in-memory render result for Validate and Dispatch."""

    change_package: ChangeRequestPackage | None = None
    deploy_artifact: DeployArtifact | None = None
    failure_message: str | None = None
    failure_diagnostics: tuple[str, ...] = ()
    run_id_conflict: bool = False
    package_table_count: int = 0
    insert_row_count: int = 0

    @property
    def failed(self) -> bool:
        """Return whether the shared checks found a failure."""
        return self.failure_message is not None


@get_ingester_registry().register(key="sead_change_request")
class SeadChangeRequestIngester:
    """Scaffold ingester for SEAD change request generation."""

    def __init__(self, config: IngesterConfig) -> None:
        self.config: IngesterConfig = config

    @classmethod
    def get_metadata(cls) -> IngesterMetadata:
        return IngesterMetadata(
            key="sead_change_request",
            name="SEAD Change Request",
            description="Generate SEAD change request artifacts from normalized data",
            version="0.1.0",
            supported_formats=[],
            requires_config=True,
        )

    def _get_client(self, key: str) -> Any | None:
        """Get an optional injected client from config.extra."""
        extras = self.config.extra or {}
        return extras.get(key)

    async def _prepare_change_request(self, bundle: SourceTableBundle) -> PreparationResult:
        """Run the shared preparation workflow for an in-memory source bundle."""
        inputs: ResolvedInputs = await self._resolve_inputs(bundle)
        return await self._prepare_resolved_inputs(inputs)

    async def _resolve_inputs(self, bundle: SourceTableBundle) -> ResolvedInputs:
        """Resolve and verify inputs without SIMS identity work or output writes."""
        inputs: ResolvedInputs = resolve_inputs(self.config, bundle)
        inputs = self._add_submission_tables(inputs)
        self._validate_business_keys(inputs)
        await self._verify_provider_row(inputs)
        return inputs

    async def _prepare_resolved_inputs(self, inputs: ResolvedInputs) -> PreparationResult:
        """Plan and prepare already-resolved inputs through the shared workflow."""
        planned = plan_bundle(
            inputs.bundle,
            inputs.target_model.entities,
            mutable_fields_by_entity=inputs.mutable_fields_by_entity,
            existing_row_update_entities=inputs.existing_row_update_entities,
            local_key_columns_by_entity=inputs.local_key_columns_by_entity,
            approved_local_only_keys_by_entity={
                entity_name: set(approvals) for entity_name, approvals in inputs.local_only_approvals.items()
            },
            alias_parent_keys_by_entity=inputs.local_only_aliases,
            staging=inputs.is_staging,
        )

        return await prepare_change_request(
            inputs,
            planned,
            sims_client=self._get_client("sims_client"),
            collision_checker=self._get_client("collision_checker"),
        )

    def _add_submission_tables(self, inputs: ResolvedInputs) -> ResolvedInputs:
        """Add the submission rows required by the target contract, using the trusted provider row."""
        if "submission" not in inputs.target_model.entities:
            return inputs

        missing_entities = sorted(DERIVED_SUBMISSION_TABLES.difference(inputs.target_model.entities))
        if missing_entities:
            raise TargetModelError("Submission target contract is missing entity or entities: " + ", ".join(missing_entities))

        trusted_project_context: TrustedProjectContext | None = inputs.trusted_project_context
        if trusted_project_context is None:
            raise SubmissionContextError("Change Request ingestion requires an authorized saved project with a fixed data provider row")

        try:
            bundle = build_submission_source_bundle(
                inputs.bundle,
                inputs.submission_context,
                trusted_project_context.data_provider_id,
            )
        except ValueError as exc:
            raise SubmissionContextError(str(exc)) from exc
        return replace(inputs, bundle=bundle)

    def _validate_business_keys(self, inputs: ResolvedInputs) -> None:
        """Reject a delivery whose tracked or reconciled project entities lack usable business keys.

        Runs on the complete transformed bundle before any target-database check or SIMS
        request, so an invalid key contract has no external effect.
        """
        trusted_project_context: TrustedProjectContext | None = inputs.trusted_project_context
        if trusted_project_context is None:
            return

        errors: list[str] = []
        valid_key_entities: set[str] = set()
        for entity_name, declared_keys in trusted_project_context.business_keys.items():
            frame = inputs.bundle.tables.get(entity_name)
            entity_spec = inputs.target_model.entities.get(entity_name)
            if frame is None or entity_spec is None:
                continue
            identity_tracking = resolve_effective_identity(entity_spec).identity_tracking
            if identity_tracking == "reconciled" and not declared_keys:
                continue
            if identity_tracking not in {"tracked", "reconciled"}:
                continue
            entity_errors = business_key_errors(
                entity_name,
                declared_keys,
                frame,
                public_id=entity_spec.public_id,
                entity_label="Reconciled entity" if identity_tracking == "reconciled" else "Tracked entity",
                nullable_keys=trusted_project_context.nullable_keys.get(entity_name, ()),
            )
            errors.extend(entity_errors)
            if not entity_errors:
                valid_key_entities.add(entity_name)

        if errors:
            raise BusinessKeyValidationError("\n".join(errors))

        approval_errors = self._local_only_approval_errors(inputs, valid_key_entities)
        if approval_errors:
            raise ReconciliationApprovalError("\n".join(approval_errors))

    @staticmethod
    def _local_only_approval_errors(inputs: ResolvedInputs, valid_key_entities: set[str]) -> list[str]:
        """Check approval ownership and match each approval to one unresolved source row."""
        trusted_context = inputs.trusted_project_context
        if trusted_context is None:
            return []

        errors: list[str] = []
        for entity_name, approvals in inputs.local_only_approvals.items():
            entity_spec = inputs.target_model.entities.get(entity_name)
            frame = inputs.bundle.tables.get(entity_name)
            key_columns = inputs.local_key_columns_by_entity.get(entity_name)
            declared_keys = trusted_context.business_keys.get(entity_name)

            if trusted_context.mapping_project_name != trusted_context.project_name:
                errors.append(f"Local-only approvals for '{entity_name}' do not belong to the trusted project")
            if entity_spec is None:
                errors.append(f"Local-only approvals reference entity '{entity_name}' outside the target model")
                continue
            if frame is None:
                errors.append(f"Local-only approvals for '{entity_name}' do not match a current source table")
                continue
            if resolve_effective_identity(entity_spec).identity_tracking != "reconciled":
                errors.append(f"Local-only approvals are only valid for reconciled entity '{entity_name}'")
                continue
            if not key_columns or declared_keys is None or tuple(key_columns) != tuple(declared_keys):
                errors.append(f"Local-only approval keys for '{entity_name}' do not match the trusted ordered business-key declaration")
                continue
            if entity_name not in valid_key_entities:
                continue
            if not entity_spec.public_id:
                errors.append(f"Local-only approvals for '{entity_name}' require target-model public_id metadata")
                continue

            rows_by_encoded_key: dict[str, list[object]] = {}
            for row_index in frame.index:
                encoded_key = encode_local_key(
                    list(key_columns),
                    [frame.at[row_index, column] for column in key_columns],
                )
                rows_by_encoded_key.setdefault(encoded_key, []).append(row_index)

            for encoded_key, approval in approvals.items():
                if approval.committed_at is None:
                    errors.append(f"Local-only approval for '{entity_name}' key '{encoded_key}' is not committed")
                verified_owner = trusted_context.verified_local_only_approval_owners.get(entity_name, {}).get(encoded_key)
                if approval.owner != verified_owner:
                    errors.append(f"Local-only approval for '{entity_name}' key '{encoded_key}' has an invalid owner")

                matching_rows = rows_by_encoded_key.get(encoded_key, [])
                if not matching_rows:
                    error = f"Local-only approval for '{entity_name}' key '{encoded_key}' has no current source row"
                    aliases = inputs.local_only_aliases.get(entity_name, {})
                    grouped_keys = [child_key for child_key, parent_key in aliases.items() if parent_key == encoded_key]
                    if grouped_keys:
                        # This check stops the run before planning, so the blocked grouped rows are named here.
                        error += "; grouped rows " + ", ".join(f"'{key}'" for key in grouped_keys) + " cannot be submitted"
                    errors.append(error)
                    continue
                if len(matching_rows) > 1:
                    errors.append(f"Local-only approval for '{entity_name}' key '{encoded_key}' matches more than one source row")
                    continue

                row_index = matching_rows[0]
                public_id = frame.at[row_index, entity_spec.public_id]
                if isinstance(public_id, str):
                    has_public_id = bool(public_id.strip())
                else:
                    has_public_id = public_id is not None and not bool(pd.isna(public_id))
                if has_public_id:
                    errors.append(f"Local-only approval for '{entity_name}' row '{row_index}' conflicts with its existing public ID")

                if approval.curated_values:
                    curation_issues = validate_curated_row(
                        entity_name,
                        entity_spec,
                        inputs.target_model,
                        frame.loc[row_index].to_dict(),
                        approval.curated_values,
                    )
                    errors.extend(
                        f"Local-only approval for '{entity_name}' key '{encoded_key}' has invalid curated value "
                        f"'{issue.field}': {issue.message}"
                        for issue in curation_issues
                    )

        return errors

    async def _verify_provider_row(self, inputs: ResolvedInputs) -> None:
        """Confirm the trusted provider ID and code identify one existing SEAD provider row."""
        if "submission" not in inputs.target_model.entities:
            return

        trusted_project_context: TrustedProjectContext | None = inputs.trusted_project_context
        if trusted_project_context is None:
            raise SubmissionContextError("Change Request ingestion requires an authorized saved project with a fixed data provider row")

        collision_checker = self._get_client("collision_checker")
        if collision_checker is None:
            raise SubmissionContextError(
                "Change Request ingestion requires a target database connection to confirm the fixed data provider row"
            )

        provider_id = trusted_project_context.data_provider_id
        provider_code = trusted_project_context.provider_code
        matched = await collision_checker.row_exists(
            FIXED_PROVIDER_TARGET_TABLE,
            {"data_provider_id": provider_id, "data_provider_code": provider_code},
        )
        if not matched:
            raise SubmissionContextError(
                f"No SEAD data provider row matches data_provider_id {provider_id} and data_provider_code '{provider_code}'"
            )

    async def _validate_bundle(self, bundle: SourceTableBundle) -> ValidationResult:
        """Validate an in-memory source bundle through the shared preparation and check flow."""
        try:
            preparation: PreparationResult = await self._prepare_change_request(bundle)
        except InputResolutionError as exc:
            return build_validation_input_failure(exc)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception("SEAD change request validation failed with an unexpected error")
            return ValidationResult(is_valid=False, errors=_exception_diagnostics(exc), warnings=[], infos=[])

        self._log_validation(preparation)
        return await self._build_validation_result(preparation)

    async def _build_validation_result(self, preparation: PreparationResult) -> ValidationResult:
        """Build validation output from shared checks and reject the proposed set once."""
        validation = build_validation_result(preparation)
        try:
            if validation.is_valid:
                outcome = await self._run_package_checks(preparation)
                if outcome.failed:
                    validation.errors.extend(outcome.failure_diagnostics)
                    validation.run_id_conflict = validation.run_id_conflict or outcome.run_id_conflict
                    validation.is_valid = False
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception("SEAD change request validation checks failed with an unexpected error")
            validation.errors.extend(_exception_diagnostics(exc))
            validation.is_valid = False

        if not preparation.inputs.submission_context.dry_run:
            rejection = await self._reject_proposed_binding_set(preparation)
            if rejection is not None:
                if rejection.rejected:
                    validation.infos.append(rejection.message)
                else:
                    validation.errors.append(rejection.message)
        validation.is_valid = len(validation.errors) == 0
        return validation

    async def _reject_proposed_binding_set(self, preparation: PreparationResult) -> BindingSetRejection | None:
        """Reject the run's proposed Binding Set once when SIMS reported one."""
        sims_client = self._get_client("sims_client")
        orchestration_result = preparation.orchestration_result
        if not is_rejectable_binding_set(sims_client, orchestration_result.binding_set_uuid, orchestration_result.binding_set_state):
            return None
        return await reject_binding_set(sims_client, str(orchestration_result.binding_set_uuid))

    async def _run_package_checks(self, preparation: PreparationResult) -> PackageCheckOutcome:
        """Run shared preconditions, collision checks, and in-memory rendering."""
        precondition_failure = find_precondition_failure(preparation)
        if precondition_failure is not None:
            return PackageCheckOutcome(
                failure_message=precondition_failure.message,
                failure_diagnostics=tuple(precondition_failure.diagnostics),
                run_id_conflict=preparation.orchestration_result.run_id_conflict,
            )

        change_package: ChangeRequestPackage = self._build_change_package(preparation)
        collision_checker = self._get_client("collision_checker")
        collision_result: CollisionCheckResult = await check_projected_collisions(
            preparation.projection_result,
            preparation.resolution_result,
            preparation.inputs.target_model,
            collision_checker,
            pending=preparation.pending_deployment if preparation.inputs.is_staging else None,
            change_package=change_package,
            planned_tables=preparation.planned.tables,
            local_key_columns_by_entity=preparation.inputs.local_key_columns_by_entity,
            local_only_approvals=preparation.inputs.local_only_approvals,
            known_target_id_results=preparation.orchestration_result.target_id_existence_results,
        )
        if collision_result.has_conflicts:
            return PackageCheckOutcome(
                failure_message="Target collision checks failed",
                failure_diagnostics=tuple(collision_result.diagnostics),
                run_id_conflict=preparation.orchestration_result.run_id_conflict,
            )

        try:
            deploy_artifact: DeployArtifact = build_deploy_artifact(
                change_package,
                preparation.inputs.target_model,
                preparation.inputs.submission_context,
                strategy=preparation.inputs.deploy_strategy,
            )
        except ValueError as exc:
            logger.warning("SEAD change request ingest rejected invalid deploy artifact input: {}", exc)
            return PackageCheckOutcome(
                failure_message="Invalid deploy artifact input",
                failure_diagnostics=(str(exc) or "Invalid deploy artifact input",),
                run_id_conflict=preparation.orchestration_result.run_id_conflict,
            )
        except NotImplementedError as exc:
            logger.warning("SEAD change request ingest failed at deploy-rendering boundary: {}", exc)
            return PackageCheckOutcome(
                failure_message="Deploy strategy not implemented",
                failure_diagnostics=(str(exc) or "Deploy strategy not implemented",),
                run_id_conflict=preparation.orchestration_result.run_id_conflict,
            )

        return PackageCheckOutcome(
            change_package=change_package,
            deploy_artifact=deploy_artifact,
            package_table_count=len(change_package.tables),
            insert_row_count=sum(len(table.frame.index) for table in change_package.tables.values()),
        )

    async def validate_tables(self, tables: Mapping[str, pd.DataFrame], *, source_name: str = "") -> ValidationResult:
        """Validate normalized tables through the shared preparation flow.

        The adapter copies and sanitizes the supplied frames before the existing
        bundle validation runs. ``source_name`` is diagnostic metadata only.
        """
        try:
            bundle: SourceTableBundle = _build_source_bundle(tables, source_name=source_name)
        except InputResolutionError as exc:
            return build_validation_input_failure(exc)
        return await self._validate_bundle(bundle)

    async def validate(self, source: Path | str) -> ValidationResult:  # pylint: disable=unused-argument
        """Reject the retired Change Request file input without opening the source."""
        logger.warning("SEAD change request validation rejected retired file input")
        return ValidationResult(is_valid=False, errors=[CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE], warnings=[], infos=[])

    @staticmethod
    def _build_change_package(preparation: PreparationResult) -> ChangeRequestPackage:
        """Build the staging or direct package for the selected strategy."""
        if preparation.change_package is not None:
            return preparation.change_package
        if preparation.inputs.is_staging:
            return build_staging_package(
                preparation.resolution_result,
                preparation.planned.tables,
                preparation.inputs.target_model,
                str(preparation.inputs.staging_target_schema),
                foreign_key_value_sources=preparation.inputs.foreign_key_value_sources,
                local_key_columns_by_entity=preparation.inputs.local_key_columns_by_entity,
                local_only_approvals=preparation.inputs.local_only_approvals,
            )
        return build_change_request_package(
            preparation.projection_result,
            preparation.resolution_result,
            preparation.planned.tables,
            foreign_key_value_sources=preparation.inputs.foreign_key_value_sources,
            target_model=preparation.inputs.target_model,
            local_key_columns_by_entity=preparation.inputs.local_key_columns_by_entity,
            local_only_approvals=preparation.inputs.local_only_approvals,
        )

    @staticmethod
    def _log_validation(preparation: PreparationResult) -> None:
        """Log the source bundle and target-model counts used during validation."""
        logger.info(
            "Validated SEAD change request source bundle with {} table(s), {} row(s), and {} planned table(s)",
            len(preparation.inputs.bundle.tables),
            sum(len(frame.index) for frame in preparation.inputs.bundle.tables.values()),
            len(preparation.planned.tables),
        )

    async def ingest(self, source: Path | str, validate_first: bool = True) -> IngestionResult:  # pylint: disable=unused-argument
        """Reject the retired Change Request file input without opening the source."""
        logger.warning("SEAD change request ingest rejected retired file input")
        return IngestionResult.create_failed_result(
            message="File input retired",
            details=CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE,
        )

    async def ingest_tables(
        self,
        tables: Mapping[str, pd.DataFrame],
        *,
        source_name: str = "",
        validate_first: bool = True,
    ) -> IngestionResult:
        """Ingest normalized tables through the shared preparation and artifact flow.

        The adapter copies and sanitizes the supplied frames before the existing
        bundle workflow runs. ``source_name`` is diagnostic metadata only and is
        never opened or resolved as a path.
        """
        try:
            bundle: SourceTableBundle = _build_source_bundle(tables, source_name=source_name)
        except InputResolutionError as exc:
            if validate_first:
                validation_failure = build_validation_input_failure(exc)
                return IngestionResult.create_failed_result(
                    message="Validation failed",
                    details=failure_details(validation_failure.errors),
                )
            return build_ingestion_input_failure(exc)
        return await self._ingest_bundle(bundle, validate_first=validate_first)

    async def _ingest_bundle(self, bundle: SourceTableBundle, validate_first: bool = True) -> IngestionResult:
        """Ingest an in-memory source bundle through the shared preparation flow."""
        try:
            inputs: ResolvedInputs = await self._resolve_inputs(bundle)
        except InputResolutionError as exc:
            if validate_first:
                validation_failure = build_validation_input_failure(exc)
                return IngestionResult.create_failed_result(
                    message="Validation failed",
                    details=failure_details(validation_failure.errors),
                )
            return build_ingestion_input_failure(exc)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if bool((self.config.extra or {}).get(DRY_RUN_KEY)):
                raise
            logger.exception("SEAD change request ingestion failed while resolving inputs")
            return IngestionResult.create_failed_result(
                message="Change request ingestion failed",
                details=failure_details(_exception_diagnostics(exc)),
            )

        run_id: str = inputs.submission_context.run_id or str(uuid4())
        try:
            run_folder: Path = reserve_run_folder(self.config.output_folder, run_id)
        except RunFolderCollisionError as exc:
            return IngestionResult.create_failed_result(
                message="Output folder collision",
                details=str(exc),
                scope_name=inputs.submission_context.scope_name,
                run_id=run_id,
            )

        try:
            result = await self._ingest_resolved(inputs, run_folder, validate_first=validate_first)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if inputs.submission_context.dry_run:
                cleanup_error = _remove_reserved_folder(run_folder)
                if cleanup_error is not None:
                    logger.warning("SEAD change request dry-run cleanup error: {}", cleanup_error)
                    exc.add_note(cleanup_error)
                raise
            logger.exception("SEAD change request ingestion failed with an unexpected error for run '{}'", run_id)
            result = IngestionResult.create_failed_result(
                message="Change request ingestion failed",
                details=failure_details(_exception_diagnostics(exc)),
                scope_name=inputs.submission_context.scope_name,
                run_id=inputs.submission_context.run_id,
            )

        if not result.success:
            cleanup_error = _remove_reserved_folder(run_folder)
            if cleanup_error is not None:
                logger.warning("SEAD change request cleanup error: {}", cleanup_error)
                result = replace(result, error_details=_append_detail(result.error_details, cleanup_error))
        return result

    async def _ingest_resolved(
        self,
        inputs: ResolvedInputs,
        run_folder: Path,
        validate_first: bool,
    ) -> IngestionResult:
        """Run preparation, shared checks, confirmation, and artifact publication."""
        try:
            preparation: PreparationResult = await self._prepare_resolved_inputs(inputs)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if inputs.submission_context.dry_run:
                raise
            logger.exception("SEAD change request preparation failed for run '{}'", inputs.submission_context.run_id)
            return IngestionResult.create_failed_result(
                message="Change request preparation failed",
                details=failure_details(_exception_diagnostics(exc)),
                scope_name=inputs.submission_context.scope_name,
                run_id=inputs.submission_context.run_id,
            )

        if validate_first:
            self._log_validation(preparation)
            validation: ValidationResult = build_validation_result(preparation)
            if not validation.is_valid:
                return await self._fail_before_confirmation(
                    preparation,
                    message="Validation failed",
                    details=list(validation.errors),
                    run_id_conflict=validation.run_id_conflict,
                )

        dry_run = preparation.inputs.submission_context.dry_run
        try:
            outcome = await self._run_package_checks(preparation)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if dry_run:
                raise
            logger.exception("SEAD change request checks failed with an unexpected error")
            return await self._fail_before_confirmation(
                preparation,
                message="Change request checks failed",
                details=_exception_diagnostics(exc),
                run_id_conflict=preparation.orchestration_result.run_id_conflict,
            )
        if outcome.failed:
            return await self._fail_before_confirmation(
                preparation,
                message=outcome.failure_message or "Change request checks failed",
                details=list(outcome.failure_diagnostics),
                run_id_conflict=outcome.run_id_conflict,
            )

        change_package = outcome.change_package
        deploy_artifact = outcome.deploy_artifact
        if change_package is None or deploy_artifact is None:
            return await self._fail_before_confirmation(
                preparation,
                message="Change request checks failed",
                details=["Package checks produced no deploy artifact"],
                run_id_conflict=preparation.orchestration_result.run_id_conflict,
            )

        self._apply_artifact_metadata(deploy_artifact, preparation)
        try:
            staged: StagedArtifactBundle = write_artifact_bundle(
                run_folder,
                asdict(deploy_artifact),
                preparation.inputs.submission_context,
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if dry_run:
                raise
            logger.exception("SEAD change request artifact write failed")
            return await self._fail_before_confirmation(
                preparation,
                message="Artifact write failed",
                details=_exception_diagnostics(exc),
            )

        sims_client: Any | None = self._get_client("sims_client")
        binding_set_uuid = preparation.orchestration_result.binding_set_uuid or preparation.inputs.submission_context.binding_set_uuid
        binding_set_state = preparation.orchestration_result.binding_set_state
        confirmed = binding_set_state == "confirmed"
        if sims_client is not None and binding_set_uuid and binding_set_state == "proposed" and not dry_run:
            try:
                confirmed_state = await sims_client.confirm_binding_set(str(binding_set_uuid))
            except Exception as exc:  # pylint: disable=broad-exception-caught
                if dry_run:
                    raise
                logger.exception("Binding Set '{}' confirmation failed", binding_set_uuid)
                return await self._fail_before_confirmation(
                    preparation,
                    message="Binding Set confirmation failed",
                    details=_exception_diagnostics(exc),
                )
            if confirmed_state != "confirmed":
                return await self._fail_before_confirmation(
                    preparation,
                    message="Binding Set confirmation failed",
                    details=[f"Binding Set '{binding_set_uuid}' confirmation returned state '{confirmed_state}' " "instead of 'confirmed'"],
                )
            confirmed = True

        try:
            change_request_name = preparation.inputs.submission_context.change_request_name
            if sims_client is not None and binding_set_uuid and confirmed and change_request_name:
                await sims_client.associate_change_request(str(binding_set_uuid), change_request_name)
                deploy_artifact.metadata["change_request_associated"] = True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if dry_run:
                raise
            logger.exception("Binding Set '{}' change request association failed", binding_set_uuid)
            return self._fail_after_confirmation(
                preparation,
                message="Change request name association failed",
                details=_exception_diagnostics(exc),
            )

        try:
            artifact_directory: Path = staged.publish()
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if dry_run:
                raise
            logger.exception("Deploy artifact publication failed for '{}'", staged.final_directory)
            return self._fail_after_confirmation(
                preparation,
                message="Artifact publication failed",
                details=_exception_diagnostics(exc),
            )

        logger.info(
            "Prepared SEAD change request ingestion scaffold for {} planned table(s)",
            len(preparation.planned.tables),
        )
        return IngestionResult.create_success_result(
            message=f"Deploy artifact emitted to '{artifact_directory}'",
            tables_processed=outcome.package_table_count,
            records_inserted=outcome.insert_row_count,
            deploy_artifact=asdict(deploy_artifact),
            scope_name=preparation.inputs.submission_context.scope_name,
            run_id=preparation.inputs.submission_context.run_id,
            output_path=str(artifact_directory),
        )

    @staticmethod
    def _apply_artifact_metadata(deploy_artifact: DeployArtifact, preparation: PreparationResult) -> None:
        """Attach run metadata used by the manifest and the response."""
        deploy_artifact.metadata_artifact["skipped_entities"] = list(preparation.inputs.skipped_entities)
        referenced_existing_rows = preparation.orchestration_result.referenced_existing_rows
        if referenced_existing_rows:
            deploy_artifact.metadata["referenced_existing_rows"] = [
                {"entity": entity_name, "row": str(row_index), "target_id": target_id}
                for entity_name, entity_rows in sorted(referenced_existing_rows.items())
                for row_index, target_id in sorted(entity_rows.items(), key=lambda item: str(item[0]))
            ]

    async def _fail_before_confirmation(
        self,
        preparation: PreparationResult,
        *,
        message: str,
        details: list[str],
        run_id_conflict: bool = False,
    ) -> IngestionResult:
        """Reject a proposed set once and build the failed ingestion result."""
        diagnostics = list(details) or [message]
        if not preparation.inputs.submission_context.dry_run:
            rejection = await self._reject_proposed_binding_set(preparation)
            if rejection is not None:
                diagnostics.append(rejection.message)
        return IngestionResult.create_failed_result(
            message=message,
            details=failure_details(diagnostics),
            scope_name=preparation.inputs.submission_context.scope_name,
            run_id=preparation.inputs.submission_context.run_id,
            run_id_conflict=run_id_conflict,
        )

    @staticmethod
    def _fail_after_confirmation(
        preparation: PreparationResult,
        *,
        message: str,
        details: list[str],
    ) -> IngestionResult:
        """Build a failed ingestion result after confirmation; the set is never rejected."""
        diagnostics = list(details) or [message]
        return IngestionResult.create_failed_result(
            message=message,
            details=failure_details(diagnostics),
            scope_name=preparation.inputs.submission_context.scope_name,
            run_id=preparation.inputs.submission_context.run_id,
        )


def _exception_diagnostics(exc: BaseException) -> list[str]:
    """Return the exception message and any notes as separate actionable diagnostics."""
    message = str(exc).strip()
    diagnostics = [message or type(exc).__name__]
    for note in getattr(exc, "__notes__", ()):
        text = str(note).strip()
        if text and text not in diagnostics:
            diagnostics.append(text)
    return diagnostics


def _remove_reserved_folder(run_folder: Path) -> str | None:
    """Remove the reserved run folder and return a cleanup error message when removal fails."""
    try:
        shutil.rmtree(run_folder)
    except FileNotFoundError:
        return None
    except Exception as exc:  # pylint: disable=broad-exception-caught
        return f"Could not remove run folder '{run_folder}': {exc}"
    return None


def _append_detail(error_details: str | None, detail: str) -> str:
    """Append one diagnostic line to an existing error details string."""
    return f"{error_details}\n{detail}" if error_details else detail
