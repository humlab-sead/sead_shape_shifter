"""Checks that project identity overrides do not conflict with saved reconciliation decisions."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from pydantic import ValidationError as PydanticValidationError

from backend.app.exceptions import ConfigurationError
from backend.app.exceptions import ValidationError as DomainValidationError
from backend.app.mappers.project_mapper import ProjectMapper
from src.reconciliation.mapping_manager import MappingManager
from src.reconciliation.mapping_model import MappingCatalog
from src.reconciliation.model import DecisionStatus, EntityResolutionCatalog

if TYPE_CHECKING:
    from backend.app.services.project_service import ProjectService


class IdentityOverrideGuardError(ValueError):
    """Raised when an identity override cannot be validated against saved state."""

    def __init__(self, message: str, entity: str | None = None) -> None:
        self.entity = entity
        super().__init__(message)


class IdentityOverrideGuard:
    """Validate an override's target model and persisted reconciliation state."""

    def __init__(self, project_service: ProjectService, projects_dir: Path) -> None:
        self.project_service = project_service
        self.projects_dir = Path(projects_dir)

    def validate_metadata(
        self,
        project_name: str,
        project_path: Path,
        current_config: dict[str, Any],
        candidate_metadata: dict[str, Any],
    ) -> None:
        """Validate proposed overrides against the proposed model and saved reconciliation state."""
        overrides = candidate_metadata.get("identity_overrides")
        if not overrides:
            return

        candidate_config = dict(current_config)
        candidate_config["metadata"] = dict(candidate_metadata)
        try:
            api_project = ProjectMapper.to_api_config(candidate_config, project_name, str(project_path))
            ProjectMapper.to_core(api_project, validate_mapping_sidecar=False)
        except (ConfigurationError, FileNotFoundError, OSError, UnicodeError, yaml.YAMLError, TypeError, ValueError) as exc:
            raise IdentityOverrideGuardError(f"Cannot save identity overrides for project '{project_name}': {exc}") from exc

        self.validate_saved_state(project_name, project_path, overrides)

    def validate_saved_state(
        self,
        project_name: str,
        project_path: Path,
        overrides: dict[str, Any],
        mapping_catalog: MappingCatalog | None = None,
    ) -> None:
        """Reject overrides that conflict with committed approvals, aliases, or saved groups.

        A supplied mapping catalog is the snapshot used by normalization. When none
        is supplied, this method reads a fresh sidecar snapshot from disk.
        """
        if not overrides:
            return

        errors: list[IdentityOverrideGuardError] = []
        if mapping_catalog is None:
            try:
                mapping_catalog = MappingManager().load_snapshot(project_path).catalog
            except (OSError, UnicodeError, yaml.YAMLError, PydanticValidationError, TypeError, ValueError) as exc:
                errors.append(
                    IdentityOverrideGuardError(
                        f"Cannot verify identity overrides for project '{project_name}': " f"the mapping sidecar could not be read: {exc}"
                    )
                )

        if mapping_catalog is not None:
            for entity_name in overrides:
                committed_approvals = mapping_catalog.committed_local_only_approvals_by_entity(entity_name)
                if committed_approvals:
                    first_key = next(iter(committed_approvals))
                    errors.append(
                        IdentityOverrideGuardError(
                            f"Identity override for entity '{entity_name}' is blocked by committed New approval "
                            f"'{first_key}'. Resolve or remove the approval before enabling the override.",
                            entity_name,
                        )
                    )
                entity_mapping = mapping_catalog.entities.get(entity_name)
                if entity_mapping is not None and entity_mapping.aliases:
                    first_key = next(iter(entity_mapping.aliases))
                    errors.append(
                        IdentityOverrideGuardError(
                            f"Identity override for entity '{entity_name}' is blocked by saved group alias "
                            f"'{first_key}'. Resolve or remove the alias before enabling the override.",
                            entity_name,
                        )
                    )

        try:
            reconciliation_catalog = self._load_reconciliation_catalog(project_name)
        except (
            DomainValidationError,
            OSError,
            UnicodeError,
            yaml.YAMLError,
            PydanticValidationError,
            TypeError,
            ValueError,
        ) as exc:
            errors.append(
                IdentityOverrideGuardError(
                    f"Cannot verify identity overrides for project '{project_name}': "
                    f"the reconciliation catalog could not be read: {exc}"
                )
            )
        else:
            for entity_name in overrides:
                resolution_sets = reconciliation_catalog.entities.get(entity_name, {})
                for target_field, resolution_set in resolution_sets.items():
                    for parent_key in resolution_set.groups:
                        decision = resolution_set.get(parent_key)
                        if decision is None:
                            errors.append(
                                IdentityOverrideGuardError(
                                    f"Identity override for entity '{entity_name}' is blocked by saved group "
                                    f"'{parent_key}' in '{target_field}', which has no decision. "
                                    "Resolve or remove the group before enabling the override.",
                                    entity_name,
                                )
                            )
                        elif decision.status == DecisionStatus.LOCAL_ONLY:
                            errors.append(
                                IdentityOverrideGuardError(
                                    f"Identity override for entity '{entity_name}' is blocked by saved group "
                                    f"'{parent_key}' in '{target_field}' with a New decision. "
                                    "Resolve or remove the group before enabling the override.",
                                    entity_name,
                                )
                            )

        if errors:
            raise IdentityOverrideGuardError("; ".join(str(error) for error in errors), errors[0].entity)

    def _load_reconciliation_catalog(self, project_name: str) -> EntityResolutionCatalog:
        """Read the saved reconciliation catalog, including the normal empty-catalog case."""

        # Reconciliation imports backend services, so defer loading the package until validation runs.
        from backend.app.services.reconciliation.mapping_manager import EntityMappingManager  # pylint: disable=import-outside-toplevel

        manager = EntityMappingManager(project_service=self.project_service, config_dir=self.projects_dir)
        return manager.load_catalog(project_name)
