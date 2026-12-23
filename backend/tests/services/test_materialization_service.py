"""Tests for materialization service."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock, patch

import pandas as pd
import pytest

from backend.app.exceptions import SchemaValidationError
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.project import Project
from backend.app.services.entity_values_service import EntityValuesService
from backend.app.services.materialization_service import (
    MaterializationError,
    MaterializationService,
)
from backend.app.services.project.entity_persistence_strategies import EntityPersistenceStrategyRegistry
from backend.app.services.project_service import ProjectService
from src.model import MaterializationConfig, ShapeShiftProject, TableConfig
from src.normalizer import ShapeShifter
from src.reconciliation.mapping_manager import MISSING_CONTENT_VERSION, MappingSnapshot
from src.reconciliation.mapping_model import EntityMapping, EntityType, Link, LinkSource, MappingCatalog, Metadata, encode_local_key
from src.specifications.materialize import CanMaterializeSpecification
from src.types.fixed_entity_types import FixedEntityTypeConvention

# pylint: disable=redefined-outer-name, unused-argument, protected-access


@pytest.fixture
def mock_project_service():
    """Create mock ProjectService."""
    return MagicMock(spec=ProjectService)


@pytest.fixture
def mock_api_project():
    """Create mock API Project."""
    project = MagicMock(spec=Project)
    project.entities = {
        "location": {
            "type": "source",
            "source": "locations.csv",
            "public_id": "location_id",
            "keys": ["location_name"],
        }
    }
    return project


@pytest.fixture
def mock_table_config():
    """Create mock TableConfig."""
    table = MagicMock(spec=TableConfig)
    table.entity_name = "location"
    table.public_id = "location_id"
    table.keys = ["location_name"]
    table.safe_keys = ["location_name"]
    table.is_materialized = False
    table.entity_cfg = {
        "type": "source",
        "source": "locations.csv",
        "public_id": "location_id",
        "keys": ["location_name"],
    }
    table.fixed_entity_type_conventions = []
    table.dependent_entities = Mock(return_value=[])
    return table


@pytest.fixture
def mock_materialized_table_config():
    """Create mock materialized TableConfig."""
    table = MagicMock(spec=TableConfig)
    table.entity_name = "location"
    table.public_id = "location_id"
    table.keys = ["location_name"]
    table.safe_keys = ["location_name"]
    table.is_materialized = True
    table.materialized = MaterializationConfig(
        data={
            "enabled": True,
            "source_state": {
                "type": "source",
                "source": "locations.csv",
                "public_id": "location_id",
                "keys": ["location_name"],
            },
            "materialized_at": "2026-03-05T12:00:00",
        }
    )
    table.dependent_entities = Mock(return_value=[])
    return table


@pytest.fixture
def mock_core_project(mock_table_config):
    """Create mock ShapeShiftProject."""
    project = MagicMock(spec=ShapeShiftProject)
    project.get_table = Mock(return_value=mock_table_config)
    return project


@pytest.fixture
def sample_dataframe():
    """Create sample DataFrame for testing."""
    return pd.DataFrame(
        {
            "location_id": [1, 2, 3],
            "location_name": ["Norway", "Sweden", "Denmark"],
            "country_code": ["NO", "SE", "DK"],
        }
    )


@pytest.fixture
def small_dataframe():
    """Create small DataFrame (below threshold)."""
    return pd.DataFrame({"id": [1, 2], "location_name": ["A", "B"]})


@pytest.fixture
def materialization_service(mock_project_service):
    """Create MaterializationService with mocked dependencies."""
    return MaterializationService(project_service=mock_project_service)


class TestMaterializeEntity:
    """Tests for materialize_entity method."""

    @pytest.mark.asyncio
    async def test_materialize_validation_failure(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config
    ):
        """Test materialization when validation fails."""
        mock_project_service.load_project.return_value = mock_api_project

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = False
        mock_spec.errors = ["Cannot materialize: entity has circular dependencies"]

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                result = await materialization_service.materialize_entity("test-project", "location", "parquet")

                assert not result.success
                assert result.entity_name == "location"
                assert len(result.errors) == 1
                assert "circular dependencies" in result.errors[0]

    @pytest.mark.asyncio
    async def test_materialize_inline_explicit(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config, sample_dataframe
    ):
        """Test materialization with explicit inline storage."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": sample_dataframe}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "inline")

                    assert result.success
                    assert result.entity_name == "location"
                    assert result.rows_materialized == 3
                    assert result.storage_format == "inline"
                    assert result.storage_file is None
                    mock_project_service.save_project.assert_called_once()

    @pytest.mark.asyncio
    async def test_materialize_inline_explicit_expectation_sidecar_is_not_evaluated(
        self,
        materialization_service,
        mock_project_service,
        mock_api_project,
        mock_core_project,
        mock_table_config,
        sample_dataframe,
        tmp_path,
        monkeypatch,
    ):
        """Materialization never evaluates full-run output expectations."""
        (tmp_path / "shapeshifter.expectations.yml").write_text(
            "expectations:\n  - name: location-count\n    entity: location\n    metric: row_count\n    equals: 99\n",
            encoding="utf-8",
        )
        mock_core_project.filename = str(tmp_path / "shapeshifter.yml")
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        def fail_evaluation(*_args, **_kwargs):
            raise AssertionError("Materialization must not evaluate output expectations")

        monkeypatch.setattr("src.output_expectations.evaluate_output_expectations", fail_evaluation)
        monkeypatch.setattr("src.workflow.evaluate_output_expectations", fail_evaluation)
        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True
        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": sample_dataframe}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "inline")

        assert result.success
        assert result.entity_name == "location"
        mock_project_service.save_project.assert_called_once()

    @pytest.mark.asyncio
    async def test_materialize_snapshots_api_form_into_source_state(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config, sample_dataframe
    ):
        """source_state must store the API form (relative filename + location), never the resolved absolute path."""
        # API form carries a relative filename plus location; the resolved Core config carries an
        # environment-absolute path. The frozen source_state must come from the API form.
        mock_api_project.entities["location"] = {
            "name": "location",
            "type": "csv",
            "public_id": "location_id",
            "keys": ["location_name"],
            "options": {"filename": "locations.csv", "location": "local"},
        }
        mock_table_config.entity_cfg = {
            "type": "csv",
            "public_id": "location_id",
            "keys": ["location_name"],
            "options": {"filename": "/app/projects/test-project/locations.csv"},
        }

        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": sample_dataframe}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "inline")

        assert result.success

        saved_entity = mock_project_service.save_project.call_args.args[0].entities["location"]
        source_state = saved_entity["materialized"]["source_state"]

        assert source_state["options"] == {"filename": "locations.csv", "location": "local"}
        assert "/app/projects" not in str(source_state)
        # 'name' is added by ProjectMapper.to_api_config but is not a YAML entity field.
        assert "name" not in source_state

    def test_create_materialized_entity_drops_api_only_name(self, materialization_service, mock_table_config, sample_dataframe):
        """The snapshot keeps API-form values but never the API-only 'name' key."""
        api_entity_cfg = {
            "name": "location",
            "type": "csv",
            "public_id": "location_id",
            "keys": ["location_name"],
            "options": {"filename": "locations.csv", "location": "local"},
        }

        new_config = materialization_service._create_materialized_entity(
            mock_table_config,
            sample_dataframe,
            values_inline=[[1, "Norway"]],
            source_entity_cfg=api_entity_cfg,
        )

        source_state = new_config["materialized"]["source_state"]
        assert "name" not in source_state
        assert source_state["options"] == {"filename": "locations.csv", "location": "local"}

        # The snapshot is detached from the captured API config.
        api_entity_cfg["options"]["filename"] = "rewritten.csv"
        assert source_state["options"]["filename"] == "locations.csv"

    @pytest.mark.asyncio
    async def test_materialize_auto_inline_small_dataset(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config, small_dataframe
    ):
        """Test materialization auto-switches to inline for small datasets."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": small_dataframe}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    # Request parquet but get inline due to small size
                    result = await materialization_service.materialize_entity("test-project", "location", "parquet")

                    assert result.success
                    assert result.storage_format == "inline"  # Auto-optimized
                    assert result.storage_file is None

    @pytest.mark.asyncio
    async def test_materialize_inline_serializes_nulls_and_infers_column_types(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config
    ):
        """Inline materialization should freeze pandas scalars as fixed-safe values and preserve non-default types."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        materialized_df = pd.DataFrame(
            {
                "location_id": pd.Series([1, 2], dtype="Int64"),
                "location_name": ["Norway", "Sweden"],
                "phase_rank": pd.Series([1, pd.NA], dtype="Int64"),
                "observed_on": [pd.Timestamp("2024-01-02"), pd.NaT],
                "enabled": [True, False],
                "score": pd.Series([1.5, pd.NA], dtype="Float64"),
            }
        )

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": materialized_df}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "inline")

        assert result.success

        saved_project = mock_project_service.save_project.call_args.args[0]
        saved_entity = saved_project.entities["location"]

        assert saved_entity["column_types"] == {
            "phase_rank": "int",
            "observed_on": "date",
            "enabled": "bool",
            "score": "float",
        }
        assert saved_entity["values"] == [
            [1, 1, "Norway", 1, "2024-01-02", True, 1.5],
            [2, 2, "Sweden", None, None, False, None],
        ]

    @pytest.mark.asyncio
    async def test_materialize_inline_avoids_redundant_column_types_when_project_convention_exists(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config
    ):
        """Materialization should keep YAML DRY when project conventions already cover a typed column."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()
        mock_table_config.fixed_entity_type_conventions = [FixedEntityTypeConvention(pattern="phase_*", type_name="int")]

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        materialized_df = pd.DataFrame(
            {
                "location_id": pd.Series([1, 2], dtype="Int64"),
                "location_name": ["Norway", "Sweden"],
                "phase_rank": pd.Series([1, pd.NA], dtype="Int64"),
                "observed_on": [pd.Timestamp("2024-01-02"), pd.NaT],
            }
        )

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": materialized_df}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "inline")

        assert result.success

        saved_project = mock_project_service.save_project.call_args.args[0]
        saved_entity = saved_project.entities["location"]

        assert saved_entity["column_types"] == {"observed_on": "date"}

    @pytest.mark.asyncio
    async def test_materialize_parquet_storage(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config, sample_dataframe
    ):
        """Test materialization with parquet storage."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        # Use larger dataset to avoid auto-inline
        large_df = pd.concat([sample_dataframe] * 10, ignore_index=True)
        mock_shapeshifter.table_store = {"location": large_df}

        mock_entity_values_service = MagicMock(spec=EntityValuesService)
        mock_entity_values_service.update_values.return_value = "test-project/materialized/location.parquet"

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    with patch.object(materialization_service, "entity_values_service", mock_entity_values_service):
                        result = await materialization_service.materialize_entity("test-project", "location", "parquet")

                        assert result.success
                        assert result.entity_name == "location"
                        assert result.rows_materialized == 30
                        assert result.storage_format == "parquet"
                    assert result.storage_file == "materialized/location.parquet"

        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        large_df = pd.concat([sample_dataframe] * 10, ignore_index=True)
        mock_shapeshifter.table_store = {"location": large_df}

        mock_entity_values_service = MagicMock(spec=EntityValuesService)
        mock_entity_values_service.update_values.return_value = "test-project/materialized/location.csv"

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    with patch.object(materialization_service, "entity_values_service", mock_entity_values_service):
                        result = await materialization_service.materialize_entity("test-project", "location", "csv")

                        assert result.success
                        assert result.storage_format == "csv"
                        mock_entity_values_service.update_values.assert_called_once()

    @pytest.mark.asyncio
    async def test_materialize_entity_not_in_results(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config
    ):
        """Test materialization when entity not found in normalization results."""
        mock_project_service.load_project.return_value = mock_api_project

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {}  # Empty results

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "parquet")

                    assert not result.success
                    assert "not found in normalization results" in result.errors[0]

    def test_normalize_materialized_dataframe_uses_injected_fixed_strategy(self, mock_project_service, mock_table_config):
        """MaterializationService should use the injected strategy registry for fixed normalization."""
        strategy = MagicMock()
        expected = pd.DataFrame({"system_id": [1], "location_id": [10], "location_name": ["A"]})
        strategy.normalize_materialized_dataframe.return_value = expected

        registry = MagicMock(spec=EntityPersistenceStrategyRegistry)
        registry.get_strategy_for_type.return_value = strategy

        service = MaterializationService(mock_project_service, persistence_strategy_registry=registry)
        source = pd.DataFrame({"location_name": ["A"]})

        result = service._normalize_materialized_dataframe(mock_table_config, source)

        registry.get_strategy_for_type.assert_called_once_with("fixed")
        strategy.normalize_materialized_dataframe.assert_called_once_with(
            "location",
            source,
            "location_id",
            ["location_name"],
        )
        assert result is expected

    @pytest.mark.asyncio
    async def test_materialize_missing_key_fails_without_saving(
        self, tmp_path, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config
    ):
        """Materialization should fail on a missing key before saving and leave persisted files unchanged."""
        project_dir = tmp_path / "test-project"
        project_dir.mkdir()
        project_yaml = project_dir / "shapeshifter.yml"
        project_yaml.write_text("metadata:\n  name: test-project\nentities: {}\n", encoding="utf-8")
        sidecar_path = project_dir / "materialized" / "location.csv"
        sidecar_path.parent.mkdir(parents=True)
        sidecar_path.write_text("system_id,location_id,country_code\n1,1,NO\n", encoding="utf-8")

        project_yaml_before = project_yaml.read_bytes()
        sidecar_before = sidecar_path.read_bytes()

        mock_project_service.load_project.return_value = mock_api_project
        # A real save would rewrite the project YAML; the missing key must prevent that write.
        mock_project_service.save_project = Mock(
            side_effect=lambda _project: project_yaml.write_text("rewritten by save", encoding="utf-8")
        )

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        mock_shapeshifter.table_store = {"location": pd.DataFrame({"location_id": [1], "country_code": ["NO"]})}

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    result = await materialization_service.materialize_entity("test-project", "location", "inline")

        assert not result.success
        assert any("does not produce" in error for error in result.errors)
        mock_project_service.save_project.assert_not_called()
        assert project_yaml.read_bytes() == project_yaml_before
        assert sidecar_path.read_bytes() == sidecar_before

    @pytest.mark.asyncio
    async def test_materialize_storage_failure(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config, sample_dataframe
    ):
        """Test materialization when storage fails."""
        mock_project_service.load_project.return_value = mock_api_project

        mock_spec = MagicMock(spec=CanMaterializeSpecification)
        mock_spec.is_satisfied_by.return_value = True

        mock_shapeshifter = MagicMock(spec=ShapeShifter)
        large_df = pd.concat([sample_dataframe] * 10, ignore_index=True)
        mock_shapeshifter.table_store = {"location": large_df}

        mock_entity_values_service = MagicMock(spec=EntityValuesService)
        mock_entity_values_service.update_values.side_effect = Exception("Storage failure")

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch("backend.app.services.materialization_service.CanMaterializeSpecification", return_value=mock_spec):
                with patch("backend.app.services.materialization_service.ShapeShifter", return_value=mock_shapeshifter):
                    with patch.object(materialization_service, "entity_values_service", mock_entity_values_service):
                        result = await materialization_service.materialize_entity("test-project", "location", "parquet")

                        assert not result.success
                        assert "Storage failure" in result.errors[0]


