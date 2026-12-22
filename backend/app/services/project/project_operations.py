"""Project operations: create, copy, delete, update metadata."""

import shutil
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from backend.app.exceptions import ConfigurationError, ResourceConflictError, ResourceNotFoundError
from backend.app.middleware.correlation import get_correlation_id
from backend.app.models.project import Project, ProjectIdentityOverride, ProjectMetadata
from backend.app.services.project.project_utils import ProjectUtils

if TYPE_CHECKING:
    from backend.app.core.state_manager import ApplicationStateManager
    from backend.app.services.yaml_service import YamlService


class ProjectServiceError(Exception):
    """Generic exception for unexpected project service errors."""


class ProjectOperations:
    """Handles project-level operations: create, delete, copy, update metadata.

    This component is responsible for managing the lifecycle of entire projects,
    as opposed to individual entities within projects.
    """

    def __init__(
        self,
        yaml_service: "YamlService",
        projects_dir: Path,
        state: "ApplicationStateManager",
        project_lock_getter,  # Callable[[str], threading.Lock]
        project_lock_remover,  # Callable[[str], None]
        save_project_callback,  # Callable to save project
        load_project_callback,  # Callable to load project
        cache_invalidator,  # Callable[[str, str], None]
        save_metadata_boundary_callback=None,  # Optional: Callable[[str, dict], None]
        project_dir_resolver=None,  # Optional: Callable[[str], Path] -> validated, contained project dir
        validate_project_pair_callback=None,  # Callable[[dict], tuple[str, str]]
    ):
        """Initialize project operations.

        Args:
            yaml_service: YAML service for config management
            projects_dir: Base directory for all projects
            state: Application state manager
            project_lock_getter: Function to get per-project lock
            project_lock_remover: Function to remove per-project lock
            save_project_callback: Function to save project
            load_project_callback: Function to load project
            cache_invalidator: Function to invalidate all caches
            save_metadata_boundary_callback: Optional boundary save for metadata only.
                When provided, update_metadata() writes only the metadata section,
                preserving comments in options/entities.  Falls back to full
                save_project when absent.
            project_dir_resolver: Function that validates a project name and returns
                its directory resolved to stay inside ``projects_dir``. Used by
                create/copy/delete/update_metadata so every caller-supplied name is
                contained before any filesystem effect.
        """
        self.yaml_service = yaml_service
        self.projects_dir = projects_dir
        self.state = state
        self._get_lock = project_lock_getter
        self._remove_lock = project_lock_remover
        self._save_project = save_project_callback
        self._load_project = load_project_callback
        self._invalidate_all_caches = cache_invalidator
        self._save_metadata_boundary = save_metadata_boundary_callback
        self._resolve_project_dir = project_dir_resolver
        self._validate_project_pair = validate_project_pair_callback

    def _contained_project_dir(self, name: str) -> Path:
        """Return the project directory for ``name``, validated and contained.

        Delegates to the injected ``project_dir_resolver`` when present. If no
        resolver was wired, falls back to a local ``ProjectUtils`` so containment
        is always enforced and never silently skipped.

        Raises:
            BadRequestError: If the name is invalid or resolves outside the projects root
        """
        if self._resolve_project_dir is not None:
            return self._resolve_project_dir(name)
        return ProjectUtils(self.projects_dir).resolve_project_dir(name)

    def create_project(
        self,
        name: str,
        entities: dict[str, Any] | None = None,
        task_list: dict[str, Any] | None = None,
        *,
        data_provider_code: str,
        provider_schema: str,
    ) -> Project:
        """
        Create new project.

        Args:
            name: Project name (can include path separators for nested projects, e.g., 'arbodat/new-test')
            entities: Optional initial entities
            task_list: Optional task list configuration

        Returns:
            New project

        Raises:
            ResourceConflictError: If project already exists
        """
        if self._validate_project_pair is None:
            raise ConfigurationError(message="Project provider pair validation is not configured")
        self._validate_project_pair({"data_provider_code": data_provider_code, "provider_schema": provider_schema})

        corr: str = get_correlation_id()
        # Validate the name and resolve a directory guaranteed to stay inside
        # projects_dir, so traversal/absolute/colon-alias names cannot alias
        # another project's file or write outside the managed root.
        project_dir: Path = self._contained_project_dir(name)
        file_path: Path = project_dir / "shapeshifter.yml"

        if file_path.exists():
            raise ResourceConflictError(resource_type="project", resource_id=name, message=f"Project '{name}' already exists")

        # Defensive: clear any stale caches for this name (e.g. after delete+recreate)
        self._invalidate_all_caches(name, corr)
        logger.info("[{}] create_project: '{}'", corr, name)

        metadata: ProjectMetadata = ProjectMetadata(
            name=name,
            description=f"Project for {name}",
            version="1.0.0",
            data_provider_code=data_provider_code,
            provider_schema=provider_schema,
            file_path=str(file_path),
            entity_count=len(entities) if entities else 0,
            created_at=0,
            modified_at=0,
            is_valid=True,
            type="shapeshifter-project",
        )

        project: Project = Project(entities=entities or {}, options={}, task_list=task_list, metadata=metadata)

        return self._save_project(project, create_backup=False)

    def delete_project(self, name: str) -> None:
        """
        Archive and delete project directory and all its contents.

        Before deletion, creates a zip archive of the full project folder in:
            self.projects_dir / "archived"

        Archive name format:
            <project_name>_<yyyymmddhhmmss>.zip

        Clears ALL caches (ApplicationState, ShapeShiftCache, ShapeShiftProjectCache)
        to prevent ghost entities when a new project is created with the same name.

        Args:
            name: Project name (can include path separators for nested projects)

        Raises:
            ResourceNotFoundError: If project not found
        """
        corr: str = get_correlation_id()

        project_dir: Path = self._contained_project_dir(name)
        file_path: Path = project_dir / "shapeshifter.yml"

        if not file_path.exists():
            raise ResourceNotFoundError(
                resource_type="project",
                resource_id=name,
                message=f"Project not found: {name}",
            )

        lock = self._get_lock(name)
        logger.info("[{}] delete_project: ACQUIRING lock for '{}'", corr, name)

        with lock:
            logger.info("[{}] delete_project: ACQUIRED lock for '{}'", corr, name)
            try:
                # Backup the main config file before deletion
                self.yaml_service.create_backup(file_path)

                # Ensure archive directory exists
                archive_dir: Path = self.projects_dir / "archived"
                archive_dir.mkdir(parents=True, exist_ok=True)

                # Build archive name from project "name" + timestamp
                timestamp: str = datetime.now().strftime("%Y%m%d%H%M%S")
                archive_base_name: str = f"{project_dir.name}_{timestamp}"
                archive_base_path: Path = archive_dir / archive_base_name

                # Create zip archive of the full project directory
                archive_path: str = shutil.make_archive(
                    base_name=str(archive_base_path), format="zip", root_dir=str(project_dir.parent), base_dir=project_dir.name
                )
                logger.info("[{}] delete_project: archive created for '{}' at '{}'", corr, name, archive_path)

                # Delete entire project directory
                shutil.rmtree(project_dir)
                logger.info("[{}] delete_project: directory deleted for '{}'", corr, name)

            except Exception as e:
                logger.error("[{}] delete_project: failed for '{}': {}", corr, name, e)
                raise ProjectServiceError(f"Failed to delete project: {e}") from e

            # CRITICAL FIX: Clear ALL caches to prevent ghost entities
            self._invalidate_all_caches(name, corr)

        # Clean up the lock after releasing it
        self._remove_lock(name)
        logger.info("[{}] delete_project: completed for '{}'", corr, name)

    def copy_project(self, source_name: str, target_name: str, *, project_locks_held: bool = False) -> Project:
        """
        Copy a project and its entire directory to a new name.

        Copies entire project directory including:
        - shapeshifter.yml with updated metadata.name
        - shapeshifter.reconciliation.yml (if exists)
        - translations.tsv (if exists)
        - backups/ (if exists)
        - Any other project-specific files

        Args:
            source_name: Source project name (can include path separators)
            target_name: Target project name (can include path separators)
            project_locks_held: Whether the caller already holds both project locks

        Returns:
            New project with updated metadata

        Raises:
            ResourceNotFoundError: If source project not found
            ResourceConflictError: If target project already exists
            ProjectServiceError: If copy fails
        """
        # Validate both names and resolve directories guaranteed to stay inside
        # projects_dir, so neither source nor target can traverse outside the
        # managed root or alias another project's file.
        source_dir: Path = self._contained_project_dir(source_name)
        target_dir: Path = self._contained_project_dir(target_name)
        source_file: Path = source_dir / "shapeshifter.yml"
        target_file: Path = target_dir / "shapeshifter.yml"

        # Validate source exists
        if not source_file.exists():
            raise ResourceNotFoundError(
                resource_type="project", resource_id=source_name, message=f"Source project not found: {source_name}"
            )

        # Validate target doesn't exist
        if target_file.exists():
            raise ResourceConflictError(
                resource_type="project", resource_id=target_name, message=f"Target project already exists: {target_name}"
            )

        try:
            # Load source project
            source_project: Project = self._load_project(source_name)
            if not source_project.metadata or self._validate_project_pair is None:
                raise ConfigurationError(message=f"Project '{source_name}' has no valid provider-schema pair")
            self._validate_project_pair(
                {
                    "data_provider_code": source_project.metadata.data_provider_code,
                    "provider_schema": source_project.metadata.provider_schema,
                }
            )

            # Copy entire project directory
            logger.info(f"Copying project directory from {source_dir} to {target_dir}")
            shutil.copytree(source_dir, target_dir)

            # Update metadata for target
            if source_project.metadata:
                # Extract just the final part of the name for description update
                source_simple_name: str = source_name.split("/")[-1]
                target_simple_name: str = target_name.split("/")[-1]
                updated_description: str | None = (
                    source_project.metadata.description.replace(source_simple_name, target_simple_name)
                    if source_project.metadata.description
                    else None
                )
                source_project.metadata = source_project.metadata.model_copy(
                    update={"name": target_name, "description": updated_description}
                )

            # Save updated metadata to target project
            logger.info(f"Updating metadata for copied project '{target_name}'")
            new_project: Project = self._save_project(
                source_project,
                create_backup=False,
                original_file_path=target_file,
                lock_held=project_locks_held,
            )

            logger.info(f"Successfully copied project '{source_name}' to '{target_name}'")
            return new_project

        except (ResourceNotFoundError, ResourceConflictError, ConfigurationError):
            # Re-raise domain exceptions as-is
            raise
        except Exception as e:
            # Clean up partial copies on failure
            logger.error(f"Failed to copy project '{source_name}' to '{target_name}': {e}")

            if target_dir.exists():
                shutil.rmtree(target_dir)

            raise ProjectServiceError(f"Failed to copy project: {e}") from e

    def update_metadata(
        self,
        name: str,
        new_name: str | None = None,  # pylint: disable=unused-argument
        description: str | None = None,
        version: str | None = None,
        default_entity: str | None = None,
        target_model: str | None = None,
        target_model_provided: bool = False,
        data_provider_code: str | None = None,
        data_provider_code_provided: bool = False,
        provider_schema: str | None = None,
        provider_schema_provided: bool = False,
        identity_overrides: dict[str, ProjectIdentityOverride] | None = None,
        identity_overrides_provided: bool = False,
    ) -> Project:
        """
        Update project metadata.

        Note: this operation does not rename the project. The project file name is the
        authoritative source for the project name, so the ``new_name`` argument is ignored.

        Args:
            name: Current project name (derived from the file name)
            new_name: Ignored; this operation does not rename a project
            description: Project description (optional)
            version: Project version (optional)
            default_entity: Default entity name (optional)
            target_model: Target model path.  Ignored unless ``target_model_provided``
                is True.  Pass ``None`` or ``""`` to clear the field.
            target_model_provided: Whether target_model was explicitly sent.
            data_provider_code: Initial provider code for an unbound project.
            data_provider_code_provided: Whether the provider code was explicitly sent.
            provider_schema: Initial provider schema for an unbound project.
            provider_schema_provided: Whether the provider schema was explicitly sent.
            identity_overrides: Project identity overrides, or None to clear all overrides.
            identity_overrides_provided: Whether identity_overrides was explicitly sent.

        Returns:
            Updated project

        Raises:
            ProjectNotFoundError: If project not found
        """
        # Load current project
        project: Project = self._load_project(name)

        if not project.metadata:
            raise ConfigurationError(message=f"Project '{name}' has no metadata")

        # Determine original file path, validated and contained inside projects_dir
        original_file_path: Path = self._contained_project_dir(name) / "shapeshifter.yml"

        # Update metadata fields (only if provided, ignore new_name)
        if description is not None:
            project.metadata.description = description
        if version is not None:
            project.metadata.version = version
        if default_entity is not None:
            project.metadata.default_entity = default_entity
        if target_model_provided:
            # Empty string or null both mean "clear the field"
            project.metadata.target_model = target_model or None
        if data_provider_code_provided:
            project.metadata.data_provider_code = data_provider_code
        if provider_schema_provided:
            project.metadata.provider_schema = provider_schema
        if identity_overrides_provided:
            project.metadata.identity_overrides = identity_overrides

        # Ensure metadata.name matches filename (filename is source of truth)
        project.metadata.name = name

        if self._save_metadata_boundary:
            # Build the metadata dict using the same sparse format as ProjectMapper.to_core_dict
            metadata_out: dict[str, Any] = {
                "name": name,
                "type": project.metadata.type or "shapeshifter-project",
                "description": project.metadata.description,
                "version": project.metadata.version,
                "data_provider_code": project.metadata.data_provider_code,
                "provider_schema": project.metadata.provider_schema,
                "default_entity": project.metadata.default_entity,
            }
            if project.metadata.target_model is not None:
                metadata_out["target_model"] = project.metadata.target_model
            if project.metadata.identity_overrides is not None:
                metadata_out["identity_overrides"] = {
                    entity_name: (
                        override.model_dump(mode="json", exclude_none=True, exclude_unset=True)
                        if isinstance(override, ProjectIdentityOverride)
                        else override
                    )
                    for entity_name, override in project.metadata.identity_overrides.items()
                }
            self._save_metadata_boundary(name, metadata_out)
            return self._load_project(name)

        # Fallback: full project save (preserves behaviour when no boundary callback)
        saved_config: Project = self._save_project(project, create_backup=True, original_file_path=original_file_path)
        return saved_config
