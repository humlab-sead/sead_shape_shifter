"""Service for entity reconciliation against SEAD database."""

import asyncio
import json
import math
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

import httpx
import yaml
from loguru import logger
from pydantic import ValidationError as PydanticValidationError
from pydantic_core import to_jsonable_python

from backend.app.clients.reconciliation_client import (
    CandidateVerificationProtocolError,
    CandidateVerificationUnavailableError,
    ReconciliationClient,
    ReconciliationQuery,
    RecordSelectionInvalidRequestError,
    RecordSelectionNotFoundError,
    RecordSelectionServiceError,
    RecordSelectionTooLargeError,
    RecordSelectionUnavailableError,
    RecordSelectionUnsupportedError,
)
from backend.app.core.operation_manager import OperationStatus, operation_manager
from backend.app.exceptions import (
    ConfigurationError,
    DependencyError,
    DomainException,
    ReconciliationManifestError,
    ResourceConflictError,
    ResourceNotFoundError,
    ValidationError,
)
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.mappers.reconciliation_mapper import ReconciliationMapper
from backend.app.models import AutoReconcileResult, Project, ReconciliationCandidate
from backend.app.models.reconciliation import (
    CandidateVerificationRequestItem,
    CandidateVerificationResult,
    CurationColumnOption,
    CurationOptionsResponse,
    DecisionBatchCounts,
    DecisionBatchResult,
    DecisionDraft,
    ExportToMappingOutcome,
    ExportToMappingResult,
    ReconciliationIssue,
    ReconciliationQueryResult,
    ReconciliationRecord,
    ReconciliationRecordDetails,
    ReconciliationRowError,
    RecordSelectionBrowseResult,
    RecordSelectionCapabilities,
    RecordSelectionSearchRequest,
    RecordSelectionSearchResult,
    SavedDecision,
    SpecificationDecisionCounts,
)
from backend.app.models.shapeshift import PreviewResult
from backend.app.services import ProjectService, ShapeShiftService
from backend.app.services.mapping_service import MappingService
from backend.app.services.reconciliation.candidate_cache import CachedSearchResult
from backend.app.services.reconciliation.mapping_manager import (
    EntityMappingManager,
    has_catalog_curated_values,
    has_catalog_groups,
    validate_catalog_version,
)
from backend.app.services.reconciliation.record_details import record_details_from_values
from backend.app.services.reconciliation.reference_validation import (
    POSTGRES_INTEGER_MAX,
    accepted_reference_error,
    parse_record_uri,
)
from backend.app.services.reconciliation.resolvers import ReconciliationSourceResolver
from backend.app.utils.caches import EntityFieldsCache
from backend.app.utils.exceptions import BadRequestError, NotFoundError
from src.model import ShapeShiftProject
from src.reconciliation import model as core
from src.reconciliation.curation import (
    complete_unique_set_values,
    editable_columns,
    effective_values,
    validate_curated_row,
)
from src.reconciliation.grouping import foreign_key_differences, grouping_foreign_key_columns
from src.reconciliation.mapping_manager import MappingManager, MappingSnapshot, MappingVersionConflictError
from src.reconciliation.mapping_model import (
    Alias,
    EntityMapping,
    EntityType,
    Link,
    LinkOwner,
    LinkSource,
    LocalOnlyApproval,
    MappingCatalog,
    encode_local_key,
)
from src.reconciliation.source_strategy import ReconciliationSourceStrategy, SourceStrategyType
from src.target_model import TargetModel, TargetModelSpecValidator
from src.types.fixed_entity_types import is_missing_fixed_entity_value


@dataclass
class ResolvedSourceRows:
    """Normalized target rows with optional search-source errors."""

    rows: list[dict[str, Any]]
    local_key: str | list[str]
    errors: list[ReconciliationRowError] = field(default_factory=list)
    target_rows: list[dict[str, Any]] = field(default_factory=list)


# Operator text that starts with ``id:`` always means an exact target-ID lookup.
_EXACT_IDENTIFIER_PATTERN = re.compile(r"^id:\s*(.*)$", re.IGNORECASE | re.DOTALL)

# Entity field names for the reconciliation specification checks. Module level, because a new
# ReconciliationService is created for each request. The time limit bounds how long a column
# change in source data, without a configuration change, can go unnoticed.
ENTITY_FIELDS_CACHE_TTL_SECONDS: int = 15 * 60
_entity_fields_cache = EntityFieldsCache(ttl_seconds=ENTITY_FIELDS_CACHE_TTL_SECONDS)


def _accepted_confidence(
    candidate_id: str, candidates: list[core.ResolutionCandidate], previous: core.ResolvedEntityPair | None
) -> float | None:
    """Returns the confidence (0.0-1.0) to store when a candidate is accepted.

    Uses the cached candidate's score. If the cache has no score for it, keeps the confidence
    of the previous decision when that decision accepted the same candidate.
    """
    for candidate in candidates:
        if candidate.id == candidate_id and candidate.score is not None:
            return candidate.score / 100
    if previous is not None and previous.candidate_id == candidate_id:
        return previous.confidence
    return None


def _canonical_value(value: Any) -> str:
    """Return a comparable representation used to detect changed source values.

    Preview rows reach the browser as JSON, so the value the operator saw is
    already JSON-safe while the freshly resolved row still holds native values
    such as ``datetime``. Both copies are converted with the same JSON
    conversion, so an unchanged date, time, or duration compares equal after
    that round trip.
    """
    item = getattr(value, "item", None)
    if callable(item) and not isinstance(value, (str, bytes, bytearray)):
        try:
            value = item()
        except (TypeError, ValueError):
            pass
    if value is None:
        return "null"
    if isinstance(value, float) and not math.isfinite(value):
        return "null"
    try:
        converted = to_jsonable_python(value)
    except (TypeError, ValueError):
        converted = str(value)
    return json.dumps(converted, sort_keys=True, default=str)


def _normalized_curated_map(values: dict[str, Any] | None) -> dict[str, Any] | None:
    """Treat absent and empty curated maps as the same persisted state."""
    return dict(values) if values else None


@dataclass
class ReconciliationExportPreflight:
    """Files and decisions captured before awaiting candidate verification."""

    project_name: str
    entity_name: str
    target_field: str
    project_path: str
    catalog_path: Path
    catalog_content: bytes | None
    project_file_path: Path
    project_content: bytes
    sidecar_path: Path
    sidecar_content: bytes | None
    sidecar_snapshot: MappingSnapshot
    expected_local_key: str | list[str]
    expected_public_id: str
    owner: LinkOwner
    resolution_set: core.EntityResolutionSet
    accepted: dict[str, core.ResolvedEntityPair]
    local_only: dict[str, core.ResolvedEntityPair]
    exportable: dict[str, core.ResolvedEntityPair]
    verification_items: dict[str, CandidateVerificationRequestItem]
    skipped_manual: int
    groups: dict[str, list[str]] = field(default_factory=dict)
    child_links: dict[str, int] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)
    group_issues: list[ReconciliationIssue] = field(default_factory=list)


class ReconciliationQueryService:
    """Service for building reconciliation queries."""

    class QueryBuildResult:
        def __init__(
            self,
            queries: dict[str, ReconciliationQuery],
            key_mapping: dict[str, str],
            row_keys: dict[int, str],
            errors: list[ReconciliationRowError],
        ):
            self.queries: dict[str, ReconciliationQuery] = queries
            self.key_mapping: dict[str, str] = key_mapping
            self.row_keys: dict[int, str] = row_keys
            self.errors: list[ReconciliationRowError] = errors

    @staticmethod
    def index_rows(rows: list[dict[str, Any]], local_key: str | list[str]) -> tuple[dict[int, str], list[ReconciliationRowError]]:
        """Return unique encoded keys and errors for every invalid row."""
        columns = [local_key] if isinstance(local_key, str) else local_key
        if not columns or len(columns) != len(set(columns)):
            raise ValidationError("Reconciliation requires a nonempty ordered business key without repeated columns")
        indexed: dict[int, str] = {}
        occurrences: dict[str, list[int]] = {}
        errors: list[ReconciliationRowError] = []
        for index, row in enumerate(rows):
            missing = [column for column in columns if column not in row or is_missing_fixed_entity_value(row[column])]
            if missing:
                errors.append(ReconciliationRowError(row_index=index, message=f"Missing business key component(s): {missing}"))
                continue
            values = [row[column] for column in columns]
            key = encode_local_key(local_key, values[0] if isinstance(local_key, str) else values)
            indexed[index] = key
            occurrences.setdefault(key, []).append(index)
        for key, indices in occurrences.items():
            if len(indices) > 1:
                for index in indices:
                    indexed.pop(index)
                    errors.append(ReconciliationRowError(row_index=index, local_key_value=key, message="Duplicate business key"))
        return indexed, errors

    def create(
        self,
        target_field: str,
        entity_mapping: core.EntityResolutionSet,
        max_candidates: int,
        source_data: ResolvedSourceRows,
        service_type: str,
    ) -> QueryBuildResult:
        """Build reconciliation queries from source data based on entity spec.

        Args:
            target_field: Target field name for reconciliation
            entity_mapping: Entity mapping specification (domain model)
            max_candidates: Max candidates per query
            source_data: Source data rows
            service_type: Reconciliation service entity type

        Returns:
            dict of query_id -> ReconciliationQuery
            dict of query_id -> source_value_mapping
        """
        queries: dict[str, ReconciliationQuery] = {}
        key_mapping: dict[str, str] = {}
        row_keys, errors = self.index_rows(source_data.rows, source_data.local_key)
        errors.extend(source_data.errors)
        blocked = {error.row_index for error in source_data.errors}

        for idx, row in enumerate(source_data.rows):
            # A group child follows its parent, so it is not searched.
            if idx not in row_keys or idx in blocked or entity_mapping.parent_of(row_keys[idx]) is not None:
                continue
            existing = entity_mapping.get(row_keys[idx])
            if existing is not None and existing.status != core.DecisionStatus.PROPOSED:
                continue
            target_value = row.get(target_field)
            if is_missing_fixed_entity_value(target_value):
                errors.append(ReconciliationRowError(row_index=idx, local_key_value=row_keys[idx], message="Missing search label"))
                continue

            query_string: str = str(target_value)
            query_id: str = f"q{idx}"
            key_mapping[query_id] = row_keys[idx]

            # Build properties from property_mappings
            # Maps service property IDs to source column values
            properties: list[dict[str, str]] = []
            for property_id, source_column in entity_mapping.metadata.property_mappings.items():
                value = row.get(source_column)
                if value is not None:
                    properties.append({"pid": property_id, "v": str(value)})

            queries[query_id] = ReconciliationQuery(
                query=query_string,
                entity_type=service_type,
                limit=max_candidates,
                properties=properties if properties else None,
            )

        return ReconciliationQueryService.QueryBuildResult(queries=queries, key_mapping=key_mapping, row_keys=row_keys, errors=errors)


