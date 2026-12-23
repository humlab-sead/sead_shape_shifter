"""Unit tests for arbodat normalizer classes."""

import ast
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pandas as pd
import pytest

import src.normalizer as src_normalizer
from src.extract import SubsetService
from src.loaders.base_loader import DataLoader
from src.model import ShapeShiftProject, TableConfig
from src.normalizer import ProcessState, ShapeShifter
from src.reconciliation.mapping_manager import MappingManager
from src.reconciliation.mapping_model import EntityMapping, Link, LinkOwner, LinkSource, MappingCatalog, Metadata, encode_local_key
from src.table_store import TableStore

# pylint: disable=redefined-outer-name


@pytest.fixture
def survey_only_config() -> ShapeShiftProject:
    return ShapeShiftProject(
        cfg={
            "entities": {
                "survey": {"depends_on": []},
            }
        },
    )


@pytest.fixture
def survey_and_site_config() -> ShapeShiftProject:
    return ShapeShiftProject(
        cfg={
            "entities": {
                "survey": {"depends_on": []},
                "site": {"depends_on": ["survey"]},
            }
        },
    )


def mock_table_config(depends_on: set[str] | None = None) -> Mock:
    """Helper to create a mock TableConfig with specified dependencies."""
    mock_table = Mock()
    mock_table.depends_on = depends_on if depends_on is not None else set()
    mock_table.foreign_keys = set()
    mock_table._data = {}
    return mock_table


