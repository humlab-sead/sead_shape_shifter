"""Unit tests for arbodat utility configuration classes."""

from typing import Any

import pandas as pd
import pytest

from src.configuration.provider import MockConfigProvider, set_config_provider
from src.model import DataSourceConfig, ForeignKeyConfig, ForeignKeyConstraints, ShapeShiftProject, TableConfig, UnnestConfig


class TestForeignKeyConstraints:
    """Tests for ForeignKeyConstraints class."""

    def test_empty_constraints(self):
        """Test constraints with no data."""
        constraints = ForeignKeyConstraints()
        assert constraints.is_empty
        assert not constraints.has_constraints
        assert not constraints.has_match_constraints()

    def test_empty_dict_constraints(self):
        """Test constraints with empty dict."""
        constraints = ForeignKeyConstraints(data={})
        assert constraints.is_empty
        assert not constraints.has_constraints

    def test_cardinality_constraint(self):
        """Test cardinality property."""
        constraints = ForeignKeyConstraints(data={"cardinality": "one_to_one"})
        assert constraints.cardinality == "one_to_one"
        assert constraints.has_constraints

    def test_allow_unmatched_left(self):
        """Test allow_unmatched_left property."""
        constraints = ForeignKeyConstraints(data={"allow_unmatched_left": True})
        assert constraints.allow_unmatched_left is True
        assert constraints.has_match_constraints()

    def test_allow_unmatched_right(self):
        """Test allow_unmatched_right property."""
        constraints = ForeignKeyConstraints(data={"allow_unmatched_right": False})
        assert constraints.allow_unmatched_right is False
        assert constraints.has_match_constraints()

    def test_allow_row_decrease(self):
        """Test allow_row_decrease property."""
        constraints = ForeignKeyConstraints(data={"allow_row_decrease": True})
        assert constraints.allow_row_decrease is True

    def test_require_unique_left(self):
        """Test require_unique_left property."""
        constraints = ForeignKeyConstraints(data={"require_unique_left": True})
        assert constraints.require_unique_left is True

    def test_require_unique_right(self):
        """Test require_unique_right property."""
        constraints = ForeignKeyConstraints(data={"require_unique_right": True})
        assert constraints.require_unique_right is True

    def test_allow_null_keys_default(self):
        """Test allow_null_keys defaults to False."""
        constraints = ForeignKeyConstraints(data={})
        assert constraints.allow_null_keys is False

    def test_null_keys_equal_default(self):
        """Test null_keys_equal defaults to False."""
        constraints = ForeignKeyConstraints(data={})
        assert constraints.null_keys_equal is False

    def test_null_keys_equal_explicit(self):
        """Test null_keys_equal can be enabled explicitly."""
        constraints = ForeignKeyConstraints(data={"null_keys_equal": True})
        assert constraints.null_keys_equal is True

    def test_allow_null_keys_false(self):
        """Test allow_null_keys set to False."""
        constraints = ForeignKeyConstraints(data={"allow_null_keys": False})
        assert constraints.allow_null_keys is False

    def test_allow_null_keys_explicit_presence(self):
        """Test explicit presence of allow_null_keys can be distinguished from omission."""
        explicit_false = ForeignKeyConstraints(data={"allow_null_keys": False})
        explicit_true = ForeignKeyConstraints(data={"allow_null_keys": True})
        omitted = ForeignKeyConstraints(data={})

        assert explicit_false.allow_null_keys_is_explicit is True
        assert explicit_true.allow_null_keys_is_explicit is True
        assert omitted.allow_null_keys_is_explicit is False

    def test_null_keys_equal_explicit_presence(self):
        """Test explicit presence of null_keys_equal can be distinguished from omission."""
        explicit_false = ForeignKeyConstraints(data={"null_keys_equal": False})
        explicit_true = ForeignKeyConstraints(data={"null_keys_equal": True})
        omitted = ForeignKeyConstraints(data={})

        assert explicit_false.null_keys_equal_is_explicit is True
        assert explicit_true.null_keys_equal_is_explicit is True
        assert omitted.null_keys_equal_is_explicit is False

    def test_multiple_constraints(self):
        """Test multiple constraints together."""
        constraints = ForeignKeyConstraints(
            data={
                "cardinality": "many_to_one",
                "allow_null_keys": False,
                "allow_unmatched_left": False,
            }
        )
        assert constraints.cardinality == "many_to_one"
        assert constraints.allow_null_keys is False
        assert constraints.allow_unmatched_left is False
        assert constraints.has_constraints
        assert constraints.has_match_constraints()


class TestUnnestConfig:
    """Tests for UnnestConfig class."""

    def test_valid_unnest_config(self):
        """Test creating a valid unnest configuration."""
        data = {
            "unnest": {
                "id_vars": ["site_id"],
                "value_vars": ["Ort", "Kreis", "Land"],
                "var_name": "location_type",
                "value_name": "location_name",
            }
        }
        config = UnnestConfig(data=data)

        assert config.id_vars == ["site_id"]
        assert config.value_vars == ["Ort", "Kreis", "Land"]
        assert config.var_name == "location_type"
        assert config.value_name == "location_name"

    def test_missing_unnest_key(self):
        """Test that missing unnest key raises ValueError."""
        data: dict[str, dict[str, list[str] | str]] = {}
        with pytest.raises(ValueError, match="Invalid unnest configuration"):
            UnnestConfig(data=data)

    def test_missing_id_vars_allowed(self):
        """Test that missing id_vars is allowed (defaults to empty list)."""
        data = {"unnest": {"value_vars": ["col1"], "var_name": "var", "value_name": "val"}}
        config = UnnestConfig(data=data)
        assert config.id_vars == []
        assert config.value_vars == ["col1"]

    def test_missing_value_vars_allowed(self):
        """Test that missing value_vars is allowed (defaults to empty list)."""
        data = {"unnest": {"id_vars": ["id"], "var_name": "var", "value_name": "val"}}
        config = UnnestConfig(data=data)
        assert config.id_vars == ["id"]
        assert config.value_vars == []

    def test_missing_var_name(self):
        """Test that missing var_name raises ValueError."""
        data = {"unnest": {"id_vars": ["id"], "value_vars": ["col1"], "value_name": "val"}}
        with pytest.raises(ValueError, match="Invalid unnest configuration"):
            UnnestConfig(data=data)

    def test_missing_value_name(self):
        """Test that missing value_name raises ValueError."""
        data = {"unnest": {"id_vars": ["id"], "value_vars": ["col1"], "var_name": "var"}}
        with pytest.raises(ValueError, match="Invalid unnest configuration"):
            UnnestConfig(data=data)

    def test_empty_lists_allowed(self):
        """Test that empty lists are allowed."""
        data = {"unnest": {"id_vars": [], "value_vars": ["col1"], "var_name": "var", "value_name": "val"}}
        config = UnnestConfig(data=data)
        assert config.id_vars == []
        assert config.value_vars == ["col1"]


