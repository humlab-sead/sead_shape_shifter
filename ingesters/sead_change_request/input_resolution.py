"""Input and config resolution for the SEAD change request ingester."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
from pydantic import ValidationError as PydanticValidationError

from backend.app.ingesters.protocol import IngesterConfig
from ingesters.sead_change_request.contracts import (
    APPROVED_DATATYPES,
    CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE,
    ChangeRowState,
    IdentityAssignment,
    LocalOnlyApproval,
    SourceTableBundle,
    SubmissionContext,
    TrustedProjectContext,
    is_valid_submission_identifier,
    normalize_submission_identifier,
)
from ingesters.sead_change_request.preparation import ResolvedInputs
from ingesters.sead_change_request.sql_builder import STAGING_TARGET_SCHEMA_KEY, resolve_deploy_artifact_strategy
from ingesters.sead_change_request.submission_tables import DERIVED_SUBMISSION_TABLES
from src.reconciliation.mapping_model import LinkOwner
from src.target_model.models import TargetModel
from src.utility import sanitize_columns

TRUSTED_PROJECT_CONTEXT_KEY = "trusted_project_context"
"""Config-extra key that carries the backend-owned project facts for one run."""

SIMS_SCOPE_OVERRIDE_KEY = "sims_scope_name"
"""Config-extra key a caller must not use to select the Change Request scope."""

FOREIGN_KEY_VALUE_SOURCES_KEY = "foreign_key_value_sources"
"""Config-extra key that carries per-entity target-model FK value sources."""

DRY_RUN_KEY = "dry_run"
"""Config-extra key for a run with placeholder IDs, whose deploy file must fail."""


class InputResolutionError(Exception):
    """Expected user/configuration error while resolving ingester inputs.

    Input-resolution errors are safe to convert into ValidationResult or
    IngestionResult failures. Unexpected programming errors should not be
    wrapped in this type.
    """

    scope: str = "unknown"
    ingest_message: str = "Invalid ingester input"

    def __init__(self, user_message: str, *, warnings: list[str] | None = None) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.warnings = warnings or []

    def with_warnings(self, warnings: list[str]) -> "InputResolutionError":
        """Attach already discovered source-bundle warnings before re-raising."""
        self.warnings = list(warnings)
        return self


class SourceBundleError(InputResolutionError):
    scope = "input"
    ingest_message = "Invalid source bundle"


class TargetModelError(InputResolutionError):
    scope = "target-model"
    ingest_message = "Invalid target model"


class SubmissionContextError(InputResolutionError):
    scope = "submission-context"
    ingest_message = "Invalid submission context"


class IdentityAssignmentError(InputResolutionError):
    scope = "identity-assignment"
    ingest_message = "Invalid identity assignments"


class DeployStrategyError(InputResolutionError):
    scope = "deploy-strategy"
    ingest_message = "Invalid deploy strategy"


class BusinessKeyValidationError(InputResolutionError):
    """Raised when the transformed delivery has no usable business keys."""

    scope = "business-keys"
    ingest_message = "Invalid business keys"


class ReconciliationApprovalError(InputResolutionError):
    """Raised when trusted local-only approval metadata is incomplete or inconsistent."""

    scope = "reconciliation-approvals"
    ingest_message = "Invalid reconciliation approvals"


def resolve_inputs(config: IngesterConfig, source: object) -> ResolvedInputs:
    """Load and validate all expected inputs for the shared workflow.

    The source bundle is loaded first so its warnings can be preserved when
    later input resolution fails during validation.
    """
    bundle: SourceTableBundle = _resolve_source_bundle(config, source)

    try:
        target_model: TargetModel = _resolve_target_model(config)
        foreign_key_value_sources = _resolve_foreign_key_value_sources(config, target_model)
        trusted_project_context: TrustedProjectContext | None = _resolve_trusted_project_context(config)
        submission_context: SubmissionContext = replace(
            _resolve_submission_context(config, trusted_project_context),
            dry_run=bool((config.extra or {}).get(DRY_RUN_KEY)),
        )
        fallback_assignments: dict[str, dict[object, IdentityAssignment]] = _resolve_identity_assignments(config)
        mutable_fields_by_entity: dict[str, list[str]] = _resolve_mutable_fields_by_entity(config)
        existing_row_update_entities: set[str] | None = _resolve_existing_row_update_entities(config)
        staging_target_schema: str | None = _resolve_staging_target_schema(config)
        deploy_strategy: Any | None = _resolve_deploy_strategy(config, staging_target_schema)
        bundle, skipped_entities = _drop_unlisted_tables(bundle, target_model)
    except InputResolutionError as exc:
        raise exc.with_warnings(bundle.warnings) from exc

    return ResolvedInputs(
        bundle=bundle,
        skipped_entities=skipped_entities,
        target_model=target_model,
        foreign_key_value_sources=foreign_key_value_sources,
        submission_context=submission_context,
        fallback_assignments=fallback_assignments,
        mutable_fields_by_entity=mutable_fields_by_entity,
        existing_row_update_entities=existing_row_update_entities,
        deploy_strategy=deploy_strategy,
        staging_target_schema=staging_target_schema,
        trusted_project_context=trusted_project_context,
        local_key_columns_by_entity=(trusted_project_context.local_key_columns_by_entity if trusted_project_context is not None else {}),
        local_only_approvals=trusted_project_context.local_only_approvals if trusted_project_context is not None else {},
        local_only_aliases=trusted_project_context.verified_local_only_aliases if trusted_project_context is not None else {},
    )


def _drop_unlisted_tables(bundle: SourceTableBundle, target_model: TargetModel) -> tuple[SourceTableBundle, tuple[str, ...]]:
    """Return the bundle without tables whose entity is not in the target model, and the names of those entities.

    A project uses such entities as intermediate steps. The returned bundle has a warning that names them, because
    a misnamed entity is left out the same way. Raises SourceBundleError when entities are left out and no other
    table than the submission tables remains, since the project then has nothing to deliver.
    """
    skipped = tuple(entity_name for entity_name in bundle.tables if entity_name not in target_model.entities)
    if not skipped:
        return bundle, ()

    names = ", ".join(skipped)
    tables = {entity_name: frame for entity_name, frame in bundle.tables.items() if entity_name in target_model.entities}
    if not tables.keys() - DERIVED_SUBMISSION_TABLES:
        raise SourceBundleError(f"None of the project's entities are in the target model: {names}")

    warning = f"The target model does not have these project entities, so they are not written to SEAD: {names}"
    return SourceTableBundle(tables=tables, source_name=bundle.source_name, warnings=[*bundle.warnings, warning]), skipped


def _resolve_foreign_key_value_sources(config: IngesterConfig, target_model: TargetModel) -> dict[str, dict[str, str]]:
    """Validate and copy the per-entity target-model FK value-source map."""
    extras: dict[str, Any] = config.extra or {}
    if FOREIGN_KEY_VALUE_SOURCES_KEY not in extras:
        return {}
    raw_sources = extras[FOREIGN_KEY_VALUE_SOURCES_KEY]
    if not isinstance(raw_sources, Mapping):
        raise TargetModelError("Foreign key value sources must map source entity names to target entity names and value sources")

    resolved_sources: dict[str, dict[str, str]] = {}
    for source_entity, raw_entity_sources in raw_sources.items():
        if not isinstance(source_entity, str) or not source_entity.strip():
            raise TargetModelError("Foreign key value-source source entity names must be non-empty strings")
        if source_entity not in target_model.entities:
            raise TargetModelError(f"Foreign key value-source source entity '{source_entity}' is not present in the target model")
        if not isinstance(raw_entity_sources, Mapping):
            raise TargetModelError(f"Foreign key value sources for '{source_entity}' must be a mapping")

        entity_sources: dict[str, str] = {}
        for target_entity, value_source in raw_entity_sources.items():
            if not isinstance(target_entity, str) or not target_entity.strip():
                raise TargetModelError(f"Foreign key value-source target entity names for '{source_entity}' must be non-empty strings")
            if not isinstance(value_source, str) or value_source not in {"system_id", "public_id"}:
                raise TargetModelError(
                    f"Foreign key value source for '{source_entity}' to '{target_entity}' must be 'system_id' or 'public_id'"
                )
            target_spec = target_model.entities.get(target_entity)
            if target_spec is None:
                raise TargetModelError(
                    f"Foreign key value-source target entity '{target_entity}' for '{source_entity}' is not present in the target model"
                )
            foreign_key = next(
                (item for item in target_model.entities[source_entity].foreign_keys if item.entity == target_entity),
                None,
            )
            if foreign_key is None:
                raise TargetModelError(f"Entity '{source_entity}' has no direct target-model foreign key to '{target_entity}'")
            if foreign_key.via is not None:
                raise TargetModelError(
                    f"Entity '{source_entity}' foreign key to '{target_entity}' uses via '{foreign_key.via}', which is not supported"
                )
            if value_source == "public_id" and not target_spec.public_id:
                raise TargetModelError(f"Target entity '{target_entity}' must declare public_id for direct FK values")
            if value_source == "public_id" and not target_spec.target_table:
                raise TargetModelError(f"Target entity '{target_entity}' must declare target_table for direct FK values")
            entity_sources[target_entity] = value_source
        resolved_sources[source_entity] = entity_sources

    return resolved_sources


def _resolve_source_bundle(config: IngesterConfig, source: object) -> SourceTableBundle:
    """Resolve the internal bundle contract and reject the retired file input."""
    if isinstance(source, SourceTableBundle):
        return source

    if isinstance(source, (Path, str)):
        raise SourceBundleError(CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE)

    extras: dict[str, Any] = config.extra or {}

    source_bundle = extras.get("source_bundle")
    if isinstance(source_bundle, SourceTableBundle):
        return source_bundle

    table_mapping = source if isinstance(source, Mapping) else extras.get("tables")
    if isinstance(table_mapping, Mapping):
        return _build_source_bundle(table_mapping)

    raise SourceBundleError("Unsupported source type for sead_change_request ingestion")


def _build_source_bundle(tables: Mapping[Any, Any], *, source_name: str = "") -> SourceTableBundle:
    """Build a validated source bundle from a raw table mapping.

    Each accepted DataFrame is deep-copied so the caller keeps ownership of its
    data, and only the copied column labels are sanitized. Entity names, values,
    dtypes, and timezone-aware values are preserved.
    """
    if not tables:
        raise SourceBundleError("No source tables were provided")

    normalized_tables: dict[str, pd.DataFrame] = {}
    for table_name, frame in tables.items():
        if not isinstance(table_name, str) or not table_name.strip():
            raise SourceBundleError("Source table names must be non-empty strings")
        if not isinstance(frame, pd.DataFrame):
            raise SourceBundleError(f"Source table '{table_name}' must be a pandas DataFrame")

        copied_frame = frame.copy(deep=True)
        copied_frame.columns = _sanitized_column_labels(list(copied_frame.columns))
        normalized_tables[table_name] = copied_frame

    return SourceTableBundle(tables=normalized_tables, source_name=source_name)


def _sanitized_column_labels(columns: list[object]) -> list[str]:
    """Sanitize caller-visible column labels and keep workflow-internal labels unchanged.

    Columns that are part of the internal preparation contract start with ``_`` or
    end with ``__existing``. Renaming them would break row-state, projection, and
    existing-row update handling, so only the remaining labels are sanitized.
    """
    internal_flags = [isinstance(column, str) and (column.startswith("_") or column.endswith("__existing")) for column in columns]
    public_columns = [column for column, is_internal in zip(columns, internal_flags) if not is_internal]
    sanitized_columns = iter(sanitize_columns(public_columns))
    return [str(column) if is_internal else next(sanitized_columns) for column, is_internal in zip(columns, internal_flags)]


def _resolve_target_model(config: IngesterConfig) -> TargetModel:
    """Load the target model from the ingester config input, without references the package cannot hold."""
    extras: dict[str, Any] = config.extra or {}
    target_model_data = extras.get("target_model")

    if isinstance(target_model_data, TargetModel):
        return _without_own_id_foreign_keys(target_model_data)
    if isinstance(target_model_data, dict):
        try:
            return _without_own_id_foreign_keys(TargetModel.model_validate(target_model_data))
        except ValueError as exc:
            raise TargetModelError(str(exc)) from exc

    raise TargetModelError("Target model is required; provide config.extra['target_model'] as a dict or TargetModel")


def _without_own_id_foreign_keys(target_model: TargetModel) -> TargetModel:
    """Return a copy of the target model without foreign keys whose column is the entity's own ID column.

    A foreign key column is named after the referenced entity's ``public_id``. For a reference to the same table,
    such as dataset to dataset, that is the entity's own ID column, so no separate column holds the reference.
    """
    entities = dict(target_model.entities)
    for entity_name, entity_spec in target_model.entities.items():
        foreign_keys = [
            foreign_key
            for foreign_key in entity_spec.foreign_keys
            if not entity_spec.public_id
            or (remote_spec := target_model.entities.get(foreign_key.entity)) is None
            or remote_spec.public_id != entity_spec.public_id
        ]
        if len(foreign_keys) != len(entity_spec.foreign_keys):
            entities[entity_name] = entity_spec.model_copy(update={"foreign_keys": foreign_keys})
    return target_model.model_copy(update={"entities": entities})


def _resolve_trusted_project_context(config: IngesterConfig) -> TrustedProjectContext | None:
    """Return the backend-owned project facts, or None when the caller supplied none.

    A caller-supplied ``sims_scope_name`` is rejected because the scope comes from the
    saved provider-schema pair, not from request configuration.
    """
    extras: dict[str, Any] = config.extra or {}
    if SIMS_SCOPE_OVERRIDE_KEY in extras:
        raise SubmissionContextError(
            f"'{SIMS_SCOPE_OVERRIDE_KEY}' cannot select the Change Request scope; " "the saved project provider-schema pair selects it"
        )

    raw_context = extras.get(TRUSTED_PROJECT_CONTEXT_KEY)
    if raw_context is None:
        return None
    if isinstance(raw_context, TrustedProjectContext):
        if not isinstance(raw_context.scope_name, str) or not raw_context.scope_name.strip():
            raise SubmissionContextError("Trusted project context requires a non-empty scope name")
        mapping_project_name, local_key_columns_by_entity, local_only_approvals = _resolve_local_only_approval_metadata(
            raw_context.project_name,
            raw_context.mapping_project_name,
            raw_context.local_key_columns_by_entity,
            raw_context.local_only_approvals,
        )
        verified_local_only_approval_owners = _resolve_verified_local_only_approval_owners(raw_context.verified_local_only_approval_owners)
        verified_reconciliation_links = _resolve_verified_reconciliation_links(raw_context.verified_reconciliation_links)
        _require_local_key_columns(verified_reconciliation_links, local_key_columns_by_entity, "reconciliation links")
        if verified_reconciliation_links and mapping_project_name != raw_context.project_name:
            raise ReconciliationApprovalError("Verified reconciliation links require mapping sidecar metadata for the trusted project")
        verified_local_only_aliases = _resolve_verified_local_only_aliases(raw_context.verified_local_only_aliases)
        _require_local_key_columns(verified_local_only_aliases, local_key_columns_by_entity, "local-only aliases")
        if verified_local_only_aliases and mapping_project_name != raw_context.project_name:
            raise ReconciliationApprovalError("Verified local-only aliases require mapping sidecar metadata for the trusted project")
        return replace(
            raw_context,
            mapping_project_name=mapping_project_name,
            local_key_columns_by_entity=local_key_columns_by_entity,
            local_only_approvals=local_only_approvals,
            verified_local_only_approval_owners=verified_local_only_approval_owners,
            verified_reconciliation_links=verified_reconciliation_links,
            verified_local_only_aliases=verified_local_only_aliases,
        )
    if not isinstance(raw_context, dict):
        raise SubmissionContextError(f"'{TRUSTED_PROJECT_CONTEXT_KEY}' must be a TrustedProjectContext")

    project_name = raw_context.get("project_name")
    provider_code = raw_context.get("provider_code")
    provider_schema = raw_context.get("provider_schema")
    scope_name = raw_context.get("scope_name")
    data_provider_id = raw_context.get("data_provider_id")
    raw_keys = raw_context.get("business_keys") or {}
    raw_nullable_keys = raw_context.get("nullable_keys") or {}
    mapping_project_name, local_key_columns_by_entity, local_only_approvals = _resolve_local_only_approval_metadata(
        project_name,
        raw_context.get("mapping_project_name"),
        raw_context.get("local_key_columns_by_entity") or {},
        raw_context.get("local_only_approvals") or {},
    )
    verified_local_only_approval_owners = _resolve_verified_local_only_approval_owners(
        raw_context.get("verified_local_only_approval_owners") or {}
    )
    verified_reconciliation_links = _resolve_verified_reconciliation_links(raw_context.get("verified_reconciliation_links") or {})
    _require_local_key_columns(verified_reconciliation_links, local_key_columns_by_entity, "reconciliation links")
    verified_local_only_aliases = _resolve_verified_local_only_aliases(raw_context.get("verified_local_only_aliases") or {})
    _require_local_key_columns(verified_local_only_aliases, local_key_columns_by_entity, "local-only aliases")

    if not isinstance(project_name, str) or not project_name.strip():
        raise SubmissionContextError("Trusted project context requires a non-empty project_name")
    if not isinstance(provider_code, str) or not provider_code.strip():
        raise SubmissionContextError("Trusted project context requires a non-empty provider_code")
    if not isinstance(provider_schema, str) or not provider_schema.strip():
        raise SubmissionContextError("Trusted project context requires a non-empty provider_schema")
    if not isinstance(scope_name, str) or not scope_name.strip():
        raise SubmissionContextError("Trusted project context requires a non-empty scope_name")
    if not isinstance(data_provider_id, int) or isinstance(data_provider_id, bool) or data_provider_id <= 0:
        raise SubmissionContextError("Trusted project context requires a positive integer data_provider_id")
    if not isinstance(raw_keys, dict):
        raise SubmissionContextError("Trusted project context business_keys must map entity names to key lists")
    if not isinstance(raw_nullable_keys, dict):
        raise SubmissionContextError("Trusted project context nullable_keys must map entity names to key lists")
    if verified_reconciliation_links and mapping_project_name != project_name:
        raise ReconciliationApprovalError("Verified reconciliation links require mapping sidecar metadata for the trusted project")
    if verified_local_only_aliases and mapping_project_name != project_name:
        raise ReconciliationApprovalError("Verified local-only aliases require mapping sidecar metadata for the trusted project")

    business_keys: dict[str, tuple[str, ...]] = {}
    for entity_name, key_columns in raw_keys.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise SubmissionContextError("Trusted project context business_keys requires non-empty entity names")
        if not isinstance(key_columns, (list, tuple)):
            raise SubmissionContextError(f"Trusted project context business_keys['{entity_name}'] must be a list of column names")
        business_keys[entity_name] = tuple(str(column) for column in key_columns)

    nullable_keys: dict[str, tuple[str, ...]] = {}
    for entity_name, key_columns in raw_nullable_keys.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise SubmissionContextError("Trusted project context nullable_keys requires non-empty entity names")
        if not isinstance(key_columns, (list, tuple)):
            raise SubmissionContextError(f"Trusted project context nullable_keys['{entity_name}'] must be a list of column names")
        nullable_keys[entity_name] = tuple(str(column) for column in key_columns)

    return TrustedProjectContext(
        project_name=project_name.strip(),
        provider_code=provider_code.strip(),
        provider_schema=provider_schema.strip(),
        scope_name=scope_name.strip(),
        data_provider_id=data_provider_id,
        business_keys=business_keys,
        nullable_keys=nullable_keys,
        mapping_project_name=mapping_project_name,
        local_key_columns_by_entity=local_key_columns_by_entity,
        local_only_approvals=local_only_approvals,
        verified_local_only_approval_owners=verified_local_only_approval_owners,
        verified_reconciliation_links=verified_reconciliation_links,
        verified_local_only_aliases=verified_local_only_aliases,
    )


def _resolve_local_only_approval_metadata(
    project_name: Any,
    mapping_project_name: Any,
    raw_key_columns: Any,
    raw_approvals: Any,
) -> tuple[str | None, dict[str, tuple[str, ...]], dict[str, dict[str, LocalOnlyApproval]]]:
    """Validate and type the backend-owned local-only approval metadata."""
    has_approvals = isinstance(raw_approvals, Mapping) and bool(raw_approvals)
    if mapping_project_name is not None and (not isinstance(mapping_project_name, str) or not mapping_project_name.strip()):
        raise ReconciliationApprovalError("Mapping sidecar project name must be a non-empty string")
    if mapping_project_name is not None and mapping_project_name != project_name:
        raise ReconciliationApprovalError(
            f"Mapping sidecar project '{mapping_project_name}' does not match trusted project '{project_name}'"
        )
    if has_approvals and mapping_project_name != project_name:
        raise ReconciliationApprovalError("Local-only approvals require mapping sidecar metadata for the trusted project")
    if not isinstance(raw_key_columns, Mapping):
        raise ReconciliationApprovalError("Local-only approval key declarations must map entity names to ordered key columns")
    if not isinstance(raw_approvals, Mapping):
        raise ReconciliationApprovalError("Local-only approvals must map entity names to encoded business keys")

    key_columns_by_entity: dict[str, tuple[str, ...]] = {}
    for entity_name, raw_columns in raw_key_columns.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise ReconciliationApprovalError("Local-only approval key declarations require non-empty entity names")
        if isinstance(raw_columns, str):
            columns = (raw_columns,)
        elif isinstance(raw_columns, (list, tuple)) and all(isinstance(column, str) for column in raw_columns):
            columns = tuple(raw_columns)
        else:
            raise ReconciliationApprovalError(
                f"Local-only approval key declaration for '{entity_name}' must be an ordered list of column names"
            )
        if not columns or any(not column.strip() for column in columns):
            raise ReconciliationApprovalError(f"Local-only approval key declaration for '{entity_name}' cannot be empty or blank")
        if len(set(columns)) != len(columns):
            raise ReconciliationApprovalError(f"Local-only approval key declaration for '{entity_name}' contains duplicate columns")
        key_columns_by_entity[entity_name] = columns

    approvals_by_entity: dict[str, dict[str, LocalOnlyApproval]] = {}
    for entity_name, raw_entity_approvals in raw_approvals.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise ReconciliationApprovalError("Local-only approvals require non-empty entity names")
        if not isinstance(raw_entity_approvals, Mapping):
            raise ReconciliationApprovalError(f"Local-only approvals for '{entity_name}' must map encoded keys to approval records")
        approvals: dict[str, LocalOnlyApproval] = {}
        for encoded_key, raw_approval in raw_entity_approvals.items():
            if not isinstance(encoded_key, str) or not encoded_key:
                raise ReconciliationApprovalError(f"Local-only approvals for '{entity_name}' require non-empty encoded keys")
            try:
                approvals[encoded_key] = LocalOnlyApproval.model_validate(raw_approval)
            except (PydanticValidationError, TypeError, ValueError) as exc:
                raise ReconciliationApprovalError(f"Local-only approval for '{entity_name}' key '{encoded_key}' is invalid: {exc}") from exc
        if approvals:
            approvals_by_entity[entity_name] = approvals

    return mapping_project_name, key_columns_by_entity, approvals_by_entity


def _resolve_verified_local_only_approval_owners(raw_owners: Any) -> dict[str, dict[str, LinkOwner]]:
    """Validate owner metadata checked against the saved reconciliation catalog."""
    if not isinstance(raw_owners, Mapping):
        raise ReconciliationApprovalError("Verified local-only approval owners must map entities to encoded business keys")

    owners_by_entity: dict[str, dict[str, LinkOwner]] = {}
    for entity_name, raw_entity_owners in raw_owners.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise ReconciliationApprovalError("Verified local-only approval owners require non-empty entity names")
        if not isinstance(raw_entity_owners, Mapping):
            raise ReconciliationApprovalError(f"Verified local-only approval owners for '{entity_name}' must map encoded keys to owners")

        owners: dict[str, LinkOwner] = {}
        for encoded_key, raw_owner in raw_entity_owners.items():
            if not isinstance(encoded_key, str) or not encoded_key:
                raise ReconciliationApprovalError(f"Verified local-only approval owners for '{entity_name}' require non-empty encoded keys")
            try:
                owners[encoded_key] = LinkOwner.model_validate(raw_owner)
            except (PydanticValidationError, TypeError, ValueError) as exc:
                raise ReconciliationApprovalError(
                    f"Verified local-only approval owner for '{entity_name}' key '{encoded_key}' is invalid: {exc}"
                ) from exc
        if owners:
            owners_by_entity[entity_name] = owners

    return owners_by_entity


def _resolve_verified_reconciliation_links(raw_links: Any) -> dict[str, dict[str, int]]:
    """Validate target IDs for accepted reconciliation links verified by the backend."""
    if not isinstance(raw_links, Mapping):
        raise ReconciliationApprovalError("Verified reconciliation links must map entities to encoded business keys")

    links_by_entity: dict[str, dict[str, int]] = {}
    for entity_name, raw_entity_links in raw_links.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise ReconciliationApprovalError("Verified reconciliation links require non-empty entity names")
        if not isinstance(raw_entity_links, Mapping):
            raise ReconciliationApprovalError(f"Verified reconciliation links for '{entity_name}' must map encoded keys to target IDs")

        links: dict[str, int] = {}
        for encoded_key, target_id in raw_entity_links.items():
            if not isinstance(encoded_key, str) or not encoded_key:
                raise ReconciliationApprovalError(f"Verified reconciliation links for '{entity_name}' require non-empty encoded keys")
            if not isinstance(target_id, int) or isinstance(target_id, bool) or target_id < 0:
                raise ReconciliationApprovalError(
                    f"Verified reconciliation link for '{entity_name}' key '{encoded_key}' requires a non-negative integer target ID"
                )
            links[encoded_key] = target_id
        if links:
            links_by_entity[entity_name] = links

    return links_by_entity


def _resolve_verified_local_only_aliases(raw_aliases: Any) -> dict[str, dict[str, str]]:
    """Validate grouped child keys and their parent keys for aliases verified by the backend."""
    if not isinstance(raw_aliases, Mapping):
        raise ReconciliationApprovalError("Verified local-only aliases must map entities to child and parent business keys")

    aliases_by_entity: dict[str, dict[str, str]] = {}
    for entity_name, raw_entity_aliases in raw_aliases.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise ReconciliationApprovalError("Verified local-only aliases require non-empty entity names")
        if not isinstance(raw_entity_aliases, Mapping):
            raise ReconciliationApprovalError(f"Verified local-only aliases for '{entity_name}' must map child keys to parent keys")

        aliases: dict[str, str] = {}
        for child_key, parent_key in raw_entity_aliases.items():
            if not isinstance(child_key, str) or not child_key.strip():
                raise ReconciliationApprovalError(f"Verified local-only aliases for '{entity_name}' require non-empty child keys")
            if not isinstance(parent_key, str) or not parent_key.strip():
                raise ReconciliationApprovalError(
                    f"Verified local-only alias for '{entity_name}' key '{child_key}' requires a non-empty parent key"
                )
            if parent_key == child_key:
                raise ReconciliationApprovalError(
                    f"Verified local-only alias for '{entity_name}' key '{child_key}' cannot be its own parent"
                )
            aliases[child_key] = parent_key
        if aliases:
            aliases_by_entity[entity_name] = aliases

    return aliases_by_entity


def _require_local_key_columns(
    keys_by_entity: Mapping[str, Mapping[str, object]],
    key_columns_by_entity: dict[str, tuple[str, ...]],
    description: str,
) -> None:
    """Require saved local-key columns for each entity with backend-verified reconciliation data."""
    for entity_name in keys_by_entity:
        if not key_columns_by_entity.get(entity_name):
            raise ReconciliationApprovalError(f"Verified {description} for '{entity_name}' require saved local-key columns")


def _resolve_submission_context(
    config: IngesterConfig,
    trusted_project_context: TrustedProjectContext | None = None,
) -> SubmissionContext:
    """Load submission-scoped metadata from the ingester config input."""
    extras: dict[str, Any] = config.extra or {}
    context_data = extras.get("submission_context")

    if isinstance(context_data, SubmissionContext):
        return _apply_trusted_context(
            context_data if context_data.run_id is not None else replace(context_data, run_id=str(uuid4())),
            trusted_project_context,
        )

    if not isinstance(context_data, dict):
        raise SubmissionContextError("Submission context is required; provide config.extra['submission_context']")

    _reject_conflicting_identity_inputs(context_data, trusted_project_context)

    submission_name = context_data.get("submission_name") or config.submission_name
    project_name = context_data.get("project_name")
    timestamp = context_data.get("timestamp")

    if not isinstance(submission_name, str) or not submission_name.strip():
        raise SubmissionContextError("Submission context requires a non-empty submission_name")
    if not isinstance(project_name, str) or not project_name.strip():
        raise SubmissionContextError("Submission context requires a non-empty project_name")

    parsed_timestamp = _parse_submission_timestamp(timestamp)

    binding_set_uuid: str | None = _optional_string(context_data, "binding_set_uuid", SubmissionContextError)
    change_request_name: str | None = _optional_string(context_data, "change_request_name", SubmissionContextError)
    run_id: str | None = _resolve_run_id(context_data)
    datatype: str | None = _optional_string(context_data, "datatype", SubmissionContextError)
    identifier: str | None = _optional_string(context_data, "identifier", SubmissionContextError)
    description: str | None = _optional_string(context_data, "description", SubmissionContextError)
    issue_identifier: str | None = _optional_string(context_data, "issue_identifier", SubmissionContextError)
    author: str | None = _optional_string(context_data, "author", SubmissionContextError)
    data_provider_code: str | None = _optional_string(context_data, "data_provider_code", SubmissionContextError)

    normalized_datatype: str = _normalize_datatype(datatype)
    normalized_identifier: str = _normalize_identifier(identifier)
    normalized_description: str | None = _normalize_description(description)

    return _apply_trusted_context(
        SubmissionContext(
            submission_name=submission_name.strip(),
            project_name=project_name.strip(),
            timestamp=parsed_timestamp,
            binding_set_uuid=binding_set_uuid,
            change_request_name=change_request_name,
            run_id=run_id,
            datatype=normalized_datatype,
            identifier=normalized_identifier,
            description=normalized_description,
            issue_identifier=issue_identifier.strip() if isinstance(issue_identifier, str) else None,
            author=author.strip() if isinstance(author, str) else None,
            data_provider_code=data_provider_code.strip() if isinstance(data_provider_code, str) else None,
        ),
        trusted_project_context,
    )


def _reject_conflicting_identity_inputs(
    context_data: dict[str, Any],
    trusted_project_context: TrustedProjectContext | None,
) -> None:
    """Reject caller identity values that disagree with the authorized saved project."""
    if trusted_project_context is None:
        return

    conflicts: list[str] = []
    provider_schema = context_data.get("provider_schema")
    if provider_schema is not None and (
        not isinstance(provider_schema, str) or provider_schema.strip() != trusted_project_context.provider_schema
    ):
        conflicts.append(f"provider_schema '{provider_schema}' does not match the saved provider schema")
    scope_name = context_data.get("scope_name")
    if scope_name is not None and (not isinstance(scope_name, str) or scope_name.strip() != trusted_project_context.scope_name):
        conflicts.append(f"scope_name '{scope_name}' does not match the saved provider-schema scope")

    if conflicts:
        raise SubmissionContextError("Submission context conflicts with the authorized project: " + "; ".join(conflicts))


def _apply_trusted_context(
    submission_context: SubmissionContext,
    trusted_project_context: TrustedProjectContext | None,
) -> SubmissionContext:
    """Replace caller identity values with the trusted project values.

    Caller values that agree with the saved project are accepted; values that disagree
    are rejected instead of silently replaced, so a tampered request cannot change which
    project, provider, or scope a run uses.
    """
    if trusted_project_context is None:
        return submission_context

    conflicts: list[str] = []
    if submission_context.project_name.strip() != trusted_project_context.project_name:
        conflicts.append(
            f"project_name '{submission_context.project_name}' does not match the authorized project "
            f"'{trusted_project_context.project_name}'"
        )
    if submission_context.data_provider_code and submission_context.data_provider_code.strip() != trusted_project_context.provider_code:
        conflicts.append(
            f"data_provider_code '{submission_context.data_provider_code}' does not match the saved provider "
            f"'{trusted_project_context.provider_code}'"
        )
    if submission_context.scope_name and submission_context.scope_name.strip() != trusted_project_context.scope_name:
        conflicts.append(f"scope_name '{submission_context.scope_name}' does not match the saved provider-schema scope")

    if conflicts:
        raise SubmissionContextError("Submission context conflicts with the authorized project: " + "; ".join(conflicts))

    return replace(
        submission_context,
        project_name=trusted_project_context.project_name,
        data_provider_code=trusted_project_context.provider_code,
        scope_name=trusted_project_context.scope_name,
    )


def _resolve_run_id(context_data: dict[str, Any]) -> str | None:
    """Return a persisted run ID, or mint a fresh one when absent.

    The persisted value is authoritative for retries; a missing value mints a
    new UUID so each intentional execution gets a distinct idempotency key.
    """
    persisted: str | None = _optional_string(context_data, "run_id", SubmissionContextError)
    return persisted if persisted else str(uuid4())


def _optional_string(data: dict[str, Any], field_name: str, error_type: type[InputResolutionError]) -> str | None:
    """Return an optional string config value or raise an input error."""
    value = data.get(field_name)
    if value is not None and not isinstance(value, str):
        readable_field_name = field_name.replace("_", " ")
        raise error_type(f"Submission context {readable_field_name} must be a string when provided")
    return value


def _normalize_datatype(datatype: str | None) -> str:
    if not isinstance(datatype, str) or not datatype.strip():
        raise SubmissionContextError("Submission context requires a non-empty datatype")

    normalized_datatype = datatype.strip().lower()
    if normalized_datatype not in APPROVED_DATATYPES:
        raise SubmissionContextError("Submission context datatype must be one of: " + ", ".join(sorted(APPROVED_DATATYPES)))
    return normalized_datatype


def _normalize_identifier(identifier: str | None) -> str:
    if not isinstance(identifier, str) or not identifier.strip():
        raise SubmissionContextError("Submission context requires a non-empty identifier")

    normalized_identifier: str = normalize_submission_identifier(identifier)
    if not is_valid_submission_identifier(normalized_identifier):
        raise SubmissionContextError(
            "Submission context identifier must contain only A-Z, 0-9, and '_' characters and be shorter than 40 chars"
        )
    return normalized_identifier


def _normalize_description(description: str | None) -> str | None:
    normalized_description: str | None = description.strip() if isinstance(description, str) else None
    if normalized_description == "":
        return None
    if normalized_description is None:
        return None
    if "\n" in normalized_description or "\r" in normalized_description:
        raise SubmissionContextError("Submission context description must be a single line")
    if len(normalized_description) >= 80:
        raise SubmissionContextError("Submission context description must be shorter than 80 characters")
    return normalized_description


def _parse_submission_timestamp(value: object) -> datetime:
    """Parse submission timestamps accepted at the config input."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise SubmissionContextError("Submission context timestamp must be a valid ISO-8601 datetime string") from exc

    raise SubmissionContextError("Submission context requires a timestamp")


