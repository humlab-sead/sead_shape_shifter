import hashlib
import time
import weakref
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from backend.app.core.state_manager import get_app_state
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.middleware.correlation import get_correlation_id
from backend.app.models.project import Project
from backend.app.services.project_service import ProjectService
from src.model import ShapeShiftProject, TableConfig
from src.table_store import TableStore


@dataclass
class CacheMetadata:
    """Metadata for cached entity DataFrame."""

    timestamp: float
    project_name: str
    entity_name: str
    project_version: int
    entity_hash: str  # Hash of entity configuration
    validation_issues: list[dict[str, Any]] = field(default_factory=list)


class ShapeShiftCache:
    """Cache for ShapeShifter results with individual entity storage.

    Caches individual DataFrames per entity, enabling better cache efficiency
    and granular invalidation. Dependencies are stored separately and reused
    across multiple entities.

    Uses 3-tier cache validation:
    1. TTL (time-to-live) - Expire after fixed duration
    2. Project version - Invalidate on configuration file changes
    3. Entity hash - Invalidate on entity-specific configuration changes
    """

    def __init__(self, ttl_seconds: int = 300):
        """Initialize cache with TTL in seconds (default 5 minutes)."""
        # Store individual DataFrames: key -> DataFrame
        self._dataframes: TableStore = TableStore()
        # Store metadata: key -> CacheMetadata
        self._metadata: dict[str, CacheMetadata] = {}
        self._ttl: int = ttl_seconds

    @property
    def ttl_seconds(self) -> int:
        """Return the configured time-to-live in seconds."""
        return self._ttl

    def _generate_key(self, project_name: str, entity_name: str) -> str:
        """Generate cache key from config and entity name."""
        key_str = f"{project_name}:{entity_name}"
        return hashlib.md5(key_str.encode()).hexdigest()

    def get_dataframe(
        self,
        project_name: str,
        entity_name: str,
        project_version: int | None = None,
        entity_config: TableConfig | None = None,
        strict_version: bool = True,
    ) -> pd.DataFrame | None:
        """Get cached DataFrame for entity with 3-tier validation.

        Validation order:
        1. TTL - Check if cache entry has expired
        2. Project version - Validate against ApplicationState version (if strict_version=True)
        3. Entity hash - Validate against entity configuration hash

        Args:
            project_name: Configuration name
            entity_name: Entity name
            project_version: Optional project version for validation (from ApplicationState)
            entity_config: Optional entity configuration for hash validation
            strict_version: If True, require version match. If False, skip version check.

        Returns:
            DataFrame if cached and valid, None otherwise
        """
        key = self._generate_key(project_name, entity_name)
        if key not in self._dataframes or key not in self._metadata:
            logger.trace(f"[GET_DATAFRAME_NOTFOUND] {project_name}/{entity_name}: key not in cache storage")
            return None

        metadata = self._metadata[key]

        # Tier 1: Check TTL
        if time.time() - metadata.timestamp >= self._ttl:
            del self._dataframes[key]
            del self._metadata[key]
            logger.trace(f"Cache expired for {entity_name} (TTL)")
            return None

        # Tier 2: Check project version if provided and strict_version=True
        if strict_version and project_version is not None and metadata.project_version != project_version:
            logger.trace(
                f"Cache version mismatch for {entity_name} "
                f"(cached: {metadata.project_version}, requested: {project_version}) - checking fallback"
            )
            return None  # Don't delete - let fallback tiers try

        # Tier 3: Check entity hash if entity_config provided
        if entity_config is not None:
            current_hash = entity_config.hash()
            if metadata.entity_hash != current_hash:
                logger.trace(
                    f"Cache hash mismatch for {entity_name} "
                    f"(cached: {metadata.entity_hash[:8]}, current: {current_hash[:8]}) - checking fallback"
                )
                return None  # Don't delete - let fallback tiers try

        logger.trace(f"Cache hit for {entity_name} (valid: TTL + version + hash)")
        return self._dataframes[key].copy()  # Return copy to prevent modifications

    def set_dataframe(
        self,
        project_name: str,
        entity_name: str,
        dataframe: pd.DataFrame,
        project_version: int = 0,
        entity_config: TableConfig | None = None,
        validation_issues: list[dict[str, Any]] | None = None,
    ) -> None:
        """Cache DataFrame for entity with metadata including entity hash.

        Args:
            project_name: Configuration name
            entity_name: Entity name
            dataframe: DataFrame to cache
            project_version: Project version from ApplicationState
            entity_config: Entity configuration for hash computation
        """
        key: str = self._generate_key(project_name, entity_name)
        self._dataframes[key] = dataframe.copy()  # Store copy to prevent external modifications

        # Compute entity hash if config provided, otherwise use empty hash
        entity_hash = entity_config.hash() if entity_config else ""

        self._metadata[key] = CacheMetadata(
            timestamp=time.time(),
            project_name=project_name,
            entity_name=entity_name,
            project_version=project_version,
            entity_hash=entity_hash,
            validation_issues=deepcopy(validation_issues or []),
        )
        logger.trace(f"Cached DataFrame for {entity_name} (version {project_version}, hash {entity_hash[:8]}, {len(dataframe)} rows)")

    def set_table_store(
        self,
        project_name: str,
        table_store: TableStore,
        target_entity: str,
        project_version: int = 0,
        entity_configs: dict[str, TableConfig] | None = None,
        validation_issues_by_entity: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        """Cache all entities from table_store individually with entity hashes.

        Args:
            project_name: Configuration name
            table_store: Dict of entity_name -> DataFrame
            target_entity: Target entity name (for logging)
            project_version: Project version from ApplicationState
            entity_configs: Optional dict of entity_name -> TableConfig for hash computation
        """
        for entity_name, df in table_store.items():
            entity_config: TableConfig | None = entity_configs.get(entity_name) if entity_configs else None
            entity_hash = entity_config.hash() if entity_config else "N/A"
            hash_str = entity_hash[:8] if isinstance(entity_hash, str) else "N/A"
            logger.trace(f"[SET_DATAFRAME] {project_name}/{entity_name}: project_version={project_version}, " f"entity_hash={hash_str}")
            validation_issues = validation_issues_by_entity.get(entity_name, []) if validation_issues_by_entity else []
            self.set_dataframe(project_name, entity_name, df, project_version, entity_config, validation_issues)
        logger.trace(
            f"[CACHE_SET_DONE] {project_name}/{target_entity}: Cached {len(table_store)} entities with "
            f"project_version={project_version}"
        )

    def get_dependencies(
        self,
        project_name: str,
        entity_config: TableConfig,
        project_version: int | None = None,
        shapeshift_config: ShapeShiftProject | None = None,
    ) -> TableStore:
        """Gather all cached dependencies for an entity with hash validation.

        Args:
            project_name: Configuration name
            entity_config: Target entity configuration
            project_version: Optional project version for validation
            shapeshift_config: Optional ShapeShiftProject for dependency hash validation

        Returns:
            Dict of cached entity DataFrames
        """
        cached_deps: TableStore = TableStore()
        for dep_name in entity_config.depends_on:
            # Get dependency config for hash validation if available
            dep_config: TableConfig | None = shapeshift_config.get_table(dep_name) if shapeshift_config else None
            cached_df: pd.DataFrame | None = self.get_dataframe(project_name, dep_name, project_version, dep_config)
            if cached_df is not None:
                cached_deps[dep_name] = cached_df

        if cached_deps:
            logger.trace(f"Found {len(cached_deps)} cached dependencies for {entity_config.entity_name}: {list(cached_deps.keys())}")

        return cached_deps

    @dataclass
    class CacheCheckResult:
        found: bool
        data: pd.DataFrame | None
        dependencies: TableStore
        validation_issues: list[dict[str, Any]] = field(default_factory=list)
        dependency_validation_issues: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def fetch_cached_entity_data(
        self, project_name: str, entity_name: str, project_version: int, entity_config: TableConfig, shapeshift_config: ShapeShiftProject
    ) -> CacheCheckResult:
        data: pd.DataFrame | None = self.get_dataframe(project_name, entity_name, project_version, entity_config)
        found: bool = data is not None
        dependencies: TableStore = self.get_dependencies(project_name, entity_config, project_version, shapeshift_config)
        validation_issues: list[dict[str, Any]] = []
        if found:
            metadata = self._metadata.get(self._generate_key(project_name, entity_name))
            if metadata is not None:
                validation_issues = deepcopy(metadata.validation_issues)

        dependency_validation_issues: dict[str, list[dict[str, Any]]] = {}
        for dependency_name in dependencies:
            metadata = self._metadata.get(self._generate_key(project_name, dependency_name))
            if metadata is not None:
                dependency_validation_issues[dependency_name] = deepcopy(metadata.validation_issues)

        return self.CacheCheckResult(
            found=found,
            data=data,
            dependencies=dependencies,
            validation_issues=validation_issues,
            dependency_validation_issues=dependency_validation_issues,
        )

    def get_available_entities(self, project_name: str) -> set[str]:
        """Get all entity names available in cache for a configuration."""
        available = set()
        current_time = time.time()
        for key, metadata in list(self._metadata.items()):
            if metadata.project_name == project_name and (current_time - metadata.timestamp) < self._ttl:
                if key in self._dataframes:
                    available.add(metadata.entity_name)
        return available

    def invalidate(self, project_name: str, entity_name: str | None = None) -> None:
        """Invalidate cache entries for a configuration or specific entity.

        Args:
            project_name: Configuration name
            entity_name: Optional entity name to invalidate specific entity,
                        None to invalidate all entities for config
        """
        keys_to_remove = []
        for key, metadata in list(self._metadata.items()):
            if metadata.project_name == project_name:
                if entity_name is None or metadata.entity_name == entity_name:
                    keys_to_remove.append(key)

        for key in keys_to_remove:
            if key in self._dataframes:
                del self._dataframes[key]
            if key in self._metadata:
                del self._metadata[key]
        logger.trace(f"Invalidated {len(keys_to_remove)} cache entries for {project_name}:{entity_name or 'all'}")

    def invalidate_project(self, project_name: str) -> None:
        """Remove ALL cached entries for a project.

        Called on project deletion to prevent ghost data when a new
        project is created with the same name.
        """
        corr = get_correlation_id()
        keys_to_remove = []
        for key, metadata in list(self._metadata.items()):
            if metadata.project_name == project_name:
                keys_to_remove.append(key)

        for key in keys_to_remove:
            self._dataframes.pop(key, None)
            self._metadata.pop(key, None)

        logger.info(
            "[{}] ShapeShiftCache.invalidate_project: '{}' removed {} entries",
            corr,
            project_name,
            len(keys_to_remove),
        )


class EntityFieldsCache:
    """Stores the output column names of entities, per loaded project.

    Entries are keyed on the `ShapeShiftProject` object that `ShapeShiftProjectCache.get_project()`
    returns. That object is replaced when the project configuration changes or its file is edited on
    disk, so entries for an outdated configuration are never returned. They are dropped when the old
    project object is garbage collected.

    Entries also expire after `ttl_seconds`, because an entity's columns can change in its source data
    (for example a renamed spreadsheet header) without a configuration change.

    The cache does not compute fields; callers store the result of their own lookup.
    """

    def __init__(self, ttl_seconds: int):
        self._ttl: int = ttl_seconds
        self._entries: weakref.WeakKeyDictionary[ShapeShiftProject, dict[str, tuple[float, list[str]]]] = weakref.WeakKeyDictionary()

    def get(self, project: ShapeShiftProject, entity_name: str) -> list[str] | None:
        """Returns a copy of the stored fields, or None when nothing is stored or the entry has expired."""
        entry: tuple[float, list[str]] | None = self._entries.get(project, {}).get(entity_name)
        if entry is None:
            return None
        stored_at, fields = entry
        if time.time() - stored_at >= self._ttl:
            del self._entries[project][entity_name]
            return None
        return list(fields)

    def set(self, project: ShapeShiftProject, entity_name: str, fields: list[str]) -> None:
        """Stores a copy of the fields for an entity of the given project object."""
        self._entries.setdefault(project, {})[entity_name] = (time.time(), list(fields))


class ShapeShiftProjectCache:
    """Cache for ShapeShiftProject instances with version tracking."""

    def __init__(self, project_service: ProjectService):
        """Initialize ShapeShiftProject cache."""
        self.project_service: ProjectService = project_service
        self._cache: dict[str, ShapeShiftProject] = {}
        self._versions: dict[str, int] = {}
        self._file_paths: dict[str, str] = {}  # file path at cache time, for mtime checks
        self._file_mtimes: dict[str, float] = {}  # file mtime at cache time, for external-change detection

    def _current_file_mtime(self, project_name: str) -> float | None:
        """Return the on-disk mtime of a cached project's YAML file, or None if unavailable."""
        file_path = self._file_paths.get(project_name)
        if not file_path:
            return None
        try:
            return Path(file_path).stat().st_mtime
        except OSError:
            return None

    def _store_file_meta(self, project_name: str, api_project: Project) -> None:
        """Record file path and mtime from a freshly loaded API project."""
        if api_project.metadata and api_project.metadata.file_path:
            self._file_paths[project_name] = api_project.metadata.file_path
            try:
                self._file_mtimes[project_name] = float(api_project.metadata.modified_at or 0.0)
            except (TypeError, ValueError):
                self._file_mtimes[project_name] = 0.0

    async def get_project(self, project_name: str) -> ShapeShiftProject:
        """
        Get ShapeShiftProject with caching and version tracking.

        Uses ApplicationState version tracking to invalidate cache when
        configuration is edited.

        Args:
            project_name: Configuration name

        Returns:
            ShapeShiftProject instance
        """
        # Get current version from ApplicationState
        try:
            current_version: int = get_app_state().get_version(project_name)
            cached_version: int = self._versions.get(project_name, -1)

            # Check if cached version is still valid
            if project_name in self._cache and cached_version == current_version:
                # Version matches — also check file mtime to detect external YAML edits.
                # Without this, a project loaded via the disk-fallback path (version=0) will
                # never be reloaded even if the file changes, because version stays 0 forever.
                disk_mtime: float | None = self._current_file_mtime(project_name)
                cached_mtime: float | None = self._file_mtimes.get(project_name)

                if disk_mtime is not None and cached_mtime is not None and disk_mtime > cached_mtime:
                    logger.info(
                        "ShapeShiftProjectCache: '{}' file changed on disk "
                        "(version={} unchanged, disk_mtime={:.3f} > cached_mtime={:.3f}) — reloading",
                        project_name,
                        current_version,
                        disk_mtime,
                        cached_mtime,
                    )
                    # Fall through to reload below
                else:
                    logger.trace(
                        "ShapeShiftProjectCache: cache HIT '{}' (version={}, mtime_changed=False)",
                        project_name,
                        current_version,
                    )
                    return self._cache[project_name]

            # Version mismatch, no cache, or stale mtime — reload
            logger.info(
                "ShapeShiftProjectCache: cache MISS '{}' (cached_version={}, current_version={})",
                project_name,
                cached_version,
                current_version,
            )
            api_project: Project | None = get_app_state().get_project(project_name)

            if api_project:
                # Convert from active API Project
                shapeshift: ShapeShiftProject = ProjectMapper.to_core(api_project)
                self._cache[project_name] = shapeshift
                self._versions[project_name] = current_version
                self._store_file_meta(project_name, api_project)
                logger.info(
                    "ShapeShiftProjectCache: loaded '{}' from ApplicationState (version={})",
                    project_name,
                    current_version,
                )
                return shapeshift

        except RuntimeError:
            # ApplicationState not initialized
            pass

        # Fallback: Load from disk
        logger.info("ShapeShiftProjectCache: loading '{}' from disk (fallback/no ApplicationState)", project_name)
        api_project = self.project_service.load_project(project_name)
        shapeshift: ShapeShiftProject = ProjectMapper.to_core(api_project)

        # Cache it (version 0 since not in active editing)
        self._cache[project_name] = shapeshift
        self._versions[project_name] = 0
        self._store_file_meta(project_name, api_project)
        logger.info(
            "ShapeShiftProjectCache: cached '{}' from disk (version=0, mtime={:.3f})",
            project_name,
            self._file_mtimes.get(project_name, 0.0),
        )

        return shapeshift

    def invalidate_project(self, project_name: str) -> None:
        """Remove cached project and its version tracking.

        Called on project deletion to prevent ghost data when a new
        project is created with the same name.
        """
        corr = get_correlation_id()
        had_cache = project_name in self._cache
        had_version = project_name in self._versions
        self._cache.pop(project_name, None)
        self._versions.pop(project_name, None)
        self._file_paths.pop(project_name, None)
        self._file_mtimes.pop(project_name, None)
        logger.info(
            "[{}] ShapeShiftProjectCache.invalidate_project: '{}' had_cache={} had_version={}",
            corr,
            project_name,
            had_cache,
            had_version,
        )
