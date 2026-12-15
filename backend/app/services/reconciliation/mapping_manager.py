"""Entity mapping registry management."""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path
from typing import Any

import yaml
from loguru import logger
from pydantic import ValidationError as PydanticValidationError

from backend.app.core.config import settings
from backend.app.exceptions import ResourceConflictError, ResourceNotFoundError, ValidationError
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.mappers.reconciliation_mapper import ReconciliationMapper
from backend.app.models import reconciliation as dto
from backend.app.models.project import Project
from backend.app.services import ProjectService
from backend.app.services.reconciliation.candidate_cache import CandidateCache
from backend.app.services.reconciliation.catalog_cache import CatalogCache
from src.model import ShapeShiftProject
from src.reconciliation import model as core

CATALOG_VERSION = "3.0"
CURATED_CATALOG_VERSION = "3.1"
GROUPED_CATALOG_VERSION = "3.2"
SUPPORTED_CATALOG_VERSIONS = frozenset({CATALOG_VERSION, CURATED_CATALOG_VERSION, GROUPED_CATALOG_VERSION})
# Versions whose files may hold curated values.
_CURATION_CATALOG_VERSIONS = frozenset({CURATED_CATALOG_VERSION, GROUPED_CATALOG_VERSION})


def has_catalog_curated_values(catalog: core.EntityResolutionCatalog | dict[str, Any]) -> bool:
    """Return whether a catalog contains any nonempty curated-value map."""
    if isinstance(catalog, dict):
        entities = catalog.get("entities")
        if not isinstance(entities, dict):
            return False
        for fields in entities.values():
            if not isinstance(fields, dict):
                continue
            for spec in fields.values():
                if not isinstance(spec, dict):
                    continue
                mapping = spec.get("mapping")
                if isinstance(mapping, list) and any(
                    isinstance(decision, dict) and bool(decision.get("curated_values")) for decision in mapping
                ):
                    return True
        return False

    return any(
        bool(decision.curated_values)
        for fields in catalog.entities.values()
        for resolution_set in fields.values()
        for decision in resolution_set.links
    )


def has_catalog_groups(catalog: core.EntityResolutionCatalog | dict[str, Any]) -> bool:
    """Return whether any specification in a catalog has groups."""
    if isinstance(catalog, dict):
        entities = catalog.get("entities")
        if not isinstance(entities, dict):
            return False
        return any(
            isinstance(spec, dict) and bool(spec.get("groups"))
            for fields in entities.values()
            if isinstance(fields, dict)
            for spec in fields.values()
        )

    return any(bool(resolution_set.groups) for fields in catalog.entities.values() for resolution_set in fields.values())


def validate_catalog_version(version: object, contains_curated_values: bool, contains_groups: bool) -> None:
    """Validate a catalog version against the fields declared in its payload."""
    if not isinstance(version, str) or version not in SUPPORTED_CATALOG_VERSIONS:
        supported = ", ".join(repr(item) for item in sorted(SUPPORTED_CATALOG_VERSIONS))
        raise ValueError(f"Unsupported reconciliation catalog version {version!r}; supported versions: {supported}")
    if contains_curated_values and version not in _CURATION_CATALOG_VERSIONS:
        raise ValueError(f"Reconciliation catalog version {version!r} cannot contain curated values; use {CURATED_CATALOG_VERSION!r}")
    if contains_groups and version != GROUPED_CATALOG_VERSION:
        raise ValueError(f"Reconciliation catalog version {version!r} cannot contain groups; use {GROUPED_CATALOG_VERSION!r}")


# The C loader parses several times faster; it is missing only when PyYAML was built without libyaml.
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # pylint: disable=invalid-name

# Module level, because a new manager is created for each request.
_catalog_cache = CatalogCache()


