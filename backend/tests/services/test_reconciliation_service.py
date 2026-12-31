"""Tests for ReconciliationService."""

from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pandas as pd
import pytest
import yaml

from backend.app import models as dto
from backend.app.exceptions import DependencyError, ResourceConflictError, ResourceNotFoundError, ValidationError
from backend.app.mappers.reconciliation_mapper import ReconciliationMapper
from backend.app.models.reconciliation import DecisionDraft, ReconciliationQueryResult, ReconciliationRowError, ReconciliationTranslation
from backend.app.models.shapeshift import PreviewResult
from backend.app.services.project_service import ProjectService
from backend.app.services.reconciliation import ReconciliationQueryService, ReconciliationService
from backend.app.services.reconciliation.mapping_manager import EntityMappingManager
from backend.app.services.reconciliation.reference_validation import (
    POSTGRES_INTEGER_MAX,
    accepted_reference_error,
    parse_record_uri,
)
from backend.app.services.reconciliation.resolvers import (
    AnotherEntityReconciliationSourceResolver,
    ReconciliationSourceResolver,
    SqlQueryReconciliationSourceResolver,
    TargetEntityReconciliationSourceResolver,
)
from backend.app.services.reconciliation.service import ResolvedSourceRows, _canonical_value
from backend.app.utils.exceptions import BadRequestError, NotFoundError
from backend.tests.test_reconciliation_client import RECONCILIATION_SERVICE_URL
from src.model import ShapeShiftProject
from src.reconciliation import model as core
from src.reconciliation.source_strategy import ReconciliationSourceStrategy, SourceStrategyType

# pylint: disable=redefined-outer-name,unused-argument,protected-access


@pytest.fixture
def mock_config_service() -> MagicMock:
    """Mock configuration service."""
    service = MagicMock()
    service.load_project.return_value = MagicMock(
        metadata=MagicMock(name="test_project"),
        entities={
            "site": {
                "name": "site",
                "type": "sql",
                "data_source": "test_db",
                "keys": ["site_code"],
                "columns": ["site_name", "latitude", "longitude"],
            },
            "sample": {
                "name": "sample",
                "type": "sql",
                "data_source": "test_db",
                "source": "site",
                "keys": ["sample_code"],
                "columns": ["sample_type"],
            },
        },
        options={},
    )
    return service


@pytest.fixture
def mock_core_project() -> MagicMock:
    """Mock ShapeShiftProject (core domain model)."""
    project = MagicMock()
    project.tables = {
        "site": MagicMock(name="site"),
        "sample": MagicMock(name="sample"),
    }
    project.data_sources = {
        "test_db": MagicMock(driver="postgresql"),
    }
    project.get_data_source = MagicMock(return_value=MagicMock(driver="postgresql"))
    return project


@pytest.fixture
def mock_recon_client() -> AsyncMock:
    """Mock reconciliation client."""
    client = AsyncMock()
    client.reconcile_batch.return_value = {}
    client.get_service_manifest.return_value = {
        "defaultTypes": [{"id": "site", "name": "Site"}, {"id": "feature_type", "name": "Feature type"}],
        "reconciliation": {"supportedTypes": ["site", "feature_type"]},
        "extend": {
            "property_settings": [
                {"name": "latitude", "entity_types": ["site"]},
                {"name": "longitude", "entity_types": ["site"]},
            ]
        },
    }
    return client


@pytest.fixture
def reconciliation_service(tmp_path, mock_recon_client) -> ReconciliationService:
    """Create ReconciliationService instance."""
    return ReconciliationService(config_dir=tmp_path, reconciliation_client=mock_recon_client)


@pytest.fixture
def sample_entity_spec() -> core.EntityResolutionSet:
    """Create sample EntityResolutionSet (domain model)."""
    return core.EntityResolutionSet(
        metadata=core.EntityResolutionMetadata(
            source=None,
            property_mappings={"latitude": "latitude", "longitude": "longitude"},
            remote=core.ResolutionTarget(service_type="site"),
            auto_accept_threshold=0.95,
            review_threshold=0.70,
        ),
        links=[],
    )


@pytest.fixture
def sample_entity_spec_dto() -> dto.EntityResolutionSet:
    """Create sample EntityMapping (DTO for YAML serialization tests)."""
    return dto.EntityResolutionSet(
        source=None,
        property_mappings={"latitude": "latitude", "longitude": "longitude"},
        remote=dto.ReconciliationRemote(service_type="site"),
        auto_accept_threshold=0.95,
        review_threshold=0.70,
        mapping=[],
    )


@pytest.fixture
def catalog(sample_entity_spec_dto) -> dto.EntityResolutionCatalog:
    """Create sample EntityMappingRegistry (DTO for YAML serialization tests)."""
    return dto.EntityResolutionCatalog(
        version="3.0",
        service_url=RECONCILIATION_SERVICE_URL,
        entities={"site": {"site_code": sample_entity_spec_dto}},  # Nested: entity -> target -> spec
    )


class TestReconciliationSourceStrategy:
    """Tests for ReconciliationSourceStrategy (domain logic)."""

    def test_determine_strategy_for_none_source(self):
        """Test strategy determination for None source."""
        strategy = ReconciliationSourceStrategy.determine_strategy("site", None)
        assert strategy == SourceStrategyType.TARGET_ENTITY

    def test_determine_strategy_for_empty_source(self):
        """Test strategy determination for empty source."""
        strategy = ReconciliationSourceStrategy.determine_strategy("site", "")
        assert strategy == SourceStrategyType.TARGET_ENTITY

    def test_determine_strategy_for_same_entity(self):
        """Test strategy determination when source equals entity name."""
        strategy = ReconciliationSourceStrategy.determine_strategy("site", "site")
        assert strategy == SourceStrategyType.TARGET_ENTITY

    def test_determine_strategy_for_another_entity(self):
        """Test strategy determination for another entity."""
        strategy = ReconciliationSourceStrategy.determine_strategy("sample", "site")
        assert strategy == SourceStrategyType.ANOTHER_ENTITY

    def test_determine_strategy_for_custom_query(self):
        """Test strategy determination for ReconciliationSourceDomain."""
        source = core.ResolutionSource(type="sql", data_source="test_db", query="SELECT * FROM sites")
        strategy = ReconciliationSourceStrategy.determine_strategy("site", source)
        assert strategy == SourceStrategyType.SQL_QUERY

    def test_determine_strategy_invalid_source(self):
        """Test strategy determination raises for invalid source."""
        with pytest.raises(ValueError, match="Invalid source specification"):
            ReconciliationSourceStrategy.determine_strategy("site", 123)  # type: ignore

    def test_get_source_entity_name_target_entity(self):
        """Test get_source_entity_name for target entity strategy."""
        entity_mapping = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=None,
                property_mappings={"latitude": "latitude", "longitude": "longitude"},
                remote=core.ResolutionTarget(service_type="site"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            )
        )
        entity_name = ReconciliationSourceStrategy.get_source_entity_name("site", entity_mapping)
        assert entity_name == "site"

    def test_get_source_entity_name_another_entity(self):
        """Test get_source_entity_name for another entity strategy."""
        entity_mapping = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source="location",
                property_mappings={"latitude": "latitude", "longitude": "longitude"},
                remote=core.ResolutionTarget(service_type="site"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            )
        )
        entity_name = ReconciliationSourceStrategy.get_source_entity_name("site", entity_mapping)
        assert entity_name == "location"

    def test_get_source_entity_name_sql_query(self):
        """Test get_source_entity_name for SQL query strategy."""
        entity_mapping = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=core.ResolutionSource(type="sql", data_source="test_db", query="SELECT * FROM custom"),
                remote=core.ResolutionTarget(service_type="site"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            )
        )
        entity_name: str = ReconciliationSourceStrategy.get_source_entity_name("site", entity_mapping)
        assert entity_name == ""


class TestReconciliationSourceResolver:
    """Tests for ReconciliationSourceResolver application-layer implementations."""

    def test_get_resolver_cls_for_target_entity_strategy(self):
        """Test resolver class selection for target entity strategy."""
        resolver_cls = ReconciliationSourceResolver.get_resolver_cls_for_strategy(SourceStrategyType.TARGET_ENTITY)
        assert resolver_cls == TargetEntityReconciliationSourceResolver

    def test_get_resolver_cls_for_another_entity_strategy(self):
        """Test resolver class selection for another entity strategy."""
        resolver_cls = ReconciliationSourceResolver.get_resolver_cls_for_strategy(SourceStrategyType.ANOTHER_ENTITY)
        assert resolver_cls == AnotherEntityReconciliationSourceResolver

    def test_get_resolver_cls_for_sql_query_strategy(self):
        """Test resolver class selection for SQL query strategy."""
        resolver_cls = ReconciliationSourceResolver.get_resolver_cls_for_strategy(SourceStrategyType.SQL_QUERY)
        assert resolver_cls == SqlQueryReconciliationSourceResolver


class TestTargetEntityReconciliationSourceResolver:
    """Tests for TargetEntityReconciliationSourceResolver."""

    @pytest.mark.asyncio
    async def test_resolve_uses_entity_preview(self, mock_config_service, mock_core_project, sample_entity_spec):
        """Test resolve uses preview data from target entity."""
        resolver = TargetEntityReconciliationSourceResolver("test_project", mock_core_project, mock_config_service)

        preview_data = [
            {"site_code": "SITE001", "site_name": "Test Site 1"},
            {"site_code": "SITE002", "site_name": "Test Site 2"},
        ]

        with patch.object(resolver.preview_service, "preview_entity", new=AsyncMock()) as mock_preview:
            mock_preview.return_value = PreviewResult(
                entity_name="site",
                rows=preview_data,
                columns=[],
                total_rows_in_preview=2,
                execution_time_ms=10,
            )

            result = await resolver.resolve("site", sample_entity_spec)

            assert result == preview_data
            mock_preview.assert_called_once_with("test_project", "site", limit=None, fresh=False)


class TestAnotherEntityReconciliationSourceResolver:
    """Tests for AnotherEntityReconciliationSourceResolver."""

    @pytest.mark.asyncio
    async def test_resolve_uses_source_entity_preview(self, mock_config_service, mock_core_project):
        """Test resolve uses preview data from source entity."""
        resolver = AnotherEntityReconciliationSourceResolver("test_project", mock_core_project, mock_config_service)

        # Entity spec domain model with source pointing to another entity
        entity_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source="site",
                property_mappings={"latitude": "latitude", "longitude": "longitude"},
                remote=core.ResolutionTarget(service_type="sample"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            ),
        )

        source_data = [{"site_code": "SITE001", "sample_code": "SAMP001"}]

        with patch.object(resolver.preview_service, "preview_entity", new=AsyncMock()) as mock_preview:
            mock_preview.return_value = PreviewResult(
                entity_name="site", rows=source_data, columns=[], total_rows_in_preview=1, execution_time_ms=10
            )

            result = await resolver.resolve("sample", entity_spec)

            assert result == source_data
            mock_preview.assert_called_once_with("test_project", "site", limit=None, fresh=False)

    @pytest.mark.asyncio
    async def test_resolve_raises_for_missing_source_entity(self, mock_config_service, mock_core_project):
        """Test resolve raises if source entity not found."""
        # Set up mock_core_project to only have 'site' table, not 'nonexistent'
        mock_core_project.tables = {"site": MagicMock(name="site")}

        resolver = AnotherEntityReconciliationSourceResolver("test_project", mock_core_project, mock_config_service)

        entity_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source="nonexistent",
                remote=core.ResolutionTarget(service_type="test"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            ),
        )

        with pytest.raises(NotFoundError, match="Source entity 'nonexistent' not found"):
            await resolver.resolve("entity", entity_spec)


