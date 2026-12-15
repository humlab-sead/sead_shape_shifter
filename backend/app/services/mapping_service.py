"""Backend service for mapping sidecar CRUD operations."""

from __future__ import annotations

from datetime import datetime, timezone

from backend.app.exceptions import ResourceConflictError, ResourceNotFoundError, ValidationError
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.middleware.correlation import get_correlation_id
from backend.app.models.project import Project
from backend.app.services.project_service import ProjectService
from src.model import ShapeShiftProject, TableConfig
from src.reconciliation.fixed_entity_mapping_changes import default_local_key
from src.reconciliation.mapping_manager import MappingManager, MappingSnapshot
from src.reconciliation.mapping_model import Alias, EntityMapping, EntityType, Link, LinkSource, LocalOnlyApproval, MappingCatalog


class MappingService:
    """Read and write project mapping sidecar entries."""

    def __init__(self, project_service: ProjectService):
        self.project_service = project_service
        self.manager = MappingManager()

    @staticmethod
    def _default_local_key(table: TableConfig) -> str | list[str]:
        """Return the default local key for a project entity.

        Uses the shared ordered ``safe_keys`` rule so mapping entry creation and
        materialization sync encode compound keys in the same declared order.
        """
        keys = table.safe_keys
        if not keys:
            raise ValidationError(
                message=f"Entity '{table.entity_name}' has no entity.keys configuration for mapping operations.",
                context={"entity": table.entity_name},
            )
        return default_local_key(keys)

    @staticmethod
    def _project_path(api_project: Project, project_name: str) -> str:
        """Return the project path used for sidecar load and save operations."""
        return api_project.filename or project_name

    def _build_default_entity_mapping(self, table: TableConfig) -> EntityMapping:
        """Build default sidecar metadata from entity configuration."""
        if not table.public_id:
            raise ValidationError(
                message=f"Entity '{table.entity_name}' has no public_id configuration for mapping operations.",
                context={"entity": table.entity_name},
            )
        return EntityMapping(
            local_key=self._default_local_key(table),
            public_id=table.public_id,
            entity_type=EntityType.PRIMARY,
        )

    def _load_project_table_and_catalog(self, project_name: str, entity_name: str) -> tuple[Project, TableConfig, MappingCatalog]:
        """Load project state and mapping catalog for one entity."""
        api_project, table, snapshot = self._load_project_table_and_snapshot(project_name, entity_name)
        return api_project, table, snapshot.catalog

    def _load_project_table_and_snapshot(self, project_name: str, entity_name: str) -> tuple[Project, TableConfig, MappingSnapshot]:
        """Load project state and a fresh disk snapshot for one entity."""
        api_project = self.project_service.load_project(project_name)
        core_project: ShapeShiftProject = ProjectMapper.to_core(api_project)

        try:
            table = core_project.get_table(entity_name)
        except KeyError as exc:
            raise ResourceNotFoundError(
                message=f"Entity '{entity_name}' not found",
                resource_type="entity",
                resource_id=entity_name,
            ) from exc

        snapshot = self.manager.load_snapshot(self._project_path(api_project, project_name))
        return api_project, table, snapshot

    def get_entity_mapping(self, project_name: str, entity_name: str) -> EntityMapping:
        """Return sidecar mapping metadata and links for one entity."""
        _api_project, table, catalog = self._load_project_table_and_catalog(project_name, entity_name)
        return self.manager.get_entity(catalog, entity_name) or self._build_default_entity_mapping(table)

    def get_link(self, project_name: str, entity_name: str, local_key_value: str) -> tuple[EntityMapping, Link]:
        """Return one link for an entity and local-key pair."""
        _api_project, table, catalog = self._load_project_table_and_catalog(project_name, entity_name)
        entity_mapping = self.manager.get_entity(catalog, entity_name) or self._build_default_entity_mapping(table)
        link = self.manager.get_link(catalog, entity_name, local_key_value)
        if link is None:
            raise ResourceNotFoundError(
                message=f"Mapping link '{local_key_value}' not found for entity '{entity_name}'",
                resource_type="mapping-link",
                resource_id=f"{entity_name}:{local_key_value}",
            )
        return entity_mapping, link

    def put_link(
        self,
        project_name: str,
        entity_name: str,
        local_key_value: str,
        *,
        target_id: int,
        confidence: float | None = None,
        notes: str | None = None,
        created_by: str | None = None,
    ) -> tuple[EntityMapping, Link]:
        """Create or update one manual mapping link."""
        with self.project_service._get_lock(project_name):
            api_project, table, snapshot = self._load_project_table_and_snapshot(project_name, entity_name)
            catalog = snapshot.catalog
            entity_mapping = self.manager.get_entity(catalog, entity_name)
            if entity_mapping is None:
                entity_mapping = self._build_default_entity_mapping(table)
                catalog.entities[entity_name] = entity_mapping

            link = Link(
                target_id=target_id,
                source=LinkSource.MANUAL,
                confidence=confidence,
                committed_at=datetime.now(timezone.utc),
                notes=notes,
                created_by=created_by or get_correlation_id(),
            )
            self.manager.set_link(catalog, entity_name, local_key_value, link)
            self.manager.save(catalog, self._project_path(api_project, project_name), expected_version=snapshot.content_version)
            return entity_mapping, link

    def delete_link(self, project_name: str, entity_name: str, local_key_value: str) -> None:
        """Delete one mapping link for an entity and local-key pair."""
        with self.project_service._get_lock(project_name):
            api_project, _table, snapshot = self._load_project_table_and_snapshot(project_name, entity_name)
            deleted = self.manager.delete_link(snapshot.catalog, entity_name, local_key_value)
            if not deleted:
                raise ResourceNotFoundError(
                    message=f"Mapping link '{local_key_value}' not found for entity '{entity_name}'",
                    resource_type="mapping-link",
                    resource_id=f"{entity_name}:{local_key_value}",
                )
            self.manager.save(
                snapshot.catalog,
                self._project_path(api_project, project_name),
                expected_version=snapshot.content_version,
            )

    @staticmethod
    def protected_entry_reasons(
        entity_name: str,
        target_field: str,
        *,
        link: Link | None = None,
        approval: LocalOnlyApproval | None = None,
        alias: Alias | None = None,
    ) -> list[str]:
        """Return why an entry requires confirmation before deletion."""
        reasons: list[str] = []
        if link is not None and (
            link.source != LinkSource.RECONCILIATION
            or link.owner is None
            or link.owner.entity_name != entity_name
            or link.owner.target_field != target_field
        ):
            reasons.append(f"{link.source.value} mapping link")
        if approval is not None and (approval.owner.entity_name != entity_name or approval.owner.target_field != target_field):
            reasons.append(f"New approval owned by {approval.owner.entity_name}.{approval.owner.target_field}")
        if alias is not None and (alias.owner.entity_name != entity_name or alias.owner.target_field != target_field):
            reasons.append(f"alias owned by {alias.owner.entity_name}.{alias.owner.target_field}")
        return reasons

    def delete_entry(
        self,
        project_name: str,
        entity_name: str,
        local_key_value: str,
        target_field: str,
        confirm_protected: bool = False,
    ) -> tuple[bool, bool, bool]:
        """Delete the link, local-only approval and alias for one key, if present.

        Returns whether a link, an approval and an alias were deleted.
        """
        with self.project_service._get_lock(project_name):
            api_project, _table, snapshot = self._load_project_table_and_snapshot(project_name, entity_name)
            entity_mapping = self.manager.get_entity(snapshot.catalog, entity_name)
            link = entity_mapping.links.get(local_key_value) if entity_mapping else None
            approval = entity_mapping.local_only_approvals.get(local_key_value) if entity_mapping else None
            alias = entity_mapping.aliases.get(local_key_value) if entity_mapping else None
            if link is None and approval is None and alias is None:
                raise ResourceNotFoundError(
                    message=f"No mapping entry found for key {local_key_value!r} in entity '{entity_name}'",
                    resource_type="mapping-entry",
                    resource_id=f"{entity_name}:{local_key_value}",
                )

            protected_entries = self.protected_entry_reasons(entity_name, target_field, link=link, approval=approval, alias=alias)
            if protected_entries and not confirm_protected:
                raise ResourceConflictError(
                    f"Deleting key {local_key_value!r} requires confirmation for protected entries: " f"{', '.join(protected_entries)}",
                    resource_type="mapping-entry",
                    resource_id=f"{entity_name}:{local_key_value}",
                )

            deleted_link = link is not None
            deleted_approval = approval is not None
            if entity_mapping is not None:
                entity_mapping.links.pop(local_key_value, None)
                entity_mapping.local_only_approvals.pop(local_key_value, None)
                entity_mapping.aliases.pop(local_key_value, None)
            self.manager.save(
                snapshot.catalog,
                self._project_path(api_project, project_name),
                expected_version=snapshot.content_version,
            )
            return deleted_link, deleted_approval, alias is not None