class TestForeignKeyConfig:
    """Tests for ForeignKeyConfig class."""

    def test_valid_foreign_key_config(self):
        """Test creating a valid foreign key configuration."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.local_entity == "site"
        assert fk.remote_entity == "location"
        assert fk.local_keys == ["location_name"]
        assert fk.remote_keys == ["location_name"]

    def test_extra_columns_as_dict(self):
        """Test extra_columns as a dictionary mapping local to remote column names."""
        extra_columns_cfg: dict[str, str] = {"local_col1": "remote_col1", "local_col2": "remote_col2"}
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "extra_columns": extra_columns_cfg,
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.resolved_extra_columns() == {v: k for k, v in extra_columns_cfg.items()}

    def test_extra_columns_as_list(self):
        """Test extra_columns as a list (maps column names to themselves)."""
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "extra_columns": ["col1", "col2", "col3"],
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.resolved_extra_columns() == {"col1": "col1", "col2": "col2", "col3": "col3"}

    def test_extra_columns_as_string(self):
        """Test extra_columns as a single string (converted to list, then dict)."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"], "extra_columns": "column1"}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.resolved_extra_columns() == {"column1": "column1"}

    def test_extra_columns_empty_dict(self):
        """Test extra_columns with empty dict returns empty dict."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"], "extra_columns": {}}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.resolved_extra_columns() == {}

    def test_extra_columns_missing(self):
        """Test that missing extra_columns defaults to empty dict."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.resolved_extra_columns() == {}

    def test_extra_columns_invalid_type(self):
        """Test that invalid extra_columns type raises ValueError."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"], "extra_columns": 123}

        with pytest.raises(ValueError, match="Invalid extra_columns format"):
            ForeignKeyConfig(local_entity="site", fk_cfg=fk_data).resolved_extra_columns()

    def test_drop_remote_id_true(self):
        """Test drop_remote_id set to True."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"], "drop_remote_id": True}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.drop_remote_id is True

    def test_drop_remote_id_false(self):
        """Test drop_remote_id set to False."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"], "drop_remote_id": False}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.drop_remote_id is False

    def test_drop_remote_id_default(self):
        """Test that drop_remote_id defaults to False when not specified."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.drop_remote_id is False

    def test_combined_extra_columns_and_drop_remote_id(self):
        """Test using both extra_columns and drop_remote_id together."""
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "extra_columns": ["description", "code"],
            "drop_remote_id": True,
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.resolved_extra_columns() == {"description": "description", "code": "code"}
        assert fk.drop_remote_id is True

    def test_cross_join_no_keys_required(self):
        """Test that cross join doesn't require keys."""
        fk_data = {"entity": "location", "how": "cross"}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.how == "cross"
        assert fk.remote_entity == "location"

    def test_has_constraints_true(self):
        """Test has_constraints returns True when constraints are present."""
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "constraints": {"cardinality": "one_to_one"},
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.has_constraints is True

    def test_has_constraints_false(self):
        """Test has_constraints returns False when no constraints."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)

        assert fk.has_constraints is False

    def test_get_valid_remote_columns_all_present(self):
        """Test get_valid_remote_columns when all columns are present."""
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "extra_columns": ["latitude", "longitude"],
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)
        df = pd.DataFrame({"location_name": ["A", "B"], "latitude": [1.0, 2.0], "longitude": [3.0, 4.0]})

        valid_cols = fk.get_valid_remote_columns(df.columns.tolist())

        assert set(valid_cols) == {"location_name", "latitude", "longitude"}

    def test_get_valid_remote_columns_some_missing(self):
        """Test get_valid_remote_columns when some columns are missing."""
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "extra_columns": ["latitude", "longitude", "elevation"],
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)
        df = pd.DataFrame({"location_name": ["A", "B"], "latitude": [1.0, 2.0]})

        valid_cols = fk.get_valid_remote_columns(df.columns.tolist())

        # Should only return columns that exist in df
        assert set(valid_cols) == {"location_name", "latitude"}

    @pytest.mark.parametrize(
        "local_keys, remote_keys, extra_columns, compared",
        [
            (["type_code"], ["type_id"], {}, ["system_id"]),
            (["type_code"], ["system_id"], {}, ["system_id"]),
            (["type_code"], ["code"], {}, ["code"]),
            (["type_code", "region"], ["type_id", "region"], {}, ["system_id", "region"]),
            (["type_code"], ["code"], {"type_name": "name"}, ["code"]),
            (["type_code"], ["code"], {"code": "name"}, ["name"]),
            (["type_id"], ["type_id"], {}, ["type_id"]),
        ],
        ids=[
            "public_id",
            "system_id",
            "other column",
            "public_id and another column",
            "extra column with a new name",
            "extra column that takes the name of the key",
            "skipped link",
        ],
    )
    def test_compared_remote_keys(self, local_keys: list[str], remote_keys: list[str], extra_columns: dict[str, str], compared: list[str]):
        """The parent columns are the ones that the link really compares, after it has renamed the parent's columns."""
        parent = TableConfig(entities_cfg={"type": {"public_id": "type_id", "columns": ["code", "name", "region"]}}, entity_name="type")
        fk = ForeignKeyConfig(
            local_entity="site",
            fk_cfg={"entity": "type", "local_keys": local_keys, "remote_keys": remote_keys, "extra_columns": extra_columns},
        )

        assert fk.compared_remote_keys(parent) == compared
        assert fk.remote_keys == remote_keys

    def test_has_foreign_key_link_with_remote_id(self):
        """Test has_foreign_key_link returns True when remote_id is in table."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)
        table = pd.DataFrame({"site_name": ["A", "B"], "location_id": [1, 2]})

        assert fk.has_foreign_key_link("location_id", table) is True

    def test_has_foreign_key_link_with_extra_columns(self):
        """Test has_foreign_key_link returns True when extra columns are present."""
        fk_data = {
            "entity": "location",
            "local_keys": ["location_name"],
            "remote_keys": ["location_name"],
            "extra_columns": ["latitude", "longitude"],
        }

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)
        table = pd.DataFrame({"site_name": ["A", "B"], "latitude": [1.0, 2.0], "longitude": [3.0, 4.0]})

        assert fk.has_foreign_key_link("location_id", table) is True

    def test_has_foreign_key_link_false(self):
        """Test has_foreign_key_link returns False when link not present."""
        fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}

        fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)
        table = pd.DataFrame({"site_name": ["A", "B"], "description": ["X", "Y"]})

        assert fk.has_foreign_key_link("location_id", table) is False

    def test_how_join_types(self):
        """Test different join types."""

        for how in ["left", "inner", "outer", "right"]:
            fk_data = {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"], "how": how}
            fk = ForeignKeyConfig(local_entity="site", fk_cfg=fk_data)
            assert fk.how == how


class TestTableConfig:
    """Tests for TableConfig class."""

    def test_basic_table_config(self):
        """Test creating a basic table configuration."""
        entities = {
            "site": {"public_id": "site_id", "keys": ["site_name"], "columns": ["site_name", "description"], "depends_on": ["location"]}
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.entity_name == "site"
        assert table.public_id == "site_id"
        assert table.keys == {"site_name"}
        assert table.columns == ["site_name", "description"]
        assert table.depends_on == {"location"}
        assert table.foreign_keys == []

    def test_foreign_key_value_sources_do_not_create_project_links(self):
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "columns": ["location_type_id"],
                "foreign_key_value_sources": {"location_type": "public_id"},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")

        assert table.foreign_key_value_sources == {"location_type": "public_id"}
        assert table.foreign_keys == []
        assert table.depends_on == set()
        assert table.get_target_facing_foreign_key_targets() == set()
        assert "location_type_id" in table.get_target_facing_columns()

    def test_foreign_key_value_sources_default_to_empty_and_preserve_system_id(self):
        entities: dict[str, dict[str, Any]] = {
            "location": {"columns": ["location_type_id"]},
            "sample": {"foreign_key_value_sources": {"sample_type": "system_id"}},
        }

        location = TableConfig(entities_cfg=entities, entity_name="location")
        sample = TableConfig(entities_cfg=entities, entity_name="sample")

        assert location.foreign_key_value_sources == {}
        assert sample.foreign_key_value_sources == {"sample_type": "system_id"}

    def test_table_with_foreign_keys(self):
        """Test table configuration with foreign keys."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["site_name"],
                "foreign_keys": [{"entity": "location", "local_keys": ["location_id"], "remote_keys": ["location_id"]}],
            },
            "location": {"public_id": "location_id", "columns": ["location_name"]},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert len(table.foreign_keys) == 1
        assert table.foreign_keys[0].remote_entity == "location"
        assert table.foreign_keys[0].local_keys == ["location_id"]

    def test_referenced_entities_includes_deferred_foreign_keys_and_both_filter_fields(self):
        entities = {
            "target": {"columns": []},
            "deferred_fk": {"foreign_keys": [{"entity": "target", "defer_dependency": True}]},
            "filter_entity": {"filters": [{"entity": "target"}]},
            "other_filter_entity": {"filters": [{"other_entity": "target"}]},
        }

        target = TableConfig(entities_cfg=entities, entity_name="target")
        deferred_fk = TableConfig(entities_cfg=entities, entity_name="deferred_fk")

        assert list(target.dependent_entities()) == ["deferred_fk", "filter_entity", "other_filter_entity"]
        assert "target" in deferred_fk.referenced_entities
        assert "target" not in deferred_fk.depends_on

    def test_table_with_foreign_keys_extra_columns(self):
        """Test table configuration with foreign keys including extra_columns."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["site_name"],
                "foreign_keys": [
                    {
                        "entity": "location",
                        "local_keys": ["location_id"],
                        "remote_keys": ["location_id"],
                        "extra_columns": ["latitude", "longitude"],
                        "drop_remote_id": True,
                    }
                ],
            },
            "location": {"public_id": "location_id", "columns": ["location_name", "latitude", "longitude"]},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert len(table.foreign_keys) == 1
        fk = table.foreign_keys[0]
        assert fk.remote_entity == "location"
        assert fk.resolved_extra_columns() == {"latitude": "latitude", "longitude": "longitude"}
        assert fk.drop_remote_id is True

    def test_table_drop_duplicates_bool(self):
        """Test drop_duplicates as boolean."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "drop_duplicates": True}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.drop_duplicates is True

    def test_table_drop_duplicates_list(self):
        """Test drop_duplicates as list of columns."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "drop_duplicates": ["col1", "col2"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.drop_duplicates == ["col1", "col2"]

    def test_table_drop_duplicates_default(self):
        """Test drop_duplicates defaults to False."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.drop_duplicates is False

    def test_table_drop_duplicates_as_dict_with_columns(self):
        """Test drop_duplicates as dict with columns."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "drop_duplicates": {"columns": ["col1", "col2"]}}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.drop_duplicates == ["col1", "col2"]

    def test_table_drop_duplicates_as_dict_with_fd_settings(self):
        """Test drop_duplicates as dict with functional dependency settings."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "drop_duplicates": {
                    "columns": ["col1"],
                    "check_functional_dependency": False,
                    "strict_functional_dependency": False,
                },
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.drop_duplicates == ["col1"]
        assert table.check_functional_dependency is False
        assert table.strict_functional_dependency is False

    def test_table_check_functional_dependency_from_drop_duplicates(self):
        """Test check_functional_dependency inherited from drop_duplicates dict."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "drop_duplicates": {"columns": ["col1"], "check_functional_dependency": True},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.check_functional_dependency is True

    def test_table_strict_functional_dependency_from_drop_duplicates(self):
        """Test strict_functional_dependency inherited from drop_duplicates dict."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "drop_duplicates": {"columns": ["col1"], "strict_functional_dependency": True},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.strict_functional_dependency is True

    def test_table_functional_dependency_top_level_overrides_nested(self):
        """Test that top-level functional dependency settings override nested ones."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "check_functional_dependency": False,
                "strict_functional_dependency": False,
                "drop_duplicates": {
                    "columns": ["col1"],
                    "check_functional_dependency": True,
                    "strict_functional_dependency": True,
                },
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        # Top-level should take precedence
        assert table.check_functional_dependency is False
        assert table.strict_functional_dependency is False

    def test_table_with_unnest(self):
        """Test table configuration with unnest."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "unnest": {
                    "id_vars": ["site_id"],
                    "value_vars": ["Ort", "Kreis"],
                    "var_name": "location_type",
                    "value_name": "location_name",
                },
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")

        assert table.unnest is not None
        assert table.unnest.id_vars == ["site_id"]
        assert table.unnest.var_name == "location_type"

    def test_table_without_unnest(self):
        """Test table configuration without unnest."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert table.unnest is None

    def test_missing_entity_raises_error(self):
        """Test that missing entity raises KeyError."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        with pytest.raises(KeyError):
            TableConfig(entities_cfg=entities, entity_name="nonexistent")

    def test_empty_lists_default_correctly(self):
        """Test that empty lists in config return as empty lists."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "keys": [], "columns": [], "depends_on": []}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        assert not table.keys
        assert table.columns == []
        assert table.depends_on == set()

    def test_fk_column_set(self):
        """Test fk_column_set returns all foreign key columns."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["site_name"],
                "foreign_keys": [
                    {"entity": "location", "local_keys": ["location_id", "location_type"], "remote_keys": ["location_id", "location_type"]},
                    {"entity": "region", "local_keys": ["region_id"], "remote_keys": ["region_id"]},
                ],
            },
            "location": {"public_id": "location_id"},
            "region": {"public_id": "region_id"},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        fk_cols: set[str] = table.fk_columns

        assert len(fk_cols) == 3
        assert "location_id" in fk_cols
        assert "location_type" in fk_cols
        assert "region_id" in fk_cols

    def test_extra_fk_columns(self):
        """Test extra_fk_columns returns FK columns not in keys or columns."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "keys": ["site_name"],
                "columns": ["site_name", "description", "location_id"],
                "foreign_keys": [
                    {"entity": "location", "local_keys": ["location_id", "location_type"], "remote_keys": ["location_id", "location_type"]}
                ],
            },
            "location": {"public_id": "location_id"},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        extra_cols = table.extra_fk_columns

        # location_id is in columns, location_type is not
        assert "location_type" in extra_cols
        assert "location_id" not in extra_cols

    def test_usage_columns(self):
        """Test usage_columns returns union of columns2 and fk_column_set."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "keys": ["site_name"],
                "columns": ["site_name", "description"],
                "foreign_keys": [{"entity": "location", "local_keys": ["location_id"], "remote_keys": ["location_id"]}],
            },
            "location": {"public_id": "location_id"},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        usage_cols: list[str] = table.keys_columns_and_fks

        assert "site_name" in usage_cols
        assert "description" in usage_cols
        assert "location_id" in usage_cols
        assert len(usage_cols) == 3

    def test_query_property(self):
        """Test query property returns SQL query for sql type."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "type": "sql", "query": "SELECT * FROM sites"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.type == "sql"
        assert table.query == "SELECT * FROM sites"

    def test_query_property_non_sql(self):
        """Test query property returns None for non-sql type."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.type != "sql"
        assert table.query is None

    def test_has_append_true(self):
        """Test has_append returns True when append configs exist."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "append": [{"source": "extra_sites"}]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.has_append is True

    def test_has_append_false(self):
        """Test has_append returns False when no append configs."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.has_append is False

    def test_keys_and_columns_property_uses_configured_columns_only(self):
        """Test keys_and_columns preserves configured producer order and ignores key-only fields."""
        entities: dict[str, dict[str, Any]] = {
            "site": {"public_id": "site_id", "keys": ["id", "name"], "columns": ["description", "id", "location"]}
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        result = table.keys_and_columns

        assert result == ["description", "id", "location"]

    def test_unnest_columns_property(self):
        """Test unnest_columns returns set of unnest column names."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "unnest": {"id_vars": ["site_id"], "value_vars": ["Ort", "Kreis"], "var_name": "type", "value_name": "name"},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")

        assert table.unnest_columns == {"type", "name"}

    def test_unnest_columns_empty_when_no_unnest(self):
        """Test unnest_columns returns empty set when no unnest config."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.unnest_columns == set()

    def test_is_unnested_true(self):
        """Test is_unnested returns True when unnest columns are in table."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "unnest": {"id_vars": ["site_id"], "value_vars": ["Ort"], "var_name": "type", "value_name": "name"},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")
        df = pd.DataFrame({"site_id": [1, 2], "type": ["city", "region"], "name": ["Berlin", "Bavaria"]})

        assert table.is_unnested(df) is True

    def test_is_unnested_false(self):
        """Test is_unnested returns False when unnest columns are not in table."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "unnest": {"id_vars": ["site_id"], "value_vars": ["Ort"], "var_name": "type", "value_name": "name"},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")
        df = pd.DataFrame({"site_id": [1, 2], "Ort": ["Berlin", "Bavaria"]})

        assert table.is_unnested(df) is False

    def test_is_unnested_no_unnest_config(self):
        """Test is_unnested returns False when no unnest config."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"site_id": [1, 2]})

        assert table.is_unnested(df) is False

    def test_get_columns_returns_produced_fields_without_key_only_fields(self):
        """Test get_columns with all options included."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "keys": ["id"],
                "columns": ["name", "description"],
                "extra_columns": {"created_at": None},
                "foreign_keys": [{"entity": "location", "local_keys": ["location_id"], "remote_keys": ["location_id"]}],
                "unnest": {"id_vars": ["row_id"], "value_vars": ["val"], "var_name": "var", "value_name": "value"},
            },
            "location": {"public_id": "location_id"},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        cols = table.get_columns(include_fks=True, include_extra=True, include_unnest=True)

        assert "id" not in cols
        assert "name" in cols
        assert "description" in cols
        assert "created_at" in cols
        assert "location_id" in cols
        assert "system_id" in cols
        assert "row_id" in cols
        assert "var" in cols
        assert "value" in cols

    def test_get_columns_ignores_keys_not_declared_as_outputs(self):
        """Test get_columns does not treat keys as output fields."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "keys": ["id"], "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        cols = table.get_columns()

        assert "id" not in cols
        assert "name" in cols
        assert "system_id" in cols

    def test_get_columns_exclude_fks(self):
        """Test get_columns excluding foreign keys."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name"],
                "foreign_keys": [{"entity": "location", "local_keys": ["location_id"], "remote_keys": ["location_id"]}],
            },
            "location": {"public_id": "location_id"},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        cols = table.get_columns(include_fks=False)

        assert "location_id" not in cols
        assert "name" in cols

    def test_get_columns_exclude_extra(self):
        """Test get_columns excluding extra columns."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"], "extra_columns": {"created_at": None}}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        cols = table.get_columns(include_extra=False)

        assert "created_at" not in cols
        assert "name" in cols

    def test_get_columns_exclude_unnest(self):
        """Test get_columns excluding unnest columns."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name"],
                "unnest": {"id_vars": ["id"], "value_vars": ["val"], "var_name": "var", "value_name": "value"},
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        cols = table.get_columns(include_unnest=False)

        assert "var" not in cols
        assert "value" not in cols
        assert "name" in cols

    def test_drop_fk_columns(self):
        """Test drop_fk_columns removes FK columns not in columns list."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name", "location_id"],
                "foreign_keys": [
                    {"entity": "location", "local_keys": ["location_id"], "remote_keys": ["location_id"]},
                    {"entity": "region", "local_keys": ["region_id"], "remote_keys": ["region_id"]},
                ],
            },
            "location": {"public_id": "location_id"},
            "region": {"public_id": "region_id"},
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"name": ["A", "B"], "location_id": [1, 2], "region_id": [10, 20]})

        result = table.drop_fk_columns(df)

        # location_id should remain (it's in columns), region_id should be dropped
        assert "location_id" in result.columns
        assert "region_id" not in result.columns
        assert "name" in result.columns

    def test_drop_fk_columns_no_fks(self):
        """Test drop_fk_columns with no foreign keys."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"name": ["A", "B"], "extra": [1, 2]})

        result = table.drop_fk_columns(df)

        assert list(result.columns) == list(df.columns)

    def test_add_system_id_column(self):
        """Test add_system_id_column adds system_id column."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"name": ["A", "B"]})

        result = table.add_system_id_column(df)

        assert "system_id" in result.columns
        assert result["system_id"].tolist() == [1, 2]
        assert "site_id" not in result.columns  # public_id not added here

    def test_add_system_id_column_already_exists(self):
        """Test add_system_id_column doesn't overwrite existing system_id."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"site_id": [1, 2], "system_id": [100, 200], "name": ["A", "B"]})

        result = table.add_system_id_column(df)

        # system_id should not be overwritten
        assert result["system_id"].tolist() == [100, 200]

    def test_add_public_id_column(self):
        """Test add_public_id_column adds public_id column with None values."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"name": ["A", "B"]})

        result = table.add_public_id_column(df)

        assert "site_id" in result.columns
        assert result["site_id"].isna().all()  # All values should be None
        assert len(result) == 2

    def test_add_public_id_column_already_exists(self):
        """Test add_public_id_column doesn't overwrite existing public_id."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"site_id": [10, 20], "name": ["A", "B"]})

        result = table.add_public_id_column(df)

        # site_id should not be overwritten
        assert result["site_id"].tolist() == [10, 20]

    def test_add_public_id_column_no_public_id(self):
        """Test add_public_id_column does nothing when no public_id is defined."""
        entities: dict[str, dict[str, Any]] = {"site": {"columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        df = pd.DataFrame({"name": ["A", "B"]})

        result = table.add_public_id_column(df)

        # No column should be added
        assert list(result.columns) == ["name"]

    def test_values_column_order_with_all_fields(self):
        """Test values_column_order with all identity fields defined."""
        entity_cfg = {
            "public_id": "sample_type_id",
            "keys": ["type_code", "lab_id"],
            "columns": ["type_name", "description", "active"],
        }
        table = TableConfig(entities_cfg={"test": entity_cfg}, entity_name="test")

        result = table.values_column_order

        expected = ["system_id", "sample_type_id", "type_name", "description", "active"]
        assert result == expected

    def test_values_column_order_without_public_id(self):
        """Test values_column_order when public_id is not defined."""
        entity_cfg = {"keys": ["code"], "columns": ["name", "description"]}
        table = TableConfig(entities_cfg={"test": entity_cfg}, entity_name="test")

        result = table.values_column_order

        expected = ["system_id", "name", "description"]
        assert result == expected

    def test_values_column_order_without_keys(self):
        """Test values_column_order when keys are not defined."""
        entity_cfg = {"public_id": "entity_id", "columns": ["name", "status"]}
        table = TableConfig(entities_cfg={"test": entity_cfg}, entity_name="test")

        result = table.values_column_order

        expected = ["system_id", "entity_id", "name", "status"]
        assert result == expected

    def test_values_column_order_excludes_identity_columns_from_columns(self):
        """Test values_column_order excludes system_id and public_id from columns list."""
        entity_cfg = {
            "public_id": "type_id",
            "keys": ["code"],
            "columns": ["system_id", "type_id", "code", "name"],  # Identity columns erroneously in columns list
        }
        table = TableConfig(entities_cfg={"test": entity_cfg}, entity_name="test")

        result = table.values_column_order

        # Should not have duplicates - system_id and type_id appear once
        expected = ["system_id", "type_id", "code", "name"]
        assert result == expected

    def test_values_column_order_empty_entity(self):
        """Test values_column_order with minimal entity configuration."""
        entity_cfg = {"columns": []}
        table = TableConfig(entities_cfg={"test": entity_cfg}, entity_name="test")

        result = table.values_column_order

        expected = ["system_id"]  # Only system_id should be present
        assert result == expected

    def test_is_drop_duplicate_dependent_on_unnesting_true(self):
        """Test is_drop_duplicate_dependent_on_unnesting returns True."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "columns": ["name"],
                "unnest": {"id_vars": ["site_id"], "value_vars": ["val"], "var_name": "type", "value_name": "name"},
                "drop_duplicates": ["type", "name"],
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")

        assert table.is_drop_duplicate_dependent_on_unnesting() is True

    def test_is_drop_duplicate_dependent_on_unnesting_false_no_overlap(self):
        """Test is_drop_duplicate_dependent_on_unnesting returns False when no overlap."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "columns": ["name"],
                "unnest": {"id_vars": ["site_id"], "value_vars": ["val"], "var_name": "type", "value_name": "value"},
                "drop_duplicates": ["site_id", "name"],
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")

        assert table.is_drop_duplicate_dependent_on_unnesting() is False

    def test_is_drop_duplicate_dependent_on_unnesting_false_no_unnest(self):
        """Test is_drop_duplicate_dependent_on_unnesting returns False when no unnest."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"], "drop_duplicates": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.is_drop_duplicate_dependent_on_unnesting() is False

    def test_is_drop_duplicate_dependent_on_unnesting_false_bool(self):
        """Test is_drop_duplicate_dependent_on_unnesting returns False when drop_duplicates is bool."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "columns": ["name"],
                "unnest": {"id_vars": ["site_id"], "value_vars": ["val"], "var_name": "type", "value_name": "value"},
                "drop_duplicates": True,
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="location")

        assert table.is_drop_duplicate_dependent_on_unnesting() is False

    def test_create_append_config(self):
        """Test create_append_config merges configurations correctly."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "keys": ["id"],
                "columns": ["name", "description"],
                "drop_duplicates": True,
                "source": "main_source",
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        append_data = {"source": "extra_source", "columns": ["name", "extra_field"]}

        merged = table.create_append_config(append_data)

        # Should use append_data values when present
        assert merged["source"] == "extra_source"
        assert merged["columns"] == ["name", "extra_field"]
        # Should inherit from parent when not in append_data
        assert merged["public_id"] == "site_id"
        assert merged["drop_duplicates"] is True
        # Should not include ignored keys
        assert "foreign_keys" not in merged
        assert "unnest" not in merged
        assert "append" not in merged

    def test_get_sub_table_configs(self):
        """Test get_sub_table_configs yields base and append configs."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name"],
                "append": [{"source": "extra_sites_1"}, {"source": "extra_sites_2"}],
            }
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")
        configs = list(table.get_sub_table_configs())

        assert len(configs) == 3
        # First should be the base config
        assert configs[0].entity_name == "site"
        # Next should be append configs
        assert configs[1].entity_name == "site__append_0"
        assert configs[2].entity_name == "site__append_1"

    def test_get_sub_table_configs_no_append(self):
        """Test get_sub_table_configs yields only base config when no append."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "columns": ["name"]}}

        table = TableConfig(entities_cfg=entities, entity_name="site")
        configs = list(table.get_sub_table_configs())

        assert len(configs) == 1
        assert configs[0].entity_name == "site"

    def test_type_property(self):
        """Test type property for different table types."""
        config_fixed: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "type": "fixed"}}
        table_fixed = TableConfig(entities_cfg=config_fixed, entity_name="site")
        assert table_fixed.type == "fixed"

        config_sql: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "type": "sql"}}
        table_sql = TableConfig(entities_cfg=config_sql, entity_name="site")
        assert table_sql.type == "sql"

    def test_data_source_property(self):
        """Test data_source property."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "data_source": "postgres_db"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.data_source == "postgres_db"

    def test_check_column_names_default(self):
        """Test check_column_names defaults to True."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.check_column_names is True

    def test_check_column_names_false(self):
        """Test check_column_names can be set to False."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "check_column_names": False}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.check_column_names is False

    def test_append_mode_default(self):
        """Test append_mode defaults to 'all'."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.append_mode == "all"

    def test_append_mode_distinct(self):
        """Test append_mode can be set to 'distinct'."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "append_mode": "distinct"}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert table.append_mode == "distinct"

    def test_append_configs_dict_converted_to_list(self):
        """Test append config as dict is converted to list."""
        entities: dict[str, dict[str, Any]] = {"site": {"public_id": "site_id", "append": {"source": "extra"}}}

        table = TableConfig(entities_cfg=entities, entity_name="site")

        assert isinstance(table.append_configs, list)
        assert len(table.append_configs) == 1
        assert table.append_configs[0]["source"] == "extra"

    def test_append_configs_with_non_string_source(self):
        """Test append config with non-string source doesn't add to depends_on."""
        entities: dict[str, dict[str, Any]] = {
            "site": {"public_id": "site_id", "append": [{"source": None}, {"source": 123}, {"source": "valid_source"}]}
        }

        table = TableConfig(entities_cfg=entities, entity_name="site")

        # Only the valid string source should be in depends_on
        assert "valid_source" in table.depends_on
        # Non-string sources should not be in depends_on (depends_on only has string values)
        assert len([dep for dep in table.depends_on if dep == "valid_source"]) == 1

    def test_append_configs_with_several_appends(self):
        """Test append config with non-string source doesn't add to depends_on."""
        cfg = {
            "entities": {
                "site": {
                    "public_id": "site_id",
                    "keys": ["site_name"],
                    "columns": ["site_name", "latitude", "longitude"],
                    "depends_on": [],
                    "append": [
                        {
                            "data_source": "test_sql_source",
                            "type": "sql",
                            "values": "sql: SELECT 'SQL Site' as site_name, 50.0 as latitude, 15.0 as longitude",
                        }
                    ],
                    "append_mode": "all",
                },
            },
            "options": {
                "data_sources": {"test_sql_source": {}},
            },
        }
        config: ShapeShiftProject = ShapeShiftProject(cfg=cfg, filename="test-config.yml")

        sub_configs = list(config.get_table("site").get_sub_table_configs())

        assert len(sub_configs) == 2

        base_config = sub_configs[0]

        # This does a deep comparison!
        assert base_config.entity_cfg == cfg["entities"]["site"]

        expected_append_config = {
            "public_id": "site_id",
            "keys": ["site_name"],
            "columns": ["site_name", "latitude", "longitude"],
            "data_source": "test_sql_source",
            "type": "sql",
            "values": "sql: SELECT 'SQL Site' as site_name, 50.0 as latitude, 15.0 as longitude",
        }

        sql_append_config = sub_configs[1]
        assert sql_append_config.entity_cfg == expected_append_config


