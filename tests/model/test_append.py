"""Tests for append configuration parsing and validation."""

import pandas as pd
import pytest

from src.model import TableConfig


class TestAppendConfigurationParsing:
    """Test parsing of append configurations from YAML-like dictionaries."""

    def test_no_append_configuration(self):
        """Test entity without append configuration."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "keys": ["key1"],
                "columns": ["key1", "col1"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert table_cfg.has_append is False
        assert table_cfg.append_configs == []
        assert table_cfg.append_mode == "all"

    def test_single_append_configuration(self):
        """Test entity with single append item."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "keys": ["key1"],
                "columns": ["key1", "col1"],
                "depends_on": [],
                "append": [
                    {
                        "type": "fixed",
                        "values": [["val1"], ["val2"]],
                    }
                ],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert table_cfg.has_append is True
        assert len(table_cfg.append_configs) == 1
        assert table_cfg.append_configs[0]["type"] == "fixed"

    def test_multiple_append_configurations(self):
        """Test entity with multiple append items."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "keys": ["key1"],
                "columns": ["key1", "col1"],
                "depends_on": [],
                "append": [
                    {"type": "fixed", "values": [["val1"]]},
                    {"type": "fixed", "values": [["val2"]]},
                    {"type": "entity", "source": "other_entity"},
                ],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert table_cfg.has_append is True
        assert len(table_cfg.append_configs) == 3

    def test_append_mode_default(self):
        """Test default append_mode is 'all'."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
                "append": [{"type": "fixed", "values": []}],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        assert table_cfg.append_mode == "all"

    def test_append_mode_distinct(self):
        """Test explicit append_mode setting."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
                "append": [{"type": "fixed", "values": []}],
                "append_mode": "distinct",
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        assert table_cfg.append_mode == "distinct"


class TestAppendDependencyResolution:
    """Test dependency resolution for append configurations."""

    def test_append_adds_source_to_dependencies(self):
        """Test that append source is added to depends_on."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
                "append": [
                    {"type": "entity", "source": "source_entity"},
                ],
            },
            "source_entity": {
                "public_id": "source_id",
                "columns": [],
                "depends_on": [],
            },
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert "source_entity" in table_cfg.depends_on

    def test_append_multiple_sources_in_dependencies(self):
        """Test multiple append sources are added to depends_on."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": ["manual_dep"],
                "append": [
                    {"type": "entity", "source": "source1"},
                    {"type": "entity", "source": "source2"},
                ],
            },
            "source1": {"columns": [], "depends_on": []},
            "source2": {"columns": [], "depends_on": []},
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert "source1" in table_cfg.depends_on
        assert "source2" in table_cfg.depends_on
        assert "manual_dep" in table_cfg.depends_on

    def test_append_fixed_no_dependency(self):
        """Test that fixed append doesn't add dependencies."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
                "append": [
                    {"type": "fixed", "values": [["val"]]},
                ],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        # Should only have explicit dependencies, no append-related ones
        assert len(table_cfg.depends_on) == 0