def _resolve_identity_assignments(config: IngesterConfig) -> dict[str, dict[object, IdentityAssignment]]:
    """Load optional identity assignments from the ingester config input."""
    extras: dict[str, Any] = config.extra or {}
    raw_assignments = extras.get("identity_assignments")

    if raw_assignments is None:
        return {}
    if not isinstance(raw_assignments, dict):
        raise IdentityAssignmentError("Identity assignments must be a mapping of entity names to row assignments")

    assignments: dict[str, dict[object, IdentityAssignment]] = {}
    for entity_name, entity_assignments in raw_assignments.items():
        assignments[entity_name] = _resolve_entity_identity_assignments(entity_name, entity_assignments)

    return assignments


def _resolve_entity_identity_assignments(
    entity_name: object,
    entity_assignments: object,
) -> dict[object, IdentityAssignment]:
    """Normalize identity assignments for one entity."""
    if not isinstance(entity_name, str) or not entity_name.strip():
        raise IdentityAssignmentError("Identity assignment entity names must be non-empty strings")
    if not isinstance(entity_assignments, dict):
        raise IdentityAssignmentError(f"Identity assignments for '{entity_name}' must be a row-to-assignment mapping")

    return {
        row_index: _resolve_identity_assignment(entity_name, row_index, assignment) for row_index, assignment in entity_assignments.items()
    }