class TestProcessState:
    """Tests for ProcessState class."""

    def test_initialization(self):
        """Test ProcessState initialization."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": []},
                    "taxa": {"depends_on": []},
                }
            },
        )

        state = ProcessState(project=config, table_store=TableStore())

        assert state.project == config
        assert state.unprocessed_entities == {"site", "sample", "taxa"}
        assert state.processed_entities == set()

    def test_get_next_entity_no_dependencies(self):
        """Test getting next entity when no dependencies exist."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": []},
                }
            },
        )

        # Mock table configs with no dependencies
        with patch.object(config, "get_table") as mock_get_table:
            mock_table = Mock()
            mock_table.depends_on = set()
            mock_get_table.return_value = mock_table

            state = ProcessState(project=config, table_store=TableStore())
            next_entity = state.get_next_entity_to_process()

            assert next_entity in ["site", "sample"]

    def test_get_next_entity_with_dependencies(self):
        """Test getting next entity respecting dependencies."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": ["site"]},
                }
            },
        )

        state = ProcessState(project=config, table_store=TableStore())

        # First entity should be 'site' since 'sample' depends on it
        next_entity = state.get_next_entity_to_process()
        assert next_entity == "site"

        # Mark site as processed
        state.table_store["site"] = pd.DataFrame()

        # Now 'sample' should be available
        next_entity = state.get_next_entity_to_process()
        assert next_entity == "sample"

    def test_get_next_entity_all_processed(self, survey_only_config: ShapeShiftProject):
        """Test getting next entity when all are processed."""

        state = ProcessState(project=survey_only_config, table_store=TableStore({"survey": pd.DataFrame()}))
        state.table_store["site"] = pd.DataFrame()

        next_entity: str | None = state.get_next_entity_to_process()
        assert next_entity is None

    def test_get_required_entities_collects_dependencies(self):
        """ShapeShiftProject resolves required entities and ProcessState honors it."""
        cfg = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"depends_on": []},
                    "site": {"depends_on": ["survey"]},
                    "sample": {"depends_on": ["site"]},
                }
            }
        )

        assert cfg.get_required_entities("sample") == {"sample", "site", "survey"}

        state = ProcessState(project=cfg, table_store=TableStore(), target_entities={"sample"})
        assert state.target_entities == {"sample", "site", "survey"}

    def test_get_unmet_dependencies(self):
        """Test getting unmet dependencies for an entity."""
        config = ShapeShiftProject(
            cfg={"entities": {"site": {"depends_on": []}, "sample": {"depends_on": ["site", "taxa"]}, "taxa": {"depends_on": []}}},
        )

        state = ProcessState(project=config, table_store=TableStore())

        unmet = state.get_unmet_dependencies("sample")
        assert unmet == {"site", "taxa"}

        state.table_store["site"] = pd.DataFrame()

        unmet = state.get_unmet_dependencies("sample")
        assert unmet == {"taxa"}

    def test_discard(self):
        """Test discarding (marking as processed) an entity."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": ["site", "taxa"]},
                }
            },
        )
        state = ProcessState(project=config, table_store=TableStore())
        assert "site" in state.unprocessed_entities
        assert "site" not in state.processed_entities

        state.table_store["site"] = pd.DataFrame()

        assert "site" not in state.unprocessed_entities
        assert "site" in state.processed_entities

    def test_get_all_unmet_dependencies(self):
        """Test getting all unmet dependencies."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": ["site"]},
                    "feature": {"depends_on": ["site", "sample"]},
                }
            },
        )

        state = ProcessState(project=config, table_store=TableStore())

        all_unmet = state.get_all_unmet_dependencies()

        assert "sample" in all_unmet
        assert all_unmet["sample"] == {"site"}
        assert "feature" in all_unmet
        assert all_unmet["feature"] == {"site", "sample"}
        assert "site" not in all_unmet  # Has no dependencies

    def test_processed_entities_property(self):
        """Test the processed_entities property."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": []},
                    "taxa": {"depends_on": []},
                }
            },
        )

        state = ProcessState(project=config, table_store=TableStore())
        assert state.processed_entities == set()

        state.table_store["site"] = pd.DataFrame()
        assert state.processed_entities == {"site"}

        state.table_store["sample"] = pd.DataFrame()
        assert state.processed_entities == {"site", "sample"}

    def test_get_next_entity_with_unresolvable_dependencies(self):
        """Circular dependencies should yield no next entity."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "a": {"depends_on": ["b"]},
                    "b": {"depends_on": ["a"]},
                }
            },
        )

        state = ProcessState(project=config, table_store=TableStore())

        with patch.object(config, "get_table") as mock_get_table:
            mock_table = Mock()
            mock_table.depends_on = {"b"}
            mock_get_table.side_effect = [mock_table, Mock(depends_on={"a"})]

            assert state.get_next_entity_to_process() is None


class TestShapeShifter:
    """Tests for ShapeShifter class."""

    @pytest.mark.asyncio
    async def test_process_entity_rejects_loader_discovered_missing_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sql_entity": {
                        "type": "sql",
                        "columns": [],
                        "keys": ["not_loaded"],
                        "data_source": "database",
                        "query": "SELECT value FROM source_table",
                    }
                }
            }
        )
        normalizer = ShapeShifter(project=project)
        monkeypatch.setattr(normalizer, "get_subset", AsyncMock(return_value=pd.DataFrame({"value": [1]})))

        try:
            with pytest.raises(ValueError, match=r"sql_entity.*not_loaded.*keys.*do not create output columns"):
                await normalizer._process_entity("sql_entity", SubsetService())
        finally:
            normalizer.duckdb_workspace.close()
            normalizer.loaders.close_all()

    @pytest.mark.asyncio
    async def test_process_entity_accepts_key_produced_by_extra_columns(self, monkeypatch: pytest.MonkeyPatch) -> None:
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "columns": ["source_value"],
                        "keys": ["generated_key"],
                        "extra_columns": {"generated_key": "source_value"},
                    }
                }
            }
        )
        normalizer = ShapeShifter(project=project)
        monkeypatch.setattr(normalizer, "get_subset", AsyncMock(return_value=pd.DataFrame({"source_value": ["a", "b"]})))

        try:
            await normalizer._process_entity("sample", SubsetService())
            assert normalizer.table_store["sample"]["generated_key"].tolist() == ["a", "b"]
        finally:
            normalizer.duckdb_workspace.close()
            normalizer.loaders.close_all()

    @pytest.mark.asyncio
    async def test_process_entity_accepts_managed_identity_keys(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Keys naming the managed identity columns must not fail the runtime key check.

        system_id and public_id are added to the output after the check runs, so
        they are permitted as keys even though the source frame lacks them.
        """
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "public_id": "sample_id",
                        "columns": ["source_value"],
                        "keys": ["system_id", "sample_id"],
                    }
                }
            }
        )
        normalizer = ShapeShifter(project=project)
        monkeypatch.setattr(normalizer, "get_subset", AsyncMock(return_value=pd.DataFrame({"source_value": ["a", "b"]})))

        try:
            await normalizer._process_entity("sample", SubsetService())
            output = normalizer.table_store["sample"]
            assert output["system_id"].tolist() == [1, 2]
            assert "sample_id" in output.columns
        finally:
            normalizer.duckdb_workspace.close()
            normalizer.loaders.close_all()

    @pytest.mark.asyncio
    async def test_process_entity_accepts_keys_mixing_identity_and_produced_columns(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Composite keys may mix a managed identity column with a produced column.

        system_id is absent when the duplicate scan runs, so the scan must use the
        produced columns only instead of raising a pandas KeyError.
        """
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "public_id": "sample_id",
                        "columns": ["source_value"],
                        "keys": ["system_id", "source_value"],
                    }
                }
            }
        )
        normalizer = ShapeShifter(project=project)
        monkeypatch.setattr(normalizer, "get_subset", AsyncMock(return_value=pd.DataFrame({"source_value": ["a", "b"]})))

        try:
            await normalizer._process_entity("sample", SubsetService())
            output = normalizer.table_store["sample"]
            assert output["system_id"].tolist() == [1, 2]
            assert output["source_value"].tolist() == ["a", "b"]
        finally:
            normalizer.duckdb_workspace.close()
            normalizer.loaders.close_all()

    def test_initialization(self, survey_only_config: ShapeShiftProject):
        """Test ShapeShifter initialization."""
        df = pd.DataFrame({"col1": [1, 2], "col2": [3, 4]})

        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        assert "survey" in normalizer.table_store
        pd.testing.assert_frame_equal(normalizer.table_store["survey"], df)
        assert isinstance(normalizer.project, ShapeShiftProject)
        assert isinstance(normalizer.state, ProcessState)

    def test_survey_property(self, survey_only_config: ShapeShiftProject):
        """Test the survey property."""
        df = pd.DataFrame({"col1": [1, 2], "col2": [3, 4]})

        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey", table_store=TableStore({"survey": df}))

        pd.testing.assert_frame_equal(normalizer.table_store["survey"], df)

    @pytest.mark.asyncio
    async def test_resolve_source_from_survey(self):
        """Test resolving source from survey DataFrame."""
        survey_df = pd.DataFrame({"col1": [1, 2], "col2": [3, 4]})

        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"depends_on": []},
                    "sample": {"depends_on": []},
                    "taxa": {"depends_on": []},
                }
            },
        )

        normalizer = ShapeShifter(project=config, table_store=TableStore({"survey": survey_df}), default_entity="survey")

        table_cfg = Mock()
        table_cfg.type = None
        table_cfg.source = None
        table_cfg.data_source = None

        result: pd.DataFrame = await normalizer.resolve_source(table_cfg)

        pd.testing.assert_frame_equal(result, survey_df)

    @pytest.mark.asyncio
    async def test_resolve_source_from_stored_data(self):
        """Test resolving source from previously stored data."""
        df = pd.DataFrame({"col1": [1, 2]})
        site_df = pd.DataFrame({"site_name": ["A", "B"]})

        cfg: ShapeShiftProject = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"depends_on": []},
                    "site": {"depends_on": []},
                }
            },
        )

        normalizer = ShapeShifter(project=cfg, default_entity="survey", table_store=TableStore({"survey": df, "site": site_df}))

        table_cfg = Mock()
        table_cfg.type = None
        table_cfg.data_source = None
        table_cfg.source = "site"

        result: pd.DataFrame = await normalizer.resolve_source(table_cfg)

        pd.testing.assert_frame_equal(result, site_df)

    @pytest.mark.asyncio
    async def test_resolve_source_not_found(self, survey_only_config: ShapeShiftProject):
        """Test resolving source that doesn't exist."""
        df = pd.DataFrame({"col1": [1, 2]})

        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey", table_store=TableStore({"survey": df}))

        table_cfg = Mock()
        table_cfg.type = None
        table_cfg.data_source = None
        table_cfg.source = "nonexistent"

        with pytest.raises(ValueError, match="Unable to resolve source for entity"):
            await normalizer.resolve_source(table_cfg)

    @pytest.mark.asyncio
    async def test_resolve_source_fixed_data(self, survey_only_config: ShapeShiftProject):
        """Test resolving fixed data source."""
        df = pd.DataFrame({"col1": [1, 2]})

        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey", table_store=TableStore({"survey": df}))

        table_cfg = Mock()
        table_cfg.type = "fixed"
        table_cfg.data_source = None
        table_cfg.source = None
        table_cfg.entity_name = "test_entity"

        fixed_df = pd.DataFrame({"fixed": [1, 2, 3]})

        mock_loader = Mock()
        mock_loader.load = AsyncMock(return_value=fixed_df)

        mock_loaders = Mock(resolve_loader=Mock(return_value=mock_loader))
        with patch.object(normalizer, "loaders", mock_loaders):
            result = await normalizer.resolve_source(table_cfg)

            pd.testing.assert_frame_equal(result, fixed_df)
            mock_loader.load.assert_called_once_with(entity_name="test_entity", table_cfg=table_cfg)

    @pytest.mark.asyncio
    async def test_resolve_source_sql_data(self, survey_only_config: ShapeShiftProject):
        """Test resolving SQL data source."""
        df = pd.DataFrame({"col1": [1, 2]})

        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey", table_store=TableStore({"survey": df}))

        table_cfg = Mock()
        table_cfg.type = "sql"
        table_cfg.data_source = "test_data_source"
        table_cfg.entity_name = "test_sql_entity"

        sql_df = pd.DataFrame({"sql_col": ["a", "b", "c"]})

        mock_loader = Mock()
        mock_loader.load = AsyncMock(return_value=sql_df)
        mock_loaders = Mock(resolve_loader=Mock(return_value=mock_loader))
        with patch.object(normalizer, "loaders", mock_loaders):
            result: pd.DataFrame = await normalizer.resolve_source(table_cfg=table_cfg)

            pd.testing.assert_frame_equal(result, sql_df)
            mock_loader.load.assert_called_once_with(entity_name="test_sql_entity", table_cfg=table_cfg)

    def test_translate(self, survey_and_site_config: ShapeShiftProject):
        """Test translating column names."""
        df = pd.DataFrame({"Ort": ["Berlin"], "Datum": ["2020-01-01"]})
        normalizer = ShapeShifter(project=survey_and_site_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})
        normalizer.table_store["site"] = pd.DataFrame({"Ort": ["Munich"]})

        translations_map = {"Ort": "location", "Datum": "date"}

        with patch("src.normalizer.translate") as mock_translate:
            mock_translate.return_value = {
                "survey": pd.DataFrame({"location": ["Berlin"], "date": ["2020-01-01"]}),
                "site": pd.DataFrame({"location": ["Munich"]}),
            }

            normalizer.translate(translations_map=translations_map)

            # Check that translate was called (without comparing DataFrames directly)
            assert mock_translate.call_count == 1
            call_args = mock_translate.call_args
            assert call_args.kwargs.get("translations_map") == translations_map
            assert list(normalizer.table_store["survey"].columns) == ["location", "date"]
            assert list(normalizer.table_store["site"].columns) == ["location"]

    def test_drop_foreign_key_columns(self, survey_and_site_config: ShapeShiftProject):
        """Test dropping foreign key columns."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_and_site_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        # Add a table with FK columns
        site_df = pd.DataFrame({"site_id": [1, 2], "location_id": [10, 20], "name": ["A", "B"]})
        normalizer.table_store["site"] = site_df

        # Mock config
        mock_table_cfg = Mock()
        mock_table_cfg.drop_fk_columns = Mock(return_value=pd.DataFrame({"site_id": [1, 2], "name": ["A", "B"]}))

        with patch.object(normalizer.project, "table_names", ["site"]):
            with patch.object(normalizer.project, "get_table", return_value=mock_table_cfg):
                normalizer.drop_foreign_key_columns()

                mock_table_cfg.drop_fk_columns.assert_called_once()
                assert "location_id" not in normalizer.table_store["site"].columns

    def test_add_system_id_columns(self, survey_and_site_config: ShapeShiftProject):
        """Test adding system_id columns."""
        df = pd.DataFrame({"col1": [1, 2]})
        site_df = pd.DataFrame({"site_id": [1, 2], "name": ["A", "B"]})
        table_store: TableStore = TableStore({"survey": df, "site": site_df})
        normalizer = ShapeShifter(project=survey_and_site_config, default_entity="survey", table_store=table_store)

        # Mock config
        mock_table_cfg = Mock()
        modified_df = pd.DataFrame({"system_id": [1, 2], "name": ["A", "B"]})
        mock_table_cfg.add_system_id_column = Mock(return_value=modified_df)

        with patch.object(normalizer.project, "table_names", ["site"]):
            with patch.object(normalizer.project, "get_table", return_value=mock_table_cfg):
                normalizer.add_system_id_columns()

                mock_table_cfg.add_system_id_column.assert_called_once()
                assert "system_id" in normalizer.table_store["site"].columns

    def test_move_keys_to_front(self, survey_and_site_config: ShapeShiftProject):
        """Test moving key columns to front."""
        survey_df = pd.DataFrame({"col1": [1, 2]})
        site_df = pd.DataFrame({"name": ["A", "B"], "site_id": [1, 2], "location": ["X", "Y"]})

        table_store: TableStore = TableStore({"survey": survey_df, "site": site_df})
        normalizer = ShapeShifter(project=survey_and_site_config, default_entity="survey", table_store=table_store)

        # Mock config to reorder columns
        reordered_df = pd.DataFrame({"site_id": [1, 2], "name": ["A", "B"], "location": ["X", "Y"]})

        with patch.object(normalizer.project, "table_names", ["site"]):
            with patch.object(normalizer.project, "reorder_columns", return_value=reordered_df):
                normalizer.move_keys_to_front()

                # Verify site_id is first column
                assert normalizer.table_store["site"].columns[0] == "site_id"

    def test_unnest_entity(self, survey_and_site_config: ShapeShiftProject):
        """Test unnesting a single entity."""
        survey_df = pd.DataFrame({"col1": [1, 2]})
        site_df = pd.DataFrame({"site_id": [1], "Ort": ["Berlin"], "Kreis": ["Mitte"]})
        table_store: TableStore = TableStore({"survey": survey_df, "site": site_df})
        normalizer = ShapeShifter(project=survey_and_site_config, table_store=table_store, default_entity="survey")

        mock_table_cfg = Mock()
        mock_table_cfg.unnest = True
        mock_table_cfg.system_id = "system_id"  # Standardized

        unnested_df = pd.DataFrame({"site_id": [1, 1], "location_type": ["Ort", "Kreis"], "location_name": ["Berlin", "Mitte"]})

        with patch.object(normalizer.project, "get_table", return_value=mock_table_cfg):
            with patch("src.normalizer.unnest", return_value=unnested_df):
                result = normalizer.unnest_entity(entity="site")

                pd.testing.assert_frame_equal(result, unnested_df)
                assert len(normalizer.table_store["site"]) == 2

    def test_unnest_entity_no_unnest_config(self, survey_only_config: ShapeShiftProject):
        """Test unnesting when no unnest configuration exists."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        site_df = pd.DataFrame({"site_id": [1], "name": ["A"]})
        normalizer.table_store["site"] = site_df

        mock_table_cfg = Mock()
        mock_table_cfg.unnest = None

        with patch.object(normalizer.project, "get_table", return_value=mock_table_cfg):
            result = normalizer.unnest_entity(entity="site")

            # Should return unchanged
            pd.testing.assert_frame_equal(result, site_df)

    def test_unnest_entity_marks_failure_and_reraises(self, survey_and_site_config: ShapeShiftProject):
        """An unnest failure must not return its input table as a successful result."""
        site_df = pd.DataFrame({"site_id": [1], "name": ["A"]})
        normalizer = ShapeShifter(
            project=survey_and_site_config,
            table_store=TableStore({"survey": pd.DataFrame(), "site": site_df}),
        )
        mock_table_cfg = Mock()
        mock_table_cfg.unnest = True

        with patch.object(normalizer.project, "get_table", return_value=mock_table_cfg):
            with patch("src.normalizer.unnest", side_effect=ValueError("missing value column")):
                with pytest.raises(ValueError, match="missing value column"):
                    normalizer.unnest_entity(entity="site")

        assert normalizer.incomplete_entities == {"site": "missing value column"}
        pd.testing.assert_frame_equal(normalizer.table_store["site"], site_df)

    def test_store_xlsx(self, survey_only_config: ShapeShiftProject):
        """Test storing data as XLSX."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        mock_dispatcher = Mock()
        mock_dispatcher.dispatch = Mock()
        mock_dispatcher_cls = Mock(return_value=mock_dispatcher)

        with patch("src.normalizer.Dispatchers.get", return_value=mock_dispatcher_cls):
            normalizer.store(target="output.xlsx", mode="xlsx")

            mock_dispatcher_cls.assert_called_once_with(survey_only_config)
            mock_dispatcher.dispatch.assert_called_once_with(target="output.xlsx", data=normalizer.table_store)

    def test_store_csv(self, survey_only_config: ShapeShiftProject):
        """Test storing data as CSV."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        mock_dispatcher = Mock()
        mock_dispatcher.dispatch = Mock()
        mock_dispatcher_cls = Mock(return_value=mock_dispatcher)

        with patch("src.normalizer.Dispatchers.get", return_value=mock_dispatcher_cls):
            normalizer.store(target="output_dir", mode="csv")

            mock_dispatcher_cls.assert_called_once_with(survey_only_config)
            mock_dispatcher.dispatch.assert_called_once_with(target="output_dir", data=normalizer.table_store)

    def test_store_unsupported_mode(self, survey_only_config: ShapeShiftProject):
        """Test storing with unsupported mode."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        with patch("src.normalizer.Dispatchers.get", return_value=None):
            with pytest.raises(ValueError, match="Unsupported dispatch mode: invalid"):
                normalizer.store(target="output", mode="invalid")  # type: ignore

    def test_initialize_process_state_for_target_entities(self):
        """Targeted initialization should include dependencies for requested entities."""
        cfg = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"depends_on": []},
                    "site": {"depends_on": ["survey"]},
                    "sample": {"depends_on": ["site"]},
                }
            }
        )

        normalizer = ShapeShifter(project=cfg, default_entity="survey", target_entities={"sample"})

        assert normalizer.state.target_entities == {"sample", "site", "survey"}

    @pytest.mark.asyncio
    async def test_normalize_raises_for_invalid_columns(self):
        """Normalize should fail fast when columns contain non-strings."""
        cfg = ShapeShiftProject(
            cfg={
                "entities": {
                    "bad": {
                        "depends_on": [],
                        "columns": ["valid", 1],
                        "keys": [],
                    }
                }
            }
        )

        normalizer = ShapeShifter(project=cfg, default_entity="bad")

        with pytest.raises(ValueError, match="Invalid columns configuration"):
            await normalizer.normalize()

    @pytest.mark.asyncio
    async def test_normalize_continue_on_error_skips_failed_entity_and_dependents(self):
        """continue_on_error records failures without aborting the whole run."""
        survey_df = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"columns": ["id", "name"]},
                    "broken": {"depends_on": [], "columns": ["valid", 1], "keys": []},
                    "dependent": {"source": "broken", "columns": ["valid"]},
                    "independent": {"source": "survey", "columns": ["id"]},
                }
            }
        )

        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize(continue_on_error=True)

        assert "broken" in normalizer.incomplete_entities
        assert "Invalid columns configuration" in normalizer.incomplete_entities["broken"]
        assert "broken" not in normalizer.table_store
        assert "dependent" not in normalizer.table_store
        assert "broken" in normalizer.incomplete_entities["dependent"]
        assert "independent" in normalizer.table_store

    def test_retry_linking_calls_link_entity(self):
        """Test that retry_linking() calls link_entity for all processed entities."""
        survey_df = pd.DataFrame({"col1": [1, 2]})
        site_df = pd.DataFrame({"site_id": [1, 2], "name": ["A", "B"]})
        sample_df = pd.DataFrame({"sample_id": [1, 2], "type": ["X", "Y"]})
        table_store: TableStore = TableStore({"survey": survey_df, "site": site_df, "sample": sample_df})
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"depends_on": []},
                    "site": {"depends_on": []},
                    "sample": {"depends_on": []},
                }
            },
        )
        normalizer = ShapeShifter(project=config, table_store=table_store, default_entity="survey")
        linker = Mock(deferred_tracker=Mock(deferred={"survey", "site", "sample"}))
        # Mock the normalizer's linker entity
        normalizer.linker = linker
        with patch.object(normalizer.linker, "link_entity", return_value=False) as mock_link:
            normalizer.retry_linking()

            # Should be called for each processed entity (survey, site, and sample)
            assert mock_link.call_count == 3
            call_args_list = [call.kwargs for call in mock_link.call_args_list]
            entity_names = [args["entity_name"] for args in call_args_list]
            assert set(entity_names) == {"survey", "site", "sample"}

    def test_retry_linking_marks_deferred_retry_pass(self):
        """Every retry call runs with the deferred retry pass and leaves the linker on the initial pass."""
        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"depends_on": []},
                    "site": {"depends_on": []},
                }
            }
        )
        normalizer = ShapeShifter(project=config, default_entity="survey")
        observed: list[str] = []
        linker = Mock(deferred_tracker=Mock(deferred={"survey", "site"}))
        linker.link_entity.side_effect = lambda entity_name: observed.append(linker.link_pass)
        normalizer.linker = linker

        normalizer.retry_linking()

        assert observed == ["deferred_retry", "deferred_retry"]
        assert linker.link_pass == "initial"

    def test_retry_linking_restores_initial_pass_when_linking_raises(self):
        """A failing retry still returns the linker to the initial pass."""
        config = ShapeShiftProject(cfg={"entities": {"survey": {"depends_on": []}}})
        normalizer = ShapeShifter(project=config, default_entity="survey")
        linker = Mock(deferred_tracker=Mock(deferred={"survey"}))
        linker.link_entity.side_effect = RuntimeError("link failed")
        normalizer.linker = linker

        with pytest.raises(RuntimeError, match="link failed"):
            normalizer.retry_linking()

        assert linker.link_pass == "initial"

    @pytest.mark.asyncio
    async def test_process_entity_marks_after_unnest_pass(self, monkeypatch: pytest.MonkeyPatch):
        """The second linking call of an unnesting entity runs with the after-unnest pass."""
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {
                        "type": "fixed",
                        "public_id": "site_id",
                        "keys": ["site_code"],
                        "columns": ["site_code", "site_name"],
                    },
                    "measurement": {
                        "type": "entity",
                        "keys": ["site_code"],
                        "columns": ["site_code", "measure_a", "measure_b"],
                        "foreign_keys": [{"entity": "site", "local_keys": ["site_code"], "remote_keys": ["site_code"], "how": "left"}],
                        "unnest": {
                            "id_vars": ["site_code"],
                            "value_vars": ["measure_a", "measure_b"],
                            "var_name": "variable",
                            "value_name": "value",
                        },
                        "check_functional_dependency": False,
                    },
                }
            }
        )
        source = pd.DataFrame({"site_code": ["a", "b"], "measure_a": [1, 1], "measure_b": [2, 2]})
        parent = pd.DataFrame({"system_id": [1, 2], "site_code": ["a", "b"], "site_name": ["North", "South"]})
        normalizer = ShapeShifter(project=project, table_store=TableStore({"site": parent}))
        observed: list[str] = []

        async def get_source_subset(*_args: Any, **_kwargs: Any) -> pd.DataFrame:
            return source.copy()

        original_link = normalizer.linker.link_entity

        def record_link(entity_name: str) -> bool:
            if entity_name == "measurement":
                observed.append(normalizer.linker.link_pass)
            return original_link(entity_name)

        monkeypatch.setattr(normalizer, "get_subset", get_source_subset)
        monkeypatch.setattr(normalizer.linker, "link_entity", record_link)

        try:
            await normalizer._process_entity("measurement", SubsetService())
        finally:
            normalizer.duckdb_workspace.close()
            normalizer.loaders.close_all()

        assert observed == ["initial", "after_unnest"]
        assert normalizer.linker.link_pass == "initial"

    @pytest.mark.asyncio
    async def test_normalize_with_circular_dependency(self, survey_only_config: ShapeShiftProject):
        """Test that normalize raises error for circular dependencies."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        normalizer.project.table_names = ["site", "sample"]

        # Create circular dependency
        def mock_get_table(entity_name):
            mock_cfg = Mock()
            if entity_name == "site":
                mock_cfg.depends_on = {"sample"}
            else:
                mock_cfg.depends_on = {"site"}
            return mock_cfg

        with patch.object(normalizer.project, "get_table", side_effect=mock_get_table):
            with pytest.raises(ValueError, match="Circular or unresolved dependencies"):
                await normalizer.normalize()

    @pytest.mark.asyncio
    async def test_normalize_derived_entity_exposes_source_public_id_from_source_system_id(self):
        """Derived entities should carry parent references under the source public_id through unnesting."""
        survey_df = pd.DataFrame(
            {
                "property_1": ["alpha", "gamma"],
                "property_2": ["beta", "delta"],
            }
        )
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {
                        "columns": ["property_1", "property_2"],
                        "public_id": "site_id",
                    },
                    "site_property": {
                        "type": "entity",
                        "source": "site",
                        "public_id": "site_property_id",
                        "columns": ["site_id", "property_1", "property_2"],
                        "unnest": {
                            "id_vars": ["site_id"],
                            "value_vars": ["property_1", "property_2"],
                            "var_name": "property_name",
                            "value_name": "property_value",
                        },
                    },
                }
            }
        )

        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        result = normalizer.table_store["site_property"][["site_id", "property_name", "property_value"]].copy()
        result = result.sort_values(["site_id", "property_name"]).reset_index(drop=True)

        expected = pd.DataFrame(
            {
                "site_id": [1, 1, 2, 2],
                "property_name": ["property_1", "property_2", "property_1", "property_2"],
                "property_value": ["alpha", "beta", "gamma", "delta"],
            }
        )

        pd.testing.assert_frame_equal(result, expected)
        assert "system_id" in normalizer.table_store["site_property"].columns
        assert "site_property_id" in normalizer.table_store["site_property"].columns

    @pytest.mark.asyncio
    async def test_normalize_skips_fully_overlapping_unnest_and_its_dependents(self):
        """An incomplete unnest must not expose the source frame or block independent entities."""
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "survey": {"columns": ["id", "metric", "other"]},
                    "broken": {
                        "source": "survey",
                        "columns": ["id", "metric"],
                        "unnest": {
                            "id_vars": ["id", "metric"],
                            "value_vars": ["metric"],
                            "var_name": "variable",
                            "value_name": "value",
                        },
                    },
                    "dependent": {"source": "broken", "columns": ["id"]},
                    "independent": {"source": "survey", "columns": ["id", "other"]},
                }
            }
        )
        survey_df = pd.DataFrame({"id": [1], "metric": [10], "other": ["keep"]})
        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        assert "broken" not in normalizer.table_store
        assert "dependent" not in normalizer.table_store
        assert "independent" in normalizer.table_store
        assert "broken" in normalizer.incomplete_entities
        assert "dependent" in normalizer.incomplete_entities
        assert "overlap" in normalizer.incomplete_entities["broken"]
        assert "broken" in normalizer.incomplete_entities["dependent"]

    @pytest.mark.asyncio
    async def test_normalize_removes_partially_produced_entity_and_skips_dependents(self, monkeypatch):
        """A failure after storing an entity must not leave it available to caches or dependents."""
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "broken": {"columns": ["id"]},
                    "dependent": {"source": "broken", "columns": ["id"]},
                }
            }
        )
        normalizer = ShapeShifter(project=project)
        processed_entities: list[str] = []

        async def fail_after_store(entity: str, _subset_service: object) -> None:
            processed_entities.append(entity)
            normalizer.table_store[entity] = pd.DataFrame({"id": [1]})
            if entity == "broken":
                raise ValueError("late normalization failure")

        monkeypatch.setattr(normalizer, "_process_entity", fail_after_store)

        await normalizer.normalize(continue_on_error=True)

        assert processed_entities == ["broken"]
        assert "broken" not in normalizer.table_store
        assert "dependent" not in normalizer.table_store
        assert normalizer.incomplete_entities == {
            "broken": "late normalization failure",
            "dependent": "Skipped because prerequisite entity 'broken' is incomplete: late normalization failure",
        }

    @pytest.mark.asyncio
    async def test_normalize_applies_after_unnest_filters(self):
        """Filters staged after unnest should see generated var/value columns."""
        survey_df = pd.DataFrame(
            {
                "ph": [7.1, 8.2],
                "loi": [10.0, 11.0],
                "cond": [120.0, 130.0],
            }
        )
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "measurement": {
                        "type": "entity",
                        "source": "survey",
                        "columns": ["ph", "loi", "cond"],
                        "unnest": {
                            "value_vars": ["ph", "loi", "cond"],
                            "var_name": "value_name",
                            "value_name": "value",
                        },
                        "filters": [
                            {
                                "type": "query",
                                "stage": "after_unnest",
                                "query": "value_name in ['ph', 'loi']",
                            }
                        ],
                    }
                }
            }
        )

        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        result = normalizer.table_store["measurement"][["value_name", "value"]].copy()
        result = result.sort_values(["value_name", "value"]).reset_index(drop=True)

        expected = pd.DataFrame(
            {
                "value_name": ["loi", "loi", "ph", "ph"],
                "value": [10.0, 11.0, 7.1, 8.2],
            }
        )

        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.asyncio
    async def test_normalize_evaluates_deferred_formula_after_fk_linking(self):
        """Deferred DSL formulas should resolve after FK linking adds referenced columns."""
        survey_df = pd.DataFrame({"country_code": ["SE", "NO"]})
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "country": {
                        "type": "fixed",
                        "public_id": "country_id",
                        "keys": ["country_code"],
                        "columns": ["country_code", "country_name"],
                        "values": [["SE", "Sweden"], ["NO", "Norway"]],
                    },
                    "site": {
                        "type": "entity",
                        "columns": ["country_code"],
                        "depends_on": ["country"],
                        "foreign_keys": [
                            {
                                "entity": "country",
                                "local_keys": ["country_code"],
                                "remote_keys": ["country_code"],
                                "extra_columns": {"country_name": "country_name"},
                            }
                        ],
                        "extra_columns": {
                            "country_label": "=concat(country_name, ' / ', country_code)",
                        },
                    },
                }
            }
        )

        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        result = normalizer.table_store["site"][["country_code", "country_name", "country_label"]].copy()
        result = result.sort_values("country_code").reset_index(drop=True)

        expected = pd.DataFrame(
            {
                "country_code": ["NO", "SE"],
                "country_name": ["Norway", "Sweden"],
                "country_label": ["Norway / NO", "Sweden / SE"],
            }
        )
        expected["country_label"] = expected["country_label"].astype("string")

        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.asyncio
    async def test_normalize_evaluates_deferred_formula_after_unnesting(self):
        """Deferred DSL formulas should resolve after unnesting creates referenced columns."""
        survey_df = pd.DataFrame(
            {
                "material": ["peat", "clay"],
                "texture": ["fibrous", "dense"],
            }
        )
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "measurement": {
                        "type": "entity",
                        "source": "survey",
                        "columns": ["material", "texture"],
                        "extra_columns": {
                            "label": "=concat(value_name, ': ', value)",
                        },
                        "unnest": {
                            "value_vars": ["material", "texture"],
                            "var_name": "value_name",
                            "value_name": "value",
                        },
                    }
                }
            }
        )

        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        result = normalizer.table_store["measurement"][["value_name", "value", "label"]].copy()
        result = result.sort_values(["value_name", "value"]).reset_index(drop=True)

        expected = pd.DataFrame(
            {
                "value_name": ["material", "material", "texture", "texture"],
                "value": ["clay", "peat", "dense", "fibrous"],
                "label": ["material: clay", "material: peat", "texture: dense", "texture: fibrous"],
            }
        )
        expected["label"] = expected["label"].astype("string")

        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.asyncio
    async def test_normalize_evaluates_unnest_dependent_fk_key_before_linking(self):
        """Link local keys created by deferred formulas after unnesting."""
        survey_df = pd.DataFrame({"row_id": [1], "material": ["clay"], "texture": ["peat"]})
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "property_type": {
                        "type": "fixed",
                        "public_id": "property_type_id",
                        "keys": ["property_type_name"],
                        "columns": ["property_type_name"],
                        "values": [["material"], ["texture"]],
                    },
                    "site_property": {
                        "type": "entity",
                        "source": "survey",
                        "public_id": "site_property_id",
                        "keys": [],
                        "columns": ["row_id", "material", "texture"],
                        "foreign_keys": [
                            {
                                "entity": "property_type",
                                "local_keys": ["property_type_lookup_key"],
                                "remote_keys": ["property_type_name"],
                                "how": "inner",
                            }
                        ],
                        "unnest": {
                            "id_vars": ["row_id"],
                            "value_vars": ["material", "texture"],
                            "var_name": "property_type",
                            "value_name": "property_value",
                        },
                        "extra_columns": {
                            "property_type_lookup_key": "=concat(property_type, '')",
                            "property_type_label": "{property_type_id}:{property_type}",
                        },
                    },
                }
            }
        )

        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        result = normalizer.table_store["site_property"].sort_values("property_type").reset_index(drop=True)
        assert result["property_type_id"].tolist() == [1, 2]
        assert result["property_type_label"].tolist() == ["1:material", "2:texture"]
        assert not normalizer.unresolved_extra_columns

    @pytest.mark.asyncio
    async def test_normalize_does_not_restore_extra_columns_consumed_by_unnest(self):
        """Unnest should remove value variables while still resolving deferred extra columns."""
        survey_df = pd.DataFrame({"row_id": [1, 2]})
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "measurement": {
                        "type": "entity",
                        "source": "survey",
                        "columns": ["row_id"],
                        "extra_columns": {
                            "material": "peat",
                            "texture": "fibrous",
                            "label": "=concat(value_name, ': ', value)",
                        },
                        "unnest": {
                            "id_vars": ["row_id"],
                            "value_vars": ["material", "texture"],
                            "var_name": "value_name",
                            "value_name": "value",
                        },
                    }
                }
            }
        )
        normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": survey_df}))

        await normalizer.normalize()

        result = normalizer.table_store["measurement"]
        assert "material" not in result.columns
        assert "texture" not in result.columns

        actual = result[["row_id", "value_name", "value", "label"]].sort_values(["row_id", "value_name"]).reset_index(drop=True)
        expected = pd.DataFrame(
            {
                "row_id": [1, 1, 2, 2],
                "value_name": ["material", "texture", "material", "texture"],
                "value": ["peat", "fibrous", "peat", "fibrous"],
                "label": ["material: peat", "texture: fibrous", "material: peat", "texture: fibrous"],
            }
        )
        expected["label"] = expected["label"].astype("string")

        pd.testing.assert_frame_equal(actual, expected)
        assert "measurement" not in normalizer.unresolved_extra_columns

    @pytest.mark.asyncio
    async def test_normalize_tracks_unresolved_deferred_extra_columns(self):
        """Unresolved deferred extra_columns should be tracked for later validation reporting."""
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "fixed",
                        "public_id": "sample_id",
                        "keys": ["sample_name"],
                        "columns": ["sample_name"],
                        "values": [["Soil"]],
                        "extra_columns": {
                            "sample_label": "=concat(sample_name, ' / ', country_name)",
                        },
                    }
                }
            }
        )

        normalizer = ShapeShifter(project=project)

        await normalizer.normalize()

        assert "sample" in normalizer.unresolved_extra_columns
        assert normalizer.unresolved_extra_columns["sample"]["sample_label"]["expression"] == "=concat(sample_name, ' / ', country_name)"
        assert normalizer.unresolved_extra_columns["sample"]["sample_label"]["missing_dependencies"] == ["country_name"]

    def test_unnest_all(self, survey_only_config: ShapeShiftProject):
        """Test unnesting all entities."""
        df = pd.DataFrame({"col1": [1, 2]})
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore({"survey": df})

        site_df = pd.DataFrame({"site_id": [1], "Ort": ["Berlin"]})
        sample_df = pd.DataFrame({"sample_id": [1], "Type": ["Soil"]})
        normalizer.table_store["site"] = site_df
        normalizer.table_store["sample"] = sample_df

        with patch.object(normalizer, "unnest_entity") as mock_unnest:
            mock_unnest.side_effect = lambda entity: normalizer.table_store[entity]

            normalizer.unnest_all()

            # Should be called for all entities including survey
            assert mock_unnest.call_count == 3

    @pytest.mark.asyncio
    async def test_normalize_applies_sidecar_public_id_links(self, tmp_path: Path):
        """Normalization should populate public_id from committed sidecar links."""
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        project_file.write_text("entities: {}\n", encoding="utf-8")

        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "source": "survey",
                        "public_id": "sample_id",
                        "keys": ["sample_code"],
                        "columns": ["sample_code", "sample_name"],
                    }
                }
            },
            filename=str(project_file),
        )
        sidecar = MappingCatalog(
            metadata=Metadata(project="demo-project", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)),
            entities={
                "sample": EntityMapping(
                    local_key="sample_code",
                    public_id="sample_id",
                    links={
                        "S1": Link(
                            target_id=101,
                            source=LinkSource.MANUAL,
                            created_by="tester",
                            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                            committed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                        )
                    },
                )
            },
        )
        normalizer = ShapeShifter(
            project=project,
            default_entity="survey",
            table_store=TableStore({"survey": pd.DataFrame({"sample_code": ["S1", "S2"], "sample_name": ["A", "B"]})}),
        )

        with patch.object(normalizer.mapping_manager, "load", return_value=sidecar) as mock_load:
            await normalizer.normalize()

        mock_load.assert_called_once_with(str(project_file))
        assert normalizer.table_store["sample"]["sample_id"].iloc[0] == 101
        assert pd.isna(normalizer.table_store["sample"]["sample_id"].iloc[1])

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("sidecar_key", "expected_id"), [("S1", 101), (" S1 ", None)])
    async def test_normalize_keeps_sidecar_lookup_exact_when_trim_enabled(self, tmp_path: Path, sidecar_key: str, expected_id: int | None):
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        project_file.write_text("entities: {}\n", encoding="utf-8")
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "fixed",
                        "values": [[" S1 "]],
                        "public_id": "sample_id",
                        "keys": ["sample_code"],
                        "columns": ["sample_code"],
                        "trim_strings": True,
                    }
                }
            },
            filename=str(project_file),
        )
        sidecar = MappingCatalog(
            metadata=Metadata(project="demo-project", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)),
            entities={
                "sample": EntityMapping(
                    local_key="sample_code",
                    public_id="sample_id",
                    links={
                        sidecar_key: Link(
                            target_id=101,
                            source=LinkSource.MANUAL,
                            created_by="tester",
                            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                            committed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                        )
                    },
                )
            },
        )
        original_sidecar = sidecar.model_dump()
        normalizer = ShapeShifter(project=project)

        with patch.object(normalizer.mapping_manager, "load", return_value=sidecar):
            await normalizer.normalize()

        actual_id = normalizer.table_store["sample"]["sample_id"].iloc[0]
        if expected_id is None:
            assert pd.isna(actual_id)
        else:
            assert actual_id == expected_id
        assert sidecar.model_dump() == original_sidecar

    @pytest.mark.asyncio
    async def test_normalize_without_sidecar_keeps_existing_public_id_behavior(self, tmp_path: Path):
        """Normalization without a sidecar should still add an empty public_id column."""
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        project_file.write_text("entities: {}\n", encoding="utf-8")

        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "source": "survey",
                        "public_id": "sample_id",
                        "keys": ["sample_code"],
                        "columns": ["sample_code"],
                    }
                }
            },
            filename=str(project_file),
        )
        normalizer = ShapeShifter(
            project=project,
            default_entity="survey",
            table_store=TableStore({"survey": pd.DataFrame({"sample_code": ["S1", "S2"]})}),
        )

        await normalizer.normalize()

        assert "sample_id" in normalizer.table_store["sample"].columns
        assert normalizer.table_store["sample"]["sample_id"].isna().all()

    @pytest.mark.asyncio
    async def test_normalize_prefers_manual_over_reconciliation_links(self, tmp_path: Path):
        """Manual committed links should win over reconciliation links for the same key."""
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        project_file.write_text("entities: {}\n", encoding="utf-8")

        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "source": "survey",
                        "public_id": "sample_id",
                        "keys": ["sample_code", "site_code"],
                        "columns": ["site_code", "sample_code"],
                    }
                }
            },
            filename=str(project_file),
        )
        encoded_key = encode_local_key(["site_code", "sample_code"], ["SEAD", "S1"])
        sidecar = MappingCatalog(
            metadata=Metadata(project="demo-project", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)),
            entities={
                "sample": EntityMapping(
                    local_key=["site_code", "sample_code"],
                    public_id="sample_id",
                    links={
                        encoded_key: Link(
                            target_id=101,
                            source=LinkSource.MANUAL,
                            created_by="tester",
                            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                            committed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                        )
                    },
                )
            },
        )
        normalizer = ShapeShifter(
            project=project,
            default_entity="survey",
            table_store=TableStore({"survey": pd.DataFrame({"site_code": ["SEAD"], "sample_code": ["S1"]})}),
        )

        with patch.object(normalizer.mapping_manager, "load", return_value=sidecar):
            await normalizer.normalize()

        assert normalizer.table_store["sample"]["sample_id"].tolist() == [101]

    @pytest.mark.asyncio
    async def test_normalize_skips_draft_sidecar_links(self, tmp_path: Path):
        """Draft sidecar links must not be applied during normalization."""
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        project_file.write_text("entities: {}\n", encoding="utf-8")

        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "sample": {
                        "type": "entity",
                        "source": "survey",
                        "public_id": "sample_id",
                        "keys": ["sample_code"],
                        "columns": ["sample_code"],
                    }
                }
            },
            filename=str(project_file),
        )
        sidecar = MappingCatalog(
            metadata=Metadata(project="demo-project", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)),
            entities={
                "sample": EntityMapping(
                    local_key="sample_code",
                    public_id="sample_id",
                    links={
                        "S1": Link(
                            target_id=101,
                            source=LinkSource.MANUAL,
                            created_by="tester",
                            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                            committed_at=None,
                        )
                    },
                )
            },
        )
        normalizer = ShapeShifter(
            project=project,
            default_entity="survey",
            table_store=TableStore({"survey": pd.DataFrame({"sample_code": ["S1"]})}),
        )

        with patch.object(normalizer.mapping_manager, "load", return_value=sidecar):
            await normalizer.normalize()

        assert normalizer.table_store["sample"]["sample_id"].tolist() == [None]

    @pytest.mark.asyncio
    async def test_normalize_applies_owned_links_offline_and_keeps_child_foreign_keys_local(self, tmp_path: Path):
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        project_file.write_text("entities: {}\n", encoding="utf-8")
        (project_dir / "shapeshifter.reconciliation.yml").write_text(
            """version: "3.0"
service_url: http://localhost:8000
entities:
  site:
    site_code:
      source: null
      property_mappings: {}
      remote:
        service_type: site
        columns: []
      auto_accept_threshold: 0.95
      review_threshold: 0.7
      mapping:
        - local_key_value: B
          source_value: B
          status: accepted
          target_id: 999
""",
            encoding="utf-8",
        )

        def make_project() -> ShapeShiftProject:
            return ShapeShiftProject(
                cfg={
                    "entities": {
                        "site": {
                            "type": "fixed",
                            "public_id": "site_id",
                            "keys": ["site_code"],
                            "columns": ["system_id", "site_id", "site_code"],
                            "values": [[1, 10, "A"], [2, 20, "B"], [3, 30, "C"], [4, 40, "D"]],
                        },
                        "sample": {
                            "type": "fixed",
                            "public_id": "sample_id",
                            "keys": ["sample_code"],
                            "columns": ["system_id", "sample_id", "sample_code"],
                            "values": [[1, 500, "S-B"]],
                            "depends_on": ["site"],
                            "extra_columns": {"site_ref": 2},
                            "foreign_keys": [
                                {"entity": "site", "local_keys": ["site_ref"], "remote_keys": ["system_id"]},
                            ],
                        },
                    }
                },
                filename=str(project_file),
            )

        committed_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        sidecar = MappingCatalog(
            metadata=Metadata(project="demo-project", created_at=committed_at),
            entities={
                "site": EntityMapping(
                    local_key="site_code",
                    public_id="site_id",
                    links={
                        "A": Link(
                            target_id=111,
                            source=LinkSource.RECONCILIATION,
                            created_by="reconciliation",
                            created_at=committed_at,
                            committed_at=committed_at,
                            owner=LinkOwner(entity_name="site", target_field="site_code"),
                            verified_at=None,
                        ),
                        "B": Link(
                            target_id=222,
                            source=LinkSource.RECONCILIATION,
                            created_by="legacy",
                            created_at=committed_at,
                        ),
                        "C": Link(
                            target_id=333,
                            source=LinkSource.IMPORT,
                            created_by="import",
                            created_at=committed_at,
                        ),
                        "D": Link(
                            target_id=444,
                            source=LinkSource.RECONCILIATION,
                            created_by="legacy",
                            created_at=committed_at,
                            committed_at=committed_at,
                        ),
                    },
                )
            },
        )
        MappingManager().save(sidecar, str(project_file))

        results = []
        with patch("httpx.AsyncClient.request", side_effect=AssertionError("Normalization must not make network requests")):
            for _ in range(2):
                normalizer = ShapeShifter(project=make_project())
                await normalizer.normalize()
                sites = normalizer.table_store["site"].set_index("site_code")
                results.append(
                    (
                        {key: int(value) for key, value in sites["site_id"].items()},
                        [int(value) for value in normalizer.table_store["sample"]["site_id"]],
                        {key: int(value) for key, value in sites["system_id"].items()},
                    )
                )

        expected_public_ids = {"A": 111, "B": 20, "C": 30, "D": 444}
        expected_parent_system_ids = {"A": 1, "B": 2, "C": 3, "D": 4}
        assert results == [
            (expected_public_ids, [2], expected_parent_system_ids),
            (expected_public_ids, [2], expected_parent_system_ids),
        ]
        assert results[0][1][0] == results[0][2]["B"]
        assert results[0][1][0] != results[0][0]["B"]

    def test_log_shapes_writes_tsv(self, tmp_path: Path, survey_only_config: ShapeShiftProject):
        """log_shapes should write table shapes TSV next to target."""
        normalizer = ShapeShifter(project=survey_only_config, default_entity="survey")
        normalizer.table_store = TableStore(
            {
                "survey": pd.DataFrame({"a": [1, 2], "b": [3, 4]}),
                "site": pd.DataFrame({"x": [1], "y": [2]}),
            }
        )

        target = tmp_path / "output.xlsx"
        normalizer.log_shapes(str(target))

        tsv_path = tmp_path / "table_shapes.tsv"
        assert tsv_path.exists()
        content = tsv_path.read_text().strip().splitlines()
        assert content[0] == "entity\tnum_rows\tnum_columns"
        assert len(content) == 3  # header + two entities

    def test_resolve_loader_with_data_source(self):
        """Test resolve_loader with data_source configured."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "data_source": "postgres_db"}}
        options = {"data_sources": {"postgres_db": {"driver": "postgresql", "options": {"host": "localhost"}}}}

        project = ShapeShiftProject(cfg={"entities": entities, "options": options}, filename="test-config.yml")
        table_cfg: TableConfig = project.get_table("site")

        normalizer = ShapeShifter(project=project, default_entity="site")

        # This will fail if the loader type isn't registered, but we're testing the logic
        # In real code, the DataLoaders would be registered
        try:
            loader = normalizer.loaders.resolve_loader(table_cfg)
            # If it succeeds, check it's not None (depends on DataLoaders being registered)
            assert loader is not None
        except KeyError:
            # Expected if the loader type isn't registered
            pass

    def test_resolve_loader_with_type(self):
        """Test resolve_loader with type configured."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "type": "fixed"}}
        options: dict[str, dict[str, Any]] = {}

        project = ShapeShiftProject(cfg={"entities": entities, "options": options}, filename="test-config.yml")
        table_cfg: TableConfig = project.get_table("site")
        normalizer = ShapeShifter(project=project, default_entity="site")

        # This will fail if the loader type isn't registered
        try:
            loader = normalizer.loaders.resolve_loader(table_cfg)
            # Test passes if no exception and loader is returned
            assert loader is not None
        except KeyError:
            # Expected if the loader type isn't registered
            pass

    def test_resolve_loader_no_loader(self):
        """Test resolve_loader returns None when no loader available."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}
        options: dict[str, dict[str, Any]] = {}

        project = ShapeShiftProject(cfg={"entities": entities, "options": options}, filename="test-config.yml")
        table_cfg: TableConfig = project.get_table("site")
        normalizer = ShapeShifter(project=project, default_entity="site")

        loader: DataLoader | None = normalizer.loaders.resolve_loader(table_cfg)

        # Should return None or log warning
        assert loader is None


def _normalizer_call_label(call: ast.Call) -> str:
    """Return a dotted name for one call expression."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parts: list[str] = [func.attr]
        value = func.value
        while isinstance(value, ast.Attribute):
            parts.append(value.attr)
            value = value.value
        if isinstance(value, ast.Name):
            parts.append(value.id)
        return ".".join(reversed(parts))
    return ast.dump(func)