class TestUnmaterializeEntity:
    """Tests for unmaterialize_entity method."""

    @pytest.mark.asyncio
    async def test_unmaterialize_not_materialized(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_table_config
    ):
        """Test unmaterialization when entity is not materialized."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_table_config.is_materialized = False

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            result = await materialization_service.unmaterialize_entity("test-project", "location")

            assert not result.success
            assert "not materialized" in result.errors[0]

    @pytest.mark.asyncio
    async def test_unmaterialize_success(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_materialized_table_config
    ):
        """Test successful unmaterialization."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()

        mock_api_project.entities["location"] = {
            "type": "fixed",
            "values": "@load:materialized/location.parquet",
            "materialized": {
                "enabled": True,
                "source_state": {
                    "type": "source",
                    "source": "locations.csv",
                    "public_id": "location_id",
                    "keys": ["location_name"],
                },
            },
        }

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            result = await materialization_service.unmaterialize_entity("test-project", "location")

            assert result.success
            assert result.entity_name == "location"
            assert result.unmaterialized_entities == ["location"]
            mock_project_service.save_project.assert_called_once()

    @pytest.mark.asyncio
    async def test_unmaterialize_requires_cascade(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_materialized_table_config
    ):
        """Test unmaterialization fails when dependents exist without cascade."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "values": "@load:materialized/location.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {
                        "type": "source",
                        "source": "locations.csv",
                    },
                },
            },
            "site": {
                "type": "fixed",
                "values": "@load:materialized/site.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {
                        "type": "entity",
                        "source": "location",
                    },
                },
            },
            "sample": {
                "type": "fixed",
                "values": "@load:materialized/sample.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {
                        "type": "sql",
                        "depends_on": ["location"],
                    },
                },
            },
        }

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            result = await materialization_service.unmaterialize_entity("test-project", "location", cascade=False)

            assert not result.success
            assert result.requires_cascade
            assert "site" in result.affected_entities
            assert "sample" in result.affected_entities

    @pytest.mark.asyncio
    async def test_unmaterialize_cascade_success(
        self, materialization_service, mock_project_service, mock_api_project, mock_core_project, mock_materialized_table_config
    ):
        """Test successful cascade unmaterialization."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "values": "@load:materialized/location.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {
                        "type": "source",
                        "source": "locations.csv",
                    },
                },
            },
            "site": {
                "type": "fixed",
                "values": "@load:materialized/site.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {
                        "type": "entity",
                        "source": "location",
                    },
                },
            },
        }

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            result = await materialization_service.unmaterialize_entity("test-project", "location", cascade=True)

            assert result.success
            assert result.entity_name == "location"
            assert "location" in result.unmaterialized_entities
            assert "site" in result.unmaterialized_entities
            # Should be called twice: once for dependent, once for main entity
            assert mock_project_service.save_project.call_count == 2

    @pytest.mark.asyncio
    async def test_unmaterialize_does_not_require_core_mapping_for_malformed_project(
        self, materialization_service, mock_project_service, mock_api_project
    ):
        """Malformed fixed snapshots elsewhere should not block unmaterialization recovery."""
        mock_project_service.load_project.return_value = mock_api_project
        mock_project_service.save_project = Mock()
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "values": "@load:materialized/location.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {
                        "type": "source",
                        "source": "locations.csv",
                        "public_id": "location_id",
                    },
                },
            },
            "broken_fixed": {
                "type": "fixed",
                "public_id": "broken_fixed_id",
                "columns": ["system_id", "broken_fixed_id", "label", "label"],
                "values": [[1, None, "A"]],
            },
        }

        with patch.object(ProjectMapper, "to_core", side_effect=AssertionError("to_core should not be called")):
            result = await materialization_service.unmaterialize_entity("test-project", "location")

        assert result.success
        assert result.unmaterialized_entities == ["location"]
        mock_project_service.save_project.assert_called_once()