class ReconciliationService:
    """
    Service for managing entity reconciliation.

    Uses read-only ShapeShiftProject from disk for reconciliation workflow.
    Prevents reconciliation if project has unsaved changes.
    """

    def __init__(self, config_dir: Path, reconciliation_client: ReconciliationClient):
        """
        Initialize reconciliation service.

        Args:
            config_dir: Directory containing project files
            reconciliation_client: Client for OpenRefine reconciliation API
        """
        self.config_dir = Path(config_dir)
        self.reconciliation_client: ReconciliationClient = reconciliation_client
        self.project_service: ProjectService = ProjectService()
        self.mapping_service: MappingService = MappingService(self.project_service)
        self.query_builder: ReconciliationQueryService = ReconciliationQueryService()
        self.shapeshift_service: ShapeShiftService | None = None
        # Lazy-load mapping manager to avoid circular imports
        self._mapping_manager: "EntityMappingManager | None" = None

    async def ensure_reconciliation_eligibility(self, service_type: str, property_mappings: dict[str, str]) -> None:
        """Check that the service manifest supports a type and all saved property IDs."""
        try:
            manifest = await self.reconciliation_client.get_service_manifest()
        except (httpx.HTTPError, ValueError) as exc:
            raise ReconciliationManifestError(
                "The reconciliation service manifest is unavailable or invalid; candidate matching was not started."
            ) from exc

        if not isinstance(manifest, dict):
            raise ReconciliationManifestError(
                "The reconciliation service returned a malformed manifest; candidate matching was not started."
            )

        default_types = manifest.get("defaultTypes")
        if not isinstance(default_types, list):
            raise ReconciliationManifestError("The reconciliation service manifest is missing a valid defaultTypes list.")

        default_type_ids: set[str] = set()
        for item in default_types:
            if (
                not isinstance(item, dict)  # pylint: disable=too-many-boolean-expressions
                or not isinstance(item.get("id"), str)
                or not item["id"].strip()
                or ("name" in item and not isinstance(item["name"], str))
                or item["id"] in default_type_ids
            ):
                raise ReconciliationManifestError("The reconciliation service manifest contains an invalid or duplicate default type.")
            default_type_ids.add(item["id"])

        reconciliation = manifest.get("reconciliation")
        supported_types = reconciliation.get("supportedTypes") if isinstance(reconciliation, dict) else None
        if not isinstance(supported_types, list):
            raise ReconciliationManifestError("The reconciliation service manifest is missing a valid reconciliation.supportedTypes list.")

        supported_type_ids: set[str] = set()
        for item in supported_types:
            if not isinstance(item, str) or not item.strip() or item in supported_type_ids or item not in default_type_ids:
                raise ReconciliationManifestError("The reconciliation service manifest contains an invalid or unresolved supported type.")
            supported_type_ids.add(item)

        extend = manifest.get("extend")
        property_settings = extend.get("property_settings") if isinstance(extend, dict) else None
        if not isinstance(property_settings, list):
            raise ReconciliationManifestError("The reconciliation service manifest is missing a valid extend.property_settings list.")

        served_properties: set[str] = set()
        for item in property_settings:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not item["name"].strip()
                or not isinstance(item.get("entity_types"), list)
                or any(not isinstance(entity_type, str) or not entity_type.strip() for entity_type in item["entity_types"])
            ):
                raise ReconciliationManifestError("The reconciliation service manifest contains an invalid property setting.")
            if service_type in item["entity_types"]:
                served_properties.add(item["name"])

        if service_type not in supported_type_ids:
            raise ValidationError(f"Remote type '{service_type}' is not supported for reconciliation.")

        if not isinstance(property_mappings, dict) or any(not isinstance(property_id, str) for property_id in property_mappings):
            raise ValidationError("Saved reconciliation property mappings must use property IDs as string keys.")

        unsupported_properties = sorted(set(property_mappings) - served_properties)
        if unsupported_properties:
            names = ", ".join(f"'{property_id}'" for property_id in unsupported_properties)
            raise ValidationError(f"Property mapping(s) {names} are not declared for remote type '{service_type}'.")

    @property
    def catalog_manager(self) -> "EntityMappingManager":
        """Get entity mapping manager (lazy-loaded)."""
        if self._mapping_manager is None:

            self._mapping_manager = EntityMappingManager(
                project_service=self.project_service,
                config_dir=self.config_dir,
            )
        return self._mapping_manager

    async def get_reconciliation_preview(self, project_name: str, entity_name: str, target_field: str) -> list[dict]:
        """
        Get preview data for entity with reconciliation mappings applied.

        Args:
            project_name: Project name
            entity_name: Entity name
            target_field: Target field for reconciliation

        Returns:
            List of rows with source data + reconciliation status (target_id, confidence, etc.)
        """
        # Load entity mapping registry (now returns domain model)
        registry: core.EntityResolutionCatalog = await self.catalog_manager.load_catalog_async(project_name)

        # Use domain model method
        entity_mapping: core.EntityResolutionSet | None = registry.get(entity_name, target_field)
        if entity_mapping is None:
            raise NotFoundError(f"No reconciliation spec for entity '{entity_name}' with target field '{target_field}'")

        source_data = await self.get_resolved_source_data(project_name, entity_name, entity_mapping)
        cache = self.catalog_manager.candidate_cache(project_name)
        cached = await asyncio.to_thread(cache.read_results, entity_name, target_field)
        row_keys, key_errors = self.query_builder.index_rows(source_data.rows, source_data.local_key)
        errors: dict[int, list[str]] = {}
        for error in key_errors + source_data.errors:
            errors.setdefault(error.row_index, []).append(error.message)

        enriched_data: list[dict] = []
        service_type = entity_mapping.metadata.remote.service_type
        target_model = self._resolve_curation_target_model(project_name)
        target_spec = target_model.entities.get(entity_name) if target_model is not None else None
        editable = editable_columns(target_spec, target_model) if target_spec is not None and target_model is not None else {}
        for index, row in enumerate(source_data.rows):
            key = row_keys.get(index)
            mapping = entity_mapping.get(key) if key else None
            row_errors = list(errors.get(index, []))
            search_result = cached.get(key) if key else None
            candidates = search_result.candidates if search_result else []
            parent_key = entity_mapping.parent_of(key) if key else None
            if (
                search_result is not None
                and search_result.error
                and parent_key is None
                and (mapping is None or mapping.status == core.DecisionStatus.PROPOSED)
            ):
                row_errors.append(search_result.error)
            # A row with cached candidates and no catalog entry is waiting for review, unless it follows a parent.
            status = mapping.status if mapping else (core.DecisionStatus.PROPOSED if candidates and parent_key is None else None)
            if mapping is not None and mapping.status == core.DecisionStatus.ACCEPTED:
                reference_error = accepted_reference_error(mapping.candidate_id, mapping.target_id, service_type)
                if reference_error is not None:
                    row_errors.append(reference_error)
            target_row = source_data.target_rows[index] if index < len(source_data.target_rows) else {}
            curation_source_values = {column: target_row[column] for column in editable if column in target_row}
            enriched_row = {
                **row,
                "local_key_value": key,
                "parent_key": parent_key,
                "group_child_keys": list(entity_mapping.groups.get(key, [])) if key else [],
                "status": status.value if status else None,
                "target_id": mapping.target_id if mapping else None,
                "candidate_id": mapping.candidate_id if mapping else None,
                "confidence": mapping.confidence if mapping else None,
                "notes": mapping.notes if mapping else "",
                "curated_values": mapping.curated_values if mapping else None,
                "curation_source_values": curation_source_values,
                "candidates": [ReconciliationMapper.candidate_to_dto(candidate).model_dump() for candidate in candidates],
                "errors": row_errors,
            }
            metadata: dict[str, Any] = {}
            if "reconciliation_metadata" in row:
                metadata["source_value"] = row["reconciliation_metadata"]
            if search_result is not None and search_result.translation is not None:
                metadata["translation"] = ReconciliationMapper.translation_to_dto(search_result.translation).model_dump()
            if metadata:
                enriched_row["reconciliation_metadata"] = metadata
            enriched_data.append(enriched_row)

        logger.info(f"Retrieved {len(enriched_data)} preview rows for entity '{entity_name}'")
        return enriched_data

    async def get_curation_options(self, project_name: str, entity_name: str, target_field: str) -> CurationOptionsResponse:
        """Return editable target-model columns for one reconciliation entity."""
        registry = await self.catalog_manager.load_catalog_async(project_name)
        if registry.get(entity_name, target_field) is None:
            raise NotFoundError(f"No reconciliation spec for entity '{entity_name}' with target field '{target_field}'")

        target_model = self._resolve_curation_target_model(project_name)
        reason = self._grouping_unavailable_reason(entity_name, target_model)
        entity_spec = target_model.entities.get(entity_name) if target_model is not None else None
        grouping: dict[str, Any] = {
            "grouping_available": reason is None,
            "grouping_unavailable_reason": reason,
            "group_foreign_key_columns": (
                grouping_foreign_key_columns(entity_spec, target_model) if reason is None and entity_spec and target_model else []
            ),
        }
        if target_model is None or entity_spec is None:
            return CurationOptionsResponse(available=False, **grouping)

        columns = editable_columns(entity_spec, target_model)
        if not columns:
            return CurationOptionsResponse(available=False, **grouping)
        name_column = f"{entity_name}_name"
        return CurationOptionsResponse(
            available=True,
            **grouping,
            columns=[
                CurationColumnOption(
                    name=name,
                    required=column.required,
                    nullable=column.nullable,
                    type=column.type,
                    allowed_values=column.allowed_values,
                    is_name=name == name_column,
                )
                for name, column in columns.items()
            ],
        )

    @staticmethod
    def _grouping_unavailable_reason(entity_name: str, target_model: TargetModel | None) -> str | None:
        """Returns why rows of an entity cannot be grouped, or None when they can."""
        if target_model is None:
            return "Grouping requires a target model, and the project has none configured."
        entity_spec = target_model.entities.get(entity_name)
        if entity_spec is None:
            return f"Grouping requires '{entity_name}' to be an entity in the target model."
        if entity_spec.role != "classifier":
            role = f"role '{entity_spec.role}'" if entity_spec.role else "no role"
            return f"Grouping is available only for classifier entities; '{entity_name}' has {role}."
        return None

    def _resolve_curation_target_model(self, project_name: str) -> TargetModel | None:
        """Resolve the configured target model, or return None when none is configured."""
        api_project = self.project_service.load_project(project_name)
        if api_project.metadata is None or api_project.metadata.target_model is None:
            return None

        try:
            core_project: ShapeShiftProject = ProjectMapper.to_core(api_project)
            target_model_data: Any = core_project.metadata.target_model
            if not isinstance(target_model_data, dict):
                raise ValueError("Resolved target model must be a mapping")
            target_model = TargetModel.model_validate(target_model_data)
            issues = TargetModelSpecValidator().validate(target_model)
            if issues:
                details = "; ".join(issue.message for issue in issues)
                raise ValueError(details)
        except (
            ConfigurationError,
            FileNotFoundError,
            OSError,
            UnicodeError,
            yaml.YAMLError,
            ValueError,
            TypeError,
            PydanticValidationError,
        ) as exc:
            logger.warning("Could not resolve target model for reconciliation curation in '{}': {}", project_name, exc)
            raise BadRequestError("The configured target model could not be loaded or is invalid for reconciliation curation") from exc

        return target_model

    async def get_resolved_source_data(
        self, project_name: str, entity_name: str, entity_mapping: core.EntityResolutionSet, *, fresh: bool = False
    ) -> ResolvedSourceRows:
        """
        Resolve source data based on source in entity.

        Loads fresh ShapeShiftProject from disk (read-only for reconciliation).

        Args:
            project_name: Project name
            entity_name: Entity to reconcile
            entity_mapping: Entity mapping specification (domain model)
            fresh: When true, preview-based sources bypass warm and cached rows so
                current external source data is validated.

        Returns:
            Normalized target rows, optionally enriched with keyed search data.
        """
        # Load project once and pass to resolver (eliminates redundant loading)
        api_config: Project = self.project_service.load_project(project_name)
        project: ShapeShiftProject = ProjectMapper.to_core(api_config)

        strategy: SourceStrategyType = ReconciliationSourceStrategy.determine_strategy(entity_name, entity_mapping.metadata.source)
        mapping_service = MappingService(self.project_service)
        sidecar_entity = mapping_service.get_entity_mapping(project_name, entity_name)
        local_key = sidecar_entity.local_key
        target_rows = await self._resolve_target_entity_rows(project_name, entity_name, entity_mapping, project, fresh=fresh)
        if strategy == SourceStrategyType.TARGET_ENTITY:
            return ResolvedSourceRows(rows=target_rows, local_key=local_key, target_rows=target_rows)

        resolver_cls = ReconciliationSourceResolver.get_resolver_cls_for_strategy(strategy)
        search_rows = await resolver_cls(project_name, project, self.project_service).resolve(entity_name, entity_mapping, fresh=fresh)
        search_keys, search_errors = self.query_builder.index_rows(search_rows, local_key)
        if search_errors:
            indices = [error.row_index for error in search_errors]
            raise ValidationError(f"Search source has missing or duplicate business keys at rows {indices}")

        target_keys, _ = self.query_builder.index_rows(target_rows, local_key)
        by_key = {key: search_rows[index] for index, key in search_keys.items()}
        key_columns = [local_key] if isinstance(local_key, str) else local_key
        rows: list[dict[str, Any]] = []
        errors: list[ReconciliationRowError] = []
        for index, target in enumerate(target_rows):
            key = target_keys.get(index)
            search = by_key.get(key) if key is not None else None
            if key is not None and search is None:
                errors.append(ReconciliationRowError(row_index=index, local_key_value=key, message="No matching search-source row"))
            rows.append(
                {
                    **target,
                    **{
                        column: value
                        for column, value in (search or {}).items()
                        if column not in key_columns and column not in {"system_id", sidecar_entity.public_id}
                    },
                }
            )
        return ResolvedSourceRows(rows=rows, local_key=local_key, errors=errors, target_rows=target_rows)

    async def _resolve_target_entity_rows(
        self,
        project_name: str,
        entity_name: str,
        entity_mapping: core.EntityResolutionSet,
        project: ShapeShiftProject,
        *,
        fresh: bool,
    ) -> list[dict[str, Any]]:
        """Resolve normalized rows from the target entity without merging a search source."""
        target_resolver = ReconciliationSourceResolver.get_resolver_cls_for_strategy(SourceStrategyType.TARGET_ENTITY)(
            project_name, project, self.project_service
        )
        return await target_resolver.resolve(entity_name, entity_mapping, fresh=fresh)

    @staticmethod
    def _reference_issue(
        decision: core.ResolvedEntityPair, entity_type: str | None, row_index: int | None = None
    ) -> ReconciliationIssue | None:
        """Return a row-specific issue when an accepted reference is invalid."""
        error = accepted_reference_error(decision.candidate_id, decision.target_id, entity_type)
        if error is None:
            return None
        return ReconciliationIssue(
            row_index=row_index,
            local_key_value=decision.local_key_value,
            field="candidate_id",
            code="invalid_reference",
            message=error,
        )

    @staticmethod
    def _catalog_reference_issues(catalog: core.EntityResolutionCatalog) -> list[ReconciliationIssue]:
        """Return one issue for every decision that cannot be saved as written."""
        issues: list[ReconciliationIssue] = []
        for target_mappings in catalog.entities.values():
            for resolution_set in target_mappings.values():
                entity_type = resolution_set.metadata.remote.service_type
                for decision in resolution_set.links:
                    if decision.status == core.DecisionStatus.ACCEPTED:
                        issue = ReconciliationService._reference_issue(decision, entity_type)
                        if issue is not None:
                            issues.append(issue)
                        continue
                    if decision.target_id is not None:
                        issues.append(
                            ReconciliationIssue(
                                local_key_value=decision.local_key_value,
                                field="target_id",
                                code="invalid_decision",
                                message="Only an accepted decision may have a target ID",
                            )
                        )
                    if decision.candidate_id is not None:
                        issues.append(
                            ReconciliationIssue(
                                local_key_value=decision.local_key_value,
                                field="candidate_id",
                                code="invalid_decision",
                                message="Only an accepted decision may have a candidate URI",
                            )
                        )
        return issues

    @staticmethod
    def _read_optional_file(path: Path) -> bytes | None:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None

    def _prepare_export_to_mapping_locked(self, project_name: str, entity_name: str, target_field: str) -> ReconciliationExportPreflight:
        """Validate one export and capture the files it depends on."""
        catalog_path = self.catalog_manager._get_default_catalog_filename(project_name)
        catalog_content = self._read_optional_file(catalog_path)
        reconciliation_catalog = self.catalog_manager.load_catalog(project_name)
        resolution_set = reconciliation_catalog.get(entity_name, target_field)
        if resolution_set is None:
            raise ResourceNotFoundError(
                f"No reconciliation registry for entity '{entity_name}' target '{target_field}'",
                resource_type="entity_mapping",
                resource_id=f"{entity_name}.{target_field}",
            )

        project = self.project_service.load_project(project_name)
        project_path = MappingService._project_path(project, project_name)
        project_file_path = Path(project.filename) if project.filename else Path(project_path)
        project_content = self._read_optional_file(project_file_path)
        if project_content is None:
            raise ResourceNotFoundError(
                f"Project configuration was not found for '{project_name}'",
                resource_type="project",
                resource_id=project_name,
            )

        try:
            core_project: ShapeShiftProject = ProjectMapper.to_core(project)
        except ConfigurationError as exc:
            if exc.context.get("specification") != "MappingSidecarSpecification":
                raise
            raise ResourceConflictError(
                f"Mapping metadata for entity '{entity_name}' does not match the project business key and public_id",
                resource_type="mapping-entity",
                resource_id=entity_name,
            ) from exc
        try:
            table = core_project.get_table(entity_name)
        except KeyError as exc:
            raise ResourceNotFoundError(
                f"Entity '{entity_name}' not found",
                resource_type="entity",
                resource_id=entity_name,
            ) from exc

        expected_local_key = self.mapping_service._default_local_key(table)
        expected_public_id = table.public_id
        if not expected_public_id:
            raise ValidationError(f"Entity '{entity_name}' has no public_id configured for reconciliation export")

        mapping_manager: MappingManager = self.mapping_service.manager
        sidecar_path: Path = mapping_manager._sidecar_path(project_path)
        sidecar_snapshot: MappingSnapshot = mapping_manager.load_snapshot(project_path)
        sidecar_content: bytes | None = self._read_optional_file(sidecar_path)
        sidecar: MappingCatalog = sidecar_snapshot.catalog
        existing_entity_mapping: EntityMapping | None = sidecar.entities.get(entity_name)  # pylint: disable=no-member
        if existing_entity_mapping is not None and (
            existing_entity_mapping.local_key != expected_local_key or existing_entity_mapping.public_id != expected_public_id
        ):
            raise ResourceConflictError(
                f"Mapping metadata for entity '{entity_name}' does not match the project business key and public_id",
                resource_type="mapping-entity",
                resource_id=entity_name,
            )

        owner = LinkOwner(entity_name=entity_name, target_field=target_field)
        accepted: dict[str, core.ResolvedEntityPair] = {
            decision.local_key_value: decision for decision in resolution_set.links if decision.status == core.DecisionStatus.ACCEPTED
        }
        local_only: dict[str, core.ResolvedEntityPair] = {
            decision.local_key_value: decision for decision in resolution_set.links if decision.status == core.DecisionStatus.LOCAL_ONLY
        }
        exportable: dict[str, core.ResolvedEntityPair] = {}
        skipped_manual = 0
        groups = {parent_key: list(child_keys) for parent_key, child_keys in resolution_set.groups.items()}
        # Children of an accepted or New parent claim their keys in the sidecar, like decisions do.
        claimed_children = [
            child_key
            for parent_key, child_keys in groups.items()
            if parent_key in accepted or parent_key in local_only
            for child_key in child_keys
        ]

        for local_key_value in dict.fromkeys((*accepted, *local_only, *claimed_children)):
            existing_link = existing_entity_mapping.links.get(local_key_value) if existing_entity_mapping else None
            existing_approval = existing_entity_mapping.local_only_approvals.get(local_key_value) if existing_entity_mapping else None
            existing_alias = existing_entity_mapping.aliases.get(local_key_value) if existing_entity_mapping else None
            if existing_alias is not None and existing_alias.owner != owner:
                raise ResourceConflictError(
                    f"Mapping key {local_key_value!r} has an alias owned by "
                    f"{existing_alias.owner.entity_name}.{existing_alias.owner.target_field}",
                    resource_type="mapping-alias",
                    resource_id=f"{entity_name}:{local_key_value}",
                )
            if existing_link is not None and existing_link.owner is not None and existing_link.owner != owner:
                raise ResourceConflictError(
                    f"Mapping key {local_key_value!r} is owned by {existing_link.owner.entity_name}.{existing_link.owner.target_field}",
                    resource_type="mapping-link",
                    resource_id=f"{entity_name}:{local_key_value}",
                )
            if existing_approval is not None and existing_approval.owner != owner:
                raise ResourceConflictError(
                    f"Mapping key {local_key_value!r} has a local-only approval owned by "
                    f"{existing_approval.owner.entity_name}.{existing_approval.owner.target_field}",
                    resource_type="mapping-local-only-approval",
                    resource_id=f"{entity_name}:{local_key_value}",
                )
            if (
                local_key_value in local_only
                and existing_link is not None
                and (existing_link.source != LinkSource.RECONCILIATION or existing_link.owner is None)
                # A manual link on a group parent is reported with the other group conflicts.
                and not (local_key_value in groups and existing_link.owner is None)
            ):
                raise ResourceConflictError(
                    f"Mapping key {local_key_value!r} has a protected link and cannot receive a local-only approval",
                    resource_type="mapping-local-only-approval",
                    resource_id=f"{entity_name}:{local_key_value}",
                )
            for other_entity, target_mappings in reconciliation_catalog.entities.items():
                if other_entity != entity_name:
                    continue
                for other_field, other_spec in target_mappings.items():
                    if (other_entity, other_field) == (entity_name, target_field):
                        continue
                    parent_key = other_spec.parent_of(local_key_value)
                    claiming_key = parent_key if parent_key is not None else local_key_value
                    if any(
                        decision.local_key_value == claiming_key
                        and decision.status in {core.DecisionStatus.ACCEPTED, core.DecisionStatus.LOCAL_ONLY}
                        for decision in other_spec.links
                    ):
                        raise ResourceConflictError(
                            f"Another reconciliation specification has a claim for key {local_key_value!r}",
                            resource_type="mapping-link",
                            resource_id=f"{entity_name}:{local_key_value}",
                        )

            if local_key_value in accepted and existing_link is not None and existing_link.owner is None:
                skipped_manual += 1
            elif local_key_value in accepted:
                exportable[local_key_value] = accepted[local_key_value]

        child_links, aliases, manual_children, group_issues = self._plan_group_export(
            resolution_set, accepted, local_only, existing_entity_mapping
        )
        skipped_manual += manual_children
        # A parent with children is verified even when its own manual link already agrees.
        verified = {**exportable, **{key: accepted[key] for key in groups if key in accepted}}

        service_type = resolution_set.metadata.remote.service_type
        if verified and not service_type:
            raise ConfigurationError(f"Entity '{entity_name}' has no reconciliation service type configured")

        missing_candidate_keys = [key for key, decision in verified.items() if not decision.candidate_id]
        if missing_candidate_keys:
            keys = ", ".join(repr(key) for key in missing_candidate_keys)
            raise ValidationError(
                f"Accepted decisions need to be re-accepted with their selected candidate before export. Business key(s): {keys}"
            )

        reference_issues = [issue for decision in verified.values() if (issue := self._reference_issue(decision, service_type)) is not None]
        if reference_issues:
            raise ValidationError(
                "Accepted decisions contain invalid target references. No mapping links were changed.",
                issues=[issue.model_dump() for issue in reference_issues],
            )

        verification_items = {
            key: CandidateVerificationRequestItem(type=service_type.lower(), id=decision.candidate_id)
            for key, decision in verified.items()
            if decision.candidate_id is not None and service_type is not None
        }

        return ReconciliationExportPreflight(
            project_name=project_name,
            entity_name=entity_name,
            target_field=target_field,
            project_path=project_path,
            catalog_path=catalog_path,
            catalog_content=catalog_content,
            project_file_path=project_file_path,
            project_content=project_content,
            sidecar_path=sidecar_path,
            sidecar_content=sidecar_content,
            sidecar_snapshot=sidecar_snapshot,
            expected_local_key=expected_local_key,
            expected_public_id=expected_public_id,
            owner=owner,
            resolution_set=resolution_set,
            accepted=accepted,
            local_only=local_only,
            exportable=exportable,
            verification_items=verification_items,
            skipped_manual=skipped_manual,
            groups=groups,
            child_links=child_links,
            aliases=aliases,
            group_issues=group_issues,
        )

    @staticmethod
    def _plan_group_export(
        resolution_set: core.EntityResolutionSet,
        accepted: dict[str, core.ResolvedEntityPair],
        local_only: dict[str, core.ResolvedEntityPair],
        entity_mapping: EntityMapping | None,
    ) -> tuple[dict[str, int], dict[str, str], int, list[ReconciliationIssue]]:
        """Works out what each group writes to the mapping sidecar.

        Returns the target ID of each child of an accepted parent, the parent key of each child of
        a New parent, the number of children kept on an agreeing manual link, and one issue for
        every rejected parent and conflicting manual link.
        """
        child_links: dict[str, int] = {}
        aliases: dict[str, str] = {}
        manual_children = 0
        issues: list[ReconciliationIssue] = []

        def manual_link(key: str) -> Link | None:
            link = entity_mapping.links.get(key) if entity_mapping else None
            return link if link is not None and link.owner is None else None

        for parent_key, child_keys in resolution_set.groups.items():
            parent = resolution_set.get(parent_key)
            if parent is not None and parent.status == core.DecisionStatus.REJECTED:
                issues.append(
                    ReconciliationIssue(
                        local_key_value=parent_key,
                        code="rejected_group_parent",
                        message=f"Group parent {parent_key!r} is rejected; ungroup its rows or change its decision.",
                    )
                )
                continue
            if parent_key in accepted:
                target_id = accepted[parent_key].target_id
                for key in (parent_key, *child_keys):
                    link = manual_link(key)
                    if link is None:
                        if key != parent_key and target_id is not None:
                            child_links[key] = target_id
                    elif link.target_id != target_id:
                        issues.append(
                            ReconciliationIssue(
                                local_key_value=key,
                                code="manual_link_conflict",
                                message=(
                                    f"Business key {key!r} has a manual link to target ID {link.target_id}, but its group "
                                    f"under {parent_key!r} resolves to {target_id}. Remove the link or ungroup the row."
                                ),
                            )
                        )
                    elif key != parent_key:
                        manual_children += 1
            elif parent_key in local_only:
                for key in (parent_key, *child_keys):
                    link = manual_link(key)
                    if link is not None:
                        issues.append(
                            ReconciliationIssue(
                                local_key_value=key,
                                code="manual_link_conflict",
                                message=(
                                    f"Business key {key!r} has a manual link to target ID {link.target_id}, but its group "
                                    f"under {parent_key!r} is New. Remove the link or ungroup the row."
                                ),
                            )
                        )
                    elif key != parent_key:
                        aliases[key] = parent_key
        return child_links, aliases, manual_children, issues

    async def _validate_export_rows(self, preflight: ReconciliationExportPreflight) -> None:
        """Checks groups and New decisions against current target rows and raises one error for all problems.

        The unmerged target rows are loaded at most once, and only when a check needs them.
        """
        loaded: list[tuple[ShapeShiftProject, list[dict[str, Any]]]] = []

        async def load_rows() -> tuple[ShapeShiftProject, list[dict[str, Any]]]:
            if not loaded:
                api_project = self.project_service.load_project(preflight.project_name)
                project: ShapeShiftProject = ProjectMapper.to_core(api_project)
                rows = await self._resolve_target_entity_rows(
                    preflight.project_name, preflight.entity_name, preflight.resolution_set, project, fresh=True
                )
                loaded.append((project, rows))
            return loaded[0]

        group_issues = [*preflight.group_issues, *await self._validate_group_export_rows(preflight, load_rows)]
        new_issues = await self._validate_local_only_export_rows(preflight, load_rows)
        if group_issues:
            raise ValidationError(
                "Reconciliation groups could not be exported; no mapping links were changed.",
                issues=[issue.model_dump() for issue in (*group_issues, *new_issues)],
            )
        if new_issues:
            raise ValidationError(
                "New reconciliation decisions could not be exported; correct the reported target-row or uniqueness issues first.",
                issues=[issue.model_dump() for issue in new_issues],
            )

    async def _validate_group_export_rows(
        self,
        preflight: ReconciliationExportPreflight,
        load_rows: Callable[[], Awaitable[tuple[ShapeShiftProject, list[dict[str, Any]]]]],
    ) -> list[ReconciliationIssue]:
        """Returns the problems of groups whose members cannot share one target row."""
        if not preflight.groups:
            return []

        target_model = self._resolve_curation_target_model(preflight.project_name)
        reason = self._grouping_unavailable_reason(preflight.entity_name, target_model)
        if reason is not None:
            return [ReconciliationIssue(code="grouping_unavailable", message=reason)]
        assert target_model is not None
        columns = grouping_foreign_key_columns(target_model.entities[preflight.entity_name], target_model)

        _, rows = await load_rows()
        row_keys, key_errors = self.query_builder.index_rows(rows, preflight.expected_local_key)
        key_to_index = {key: index for index, key in row_keys.items()}
        repeated = {error.local_key_value for error in key_errors if error.local_key_value is not None}
        issues: list[ReconciliationIssue] = []
        for parent_key, child_keys in preflight.groups.items():
            members: dict[str, dict[str, Any]] = {}
            if parent_key in key_to_index:
                members[parent_key] = rows[key_to_index[parent_key]]
            else:
                children = ", ".join(repr(key) for key in child_keys)
                issues.append(
                    ReconciliationIssue(
                        local_key_value=parent_key,
                        code="missing_group_parent",
                        message=(
                            f"Parent {parent_key!r} of grouped row(s) {children} does not identify exactly one current "
                            "target row. Ungroup the rows."
                        ),
                    )
                )
            for child_key in child_keys:
                if child_key in key_to_index:
                    members[child_key] = rows[key_to_index[child_key]]
                    continue
                code = "ambiguous_group_child" if child_key in repeated else "missing_group_child"
                issues.append(
                    ReconciliationIssue(
                        local_key_value=child_key,
                        code=code,
                        message=f"Row {child_key!r} grouped under {parent_key!r} does not identify exactly one current target row.",
                    )
                )
            for column in foreign_key_differences(members, columns):
                keys = ", ".join(repr(key) for key in members)
                issues.append(
                    ReconciliationIssue(
                        local_key_value=parent_key,
                        field=column,
                        code="foreign_key_mismatch",
                        message=f"Rows in a group must have the same value in column '{column}'. Business keys: {keys}.",
                    )
                )
        return issues

    async def _validate_local_only_export_rows(
        self,
        preflight: ReconciliationExportPreflight,
        load_rows: Callable[[], Awaitable[tuple[ShapeShiftProject, list[dict[str, Any]]]]],
    ) -> list[ReconciliationIssue]:
        """Returns the problems of New values and unique sets that block exporting approvals."""
        if not preflight.local_only:
            return []

        target_model = self._resolve_curation_target_model(preflight.project_name)
        has_saved_curations = any(decision.curated_values for decision in preflight.local_only.values())
        if target_model is None:
            if has_saved_curations:
                raise ValidationError("Curated New values require the target model used to validate them; no approvals were exported.")
            return []

        entity_spec = target_model.entities.get(preflight.entity_name)
        if entity_spec is None:
            if has_saved_curations:
                raise ValidationError(
                    f"Target model has no entity '{preflight.entity_name}' for its saved curated New values; no approvals were exported."
                )
            return []

        project, rows = await load_rows()
        row_keys, key_errors = self.query_builder.index_rows(rows, preflight.expected_local_key)
        issues: list[ReconciliationIssue] = []
        rows_by_key: dict[str, dict[str, Any]] = {}
        for key, decision in preflight.local_only.items():
            matches = [index for index, row_key in row_keys.items() if row_key == key]
            ambiguous = any(error.local_key_value == key for error in key_errors)
            if len(matches) != 1 or ambiguous:
                issues.append(
                    ReconciliationIssue(
                        local_key_value=key,
                        code="new_row_not_found" if not matches else "ambiguous_new_row",
                        message=f"New business key {key!r} does not identify exactly one current normalized target row.",
                    )
                )
                continue
            row = rows[matches[0]]
            rows_by_key[key] = row
            if decision.curated_values:
                for issue in validate_curated_row(
                    preflight.entity_name,
                    entity_spec,
                    target_model,
                    row,
                    decision.curated_values,
                ):
                    issues.append(
                        ReconciliationIssue(
                            local_key_value=key,
                            field=issue.field,
                            code=issue.code,
                            message=issue.message,
                        )
                    )

        foreign_key_namespaces: dict[str, tuple[str, str]] = {}
        project_table = project.get_table(preflight.entity_name)
        for foreign_key in entity_spec.foreign_keys:
            if foreign_key.via is not None:
                continue
            parent_spec = target_model.entities.get(foreign_key.entity)
            if parent_spec is None or not parent_spec.public_id:
                continue
            foreign_key_namespaces[parent_spec.public_id] = (
                foreign_key.entity,
                project_table.foreign_key_value_sources.get(foreign_key.entity, "system_id"),
            )

        seen_unique_values: dict[tuple[int, tuple[tuple[str, Any], ...]], str] = {}
        for key, row in rows_by_key.items():
            decision = preflight.local_only[key]
            values = effective_values(row, decision.curated_values)
            for set_index, unique_set in enumerate(entity_spec.unique_sets):
                normalized = complete_unique_set_values(unique_set, values)
                if normalized is None:
                    continue
                comparison = tuple(
                    (
                        column,
                        ("direct_fk", *foreign_key_namespaces[column], *value) if column in foreign_key_namespaces else value,
                    )
                    for column, value in normalized
                )
                identity = (set_index, comparison)
                previous_key = seen_unique_values.get(identity)
                if previous_key is not None:
                    columns = ", ".join(unique_set)
                    issues.append(
                        ReconciliationIssue(
                            local_key_value=key,
                            field=columns,
                            code="duplicate_new_values",
                            message=(f"New rows {previous_key!r} and {key!r} have the same values for target unique set " f"({columns})."),
                        )
                    )
                else:
                    seen_unique_values[identity] = key

        return issues

    def _export_inputs_unchanged(self, preflight: ReconciliationExportPreflight) -> bool:
        return (
            self._read_optional_file(preflight.catalog_path) == preflight.catalog_content
            and self._read_optional_file(preflight.project_file_path) == preflight.project_content
            and self._read_optional_file(preflight.sidecar_path) == preflight.sidecar_content
        )

    def _raise_export_changed_conflict(self, project_name: str) -> None:
        raise ResourceConflictError(
            "The reconciliation catalog, project configuration, or mapping sidecar "
            "changed during candidate verification. Reload and retry.",
            resource_type="reconciliation-export",
            resource_id=project_name,
        )

    def _refresh_export_preflight_locked(self, preflight: ReconciliationExportPreflight) -> ReconciliationExportPreflight:
        """Reload export inputs and reject any change made during candidate verification."""
        if not self._export_inputs_unchanged(preflight):
            self._raise_export_changed_conflict(preflight.project_name)

        try:
            current = self._prepare_export_to_mapping_locked(preflight.project_name, preflight.entity_name, preflight.target_field)
        except (DomainException, PydanticValidationError, BadRequestError, NotFoundError) as exc:
            if not self._export_inputs_unchanged(preflight):
                self._raise_export_changed_conflict(preflight.project_name)
            raise exc

        if (
            current.catalog_content != preflight.catalog_content
            or current.project_content != preflight.project_content
            or current.sidecar_content != preflight.sidecar_content
            or current.sidecar_snapshot.content_version != preflight.sidecar_snapshot.content_version
        ):
            self._raise_export_changed_conflict(preflight.project_name)
        return current

    @staticmethod
    def _validate_candidate_verification_results(
        preflight: ReconciliationExportPreflight, results: list[CandidateVerificationResult]
    ) -> None:
        expected_items = list(preflight.verification_items.items())
        if len(results) != len(expected_items):
            raise CandidateVerificationProtocolError("The Authority Service returned a different number of candidate results")

        for (local_key_value, request_item), result in zip(expected_items, results, strict=True):
            if result.type != request_item.type or result.id != request_item.id:
                raise CandidateVerificationProtocolError("The Authority Service returned candidate results in a different order")
            if result.outcome == "unsupported_type":
                raise CandidateVerificationProtocolError(f"The Authority Service does not support candidate type {result.type!r}")
            if result.outcome != "exists":
                raise DependencyError(
                    f"The Authority Service could not verify candidate {result.id!r} for business key "
                    f"{local_key_value!r}; no mapping links were changed."
                )
            if result.aggregate_id != preflight.accepted[local_key_value].target_id:
                raise CandidateVerificationProtocolError(
                    f"The Authority Service resolved a different target ID for business key {local_key_value!r}"
                )

    async def export_to_mapping(self, project_name: str, entity_name: str, target_field: str) -> ExportToMappingResult:
        """Verify accepted candidates and update only the links owned by this specification."""
        with self.project_service._get_lock(project_name):
            preflight = self._prepare_export_to_mapping_locked(project_name, entity_name, target_field)

        await self._validate_export_rows(preflight)
        if not preflight.verification_items:
            with self.project_service._get_lock(project_name):
                current = self._refresh_export_preflight_locked(preflight)
                return self._export_to_mapping_locked(current, None)

        try:
            verification_results = await self.reconciliation_client.verify_candidates(list(preflight.verification_items.values()))
        except CandidateVerificationUnavailableError as exc:
            raise DependencyError(
                "The Authority Service is unavailable; no mapping links were changed. Retry export when it is available."
            ) from exc
        except CandidateVerificationProtocolError as exc:
            raise DependencyError(f"Candidate verification failed; no mapping links were changed: {exc}") from exc

        with self.project_service._get_lock(project_name):
            current = self._refresh_export_preflight_locked(preflight)
            try:
                self._validate_candidate_verification_results(current, verification_results)
            except CandidateVerificationProtocolError as exc:
                raise DependencyError(f"Candidate verification failed; no mapping links were changed: {exc}") from exc
            return self._export_to_mapping_locked(current, verification_results)

    def _export_to_mapping_locked(
        self,
        preflight: ReconciliationExportPreflight,
        verification_results: list[CandidateVerificationResult] | None,
    ) -> ExportToMappingResult:
        """Apply verified outcomes to the captured sidecar and save with its version."""
        outcomes: dict[str, ExportToMappingOutcome] = {}
        if verification_results is not None:
            for local_key_value, _ in preflight.verification_items.items():
                outcomes[local_key_value] = ExportToMappingOutcome(local_key_value=local_key_value, outcome="verified")

        sidecar: MappingCatalog = preflight.sidecar_snapshot.catalog
        entity_mapping = sidecar.entities.get(preflight.entity_name) or EntityMapping(
            local_key=preflight.expected_local_key,
            public_id=preflight.expected_public_id,
            entity_type=EntityType.PRIMARY,
        )
        removed = 0
        for local_key_value, link in list(entity_mapping.links.items()):
            if link.owner == preflight.owner and local_key_value not in preflight.accepted and local_key_value not in preflight.child_links:
                del entity_mapping.links[local_key_value]
                removed += 1

        removed_local_only_approvals = 0
        for local_key_value, approval in list(entity_mapping.local_only_approvals.items()):
            if approval.owner == preflight.owner and local_key_value not in preflight.local_only:
                del entity_mapping.local_only_approvals[local_key_value]
                removed_local_only_approvals += 1

        removed_aliases = 0
        for local_key_value, alias in list(entity_mapping.aliases.items()):
            if alias.owner == preflight.owner and local_key_value not in preflight.aliases:
                del entity_mapping.aliases[local_key_value]
                removed_aliases += 1

        exported = 0
        exported_local_only_approvals = 0
        committed_at = datetime.now(timezone.utc)
        for local_key_value, decision in preflight.exportable.items():
            outcome = outcomes.get(local_key_value)
            if outcome is None:
                continue

            verified_at = committed_at if outcome.outcome == "verified" else None
            existing_link = entity_mapping.links.get(local_key_value)
            same_link = (
                existing_link is not None
                and existing_link.source == LinkSource.RECONCILIATION
                and existing_link.owner == preflight.owner
                and existing_link.target_id == decision.target_id
                and existing_link.confidence == decision.confidence
                and existing_link.notes == decision.notes
                and existing_link.committed_at is not None
                and existing_link.verified_at is not None
            )
            if same_link:
                continue

            entity_mapping.links[local_key_value] = Link(
                target_id=decision.target_id,
                source=LinkSource.RECONCILIATION,
                confidence=decision.confidence,
                committed_at=committed_at,
                owner=preflight.owner,
                verified_at=verified_at,
                notes=decision.notes,
                created_by="reconciliation",
            )
            exported += 1

        for local_key_value in preflight.local_only:
            existing_approval = entity_mapping.local_only_approvals.get(local_key_value)
            expected_values = _normalized_curated_map(preflight.local_only[local_key_value].curated_values)
            existing_values = _normalized_curated_map(existing_approval.curated_values) if existing_approval is not None else None
            if (
                existing_approval is not None
                and existing_approval.owner == preflight.owner
                and existing_approval.committed_at is not None
                and existing_values == expected_values
            ):
                continue
            entity_mapping.local_only_approvals[local_key_value] = LocalOnlyApproval(
                owner=preflight.owner,
                committed_at=committed_at,
                curated_values=expected_values,
            )
            exported_local_only_approvals += 1

        exported_child_links = 0
        for local_key_value, target_id in preflight.child_links.items():
            existing_link = entity_mapping.links.get(local_key_value)
            if existing_link is not None and existing_link.committed_at is not None and existing_link.verified_at is not None:
                stored = (existing_link.source, existing_link.owner, existing_link.target_id, existing_link.confidence, existing_link.notes)
                if stored == (LinkSource.RECONCILIATION, preflight.owner, target_id, None, None):
                    continue
            # The parent's candidate was verified, and the child resolves to the same target.
            entity_mapping.links[local_key_value] = Link(
                target_id=target_id,
                source=LinkSource.RECONCILIATION,
                committed_at=committed_at,
                owner=preflight.owner,
                verified_at=committed_at,
                created_by="reconciliation",
            )
            exported_child_links += 1

        exported_aliases = 0
        for local_key_value, parent_key in preflight.aliases.items():
            existing_alias = entity_mapping.aliases.get(local_key_value)
            if existing_alias is not None and existing_alias.parent_key == parent_key and existing_alias.committed_at is not None:
                continue
            entity_mapping.aliases[local_key_value] = Alias(parent_key=parent_key, owner=preflight.owner, committed_at=committed_at)
            exported_aliases += 1

        changes = (
            exported,
            removed,
            exported_local_only_approvals,
            removed_local_only_approvals,
            exported_child_links,
            exported_aliases,
            removed_aliases,
        )
        if any(changes):
            sidecar.entities[preflight.entity_name] = entity_mapping
            try:
                self.mapping_service.manager.save(
                    sidecar,
                    preflight.project_path,
                    expected_version=preflight.sidecar_snapshot.content_version,
                )
            except MappingVersionConflictError as exc:
                raise ResourceConflictError(
                    "The mapping sidecar changed during reconciliation export. Reload it and retry.",
                    resource_type="mapping-sidecar",
                    resource_id=preflight.project_name,
                ) from exc

        return ExportToMappingResult(
            exported=exported,
            removed=removed,
            exported_local_only_approvals=exported_local_only_approvals,
            removed_local_only_approvals=removed_local_only_approvals,
            skipped_manual=preflight.skipped_manual,
            exported_child_links=exported_child_links,
            exported_aliases=exported_aliases,
            removed_aliases=removed_aliases,
            entity=preflight.entity_name,
            field=preflight.target_field,
            outcomes=list(outcomes.values()),
        )

    def create_specification(
        self, project_name: str, entity_name: str, target_field: str, entity_mapping: core.EntityResolutionSet
    ) -> core.EntityResolutionCatalog:
        """Create a specification with its catalog read-modify-write under the project lock."""
        if any(decision.curated_values for decision in entity_mapping.links):
            raise ValidationError("Create New decisions without curated values, then edit them in the reconciliation row editor.")
        if entity_mapping.groups:
            raise ValidationError("Create specifications without groups, then group rows in the review view.")
        with self.project_service._get_lock(project_name):
            return self.catalog_manager.create_entity_mapping(project_name, entity_name, target_field, entity_mapping)

    def update_specification(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        source: "str | core.ResolutionSource | None",
        property_mappings: dict[str, str],
        remote: core.ResolutionTarget,
        auto_accept_threshold: float,
        review_threshold: float,
    ) -> core.EntityResolutionCatalog:
        """Update specification metadata with its catalog read-modify-write under the project lock."""
        with self.project_service._get_lock(project_name):
            return self.catalog_manager.update_entity_mapping(
                project_name,
                entity_name,
                target_field,
                source,
                property_mappings,
                remote,
                auto_accept_threshold,
                review_threshold,
            )

    def replace_catalog(self, project_name: str, catalog: core.EntityResolutionCatalog) -> core.EntityResolutionCatalog:
        """Save a whole catalog and remove links owned by specifications it removes."""
        with self.project_service._get_lock(project_name):
            validate_catalog_version(catalog.version, has_catalog_curated_values(catalog), has_catalog_groups(catalog))
            self.catalog_manager.validate_catalog_business_keys(project_name, catalog)
            issues = self._catalog_reference_issues(catalog)
            if issues:
                raise ValidationError(
                    "The reconciliation catalog contains invalid accepted references. No catalog or mapping change was saved.",
                    issues=[issue.model_dump() for issue in issues],
                )
            previous = self.catalog_manager.load_catalog(project_name)
            previous_curated = {
                (entity_name, target_field, decision.local_key_value): decision.curated_values
                for entity_name, fields in previous.entities.items()
                for target_field, resolution_set in fields.items()
                for decision in resolution_set.links
                if decision.curated_values
            }
            replacement_curated = {
                (entity_name, target_field, decision.local_key_value): decision.curated_values
                for entity_name, fields in catalog.entities.items()
                for target_field, resolution_set in fields.items()
                for decision in resolution_set.links
                if decision.curated_values
            }
            if previous_curated != replacement_curated:
                raise ValidationError(
                    "Whole-catalog updates cannot add, change, or remove curated New decisions. "
                    "Use the row editor so each change can be checked against its current source row."
                )
            if self._groups_by_specification(previous) != self._groups_by_specification(catalog):
                raise ValidationError(
                    "Whole-catalog updates cannot add, change, or remove groups. "
                    "Use the review view so each change can be checked against its current source rows."
                )
            removed_owners = {
                (entity_name, target_field)
                for entity_name, target_mappings in previous.entities.items()
                for target_field in target_mappings
                if not catalog.exists(entity_name, target_field)
            }
            removed_links, removed_approvals, removed_aliases = self._remove_owned_mapping_links_locked(project_name, removed_owners)
            try:
                self.catalog_manager.save_catalog(project_name, catalog)
            except OSError as exc:
                if removed_links or removed_approvals or removed_aliases:
                    aliases = f" {removed_aliases} alias(es) were also removed." if removed_aliases else ""
                    raise DomainException(
                        "The reconciliation catalog was not saved. The removed specifications are still present, but "
                        f"{removed_links} owned mapping link(s) and {removed_approvals} local-only approval(s) were already "
                        f"removed.{aliases} Retry saving the catalog.",
                        context={
                            "removed_owned_links": removed_links,
                            "removed_owned_approvals": removed_approvals,
                            "removed_owned_aliases": removed_aliases,
                        },
                    ) from exc
                raise
            cache = self.catalog_manager.candidate_cache(project_name)
            for entity_name, target_field in removed_owners:
                cache.delete(entity_name, target_field)
            return catalog

    def delete_specification(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        force: bool = False,
    ) -> tuple[core.EntityResolutionCatalog, int, int, int]:
        """Deletes a specification and the sidecar entries it owns.

        Returns the updated catalog and the number of removed links, approvals and aliases.
        """
        with self.project_service._get_lock(project_name):
            catalog = self.catalog_manager.load_catalog(project_name)
            resolution_set = catalog.get(entity_name, target_field)
            if resolution_set is not None and any(decision.curated_values for decision in resolution_set.links):
                raise ResourceConflictError(
                    f"Specification '{entity_name}.{target_field}' contains curated New decisions. "
                    "Delete or clear them in the row editor before deleting the specification."
                )
            self.catalog_manager.remove_specification(catalog, entity_name, target_field, force)
            removed_links, removed_approvals, removed_aliases = self._remove_owned_mapping_links_locked(
                project_name, {(entity_name, target_field)}
            )
            try:
                self.catalog_manager.save_catalog(project_name, catalog)
            except OSError as exc:
                if removed_links or removed_approvals or removed_aliases:
                    aliases = f" {removed_aliases} alias(es) were also removed." if removed_aliases else ""
                    raise DomainException(
                        f"Specification '{entity_name}.{target_field}' is still present, but {removed_links} owned "
                        f"mapping link(s) and {removed_approvals} local-only approval(s) were already removed.{aliases} "
                        "Retry the deletion.",
                        context={
                            "entity_name": entity_name,
                            "target_field": target_field,
                            "removed_owned_links": removed_links,
                            "removed_owned_approvals": removed_approvals,
                            "removed_owned_aliases": removed_aliases,
                        },
                    ) from exc
                raise
            self.catalog_manager.candidate_cache(project_name).delete(entity_name, target_field)
            return catalog, removed_links, removed_approvals, removed_aliases

    @staticmethod
    def _groups_by_specification(catalog: core.EntityResolutionCatalog) -> dict[tuple[str, str], dict[str, list[str]]]:
        """Returns the groups of every specification that has any."""
        return {
            (entity_name, target_field): resolution_set.groups
            for entity_name, target_field, resolution_set in catalog.list()
            if resolution_set.groups
        }

    def _remove_owned_mapping_links_locked(self, project_name: str, owners: set[tuple[str, str]]) -> tuple[int, int, int]:
        """Remove specified owners' links, approvals and aliases from a fresh sidecar snapshot under the project lock.

        Returns the number of removed links, approvals and aliases.
        """
        if not owners:
            return 0, 0, 0

        project = self.project_service.load_project(project_name)
        project_path = MappingService._project_path(project, project_name)
        mapping_manager = self.mapping_service.manager
        snapshot = mapping_manager.load_snapshot(project_path)
        removed = 0
        removed_approvals = 0
        removed_aliases = 0
        for entity_mapping in snapshot.catalog.entities.values():  # pylint: disable=no-member
            stale_keys = [
                local_key_value
                for local_key_value, link in entity_mapping.links.items()
                if link.owner is not None and (link.owner.entity_name, link.owner.target_field) in owners
            ]
            for local_key_value in stale_keys:
                del entity_mapping.links[local_key_value]
                removed += 1
            stale_approval_keys = [
                local_key_value
                for local_key_value, approval in entity_mapping.local_only_approvals.items()
                if (approval.owner.entity_name, approval.owner.target_field) in owners
            ]
            for local_key_value in stale_approval_keys:
                del entity_mapping.local_only_approvals[local_key_value]
                removed_approvals += 1
            stale_alias_keys = [
                local_key_value
                for local_key_value, alias in entity_mapping.aliases.items()
                if (alias.owner.entity_name, alias.owner.target_field) in owners
            ]
            for local_key_value in stale_alias_keys:
                del entity_mapping.aliases[local_key_value]
                removed_aliases += 1

        if removed or removed_approvals or removed_aliases:
            try:
                mapping_manager.save(snapshot.catalog, project_path, expected_version=snapshot.content_version)
            except MappingVersionConflictError as exc:
                raise ResourceConflictError(
                    "The mapping sidecar changed during specification removal. Reload it and retry.",
                    resource_type="mapping-sidecar",
                    resource_id=project_name,
                ) from exc
        return removed, removed_approvals, removed_aliases

    async def auto_reconcile_entity(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        entity_mapping: core.EntityResolutionSet,
        max_candidates: int = 3,
        operation_id: str | None = None,
    ) -> AutoReconcileResult:
        """
        Perform automatic reconciliation for an entity.

        Prevents reconciliation if project has unsaved changes.

        Args:
            project_name: Project name
            entity_name: Entity to reconcile
            target_field: Target field for reconciliation
            entity_mapping: Entity mapping specification (domain model)
            max_candidates: Max candidates per query
            operation_id: Optional operation ID for progress tracking

        Returns:
            AutoReconcileResult with counts and candidates

        Raises:
            ValueError: If project has unsaved changes
        """
        # Check the saved type and properties before changing or saving the catalog.
        registry: core.EntityResolutionCatalog = await self.catalog_manager.load_catalog_async(project_name)
        existing_mapping: core.EntityResolutionSet | None = registry.get(entity_name, target_field)
        mapping_to_check = existing_mapping or entity_mapping
        service_type: str | None = mapping_to_check.metadata.remote.service_type
        if service_type:
            await self.ensure_reconciliation_eligibility(service_type, mapping_to_check.metadata.property_mappings)

        thresholds_updated: bool = False

        if existing_mapping is None:
            # Add new mapping using domain model method
            registry.add(entity_name, target_field, entity_mapping)
            existing_mapping = entity_mapping
            thresholds_updated = True
        else:
            thresholds_updated = existing_mapping.metadata.update_thresholds(
                entity_mapping.metadata.auto_accept_threshold, entity_mapping.metadata.review_threshold
            )
            entity_mapping = existing_mapping

        if not service_type:
            if thresholds_updated:
                with self.project_service._get_lock(project_name):
                    latest_catalog = self.catalog_manager.load_catalog(project_name)
                    latest_mapping = latest_catalog.get(entity_name, target_field)
                    if latest_mapping is None:
                        latest_catalog.add(entity_name, target_field, entity_mapping)
                    else:
                        latest_mapping.metadata.update_thresholds(
                            entity_mapping.metadata.auto_accept_threshold,
                            entity_mapping.metadata.review_threshold,
                        )
                    self.catalog_manager.save_catalog(project_name, latest_catalog)
            logger.info(f"Reconciliation disabled for entity '{entity_name}' (no service_type configured)")
            return AutoReconcileResult(proposed=0, unmatched=0, total=0, candidates={}, errors=[])

        logger.info(f"Finding reconciliation candidates for entity '{entity_name}'")

        # Update progress: Starting
        if operation_id:
            operation_manager.update_progress(
                operation_id, status=OperationStatus.RUNNING, message=f"Loading source data for {entity_name}..."
            )

        source_data = await self.get_resolved_source_data(project_name, entity_name, entity_mapping)
        logger.info(f"Considering {len(source_data.rows)} normalized rows for reconciliation")

        # Update progress: Building queries
        if operation_id:
            operation_manager.update_progress(operation_id, message=f"Checking {len(source_data.rows)} normalized rows...")

        query_data: ReconciliationQueryService.QueryBuildResult = self.query_builder.create(
            target_field, entity_mapping, max_candidates, source_data, service_type
        )

        if operation_id:
            operation_manager.update_progress(
                operation_id,
                total=len(source_data.rows),
                current=0,
                message=f"Reconciling {len(query_data.queries)} queries...",
            )

        # Execute batch reconciliation with progress tracking
        logger.debug(f"Executing batch reconciliation for {len(query_data.queries)} queries")

        # For progress tracking, we'll process in smaller batches
        batch_size = 50
        all_results: dict[str, ReconciliationQueryResult] = {}

        # Convert dict to list of items for batching
        queries_items = list(query_data.queries.items())
        total_queries = len(queries_items)

        for i in range(0, total_queries, batch_size):
            # Check for cancellation
            if operation_id and operation_manager.is_cancelled(operation_id):
                logger.warning(f"Reconciliation cancelled for {entity_name}")
                raise BadRequestError(f"Reconciliation cancelled for {entity_name}")

            # Create batch dict
            batch_items = queries_items[i : i + batch_size]
            batch_dict = dict(batch_items)

            batch_results = await self.reconciliation_client.reconcile_batch(batch_dict)
            all_results.update(batch_results)

            # Update progress
            if operation_id:
                processed = min(i + batch_size, total_queries)
                operation_manager.update_progress(
                    operation_id, current=processed, message=f"Processed {processed}/{total_queries} queries..."
                )

        if operation_id:
            operation_manager.update_progress(operation_id, message="Processing reconciliation results...")

        errors = query_data.errors.copy()
        blocked = {error.row_index for error in source_data.errors}
        candidate_map: dict[str, list[ReconciliationCandidate]] = {}
        searched: dict[str, CachedSearchResult] = {}
        for index, key in query_data.row_keys.items():
            if index in blocked or entity_mapping.parent_of(key) is not None:
                continue
            existing = entity_mapping.get(key)
            if existing is not None and existing.status != core.DecisionStatus.PROPOSED:
                continue
            query_id = f"q{index}"
            if query_id in query_data.queries and query_id not in all_results:
                message = "Matching service omitted query result"
                errors.append(ReconciliationRowError(row_index=index, local_key_value=key, message=message))
                searched[key] = CachedSearchResult(error=message)
                continue
            result = all_results.get(query_id)
            candidates = result.candidates if result is not None else []
            candidate_map[key] = candidates
            searched[key] = CachedSearchResult(
                candidates=[ReconciliationMapper.candidate_to_domain(candidate) for candidate in candidates],
                translation=(
                    ReconciliationMapper.translation_to_domain(result.translation)
                    if result is not None and result.translation is not None
                    else None
                ),
            )
            # Candidates go to the cache. The catalog keeps a searched row only to carry its notes.
            if existing is not None and not existing.is_empty_proposal:
                entity_mapping.add(
                    core.ResolvedEntityPair(
                        local_key_value=key,
                        source_value=source_data.rows[index].get(target_field),
                        status=core.DecisionStatus.PROPOSED,
                        notes=existing.notes,
                    )
                )

        with self.project_service._get_lock(project_name):
            latest_catalog = self.catalog_manager.load_catalog(project_name)
            latest_mapping = latest_catalog.get(entity_name, target_field)
            if latest_mapping is None:
                latest_catalog.add(entity_name, target_field, entity_mapping)
                latest_mapping = entity_mapping
            else:
                latest_mapping.metadata.update_thresholds(
                    entity_mapping.metadata.auto_accept_threshold, entity_mapping.metadata.review_threshold
                )
                for decision in entity_mapping.links:
                    if latest_mapping.parent_of(decision.local_key_value) is not None:
                        continue
                    saved = latest_mapping.get(decision.local_key_value)
                    if saved is None or saved.status == core.DecisionStatus.PROPOSED:
                        latest_mapping.add(decision)

            # Rows decided before or during the search keep their cached candidates and report those.
            cache = self.catalog_manager.candidate_cache(project_name)
            cached = cache.read(entity_name, target_field)
            for entry in latest_mapping.links:
                if entry.status != core.DecisionStatus.PROPOSED:
                    key = entry.local_key_value
                    candidate_map[key] = [ReconciliationMapper.candidate_to_dto(candidate) for candidate in cached.get(key, [])]
                    searched.pop(key, None)
            # Rows grouped during the search are children now; they are neither updated nor counted.
            for key in [key for key in candidate_map if latest_mapping.parent_of(key) is not None]:
                del candidate_map[key]
                searched.pop(key, None)
            for key in [key for key in searched if latest_mapping.parent_of(key) is not None]:
                searched.pop(key)
            cache.replace_results(entity_name, target_field, searched)

            proposed_keys = {
                key for key in candidate_map if (entry := latest_mapping.get(key)) is None or entry.status == core.DecisionStatus.PROPOSED
            }
            proposed = len(proposed_keys)
            unmatched = sum(not candidate_map[key] for key in proposed_keys)
            self.catalog_manager.save_catalog(project_name, latest_catalog)

        logger.info(f"Candidate search complete: {proposed} proposed, {unmatched} without candidates, {len(errors)} row errors")

        # Complete operation
        if operation_id:
            operation_manager.update_progress(operation_id, current=len(source_data.rows), message="Candidate search complete")
            operation_manager.complete_operation(
                operation_id, f"Complete: {proposed} proposed, {len(errors)} row errors of {len(source_data.rows)} rows"
            )

        return AutoReconcileResult(
            proposed=proposed,
            unmatched=unmatched,
            total=len(source_data.rows),
            candidates=candidate_map,
            errors=errors,
        )

    async def _source_value_for_key(
        self, project_name: str, entity_name: str, target_field: str, resolution_set: core.EntityResolutionSet, local_key_value: str
    ) -> Any:
        """Returns the target field value of the current source row with this business key.

        Reads the same warm or cached rows as the preview, so saving many rows one by one
        does not reload the source each time. Raises BadRequestError when the key is absent
        or repeated, or when its row has a search-source error.
        """
        source_data = await self.get_resolved_source_data(project_name, entity_name, resolution_set)
        row_keys, _ = self.query_builder.index_rows(source_data.rows, source_data.local_key)
        index = next((index for index, key in row_keys.items() if key == local_key_value), None)
        if index is None:
            raise BadRequestError(f"Business key {local_key_value!r} does not identify exactly one current source row")
        row_errors = [error.message for error in source_data.errors if error.row_index == index]
        if row_errors:
            raise BadRequestError(f"The source row for business key {local_key_value!r} cannot be reviewed: {'; '.join(row_errors)}")
        return source_data.rows[index].get(target_field)

    async def _normalized_target_row_for_key(
        self,
        project_name: str,
        entity_name: str,
        resolution_set: core.EntityResolutionSet,
        local_key_value: str,
    ) -> dict[str, Any]:
        """Return the unmerged normalized target row for one business key."""
        source_data = await self.get_resolved_source_data(project_name, entity_name, resolution_set, fresh=True)
        row_keys, key_errors = self.query_builder.index_rows(source_data.target_rows, source_data.local_key)
        matches = [index for index, key in row_keys.items() if key == local_key_value]
        matching_errors = [error for error in key_errors if error.local_key_value == local_key_value]
        if len(matches) != 1 or matching_errors:
            raise BadRequestError(f"Business key {local_key_value!r} does not identify exactly one current target row")
        return source_data.target_rows[matches[0]]

    @staticmethod
    def _group_write_error(resolution_set: core.EntityResolutionSet, local_key_value: str, status: core.DecisionStatus) -> str | None:
        """Returns why a decision would break a group, or None when it can be saved."""
        parent_key = resolution_set.parent_of(local_key_value)
        if parent_key is not None:
            return f"Business key {local_key_value!r} is grouped under {parent_key!r}; ungroup this row first."
        if status == core.DecisionStatus.REJECTED and local_key_value in resolution_set.groups:
            return f"Business key {local_key_value!r} has grouped rows; ungroup them before rejecting it."
        return None

    @staticmethod
    def _validate_curated_values(
        entity_name: str,
        target_model: TargetModel,
        target_row: dict[str, Any],
        curated_values: dict[str, Any],
        local_key_value: str,
    ) -> None:
        """Reject curated values that do not match the target-model rules."""
        entity_spec = target_model.entities.get(entity_name)
        if entity_spec is None:
            raise BadRequestError(f"Target model has no entity '{entity_name}' for curated reconciliation values")
        issues = validate_curated_row(entity_name, entity_spec, target_model, target_row, curated_values)
        if issues:
            raise ValidationError(
                f"Curated values for business key {local_key_value!r} are invalid; no decision was saved.",
                issues=[
                    ReconciliationIssue(
                        local_key_value=local_key_value,
                        field=issue.field,
                        code=issue.code,
                        message=issue.message,
                    ).model_dump()
                    for issue in issues
                ],
            )

    async def update_mapping(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        local_key_value: str,
        status: core.DecisionStatus,
        target_id: int | None,
        notes: str | None = None,
        candidate_id: str | None = None,
        curated_values: dict[str, Any] | None = None,
        expected_curated_values: dict[str, Any] | None = None,
    ) -> core.EntityResolutionCatalog:
        """Saves an explicit operator decision for a business key.

        The key needs a catalog entry or exactly one current source row. Source rows are read
        before the project lock is taken when the decision needs a current row.
        """
        missing_spec = f"Entity mapping for entity '{entity_name}' and target field '{target_field}' not found"
        loaded: core.EntityResolutionSet | None = (await self.catalog_manager.load_catalog_async(project_name)).get(
            entity_name, target_field
        )
        if loaded is None:
            raise NotFoundError(missing_spec)
        had_entry = loaded.get(local_key_value) is not None
        resolved_value: Any = None
        if not had_entry:
            resolved_value = await self._source_value_for_key(project_name, entity_name, target_field, loaded, local_key_value)

        if status != core.DecisionStatus.LOCAL_ONLY and curated_values:
            raise ValidationError("Only New decisions may include curated values")

        target_model: TargetModel | None = None
        target_row: dict[str, Any] | None = None
        if status == core.DecisionStatus.LOCAL_ONLY and curated_values:
            target_model = self._resolve_curation_target_model(project_name)
            if target_model is None:
                raise BadRequestError("Curated values require a configured target model")
            target_row = await self._normalized_target_row_for_key(project_name, entity_name, loaded, local_key_value)
            self._validate_curated_values(entity_name, target_model, target_row, curated_values, local_key_value)

        with self.project_service._get_lock(project_name):
            recon_config: core.EntityResolutionCatalog = self.catalog_manager.load_catalog(project_name)
            entity_mapping: core.EntityResolutionSet | None = recon_config.get(entity_name, target_field)
            if entity_mapping is None:
                raise NotFoundError(missing_spec)
            group_error = self._group_write_error(entity_mapping, local_key_value, status)
            if group_error is not None:
                raise ValidationError(group_error)
            previous = entity_mapping.get(local_key_value)
            if previous is None and had_entry:
                raise BadRequestError(f"The decision for business key {local_key_value!r} was removed during this save; try again")

            previous_curated_values = _normalized_curated_map(previous.curated_values if previous else None)
            expected_values = _normalized_curated_map(expected_curated_values)
            next_curated_values = (
                _normalized_curated_map(curated_values)
                if curated_values is not None
                else previous_curated_values if status == core.DecisionStatus.LOCAL_ONLY else None
            )
            changes_curated_values = next_curated_values != previous_curated_values
            discards_curated_values = previous_curated_values is not None and (
                status != core.DecisionStatus.LOCAL_ONLY or changes_curated_values
            )
            if expected_curated_values is not None and expected_values != previous_curated_values:
                raise ResourceConflictError("Saved New values changed. Reload the decision before saving.")
            if discards_curated_values and expected_values != previous_curated_values:
                raise ResourceConflictError("Confirm the displayed New values before replacing or clearing this decision.")

            if status == core.DecisionStatus.ACCEPTED:
                if target_id is None or candidate_id is None or not candidate_id.strip():
                    raise ValidationError("Accepting a candidate requires its URI and numeric target ID")
                reference_error = accepted_reference_error(candidate_id, target_id, entity_mapping.metadata.remote.service_type)
                if reference_error is not None:
                    raise ValidationError(reference_error)
            elif candidate_id is not None:
                raise ValidationError("Only accepted decisions may include a candidate URI")

            confidence = None
            if status == core.DecisionStatus.ACCEPTED and candidate_id is not None:
                cached = self.catalog_manager.candidate_cache(project_name).read(entity_name, target_field)
                confidence = _accepted_confidence(candidate_id, cached.get(local_key_value, []), previous)
            last_modified = datetime.now(timezone.utc).isoformat()
            decision = core.ResolvedEntityPair(
                local_key_value=local_key_value,
                source_value=previous.source_value if previous else resolved_value,
                status=status,
                target_id=target_id,
                candidate_id=candidate_id,
                confidence=confidence,
                notes=notes if notes is not None or previous is None else previous.notes,
                created_by="user",
                created_at=previous.created_at if previous else last_modified,
                last_modified=last_modified,
                curated_values=next_curated_values,
            )
            entity_mapping.add(decision)
            self.catalog_manager.save_catalog(project_name, recon_config)
            return recon_config

    @staticmethod
    def _group_draft_error(draft: DecisionDraft) -> str | None:
        """Returns why a grouped or ungrouped draft is malformed, or None when it is well formed."""
        if not draft.parent_key or not draft.parent_key.strip():
            return f"A {draft.status} draft requires the parent business key."
        if draft.target_id is not None or draft.candidate_id is not None or draft.notes is not None or draft.curated_values is not None:
            return f"A {draft.status} draft must not include a target, candidate, notes or curated values."
        return None

    @staticmethod
    def _unusable_row(
        local_key_value: str, key_to_index: dict[str, int], repeated_keys: set[str], row_errors_by_index: dict[int, list[str]]
    ) -> tuple[str, str] | None:
        """Returns an issue code and message when a key lacks exactly one current source row without errors."""
        if local_key_value in repeated_keys:
            return "duplicate_source_key", "The business key identifies more than one current source row."
        row_index = key_to_index.get(local_key_value)
        if row_index is None:
            return "row_not_found", "The business key is not present in the resolved source rows."
        if row_index in row_errors_by_index:
            return "source_row_error", "; ".join(row_errors_by_index[row_index])
        return None

    @staticmethod
    def _confirmation_issue(
        draft: DecisionDraft, row_index: int, previous_values: dict[str, Any] | None, discards_values: bool
    ) -> ReconciliationIssue | None:
        """Returns an issue when saved curated values changed, or would be discarded without confirmation."""
        expected_values = _normalized_curated_map(draft.expected_curated_values)
        if expected_values != previous_values and draft.expected_curated_values is not None:
            code, message = "stale_confirmation", "Saved New values changed. Reload the decision before saving."
        elif discards_values and expected_values != previous_values:
            code, message = "confirmation_required", "Confirm the displayed New values before replacing or clearing this decision."
        else:
            return None
        return ReconciliationIssue(
            row_index=row_index, local_key_value=draft.local_key_value, field="expected_curated_values", code=code, message=message
        )

    async def save_decision_batch(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        drafts: list[DecisionDraft],
    ) -> DecisionBatchResult:
        """Saves decisions and group changes in one catalog write.

        Source rows are resolved once, before the project lock is taken. Only the submitted
        keys, the parents of grouped keys and the members of groups that gain a child are
        checked against them: a submitted row that is changed, missing, repeated or has a
        source error rejects the whole batch without touching the catalog. Ungrouping needs
        no current source row. Problems in other rows are ignored.
        """
        catalog = await self.catalog_manager.load_catalog_async(project_name)
        resolution_set = catalog.get(entity_name, target_field)
        if resolution_set is None:
            raise ResourceNotFoundError(
                f"No reconciliation registry for entity '{entity_name}' target '{target_field}'",
                resource_type="entity_mapping",
                resource_id=f"{entity_name}.{target_field}",
            )

        needs_curation_validation = any(draft.status == "local-only" and draft.curated_values for draft in drafts)
        needs_grouping = any(draft.status == "grouped" for draft in drafts)
        target_model = self._resolve_curation_target_model(project_name) if needs_curation_validation or needs_grouping else None
        if needs_curation_validation and target_model is None:
            raise BadRequestError("Curated values require a configured target model")
        group_columns: list[str] = []
        if needs_grouping:
            reason = self._grouping_unavailable_reason(entity_name, target_model)
            if reason is not None:
                raise ValidationError(
                    "The decision batch was rejected; no catalog change was saved.",
                    issues=[ReconciliationIssue(code="grouping_unavailable", message=reason).model_dump()],
                )
            assert target_model is not None
            group_columns = grouping_foreign_key_columns(target_model.entities[entity_name], target_model)

        # Steps 1-2: resolve current source rows once, before the project lock.
        try:
            source_data = await self.get_resolved_source_data(project_name, entity_name, resolution_set, fresh=True)
        except ValidationError as exc:
            raise ValidationError(
                "The source rows could not be resolved; no decisions were saved.",
                issues=[
                    ReconciliationIssue(code="source_resolution_failed", message=str(exc.message)).model_dump(),
                ],
            ) from exc
        row_keys, key_errors = self.query_builder.index_rows(source_data.rows, source_data.local_key)
        repeated_keys = {error.local_key_value for error in key_errors if error.local_key_value is not None}
        row_errors_by_index: dict[int, list[str]] = {}
        for error in source_data.errors:
            row_errors_by_index.setdefault(error.row_index, []).append(error.message)

        key_to_index = {key: index for index, key in row_keys.items()}
        service_type = resolution_set.metadata.remote.service_type
        issues: list[ReconciliationIssue] = []
        valid: list[tuple[DecisionDraft, int]] = []
        ungroups: list[DecisionDraft] = []

        # Step 3: reject malformed, repeated, or absent drafts.
        if not drafts:
            issues.append(ReconciliationIssue(code="invalid_draft", message="At least one decision draft is required."))
        seen_keys: set[str] = set()
        for draft in drafts:
            if not draft.local_key_value or not draft.local_key_value.strip():
                issues.append(ReconciliationIssue(code="invalid_draft", message="Each draft requires an encoded business key."))
                continue
            if draft.local_key_value in seen_keys:
                issues.append(
                    ReconciliationIssue(
                        local_key_value=draft.local_key_value,
                        code="duplicate_draft",
                        message="The batch contains more than one draft for this business key.",
                    )
                )
                continue
            seen_keys.add(draft.local_key_value)
            if draft.status in {"grouped", "ungrouped"}:
                error = self._group_draft_error(draft)
                if error is not None:
                    issues.append(ReconciliationIssue(local_key_value=draft.local_key_value, code="invalid_draft", message=error))
                    continue
            elif draft.parent_key is not None:
                issues.append(
                    ReconciliationIssue(
                        local_key_value=draft.local_key_value,
                        field="parent_key",
                        code="invalid_draft",
                        message="Only grouped and ungrouped drafts may name a parent key.",
                    )
                )
                continue
            # A child or parent that left the source rows must still be removable from its group.
            if draft.status == "ungrouped":
                ungroups.append(draft)
                continue
            if draft.local_key_value in repeated_keys:
                issues.append(
                    ReconciliationIssue(
                        local_key_value=draft.local_key_value,
                        code="duplicate_source_key",
                        message="The business key identifies more than one current source row.",
                    )
                )
                continue
            row_index = key_to_index.get(draft.local_key_value)
            if row_index is None:
                issues.append(
                    ReconciliationIssue(
                        local_key_value=draft.local_key_value,
                        code="row_not_found",
                        message="The business key is not present in the resolved source rows.",
                    )
                )
                continue
            if row_index in row_errors_by_index:
                issues.append(
                    ReconciliationIssue(
                        row_index=row_index,
                        local_key_value=draft.local_key_value,
                        code="source_row_error",
                        message="; ".join(row_errors_by_index[row_index]),
                    )
                )
                continue
            valid.append((draft, row_index))

        # The parent of a grouped row needs exactly one current source row without errors.
        parent_keys = dict.fromkeys(draft.parent_key for draft, _ in valid if draft.status == "grouped" and draft.parent_key)
        for parent_key in parent_keys:
            if parent_key in seen_keys and any(draft.local_key_value == parent_key for draft, _ in valid):
                continue
            problem = self._unusable_row(parent_key, key_to_index, repeated_keys, row_errors_by_index)
            if problem is not None:
                code, message = problem
                issues.append(ReconciliationIssue(local_key_value=parent_key, code=code, message=f"Group parent {parent_key!r}: {message}"))

        # Step 4: compare every displayed column with the resolved row.
        for draft, row_index in valid:
            resolved_row = source_data.rows[row_index]
            for column, displayed in draft.displayed_values.items():
                if column not in resolved_row:
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index,
                            local_key_value=draft.local_key_value,
                            field=column,
                            code="row_changed",
                            message=f"Column '{column}' is not present in the current source row.",
                        )
                    )
                    continue
                if _canonical_value(displayed) != _canonical_value(resolved_row[column]):
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index,
                            local_key_value=draft.local_key_value,
                            field=column,
                            code="row_changed",
                            message=f"Column '{column}' changed since it was displayed.",
                        )
                    )

        # Step 5: validate the accepted references introduced by this batch.
        for draft, row_index in valid:
            if draft.status == "grouped":
                continue
            if draft.status == "accepted":
                if draft.curated_values:
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index,
                            local_key_value=draft.local_key_value,
                            field="curated_values",
                            code="invalid_draft",
                            message="Only New decisions may include curated values.",
                        )
                    )
                error = accepted_reference_error(draft.candidate_id, draft.target_id, service_type)
                if error is not None:
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index,
                            local_key_value=draft.local_key_value,
                            field="candidate_id",
                            code="invalid_reference",
                            message=error,
                        )
                    )
            else:
                label = "rejected" if draft.status == "rejected" else "local-only"
                if draft.target_id is not None or draft.candidate_id is not None:
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index,
                            local_key_value=draft.local_key_value,
                            field="candidate_id" if draft.candidate_id is not None else "target_id",
                            code="invalid_draft",
                            message=f"A {label} decision must not include a target ID or candidate URI.",
                        )
                    )
                if draft.status == "rejected":
                    if draft.curated_values:
                        issues.append(
                            ReconciliationIssue(
                                row_index=row_index,
                                local_key_value=draft.local_key_value,
                                field="curated_values",
                                code="invalid_draft",
                                message="Only New decisions may include curated values.",
                            )
                        )
                elif draft.curated_values:
                    target_spec = target_model.entities.get(entity_name) if target_model is not None else None
                    if target_model is None or target_spec is None:
                        issues.append(
                            ReconciliationIssue(
                                row_index=row_index,
                                local_key_value=draft.local_key_value,
                                field="curated_values",
                                code="target_model_unavailable",
                                message="Curated values require a matching target-model entity.",
                            )
                        )
                    else:
                        for issue in validate_curated_row(
                            entity_name,
                            target_spec,
                            target_model,
                            source_data.target_rows[row_index],
                            draft.curated_values,
                        ):
                            issues.append(
                                ReconciliationIssue(
                                    row_index=row_index,
                                    local_key_value=draft.local_key_value,
                                    field=issue.field,
                                    code=issue.code,
                                    message=issue.message,
                                )
                            )

        if issues:
            raise ValidationError(
                "The decision batch was rejected; no catalog change was saved.",
                issues=[issue.model_dump() for issue in issues],
            )

        # Steps 6-8: apply every decision to the catalog loaded under the project lock.
        with self.project_service._get_lock(project_name):
            latest_catalog = self.catalog_manager.load_catalog(project_name)
            latest_set = latest_catalog.get(entity_name, target_field)
            if latest_set is None:
                raise ResourceNotFoundError(
                    f"No reconciliation registry for entity '{entity_name}' target '{target_field}'",
                    resource_type="entity_mapping",
                    resource_id=f"{entity_name}.{target_field}",
                )

            # Ungroup first, so the rest of the batch is checked against the groups that remain.
            for draft in ungroups:
                assert draft.parent_key is not None
                try:
                    latest_set.ungroup(draft.parent_key, draft.local_key_value)
                except ValueError as exc:
                    issues.append(ReconciliationIssue(local_key_value=draft.local_key_value, code="not_grouped", message=str(exc)))

            decision_drafts = [(draft, row_index) for draft, row_index in valid if draft.status != "grouped"]
            group_drafts = [(draft, row_index) for draft, row_index in valid if draft.status == "grouped"]
            curation_updates: dict[str, dict[str, Any] | None] = {}
            blocked_keys: set[str] = set()
            for draft, row_index in decision_drafts:
                group_error = self._group_write_error(latest_set, draft.local_key_value, core.DecisionStatus(draft.status))
                if group_error is not None:
                    blocked_keys.add(draft.local_key_value)
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index, local_key_value=draft.local_key_value, code="group_conflict", message=group_error
                        )
                    )
                previous = latest_set.get(draft.local_key_value)
                previous_values = _normalized_curated_map(previous.curated_values if previous else None)
                has_curated_update = "curated_values" in draft.model_fields_set and draft.curated_values is not None
                if draft.status == "accepted":
                    next_values = None
                elif has_curated_update:
                    next_values = _normalized_curated_map(draft.curated_values)
                else:
                    next_values = previous_values
                discards_values = previous_values is not None and (draft.status != "local-only" or next_values != previous_values)
                confirmation_issue = self._confirmation_issue(draft, row_index, previous_values, discards_values)
                if confirmation_issue is not None:
                    issues.append(confirmation_issue)
                curation_updates[draft.local_key_value] = next_values

            owner = LinkOwner(entity_name=entity_name, target_field=target_field)
            if any(draft.status == "local-only" for draft, _ in decision_drafts):
                sidecar_entity = self.mapping_service.get_entity_mapping(project_name, entity_name)
                for draft, row_index in decision_drafts:
                    if draft.status != "local-only":
                        continue
                    existing_link = sidecar_entity.links.get(draft.local_key_value)
                    if existing_link is not None and (
                        existing_link.source != LinkSource.RECONCILIATION or existing_link.owner is None or existing_link.owner != owner
                    ):
                        issues.append(
                            ReconciliationIssue(
                                row_index=row_index,
                                local_key_value=draft.local_key_value,
                                code="protected_link",
                                message="A manual or other-owner mapping link already claims this business key.",
                            )
                        )

            last_modified = datetime.now(timezone.utc).isoformat()
            cached = self.catalog_manager.candidate_cache(project_name).read(entity_name, target_field)
            stored: dict[str, SavedDecision] = {}
            for draft, row_index in decision_drafts:
                if draft.local_key_value in blocked_keys:
                    continue
                previous = latest_set.get(draft.local_key_value)
                source_value = source_data.rows[row_index].get(target_field)
                status = core.DecisionStatus(draft.status)
                confidence = None
                if status == core.DecisionStatus.ACCEPTED and draft.candidate_id is not None:
                    confidence = _accepted_confidence(draft.candidate_id, cached.get(draft.local_key_value, []), previous)
                decision = core.ResolvedEntityPair(
                    local_key_value=draft.local_key_value,
                    source_value=source_value,
                    status=status,
                    target_id=draft.target_id,
                    candidate_id=draft.candidate_id,
                    confidence=confidence,
                    notes=draft.notes if draft.notes is not None else (previous.notes if previous else None),
                    created_at=previous.created_at if previous else last_modified,
                    created_by=previous.created_by if previous else "user",
                    last_modified=last_modified,
                    curated_values=None if status == core.DecisionStatus.REJECTED else curation_updates[draft.local_key_value],
                )
                latest_set.add(decision)
                stored[draft.local_key_value] = SavedDecision(
                    local_key_value=draft.local_key_value,
                    status=draft.status,
                    target_id=draft.target_id,
                    candidate_id=draft.candidate_id,
                    notes=decision.notes,
                    last_modified=last_modified,
                    curated_values=decision.curated_values,
                )

            # Group after the decisions, so a parent rejected by this batch is refused.
            changed_parents: dict[str, None] = {}
            for draft, row_index in group_drafts:
                assert draft.parent_key is not None
                previous = latest_set.get(draft.local_key_value)
                previous_values = _normalized_curated_map(previous.curated_values if previous else None)
                confirmation_issue = self._confirmation_issue(draft, row_index, previous_values, previous_values is not None)
                if confirmation_issue is not None:
                    issues.append(confirmation_issue)
                try:
                    removed = latest_set.group(draft.parent_key, draft.local_key_value)
                except ValueError as exc:
                    issues.append(
                        ReconciliationIssue(
                            row_index=row_index, local_key_value=draft.local_key_value, code="group_conflict", message=str(exc)
                        )
                    )
                    continue
                changed_parents[draft.parent_key] = None
                notes = removed.notes if removed is not None and (removed.notes or "").strip() else None
                stored[draft.local_key_value] = SavedDecision(
                    local_key_value=draft.local_key_value,
                    status=draft.status,
                    parent_key=draft.parent_key,
                    dropped_notes=notes,
                    last_modified=last_modified,
                )
            for draft in ungroups:
                stored[draft.local_key_value] = SavedDecision(
                    local_key_value=draft.local_key_value, status=draft.status, parent_key=draft.parent_key, last_modified=last_modified
                )

            for parent_key in changed_parents:
                member_keys = [parent_key, *latest_set.groups.get(parent_key, [])]
                members: dict[str, dict[str, Any]] = {}
                for key in member_keys:
                    problem = self._unusable_row(key, key_to_index, repeated_keys, row_errors_by_index)
                    if problem is not None:
                        issues.append(
                            ReconciliationIssue(
                                local_key_value=key,
                                code="group_member_unavailable",
                                message=f"Member {key!r} of the group under {parent_key!r} cannot be compared: {problem[1]}",
                            )
                        )
                        continue
                    members[key] = source_data.target_rows[key_to_index[key]]
                for column in foreign_key_differences(members, group_columns):
                    keys = ", ".join(repr(key) for key in members)
                    issues.append(
                        ReconciliationIssue(
                            local_key_value=parent_key,
                            field=column,
                            code="foreign_key_mismatch",
                            message=f"Rows in a group must have the same value in column '{column}'. Business keys: {keys}.",
                        )
                    )

            if issues:
                raise ValidationError(
                    "The decision batch was rejected; no catalog or sidecar change was saved.",
                    issues=[issue.model_dump() for issue in issues],
                )

            saved = [stored[draft.local_key_value] for draft in drafts]

            # save_catalog writes through a temporary file and os.replace, so a failed
            # write leaves the previous catalog intact and every draft unsaved.
            self.catalog_manager.save_catalog(project_name, latest_catalog)

            specification_counts = {"accepted": 0, "local_only": 0, "proposed": 0, "rejected": 0}
            for link in latest_set.links:
                if link.status == core.DecisionStatus.ACCEPTED:
                    specification_counts["accepted"] += 1
                elif link.status == core.DecisionStatus.LOCAL_ONLY:
                    specification_counts["local_only"] += 1
                elif link.status == core.DecisionStatus.PROPOSED:
                    specification_counts["proposed"] += 1
                elif link.status == core.DecisionStatus.REJECTED:
                    specification_counts["rejected"] += 1
            specification_total = len(latest_set.links)
            specification_grouped = sum(len(children) for children in latest_set.groups.values())

        logger.info(f"Saved {len(saved)} reconciliation decision(s) for {entity_name}.{target_field}")
        batch_counts = Counter(item.status for item in saved)
        return DecisionBatchResult(
            saved=saved,
            counts=DecisionBatchCounts(
                saved=len(saved),
                accepted=batch_counts["accepted"],
                local_only=batch_counts["local-only"],
                rejected=batch_counts["rejected"],
                grouped=batch_counts["grouped"],
                ungrouped=batch_counts["ungrouped"],
                specification=SpecificationDecisionCounts(total=specification_total, grouped=specification_grouped, **specification_counts),
            ),
        )

    def delete_decision(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        local_key_value: str,
        expected_curated_values: dict[str, Any] | None = None,
    ) -> core.EntityResolutionCatalog:
        """Delete a decision by encoded business key."""
        with self.project_service._get_lock(project_name):
            catalog = self.catalog_manager.load_catalog(project_name)
            resolution_set = catalog.get(entity_name, target_field)
            if resolution_set is None:
                raise NotFoundError(f"No reconciliation spec for {entity_name}.{target_field}")
            decision = resolution_set.get(local_key_value)
            if decision is None:
                raise NotFoundError(f"No reconciliation decision for business key {local_key_value!r}")
            if local_key_value in resolution_set.groups:
                raise ResourceConflictError(f"Business key {local_key_value!r} has grouped rows; ungroup them before deleting its decision")
            current_values = _normalized_curated_map(decision.curated_values)
            expected_values = _normalized_curated_map(expected_curated_values)
            if current_values is not None and expected_values != current_values:
                message = (
                    "Saved New values changed. Reload the decision before deleting it."
                    if expected_curated_values is not None
                    else "Confirm the displayed New values before deleting this decision."
                )
                raise ResourceConflictError(message)
            if not resolution_set.remove(local_key_value):
                raise NotFoundError(f"No reconciliation decision for business key {local_key_value!r}")
            self.catalog_manager.save_catalog(project_name, catalog)
            return catalog

    async def mark_as_unmatched(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        local_key_value: str,
        notes: str | None = None,
    ) -> core.EntityResolutionCatalog:
        """Marks a keyed row as local-only."""
        return await self.update_mapping(
            project_name, entity_name, target_field, local_key_value, core.DecisionStatus.LOCAL_ONLY, None, notes
        )

    async def _selection_service_type(self, project_name: str, entity_name: str, target_field: str) -> str:
        """Return the fixed record type of the stored specification for selection calls."""
        catalog = await self.catalog_manager.load_catalog_async(project_name)
        resolution_set = catalog.get(entity_name, target_field)
        if resolution_set is None:
            raise ResourceNotFoundError(
                f"No reconciliation registry for entity '{entity_name}' target '{target_field}'",
                resource_type="entity_mapping",
                resource_id=f"{entity_name}.{target_field}",
            )
        service_type = resolution_set.metadata.remote.service_type
        if not service_type or not service_type.strip():
            raise ValidationError(
                f"Entity '{entity_name}' has no remote service type configured, so record selection is unavailable.",
                error_code="RECORD_SELECTION_UNSUPPORTED",
            )
        return service_type.strip().lower()

    @staticmethod
    def _raise_selection_failure(exc: RecordSelectionServiceError) -> NoReturn:
        """Translate an Authority Service selection failure into a domain exception."""
        if isinstance(exc, RecordSelectionUnsupportedError):
            raise ValidationError(str(exc), error_code="RECORD_SELECTION_UNSUPPORTED") from exc
        if isinstance(exc, RecordSelectionInvalidRequestError):
            raise ValidationError(str(exc), error_code="RECORD_SELECTION_INVALID_INPUT") from exc
        if isinstance(exc, RecordSelectionTooLargeError):
            raise ResourceConflictError(
                str(exc) or "The complete record list is too large to browse.",
                error_code="RECORD_SELECTION_TOO_LARGE",
            ) from exc
        if isinstance(exc, RecordSelectionUnavailableError):
            raise ReconciliationManifestError(
                f"The reconciliation service cannot be reached, so record selection was not completed: {exc}",
                error_code="RECORD_SELECTION_UNAVAILABLE",
            ) from exc
        raise DependencyError(
            f"The reconciliation service returned an invalid record-selection response: {exc}",
            error_code="RECORD_SELECTION_INVALID_RESPONSE",
        ) from exc

    async def get_selection_capabilities(
        self, project_name: str, entity_name: str, target_field: str, *, fresh: bool = True
    ) -> RecordSelectionCapabilities:
        """Return the versioned selection capabilities advertised for the specification's type."""
        service_type = await self._selection_service_type(project_name, entity_name, target_field)
        return await self._selection_capabilities(service_type, fresh=fresh)

    async def _selection_capabilities(self, service_type: str, *, fresh: bool) -> RecordSelectionCapabilities:
        """Return the advertised capabilities for a record type.

        When `fresh` is false, the client answers from its short-lived cache if it can.
        """
        try:
            version, descriptors = await self.reconciliation_client.get_record_selection_capabilities(fresh=fresh)
        except RecordSelectionServiceError as exc:
            self._raise_selection_failure(exc)

        for descriptor in descriptors:
            if descriptor.type == service_type:
                return RecordSelectionCapabilities(version=version, type=descriptor)

        raise ValidationError(
            f"Record selection is not available for remote type '{service_type}'.",
            error_code="RECORD_SELECTION_UNSUPPORTED",
        )

    @staticmethod
    def _selection_record(record: ReconciliationRecord, service_type: str) -> ReconciliationRecord:
        """Validate that a service-supplied record belongs to the fixed type and ID space."""
        if record.type != service_type:
            raise DependencyError(
                f"The reconciliation service returned a '{record.type}' record for type '{service_type}'.",
                error_code="RECORD_SELECTION_INVALID_RESPONSE",
            )
        if record.target_id is None:
            raise DependencyError(
                "The reconciliation service returned a record without a numeric target ID.",
                error_code="RECORD_SELECTION_INVALID_RESPONSE",
            )
        if parse_record_uri(record.id, service_type) != record.target_id:
            raise DependencyError(
                f"The reconciliation service returned a record URI that does not match "
                f"type '{service_type}' and target ID {record.target_id}.",
                error_code="RECORD_SELECTION_INVALID_RESPONSE",
            )
        return record

    @staticmethod
    def _exact_identifier(text: str) -> int | None:
        """Return the target ID of an ``id:`` query, or ``None`` when the text is not one.

        Text that starts with ``id:`` is always treated as an exact-identifier query,
        so malformed values are rejected instead of falling back to ranked search.
        """
        match = _EXACT_IDENTIFIER_PATTERN.match(text)
        if match is None:
            return None
        digits = match.group(1).strip()
        if not digits.isascii() or not digits.isdecimal():
            raise ValidationError(
                "Enter 'id:' followed by a whole-number target ID, for example 'id: 42'.",
                error_code="RECORD_SELECTION_INVALID_INPUT",
            )
        identifier = int(digits)
        if identifier < 0 or identifier > POSTGRES_INTEGER_MAX:
            raise ValidationError(
                "The target ID after 'id:' must be a non-negative whole number within the supported integer range.",
                error_code="RECORD_SELECTION_INVALID_INPUT",
            )
        return identifier

    async def search_selection(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        request: RecordSelectionSearchRequest,
    ) -> RecordSelectionSearchResult:
        """Run a bounded ranked search, or an exact type-scoped lookup for ``id:`` text.

        Capabilities may come from the client's short-lived cache, so that searching while
        typing does not ask the service to describe itself before every search.
        """
        service_type = await self._selection_service_type(project_name, entity_name, target_field)
        capabilities = await self._selection_capabilities(service_type, fresh=False)

        text = request.query.strip()
        if not text:
            raise ValidationError(
                "Enter search text or 'id: <target ID>' before searching.",
                error_code="RECORD_SELECTION_INVALID_INPUT",
            )

        identifier = self._exact_identifier(text)
        if identifier is not None:
            if not capabilities.type.identifier_search_supported:
                raise ValidationError(
                    f"Exact identifier lookup is not enabled for remote type '{service_type}'.",
                    error_code="RECORD_SELECTION_UNSUPPORTED",
                )
            try:
                record = await self.reconciliation_client.get_record_details(service_type, identifier)
            except RecordSelectionServiceError as exc:
                if isinstance(exc, RecordSelectionNotFoundError):
                    logger.info(f"Record selection found no {service_type} record for target ID {identifier}")
                    return RecordSelectionSearchResult(mode="exact", items=[])
                self._raise_selection_failure(exc)
            return RecordSelectionSearchResult(mode="exact", items=[self._selection_record(record, service_type)])

        if not capabilities.type.search_supported:
            raise ValidationError(
                f"Interactive search is not enabled for remote type '{service_type}'.",
                error_code="RECORD_SELECTION_UNSUPPORTED",
            )

        cap = capabilities.type.interactive_search_max_results
        if cap is None:
            raise ValidationError(
                f"Remote type '{service_type}' does not advertise an interactive search limit.",
                error_code="RECORD_SELECTION_UNSUPPORTED",
            )
        if request.limit is not None and request.limit <= 0:
            raise ValidationError(
                "The requested search limit must be a positive whole number.",
                error_code="RECORD_SELECTION_INVALID_INPUT",
            )
        limit = min(request.limit or cap, cap)

        # Declared property IDs are ranking hints only; they never restrict results.
        if request.context:
            await self.ensure_reconciliation_eligibility(service_type, request.context)

        try:
            candidates = await self.reconciliation_client.search_records(service_type, text, limit, request.context or None)
        except RecordSelectionServiceError as exc:
            self._raise_selection_failure(exc)

        items: list[ReconciliationRecord] = []
        for candidate in candidates:
            target_id = parse_record_uri(candidate.id, service_type)
            if target_id is None:
                logger.warning(f"Dropping search candidate whose URI does not match '{service_type}': {candidate.id}")
                continue
            items.append(
                ReconciliationRecord(
                    id=candidate.id,
                    target_id=target_id,
                    type=service_type,
                    name=candidate.name,
                    description=candidate.description,
                    fields={},
                    score=candidate.score,
                )
            )
        return RecordSelectionSearchResult(mode="ranked", items=items)

    async def browse_selection(self, project_name: str, entity_name: str, target_field: str) -> RecordSelectionBrowseResult:
        """Return the complete record list for the specification's type, or a too-large error."""
        service_type = await self._selection_service_type(project_name, entity_name, target_field)
        capabilities = await self._selection_capabilities(service_type, fresh=True)
        if not capabilities.type.browse_supported:
            raise ValidationError(
                f"Browse is not enabled for remote type '{service_type}'.",
                error_code="RECORD_SELECTION_UNSUPPORTED",
            )

        try:
            records, completeness = await self.reconciliation_client.list_records(service_type)
        except RecordSelectionServiceError as exc:
            self._raise_selection_failure(exc)

        if completeness != "complete":
            raise DependencyError(
                "The reconciliation service returned a record list that it did not mark complete.",
                error_code="RECORD_SELECTION_INVALID_RESPONSE",
            )
        return RecordSelectionBrowseResult(
            items=[self._selection_record(record, service_type) for record in records],
            completeness="complete",
        )

    async def get_record_values(
        self, project_name: str, entity_name: str, target_field: str, target_id: int
    ) -> ReconciliationRecordDetails:
        """Return the values of one record of the specification's configured type."""
        service_type = await self._selection_service_type(project_name, entity_name, target_field)
        try:
            values = await self.reconciliation_client.get_record_values(service_type, target_id)
        except RecordSelectionNotFoundError as exc:
            raise ResourceNotFoundError(str(exc), resource_type="record", resource_id=str(target_id)) from exc
        except RecordSelectionServiceError as exc:
            self._raise_selection_failure(exc)
        return record_details_from_values(values, service_type, target_id)

    async def get_available_target_fields(self, project_name: str, entity_name: str) -> list[str]:
        """
        Returns the column names an entity produces, read from a one-row preview.

        The preview runs the entity's pipeline, which is slow when the preview cache is cold. The
        reconciliation tab asks for these fields each time it opens, to check the specifications, so
        the names are kept in `_entity_fields_cache` for the loaded project configuration (see
        `EntityFieldsCache`). Failed lookups are not stored.

        Args:
            project_name: Project name
            entity_name: Entity name

        Returns:
            List of column names from entity preview

        Raises:
            NotFoundError: If entity doesn't exist
        """
        # Lazy-load ShapeShiftService if needed
        if self.shapeshift_service is None:
            from backend.app.services.shapeshift_service import (  # pylint: disable=import-outside-toplevel
                get_shapeshift_service,
            )

            # Use shared singleton cache (not a new instance)
            self.shapeshift_service = get_shapeshift_service()

        try:
            # Returns the cached project object; a new object means the configuration changed.
            project: ShapeShiftProject = await self.shapeshift_service.project_cache.get_project(project_name)
            cached_fields: list[str] | None = _entity_fields_cache.get(project, entity_name)
            if cached_fields is not None:
                return cached_fields

            preview_result: PreviewResult = await self.shapeshift_service.preview_entity(project_name, entity_name, limit=1)
            fields: list[str] = self._preview_field_names(preview_result)
            _entity_fields_cache.set(project, entity_name, fields)
            return fields

        except Exception as e:
            logger.error(f"Failed to get fields for entity '{entity_name}': {e}")
            raise NotFoundError(f"Entity '{entity_name}' not found or failed to load") from e

    @staticmethod
    def _preview_field_names(preview_result: PreviewResult) -> list[str]:
        """Returns the column names of a preview, from its first row or else from its column list."""
        if isinstance(preview_result.rows, list) and preview_result.rows:
            return list(preview_result.rows[0].keys())

        fields: list[str] = []
        for col in preview_result.columns or []:
            column_name = getattr(col, "name", None)
            if not isinstance(column_name, str):
                column_name = getattr(col, "_mock_name", None)
            if isinstance(column_name, str):
                fields.append(column_name)
        return fields

    def get_mapping_count(self, project_name: str, entity_name: str, target_field: str) -> int:
        """
        Get the number of mappings for an entity mapping specification.

        Uses domain model method for querying.

        Args:
            project_name: Project name
            entity_name: Entity name
            target_field: Target field name

        Returns:
            Number of mappings

        Raises:
            NotFoundError: If mapping specification doesn't exist
        """
        recon_config: core.EntityResolutionCatalog = self.catalog_manager.load_catalog(project_name)

        # Use domain model method
        entity_mapping: core.EntityResolutionSet | None = recon_config.get(entity_name, target_field)
        if entity_mapping is None:
            raise NotFoundError(f"Specification for entity '{entity_name}' and target field '{target_field}' not found")

        return entity_mapping.count()