def _ordered_calls(node: ast.AST) -> list[ast.Call]:
    """Return the calls inside a node in source order."""
    calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
    return sorted(calls, key=lambda call: (call.lineno, call.col_offset))


def _process_entity_function() -> ast.FunctionDef | ast.AsyncFunctionDef:
    """Return the parsed body of ``ShapeShifter._process_entity``."""
    source_path = Path(src_normalizer.__file__)
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "ShapeShifter":
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == "_process_entity":
                    return child
    raise AssertionError("ShapeShifter._process_entity was not found")


def test_process_entity_post_link_stages_match_the_baseline_projection_contract() -> None:
    """Every pipeline stage after the last link is covered by the baseline projection rules.

    The foreign-key baseline truncates the saved entity config so that it reaches
    one linking pass. That is only correct while the stages that run after the
    last ``_link_entity`` call are the ones the projection already handles:

    - stage filters (after_link, after_unnest)
    - unnest-dependent deduplication
    - duplicate-key checks and empty-row drops
    - identity columns and mapping-sidecar links
    - deferred retry
    - extra-column verification and column reordering

    A new stage call in this region fails the test until the projection rules and
    this list are updated together.
    """
    process_entity = _process_entity_function()

    link_calls: list[ast.Call] = [
        call
        for statement in process_entity.body
        for call in _ordered_calls(statement)
        if _normalizer_call_label(call) == "self._link_entity"
    ]
    assert link_calls, "_process_entity no longer links entities"

    link_passes: list[str] = [
        keyword.value.value for call in link_calls for keyword in call.keywords if keyword.arg == "link_pass"  # type: ignore[attr-defined]
    ]
    assert link_passes == ["initial", "after_unnest"]

    last_link = link_calls[-1]
    last_statement_index: int = max(index for index, statement in enumerate(process_entity.body) if last_link in _ordered_calls(statement))

    post_link_calls: list[str] = []
    for index, statement in enumerate(process_entity.body):
        if index < last_statement_index:
            continue
        for call in _ordered_calls(statement):
            if index == last_statement_index and call.lineno <= last_link.lineno:
                continue
            post_link_calls.append(_normalizer_call_label(call))

    # Plain collection helpers inside the same statements are not pipeline stages.
    ignored_helpers: set[str] = {"set", "table_cfg.extra_columns.items", "self.unresolved_extra_columns.pop"}
    stages: list[str] = [call for call in post_link_calls if call not in ignored_helpers]

    assert stages == [
        "self._evaluate_deferred_extra_columns",
        "apply_filters",
        "self.drop_duplicates",
        "drop_empty_rows",
        "self._check_duplicate_keys",
        "add_system_id",
        "table_cfg.add_public_id_column",
        "self._apply_mapping_sidecar_links",
        "self.retry_linking",
        "self.extra_col_evaluator.get_unresolved_extra_columns",
        "self.extra_col_evaluator.verify_extra_columns",
        "self.project.reorder_columns",
    ], (
        "The pipeline stages after the last link changed. Update "
        "backend/app/services/link_baseline_service.py so the temporary config still "
        "reproduces a link input, then update this contract."
    )