class EntityMappingManager:
    """
    Manager for entity resolution catalog and specification CRUD operations.

    Handles:
    - Loading and saving entity resolution catalog configuration files (YAML)
    - CRUD operations for entity resolution catalog specifications
    - Configuration file persistence and lifecycle management

    Query and introspection operations (like schema inspection) are handled by ReconciliationService.
    """

    CATALOG_FILENAME = "shapeshifter.reconciliation.yml"
    CANDIDATE_CACHE_DIR = Path(".cache") / "candidates"

    def __init__(self, project_service: ProjectService, config_dir: Path):
        """
        Initialize entity resolution catalog manager.

        Args:
            project_service: Project service instance
            config_dir: Directory containing project configuration files
        """
        self.project_service: ProjectService = project_service
        self.config_dir = Path(config_dir)

    def _get_default_catalog_filename(self, project_name: str) -> Path:
        """Get the default path to the reconciliation catalog YAML file.

        The catalog has the fixed name ``shapeshifter.reconciliation.yml``
        inside the project directory.
        """
        return self.config_dir / project_name / self.CATALOG_FILENAME

    def candidate_cache(self, project_name: str) -> CandidateCache:
        """Returns the candidate cache stored next to the project's reconciliation catalog."""
        return CandidateCache(self._get_default_catalog_filename(project_name).parent / self.CANDIDATE_CACHE_DIR)

    def load_catalog(self, project_name: str, filename: Path | None = None) -> core.EntityResolutionCatalog:
        """
        Load entity resolution catalog from YAML file.

        Maps from YAML → DTO → Domain at the persistence boundary.

        Args:
            project_name: Project name
            filename: Optional custom config file path

        Returns:
            Entity resolution catalog domain model
        """
        filename = filename or self._get_default_catalog_filename(project_name)

        if not filename.exists():
            logger.info(f"No reconciliation config found for '{project_name}', creating empty config")
            dto_catalog = dto.EntityResolutionCatalog(service_url=settings.reconciliation_service_url, entities={}, version=CATALOG_VERSION)
            return ReconciliationMapper.registry_to_domain(dto_catalog)

        return _catalog_cache.get(filename, filename.read_bytes(), lambda content: self._parse_catalog(project_name, filename, content))

    async def load_catalog_async(self, project_name: str) -> core.EntityResolutionCatalog:
        """
        Runs `load_catalog` in a worker thread, so the event loop keeps serving requests while a
        large catalog is parsed.

        Use this for reads in async code. Do not use it between loading and saving a catalog under
        the project lock: the added await would let another request change the catalog in between.
        """
        return await asyncio.to_thread(self.load_catalog, project_name)

    @staticmethod
    def _parse_catalog(project_name: str, filename: Path, content: bytes) -> core.EntityResolutionCatalog:
        """Parses and validates the YAML content of a catalog file and maps it to the domain model."""
        logger.debug(f"Parsing reconciliation config from {filename}")
        try:
            data = yaml.load(content.decode("utf-8"), Loader=_YAML_LOADER)
        except yaml.YAMLError as exc:
            raise ValidationError(f"Malformed reconciliation catalog for '{project_name}'") from exc

        if not isinstance(data, dict):
            raise ValidationError(f"Invalid reconciliation catalog for '{project_name}': expected a YAML mapping")
        version = data.get("version")
        contains_curated_values = has_catalog_curated_values(data)
        if contains_curated_values and version not in _CURATION_CATALOG_VERSIONS:
            raise ValidationError(
                f"Reconciliation catalog '{filename}' contains curated values but declares version {version!r}; "
                f"use {CURATED_CATALOG_VERSION!r}"
            )
        contains_groups = has_catalog_groups(data)
        if contains_groups and version != GROUPED_CATALOG_VERSION:
            raise ValidationError(
                f"Reconciliation catalog '{filename}' contains groups but declares version {version!r}; use {GROUPED_CATALOG_VERSION!r}"
            )
        if version != CATALOG_VERSION:
            if version is None or version == "2.0":
                logger.warning(f"Ignoring old-format reconciliation catalog in {filename}; recreate its specifications to reconcile rows")
                return core.EntityResolutionCatalog(version=CATALOG_VERSION, service_url=settings.reconciliation_service_url)
            try:
                validate_catalog_version(version, contains_curated_values, contains_groups)
            except ValueError as exc:
                raise ValidationError(f"Unsupported reconciliation catalog version {version!r} for '{project_name}'") from exc

        try:
            dto_catalog = dto.EntityResolutionCatalog(**data)
        except PydanticValidationError as exc:
            raise ValidationError(f"Invalid reconciliation catalog for '{project_name}': check its fields and decisions") from exc
        return ReconciliationMapper.registry_to_domain(dto_catalog)

    def save_catalog(self, project_name: str, catalog: core.EntityResolutionCatalog, filename: Path | None = None) -> None:
        """
        Save entity resolution catalog to YAML file.

        Maps from Domain → DTO → YAML at the persistence boundary.

        Removes `proposed` entries without notes from the passed catalog before writing, so the
        catalog the caller holds matches the file. Specifications without entries are kept.

        Args:
            project_name: Project name
            catalog: Entity resolution catalog domain model to save
            filename: Optional custom config file path
        """
        filename = filename or self._get_default_catalog_filename(project_name)

        if catalog.version not in SUPPORTED_CATALOG_VERSIONS:
            raise ValueError(f"Cannot save reconciliation catalog version {catalog.version!r}")
        if has_catalog_groups(catalog):
            catalog.version = GROUPED_CATALOG_VERSION
        elif has_catalog_curated_values(catalog):
            catalog.version = CURATED_CATALOG_VERSION
        else:
            catalog.version = CATALOG_VERSION

        # Ensure parent directory exists
        filename.parent.mkdir(parents=True, exist_ok=True)

        for _, _, resolution_set in catalog.list():
            resolution_set.remove_empty_proposals()

        # Map: Domain → DTO → YAML dict
        dto_catalog: dto.EntityResolutionCatalog = ReconciliationMapper.registry_to_dto(catalog)

        payload = dto_catalog.model_dump(exclude_none=True)
        # Specifications without groups keep the fields of the earlier format versions.
        for fields in payload["entities"].values():
            for spec in fields.values():
                if not spec["groups"]:
                    del spec["groups"]

        logger.info(f"Saving reconciliation config to {filename}")
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=filename.parent,
                prefix=f".{filename.name}.",
                suffix=".tmp",
                delete=False,
            ) as output:
                temporary_path = Path(output.name)
                yaml.dump(
                    payload,
                    output,
                    default_flow_style=False,
                    sort_keys=False,
                    allow_unicode=True,
                )
            os.replace(temporary_path, filename)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def list_entity_mappings(
        self, project_name: str, catalog: core.EntityResolutionCatalog | None = None
    ) -> list[dto.EntityResolutionListItem]:
        """
        List all entity mappings for a project (flattened view).

        Works with domain models internally, returns DTOs for API contract.

        Args:
            project_name: Project name
            catalog: The project's catalog, when the caller has already loaded it

        Returns:
            List of flattened entity mapping items (DTOs)
        """
        catalog = catalog or self.load_catalog(project_name)
        if not catalog.entities:
            return []

        project: Project = self.project_service.load_project(project_name)
        core_project: ShapeShiftProject = ProjectMapper.to_core(project, validate_mapping_sidecar=False)
        entity_mappings = []

        for entity_name, target_mappings in catalog.entities.items():
            for target_field, mapping_domain in target_mappings.items():
                # Map domain model to DTO for list item
                mapping_dto: dto.EntityResolutionSet = ReconciliationMapper.entity_mapping_to_dto(mapping_domain)

                entity_mappings.append(
                    dto.EntityResolutionListItem(
                        entity_name=entity_name,
                        has_business_keys=self._has_business_keys(core_project, entity_name),
                        target_field=target_field,
                        source=mapping_dto.source,
                        property_mappings=mapping_dto.property_mappings,
                        remote=mapping_dto.remote,
                        auto_accept_threshold=mapping_dto.auto_accept_threshold,
                        review_threshold=mapping_dto.review_threshold,
                        mapping_count=len(mapping_dto.mapping),
                        grouped_row_count=sum(len(child_keys) for child_keys in mapping_domain.groups.values()),
                        property_mapping_count=len(mapping_dto.property_mappings),
                    )
                )

        return entity_mappings

    @staticmethod
    def _has_business_keys(project: ShapeShiftProject, entity_name: str) -> bool:
        """Return whether an entity declares at least one non-empty business key."""
        if not project.has_table(entity_name):
            return False

        return any(key.strip() for key in project.get_table(entity_name).safe_keys)

    @staticmethod
    def _require_business_keys(project: ShapeShiftProject, entity_name: str, operation: str) -> None:
        """Raise an actionable validation error when an entity has no business keys."""
        if EntityMappingManager._has_business_keys(project, entity_name):
            return

        raise ValidationError(
            f"Entity '{entity_name}' has no business keys configured. Configure one or more 'keys' in the project "
            f"entity before {operation}.",
            context={"entity": entity_name},
        )

    def require_entity_business_keys(self, project_name: str, entity_name: str, operation: str = "running reconciliation") -> None:
        """Require a project entity to declare business keys before reconciliation can use it."""
        api_project: Project = self.project_service.load_project(project_name)
        if entity_name not in api_project.entities:
            raise ValidationError(
                f"Entity '{entity_name}' does not exist in project '{project_name}'",
                context={"entity": entity_name, "project": project_name},
            )
        core_project: ShapeShiftProject = ProjectMapper.to_core(api_project, validate_mapping_sidecar=False)
        self._require_business_keys(core_project, entity_name, operation)

    def validate_catalog_business_keys(self, project_name: str, catalog: core.EntityResolutionCatalog) -> None:
        """Require every saved reconciliation specification to reference an entity with business keys."""
        api_project: Project = self.project_service.load_project(project_name)
        core_project: ShapeShiftProject = ProjectMapper.to_core(api_project, validate_mapping_sidecar=False)
        for entity_name in catalog.entities:
            if entity_name not in api_project.entities:
                raise ValidationError(
                    f"Entity '{entity_name}' does not exist in project '{project_name}'",
                    context={"entity": entity_name, "project": project_name},
                )
            self._require_business_keys(core_project, entity_name, "saving this reconciliation catalog")

    def create_entity_mapping(
        self,
        project_name: str,
        entity_name: str,
        target_field: str,
        entity_mapping: core.EntityResolutionSet,
    ) -> core.EntityResolutionCatalog:
        """
        Create a new entity resolution mapping.

        Works with domain models throughout.

        Args:
            project_name: Project name
            entity_name: Entity name (must exist in project)
            target_field: Target field name
            entity_mapping: Entity resolution set domain model

        Returns:
            Updated entity resolution catalog (domain model)

        Raises:
            ValidationError: If entity mapping already exists or entity doesn't exist
        """
        # Verify entity exists in project
        project: Project = self.project_service.load_project(project_name)
        entity_exists: bool = entity_name in project.entities

        if not entity_exists:
            raise ValidationError(
                f"Entity '{entity_name}' does not exist in project '{project_name}'",
                context={"entity": entity_name, "project": project_name},
            )
        core_project: ShapeShiftProject = ProjectMapper.to_core(project, validate_mapping_sidecar=False)
        self._require_business_keys(core_project, entity_name, "saving this reconciliation specification")

        # Load registry (now returns domain model)
        catalog: core.EntityResolutionCatalog = self.load_catalog(project_name)

        # Check if entity mapping already exists using domain model method
        if catalog.exists(entity_name, target_field):
            raise ResourceConflictError(
                f"Entity mapping for entity '{entity_name}' and target field '{target_field}' already exists",
                resource_type="entity_mapping",
                resource_id=f"{entity_name}.{target_field}",
            )

        # Ensure mapping is empty for new entity mapping
        entity_mapping.links = []

        # Add entity mapping to registry using domain model method
        catalog.add(entity_name, target_field, entity_mapping)

        # Save and return
        self.save_catalog(project_name, catalog)
        logger.info(f"Created entity mapping for {entity_name}.{target_field}")
        return catalog

    def update_entity_mapping(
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
        """
        Update an existing entity mapping registry.

        Works with domain models throughout. Preserves existing mappings, entity name, and target field.

        Args:
            project_name: Project name
            entity_name: Entity name
            target_field: Target field name
            source: Data source specification (domain model)
            property_mappings: Property mappings
            remote: Remote entity configuration (domain model)
            auto_accept_threshold: Auto-accept threshold
            review_threshold: Review threshold

        Returns:
            Updated entity mapping registry (domain model)

        Raises:
            ResourceNotFoundError: If entity mapping doesn't exist
        """
        catalog: core.EntityResolutionCatalog = self.load_catalog(project_name)
        if not catalog.exists(entity_name, target_field):
            raise ResourceNotFoundError(
                f"Entity mapping for entity '{entity_name}' and target field '{target_field}' not found",
                resource_type="entity_mapping",
                resource_id=f"{entity_name}.{target_field}",
            )

        mapping: core.EntityResolutionSet | None = catalog.get(entity_name, target_field)

        assert mapping is not None  # Should never be None here since we checked existence

        project: Project = self.project_service.load_project(project_name)
        if entity_name not in project.entities:
            raise ValidationError(
                f"Entity '{entity_name}' does not exist in project '{project_name}'",
                context={"entity": entity_name, "project": project_name},
            )
        core_project: ShapeShiftProject = ProjectMapper.to_core(project, validate_mapping_sidecar=False)
        self._require_business_keys(core_project, entity_name, "saving this reconciliation specification")

        mapping.metadata = core.EntityResolutionMetadata(
            source=source,
            property_mappings=property_mappings,
            remote=remote,
            auto_accept_threshold=auto_accept_threshold,
            review_threshold=review_threshold,
        )

        # Save and return
        self.save_catalog(project_name, catalog)
        logger.info(f"Updated metadata for entity mapping {entity_name}.{target_field}")
        return catalog

    def remove_specification(
        self,
        catalog: core.EntityResolutionCatalog,
        entity_name: str,
        target_field: str,
        force: bool = False,
    ) -> int:
        """Remove a specification from an in-memory catalog without persisting it."""
        mapping: core.EntityResolutionSet | None = catalog.get(entity_name, target_field)
        if mapping is None:
            raise ResourceNotFoundError(
                f"Mapping catalog for entity '{entity_name}' and target field '{target_field}' not found",
                resource_type="entity_mapping",
                resource_id=f"{entity_name}.{target_field}",
            )

        # Check for existing mappings using domain model method
        if not mapping.is_empty() and not force:
            raise ValidationError(
                f"Cannot delete existing mapping {mapping.count()} from catalog. Use force=True to delete anyway.",
                context={"entity": entity_name, "target_field": target_field, "mapping_count": mapping.count()},
            )

        mapping_count: int = mapping.count()
        catalog.remove(entity_name, target_field)
        logger.info(
            f"Deleted {entity_name}.{target_field} from catalog "
            f"({mapping_count} mappings {'forcefully removed' if force else 'removed'})"
        )
        return mapping_count