def _resolve_identity_assignment(entity_name: str, row_index: object, assignment: object) -> IdentityAssignment:
    """Normalize one row identity assignment."""
    if isinstance(assignment, IdentityAssignment):
        return assignment
    if not isinstance(assignment, dict):
        raise IdentityAssignmentError(f"Identity assignment for '{entity_name}' row '{row_index}' must be a dict or IdentityAssignment")

    state = assignment.get("state")
    try:
        normalized_state = ChangeRowState(state)
    except ValueError as exc:
        raise IdentityAssignmentError(f"Identity assignment for '{entity_name}' row '{row_index}' has invalid state '{state}'") from exc

    target_id = assignment.get("target_id")
    if target_id is not None and not isinstance(target_id, int):
        raise IdentityAssignmentError(f"Identity assignment for '{entity_name}' row '{row_index}' target_id must be an integer")

    note = assignment.get("note")
    if note is not None and not isinstance(note, str):
        raise IdentityAssignmentError(f"Identity assignment for '{entity_name}' row '{row_index}' note must be a string")

    tracked_identity_uuid = assignment.get("tracked_identity_uuid")
    if tracked_identity_uuid is not None:
        try:
            tracked_identity_uuid = str(UUID(str(tracked_identity_uuid)))
        except ValueError as exc:
            raise IdentityAssignmentError(
                f"Identity assignment for '{entity_name}' row '{row_index}' tracked_identity_uuid must be a UUID"
            ) from exc

    return IdentityAssignment(state=normalized_state, target_id=target_id, note=note, tracked_identity_uuid=tracked_identity_uuid)