class TestExtraColumnFillsPublicId:
    """An extra column can supply the values of the entity's public_id column."""

    @staticmethod
    async def _normalize(expression: str) -> ShapeShifter:
        project = ShapeShiftProject(
            cfg={
                "entities": {
                    "genus": {
                        "public_id": "genus_id",
                        "keys": [],
                        "columns": ["sead_genus_id", "genus_name"],
                        "extra_columns": {"genus_id": expression},
                    }
                }
            }
        )
        source = pd.DataFrame({"sead_genus_id": [830, None], "genus_name": ["Hordeum", "Arnebia"]})
        normalizer = ShapeShifter(project=project, default_entity="sheet", table_store=TableStore({"sheet": source}))
        await normalizer.normalize()
        return normalizer

    @pytest.mark.asyncio
    async def test_copies_source_ids(self):
        normalizer = await self._normalize("sead_genus_id")

        ids = normalizer.table_store["genus"]["genus_id"]
        assert ids[0] == 830
        assert pd.isna(ids[1])
        assert not normalizer.unresolved_extra_columns

    @pytest.mark.asyncio
    async def test_unresolved_expression_is_reported(self):
        """The public_id column is always added, so its presence does not mean that the expression was evaluated."""
        normalizer = await self._normalize("=to_int(missing_column)")

        assert normalizer.table_store["genus"]["genus_id"].isna().all()
        assert normalizer.unresolved_extra_columns["genus"]["genus_id"]["missing_dependencies"] == ["missing_column"]