class TestCreateMaterializedEntity:
    """Tests for _create_materialized_entity method."""

    def test_create_materialized_entity_normal(self, materialization_service, mock_table_config, sample_dataframe):
        """Test creating materialized entity config."""
        values_inline = [[1, 1, "Norway", "NO"], [2, 2, "Sweden", "SE"], [3, 3, "Denmark", "DK"]]

        with patch("backend.app.services.materialization_service.datetime") as mock_datetime:
            mock_datetime.now.return_value.isoformat.return_value = "2026-03-05T12:00:00"

            result = materialization_service._create_materialized_entity(mock_table_config, sample_dataframe, values_inline)

            assert result["type"] == "fixed"
            assert result["public_id"] == "location_id"
            assert result["keys"] == ["location_name"]
            assert result["columns"] == ["location_name", "country_code"]
            assert result["values"] == [[1, 1, "Norway", "NO"], [2, 2, "Sweden", "SE"], [3, 3, "Denmark", "DK"]]
            assert result["materialized"]["enabled"] is True
            assert "source_state" in result["materialized"]
            assert result["materialized"]["materialized_at"] == "2026-03-05T12:00:00"

    def test_create_materialized_entity_with_load_directive(self, materialization_service, mock_table_config, sample_dataframe):
        """Test creating materialized entity with @load: directive."""
        values_inline = "@load:test-project/materialized/location.parquet"

        result = materialization_service._create_materialized_entity(mock_table_config, sample_dataframe, values_inline)

        assert result["values"] == "@load:test-project/materialized/location.parquet"

    def test_create_materialized_entity_strips_helper_and_duplicate_columns(self, materialization_service, mock_table_config):
        """Materialized entity columns should not include temporary merge helper columns or duplicates."""
        df = pd.DataFrame(
            [[1, "A", "A-shadow", "both", 10, "Norway"]],
            columns=["system_id", "name", "name", "_merge_indicator_remote", "location_id", "location_name"],
        )

        result = materialization_service._create_materialized_entity(
            mock_table_config, df, "@load:test-project/materialized/location.parquet"
        )

        assert result["columns"] == ["name", "location_name"]

    def test_create_materialized_entity_rejects_missing_key(self, materialization_service, mock_table_config):
        """Materialized entities should fail on a key that the produced data does not contain."""
        df = pd.DataFrame({"location_id": [1, 2], "country_code": ["NO", "SE"]})

        with pytest.raises(SchemaValidationError, match="does not produce"):
            materialization_service._create_materialized_entity(mock_table_config, df, "@load:test-project/materialized/location.parquet")

    def test_create_materialized_entity_empty_saved_state(self, materialization_service, sample_dataframe):
        """Test creating materialized entity when saved_state is empty."""
        mock_table = MagicMock(spec=TableConfig)
        mock_table.entity_name = "empty_entity"
        mock_table.public_id = "empty_id"
        mock_table.keys = []
        mock_table.safe_keys = []
        mock_table.entity_cfg = {}  # Empty config

        with patch("backend.app.services.materialization_service.logger") as mock_logger:
            result = materialization_service._create_materialized_entity(mock_table, sample_dataframe, [[]])

            assert result["materialized"]["source_state"] == {}
            mock_logger.warning.assert_called_once()
            assert "no config to save" in mock_logger.warning.call_args[0][0]