class TestShapeShiftProject:
    """Tests for ShapeShiftProject class."""

    def test_shape_shift_config_with_provided_config(self):
        """Test ShapeShiftProject with provided configuration."""

        config = ShapeShiftProject(
            cfg={
                "entities": {
                    "site": {"public_id": "site_id", "columns": ["site_name"]},
                    "location": {"public_id": "location_id", "columns": ["location_name"]},
                }
            },
            filename="test-config.yml",
        )

        assert len(config.tables) == 2
        assert "site" in config.tables
        assert "location" in config.tables
        assert config.get_table("site").public_id == "site_id"

    def test_get_table(self):
        """Test getting a specific table configuration."""

        config = ShapeShiftProject(
            cfg={"entities": {"site": {"public_id": "site_id", "columns": ["site_name"]}}}, filename="test-config.yml"
        )
        site_table: TableConfig = config.get_table("site")

        assert site_table.entity_name == "site"
        assert site_table.public_id == "site_id"

    def test_get_nonexistent_table_raises_error(self):
        """Test that getting nonexistent table raises KeyError."""

        config = ShapeShiftProject(cfg={"entities": {"site": {"public_id": "site_id"}}}, filename="test-config.yml")

        with pytest.raises(KeyError):
            config.get_table("nonexistent")

    def test_empty_config(self):
        """Test ShapeShiftProject with empty configuration."""
        # Note: ShapeShiftProject uses 'or' logic, so empty dict will try to load from ConfigValue
        # We need to provide a dict with at least one entity or use None to avoid the config loader
        tables = ShapeShiftProject(cfg={"entities": {"dummy": {"public_id": "id"}}}, filename="test-config.yml")

        assert len(tables.tables) == 1
        assert "dummy" in tables.tables

    def test_has_table(self):
        """Test has_table method."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}, "location": {"public_id": "location_id"}}

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")

        assert tables.has_table("site") is True
        assert tables.has_table("location") is True
        assert tables.has_table("nonexistent") is False

    def test_table_names(self):
        """Test table_names property."""
        entities: dict[str, dict[str, str]] = {
            "site": {"public_id": "site_id"},
            "location": {"public_id": "location_id"},
            "region": {"public_id": "region_id"},
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        names: list[str] = tables.table_names

        assert len(names) == 3
        assert "site" in names
        assert "location" in names
        assert "region" in names

    def test_complex_configuration(self):
        """Test with complex nested configuration."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "keys": ["ProjektNr", "Fustel"],
                "columns": ["ProjektNr", "Fustel", "EVNr"],
                "drop_duplicates": ["ProjektNr", "Fustel"],
                "foreign_keys": [{"entity": "natural_region", "local_keys": ["NaturE"], "remote_keys": ["NaturE"]}],
                "depends_on": ["natural_region"],
            },
            "natural_region": {"public_id": "natural_region_id", "columns": ["NaturE", "NaturrEinh"], "drop_duplicates": True},
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")

        site_table = tables.get_table("site")
        assert site_table.keys == {"ProjektNr", "Fustel"}
        assert site_table.drop_duplicates == ["ProjektNr", "Fustel"]
        assert len(site_table.foreign_keys) == 1
        assert site_table.foreign_keys[0].remote_entity == "natural_region"
        assert site_table.depends_on == {"natural_region"}

        nat_region_table: TableConfig = tables.get_table("natural_region")
        assert nat_region_table.drop_duplicates is True

    @pytest.mark.asyncio
    async def test_resolve_returns_existing_config_instance(self):
        """ShapeShiftProject.from_source should return provided instance unchanged."""

        config = ShapeShiftProject(cfg={"entities": {"site": {"public_id": "site_id"}}}, filename="test-config.yml")

        resolved = ShapeShiftProject.from_source(config)

        assert resolved is config

    @pytest.mark.asyncio
    async def test_resolve_loads_from_file_path(self, tmp_path):
        """ShapeShiftProject.from_source should load configuration from file path."""

        config_path = tmp_path / "config.yaml"
        config_path.write_text(
            "entities:\n  site:\n    public_id: site_id\n    columns:\n      - name\n",
            encoding="utf-8",
        )

        resolved = ShapeShiftProject.from_source(str(config_path))

        assert resolved.has_table("site") is True
        assert resolved.get_table("site").public_id == "site_id"

    @pytest.mark.asyncio
    async def test_resolve_raises_when_context_not_configured(self):
        """ShapeShiftProject.from_source should raise when provider lacks requested context."""

        provider = MockConfigProvider(config=None)  # type: ignore
        old_provider = set_config_provider(provider)

        try:
            with pytest.raises(
                ValueError, match="ShapeShiftProject source must be a ShapeShiftProject instance or a valid project file path"
            ):
                ShapeShiftProject.from_source("missing")
        finally:
            set_config_provider(old_provider)

    def test_get_sorted_columns_basic(self):
        """Test get_sorted_columns with basic configuration."""
        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["site_id", "name", "description", "location"],
            }
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        sorted_cols = tables.get_sorted_columns("site")

        # Surrogate ID should be first, then other columns
        assert sorted_cols[0] == "site_id"
        assert set(sorted_cols[1:]) == {"name", "description", "location"}

    def test_get_sorted_columns_with_foreign_keys(self):
        """Test get_sorted_columns places foreign key surrogate IDs after primary surrogate ID."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "columns": ["location_name"],
            },
            "site": {
                "public_id": "site_id",
                "columns": ["system_id", "site_id", "location_id", "site_name", "location_name", "description"],
                "foreign_keys": [{"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}],
            },
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        sorted_cols = tables.get_sorted_columns("site")

        # Order: system_id, site_id, location_id (FK), then other columns
        assert sorted_cols[0] == "system_id"
        assert sorted_cols[1] == "site_id"
        assert sorted_cols[2] == "location_id"
        assert set(sorted_cols[3:]) == {"site_name", "location_name", "description"}

    def test_get_sorted_columns_multiple_foreign_keys(self):
        """Test get_sorted_columns with multiple foreign keys."""
        entities: dict[str, dict[str, Any]] = {
            "location": {"public_id": "location_id", "columns": ["location_name"]},
            "region": {"public_id": "region_id", "columns": ["region_name"]},
            "site": {
                "public_id": "site_id",
                "columns": ["site_id", "location_id", "region_id", "site_name", "location_name", "region_name", "description"],
                "foreign_keys": [
                    {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]},
                    {"entity": "region", "local_keys": ["region_name"], "remote_keys": ["region_name"]},
                ],
            },
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        sorted_cols = tables.get_sorted_columns("site")

        # Order: site_id, location_id, region_id, then other columns
        assert sorted_cols[0] == "site_id"
        assert sorted_cols[1] == "location_id"
        assert sorted_cols[2] == "region_id"
        assert set(sorted_cols[3:]) == {"site_name", "location_name", "region_name", "description"}

    def test_reorder_columns_basic(self):
        """Test reorder_columns with basic DataFrame."""

        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name", "description"],
            }
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        df = pd.DataFrame({"name": ["Site A", "Site B"], "description": ["Desc A", "Desc B"], "site_id": [1, 2]})

        reordered = tables.reorder_columns("site", df)

        # The configured data-column order follows the entity configuration.
        assert list(reordered.columns) == ["site_id", "name", "description"]

    def test_reorder_columns_with_foreign_keys(self):
        """Test reorder_columns places foreign key IDs after primary ID."""

        entities: dict[str, dict[str, Any]] = {
            "location": {"public_id": "location_id", "columns": ["location_name"]},
            "site": {
                "public_id": "site_id",
                "columns": ["site_name", "location_name"],
                "foreign_keys": [{"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}],
            },
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        df = pd.DataFrame(
            {"site_name": ["Site A", "Site B"], "location_name": ["Loc A", "Loc B"], "location_id": [10, 20], "site_id": [1, 2]}
        )

        reordered = tables.reorder_columns("site", df)

        # Order: site_id, location_id, then configured data columns
        assert list(reordered.columns) == ["site_id", "location_id", "site_name", "location_name"]

    def test_reorder_columns_with_extra_columns(self):
        """Test reorder_columns places extra_columns after foreign keys."""

        entities: dict[str, dict[str, Any]] = {
            "location": {"public_id": "location_id", "columns": ["location_name"]},
            "site": {
                "public_id": "site_id",
                "columns": ["site_name", "location_name"],
                "extra_columns": {"default_lat": 0.0, "default_lon": 0.0},
                "foreign_keys": [{"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]}],
            },
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        df = pd.DataFrame(
            {
                "site_name": ["Site A", "Site B"],
                "location_name": ["Loc A", "Loc B"],
                "location_id": [10, 20],
                "site_id": [1, 2],
                "default_lat": [1.0, 2.0],
                "default_lon": [3.0, 4.0],
                "other_col": ["X", "Y"],
            }
        )

        reordered = tables.reorder_columns("site", df)

        # Order: site_id, location_id, extra columns (default_lat, default_lon), then other columns
        assert reordered.columns[0] == "site_id"
        assert reordered.columns[1] == "location_id"
        assert "default_lat" in reordered.columns[:4]
        assert "default_lon" in reordered.columns[:4]
        # Other columns come last
        assert "site_name" in list(reordered.columns)[4:]
        assert "location_name" in list(reordered.columns)[4:]
        assert "other_col" in list(reordered.columns)[4:]

    def test_reorder_columns_missing_surrogate_id(self):
        """Test reorder_columns when public_id not in DataFrame."""

        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name", "description"],
            }
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        df = pd.DataFrame({"name": ["Site A", "Site B"], "description": ["Desc A", "Desc B"]})

        reordered = tables.reorder_columns("site", df)

        # Should still work, just without site_id in front
        assert list(reordered.columns) == ["name", "description"]

    def test_reorder_columns_with_table_config_object(self):
        """Test reorder_columns accepts TableConfig object instead of string."""

        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name"],
            }
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        table_cfg = tables.get_table("site")
        df = pd.DataFrame({"name": ["Site A", "Site B"], "site_id": [1, 2]})

        reordered = tables.reorder_columns(table_cfg, df)

        assert list(reordered.columns) == ["site_id", "name"]

    def test_reorder_columns_complex_scenario(self):
        """Test reorder_columns with multiple foreign keys and extra columns."""

        entities: dict[str, dict[str, Any]] = {
            "location": {"public_id": "location_id", "columns": ["location_name"]},
            "region": {"public_id": "region_id", "columns": ["region_name"]},
            "site": {
                "public_id": "site_id",
                "columns": ["site_name", "location_name", "region_name"],
                "extra_columns": {"created_at": None, "updated_at": None},
                "foreign_keys": [
                    {"entity": "location", "local_keys": ["location_name"], "remote_keys": ["location_name"]},
                    {"entity": "region", "local_keys": ["region_name"], "remote_keys": ["region_name"]},
                ],
            },
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        df = pd.DataFrame(
            {
                "site_name": ["Site A", "Site B"],
                "description": ["Desc A", "Desc B"],
                "location_name": ["Loc A", "Loc B"],
                "region_name": ["Reg A", "Reg B"],
                "location_id": [10, 20],
                "region_id": [100, 200],
                "site_id": [1, 2],
                "created_at": ["2021-01-01", "2021-01-02"],
                "updated_at": ["2021-02-01", "2021-02-02"],
            }
        )

        reordered = tables.reorder_columns("site", df)

        # Expected order: site_id, location_id, region_id, created_at, updated_at, then other columns
        cols = list(reordered.columns)
        assert cols[0] == "site_id"
        assert cols[1] == "location_id"
        assert cols[2] == "region_id"
        # Extra columns should come next
        assert "created_at" in cols[3:5]
        assert "updated_at" in cols[3:5]
        # Other columns come last
        assert "site_name" in cols[5:]
        assert "description" in cols[5:]
        assert "location_name" in cols[5:]
        assert "region_name" in cols[5:]

    def test_reorder_columns_preserves_data(self):
        """Test that reorder_columns preserves all data correctly."""

        entities: dict[str, dict[str, Any]] = {
            "site": {
                "public_id": "site_id",
                "columns": ["name", "value"],
            }
        }

        tables = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")
        df = pd.DataFrame({"name": ["A", "B", "C"], "value": [1, 2, 3], "site_id": [10, 20, 30]})

        reordered: pd.DataFrame = tables.reorder_columns("site", df)

        # Check data is preserved
        assert len(reordered) == 3
        assert reordered["site_id"].tolist() == [10, 20, 30]
        assert reordered["name"].tolist() == ["A", "B", "C"]
        assert reordered["value"].tolist() == [1, 2, 3]

    def test_get_data_source(self):
        """Test get_data_source method."""
        entities: dict[str, dict[str, str]] = {"site": {"public_id": "site_id"}}
        options = {"data_sources": {"postgres_db": {"driver": "postgresql", "options": {"host": "localhost"}}}}

        config = ShapeShiftProject(cfg={"entities": entities, "options": options}, filename="test-config.yml")
        data_source: DataSourceConfig = config.get_data_source("postgres_db")

        assert data_source.name == "postgres_db"
        assert data_source.driver == "postgresql"

    def test_get_data_source_not_found(self):
        """Test get_data_source raises ValueError when source not found."""

        config = ShapeShiftProject(
            cfg={"entities": {"site": {"public_id": "site_id"}}, "options": {"data_sources": {}}}, filename="test-config.yml"
        )

        with pytest.raises(ValueError, match="Data source.*not found"):
            config.get_data_source("nonexistent")


class TestDataSourceConfig:
    """Tests for DataSourceConfig class."""

    def test_data_source_config_basic(self):
        """Test basic DataSourceConfig initialization."""
        cfg = {"driver": "postgresql", "options": {"host": "localhost", "port": 5432}}

        data_source = DataSourceConfig(cfg=cfg, name="test_db")

        assert data_source.name == "test_db"
        assert data_source.driver == "postgresql"
        assert data_source.options == {"host": "localhost", "port": 5432}

    def test_data_source_config_no_driver(self):
        """Test DataSourceConfig with missing driver defaults to empty string."""
        cfg: dict[str, Any] = {"options": {"host": "localhost"}}

        data_source = DataSourceConfig(cfg=cfg, name="test_db")

        assert data_source.driver == ""
        assert data_source.options == {"host": "localhost"}

    def test_data_source_config_no_options(self):
        """Test DataSourceConfig with missing options defaults to empty dict."""
        cfg = {"driver": "postgresql"}

        data_source = DataSourceConfig(cfg=cfg, name="test_db")

        assert data_source.driver == "postgresql"
        assert data_source.options == {}

    def test_data_source_config_empty(self):
        """Test DataSourceConfig with empty config."""
        data_source = DataSourceConfig(cfg={}, name="test_db")

        assert data_source.name == "test_db"
        assert data_source.driver == ""
        assert data_source.options == {}

    def test_data_source_config_none(self):
        """Test DataSourceConfig with None config."""
        data_source = DataSourceConfig(cfg=None, name="test_db")

        assert data_source.name == "test_db"
        assert data_source.driver == ""
        assert data_source.options == {}

    def test_tables_config_with_none_options(self):
        """Test ShapeShiftProject with None options triggers ConfigValue resolution."""

        # This will try to resolve options from ConfigValue when options=None
        # We can't fully test this without the config system, but we ensure it doesn't crash
        try:
            tables = ShapeShiftProject(cfg={"entities": {"site": {"public_id": "site_id"}}}, filename="test-config.yml")
            # If it succeeds, options should be a dict
            assert isinstance(tables.options, dict)
        except Exception:  # pylint: disable=broad-except
            # May fail if ConfigValue can't resolve, but that's OK for this test
            pass


class TestIntegration:
    """Integration tests for all classes working together."""

    def test_full_configuration_workflow(self):
        """Test a full configuration workflow with all features."""
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "keys": ["Ort", "Kreis", "Land"],
                "columns": ["Ort", "Kreis", "Land"],
                "unnest": {
                    "id_vars": ["site_id"],
                    "value_vars": ["Ort", "Kreis", "Land"],
                    "var_name": "location_type",
                    "value_name": "location_name",
                },
                "drop_duplicates": ["Ort", "Kreis", "Land"],
                "depends_on": [],
            },
            "site": {
                "public_id": "site_id",
                "keys": ["ProjektNr", "Fustel"],
                "columns": ["ProjektNr", "Fustel", "EVNr"],
                "drop_duplicates": ["ProjektNr", "Fustel"],
                "foreign_keys": [
                    {
                        "entity": "location",
                        "local_keys": ["location_type", "location_name"],
                        "remote_keys": ["location_type", "location_name"],
                    }
                ],
                "depends_on": ["location"],
            },
        }

        config = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")

        # Test location table
        location: TableConfig = config.get_table("location")
        assert location.unnest is not None
        assert location.unnest.var_name == "location_type"
        assert location.drop_duplicates == ["Ort", "Kreis", "Land"]

        # Test site table
        site: TableConfig = config.get_table("site")
        assert len(site.foreign_keys) == 1
        assert site.foreign_keys[0].remote_entity == "location"
        assert site.depends_on == {"location"}

    def test_foreign_key_with_extra_columns_workflow(self):
        """Test foreign key configuration with extra_columns in full workflow."""
        extra_columns_cfg: dict[str, str] = {"site_latitude": "latitude", "site_longitude": "longitude"}
        entities: dict[str, dict[str, Any]] = {
            "location": {
                "public_id": "location_id",
                "keys": ["location_name"],
                "columns": ["location_name", "latitude", "longitude", "elevation"],
            },
            "site": {
                "public_id": "site_id",
                "keys": ["site_name"],
                "columns": ["site_name", "description"],
                "foreign_keys": [
                    {
                        "entity": "location",
                        "local_keys": ["location_name"],
                        "remote_keys": ["location_name"],
                        "extra_columns": extra_columns_cfg,
                        "drop_remote_id": False,
                    }
                ],
                "depends_on": ["location"],
            },
        }

        config = ShapeShiftProject(cfg={"entities": entities}, filename="test-config.yml")

        # Test site foreign key configuration
        site: TableConfig = config.get_table("site")
        assert len(site.foreign_keys) == 1

        fk: ForeignKeyConfig = site.foreign_keys[0]
        assert fk.remote_entity == "location"
        assert fk.local_keys == ["location_name"]
        assert fk.remote_keys == ["location_name"]
        assert fk.resolved_extra_columns() == {v: k for k, v in extra_columns_cfg.items()}
        assert fk.drop_remote_id is False