def _resolve_staging_target_schema(config: IngesterConfig) -> str | None:
    """Resolve the optional explicit schema used by the inline staging strategy."""
    extras: dict[str, Any] = config.extra or {}
    raw_schema = extras.get(STAGING_TARGET_SCHEMA_KEY)
    if raw_schema is None:
        return None
    if not isinstance(raw_schema, str):
        raise DeployStrategyError(f"'{STAGING_TARGET_SCHEMA_KEY}' must be a string when provided")
    return raw_schema


def _resolve_deploy_strategy(config: IngesterConfig, staging_target_schema: str | None = None) -> Any | None:
    """Resolve the optional deploy-rendering strategy from the ingester input."""
    extras: dict[str, Any] = config.extra or {}
    try:
        return resolve_deploy_artifact_strategy(extras.get("deploy_strategy"), staging_target_schema=staging_target_schema)
    except ValueError as exc:
        raise DeployStrategyError(str(exc)) from exc


def _resolve_mutable_fields_by_entity(config: IngesterConfig) -> dict[str, list[str]]:
    """Resolve optional mutable-field comparison scope per entity."""
    extras: dict[str, Any] = config.extra or {}
    raw = extras.get("mutable_fields_by_entity")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise InputResolutionError("mutable_fields_by_entity must be a mapping of entity names to field lists")

    resolved: dict[str, list[str]] = {}
    for entity_name, fields in raw.items():
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise InputResolutionError("mutable_fields_by_entity keys must be non-empty strings")
        if not isinstance(fields, list):
            raise InputResolutionError(f"mutable_fields_by_entity['{entity_name}'] must be a list of field names")

        normalized_fields: list[str] = []
        for field_name in fields:
            if not isinstance(field_name, str) or not field_name.strip():
                raise InputResolutionError(f"mutable_fields_by_entity['{entity_name}'] entries must be non-empty strings")
            normalized_fields.append(field_name.strip())

        resolved[entity_name.strip()] = normalized_fields

    return resolved


def _resolve_existing_row_update_entities(config: IngesterConfig) -> set[str] | None:
    """Resolve the optional first-slice allowlist for existing-row updates."""
    extras: dict[str, Any] = config.extra or {}
    raw = extras.get("existing_row_update_entities")
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise InputResolutionError("existing_row_update_entities must be a list of entity names")

    resolved: set[str] = set()
    for entity_name in raw:
        if not isinstance(entity_name, str) or not entity_name.strip():
            raise InputResolutionError("existing_row_update_entities entries must be non-empty strings")
        resolved.add(entity_name.strip())
    return resolved