class TestFindMaterializedDependents:
    """Tests for _find_materialized_dependents method."""

    def test_find_materialized_dependents_none(self, materialization_service, mock_core_project, mock_table_config):
        """Test finding dependents when none exist."""
        mock_table_config.dependent_entities.return_value = []

        dependents = materialization_service._find_materialized_dependents(mock_core_project, mock_table_config)

        assert dependents == []

    def test_find_materialized_dependents_mixed(self, materialization_service, mock_core_project, mock_table_config):
        """Test finding dependents with mixed materialization status."""
        mock_table_config.dependent_entities.return_value = ["site", "sample", "analysis"]

        # Setup different tables with different materialization status
        def get_table_side_effect(name):
            table = MagicMock(spec=TableConfig)
            if name == "site":
                table.is_materialized = True
            elif name == "sample":
                table.is_materialized = False
            elif name == "analysis":
                table.is_materialized = True
            return table

        mock_core_project.get_table.side_effect = get_table_side_effect

        dependents = materialization_service._find_materialized_dependents(mock_core_project, mock_table_config)

        assert len(dependents) == 2
        assert "site" in dependents
        assert "analysis" in dependents
        assert "sample" not in dependents

    def test_find_materialized_dependents_none_returned(self, materialization_service, mock_core_project, mock_table_config):
        """Test finding dependents handles None from get_table."""
        mock_table_config.dependent_entities.return_value = ["missing_entity"]
        mock_core_project.get_table.return_value = None

        dependents = materialization_service._find_materialized_dependents(mock_core_project, mock_table_config)

        assert dependents == []


