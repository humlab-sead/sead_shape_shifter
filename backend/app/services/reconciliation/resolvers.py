"""Reconciliation source data resolvers.

Application-layer implementations for loading reconciliation source data
based on domain strategy types.
"""

import abc
from typing import Any

import pandas as pd
from loguru import logger

from backend.app.models.shapeshift import PreviewResult
from backend.app.services import ProjectService, ShapeShiftService
from backend.app.utils.exceptions import NotFoundError
from src.loaded_text import trim_loaded_text
from src.loaders import DataLoader, DataLoaders
from src.model import DataSourceConfig, ShapeShiftProject, TableConfig
from src.reconciliation import model as core
from src.reconciliation.source_strategy import SourceStrategyType

# pylint: disable=unused-argument


class ReconciliationSourceResolver(abc.ABC):
    """Base resolver for reconciliation source data.

    Application-layer implementations of domain data loading strategy.
    """

    def __init__(self, project_name: str, project: ShapeShiftProject, project_service: ProjectService):
        """Initialize resolver with core project.

        Args:
            project_name: Project name (for logging/preview service)
            project: Core domain project (already loaded)
            project_service: Project service (needed for preview service only)
        """
        self.project_name: str = project_name
        self.project: ShapeShiftProject = project

        # Import here to avoid circular dependency at module level
        from backend.app.services.shapeshift_service import (  # pylint: disable=import-outside-toplevel
            get_shapeshift_service,
        )

        # Use shared singleton cache (not a new instance)
        self.preview_service: ShapeShiftService = get_shapeshift_service()

    @abc.abstractmethod
    async def resolve(self, entity_name: str, entity_mapping: core.EntityResolutionSet, *, fresh: bool = False) -> list[dict]:
        """Resolve source data based on entity spec source project.

        When ``fresh`` is true, preview-based sources bypass the warm table store and
        the entity and dependency caches so the caller sees current external data.
        """

    @staticmethod
    def get_resolver_cls_for_strategy(
        strategy: SourceStrategyType,
    ) -> "type[ReconciliationSourceResolver]":
        """Get resolver class for the given strategy type.

        Maps domain strategy to application-layer resolver implementation.
        """
        resolver_map = {
            SourceStrategyType.TARGET_ENTITY: TargetEntityReconciliationSourceResolver,
            SourceStrategyType.ANOTHER_ENTITY: AnotherEntityReconciliationSourceResolver,
            SourceStrategyType.SQL_QUERY: SqlQueryReconciliationSourceResolver,
        }
        return resolver_map[strategy]


class TargetEntityReconciliationSourceResolver(ReconciliationSourceResolver):
    """Loads data from the target entity itself (implements SourceStrategyType.TARGET_ENTITY)."""

    async def resolve(self, entity_name: str, entity_mapping: core.EntityResolutionSet, *, fresh: bool = False) -> list[dict]:
        logger.debug(f"Using normalized data from entity '{entity_name}'")
        preview_result: PreviewResult = await self.preview_service.preview_entity(self.project_name, entity_name, limit=None, fresh=fresh)
        if preview_result.estimated_total_rows is not None and len(preview_result.rows) != preview_result.estimated_total_rows:
            raise RuntimeError(f"Reconciliation source '{entity_name}' was truncated")
        return preview_result.rows


class AnotherEntityReconciliationSourceResolver(ReconciliationSourceResolver):
    """Loads data from a different entity (implements SourceStrategyType.ANOTHER_ENTITY)."""

    async def resolve(self, entity_name: str, entity_mapping: core.EntityResolutionSet, *, fresh: bool = False) -> list[dict]:

        assert isinstance(entity_mapping.metadata.source, str)

        source: str = entity_mapping.metadata.source

        logger.info(f"Fetching preview data from entity '{source}' for reconciliation of '{entity_name}'")

        if source not in self.project.tables:
            raise NotFoundError(f"Source entity '{source}' not found in project")

        preview_result: PreviewResult = await self.preview_service.preview_entity(self.project_name, source, limit=None, fresh=fresh)
        if preview_result.estimated_total_rows is not None and len(preview_result.rows) != preview_result.estimated_total_rows:
            raise RuntimeError(f"Reconciliation search source '{source}' was truncated")
        source_data = preview_result.rows

        logger.debug(f"Fetched {len(source_data)} rows from entity '{source}'")
        return source_data


class SqlQueryReconciliationSourceResolver(ReconciliationSourceResolver):
    """Executes custom SQL query (implements SourceStrategyType.SQL_QUERY)."""

    async def resolve(self, entity_name: str, entity_mapping: core.EntityResolutionSet, *, fresh: bool = False) -> list[dict]:

        assert isinstance(entity_mapping.metadata.source, core.ResolutionSource)

        source: str | core.ResolutionSource = entity_mapping.metadata.source
        logger.info(f"Executing custom query for reconciliation of '{entity_name}'")

        # Get data source config from ShapeShiftProject
        if source.data_source not in self.project.data_sources:
            raise NotFoundError(f"Data source '{source.data_source}' not found in project")

        data_source_config: DataSourceConfig = self.project.get_data_source(source.data_source)

        loader: DataLoader = DataLoaders.get(data_source_config.driver)(data_source_config)
        sql_cfg_dict: dict[str, Any] = {
            "source": None,
            "type": source.type,
            "keys": [],
            "columns": [],
            "data_source": source.data_source,
            "query": source.query,
        }
        table_cfg: TableConfig = TableConfig(
            entities_cfg={"recon_temp": sql_cfg_dict},
            entity_name="recon_temp",
            project_options=self.project.options,
        )
        loader.require_allowed_files(table_cfg, self.project.file_roots)
        custom_data: pd.DataFrame = await loader.load(entity_name=entity_name, table_cfg=table_cfg)
        if self.project.get_table(entity_name).trim_strings:
            custom_data = trim_loaded_text(custom_data, entity_name=entity_name)
        logger.debug(f"Custom query returned {len(custom_data)} rows")
        return custom_data.to_dict(orient="records")