class TestSqlQueryReconciliationSourceResolver:
    """Tests for SqlQueryReconciliationSourceResolver."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("project_trim", "entity_trim", "expected_values", "has_duplicate_keys"),
        [
            (True, None, ["duplicate", "duplicate"], True),
            (True, False, ["  duplicate  ", "duplicate"], False),
            (False, True, ["duplicate", "duplicate"], True),
            (False, None, ["  duplicate  ", "duplicate"], False),
        ],
    )
    async def test_resolve_trims_custom_query_using_target_setting(
        self, mock_config_service, project_trim, entity_trim, expected_values, has_duplicate_keys
    ):
        entity_cfg = {"type": "sql", "keys": ["site_name"], "columns": ["site_name"]}
        if entity_trim is not None:
            entity_cfg["trim_strings"] = entity_trim
        project = ShapeShiftProject(
            cfg={
                "options": {
                    "trim_strings": project_trim,
                    "data_sources": {"test_db": {"driver": "postgresql"}},
                },
                "entities": {"site": entity_cfg},
            }
        )
        entity_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=core.ResolutionSource(type="sql", data_source="test_db", query="SELECT site_name FROM custom_view"),
                remote=core.ResolutionTarget(service_type="test"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            ),
        )
        loader = MagicMock()
        loader.load = AsyncMock(return_value=pd.DataFrame({"site_name": ["  duplicate  ", "duplicate"]}))
        resolver = SqlQueryReconciliationSourceResolver("test_project", project, mock_config_service)

        with (
            patch("backend.app.services.reconciliation.resolvers.DataLoaders.get", return_value=lambda _config: loader) as get_loader,
            patch("src.loaded_text.logger.info") as log_info,
        ):
            rows = await resolver.resolve("site", entity_spec)

        assert [row["site_name"] for row in rows] == expected_values
        indexed_rows, errors = ReconciliationQueryService.index_rows(rows, "site_name")
        if has_duplicate_keys:
            assert not indexed_rows
            assert [error.row_index for error in errors] == [0, 1]
            assert [error.message for error in errors] == ["Duplicate business key", "Duplicate business key"]
            assert ("site[trim_strings]: site_name: trimmed 1 value(s)",) in [log_call.args for log_call in log_info.call_args_list]
        else:
            assert len(indexed_rows) == 2
            assert not errors
            assert not any(call.args[0].startswith("site[trim_strings]") for call in log_info.call_args_list)

        get_loader.assert_called_once_with("postgresql")
        loader.load.assert_awaited_once()
        load_kwargs = loader.load.await_args.kwargs
        assert load_kwargs["entity_name"] == "site"
        assert load_kwargs["table_cfg"].query == "SELECT site_name FROM custom_view"
        loader.require_allowed_files.assert_called_once_with(load_kwargs["table_cfg"], project.file_roots)

    @pytest.mark.asyncio
    async def test_resolve_raises_for_missing_data_source(self, mock_config_service, mock_core_project):
        """Test resolve raises if data source not found."""
        # Set up mock_core_project to have no data sources
        mock_core_project.data_sources = {}

        resolver = SqlQueryReconciliationSourceResolver("test_project", mock_core_project, mock_config_service)

        entity_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=core.ResolutionSource(type="sql", data_source="nonexistent_db", query="SELECT * FROM test"),
                remote=core.ResolutionTarget(service_type="test"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            ),
        )

        with pytest.raises(NotFoundError, match="Data source 'nonexistent_db' not found"):
            await resolver.resolve("entity", entity_spec)


class TestReconciliationQueryService:
    """Tests for ReconciliationQueryService."""

    def test_equal_labels_and_compound_keys_do_not_merge(self, sample_entity_spec):
        source = ResolvedSourceRows(
            local_key=["site_code", "region"],
            rows=[
                {"site_code": "A|B", "region": "X", "site_name": "Same"},
                {"site_code": "A", "region": "B|X", "site_name": "Same"},
            ],
        )
        result = ReconciliationQueryService().create("site_name", sample_entity_spec, 3, source, "site")
        assert result.queries["q0"].query == result.queries["q1"].query == "Same"
        assert result.key_mapping == {"q0": r"A\|B|X", "q1": r"A|B\|X"}
        assert result.errors == []
        reversed_keys, reversed_errors = ReconciliationQueryService.index_rows(source.rows, ["region", "site_code"])
        assert reversed_keys == {0: r"X|A\|B", 1: r"B\|X|A"}
        assert not reversed_errors

    def test_invalid_key_rows_are_reported_without_merging(self, sample_entity_spec):
        source = ResolvedSourceRows(
            local_key=["site_code", "region"],
            rows=[
                {"site_code": "A", "region": "X", "site_name": "Same"},
                {"site_code": "A", "region": "X", "site_name": "Same"},
                {"site_code": "B", "region": None, "site_name": "Other"},
                {"site_code": "C", "region": "X", "site_name": ""},
            ],
        )
        result = ReconciliationQueryService().create("site_name", sample_entity_spec, 3, source, "site")
        assert result.queries == {}
        assert {error.row_index for error in result.errors} == {0, 1, 2, 3}
        assert [error.message for error in result.errors].count("Duplicate business key") == 2
        assert result.row_keys == {3: "C|X"}

    def test_create_builds_queries_from_source_data(self, sample_entity_spec):
        """Test create builds queries correctly from source data."""
        service = ReconciliationQueryService()

        source_data = [
            {"site_code": "SITE001", "site_name": "Test Site", "latitude": 60.0, "longitude": 15.0},
            {"site_code": "SITE002", "site_name": "Another Site", "latitude": 61.0, "longitude": 16.0},
        ]

        result = service.create(
            target_field="site_code",
            entity_mapping=sample_entity_spec,
            max_candidates=3,
            source_data=ResolvedSourceRows(rows=source_data, local_key="site_code"),
            service_type="site",
        )

        assert len(result.queries) == 2
        assert len(result.key_mapping) == 2

        # Check first query
        q0 = result.queries["q0"]
        assert q0.query == "SITE001"
        assert q0.type == "site"
        assert q0.limit == 3
        assert len(q0.properties) == 2
        assert {"pid": "latitude", "v": "60.0"} in q0.properties
        assert {"pid": "longitude", "v": "15.0"} in q0.properties

        # Check key mapping (single value, not tuple)
        assert result.key_mapping["q0"] == "SITE001"
        assert result.key_mapping["q1"] == "SITE002"

    def test_create_maps_source_language_from_its_own_column(self, sample_entity_spec):
        sample_entity_spec.metadata.property_mappings = {"source_language": "source_language_code"}
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[{"site_code": "A", "site_name": "härd", "source_language_code": "sv"}],
        )
        result = ReconciliationQueryService().create("site_name", sample_entity_spec, 3, source, "feature_type")
        assert result.queries["q0"].to_dict() == {
            "query": "härd",
            "type": "feature_type",
            "limit": 3,
            "properties": [{"pid": "source_language", "v": "sv"}],
        }

    def test_create_skips_rows_with_all_none_keys(self, sample_entity_spec):
        """Test create skips rows where target field is None."""
        service = ReconciliationQueryService()

        source_data = [
            {"site_code": None, "site_name": "Test"},
            {"site_code": "SITE001", "site_name": "Valid"},
        ]

        result = service.create(
            target_field="site_code",
            entity_mapping=sample_entity_spec,
            max_candidates=3,
            source_data=ResolvedSourceRows(rows=source_data, local_key="site_code"),
            service_type="site",
        )

        # Should create only 1 query (second row), indexed as q1 (original row index)
        assert len(result.queries) == 1
        assert "q1" in result.queries
        assert result.queries["q1"].query == "SITE001"
        assert result.key_mapping["q1"] == "SITE001"
        assert result.errors[0].row_index == 0

    def test_create_skips_empty_query_strings(self, sample_entity_spec):
        """Test create skips rows with empty query strings."""
        service = ReconciliationQueryService()

        source_data = [
            {"site_code": "", "site_name": ""},
            {"site_code": "SITE001", "site_name": "Valid"},
        ]

        result = service.create(
            target_field="site_code",
            entity_mapping=sample_entity_spec,
            max_candidates=3,
            source_data=ResolvedSourceRows(rows=source_data, local_key="site_code"),
            service_type="site",
        )

        assert len(result.queries) == 1
        assert result.errors[0].row_index == 0

    def test_create_excludes_none_properties(self, sample_entity_spec):
        """Test create excludes properties with None values."""
        service = ReconciliationQueryService()

        source_data = [
            {"site_code": "SITE001", "latitude": 60.0, "longitude": None},
        ]

        result = service.create(
            target_field="site_code",
            entity_mapping=sample_entity_spec,
            max_candidates=3,
            source_data=ResolvedSourceRows(rows=source_data, local_key="site_code"),
            service_type="site",
        )

        q0 = result.queries["q0"]
        assert len(q0.properties) == 1
        assert {"pid": "latitude", "v": "60.0"} in q0.properties


class TestReconciliationService:
    """Tests for ReconciliationService main class."""

    def test_get_default_registry_filename(self, reconciliation_service: ReconciliationService):
        """Test default reconciliation config filename generation."""
        path = reconciliation_service.catalog_manager._get_default_catalog_filename("my_config")
        assert path.name == "shapeshifter.reconciliation.yml"

    def test_load_reconciliation_config_creates_empty_if_missing(self, reconciliation_service: ReconciliationService):
        """Test load creates empty config if file doesn't exist."""
        config = reconciliation_service.catalog_manager.load_catalog("nonexistent")

        assert config.service_url in ["http://localhost:8000", "http://host.docker.internal:8000"]
        assert config.entities == {}

    def test_load_reconciliation_config_reads_yaml(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test load reads config from YAML file."""
        config_file = tmp_path / "test-reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        loaded = reconciliation_service.catalog_manager.load_catalog("test", filename=config_file)

        assert loaded.service_url == catalog.service_url
        assert "site" in loaded.entities

    def test_save_reconciliation_config_writes_yaml(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test save writes config to YAML file."""
        config_file = tmp_path / "test-reconciliation.yml"

        domain_catalog = ReconciliationMapper.registry_to_domain(catalog)

        reconciliation_service.catalog_manager.save_catalog("test", domain_catalog, filename=config_file)

        assert config_file.exists()
        with open(config_file, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        assert data["service_url"] == catalog.service_url
        assert "site" in data["entities"]

    @pytest.mark.asyncio
    async def test_get_resolved_source_data_uses_correct_resolver(
        self, reconciliation_service: ReconciliationService, sample_entity_spec, mock_core_project
    ):
        """Test get_resolved_source_data selects and uses correct resolver via domain strategy."""
        # Mock project loading to return a project
        with patch.object(reconciliation_service.project_service, "load_project") as mock_load:
            mock_api_project = MagicMock()
            mock_load.return_value = mock_api_project

            # Mock ProjectMapper to return our mock core project
            with patch("backend.app.services.reconciliation.service.ProjectMapper") as mock_mapper:
                mock_mapper.to_core.return_value = mock_core_project

                # Mock ReconciliationSourceStrategy to return target entity strategy
                with patch("backend.app.services.reconciliation.service.ReconciliationSourceStrategy") as mock_strategy:
                    mock_strategy.determine_strategy.return_value = SourceStrategyType.TARGET_ENTITY

                    # Mock the resolver class and instance
                    mock_resolver = AsyncMock()
                    mock_resolver.resolve.return_value = [{"key": "value"}]
                    mock_resolver_cls = MagicMock(return_value=mock_resolver)

                    # Mock get_resolver_cls_for_strategy to return our mock class
                    with (
                        patch(
                            "backend.app.services.reconciliation.service.ReconciliationSourceResolver.get_resolver_cls_for_strategy"
                        ) as mock_get_cls,
                        patch(
                            "backend.app.services.reconciliation.service.MappingService.get_entity_mapping",
                            return_value=MagicMock(local_key="site_code", public_id="site_id"),
                        ),
                    ):
                        mock_get_cls.return_value = mock_resolver_cls

                        result = await reconciliation_service.get_resolved_source_data("test_project", "site", sample_entity_spec)

                        assert result.rows == [{"key": "value"}]
                        assert result.local_key == "site_code"

                        # Verify domain strategy was used
                        mock_strategy.determine_strategy.assert_called_once_with("site", sample_entity_spec.metadata.source)

                        # Verify get_resolver_cls_for_strategy was called with correct strategy
                        mock_get_cls.assert_called_once_with(SourceStrategyType.TARGET_ENTITY)

                        # Verify resolver was created with correct parameters
                        mock_resolver_cls.assert_called_once_with("test_project", mock_core_project, reconciliation_service.project_service)
                        mock_resolver.resolve.assert_called_once_with("site", sample_entity_spec, fresh=False)

    def test_parse_record_uri_accepts_leading_zeros(self):
        """The shared validator resolves a leading-zero ID to its integer value."""
        assert parse_record_uri("https://w3id.org/sead/id/site/000123", "site") == 123

    def test_parse_record_uri_rejects_trailing_slash(self):
        """A trailing slash adds an empty segment after the ID and is rejected."""
        assert parse_record_uri("https://w3id.org/sead/id/site/12345/", "site") is None

    def test_parse_record_uri_rejects_wrong_type_and_shape(self):
        """A different type, relative path, query, fragment, or invalid ID is rejected."""
        assert parse_record_uri("https://w3id.org/sead/id/site/12345", "site") == 12345
        assert parse_record_uri("https://w3id.org/sead/id/site/0", "site") == 0
        for candidate in (
            "https://w3id.org/sead/id/location/12345",
            "https://w3id.org/sead/id/site/12345?x=1",
            "https://w3id.org/sead/id/site/12345#fragment",
            "site/12345",
            "https://w3id.org/sead/id/site/12345/extra",
            "https://w3id.org/sead/id/site/12a",
            "https://w3id.org/sead/id/site/\u0661\u0662\u0663",
            "https://w3id.org/sead/id/site/-1",
            f"https://w3id.org/sead/id/site/{POSTGRES_INTEGER_MAX + 1}",
        ):
            assert parse_record_uri(candidate, "site") is None, candidate

    def test_accepted_reference_error_reports_mismatch_and_missing_values(self):
        """Reference validation reports missing and mismatched values."""
        assert accepted_reference_error("https://w3id.org/sead/id/site/1", 1, "site") is None
        assert "does not match" in (accepted_reference_error("https://w3id.org/sead/id/site/2", 1, "site") or "")
        assert accepted_reference_error(None, 1, "site") is not None
        assert accepted_reference_error("https://w3id.org/sead/id/site/1", None, "site") is not None
        assert accepted_reference_error("https://w3id.org/sead/id/site/1", 1, None) is not None

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_disabled_without_service_type(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        """Test auto_reconcile_entity returns empty result when service_type is None."""
        sample_entity_spec.metadata.remote.service_type = None

        result = await reconciliation_service.auto_reconcile_entity("test_project", "site", "site_code", sample_entity_spec)

        assert result.proposed == 0
        assert result.total == 0
        assert result.candidates == {}

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_no_queries(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet, mock_recon_client
    ):
        """Test auto_reconcile_entity handles empty query list."""
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as mock_source:
            mock_source.return_value = ResolvedSourceRows(rows=[{"site_code": None}], local_key="site_code")

            result = await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

            assert result.total == 1
            assert result.errors[0].row_index == 0
            assert not mock_recon_client.reconcile_batch.called

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_proposes_high_scores(
        self, reconciliation_service: ReconciliationService, tmp_path, sample_entity_spec: core.EntityResolutionSet
    ):
        """A high-scoring candidate remains proposed until an operator accepts it."""
        # Setup source data
        source_data = [{"site_code": "SITE001", "site_name": "Test Site"}]

        # Setup reconciliation results
        candidates = [
            dto.ReconciliationCandidate(
                id="https://w3id.org/sead/id/site/123",
                name="Test Site",
                score=98.5,
                match=True,
                type=[],
                distance_km=None,
                description=None,
            )
        ]

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as mock_source:
            mock_source.return_value = ResolvedSourceRows(rows=source_data, local_key="site_code")

            reconciliation_service.reconciliation_client.reconcile_batch.return_value = {
                "q0": ReconciliationQueryResult(candidates=candidates)
            }

            # Create empty config file with v2 format in nested project structure
            project_dir = tmp_path / "test"
            project_dir.mkdir(exist_ok=True)
            config_file = project_dir / "shapeshifter.reconciliation.yml"
            config = {
                "version": "3.0",
                "service_url": RECONCILIATION_SERVICE_URL,
                "entities": {
                    "site": {
                        "site_code": {
                            "source": None,
                            "property_mappings": {},
                            "remote": {
                                "data_source": "sead",
                                "entity": "tbl_sites",
                                "key": "site_id",
                                "service_type": "site",
                            },
                            "auto_accept_threshold": 0.95,
                            "review_threshold": 0.7,
                            "mapping": [],
                        }
                    }
                },
            }
            config_file.write_text(yaml.dump(config))

            result = await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec, max_candidates=3)

            assert result.proposed == 1
            assert result.unmatched == 0
            assert result.total == 1

            # A searched row without a decision or notes has no catalog entry; only the cache holds it.
            assert reconciliation_service.catalog_manager.load_catalog("test").get("site", "site_code").links == []
            saved = yaml.safe_load(config_file.read_text(encoding="utf-8"))["entities"]["site"]["site_code"]
            assert saved["mapping"] == []
            cached = reconciliation_service.catalog_manager.candidate_cache("test").read("site", "site_code")
            assert [candidate.id for candidate in cached["SITE001"]] == ["https://w3id.org/sead/id/site/123"]

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_marks_needs_review(
        self, reconciliation_service: ReconciliationService, tmp_path, sample_entity_spec
    ):
        """Test auto_reconcile_entity marks candidates needing review."""
        source_data = [{"site_code": "SITE001"}]

        candidates = [
            dto.ReconciliationCandidate(
                id="https://w3id.org/sead/id/site/123", name="Test", score=80.0, match=False, type=[], distance_km=None, description=None
            )
        ]

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as mock_source:
            mock_source.return_value = ResolvedSourceRows(rows=source_data, local_key="site_code")
            reconciliation_service.reconciliation_client.reconcile_batch.return_value = {
                "q0": ReconciliationQueryResult(candidates=candidates)
            }

            # Create config in nested structure
            project_dir = tmp_path / "test"
            project_dir.mkdir(exist_ok=True)
            config_file = project_dir / "shapeshifter.reconciliation.yml"
            config = {
                "version": "3.0",
                "service_url": RECONCILIATION_SERVICE_URL,
                "entities": {
                    "site": {
                        "site_code": {
                            "source": None,
                            "property_mappings": {},
                            "remote": {
                                "data_source": "sead",
                                "entity": "tbl_sites",
                                "key": "site_id",
                                "service_type": "site",
                            },
                            "auto_accept_threshold": 0.95,
                            "review_threshold": 0.7,
                            "mapping": [],
                        }
                    }
                },
            }
            config_file.write_text(yaml.dump(config))

            result = await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

            assert result.proposed == 1
            assert len(result.candidates["SITE001"]) == 1
            assert result.unmatched == 0

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_marks_unmatched(self, reconciliation_service, tmp_path, sample_entity_spec):
        """Test auto_reconcile_entity marks unmatched entries."""
        source_data = [{"site_code": "SITE001"}]

        candidates = [
            dto.ReconciliationCandidate(
                id="https://w3id.org/sead/id/site/123", name="Test", score=50.0, match=False, type=[], distance_km=None, description=None
            )
        ]

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as mock_source:
            mock_source.return_value = ResolvedSourceRows(rows=source_data, local_key="site_code")
            reconciliation_service.reconciliation_client.reconcile_batch.return_value = {
                "q0": ReconciliationQueryResult(candidates=candidates)
            }

            # Create config in nested structure
            project_dir = tmp_path / "test"
            project_dir.mkdir(exist_ok=True)
            config_file = project_dir / "shapeshifter.reconciliation.yml"
            config = {
                "version": "3.0",
                "service_url": RECONCILIATION_SERVICE_URL,
                "entities": {
                    "site": {
                        "site_code": {
                            "source": None,
                            "property_mappings": {},
                            "remote": {
                                "data_source": "sead",
                                "entity": "tbl_sites",
                                "key": "site_id",
                                "service_type": "site",
                            },
                            "auto_accept_threshold": 0.95,
                            "review_threshold": 0.7,
                            "mapping": [],
                        }
                    }
                },
            }
            config_file.write_text(yaml.dump(config))

            result = await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

            assert result.proposed == 1
            assert result.unmatched == 0

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_handles_no_candidates(self, reconciliation_service, tmp_path, sample_entity_spec):
        """Test auto_reconcile_entity handles entries with no candidates."""
        source_data = [{"site_code": "SITE001"}]

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as mock_source:
            mock_source.return_value = ResolvedSourceRows(rows=source_data, local_key="site_code")
            reconciliation_service.reconciliation_client.reconcile_batch.return_value = {"q0": ReconciliationQueryResult(candidates=[])}

            # Create config in nested structure
            project_dir = tmp_path / "test"
            project_dir.mkdir(exist_ok=True)
            config_file = project_dir / "shapeshifter.reconciliation.yml"
            config = {
                "version": "3.0",
                "service_url": RECONCILIATION_SERVICE_URL,
                "entities": {
                    "site": {
                        "site_code": {
                            "source": None,
                            "property_mappings": {},
                            "remote": {
                                "data_source": "sead",
                                "entity": "tbl_sites",
                                "key": "site_id",
                                "service_type": "site",
                            },
                            "auto_accept_threshold": 0.95,
                            "review_threshold": 0.7,
                            "mapping": [],
                        }
                    }
                },
            }
            config_file.write_text(yaml.dump(config))

            result = await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

            assert result.unmatched == 1
            assert result.total == 1

    @pytest.mark.asyncio
    async def test_update_mapping_adds_new_mapping(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test accepting a proposed entry by encoded key."""
        catalog.entities["site"]["site_code"].mapping = [dto.ResolvedEntityPair(local_key_value="SITE001", source_value="Same")]
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        updated: core.EntityResolutionCatalog = await reconciliation_service.update_mapping(
            "test",
            "site",
            "site_code",
            local_key_value="SITE001",
            status=core.DecisionStatus.ACCEPTED,
            target_id=123,
            notes="Manual link",
            candidate_id="https://w3id.org/sead/id/site/123",
        )

        assert len(updated.entities["site"]["site_code"].links) == 1
        links = updated.entities["site"]["site_code"].links[0]
        assert links.target_id == 123
        assert links.source_value == "Same"
        assert links.notes == "Manual link"
        assert links.confidence is None

    @pytest.mark.asyncio
    async def test_update_mapping_updates_existing(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test update_mapping updates existing mapping."""
        # Add existing mapping
        existing_mapping = dto.ResolvedEntityPair(
            local_key_value="SITE001",
            source_value="SITE001",
            status="accepted",
            target_id=100,
            confidence=0.8,
            notes="Old mapping",
            created_by="system",
            created_at="2024-01-01T00:00:00Z",
            last_modified="2024-01-02T00:00:00Z",
        )
        catalog.entities["site"]["site_code"].mapping = [existing_mapping]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        updated: core.EntityResolutionCatalog = await reconciliation_service.update_mapping(
            "test",
            "site",
            "site_code",
            local_key_value="SITE001",
            status=core.DecisionStatus.ACCEPTED,
            target_id=200,
            notes="Updated mapping",
            candidate_id="https://w3id.org/sead/id/site/200",
        )

        assert len(updated.entities["site"]["site_code"].links) == 1
        links = updated.entities["site"]["site_code"].links[0]
        assert links.target_id == 200
        assert links.notes == "Updated mapping"

    def test_update_mapping_removes_mapping(
        self, reconciliation_service: ReconciliationService, tmp_path, catalog: dto.EntityResolutionCatalog
    ):
        """Test update_mapping removes mapping when target_id is None."""
        existing_mapping = dto.ResolvedEntityPair(
            local_key_value="SITE001",
            source_value="SITE001",
            status="accepted",
            target_id=100,
            confidence=0.8,
            notes="To remove",
            created_by="user",
            created_at="2024-01-01T00:00:00Z",
            last_modified="2024-01-02T00:00:00Z",
        )
        catalog.entities["site"]["site_code"].mapping = [existing_mapping]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        updated: core.EntityResolutionCatalog = reconciliation_service.delete_decision("test", "site", "site_code", "SITE001")

        assert len(updated.entities["site"]["site_code"].links) == 0

    @pytest.mark.asyncio
    async def test_update_mapping_raises_for_missing_entity(self, reconciliation_service: ReconciliationService, tmp_path):
        """Test update_mapping raises if entity not in registry."""
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        config_file.write_text(yaml.dump({"version": "3.0", "service_url": RECONCILIATION_SERVICE_URL, "entities": {}}))

        with pytest.raises(NotFoundError, match="Entity mapping for entity 'nonexistent' and target field 'field' not found"):
            await reconciliation_service.update_mapping(
                "test", "nonexistent", "field", local_key_value="KEY", status=core.DecisionStatus.ACCEPTED, target_id=123
            )

    @pytest.mark.asyncio
    async def test_mark_as_unmatched(self, reconciliation_service, tmp_path, catalog):
        """Test mark_as_unmatched changes an existing row to local-only."""
        catalog.entities["site"]["site_code"].mapping = [dto.ResolvedEntityPair(local_key_value="LOCAL_SITE", source_value="Same")]
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        updated = await reconciliation_service.mark_as_unmatched(
            "test",
            "site",
            "site_code",
            local_key_value="LOCAL_SITE",
            notes="Local identifier only",
        )

        assert len(updated.entities["site"]["site_code"].links) == 1
        link: core.ResolvedEntityPair = updated.entities["site"]["site_code"].links[0]
        assert link.local_key_value == "LOCAL_SITE"
        assert link.source_value == "Same"
        assert link.target_id is None
        assert link.status == core.DecisionStatus.LOCAL_ONLY
        assert link.notes == "Local identifier only"
        assert link.confidence is None
        assert link.last_modified is not None

    @pytest.mark.asyncio
    async def test_mark_as_unmatched_updates_existing(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test mark_as_unmatched can convert existing mapping to unmatched."""
        # Add existing matched mapping
        existing_mapping = dto.ResolvedEntityPair(
            local_key_value="SITE001",
            source_value="SITE001",
            status="accepted",
            target_id=100,
            confidence=0.8,
            notes="Was matched",
            created_by="system",
            created_at="2024-01-01T00:00:00Z",
            last_modified="2024-01-02T00:00:00Z",
        )
        catalog.entities["site"]["site_code"].mapping = [existing_mapping]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        updated: core.EntityResolutionCatalog = await reconciliation_service.mark_as_unmatched(
            "test",
            "site",
            "site_code",
            local_key_value="SITE001",
            notes="Changed to local-only",
        )

        assert len(updated.entities["site"]["site_code"].links) == 1
        link: core.ResolvedEntityPair = updated.entities["site"]["site_code"].links[0]
        assert link.target_id is None
        assert link.status == core.DecisionStatus.LOCAL_ONLY
        assert link.notes == "Changed to local-only"

    @pytest.mark.asyncio
    async def test_all_normalized_rows_have_independent_proposals(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[{"site_code": f"K{index:04}", "site_name": "Same"} for index in range(1001)],
        )

        async def respond(queries):
            return {
                query_id: ReconciliationQueryResult(
                    candidates=[dto.ReconciliationCandidate(id="https://w3id.org/sead/id/site/123", name="Same", score=100.0)]
                )
                for query_id in queries
            }

        mock_recon_client.reconcile_batch.side_effect = respond
        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch("backend.app.services.reconciliation.service.operation_manager.update_progress") as progress,
            patch("backend.app.services.reconciliation.service.operation_manager.complete_operation"),
        ):
            result = await reconciliation_service.auto_reconcile_entity(
                "rows", "site", "site_name", sample_entity_spec, operation_id="operation"
            )

        assert result.total == result.proposed == len(result.candidates) == 1001
        assert result.errors == []
        assert result.candidates["K1000"][0].score == 100.0
        assert mock_recon_client.reconcile_batch.call_count == 21
        assert any(call.kwargs.get("current") == 1001 for call in progress.call_args_list)
        assert reconciliation_service.catalog_manager.load_catalog("rows").get("site", "site_name").links == []
        assert len(reconciliation_service.catalog_manager.candidate_cache("rows").read("site", "site_name")) == 1001

    @pytest.mark.asyncio
    async def test_rerun_retains_operator_decisions(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        sample_entity_spec.links = [
            core.ResolvedEntityPair(
                local_key_value=key,
                source_value="Same",
                status=status,
                target_id=target_id,
                notes="operator",
            )
            for key, status, target_id in (
                ("A", core.DecisionStatus.ACCEPTED, 101),
                ("B", core.DecisionStatus.REJECTED, None),
                ("C", core.DecisionStatus.LOCAL_ONLY, None),
            )
        ]
        sample_entity_spec.links.append(core.ResolvedEntityPair(local_key_value="D", source_value="Same"))
        registry = core.EntityResolutionCatalog(
            version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
        )
        reconciliation_service.catalog_manager.save_catalog("rerun", registry)
        cache = reconciliation_service.catalog_manager.candidate_cache("rerun")
        cache.replace("site", "site_name", {key: [core.ResolutionCandidate(id="old", name="Original", score=70.0)] for key in "ABCD"})
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[{"site_code": key, "site_name": "Same"} for key in ("A", "B", "C", "D")],
        )
        mock_recon_client.reconcile_batch.return_value = {
            "q3": ReconciliationQueryResult(candidates=[dto.ReconciliationCandidate(id="new", name="New", score=100.0)])
        }
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            result = await reconciliation_service.auto_reconcile_entity("rerun", "site", "site_name", sample_entity_spec)
            result = await reconciliation_service.auto_reconcile_entity("rerun", "site", "site_name", sample_entity_spec)

        assert result.proposed == 1
        assert list(mock_recon_client.reconcile_batch.call_args.args[0]) == ["q3"]
        decisions = {
            item.local_key_value: item
            for item in reconciliation_service.catalog_manager.load_catalog("rerun").get("site", "site_name").links
        }
        assert [(decisions[key].status, decisions[key].target_id, decisions[key].notes) for key in ("A", "B", "C")] == [
            (core.DecisionStatus.ACCEPTED, 101, "operator"),
            (core.DecisionStatus.REJECTED, None, "operator"),
            (core.DecisionStatus.LOCAL_ONLY, None, "operator"),
        ]
        assert "D" not in decisions
        cached = cache.read("site", "site_name")
        assert {key: [candidate.id for candidate in found] for key, found in cached.items()} == {
            "A": ["old"],
            "B": ["old"],
            "C": ["old"],
            "D": ["new"],
        }
        assert result.candidates["A"][0].id == "old"

    @pytest.mark.asyncio
    async def test_decision_saved_during_matching_is_not_overwritten(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        sample_entity_spec.links = [core.ResolvedEntityPair(local_key_value="A", source_value="Same")]
        reconciliation_service.catalog_manager.save_catalog(
            "editing",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        cache = reconciliation_service.catalog_manager.candidate_cache("editing")
        cache.replace("site", "site_name", {"A": [core.ResolutionCandidate(id="old", name="Original", score=70.0)]})

        async def respond(queries):
            await reconciliation_service.update_mapping(
                "editing",
                "site",
                "site_name",
                "A",
                core.DecisionStatus.ACCEPTED,
                101,
                "reviewed",
                candidate_id="https://w3id.org/sead/id/site/101",
            )
            return {"q0": ReconciliationQueryResult(candidates=[dto.ReconciliationCandidate(id="new", name="New", score=100.0)])}

        mock_recon_client.reconcile_batch.side_effect = respond
        source = ResolvedSourceRows(local_key="site_code", rows=[{"site_code": "A", "site_name": "Same"}])
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            result = await reconciliation_service.auto_reconcile_entity("editing", "site", "site_name", sample_entity_spec)

        decision = reconciliation_service.catalog_manager.load_catalog("editing").get("site", "site_name").links[0]
        assert result.proposed == 0
        assert result.candidates["A"][0].id == "old"
        assert (decision.status, decision.target_id, decision.notes) == (core.DecisionStatus.ACCEPTED, 101, "reviewed")
        assert [candidate.id for candidate in cache.read("site", "site_name")["A"]] == ["old"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("damage", ["deleted", "unreadable"])
    async def test_preview_and_search_work_without_a_usable_candidate_cache(
        self, damage, reconciliation_service, sample_entity_spec, mock_recon_client
    ):
        sample_entity_spec.links = [
            core.ResolvedEntityPair(local_key_value="A", source_value="Same", status=core.DecisionStatus.REJECTED, notes="operator")
        ]
        manager = reconciliation_service.catalog_manager
        manager.save_catalog(
            "damaged",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        mock_recon_client.reconcile_batch.return_value = {
            "q1": ReconciliationQueryResult(candidates=[dto.ReconciliationCandidate(id="new", name="New", score=100.0)])
        }
        source = ResolvedSourceRows(local_key="site_code", rows=[{"site_code": key, "site_name": "Same"} for key in ("A", "B")])
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            await reconciliation_service.auto_reconcile_entity("damaged", "site", "site_name", sample_entity_spec)
            with patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None):
                searched = await reconciliation_service.get_reconciliation_preview("damaged", "site", "site_name")
                assert [(row["status"], [candidate["id"] for candidate in row["candidates"]]) for row in searched] == [
                    ("rejected", []),
                    ("proposed", ["new"]),
                ]

                path = manager.candidate_cache("damaged").path("site", "site_name")
                if damage == "deleted":
                    path.unlink()
                else:
                    path.write_bytes(b"not a feather file")
                preview = await reconciliation_service.get_reconciliation_preview("damaged", "site", "site_name")

                assert [(row["status"], row["notes"], row["candidates"]) for row in preview] == [
                    ("rejected", "operator", []),
                    (None, "", []),
                ]

            await reconciliation_service.auto_reconcile_entity("damaged", "site", "site_name", sample_entity_spec)

        rebuilt = manager.candidate_cache("damaged").read("site", "site_name")
        assert {key: [candidate.id for candidate in found] for key, found in rebuilt.items()} == {"B": ["new"]}
        decision = manager.load_catalog("damaged").get("site", "site_name").get("A")
        assert (decision.status, decision.notes) == (core.DecisionStatus.REJECTED, "operator")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("save", ["single", "batch"])
    @pytest.mark.parametrize(("target_id", "expected"), [(101, 0.7), (102, None)])
    async def test_resave_without_candidate_cache_keeps_confidence_only_for_the_same_candidate(
        self, save, target_id, expected, reconciliation_service, sample_entity_spec
    ):
        sample_entity_spec.links = [
            core.ResolvedEntityPair(
                local_key_value="A",
                source_value="Same",
                status=core.DecisionStatus.ACCEPTED,
                target_id=101,
                candidate_id="https://w3id.org/sead/id/site/101",
                confidence=0.7,
            )
        ]
        manager = reconciliation_service.catalog_manager
        manager.save_catalog(
            "resave",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        candidate_id = f"https://w3id.org/sead/id/site/{target_id}"

        if save == "single":
            await reconciliation_service.update_mapping(
                "resave", "site", "site_name", "A", core.DecisionStatus.ACCEPTED, target_id, candidate_id=candidate_id
            )
        else:
            source = ResolvedSourceRows(local_key="site_code", rows=[{"site_code": "A", "site_name": "Same"}])
            draft = DecisionDraft(
                local_key_value="A",
                displayed_values={"site_name": "Same"},
                status="accepted",
                target_id=target_id,
                candidate_id=candidate_id,
            )
            with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
                await reconciliation_service.save_decision_batch("resave", "site", "site_name", [draft])

        assert manager.load_catalog("resave").get("site", "site_name").get("A").confidence == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("manifest", "service_type", "property_mappings", "error_type"),
        [
            (
                {
                    "defaultTypes": [{"id": "site"}],
                    "reconciliation": {"supportedTypes": []},
                    "extend": {"property_settings": []},
                },
                "site",
                {},
                ValidationError,
            ),
            (
                {
                    "defaultTypes": [{"id": "site"}],
                    "reconciliation": {"supportedTypes": ["site"]},
                    "extend": {"property_settings": [{"name": "place_name", "entity_types": ["site"]}]},
                },
                "site",
                {"old_property": "site_name"},
                ValidationError,
            ),
            (
                {
                    "defaultTypes": [{"id": "feature_type"}],
                    "reconciliation": {"supportedTypes": ["feature_type"]},
                    "extend": {"property_settings": []},
                },
                "feature_type",
                {"source_language": "source_language_code"},
                ValidationError,
            ),
            ({"defaultTypes": [{"id": "site"}]}, "site", {}, DependencyError),
        ],
    )
    async def test_auto_reconcile_entity_blocks_unverified_specifications(
        self,
        reconciliation_service: ReconciliationService,
        sample_entity_spec: core.EntityResolutionSet,
        mock_recon_client: AsyncMock,
        manifest: dict,
        service_type: str,
        property_mappings: dict[str, str],
        error_type: type[Exception],
    ):
        sample_entity_spec.metadata.remote.service_type = service_type
        sample_entity_spec.metadata.property_mappings = property_mappings
        mock_recon_client.get_service_manifest.return_value = manifest

        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as get_source_data,
            patch.object(reconciliation_service.catalog_manager, "save_catalog") as save_catalog,
            pytest.raises(error_type),
        ):
            await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

        get_source_data.assert_not_awaited()
        mock_recon_client.reconcile_batch.assert_not_awaited()
        save_catalog.assert_not_called()

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_blocks_when_manifest_request_fails(
        self,
        reconciliation_service: ReconciliationService,
        sample_entity_spec: core.EntityResolutionSet,
        mock_recon_client: AsyncMock,
    ):
        mock_recon_client.get_service_manifest.side_effect = httpx.ConnectError("service offline")

        with (
            patch.object(reconciliation_service.catalog_manager, "save_catalog") as save_catalog,
            pytest.raises(DependencyError, match="manifest is unavailable"),
        ):
            await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

        mock_recon_client.reconcile_batch.assert_not_awaited()
        save_catalog.assert_not_called()

    @pytest.mark.asyncio
    async def test_auto_reconcile_entity_accepts_supported_type_with_no_properties(
        self,
        reconciliation_service: ReconciliationService,
        sample_entity_spec: core.EntityResolutionSet,
        mock_recon_client: AsyncMock,
    ):
        sample_entity_spec.metadata.remote.service_type = "feature_type"
        sample_entity_spec.metadata.property_mappings = {}
        mock_recon_client.reconcile_batch.return_value = {
            "q0": ReconciliationQueryResult(candidates=[dto.ReconciliationCandidate(id="feature/25", name="Trench", score=100)])
        }
        source_data = ResolvedSourceRows(rows=[{"site_code": "FT-1"}], local_key="site_code")

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source_data)):
            result = await reconciliation_service.auto_reconcile_entity("test", "site", "site_code", sample_entity_spec)

        query = mock_recon_client.reconcile_batch.await_args.args[0]["q0"]
        assert query.type == "feature_type"
        assert query.properties == []
        assert "properties" not in query.to_dict()
        assert result.proposed == 1

    @pytest.mark.asyncio
    async def test_ambiguous_search_source_is_rejected(self, reconciliation_service, sample_entity_spec, mock_core_project):
        sample_entity_spec.metadata.source = "sample"
        with (
            patch.object(reconciliation_service.project_service, "load_project"),
            patch("backend.app.services.reconciliation.service.ProjectMapper.to_core", return_value=mock_core_project),
            patch(
                "backend.app.services.reconciliation.service.MappingService.get_entity_mapping",
                return_value=MagicMock(local_key="site_code", public_id="site_id"),
            ),
            patch("backend.app.services.reconciliation.service.ReconciliationSourceResolver.get_resolver_cls_for_strategy") as get_resolver,
        ):

            def choose(strategy):
                rows = [{"site_code": "A", "site_name": "Same"}]
                if strategy == SourceStrategyType.ANOTHER_ENTITY:
                    rows *= 2
                return MagicMock(return_value=MagicMock(resolve=AsyncMock(return_value=rows)))

            get_resolver.side_effect = choose
            with pytest.raises(ValidationError, match="duplicate business keys"):
                await reconciliation_service.get_resolved_source_data("site-project", "site", sample_entity_spec)

    @pytest.mark.parametrize("header", ["version: '2.0'\n", ""])
    def test_old_catalog_is_ignored_but_invalid_future_is_rejected(self, reconciliation_service, tmp_path, header):
        filename = tmp_path / "old-reconciliation.yml"
        filename.write_text(f"{header}entities: {{site: {{site_code: {{mapping: []}}}}}}\n", encoding="utf-8")
        original = filename.read_bytes()
        assert reconciliation_service.catalog_manager.load_catalog("old", filename=filename).entities == {}
        assert filename.read_bytes() == original
        filename.write_text("version: '4.0'\nentities: {}\n", encoding="utf-8")
        newer = filename.read_bytes()
        with pytest.raises(ValidationError, match="Unsupported reconciliation catalog version"):
            reconciliation_service.catalog_manager.load_catalog("old", filename=filename)
        assert filename.read_bytes() == newer
        filename.write_text("version: [\n", encoding="utf-8")
        with pytest.raises(ValidationError, match="Malformed reconciliation catalog"):
            reconciliation_service.catalog_manager.load_catalog("old", filename=filename)

    @pytest.mark.asyncio
    async def test_old_catalog_rows_can_be_proposed_again(self, reconciliation_service, sample_entity_spec, mock_recon_client, tmp_path):
        project_dir = tmp_path / "old"
        project_dir.mkdir()
        catalog = project_dir / "shapeshifter.reconciliation.yml"
        catalog.write_text("version: '2.0'\nentities: {site: {site_name: {mapping: []}}}\n", encoding="utf-8")
        source = ResolvedSourceRows(rows=[{"site_code": "A", "site_name": "Same"}], local_key="site_code")
        mock_recon_client.reconcile_batch.return_value = {"q0": ReconciliationQueryResult(candidates=[])}
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            result = await reconciliation_service.auto_reconcile_entity("old", "site", "site_name", sample_entity_spec)
        assert result.total == result.proposed == result.unmatched == 1
        assert yaml.safe_load(catalog.read_text(encoding="utf-8"))["version"] == "3.0"
        assert reconciliation_service.catalog_manager.load_catalog("old").get("site", "site_name").links == []


class TestSpecificationManagement:
    """Tests for specification CRUD operations."""

    def test_list_specifications_empty(self, reconciliation_service: ReconciliationService, tmp_path):
        """Test listing specifications when config has no entities."""
        config = dto.EntityResolutionCatalog(version="3.0", service_url=RECONCILIATION_SERVICE_URL, entities={})

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(config.model_dump(exclude_none=True), f)

        specs = reconciliation_service.catalog_manager.list_entity_mappings("test")
        assert specs == []

    @patch("backend.app.services.reconciliation.mapping_manager.ProjectMapper.to_core")
    def test_list_specifications_multiple(
        self, mock_to_core, reconciliation_service: ReconciliationService, tmp_path, sample_entity_spec_dto
    ):
        """Test listing multiple specifications."""
        config = dto.EntityResolutionCatalog(
            version="3.0",
            service_url=RECONCILIATION_SERVICE_URL,
            entities={
                "site": {
                    "site_code": sample_entity_spec_dto,
                    "site_name": dto.EntityResolutionSet(
                        source="another_entity",
                        property_mappings={},
                        remote=dto.ReconciliationRemote(service_type="taxon"),
                        auto_accept_threshold=0.85,
                        review_threshold=0.60,
                        mapping=[
                            dto.ResolvedEntityPair(
                                local_key_value="SITE-1",
                                source_value="test",
                                status="accepted",
                                target_id=1,
                                confidence=0.9,
                                notes="Existing mapping",
                                created_by="user",
                                created_at="2024-01-01T00:00:00Z",
                                last_modified="2024-01-02T00:00:00Z",
                            ),
                            dto.ResolvedEntityPair(
                                local_key_value="SITE-2",
                                source_value="test2",
                                status="accepted",
                                target_id=2,
                                confidence=0.8,
                                notes="Another mapping",
                                created_by="user",
                                created_at="2024-01-03T00:00:00Z",
                                last_modified="2024-01-04T00:00:00Z",
                            ),
                        ],
                    ),
                },
                "sample": {
                    "sample_type": dto.EntityResolutionSet(
                        source=None,
                        property_mappings={"name": "type_name"},
                        remote=dto.ReconciliationRemote(service_type="location"),
                        auto_accept_threshold=0.90,
                        review_threshold=0.75,
                        mapping=[],
                    ),
                },
            },
        )

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(config.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.entities = {
            "site": {"keys": ["site_code"]},
            "sample": {"keys": ["sample_code"]},
        }
        project_service = MagicMock()
        project_service.load_project.return_value = mock_project
        reconciliation_service.project_service = project_service
        mock_core_project = MagicMock()
        mock_core_project.has_table.return_value = True
        mock_core_project.get_table = MagicMock(return_value=MagicMock(safe_keys=["site_code", "sample_code"]))
        mock_to_core.return_value = mock_core_project

        specs = reconciliation_service.catalog_manager.list_entity_mappings("test")

        assert len(specs) == 3
        # Check site.site_code
        site_code_spec = next(s for s in specs if s.entity_name == "site" and s.target_field == "site_code")
        assert site_code_spec.has_business_keys is True
        assert site_code_spec.mapping_count == 0
        assert site_code_spec.property_mapping_count == 2
        assert site_code_spec.remote.service_type == "site"

        # Check site.site_name
        site_name_spec = next(s for s in specs if s.entity_name == "site" and s.target_field == "site_name")
        assert site_name_spec.mapping_count == 2
        assert site_name_spec.property_mapping_count == 0
        assert site_name_spec.source == "another_entity"

        # Check sample.sample_type
        sample_spec = next(s for s in specs if s.entity_name == "sample")
        assert sample_spec.mapping_count == 0
        assert sample_spec.property_mapping_count == 1
        assert sample_spec.has_business_keys is True

    @patch("backend.app.services.reconciliation.mapping_manager.ProjectMapper")
    @patch("backend.app.services.reconciliation.service.ProjectService")
    def test_create_specification_success(
        self, mock_project_service, mock_mapper, reconciliation_service: ReconciliationService, tmp_path, catalog
    ):
        """Test creating new specification."""
        # Mock project service to return a project
        mock_project = MagicMock()
        mock_project.entities = {
            "site": {"keys": ["site_code"]},
            "sample": {"keys": ["sample_code"]},
        }
        mock_ps_instance = MagicMock()
        mock_ps_instance.load_project.return_value = mock_project
        mock_project_service.return_value = mock_ps_instance
        reconciliation_service.project_service = mock_ps_instance

        # Mock entity validation
        mock_core_project = MagicMock()
        mock_core_project.has_table.return_value = True
        mock_core_project.get_table = MagicMock(return_value=MagicMock(safe_keys=["sample_code"]))
        mock_mapper.to_core.return_value = mock_core_project

        # Save initial config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        # Create new spec
        new_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=None,
                property_mappings={"lat": "latitude"},
                remote=core.ResolutionTarget(service_type="location"),
                auto_accept_threshold=0.90,
                review_threshold=0.75,
            ),
            links=[],
        )

        updated_config = reconciliation_service.catalog_manager.create_entity_mapping("test", "sample", "sample_code", new_spec)

        assert "sample" in updated_config.entities
        assert "sample_code" in updated_config.entities["sample"]
        assert updated_config.entities["sample"]["sample_code"] == new_spec

    @patch("backend.app.services.reconciliation.mapping_manager.ProjectMapper")
    @patch("backend.app.services.reconciliation.service.ProjectService")
    def test_create_specification_duplicate(
        self, mock_project_service, mock_mapper, reconciliation_service: ReconciliationService, tmp_path, catalog
    ):
        """Test creating duplicate specification raises error."""
        # Mock project service
        mock_project = MagicMock()
        mock_project.entities = {"site": {"keys": ["site_code"]}}
        mock_ps_instance = MagicMock()
        mock_ps_instance.load_project.return_value = mock_project
        mock_project_service.return_value = mock_ps_instance
        reconciliation_service.project_service = mock_ps_instance

        mock_core_project = MagicMock()
        mock_core_project.has_table.return_value = True
        mock_core_project.get_table = MagicMock(return_value=MagicMock(safe_keys=["site_code"]))
        mock_mapper.to_core.return_value = mock_core_project

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        new_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=None,
                property_mappings={},
                remote=core.ResolutionTarget(service_type="site"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            ),
            links=[],
        )

        with pytest.raises(ResourceConflictError, match="already exists"):
            reconciliation_service.catalog_manager.create_entity_mapping("test", "site", "site_code", new_spec)

    @patch("backend.app.services.reconciliation.mapping_manager.ProjectMapper")
    @patch("backend.app.services.reconciliation.service.ProjectService")
    def test_create_specification_invalid_entity(self, mock_project_service, mock_mapper, reconciliation_service, tmp_path, catalog):
        """Test creating specification for non-existent entity raises error."""
        # Mock project service
        mock_project = MagicMock()
        mock_project.entities = {"site": {"keys": ["site_code"]}}
        mock_ps_instance = MagicMock()
        mock_ps_instance.load_project.return_value = mock_project
        mock_project_service.return_value = mock_ps_instance
        reconciliation_service.project_service = mock_ps_instance

        config_file = tmp_path / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        new_spec = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                source=None,
                property_mappings={},
                remote=core.ResolutionTarget(service_type="site"),
                auto_accept_threshold=0.95,
                review_threshold=0.70,
            ),
            links=[],
        )

        with pytest.raises(ValidationError, match="Entity 'invalid_entity' does not exist"):
            reconciliation_service.catalog_manager.create_entity_mapping("test", "invalid_entity", "some_field", new_spec)

    @patch("backend.app.services.reconciliation.mapping_manager.ProjectMapper.to_core")
    def test_update_specification_success(self, mock_to_core, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test updating specification preserves mapping."""
        # Add mapping to original spec
        catalog.entities["site"]["site_code"].mapping = [
            dto.ResolvedEntityPair(
                local_key_value="SITE001",
                source_value="SITE001",
                status="accepted",
                target_id=100,
                confidence=0.95,
                notes="Existing mapping",
                created_by="user",
                created_at="2024-01-01T00:00:00Z",
                last_modified="2024-01-02T00:00:00Z",
            )
        ]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.entities = {"site": {"keys": ["site_code"]}}
        project_service = MagicMock()
        project_service.load_project.return_value = mock_project
        reconciliation_service.project_service = project_service
        mock_core_project = MagicMock()
        mock_core_project.has_table.return_value = True
        mock_core_project.get_table = MagicMock(return_value=MagicMock(safe_keys=["site_code"]))
        mock_to_core.return_value = mock_core_project

        # Update thresholds and property mappings
        updated_config: core.EntityResolutionCatalog = reconciliation_service.catalog_manager.update_entity_mapping(
            project_name="test",
            entity_name="site",
            target_field="site_code",
            source="another_entity",
            property_mappings={"lat": "latitude"},
            remote=core.ResolutionTarget(service_type="site"),
            auto_accept_threshold=0.80,
            review_threshold=0.60,
        )

        mapping: core.EntityResolutionSet = updated_config.entities["site"]["site_code"]
        assert mapping.metadata.auto_accept_threshold == 0.80
        assert mapping.metadata.review_threshold == 0.60
        assert mapping.metadata.source == "another_entity"
        assert mapping.metadata.property_mappings == {"lat": "latitude"}
        # Links should be preserved
        assert len(mapping.links) == 1
        assert mapping.links[0].source_value == "SITE001"

    def test_update_specification_not_found(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test updating non-existent specification raises error."""
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        with pytest.raises(ResourceNotFoundError, match="not found"):
            reconciliation_service.catalog_manager.update_entity_mapping(
                project_name="test",
                entity_name="site",
                target_field="nonexistent_field",
                source=None,
                property_mappings={},
                remote=core.ResolutionTarget(service_type="site"),
                auto_accept_threshold=0.90,
                review_threshold=0.70,
            )

    def test_delete_specification_success(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test deleting specification without mappings."""
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.filename = None
        with patch.object(reconciliation_service.project_service, "load_project", return_value=mock_project):
            updated_config, removed_links, removed_approvals, removed_aliases = reconciliation_service.delete_specification(
                "test", "site", "site_code", force=False
            )

        assert "site_code" not in updated_config.entities.get("site", {})
        assert removed_links == 0
        assert removed_approvals == 0
        assert removed_aliases == 0

    def test_delete_specification_with_mappings_no_force(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test deleting specification with mappings raises error without force."""
        catalog.entities["site"]["site_code"].mapping = [
            dto.ResolvedEntityPair(
                local_key_value="SITE001",
                source_value="SITE001",
                status="accepted",
                target_id=100,
                confidence=0.95,
                notes="Existing mapping",
                created_by="user",
                created_at="2024-01-01T00:00:00Z",
                last_modified="2024-01-02T00:00:00Z",
            )
        ]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.filename = None
        with patch.object(reconciliation_service.project_service, "load_project", return_value=mock_project):
            with pytest.raises(ValidationError, match="Cannot delete existing mapping.*from catalog"):
                reconciliation_service.delete_specification("test", "site", "site_code", force=False)

    def test_delete_specification_with_mappings_force(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test force deleting specification with mappings succeeds."""
        catalog.entities["site"]["site_code"].mapping = [
            dto.ResolvedEntityPair(
                local_key_value="SITE001",
                source_value="SITE001",
                status="accepted",
                target_id=100,
                confidence=0.95,
                notes="Existing mapping",
                created_by="user",
                created_at="2024-01-01T00:00:00Z",
                last_modified="2024-01-02T00:00:00Z",
            ),
            dto.ResolvedEntityPair(
                local_key_value="SITE002",
                source_value="SITE002",
                status="accepted",
                target_id=101,
                confidence=0.90,
                notes="Another mapping",
                created_by="user",
                created_at="2024-01-03T00:00:00Z",
                last_modified="2024-01-04T00:00:00Z",
            ),
        ]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.filename = None
        with patch.object(reconciliation_service.project_service, "load_project", return_value=mock_project):
            updated_config, removed_links, removed_approvals, removed_aliases = reconciliation_service.delete_specification(
                "test", "site", "site_code", force=True
            )

        assert "site_code" not in updated_config.entities.get("site", {})
        assert removed_links == 0
        assert removed_approvals == 0
        assert removed_aliases == 0

    def test_delete_specification_not_found(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test deleting non-existent specification raises error."""
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.filename = None
        with patch.object(reconciliation_service.project_service, "load_project", return_value=mock_project):
            with pytest.raises(ResourceNotFoundError, match="not found"):
                reconciliation_service.delete_specification("test", "site", "nonexistent_field")

    def test_delete_last_specification_removes_entity(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test deleting last specification removes entity from config."""
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        mock_project = MagicMock()
        mock_project.filename = None
        with patch.object(reconciliation_service.project_service, "load_project", return_value=mock_project):
            updated_config, _, _, _ = reconciliation_service.delete_specification("test", "site", "site_code")

        # Entity should be removed entirely
        assert "site" not in updated_config.entities

    @staticmethod
    def _fields_preview(*names: str) -> MagicMock:
        """Returns a preview result without rows whose column list holds the given names."""
        preview = MagicMock()
        preview.rows = []
        preview.columns = [MagicMock(name=name) for name in names]
        return preview

    @staticmethod
    def _shapeshift_service(project: ShapeShiftProject, preview: MagicMock | Exception) -> MagicMock:
        """Returns a shapeshift service stand-in whose project cache returns `project`."""
        service = MagicMock()
        service.project_cache.get_project = AsyncMock(return_value=project)
        if isinstance(preview, Exception):
            service.preview_entity = AsyncMock(side_effect=preview)
        else:
            service.preview_entity = AsyncMock(return_value=preview)
        return service

    @pytest.mark.asyncio
    async def test_get_available_target_fields_success(self, reconciliation_service: ReconciliationService):
        """Returns the column names of a one-row preview."""
        project = ShapeShiftProject(cfg={"entities": {}})
        ss_service = self._shapeshift_service(project, self._fields_preview("site_code", "site_name", "latitude", "longitude"))
        reconciliation_service.shapeshift_service = ss_service

        fields = await reconciliation_service.get_available_target_fields("test", "site")

        assert fields == ["site_code", "site_name", "latitude", "longitude"]
        ss_service.preview_entity.assert_awaited_once_with("test", "site", limit=1)

    @pytest.mark.asyncio
    async def test_get_available_target_fields_reuses_fields_for_same_project(self, reconciliation_service: ReconciliationService):
        """A second lookup for the same loaded project does not run the preview again."""
        project = ShapeShiftProject(cfg={"entities": {}})
        ss_service = self._shapeshift_service(project, self._fields_preview("site_code"))
        reconciliation_service.shapeshift_service = ss_service

        first = await reconciliation_service.get_available_target_fields("test", "site")
        first.append("changed_by_caller")
        second = await reconciliation_service.get_available_target_fields("test", "site")

        assert second == ["site_code"]
        assert ss_service.preview_entity.await_count == 1

    @pytest.mark.asyncio
    async def test_get_available_target_fields_reruns_preview_after_project_reload(self, reconciliation_service: ReconciliationService):
        """A reloaded project, after a configuration change, gets its fields from a new preview."""
        old_project = ShapeShiftProject(cfg={"entities": {}})
        new_project = ShapeShiftProject(cfg={"entities": {}})
        ss_service = self._shapeshift_service(old_project, self._fields_preview("site_code"))
        reconciliation_service.shapeshift_service = ss_service
        await reconciliation_service.get_available_target_fields("test", "site")

        ss_service.project_cache.get_project = AsyncMock(return_value=new_project)
        ss_service.preview_entity = AsyncMock(return_value=self._fields_preview("site_code", "site_name"))

        assert await reconciliation_service.get_available_target_fields("test", "site") == ["site_code", "site_name"]
        ss_service.preview_entity.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_available_target_fields_does_not_store_failures(self, reconciliation_service: ReconciliationService):
        """A failed preview raises NotFoundError and the next lookup tries the preview again."""
        project = ShapeShiftProject(cfg={"entities": {}})
        ss_service = self._shapeshift_service(project, RuntimeError("source unavailable"))
        reconciliation_service.shapeshift_service = ss_service

        with pytest.raises(NotFoundError):
            await reconciliation_service.get_available_target_fields("test", "site")

        ss_service.preview_entity = AsyncMock(return_value=self._fields_preview("site_code"))
        assert await reconciliation_service.get_available_target_fields("test", "site") == ["site_code"]

    def test_get_mapping_count_success(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test getting mapping count."""
        catalog.entities["site"]["site_code"].mapping = [
            dto.ResolvedEntityPair(
                local_key_value="SITE001",
                source_value="SITE001",
                status="accepted",
                target_id=100,
                confidence=0.99,
                notes="Test note",
                created_by="user1",
                created_at="2024-01-01T00:00:00Z",
                last_modified="2024-01-02T00:00:00Z",
            ),
            dto.ResolvedEntityPair(
                local_key_value="SITE002",
                source_value="SITE002",
                status="accepted",
                target_id=101,
                confidence=0.95,
                notes="Test note 2",
                created_by="user2",
                created_at="2024-01-03T00:00:00Z",
                last_modified="2024-01-04T00:00:00Z",
            ),
            dto.ResolvedEntityPair(
                local_key_value="SITE003",
                source_value="SITE003",
                status="local-only",
                target_id=None,
                confidence=None,
                notes="Local only",
                created_by="user3",
                created_at="2024-01-05T00:00:00Z",
                last_modified="2024-01-06T00:00:00Z",
            ),
        ]

        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        count: int = reconciliation_service.get_mapping_count("test", "site", "site_code")

        assert count == 3

    def test_get_mapping_count_not_found(self, reconciliation_service: ReconciliationService, tmp_path, catalog):
        """Test getting mapping count for non-existent specification."""
        # Create config in nested structure
        project_dir = tmp_path / "test"
        project_dir.mkdir(exist_ok=True)
        config_file = project_dir / "shapeshifter.reconciliation.yml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(catalog.model_dump(exclude_none=True), f)

        with pytest.raises(NotFoundError, match="not found"):
            reconciliation_service.get_mapping_count("test", "site", "nonexistent_field")


class TestCatalogWriteSerialization:
    """Every catalog read-modify-write runs inside the project lock."""

    def test_create_specification_holds_the_project_lock(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        lock = ProjectService._get_lock("lock-project")
        observed: list[bool] = []

        def create(project_name, entity_name, target_field, entity_mapping):
            observed.append(lock.locked())
            return core.EntityResolutionCatalog(version="3.0", service_url="http://localhost:8000")

        with patch.object(EntityMappingManager, "create_entity_mapping", side_effect=create):
            reconciliation_service.create_specification("lock-project", "site", "site_name", sample_entity_spec)

        assert observed == [True]

    def test_update_specification_holds_the_project_lock(self, reconciliation_service: ReconciliationService):
        lock = ProjectService._get_lock("lock-project")
        observed: list[bool] = []

        def update(*_args, **_kwargs):
            observed.append(lock.locked())
            return core.EntityResolutionCatalog(version="3.0", service_url="http://localhost:8000")

        with patch.object(EntityMappingManager, "update_entity_mapping", side_effect=update):
            reconciliation_service.update_specification(
                "lock-project",
                "site",
                "site_name",
                None,
                {},
                core.ResolutionTarget(service_type="site"),
                0.9,
                0.7,
            )

        assert observed == [True]

    @pytest.mark.asyncio
    async def test_threshold_only_matching_write_holds_the_project_lock(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        sample_entity_spec.metadata.remote.service_type = None
        existing = core.EntityResolutionSet(
            metadata=core.EntityResolutionMetadata(
                remote=core.ResolutionTarget(service_type=None), auto_accept_threshold=0.5, review_threshold=0.5
            )
        )
        reconciliation_service.catalog_manager.save_catalog(
            "editing",
            core.EntityResolutionCatalog(version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": existing}}),
        )
        lock = ProjectService._get_lock("editing")
        observed: list[bool] = []
        original_save = EntityMappingManager.save_catalog

        def save(self, project_name, catalog, filename=None):
            if project_name == "editing":
                observed.append(lock.locked())
            return original_save(self, project_name, catalog, filename)

        with patch.object(EntityMappingManager, "save_catalog", save):
            await reconciliation_service.auto_reconcile_entity("editing", "site", "site_name", sample_entity_spec)

        assert observed == [True]


class TestCanonicalValue:
    """The changed-row check must agree across the preview JSON round trip."""

    @staticmethod
    def _wire(value: object) -> object:
        """Return the value exactly as the preview endpoint sends it to the browser."""
        preview = PreviewResult(
            entity_name="site",
            rows=[{"column": value}],
            columns=[],
            total_rows_in_preview=1,
            estimated_total_rows=1,
            execution_time_ms=0,
            has_dependencies=False,
            dependencies_loaded=[],
            cache_hit=False,
            validation_issues=[],
        )
        return preview.model_dump(mode="json")["rows"][0]["column"]

    @pytest.mark.parametrize(
        "value",
        [
            date(2020, 1, 1),
            datetime(2020, 1, 1, 10, 30),
            datetime(2020, 1, 1, 10, 30, tzinfo=timezone.utc),
            time(10, 30),
            timedelta(days=1, hours=2),
        ],
        ids=["date", "datetime", "utc-datetime", "time", "timedelta"],
    )
    def test_temporal_values_survive_the_preview_round_trip(self, value: object):
        """A native date or duration compares equal to the string the browser receives."""
        assert _canonical_value(value) == _canonical_value(self._wire(value))

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
    def test_non_finite_floats_compare_equal_to_json_null(self, value: float):
        """The preview sends every non-finite float as null."""
        assert _canonical_value(value) == _canonical_value(self._wire(value)) == "null"


class TestDecisionBatchService:
    """Service-level checks for the atomic batch save."""

    @pytest.mark.asyncio
    async def test_batch_resolves_source_rows_once_with_fresh_data(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        reconciliation_service.catalog_manager.save_catalog(
            "batch",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        source = ResolvedSourceRows(
            local_key="site_code", rows=[{"site_code": "A", "site_name": "Same"}, {"site_code": "B", "site_name": "Same"}]
        )
        drafts = [
            DecisionDraft(
                local_key_value="A",
                displayed_values={"site_name": "Same"},
                status="accepted",
                target_id=101,
                candidate_id="https://w3id.org/sead/id/site/101",
            ),
            DecisionDraft(
                local_key_value="B",
                displayed_values={"site_name": "Same"},
                status="accepted",
                target_id=102,
                candidate_id="https://w3id.org/sead/id/site/102",
            ),
        ]
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)) as resolve:
            result = await reconciliation_service.save_decision_batch("batch", "site", "site_name", drafts)

        resolve.assert_awaited_once()
        assert resolve.await_args is not None and resolve.await_args.kwargs["fresh"] is True
        assert [item.local_key_value for item in result.saved] == ["A", "B"]
        assert result.counts.accepted == 2
        assert result.counts.local_only == 0

        saved = {
            decision.local_key_value: decision
            for decision in reconciliation_service.catalog_manager.load_catalog("batch").get("site", "site_name").links
        }
        assert saved["A"].status == core.DecisionStatus.ACCEPTED
        assert saved["A"].source_value == "Same"
        assert saved["B"].target_id == 102

    @pytest.mark.asyncio
    async def test_batch_accepts_an_unchanged_datetime_column(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        """A timestamp the browser echoes back as text is not a changed row."""
        reconciliation_service.catalog_manager.save_catalog(
            "batch",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[
                {
                    "site_code": "A",
                    "site_name": "Same",
                    "observed_at": datetime(2020, 1, 1, 10, 30, tzinfo=timezone.utc),
                }
            ],
        )
        drafts = [
            DecisionDraft(
                local_key_value="A",
                displayed_values={"site_name": "Same", "observed_at": "2020-01-01T10:30:00Z"},
                status="accepted",
                target_id=101,
                candidate_id="https://w3id.org/sead/id/site/101",
            )
        ]

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            result = await reconciliation_service.save_decision_batch("batch", "site", "site_name", drafts)

        assert [item.local_key_value for item in result.saved] == ["A"]

    @pytest.mark.asyncio
    async def test_batch_rejects_a_datetime_column_that_really_changed(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        """A different timestamp still rejects the batch as a changed row."""
        reconciliation_service.catalog_manager.save_catalog(
            "batch",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[
                {
                    "site_code": "A",
                    "site_name": "Same",
                    "observed_at": datetime(2020, 1, 2, 10, 30, tzinfo=timezone.utc),
                }
            ],
        )
        drafts = [
            DecisionDraft(
                local_key_value="A",
                displayed_values={"site_name": "Same", "observed_at": "2020-01-01T10:30:00Z"},
                status="accepted",
                target_id=101,
                candidate_id="https://w3id.org/sead/id/site/101",
            )
        ]

        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            with pytest.raises(ValidationError) as excinfo:
                await reconciliation_service.save_decision_batch("batch", "site", "site_name", drafts)

        assert {issue["code"] for issue in (excinfo.value.issues or [])} == {"row_changed"}

    @staticmethod
    def _source_with_bad_rows() -> ResolvedSourceRows:
        """Valid rows A and B, a row without a key, a repeated key C and a source error on D."""
        keys = ["A", "B", None, "C", "C", "D"]
        return ResolvedSourceRows(
            local_key="site_code",
            rows=[{"site_code": key, "site_name": "Same"} for key in keys],
            errors=[ReconciliationRowError(row_index=5, local_key_value="D", message="Search source row is missing")],
        )

    @staticmethod
    def _rejected(*keys: str) -> list[DecisionDraft]:
        return [DecisionDraft(local_key_value=key, displayed_values={"site_name": "Same"}, status="rejected") for key in keys]

    @pytest.mark.asyncio
    async def test_batch_saves_valid_keys_when_other_rows_are_bad(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        reconciliation_service.catalog_manager.save_catalog(
            "batch",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        source = AsyncMock(return_value=self._source_with_bad_rows())

        with patch.object(reconciliation_service, "get_resolved_source_data", new=source):
            result = await reconciliation_service.save_decision_batch("batch", "site", "site_name", self._rejected("A", "B"))

        assert [item.local_key_value for item in result.saved] == ["A", "B"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "key, code, row_index",
        [("C", "duplicate_source_key", None), ("D", "source_row_error", 5), ("Z", "row_not_found", None)],
    )
    async def test_batch_names_a_bad_submitted_key_and_saves_nothing(
        self, key, code, row_index, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        reconciliation_service.catalog_manager.save_catalog(
            "batch",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        before = reconciliation_service.catalog_manager.load_catalog("batch").get("site", "site_name").links
        source = AsyncMock(return_value=self._source_with_bad_rows())

        with patch.object(reconciliation_service, "get_resolved_source_data", new=source):
            with pytest.raises(ValidationError) as excinfo:
                await reconciliation_service.save_decision_batch("batch", "site", "site_name", self._rejected("A", key))

        issues = excinfo.value.issues or []
        assert [(issue["local_key_value"], issue["code"], issue["row_index"]) for issue in issues] == [(key, code, row_index)]
        if key == "D":
            assert "Search source row is missing" in issues[0]["message"]
        assert reconciliation_service.catalog_manager.load_catalog("batch").get("site", "site_name").links == before

    @pytest.mark.asyncio
    async def test_batch_rejects_a_source_that_cannot_be_resolved(
        self, reconciliation_service: ReconciliationService, sample_entity_spec: core.EntityResolutionSet
    ):
        reconciliation_service.catalog_manager.save_catalog(
            "batch",
            core.EntityResolutionCatalog(
                version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": sample_entity_spec}}
            ),
        )
        source = AsyncMock(side_effect=ValidationError("Source is unavailable"))

        with patch.object(reconciliation_service, "get_resolved_source_data", new=source):
            with pytest.raises(ValidationError) as excinfo:
                await reconciliation_service.save_decision_batch("batch", "site", "site_name", self._rejected("A"))

        assert [issue["code"] for issue in (excinfo.value.issues or [])] == ["source_resolution_failed"]


class TestReviewWithoutCatalogEntry:
    """Rows without a catalog entry can be searched, previewed and saved."""

    CANDIDATE_URI = "https://w3id.org/sead/id/site/101"

    @staticmethod
    def _save_spec(service: ReconciliationService, spec: core.EntityResolutionSet) -> None:
        service.catalog_manager.save_catalog(
            "bare",
            core.EntityResolutionCatalog(version="3.0", service_url="http://localhost:8000", entities={"site": {"site_name": spec}}),
        )

    @staticmethod
    def _source(*keys: str) -> ResolvedSourceRows:
        return ResolvedSourceRows(local_key="site_code", rows=[{"site_code": key, "site_name": f"Name {key}"} for key in keys])

    def _cache_candidate(self, service: ReconciliationService, key: str) -> None:
        candidate = core.ResolutionCandidate(id=self.CANDIDATE_URI, name="Original", score=70.0)
        service.catalog_manager.candidate_cache("bare").replace("site", "site_name", {key: [candidate]})

    @pytest.mark.asyncio
    async def test_preview_keeps_source_columns_separate_from_translation(
        self, reconciliation_service, sample_entity_spec, mock_recon_client
    ):
        self._save_spec(reconciliation_service, sample_entity_spec)
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[
                {"site_code": "A", "site_name": "härd", "translation": "source translation", "reconciliation_metadata": "source metadata"}
            ],
        )
        translation = ReconciliationTranslation(source_language="sv", target_language="en", terms=["hearth"])
        mock_recon_client.reconcile_batch.return_value = {"q0": ReconciliationQueryResult(candidates=[], translation=translation)}

        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None),
        ):
            before = (await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name"))[0]
            assert before["translation"] == "source translation"
            assert before["reconciliation_metadata"]["source_value"] == "source metadata"
            await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            after = (await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name"))[0]

        assert after["translation"] == "source translation"
        assert after["reconciliation_metadata"] == {"source_value": "source metadata", "translation": translation.model_dump()}

    @pytest.mark.asyncio
    async def test_manual_decision_hides_cached_omission_after_reload_and_rerun(
        self, reconciliation_service, sample_entity_spec, mock_recon_client
    ):
        self._save_spec(reconciliation_service, sample_entity_spec)
        mock_recon_client.reconcile_batch.return_value = {}
        source = self._source("A")
        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None),
        ):
            await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            before = (await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name"))[0]
            assert before["errors"] == ["Matching service omitted query result"]
            await reconciliation_service.save_decision_batch(
                "bare", "site", "site_name", [DecisionDraft(local_key_value="A", status="rejected")]
            )
            after = (await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name"))[0]
            await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            rerun = (await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name"))[0]

        assert (after["status"], after["errors"]) == ("rejected", [])
        assert (rerun["status"], rerun["errors"]) == ("rejected", [])

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", [core.DecisionStatus.ACCEPTED, core.DecisionStatus.REJECTED, core.DecisionStatus.LOCAL_ONLY])
    async def test_decided_row_still_reports_source_errors(self, status, reconciliation_service, sample_entity_spec, mock_recon_client):
        self._save_spec(reconciliation_service, sample_entity_spec)
        source = self._source("A")
        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None),
        ):
            mock_recon_client.reconcile_batch.return_value = {}
            await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            await reconciliation_service.update_mapping(
                "bare",
                "site",
                "site_name",
                "A",
                status,
                101 if status == core.DecisionStatus.ACCEPTED else None,
                candidate_id=self.CANDIDATE_URI if status == core.DecisionStatus.ACCEPTED else None,
            )
            source.errors.append(ReconciliationRowError(row_index=0, message="Source error"))
            preview = (await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name"))[0]

        assert preview["status"] == status.value
        assert preview["errors"] == ["Source error"]

    @pytest.mark.asyncio
    async def test_grouped_child_hides_cached_omission(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        self._save_spec(reconciliation_service, sample_entity_spec)
        source = self._source("A", "B")
        mock_recon_client.reconcile_batch.return_value = {}
        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None),
        ):
            await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            sample_entity_spec.group("A", "B")
            self._save_spec(reconciliation_service, sample_entity_spec)
            rows = {
                row["local_key_value"]: row for row in await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name")
            }

        assert rows["A"]["errors"] == ["Matching service omitted query result"]
        assert rows["B"]["parent_key"] == "A"
        assert rows["B"]["errors"] == []

    @pytest.mark.asyncio
    async def test_translations_and_omissions_survive_reload_and_successful_rerun(
        self, reconciliation_service, sample_entity_spec, mock_recon_client
    ):
        sample_entity_spec.links = [
            core.ResolvedEntityPair(local_key_value="D", source_value="Name D", status=core.DecisionStatus.REJECTED, notes="keep")
        ]
        self._save_spec(reconciliation_service, sample_entity_spec)
        self._cache_candidate(reconciliation_service, "C")
        self._cache_candidate(reconciliation_service, "D")
        translation = ReconciliationTranslation(source_language="sv", target_language="en", terms=["hearth", "fireplace"])
        candidate = dto.ReconciliationCandidate(id=self.CANDIDATE_URI, name="Hearth", score=85, match=False, matched_term="hearth")
        mock_recon_client.reconcile_batch.return_value = {
            "q0": ReconciliationQueryResult(candidates=[candidate], translation=translation),
            "q1": ReconciliationQueryResult(candidates=[], translation=translation),
        }
        source = self._source("A", "B", "C", "D")
        reopened = ReconciliationService(config_dir=reconciliation_service.config_dir, reconciliation_client=mock_recon_client)
        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch.object(reopened, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            patch.object(reopened, "_resolve_curation_target_model", return_value=None),
        ):
            result = await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            preview = await reopened.get_reconciliation_preview("bare", "site", "site_name")
            rows = {row["local_key_value"]: row for row in preview}
            assert (result.proposed, result.unmatched, result.total) == (2, 1, 4)
            assert [(error.local_key_value, error.message) for error in result.errors] == [("C", "Matching service omitted query result")]
            assert rows["A"]["candidates"][0]["matched_term"] == "hearth"
            assert rows["A"]["reconciliation_metadata"]["translation"] == translation.model_dump()
            assert rows["B"]["candidates"] == [] and rows["B"]["reconciliation_metadata"]["translation"] == translation.model_dump()
            assert rows["C"]["candidates"] == [] and rows["C"]["errors"] == ["Matching service omitted query result"]
            assert "reconciliation_metadata" not in rows["C"]
            assert rows["D"]["status"] == "rejected" and rows["D"]["notes"] == "keep"
            assert rows["D"]["candidates"][0]["name"] == "Original"

            mock_recon_client.reconcile_batch.return_value = {f"q{index}": ReconciliationQueryResult(candidates=[]) for index in range(3)}
            await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            rerun = {row["local_key_value"]: row for row in await reopened.get_reconciliation_preview("bare", "site", "site_name")}
            assert all("reconciliation_metadata" not in rerun[key] for key in ("A", "B", "C"))
            assert rerun["C"]["errors"] == []

    @pytest.mark.asyncio
    async def test_later_batch_failure_does_not_save_partial_results(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        self._save_spec(reconciliation_service, sample_entity_spec)
        self._cache_candidate(reconciliation_service, "A")
        cache_path = reconciliation_service.catalog_manager.candidate_cache("bare").path("site", "site_name")
        before = cache_path.read_bytes()
        catalog_before = reconciliation_service.catalog_manager.load_catalog("bare")
        source = self._source("A", *(f"K{index}" for index in range(50)))
        first = {f"q{index}": ReconciliationQueryResult(candidates=[]) for index in range(50)}
        mock_recon_client.reconcile_batch.side_effect = [first, httpx.ReadTimeout("matching timed out")]
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            with pytest.raises(httpx.ReadTimeout):
                await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
        assert cache_path.read_bytes() == before
        assert reconciliation_service.catalog_manager.load_catalog("bare") == catalog_before

    @pytest.mark.asyncio
    async def test_search_keeps_a_noted_proposal(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        sample_entity_spec.links = [core.ResolvedEntityPair(local_key_value="A", source_value="Old", notes="check spelling")]
        self._save_spec(reconciliation_service, sample_entity_spec)
        mock_recon_client.reconcile_batch.return_value = {
            "q0": ReconciliationQueryResult(candidates=[dto.ReconciliationCandidate(id="new", name="New", score=100.0)])
        }
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=self._source("A"))):
            result = await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)

        entry = reconciliation_service.catalog_manager.load_catalog("bare").get("site", "site_name").get("A")
        assert result.proposed == 1
        assert (entry.status, entry.notes, entry.source_value) == (core.DecisionStatus.PROPOSED, "check spelling", "Name A")

    @pytest.mark.asyncio
    async def test_searched_row_without_candidates_is_unresolved(self, reconciliation_service, sample_entity_spec, mock_recon_client):
        self._save_spec(reconciliation_service, sample_entity_spec)
        mock_recon_client.reconcile_batch.return_value = {"q0": ReconciliationQueryResult(candidates=[])}
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=self._source("A"))):
            result = await reconciliation_service.auto_reconcile_entity("bare", "site", "site_name", sample_entity_spec)
            with patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None):
                preview = await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name")

        assert result.proposed == result.unmatched == 1
        assert reconciliation_service.catalog_manager.load_catalog("bare").get("site", "site_name").links == []
        assert [(row["status"], row["notes"], row["candidates"]) for row in preview] == [(None, "", [])]

    @pytest.mark.asyncio
    async def test_accept_without_entry_saves_source_value_and_confidence(self, reconciliation_service, sample_entity_spec):
        self._save_spec(reconciliation_service, sample_entity_spec)
        self._cache_candidate(reconciliation_service, "A")
        source = AsyncMock(return_value=self._source("A"))
        with patch.object(reconciliation_service, "get_resolved_source_data", new=source):
            await reconciliation_service.update_mapping(
                "bare", "site", "site_name", "A", core.DecisionStatus.ACCEPTED, 101, "seen", candidate_id=self.CANDIDATE_URI
            )

        assert source.await_args.kwargs.get("fresh", False) is False
        entry = reconciliation_service.catalog_manager.load_catalog("bare").get("site", "site_name").get("A")
        assert (entry.source_value, entry.confidence, entry.notes, entry.target_id) == ("Name A", 0.7, "seen", 101)
        assert entry.created_at is not None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", [core.DecisionStatus.LOCAL_ONLY, core.DecisionStatus.REJECTED])
    async def test_decision_without_entry_or_candidates(self, status, reconciliation_service, sample_entity_spec):
        self._save_spec(reconciliation_service, sample_entity_spec)
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=self._source("A"))):
            await reconciliation_service.update_mapping("bare", "site", "site_name", "A", status, None)

        entry = reconciliation_service.catalog_manager.load_catalog("bare").get("site", "site_name").get("A")
        assert (entry.status, entry.source_value, entry.confidence) == (status, "Name A", None)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("batch", [False, True], ids=["single", "batch"])
    async def test_save_for_a_row_with_a_null_label_leaves_a_loadable_catalog(self, batch, reconciliation_service, sample_entity_spec):
        self._save_spec(reconciliation_service, sample_entity_spec)
        source = ResolvedSourceRows(local_key="site_code", rows=[{"site_code": "A", "site_name": None}])
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            if batch:
                drafts = [DecisionDraft(local_key_value="A", status="accepted", target_id=101, candidate_id=self.CANDIDATE_URI)]
                await reconciliation_service.save_decision_batch("bare", "site", "site_name", drafts)
            else:
                await reconciliation_service.update_mapping("bare", "site", "site_name", "A", core.DecisionStatus.LOCAL_ONLY, None)

        entry = reconciliation_service.catalog_manager.load_catalog("bare").get("site", "site_name").get("A")
        expected = core.DecisionStatus.ACCEPTED if batch else core.DecisionStatus.LOCAL_ONLY
        assert (entry.status, entry.source_value) == (expected, None)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("keys", "row_errors", "key"),
        [
            (("A",), [], "MISSING"),
            (("A", "A"), [], "A"),
            (("A",), [ReconciliationRowError(row_index=0, local_key_value="A", message="No matching search-source row")], "A"),
        ],
        ids=["absent", "duplicated", "search-source-error"],
    )
    async def test_save_without_entry_requires_a_usable_source_row(
        self, keys, row_errors, key, reconciliation_service, sample_entity_spec, tmp_path
    ):
        self._save_spec(reconciliation_service, sample_entity_spec)
        path = tmp_path / "bare" / "shapeshifter.reconciliation.yml"
        original = path.read_bytes()
        source = self._source(*keys)
        source.errors = row_errors
        with (
            patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=source)),
            pytest.raises(BadRequestError, match=key),
        ):
            await reconciliation_service.update_mapping("bare", "site", "site_name", key, core.DecisionStatus.REJECTED, None)

        assert path.read_bytes() == original

    @pytest.mark.asyncio
    async def test_save_with_entry_resolves_no_source_rows(self, reconciliation_service, sample_entity_spec):
        sample_entity_spec.links = [core.ResolvedEntityPair(local_key_value="A", source_value="Kept", status=core.DecisionStatus.REJECTED)]
        self._save_spec(reconciliation_service, sample_entity_spec)
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock()) as source:
            await reconciliation_service.mark_as_unmatched("bare", "site", "site_name", "A")

        source.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_entry_deleted_during_save_asks_for_a_retry(self, reconciliation_service, sample_entity_spec, tmp_path):
        sample_entity_spec.links = [core.ResolvedEntityPair(local_key_value="A", source_value="Kept", status=core.DecisionStatus.REJECTED)]
        self._save_spec(reconciliation_service, sample_entity_spec)
        manager = reconciliation_service.catalog_manager
        first_read = manager.load_catalog("bare")
        reconciliation_service.delete_decision("bare", "site", "site_name", "A")
        path = tmp_path / "bare" / "shapeshifter.reconciliation.yml"
        original = path.read_bytes()
        with (
            patch.object(manager, "load_catalog_async", new=AsyncMock(return_value=first_read)),
            pytest.raises(BadRequestError, match="try again"),
        ):
            await reconciliation_service.update_mapping("bare", "site", "site_name", "A", core.DecisionStatus.LOCAL_ONLY, None)

        assert path.read_bytes() == original

    @pytest.mark.asyncio
    async def test_deleted_decision_returns_as_proposed(self, reconciliation_service, sample_entity_spec):
        sample_entity_spec.links = [
            core.ResolvedEntityPair(
                local_key_value="A",
                source_value="Name A",
                status=core.DecisionStatus.ACCEPTED,
                target_id=101,
                candidate_id=self.CANDIDATE_URI,
            )
        ]
        self._save_spec(reconciliation_service, sample_entity_spec)
        self._cache_candidate(reconciliation_service, "A")
        cache_path = reconciliation_service.catalog_manager.candidate_cache("bare").path("site", "site_name")
        cache_bytes = cache_path.read_bytes()

        reconciliation_service.delete_decision("bare", "site", "site_name", "A")
        with patch.object(reconciliation_service, "get_resolved_source_data", new=AsyncMock(return_value=self._source("A"))):
            with patch.object(reconciliation_service, "_resolve_curation_target_model", return_value=None):
                preview = await reconciliation_service.get_reconciliation_preview("bare", "site", "site_name")

        assert [(row["status"], row["target_id"], row["candidates"][0]["id"]) for row in preview] == [
            ("proposed", None, self.CANDIDATE_URI)
        ]
        assert cache_path.read_bytes() == cache_bytes