class TestStoreProject:
    """Tests for _store_project method."""

    def test_store_project_success(self, materialization_service, mock_project_service, mock_api_project):
        """Test successful project save."""
        materialization_service.project_service.save_project = Mock()

        materialization_service._store_project(mock_api_project)

        materialization_service.project_service.save_project.assert_called_once_with(mock_api_project)

    def test_store_project_raises_materialization_error(self, materialization_service, mock_api_project):
        """Test _store_project raises MaterializationError on failure."""
        materialization_service.project_service.save_project = Mock(side_effect=Exception("Save failed"))

        with pytest.raises(MaterializationError) as exc_info:
            materialization_service._store_project(mock_api_project)

        assert "Failed to save project configuration" in str(exc_info.value)


class TestSyncMaterializedEntityMappings:
    """Tests for syncing saved materialized rows into the mapping sidecar."""

    def test_sync_materialized_entity_mappings_replaces_manual_links_and_preserves_reconciliation_links(
        self,
        materialization_service,
        mock_project_service,
        mock_api_project,
        mock_core_project,
        mock_table_config,
    ):
        """Saved materialized rows should fully replace manual links for the entity."""
        now = datetime.now(timezone.utc)
        mock_table_config.is_materialized = True
        mock_api_project.filename = "/tmp/test-project/shapeshifter.yml"
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "public_id": "location_id",
                "keys": ["location_name"],
                "columns": ["system_id", "location_id", "location_name"],
                "values": "@load:materialized/location.parquet",
                "materialized": {
                    "enabled": True,
                    "source_state": {"type": "csv", "public_id": "location_id", "keys": ["location_name"]},
                    "materialized_at": "2026-06-15T00:00:00Z",
                },
            }
        }
        mock_project_service.load_project.return_value = mock_api_project

        catalog = MappingCatalog(
            metadata=Metadata(project="test-project", created_at=now, updated_at=now),
            entities={
                "location": EntityMapping(
                    local_key="location_name",
                    public_id="location_id",
                    entity_type=EntityType.PRIMARY,
                    links={
                        "Legacy": Link(
                            target_id=999,
                            source=LinkSource.RECONCILIATION,
                            created_by="system",
                            committed_at=now,
                        ),
                        "OldManual": Link(
                            target_id=1,
                            source=LinkSource.MANUAL,
                            created_by="user",
                            committed_at=now,
                        ),
                    },
                )
            },
        )
        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch(
                "backend.app.services.materialization_service.MappingManager.load_snapshot",
                return_value=MappingSnapshot(catalog=catalog, content_version=MISSING_CONTENT_VERSION),
            ):
                with patch("backend.app.services.materialization_service.MappingManager.save") as mock_save:
                    result = materialization_service.sync_materialized_entity_mappings(
                        "test-project",
                        "location",
                        columns=["system_id", "location_id", "location_name"],
                        values=[[1, 101, "Norway"], [2, None, "Sweden"], [3, 303, "Denmark"]],
                        created_by="corr-123",
                        replace_manual_links=True,
                    )

        assert result.success is True
        assert result.manual_links_replaced == 2
        assert set(catalog.entities["location"].links) == {"Legacy", "Norway", "Denmark"}
        assert catalog.entities["location"].links["Legacy"].source == LinkSource.RECONCILIATION
        assert catalog.entities["location"].links["Norway"].source == LinkSource.MANUAL
        assert catalog.entities["location"].links["Norway"].target_id == 101
        assert catalog.entities["location"].links["Norway"].created_by == "corr-123"
        assert catalog.entities["location"].links["Denmark"].target_id == 303
        mock_save.assert_called_once()

    def test_sync_materialized_entity_mappings_adds_only_absent_links_and_keeps_existing_metadata(
        self,
        materialization_service,
        mock_project_service,
        mock_api_project,
        mock_core_project,
        mock_table_config,
    ):
        """Default sync should preserve all occupied keys and add only missing links."""
        now = datetime.now(timezone.utc)
        mock_table_config.is_materialized = True
        mock_api_project.filename = "/tmp/test-project/shapeshifter.yml"
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "public_id": "location_id",
                "keys": ["location_name"],
                "columns": ["system_id", "location_id", "location_name"],
                "values": "@load:materialized/location.parquet",
                "materialized": {"enabled": True},
            }
        }
        mock_project_service.load_project.return_value = mock_api_project

        catalog = MappingCatalog(
            metadata=Metadata(project="test-project", created_at=now, updated_at=now),
            entities={
                "location": EntityMapping(
                    local_key="location_name",
                    public_id="location_id",
                    entity_type=EntityType.PRIMARY,
                    links={
                        "Norway": Link(
                            target_id=10,
                            source=LinkSource.MANUAL,
                            created_by="original-user",
                            committed_at=now,
                            notes="preserve this link",
                        ),
                        "Sweden": Link(
                            target_id=20,
                            source=LinkSource.RECONCILIATION,
                            created_by="reconciler",
                            committed_at=now,
                        ),
                        "OldManual": Link(
                            target_id=1,
                            source=LinkSource.MANUAL,
                            created_by="user",
                            committed_at=now,
                        ),
                    },
                )
            },
        )
        original_norway_link = catalog.entities["location"].links["Norway"].model_copy(deep=True)

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch(
                "backend.app.services.materialization_service.MappingManager.load_snapshot",
                return_value=MappingSnapshot(catalog=catalog, content_version="sidecar-version"),
            ):
                with patch("backend.app.services.materialization_service.MappingManager.save") as mock_save:
                    result = materialization_service.sync_materialized_entity_mappings(
                        "test-project",
                        "location",
                        columns=["system_id", "location_id", "location_name"],
                        values=[
                            [1, 101, "Norway"],
                            [2, None, "Sweden"],
                            [3, 303, "Denmark"],
                            [4, None, "None ID"],
                            [5, float("nan"), "NaN ID"],
                            [6, "", "Empty ID"],
                            [7, "   ", "Whitespace ID"],
                        ],
                        created_by="new-user",
                    )

        assert result.success is True
        assert result.manual_links_added == 1
        assert result.manual_links_replaced == 0
        links = catalog.entities["location"].links
        assert set(links) == {"Norway", "Sweden", "OldManual", "Denmark"}
        assert links["Norway"] == original_norway_link
        assert links["Sweden"].source == LinkSource.RECONCILIATION
        assert links["Sweden"].target_id == 20
        assert links["Denmark"].target_id == 303
        assert links["Denmark"].source == LinkSource.MANUAL
        assert links["Denmark"].created_by == "new-user"
        mock_save.assert_called_once_with(catalog, "/tmp/test-project/shapeshifter.yml", expected_version="sidecar-version")

    def test_sync_materialized_entity_mappings_additive_repeat_does_not_write(self, materialization_service, mock_project_service):
        """An additive sync with no missing links should not rewrite sidecar bytes."""
        now = datetime.now(timezone.utc)
        project = Mock()
        project.filename = "/tmp/test-project/shapeshifter.yml"
        project.metadata = Mock(name="test-project")
        project.entities = {
            "location": {
                "type": "fixed",
                "public_id": "location_id",
                "keys": ["location_name"],
                "columns": ["system_id", "location_id", "location_name"],
                "values": "@load:materialized/location.parquet",
                "materialized": {"enabled": True},
            }
        }
        mock_project_service.load_project.return_value = project
        table = Mock()
        table.entity_name = "location"
        table.public_id = "location_id"
        table.safe_keys = ["location_name"]
        core_project = Mock()
        core_project.get_table.return_value = table
        catalog = MappingCatalog(
            metadata=Metadata(project="test-project", created_at=now, updated_at=now),
            entities={
                "location": EntityMapping(
                    local_key="location_name",
                    public_id="location_id",
                    links={"Norway": Link(target_id=10, source=LinkSource.MANUAL, created_by="original", committed_at=now)},
                )
            },
        )

        with patch.object(ProjectMapper, "to_core", return_value=core_project):
            with patch(
                "backend.app.services.materialization_service.MappingManager.load_snapshot",
                return_value=MappingSnapshot(catalog=catalog, content_version="sidecar-version"),
            ):
                with patch("backend.app.services.materialization_service.MappingManager.save") as mock_save:
                    result = materialization_service.sync_materialized_entity_mappings(
                        "test-project",
                        "location",
                        columns=["system_id", "location_id", "location_name"],
                        values=[[1, 10, "Norway"]],
                    )

        assert result.success is True
        assert result.manual_links_added == 0
        assert result.manual_links_replaced == 0
        mock_save.assert_not_called()

    def test_sync_materialized_entity_mappings_creates_ordered_compound_key_entry(
        self,
        materialization_service,
        mock_project_service,
        mock_api_project,
        mock_core_project,
        mock_table_config,
    ):
        """A missing entry should use safe_keys order when it encodes compound keys."""
        now = datetime.now(timezone.utc)
        mock_table_config.is_materialized = True
        mock_table_config.safe_keys = ["country_code", "site_code"]
        mock_api_project.filename = "/tmp/test-project/shapeshifter.yml"
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "public_id": "location_id",
                "keys": ["country_code", "site_code"],
                "columns": ["system_id", "location_id", "country_code", "site_code"],
                "values": "@load:materialized/location.parquet",
                "materialized": {"enabled": True},
            }
        }
        mock_project_service.load_project.return_value = mock_api_project
        catalog = MappingCatalog(metadata=Metadata(project="test-project", created_at=now, updated_at=now))

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch(
                "backend.app.services.materialization_service.MappingManager.load_snapshot",
                return_value=MappingSnapshot(catalog=catalog, content_version=MISSING_CONTENT_VERSION),
            ):
                with patch("backend.app.services.materialization_service.MappingManager.save") as mock_save:
                    result = materialization_service.sync_materialized_entity_mappings(
                        "test-project",
                        "location",
                        columns=["system_id", "location_id", "country_code", "site_code"],
                        values=[[1, 12, "SE", "S1"]],
                    )

        assert result.success is True
        assert result.manual_links_added == 1
        entity = catalog.entities["location"]
        assert entity.local_key == ["country_code", "site_code"]
        assert set(entity.links) == {encode_local_key(["country_code", "site_code"], ["SE", "S1"])}
        mock_save.assert_called_once()

    @pytest.mark.parametrize(
        ("columns", "values", "message"),
        [
            (["system_id", "location_id", "location_name"], [[1, 10, ""]], "missing key value"),
            (["system_id", "location_id", "location_name"], [[1, 10, "Norway"], [2, 11, "Norway"]], "share the same encoded key"),
            (["system_id", "location_id", "location_name"], [[1, "invalid", "Norway"]], "invalid mapping target"),
            (["system_id", "location_name"], [[1, "Norway"]], "missing stored mapping column"),
        ],
    )
    def test_sync_materialized_entity_mappings_rejects_invalid_rows_without_writing(
        self,
        materialization_service,
        mock_project_service,
        mock_api_project,
        mock_core_project,
        mock_table_config,
        columns,
        values,
        message,
    ):
        """Invalid saved keys or IDs should leave the sidecar unwritten."""
        now = datetime.now(timezone.utc)
        mock_table_config.is_materialized = True
        mock_api_project.filename = "/tmp/test-project/shapeshifter.yml"
        mock_api_project.entities = {
            "location": {
                "type": "fixed",
                "public_id": "location_id",
                "keys": ["location_name"],
                "columns": ["system_id", "location_id", "location_name"],
                "values": "@load:materialized/location.parquet",
                "materialized": {"enabled": True},
            }
        }
        mock_project_service.load_project.return_value = mock_api_project
        entry = EntityMapping(local_key="location_name", public_id="location_id")
        catalog = MappingCatalog(
            metadata=Metadata(project="test-project", created_at=now, updated_at=now),
            entities={"location": entry},
        )

        with patch.object(ProjectMapper, "to_core", return_value=mock_core_project):
            with patch(
                "backend.app.services.materialization_service.MappingManager.load_snapshot",
                return_value=MappingSnapshot(catalog=catalog, content_version="sidecar-version"),
            ):
                with patch("backend.app.services.materialization_service.MappingManager.save") as mock_save:
                    result = materialization_service.sync_materialized_entity_mappings(
                        "test-project",
                        "location",
                        columns=columns,
                        values=values,
                    )

        assert result.success is False
        assert message in result.errors[0]
        mock_save.assert_not_called()