class TestAppendPropertyInheritance:
    """Test property inheritance from parent to append items."""

    def test_create_append_config_inherits_keys(self):
        """Test that append config inherits keys from parent."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "keys": ["key1", "key2"],
                "columns": ["key1", "key2", "col1"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "fixed", "values": []}

        merged = table_cfg.create_append_config(append_data)

        # Keys come from a set, so order may vary
        assert set(merged["keys"]) == {"key1", "key2"}

    def test_create_append_config_inherits_surrogate_id(self):
        """Test that append config inherits public_id."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "keys": [],
                "columns": [],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "fixed", "values": []}

        merged = table_cfg.create_append_config(append_data)

        assert merged["public_id"] == "test_id"

    def test_create_append_config_can_override_source(self):
        """Test that append config can override source."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "source": "parent_source",
                "columns": [],
                "depends_on": [],
            },
            "parent_source": {"columns": [], "depends_on": []},
            "append_source": {"columns": [], "depends_on": []},
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"source": "append_source"}

        merged = table_cfg.create_append_config(append_data)

        assert merged["source"] == "append_source"

    def test_create_append_config_inherits_columns(self):
        """Test that append config inherits columns by default."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["col1", "col2"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "fixed"}

        merged = table_cfg.create_append_config(append_data)

        assert merged["columns"] == ["col1", "col2"]

    def test_create_append_config_can_override_columns(self):
        """Test that append config can specify different columns."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["col1", "col2"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"columns": ["col3", "col4"]}

        merged = table_cfg.create_append_config(append_data)

        assert merged["columns"] == ["col3", "col4"]

    def test_create_append_config_with_values(self):
        """Test that append config includes values property."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        values_data = [["val1"], ["val2"]]
        append_data = {"type": "fixed", "values": values_data}

        merged = table_cfg.create_append_config(append_data)

        assert merged["values"] == values_data

    def test_create_append_config_inherits_type(self):
        """Test that append config inherits type from parent."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "type": "entity",
                "columns": [],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {}

        merged = table_cfg.create_append_config(append_data)

        assert merged["type"] == "entity"

    def test_create_append_config_can_override_type(self):
        """Test that append config can override type."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "type": "entity",
                "columns": [],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "fixed"}

        merged = table_cfg.create_append_config(append_data)

        assert merged["type"] == "fixed"

    def test_create_append_config_filters_public_id_from_columns(self):
        """Test that append config filters public_id from columns list."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["test_id", "name", "value"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "sql", "query": "SELECT * FROM test"}

        merged = table_cfg.create_append_config(append_data)

        # public_id should be filtered out from columns
        assert merged["columns"] == ["name", "value"]
        assert "test_id" not in merged["columns"]

    def test_create_append_config_preserves_columns_without_public_id(self):
        """Test that append config preserves columns when public_id not in list."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["name", "value"],  # public_id not in columns
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "sql", "query": "SELECT * FROM test"}

        merged = table_cfg.create_append_config(append_data)

        # Columns should remain unchanged
        assert merged["columns"] == ["name", "value"]

    def test_create_append_config_no_public_id_defined(self):
        """Test that append config works without public_id."""
        cfg = {
            "test_entity": {
                "columns": ["id", "name", "value"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        append_data = {"type": "fixed", "values": [[1, "A", 100]]}

        merged = table_cfg.create_append_config(append_data)

        # Columns should remain unchanged
        assert merged["columns"] == ["id", "name", "value"]

    def test_source_append_does_not_inherit_type_from_fixed_parent(self):
        """Test that source-based append doesn't inherit type: fixed from parent."""
        cfg = {
            "parent": {
                "type": "fixed",
                "values": [],
                "public_id": "parent_id",
                "keys": ["id"],
                "columns": ["id", "name"],
                "depends_on": [],
            },
            "source_entity": {
                "keys": ["id"],
                "columns": ["id", "name"],
                "depends_on": [],
            },
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="parent")
        append_data = {"source": "source_entity"}

        merged = table_cfg.create_append_config(append_data)

        # Should NOT inherit type from parent
        assert "type" not in merged or merged.get("type") is None
        # Should NOT inherit values from parent
        assert "values" not in merged or merged.get("values") is None
        # Should have source
        assert merged["source"] == "source_entity"

    def test_source_append_does_not_inherit_query_from_sql_parent(self):
        """Test that source-based append doesn't inherit query from SQL parent."""
        cfg = {
            "parent": {
                "type": "sql",
                "query": "SELECT * FROM parent_table",
                "data_source": "test_db",
                "public_id": "parent_id",
                "keys": ["id"],
                "columns": ["id", "name"],
                "depends_on": [],
            },
            "source_entity": {
                "keys": ["id"],
                "columns": ["id", "name"],
                "depends_on": [],
            },
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="parent")
        append_data = {"source": "source_entity"}

        merged = table_cfg.create_append_config(append_data)

        # Should NOT inherit loader-driving fields
        assert "type" not in merged or merged.get("type") is None
        assert "query" not in merged or merged.get("query") is None
        assert "data_source" not in merged or merged.get("data_source") is None
        # Should have source
        assert merged["source"] == "source_entity"

    def test_source_append_still_inherits_safe_properties(self):
        """Test that source-based append still inherits safe processing properties."""
        cfg = {
            "parent": {
                "type": "fixed",
                "values": [],
                "public_id": "parent_id",
                "keys": ["id"],
                "columns": ["id", "name"],
                "drop_duplicates": True,
                "drop_empty_rows": True,
                "depends_on": [],
            },
            "source_entity": {
                "keys": ["id"],
                "columns": ["id", "name"],
                "depends_on": [],
            },
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="parent")
        append_data = {"source": "source_entity"}

        merged = table_cfg.create_append_config(append_data)

        # Should NOT inherit type/values
        assert "type" not in merged or merged.get("type") is None
        assert "values" not in merged or merged.get("values") is None
        # Should inherit safe properties
        assert merged["drop_duplicates"] is True
        assert merged["drop_empty_rows"] is True
        # Should have source
        assert merged["source"] == "source_entity"

    def test_non_source_append_still_inherits_type_for_backward_compatibility(self):
        """Test that non-source append (e.g., fixed) still inherits type for backward compat."""
        cfg = {
            "parent": {
                "type": "sql",
                "query": "SELECT * FROM parent",
                "public_id": "parent_id",
                "keys": ["id"],
                "columns": ["id", "name"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="parent")
        # Append without source - should inherit type
        append_data = {"values": [["test"]], "type": "fixed"}

        merged = table_cfg.create_append_config(append_data)

        # Should use type from append_data
        assert merged["type"] == "fixed"
        assert merged["values"] == [["test"]]


class TestColumnRenaming:
    """Test column renaming functionality for append configurations."""

    def test_apply_column_renaming_align_by_position(self):
        """Test align_by_position renames columns by position."""
        cfg = {
            "test_entity": {
                "columns": ["id", "name", "type"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        # Simulate append config with different column names
        table_cfg.entity_cfg["align_by_position"] = True

        df = pd.DataFrame(
            {
                "old_id": [1, 2],
                "legacy_name": ["A", "B"],
                "category": ["X", "Y"],
            }
        )

        # Pass parent columns for alignment
        result = table_cfg.apply_column_renaming(df, parent_columns=["id", "name", "type"])

        # Columns should be renamed to match parent's columns
        assert list(result.columns) == ["id", "name", "type"]
        assert result["id"].tolist() == [1, 2]
        assert result["name"].tolist() == ["A", "B"]
        assert result["type"].tolist() == ["X", "Y"]

    def test_apply_column_renaming_column_mapping(self):
        """Test column_mapping renames specific columns."""
        cfg = {
            "test_entity": {
                "columns": ["id", "name", "type"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        table_cfg.entity_cfg["column_mapping"] = {
            "old_id": "id",
            "person": "name",
            "cat": "type",
        }

        df = pd.DataFrame(
            {
                "old_id": [1, 2],
                "person": ["A", "B"],
                "cat": ["X", "Y"],
            }
        )

        result = table_cfg.apply_column_renaming(df)

        # Columns should be renamed according to mapping
        assert list(result.columns) == ["id", "name", "type"]
        assert result["id"].tolist() == [1, 2]

    def test_apply_column_renaming_no_renaming(self):
        """Test that no renaming occurs when neither option is set."""
        cfg = {
            "test_entity": {
                "columns": ["id", "name"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        df = pd.DataFrame(
            {
                "id": [1, 2],
                "name": ["A", "B"],
            }
        )

        result = table_cfg.apply_column_renaming(df)

        # Columns should remain unchanged
        assert list(result.columns) == ["id", "name"]

    def test_apply_column_renaming_align_by_position_with_system_id(self):
        """Test align_by_position excludes system_id and public_id from alignment."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["id", "name"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        table_cfg.entity_cfg["align_by_position"] = True

        # DataFrame has system_id which should not be aligned
        df = pd.DataFrame(
            {
                "old_id": [1, 2],
                "legacy_name": ["A", "B"],
                "system_id": [10, 20],
            }
        )

        # Pass parent columns for alignment
        result = table_cfg.apply_column_renaming(df, parent_columns=["id", "name"])

        # Only old_id and legacy_name should be renamed, system_id preserved
        assert "id" in result.columns
        assert "name" in result.columns
        assert "system_id" in result.columns
        assert result["system_id"].tolist() == [10, 20]

    def test_apply_column_renaming_column_count_mismatch(self):
        """Test align_by_position raises error on column count mismatch."""
        cfg = {
            "test_entity": {
                "columns": ["id", "name", "type"],  # 3 columns
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        table_cfg.entity_cfg["align_by_position"] = True

        # DataFrame has only 2 columns
        df = pd.DataFrame(
            {
                "old_id": [1, 2],
                "legacy_name": ["A", "B"],
            }
        )

        # Pass parent columns (3 columns) - should raise error
        with pytest.raises(ValueError, match="Column count mismatch"):
            table_cfg.apply_column_renaming(df, parent_columns=["id", "name", "type"])

    def test_apply_column_renaming_missing_source_column(self):
        """Test column_mapping raises error when source column doesn't exist."""
        cfg = {
            "test_entity": {
                "columns": ["id", "name"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")
        table_cfg.entity_cfg["column_mapping"] = {"missing_col": "id"}

        df = pd.DataFrame(
            {
                "actual_col": [1, 2],
            }
        )

        with pytest.raises(ValueError, match="Columns specified in column_mapping not found"):
            table_cfg.apply_column_renaming(df)


class TestAppendEdgeCases:
    """Test edge cases and error conditions."""

    def test_empty_append_list(self):
        """Test entity with empty append list."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
                "append": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert table_cfg.has_append is False
        assert table_cfg.append_configs == []

    def test_append_none_treated_as_empty(self):
        """Test that append: null is treated as no append."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": [],
                "depends_on": [],
                "append": None,
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        assert table_cfg.has_append is False
        assert table_cfg.append_configs == []


class TestGetSubTablesConfigs:
    """Test get_configured_tables() method."""

    def test_base_only_no_append(self):
        """Test entity without append returns only base config."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["id", "name"],
                "depends_on": [],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())
        assert len(tables) == 1
        assert tables[0].entity_cfg == table_cfg.entity_cfg
        assert tables[0] is table_cfg

    def test_base_plus_one_append(self):
        """Test entity with one append returns base + append config."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["id", "name"],
                "depends_on": [],
                "append": [{"type": "fixed", "values": ["A", "B"]}],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())
        assert len(tables) == 2
        assert tables[0].entity_name == "test_entity"
        assert tables[0].entity_cfg == table_cfg.entity_cfg

        assert tables[1].entity_name == "test_entity__append_0"
        assert tables[1].entity_cfg == {
            "public_id": "test_id",
            "values": ["A", "B"],
            "type": "fixed",
            "columns": ["id", "name"],
        }

    def test_append_inherits_effective_trim_strings_setting(self):
        project_enabled = TableConfig(
            entities_cfg={
                "test_entity": {
                    "columns": ["name"],
                    "append": [{"type": "fixed", "values": [["  append  "]]}],
                }
            },
            entity_name="test_entity",
            project_options={"trim_strings": True},
        )
        project_enabled_configs = list(project_enabled.get_sub_table_configs())

        assert project_enabled.trim_strings is True
        assert project_enabled_configs[1].trim_strings is True

        entity_disabled = TableConfig(
            entities_cfg={
                "test_entity": {
                    "columns": ["name"],
                    "trim_strings": False,
                    "append": [{"type": "fixed", "values": [["  append  "]], "trim_strings": True}],
                }
            },
            entity_name="test_entity",
            project_options={"trim_strings": True},
        )
        entity_disabled_configs = list(entity_disabled.get_sub_table_configs())

        assert entity_disabled.trim_strings is False
        assert entity_disabled_configs[1].trim_strings is False

    def test_base_plus_multiple_append(self):
        """Test entity with multiple append items."""
        cfg = {
            "source_entity": {
                "public_id": "src_id",
                "columns": ["id", "name"],
                "depends_on": [],
            },
            "test_entity": {
                "public_id": "test_id",
                "columns": ["id", "name"],
                "depends_on": [],
                "append": [
                    {"type": "fixed", "values": ["A", "B"]},
                    {"type": "entity", "source": "source_entity"},
                    {"type": "sql", "data_source": "db", "values": "SELECT * FROM table"},
                ],
            },
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())
        assert len(tables) == 4
        assert tables[0].entity_name == "test_entity"
        assert tables[1].entity_name == "test_entity__append_0"
        assert tables[2].entity_name == "test_entity__append_1"
        assert tables[3].entity_name == "test_entity__append_2"

    def test_append_config_inherits_keys(self):
        """Test that append configs inherit keys from parent."""
        cfg = {
            "test_entity": {
                "keys": ["parent_key1", "parent_key2"],
                "public_id": "test_id",
                "columns": ["col1", "col2"],
                "depends_on": [],
                "append": [{"type": "fixed", "values": ["A"]}],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())
        append_cfg = tables[1]

        assert set(append_cfg.keys) == {"parent_key1", "parent_key2"}

    def test_append_config_inherits_surrogate_id(self):
        """Test that append configs inherit public_id from parent."""
        cfg = {
            "test_entity": {
                "public_id": "parent_surrogate",
                "columns": ["id", "name"],
                "depends_on": [],
                "append": [{"type": "fixed", "values": ["A"]}],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())
        append_cfg = tables[1]

        assert append_cfg.public_id == "parent_surrogate"

    def test_append_config_can_override_columns(self):
        """Test that append configs can override columns."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["a", "b", "c"],
                "depends_on": [],
                "append": [{"type": "fixed", "values": [1, 2, 3], "columns": ["a", "x", "y"]}],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())
        append_cfg = tables[1]

        assert append_cfg.columns == ["a", "x", "y"]

    def test_append_config_type_inheritance(self):
        """Test that append configs inherit type correctly."""
        cfg = {
            "test_entity": {
                "public_id": "test_id",
                "columns": ["id", "name"],
                "type": "entity",  # Parent type
                "depends_on": [],
                "append": [
                    {"values": [1, 2]},  # Should default to parent type
                    {"type": "fixed", "values": [3, 5]},  # Should use explicit type
                ],
            }
        }

        table_cfg = TableConfig(entities_cfg=cfg, entity_name="test_entity")

        tables = list(table_cfg.get_sub_table_configs())

        assert tables[0].type != "fixed"  # Parent
        assert tables[1].type != "fixed"  # Inherits "data" from parent
        assert tables[2].type == "fixed"  # Explicit "fixed"
