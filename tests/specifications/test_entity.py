"""Tests for entity-level specifications."""

from typing import Any

import pytest

from src.model import TableConfig
from src.specifications.entity import (
    AppendSpecification,
    DependsOnSpecification,
    DropDuplicatesSpecification,
    EntityFieldsBaseSpecification,
    EntityFieldsSpecification,
    EntityReferencesExistSpecification,
    EntitySpecification,
    ExtraColumnsConflictsSpecification,
    ExtraColumnsExpressionSpecification,
    FilterSpecification,
    FixedEntityFieldsSpecification,
    FixedEntitySystemIdSpecification,
    ForeignKeyColumnsSpecification,
    ForeignKeySpecification,
    NonFixedIdentityColumnsSpecification,
    NullableKeysSpecification,
    PublicIdSpecification,
    SqlColumnConfigurationSpecification,
    SqlEntityFieldsSpecification,
    UnnestSpecification,
)


class TestEntityFieldsBaseSpecification:
    """Tests for EntityFieldsBaseSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "options": {
                "fixed_entity_types": {
                    "conventions": [
                        {"pattern": "abundance", "type": "int"},
                    ]
                }
            },
            "entities": {
                "valid_entity": {"type": "entity", "columns": ["id", "col1", "col2"], "keys": ["id"]},  # id added to columns
                "missing_columns": {"keys": ["id"]},
                "non_list_columns": {"columns": "not_a_list", "keys": ["id"]},
            },
        }

    def test_valid_entity(self, project_cfg):
        """Test validation passes for valid entity."""
        spec = EntityFieldsBaseSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_entity")

        assert result is True
        assert len(spec.errors) == 0

    def test_missing_columns_field(self, project_cfg):
        """Test validation fails when columns field missing."""
        spec = EntityFieldsBaseSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_columns")

        assert result is False
        assert len(spec.errors) > 0

    def test_non_list_columns(self, project_cfg):
        """Test validation fails when columns is not a list."""
        spec = EntityFieldsBaseSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="non_list_columns")

        assert result is False
        assert len(spec.errors) > 0

    def test_keys_must_name_configured_or_generated_output_fields(self):
        project_cfg = {
            "entities": {
                "parent": {"type": "fixed", "public_id": "parent_id", "columns": ["id"], "keys": []},
                "generated": {
                    "type": "entity",
                    "columns": ["source", "measure"],
                    "keys": ["copied", "parent_id", "remote_name", "kind", "reading"],
                    "extra_columns": {"copied": "source"},
                    "foreign_keys": [
                        {"entity": "parent", "local_keys": ["source"], "remote_keys": ["id"], "extra_columns": {"remote_name": "name"}}
                    ],
                    "unnest": {"id_vars": ["source"], "value_vars": ["measure"], "var_name": "kind", "value_name": "reading"},
                },
            }
        }

        spec = EntityFieldsBaseSpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="generated") is True
        assert not spec.errors

    def test_keys_without_producers_fail_with_actionable_message(self):
        project_cfg = {"entities": {"unproduced": {"type": "entity", "columns": ["source"], "keys": ["missing"]}}}
        spec = EntityFieldsBaseSpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="unproduced") is False
        error_text = "\n".join(str(error) for error in spec.errors)
        assert "unproduced" in error_text
        assert "missing" in error_text
        assert "'keys' do not create output columns" in error_text
        assert "'columns'" in error_text

    def test_auto_detected_sql_key_validation_is_deferred_when_columns_are_unknown(self):
        project_cfg = {
            "entities": {
                "dynamic_sql": {
                    "type": "sql",
                    "columns": [],
                    "keys": ["query_discovered_key"],
                    "data_source": "database",
                    "query": "SELECT * FROM source_table",
                    "auto_detect_columns": True,
                }
            }
        }
        spec = EntityFieldsBaseSpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="dynamic_sql") is True

    def test_auto_detected_sql_rejects_key_outside_configured_output(self):
        project_cfg = {
            "entities": {
                "dynamic_sql": {
                    "type": "sql",
                    "columns": ["known_query_column"],
                    "keys": ["query_discovered_key"],
                    "data_source": "database",
                    "query": "SELECT * FROM source_table",
                    "auto_detect_columns": True,
                }
            }
        }
        spec = EntityFieldsBaseSpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="dynamic_sql") is False


class TestFixedEntityFieldsSpecification:
    """Tests for FixedEntityFieldsSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "options": {
                "fixed_entity_types": {
                    "conventions": [
                        {"pattern": "abundance", "type": "int"},
                    ]
                }
            },
            "entities": {
                "valid_fixed": {
                    "type": "fixed",
                    "columns": ["id", "col1"],
                    "keys": ["id"],
                    "public_id": "entity_id",
                    "values": [["id1", "val1"]],
                },
                "missing_surrogate": {"type": "fixed", "columns": ["id", "col1"], "keys": ["id"], "values": [["id1", "val1"]]},
                "no_columns": {"type": "fixed", "columns": None, "keys": ["id"], "public_id": "entity_id", "values": [["val1"]]},
                "not_fixed": {
                    "type": "sql",
                    "columns": ["id", "col1"],
                    "keys": ["id"],
                    "public_id": "entity_id",
                    "values": [["id1", "val1"]],
                },
                # "valid_fixed": {"type": "fixed", "columns": ["col1", "col2"], "values": [["a", "b"], ["c", "d"]]},
                "mismatched_length": {
                    "type": "fixed",
                    "columns": ["col1", "col2"],
                    "keys": [],
                    "public_id": "entity_id",
                    "values": [["a"], ["c", "d", "e"]],
                },
                "missing_values": {"type": "fixed", "columns": ["id", "col1"], "keys": ["id"], "public_id": "entity_id"},
                "sql_entity": {
                    "type": "sql",
                    "query": "SELECT * FROM table",
                    "public_id": "entity_id",
                    "columns": ["id", "col1"],
                    "keys": ["id"],
                },
                "empty_fixed": {"type": "fixed", "columns": [], "keys": [], "public_id": "entity_id", "values": []},
                "empty_columns_with_values": {
                    "type": "fixed",
                    "columns": [],
                    "keys": [],
                    "public_id": "entity_id",
                    "values": [[1, None]],
                },
                "external_loaded_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "entity_id", "label"],
                    "keys": ["label"],
                    "public_id": "entity_id",
                    "values": [
                        {"system_id": 1, "entity_id": None, "label": "one"},
                        {"system_id": 2, "entity_id": None, "label": "two"},
                    ],
                },
                "typed_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "method_id", "name"],
                    "keys": ["name"],
                    "public_id": "method_id",
                    "values": [[1, 53, "Sampling"]],
                },
                "invalid_typed_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "method_id", "name"],
                    "keys": ["name"],
                    "public_id": "method_id",
                    "values": [[1, "53", "Sampling"]],
                },
                "bool_typed_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "method_id", "name"],
                    "keys": ["name"],
                    "public_id": "method_id",
                    "values": [[1, True, "Sampling"]],
                },
                "declared_int_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "rank", "name"],
                    "column_types": {"rank": "int"},
                    "keys": ["name"],
                    "public_id": "method_id",
                    "values": [[1, 7, "Sampling"]],
                },
                "invalid_declared_int_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "rank", "name"],
                    "column_types": {"rank": "int"},
                    "keys": ["name"],
                    "public_id": "method_id",
                    "values": [[1, "7", "Sampling"]],
                },
                "implicit_numeric_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "label", "abundance"],
                    "keys": ["label"],
                    "public_id": "abundance_id",
                    "values": [[1, "Oak", 12]],
                },
                "convention_typed_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "label", "abundance"],
                    "keys": ["label"],
                    "public_id": "abundance_id",
                    "values": [[1, "Oak", 12]],
                },
                "invalid_convention_typed_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "label", "abundance"],
                    "keys": ["label"],
                    "public_id": "abundance_id",
                    "values": [[1, "Oak", "12"]],
                },
                "unsupported_declared_type_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "rank", "name"],
                    "column_types": {"rank": "integer"},
                    "keys": ["name"],
                    "public_id": "method_id",
                    "values": [[1, 7, "Sampling"]],
                },
                "fixed_with_append_empty_values": {
                    "type": "fixed",
                    "columns": ["system_id", "entity_id", "label"],
                    "keys": ["label"],
                    "public_id": "entity_id",
                    "values": [],
                    "append": [{"source": "valid_fixed"}],
                },
                "fixed_with_append_missing_values": {
                    "type": "fixed",
                    "columns": ["system_id", "entity_id", "label"],
                    "keys": ["label"],
                    "public_id": "entity_id",
                    "append": [{"source": "valid_fixed"}],
                },
                "fixed_with_append_non_list_values": {
                    "type": "fixed",
                    "columns": ["system_id", "entity_id", "label"],
                    "keys": ["label"],
                    "public_id": "entity_id",
                    "values": "not-a-list",
                    "append": [{"source": "valid_fixed"}],
                },
            },
        }

    def test_valid_fixed_entity(self, project_cfg):
        """Test validation passes for valid fixed entity."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_fixed")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0

    def test_missing_surrogate_id(self, project_cfg):
        """Test validation fails when public_id missing."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_surrogate")

        assert result is False
        assert len(spec.errors) > 0

    def test_columns_not_list(self, project_cfg):
        """Test validation fails when columns is not a list."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="no_columns")

        assert result is False
        assert len(spec.errors) > 0

    def test_non_fixed_entity_fails(self, project_cfg):
        """Test validation fails for non-fixed entities."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="not_fixed")

        assert result is False

    def test_fixed_entity_rejects_key_without_producer(self):
        """Fixed entities should reject a business key that no producer creates."""
        project_cfg = {
            "entities": {
                "broken_fixed": {
                    "type": "fixed",
                    "public_id": "broken_fixed_id",
                    "keys": ["missing_key"],
                    "columns": ["a", "b"],
                    "values": [[1, None, "aa", "bb"]],
                }
            }
        }
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="broken_fixed")

        assert result is False, spec.get_report()
        error_text = "\n".join(str(error) for error in spec.errors)
        assert "missing_key" in error_text
        assert "'keys' do not create output columns" in error_text

    def test_fixed_entity_rejects_key_produced_outside_fixed_schema(self):
        """A key produced only by extra_columns is not part of the fixed schema and must be rejected."""
        project_cfg = {
            "entities": {
                "broken_fixed": {
                    "type": "fixed",
                    "public_id": "broken_fixed_id",
                    "keys": ["generated_key"],
                    "columns": ["a"],
                    "extra_columns": {"generated_key": "a"},
                    "values": [[1, None, "aa"]],
                }
            }
        }
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="broken_fixed")

        assert result is False, spec.get_report()
        error_text = "\n".join(str(error) for error in spec.errors)
        assert "generated_key" in error_text
        assert "not part of the fixed schema" in error_text
        assert "Expected positional column order" in error_text

    def test_fixed_entity_accepts_key_within_fixed_schema(self):
        """A key that is a declared column remains valid."""
        project_cfg = {
            "entities": {
                "valid_fixed": {
                    "type": "fixed",
                    "public_id": "valid_fixed_id",
                    "keys": ["a"],
                    "columns": ["a"],
                    "values": [[1, None, "aa"]],
                }
            }
        }
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_fixed")

        assert result is True, spec.get_report()

    def test_fixed_entity_rejects_duplicate_columns(self):
        """Fixed entities must not declare the same column twice."""
        project_cfg = {
            "entities": {
                "broken_fixed": {
                    "type": "fixed",
                    "public_id": "broken_fixed_id",
                    "keys": ["a"],
                    "columns": ["a", "b", "a"],
                    "values": [[1, None, "aa", "bb"]],
                }
            }
        }
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="broken_fixed")

        assert result is False, spec.get_report()
        error_text = "\n".join(str(error) for error in spec.errors)
        assert "declares duplicate columns" in error_text
        assert "a" in error_text

    def test_mismatched_column_row_length(self, project_cfg):
        """Test validation fails when row length doesn't match columns."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="mismatched_length")

        assert result is False, spec.get_report()
        assert len(spec.errors) > 0, spec.get_report()
        assert any("mismatched" in str(e) for e in spec.errors), spec.get_report()

    def test_missing_values(self, project_cfg):
        """Test validation fails when values field missing."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_values")

        assert result is False, spec.get_report()
        assert len(spec.errors) > 0, spec.get_report()

    def test_empty_values_with_no_columns_or_keys_or_values(self, project_cfg):
        """Test validation passes when both columns and values are empty."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="empty_fixed")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0, spec.get_report()

    def test_empty_columns_with_values_fails(self, project_cfg):
        """Test validation fails when columns is empty but values are provided.

        This prevents the error: "0 columns passed, passed data had 2 columns"
        that occurs when trying to create a DataFrame with data but no column names.

        Regression test for issue #266.
        """
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="empty_columns_with_values")

        assert result is False, spec.get_report()
        assert len(spec.errors) > 0, spec.get_report()
        assert any("no columns defined" in str(e).lower() for e in spec.errors), spec.get_report()

    def test_external_loaded_fixed_entity_with_dict_rows_is_valid(self, project_cfg):
        """Resolved @load fixed values should validate when row dicts provide the configured columns."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="external_loaded_fixed")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0, spec.get_report()

    def test_fixed_entity_rejects_string_ids(self, project_cfg):
        """Fixed entities should reject string values in _id columns after coercion boundaries."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_typed_fixed")

        assert result is False, spec.get_report()
        assert any("expected int or null" in str(error) for error in spec.errors), spec.get_report()

    def test_fixed_entity_rejects_bool_ids(self, project_cfg):
        """Fixed entities should reject booleans in _id columns."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="bool_typed_fixed")

        assert result is False, spec.get_report()
        assert any("expected int or null" in str(error) for error in spec.errors), spec.get_report()

    def test_fixed_entity_accepts_strict_integer_ids(self, project_cfg):
        """Fixed entities should accept strict integers in _id columns."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="typed_fixed")

        assert result is True, spec.get_report()

    def test_fixed_entity_accepts_declared_int_columns(self, project_cfg):
        """Fixed entities should validate explicit int declarations on non-_id columns."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="declared_int_fixed")

        assert result is True, spec.get_report()

    def test_fixed_entity_accepts_undeclared_non_id_numeric_values(self, project_cfg):
        """Undeclared non-_id columns should not be forced to string at validation time."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="implicit_numeric_fixed")

        assert result is True, spec.get_report()

    def test_fixed_entity_accepts_project_convention_typed_columns(self, project_cfg):
        """Project conventions should validate matching non-_id columns strictly."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="convention_typed_fixed")

        assert result is True, spec.get_report()

    def test_fixed_entity_rejects_invalid_project_convention_typed_columns(self, project_cfg):
        """Project conventions should reject invalid matching non-_id values."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_convention_typed_fixed")

        assert result is False, spec.get_report()
        assert any("expected int or null" in str(error) for error in spec.errors), spec.get_report()

    def test_fixed_entity_rejects_invalid_declared_int_columns(self, project_cfg):
        """Declared int columns should reject string values after coercion boundaries."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_declared_int_fixed")

        assert result is False, spec.get_report()
        assert any("expected int or null" in str(error) for error in spec.errors), spec.get_report()

    def test_fixed_entity_rejects_unsupported_declared_types(self, project_cfg):
        """Unsupported column_types declarations should be reported as validation errors."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="unsupported_declared_type_fixed")

        assert result is False, spec.get_report()
        assert any("unsupported type 'integer'" in str(error).lower() for error in spec.errors), spec.get_report()

    def test_fixed_entity_rejects_invalid_project_conventions(self):
        """Malformed project conventions should surface as configuration errors."""
        project_cfg = {
            "options": {
                "fixed_entity_types": {
                    "conventions": [{"pattern": "abundance", "type": "integer"}],
                }
            },
            "entities": {
                "typed_fixed": {
                    "type": "fixed",
                    "columns": ["system_id", "label", "abundance"],
                    "keys": ["label"],
                    "public_id": "abundance_id",
                    "values": [[1, "Oak", 12]],
                }
            },
        }

        spec = FixedEntityFieldsSpecification(project_cfg)
        result = spec.is_satisfied_by(entity_name="typed_fixed")

        assert result is False, spec.get_report()
        assert any("unsupported type 'integer'" in str(error).lower() for error in spec.errors), spec.get_report()

    def test_fixed_with_append_and_empty_values_has_no_warning(self, project_cfg):
        """Fixed entities populated by append branches should not warn about empty values.

        Regression test for issue #427.
        """
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="fixed_with_append_empty_values")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0, spec.get_report()
        assert len(spec.warnings) == 0, spec.get_report()

    def test_fixed_with_append_and_missing_values_is_valid(self, project_cfg):
        """Fixed entities populated by append branches may omit values entirely.

        Regression test for issue #427.
        """
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="fixed_with_append_missing_values")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0, spec.get_report()
        assert len(spec.warnings) == 0, spec.get_report()

    def test_fixed_with_append_and_non_list_values_is_invalid(self, project_cfg):
        """Provided values must still be a list even when append branches exist."""
        spec = FixedEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="fixed_with_append_non_list_values")

        assert result is False, spec.get_report()
        assert any("must be of type(s) 'list'" in str(error) for error in spec.errors), spec.get_report()


class TestSqlEntityFieldsSpecification:
    """Tests for SqlEntityFieldsSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "valid_sql": {
                    "type": "sql",
                    "columns": ["id", "col1"],
                    "keys": ["id"],
                    "data_source": "db1",
                    "query": "SELECT * FROM table",
                },
                "missing_query": {"type": "sql", "columns": ["id", "col1"], "keys": ["id"], "data_source": "db1"},
            }
        }

    def test_valid_sql_entity(self, project_cfg):
        """Test validation passes for valid SQL entity."""
        spec = SqlEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_sql")

        assert result is True
        assert len(spec.errors) == 0

    def test_missing_query(self, project_cfg):
        """Test validation fails when query missing."""
        spec = SqlEntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_query")

        assert result is False
        assert len(spec.errors) > 0


class TestSqlColumnConfigurationSpecification:
    """Tests for SQL config-only column validation."""

    def test_manual_sql_requires_columns_when_auto_detect_disabled(self):
        project_cfg = {
            "entities": {
                "sql_entity": {
                    "type": "sql",
                    "columns": [],
                    "keys": [],
                    "data_source": "db1",
                    "query": "SELECT * FROM table",
                    "auto_detect_columns": False,
                }
            }
        }

        spec = SqlColumnConfigurationSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sql_entity")

        assert result is False
        assert any("auto-detect is disabled" in str(e) for e in spec.errors)

    def test_sql_rejects_duplicate_configured_columns(self):
        project_cfg = {
            "entities": {
                "sql_entity": {
                    "type": "sql",
                    "columns": ["col_a", "col_a"],
                    "keys": [],
                    "data_source": "db1",
                    "query": "SELECT * FROM table",
                }
            }
        }

        spec = SqlColumnConfigurationSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sql_entity")

        assert result is False
        assert any("contain duplicates" in str(e) for e in spec.errors)

    def test_manual_sql_key_validation_uses_producer_aware_entity_specification(self):
        project_cfg = {
            "entities": {
                "sql_entity": {
                    "type": "sql",
                    "columns": ["col_a"],
                    "keys": ["key_col"],
                    "data_source": "db1",
                    "query": "SELECT * FROM table",
                    "auto_detect_columns": False,
                }
            }
        }

        spec = SqlColumnConfigurationSpecification(project_cfg)
        entity_spec = EntityFieldsBaseSpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="sql_entity") is True

        assert entity_spec.is_satisfied_by(entity_name="sql_entity") is False
        error_text = "\n".join(str(error) for error in entity_spec.errors)
        assert "key_col" in error_text
        assert "'keys' do not create output columns" in error_text

    def test_auto_detect_sql_allows_keys_outside_configured_columns(self):
        project_cfg = {
            "entities": {
                "sql_entity": {
                    "type": "sql",
                    "columns": ["payload_col"],
                    "keys": ["key_col"],
                    "data_source": "db1",
                    "query": "SELECT * FROM table",
                    "auto_detect_columns": True,
                }
            }
        }

        spec = SqlColumnConfigurationSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sql_entity")

        assert result is True
        assert len(spec.errors) == 0


class TestNonFixedIdentityColumnsSpecification:
    """Tests for NonFixedIdentityColumnsSpecification."""

    def test_sql_entity_warns_for_system_id_in_columns(self):
        project_cfg = {
            "entities": {
                "sample": {
                    "type": "sql",
                    "columns": ["system_id", "sample_code"],
                    "keys": ["sample_code"],
                    "public_id": "sample_id",
                    "data_source": "db1",
                    "query": "SELECT sample_code FROM sample",
                }
            }
        }

        spec = NonFixedIdentityColumnsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample")

        assert result is True
        assert len(spec.errors) == 0
        assert any("not checked for positive, unique integer values" in str(warning) for warning in spec.warnings)

    def test_sql_entity_allows_public_id_in_columns(self):
        project_cfg = {
            "entities": {
                "method_group": {
                    "type": "sql",
                    "columns": ["method_group_id", "group_name"],
                    "keys": ["method_group_id"],
                    "public_id": "method_group_id",
                    "data_source": "db1",
                    "query": "SELECT method_group_id, group_name FROM method_groups",
                }
            }
        }

        spec = NonFixedIdentityColumnsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="method_group")

        assert result is True
        assert len(spec.errors) == 0

    def test_fixed_entity_allows_identity_columns(self):
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "keys": ["type_name"],
                    "public_id": "sample_type_id",
                    "values": [[1, None, "soil"]],
                }
            }
        }

        spec = NonFixedIdentityColumnsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is True
        assert len(spec.errors) == 0


class TestFixedEntitySystemIdSpecification:
    """Tests for FixedEntitySystemIdSpecification."""

    def test_valid_system_id_values(self):
        """Test validation passes for valid system_id values."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [1, 1, "Soil"],
                        [2, 2, "Wood"],
                        [3, 3, "Sediment"],
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is True
        assert len(spec.errors) == 0

    def test_non_sequential_system_id_is_valid(self):
        """Test that non-sequential system_id values are valid."""
        project_cfg = {
            "entities": {
                "location": {
                    "type": "fixed",
                    "columns": ["system_id", "location_id", "name"],
                    "public_id": "location_id",
                    "values": [
                        [1, 162, "Norway"],
                        [5, 205, "Sweden"],  # Gap in system_id is OK
                        [8, 207, "Finland"],
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="location")

        assert result is True
        assert len(spec.errors) == 0

    def test_dict_backed_system_id_values_are_valid(self):
        """Externally loaded fixed rows represented as dicts should validate their system_id values."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        {"system_id": 1, "sample_type_id": None, "type_name": "Soil"},
                        {"system_id": 2, "sample_type_id": None, "type_name": "Wood"},
                        {"system_id": 3, "sample_type_id": None, "type_name": "Sediment"},
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0, spec.get_report()

    def test_missing_system_id_column_is_valid(self):
        """Test that missing system_id column doesn't cause errors (will be auto-generated)."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [1, "Soil"],
                        [2, "Wood"],
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is True
        assert len(spec.errors) == 0

    def test_null_system_id_values_fail(self):
        """Test that null system_id values cause validation error."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [1, 1, "Soil"],
                        [None, 2, "Wood"],  # Null system_id
                        [3, 3, "Sediment"],
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is False
        assert len(spec.errors) == 1
        assert "null" in spec.errors[0].message.lower()
        assert spec.errors[0].kwargs.get("code") == "SYSTEM_ID_NULL_VALUES"

    def test_duplicate_system_id_values_fail(self):
        """Test that duplicate system_id values cause validation error."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [1, 1, "Soil"],
                        [2, 2, "Wood"],
                        [1, 3, "Sediment"],  # Duplicate system_id=1
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is False
        assert len(spec.errors) == 1
        assert "duplicate" in spec.errors[0].message.lower()
        assert spec.errors[0].kwargs.get("code") == "SYSTEM_ID_DUPLICATE_VALUES"

    def test_invalid_system_id_type_fails(self):
        """Test that non-integer system_id values cause validation error."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [1, 1, "Soil"],
                        ["not_an_int", 2, "Wood"],  # Invalid type
                        [3, 3, "Sediment"],
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is False
        assert len(spec.errors) >= 1
        assert any("not a valid integer" in err.message.lower() for err in spec.errors)
        assert any(err.kwargs.get("code") == "SYSTEM_ID_INVALID_TYPE" for err in spec.errors)

    def test_negative_system_id_fails(self):
        """Test that negative or zero system_id values cause validation error."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [1, 1, "Soil"],
                        [0, 2, "Wood"],  # Zero is invalid
                        [-1, 3, "Sediment"],  # Negative is invalid
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is False
        assert len(spec.errors) >= 2
        assert any("positive integer" in err.message.lower() for err in spec.errors)
        assert any(err.kwargs.get("code") == "SYSTEM_ID_INVALID_VALUE" for err in spec.errors)

    def test_multiple_errors_reported(self):
        """Test that multiple system_id errors are reported."""
        project_cfg = {
            "entities": {
                "sample_type": {
                    "type": "fixed",
                    "columns": ["system_id", "sample_type_id", "type_name"],
                    "public_id": "sample_type_id",
                    "values": [
                        [None, 1, "Soil"],  # Null
                        [2, 2, "Wood"],
                        [2, 3, "Sediment"],  # Duplicate
                    ],
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample_type")

        assert result is False
        assert len(spec.errors) == 2  # Null error + duplicate error

    def test_non_fixed_entity_skips_validation(self):
        """Test that non-fixed entities are not validated."""
        project_cfg = {
            "entities": {
                "sql_entity": {
                    "type": "sql",
                    "columns": ["system_id", "col1"],
                    "query": "SELECT *",
                    "data_source": "db1",
                }
            }
        }
        spec = FixedEntitySystemIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sql_entity")

        # Should pass - SQL entities are not validated by this spec
        assert result is True
        assert len(spec.errors) == 0


class TestEntityFieldsSpecification:
    """Tests for EntityFieldsSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "fixed_entity": {
                    "type": "fixed",
                    "columns": ["id", "col1"],
                    "keys": ["id"],
                    "public_id": "entity_id",
                    "values": [["id1", "val"]],
                },
                "sql_entity": {"type": "sql", "columns": ["id", "col1"], "keys": ["id"], "data_source": "db1", "query": "SELECT *"},
                "data_entity": {"type": "entity", "columns": ["id", "col1"], "keys": ["id"]},
            }
        }

    def test_fixed_entity(self, project_cfg):
        """Test validation uses FixedEntityFieldsSpecification for fixed type."""
        spec = EntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="fixed_entity")

        assert result is True

    def test_sql_entity(self, project_cfg):
        """Test validation uses SqlEntityFieldsSpecification for sql type."""
        spec = EntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sql_entity")

        assert result is True

    def test_data_entity(self, project_cfg):
        """Test validation uses base specification for data type."""
        spec = EntityFieldsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="data_entity")

        assert result is True


class TestUnnestSpecification:
    """Tests for UnnestSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "valid_unnest": {
                    "unnest": {"value_vars": ["col1", "col2"], "var_name": "variable", "value_name": "value", "id_vars": ["id"]}
                },
                "missing_var_name": {"unnest": {"value_vars": ["col1"], "value_name": "value"}},
                "non_list_value_vars": {"unnest": {"value_vars": "not_a_list", "var_name": "var", "value_name": "val"}},
            }
        }

    def test_valid_unnest(self, project_cfg):
        """Test validation passes for valid unnest config."""
        spec = UnnestSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_unnest")

        assert result is True
        assert len(spec.errors) == 0

    def test_missing_required_field(self, project_cfg):
        """Test validation fails when required field missing."""
        spec = UnnestSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_var_name")

        assert result is False
        assert len(spec.errors) > 0

    def test_non_list_value_vars(self, project_cfg):
        """Test validation fails when value_vars not a list."""
        spec = UnnestSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="non_list_value_vars")

        assert result is False
        assert len(spec.errors) > 0

    @pytest.mark.parametrize(
        ("unnest", "message"),
        [
            (
                {"value_vars": ["col1"], "var_name": "value", "value_name": "value"},
                "`var_name` and `value_name` to be different",
            ),
            (
                {"id_vars": ["variable"], "value_vars": ["col1"], "var_name": "variable", "value_name": "value"},
                "must not match `id_vars`",
            ),
            (
                {"id_vars": ["value"], "value_vars": ["col1"], "var_name": "variable", "value_name": "value"},
                "must not match `id_vars`",
            ),
        ],
    )
    def test_output_names_cannot_conflict(self, unnest, message):
        """Test validation rejects duplicate output names and id_vars collisions."""
        project_cfg = {"entities": {"test_entity": {"unnest": unnest}}}
        spec = UnnestSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="test_entity")

        assert result is False
        assert any(message in error.message for error in spec.errors)


class TestDropDuplicatesSpecification:
    """Tests for DropDuplicatesSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "bool_drop": {"drop_duplicates": True},
                "string_drop": {"drop_duplicates": "include:all"},
                "list_drop": {"drop_duplicates": ["col1", "col2"]},
                "invalid_type": {"drop_duplicates": 123},
                "mixed_list": {"drop_duplicates": ["col1", 123]},
                "dict_drop": {"drop_duplicates": {"columns": ["col1", "col2"]}},
                "dict_drop_with_fd": {
                    "drop_duplicates": {
                        "columns": ["col1"],
                        "check_functional_dependency": True,
                        "strict_functional_dependency": False,
                    }
                },
                "dict_drop_bool_columns": {"drop_duplicates": {"columns": True}},
                "dict_drop_string_columns": {"drop_duplicates": {"columns": "col1"}},
                "dict_drop_missing_columns": {"drop_duplicates": {"check_functional_dependency": True}},
                "dict_drop_invalid_fd": {"drop_duplicates": {"columns": ["col1"], "check_functional_dependency": "yes"}},
                "dict_drop_invalid_strict_fd": {"drop_duplicates": {"columns": ["col1"], "strict_functional_dependency": "no"}},
            }
        }

    def test_bool_drop_duplicates(self, project_cfg):
        """Test validation passes for boolean drop_duplicates."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="bool_drop")

        assert result is True

    def test_string_drop_duplicates(self, project_cfg):
        """Test validation passes for string drop_duplicates."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="string_drop")

        assert result is True

    def test_list_drop_duplicates(self, project_cfg):
        """Test validation passes for list drop_duplicates."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="list_drop")

        assert result is True

    def test_invalid_type(self, project_cfg):
        """Test validation fails for invalid type."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_type")

        assert result is False

    def test_mixed_list(self, project_cfg):
        """Test validation fails for non-string list items."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="mixed_list")

        assert result is False

    def test_dict_drop_duplicates(self, project_cfg):
        """Test validation passes for dict drop_duplicates with columns."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop")

        assert result is True

    def test_dict_drop_duplicates_with_fd_settings(self, project_cfg):
        """Test validation passes for dict with functional dependency settings."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop_with_fd")

        assert result is True

    def test_dict_drop_duplicates_bool_columns(self, project_cfg):
        """Test validation passes for dict with bool columns."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop_bool_columns")

        assert result is True

    def test_dict_drop_duplicates_string_columns(self, project_cfg):
        """Test validation passes for dict with string columns."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop_string_columns")

        assert result is True

    def test_dict_drop_duplicates_missing_columns(self, project_cfg):
        """Test validation fails when dict missing columns key."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop_missing_columns")

        assert result is False
        assert len(spec.errors) > 0

    def test_dict_drop_duplicates_invalid_fd_check(self, project_cfg):
        """Test validation fails when check_functional_dependency is not bool."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop_invalid_fd")

        assert result is False
        assert len(spec.errors) > 0

    def test_dict_drop_duplicates_invalid_strict_fd(self, project_cfg):
        """Test validation fails when strict_functional_dependency is not bool."""
        spec = DropDuplicatesSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dict_drop_invalid_strict_fd")

        assert result is False
        assert len(spec.errors) > 0


class TestForeignKeySpecification:
    """Tests for ForeignKeySpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "valid_fk": {"foreign_keys": [{"entity": "target", "local_keys": ["id"], "remote_keys": ["ref_id"]}]},
                "missing_entity": {"foreign_keys": [{"local_keys": ["id"], "remote_keys": ["ref_id"]}]},
                "mismatched_keys": {"foreign_keys": [{"entity": "target", "local_keys": ["id"], "remote_keys": ["ref1", "ref2"]}]},
                "invalid_extra": {"foreign_keys": [{"entity": "t", "local_keys": ["id"], "remote_keys": ["id"], "extra_columns": 123}]},
            }
        }

    def test_valid_foreign_key(self, project_cfg):
        """Test validation passes for valid foreign key."""
        spec = ForeignKeySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_fk")

        assert result is True
        assert len(spec.errors) == 0

    def test_missing_entity_field(self, project_cfg):
        """Test validation fails when entity field missing."""
        spec = ForeignKeySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_entity")

        assert result is False
        assert len(spec.errors) > 0

    def test_mismatched_key_lengths(self, project_cfg):
        """Test validation fails when key lengths don't match."""
        spec = ForeignKeySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="mismatched_keys")

        assert result is False
        assert any("length" in str(e) for e in spec.errors)

    def test_invalid_extra_columns_type(self, project_cfg):
        """Test validation fails for invalid extra_columns type."""
        spec = ForeignKeySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_extra")

        assert result is False

    @pytest.mark.parametrize(
        ("fk", "expected_field"),
        [
            (
                {"entity": "target", "local_keys": ["id"], "remote_keys": ["ref_id"], "contraints": {}},
                "foreign_keys[0].contraints",
            ),
            (
                {"entity": "target", "local_keys": ["id"], "remote_keys": ["ref_id"], "constraints": []},
                "foreign_keys[0].constraints",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"cardinality": "many-to-one"},
                },
                "foreign_keys[0].constraints.cardinality",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"allow_null_keys": "false"},
                },
                "foreign_keys[0].constraints.allow_null_keys",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"allow_unmatched_left": 1},
                },
                "foreign_keys[0].constraints.allow_unmatched_left",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"allow_unmatched_right": "true"},
                },
                "foreign_keys[0].constraints.allow_unmatched_right",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"allow_row_decrease": "false"},
                },
                "foreign_keys[0].constraints.allow_row_decrease",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"require_unique_left": "true"},
                },
                "foreign_keys[0].constraints.require_unique_left",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"require_unique_right": "true"},
                },
                "foreign_keys[0].constraints.require_unique_right",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"null_keys_equal": "true"},
                },
                "foreign_keys[0].constraints.null_keys_equal",
            ),
            (
                {
                    "entity": "target",
                    "local_keys": ["id"],
                    "remote_keys": ["ref_id"],
                    "constraints": {"cardinality": "many_to_one", "allow_unmatched_lef": False},
                },
                "foreign_keys[0].constraints.allow_unmatched_lef",
            ),
        ],
    )
    def test_invalid_fk_fields_report_entity_and_index(self, fk, expected_field):
        project_cfg = {"entities": {"orders": {"foreign_keys": [fk]}}}
        spec = ForeignKeySpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="orders") is False
        issue = next(issue for issue in spec.errors if issue.field == expected_field)
        assert issue.entity == "orders"
        assert "foreign key #1" in issue.message

    @pytest.mark.parametrize("cardinality", ["one_to_one", "many_to_one", "one_to_many", "many_to_many"])
    def test_valid_constraints_are_accepted(self, cardinality):
        project_cfg = {
            "entities": {
                "orders": {
                    "foreign_keys": [
                        {
                            "entity": "customers",
                            "local_keys": ["customer_id"],
                            "remote_keys": ["id"],
                            "constraints": {
                                "cardinality": cardinality,
                                "allow_unmatched_left": False,
                                "allow_unmatched_right": True,
                                "allow_row_decrease": False,
                                "require_unique_left": True,
                                "require_unique_right": False,
                                "allow_null_keys": True,
                                "null_keys_equal": False,
                            },
                        }
                    ]
                }
            }
        }
        spec = ForeignKeySpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="orders") is True
        assert not spec.errors

    def test_materialized_source_state_is_checked_only_after_restoration(self):
        saved_foreign_keys = [{"entity": "target", "local_keys": ["id"], "remote_keys": ["ref_id"], "contraints": {}}]
        project_cfg = {"entities": {"orders": {"materialized": {"source_state": {"foreign_keys": saved_foreign_keys}}}}}
        expected_saved_foreign_keys = [{"entity": "target", "local_keys": ["id"], "remote_keys": ["ref_id"], "contraints": {}}]
        spec = ForeignKeySpecification(project_cfg)

        assert spec.is_satisfied_by(entity_name="orders") is True
        assert not spec.errors
        assert project_cfg["entities"]["orders"]["materialized"]["source_state"]["foreign_keys"] == expected_saved_foreign_keys

        restored_cfg = {"entities": {"orders": {"foreign_keys": saved_foreign_keys}}}
        restored_spec = ForeignKeySpecification(restored_cfg)
        assert restored_spec.is_satisfied_by(entity_name="orders") is False
        assert any(issue.field == "foreign_keys[0].contraints" for issue in restored_spec.errors)


class TestPublicIdSpecification:
    """Tests for PublicIdSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "valid_id": {"public_id": "entity_id"},
                "no_id_suffix": {"public_id": "entity"},
                "non_string_id": {"public_id": 123},
                "no_public_id": {},
                "source_entity": {"public_id": "site_id"},
                "derived_conflict": {"source": "source_entity", "public_id": "site_id"},
            }
        }

    def test_valid_public_id(self, project_cfg):
        """Test validation passes for valid public_id."""
        spec = PublicIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_id")

        assert result is True
        assert len(spec.warnings) == 0

    def test_no_id_suffix_error(self, project_cfg):
        """Test error when public_id doesn't end with _id."""
        spec = PublicIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="no_id_suffix")

        assert result is False
        assert len(spec.errors) > 0

    def test_non_string_public_id(self, project_cfg):
        """Test validation fails for non-string public_id."""
        spec = PublicIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="non_string_id")

        assert result is False

    def test_derived_entity_public_id_cannot_match_source_public_id(self, project_cfg):
        """Test validation fails when derived entity reuses its source public_id."""
        spec = PublicIdSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="derived_conflict")

        assert result is False
        assert any("conflicts with source entity" in str(error) for error in spec.errors)


class TestExtraColumnsExpressionSpecification:
    """Tests for entity-level extra_columns preflight validation."""

    @pytest.fixture
    def project_cfg(self):
        return {
            "entities": {
                "valid": {
                    "type": "entity",
                    "columns": ["first", "last", "name"],
                    "keys": ["name"],
                    "extra_columns": {
                        "label": "{first} {last}",
                        "display": "=concat(first, ' ', last)",
                        "kind": "specimen",
                    },
                },
                "invalid_type": {
                    "type": "entity",
                    "columns": ["name"],
                    "keys": ["name"],
                    "extra_columns": ["bad"],
                },
                "missing_interpolation": {
                    "type": "entity",
                    "columns": ["first"],
                    "keys": ["first"],
                    "extra_columns": {"label": "{first}-{missing}"},
                },
                "invalid_formula": {
                    "type": "entity",
                    "columns": ["first"],
                    "keys": ["first"],
                    "extra_columns": {"display": "=unknown_func(first)"},
                },
                "stage_order": {
                    "type": "entity",
                    "columns": ["first"],
                    "keys": ["first"],
                    "extra_columns": {
                        "display": "{full_name}",
                        "full_name": "{first}-sample",
                    },
                },
                "mixed": {
                    "type": "entity",
                    "columns": ["first", "last"],
                    "keys": ["first"],
                    "extra_columns": {
                        "valid_label": "{first} {last}",
                        "bad_label": "{first} {missing}",
                        "bad_formula": "=unknown_func(first)",
                    },
                },
            }
        }

    def test_valid_extra_columns(self, project_cfg):
        spec = ExtraColumnsExpressionSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0
        assert len(spec.warnings) == 0

    def test_invalid_extra_columns_type(self, project_cfg):
        spec = ExtraColumnsExpressionSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_type")

        assert result is False
        assert any("must be a dictionary" in str(error) for error in spec.errors)

    def test_missing_interpolation_reference_fails_preflight(self, project_cfg):
        spec = ExtraColumnsExpressionSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="missing_interpolation")

        assert result is False
        assert any("never available" in str(error) and "missing" in str(error) for error in spec.errors)

    def test_invalid_formula_fails_preflight(self, project_cfg):
        spec = ExtraColumnsExpressionSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_formula")

        assert result is False
        assert any("Invalid formula" in str(error) and "unknown_func" in str(error) for error in spec.errors)

    def test_stage_order_reference_warns_but_does_not_fail(self, project_cfg):
        spec = ExtraColumnsExpressionSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="stage_order")

        assert result is True, spec.get_report()
        assert len(spec.errors) == 0
        assert any("deferred evaluation" in str(warning) and "full_name" in str(warning) for warning in spec.warnings)

    def test_entity_specification_includes_extra_columns_preflight(self, project_cfg):
        spec = EntitySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="mixed")

        assert result is False
        assert any("bad_label" in str(error) and "missing" in str(error) for error in spec.errors)
        assert any("bad_formula" in str(error) and "unknown_func" in str(error) for error in spec.errors)


class TestExtraColumnsConflictsSpecification:
    """Tests for extra_columns conflict validation."""

    def test_conflict_with_existing_column_is_error(self):
        project_cfg = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "columns": ["sample_code", "sample_name"],
                    "keys": ["sample_code"],
                    "extra_columns": {
                        "sample_name": "sample_code",
                    },
                }
            }
        }

        spec = ExtraColumnsConflictsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample")

        assert result is False
        assert len(spec.errors) == 1
        assert "conflicts with an existing result column" in spec.errors[0].message

    def test_entity_specification_fails_on_system_id_conflict(self):
        project_cfg = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "columns": ["sample_code"],
                    "keys": ["sample_code"],
                    "extra_columns": {
                        "system_id": "sample_code",
                    },
                }
            }
        }

        spec = EntitySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample")

        assert result is False
        assert any("extra_columns 'system_id' conflicts" in issue.message for issue in spec.errors)

    def test_key_matching_extra_column_is_allowed(self):
        """A business key may reference an extra_columns entry because keys add no result column."""
        project_cfg = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "columns": ["sample_code"],
                    "keys": ["sample_code", "derived_key"],
                    "extra_columns": {
                        "derived_key": "sample_code",
                    },
                }
            }
        }

        spec = ExtraColumnsConflictsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample")

        assert result is True
        assert not spec.errors

    def test_extra_column_used_as_unnest_id_var_is_allowed(self):
        """An extra_column may supply a column that unnest carries through as an id_var."""
        project_cfg = {
            "entities": {
                "abundance_property": {
                    "type": "entity",
                    "keys": [],
                    "columns": ["rAnzahl", "abundance_id"],
                    "public_id": "abundance_property_id",
                    "extra_columns": {"property_group": "AbundanceProperty"},
                    "unnest": {
                        "id_vars": ["property_group", "abundance_id"],
                        "value_vars": ["rAnzahl"],
                        "var_name": "property_type",
                        "value_name": "property_value",
                    },
                }
            }
        }

        spec = ExtraColumnsConflictsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="abundance_property")

        assert result is True, spec.get_report()
        assert not spec.errors

    def test_extra_column_conflicting_with_unnest_output_is_error(self):
        """extra_columns must not override unnest var_name or value_name outputs."""
        project_cfg = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "columns": ["value"],
                    "extra_columns": {"property_type": "value", "property_value": "value"},
                    "unnest": {
                        "id_vars": ["value"],
                        "value_vars": ["other"],
                        "var_name": "property_type",
                        "value_name": "property_value",
                    },
                }
            }
        }

        spec = ExtraColumnsConflictsSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="sample")

        assert result is False
        conflicting = {error.message.split("'")[1] for error in spec.errors}
        assert conflicting == {"property_type", "property_value"}


class TestExtraColumnFillsPublicId:
    """An extra column may fill the entity's public_id when no value is lost, skipped or replaced by a constant."""

    @staticmethod
    def _check(**overrides: Any) -> ExtraColumnsConflictsSpecification:
        entity: dict[str, Any] = {
            "type": "openpyxl",
            "public_id": "genus_id",
            "keys": ["genus_name"],
            "columns": ["sead_genus_id", "genus_name"],
            "extra_columns": {"genus_id": "sead_genus_id"},
        }
        entity.update(overrides)
        family: dict[str, Any] = {"type": "openpyxl", "public_id": "family_id", "columns": ["family_name", "code"]}
        spec = ExtraColumnsConflictsSpecification({"entities": {"genus": entity, "family": family}})
        spec.is_satisfied_by(entity_name="genus")
        return spec

    @pytest.mark.parametrize(
        "value",
        ["sead_genus_id", "SEAD_GENUS_ID", "=to_int(sead_genus_id)", "{sead_genus_id}", None],
        ids=["copy", "copy-other-case", "formula", "interpolation", "null"],
    )
    def test_value_from_a_column_is_allowed(self, value: str | None):
        spec = self._check(extra_columns={"genus_id": value})

        assert not spec.errors
        assert not spec.warnings

    UNNEST = {"id_vars": ["genus_id"], "value_vars": ["genus_name"], "var_name": "kind", "value_name": "reading"}
    FOREIGN_KEY = {"entity": "family", "local_keys": ["family_name"], "remote_keys": ["family_name"]}

    @pytest.mark.parametrize("columns", [["sead_genus_id", "genus_name"], []], ids=["columns-listed", "no-columns"])
    def test_copy_of_another_extra_column_is_an_error(self, columns: list[str]):
        """Extra columns are never copied by name, so the name would become the ID of every row."""
        spec = self._check(columns=columns, extra_columns={"clean_id": "=to_int(sead_genus_id)", "genus_id": "clean_id"})

        assert len(spec.errors) == 1
        assert "'clean_id'" in spec.errors[0].message

    @pytest.mark.parametrize("value", ["family_id", "family_code"], ids=["parent-public-id", "fk-extra-column"])
    def test_copy_of_a_column_added_by_a_foreign_key_is_an_error(self, value: str):
        foreign_key = {**self.FOREIGN_KEY, "extra_columns": {"family_code": "code"}}
        spec = self._check(foreign_keys=[foreign_key], extra_columns={"genus_id": value})

        assert len(spec.errors) == 1
        assert f"'{value}'" in spec.errors[0].message

    @pytest.mark.parametrize("value", ["kind", "reading"], ids=["var-name", "value-name"])
    def test_copy_of_an_unnest_output_is_an_error(self, value: str):
        spec = self._check(unnest=self.UNNEST, extra_columns={"genus_id": value})

        assert len(spec.errors) == 1
        assert f"'{value}'" in spec.errors[0].message

    def test_copy_of_a_foreign_key_input_column_is_allowed(self):
        foreign_key = {**self.FOREIGN_KEY, "local_keys": ["sead_genus_id"]}

        assert not self._check(columns=["genus_name"], foreign_keys=[foreign_key]).errors

    @pytest.mark.parametrize("output", ["var_name", "value_name"])
    def test_public_id_that_is_an_unnest_output_is_a_conflict(self, output: str):
        spec = self._check(unnest={**self.UNNEST, output: "genus_id"})

        assert len(spec.errors) == 1
        assert "conflicts with an existing result column" in spec.errors[0].message

    def test_public_id_named_system_id_is_a_conflict(self):
        spec = self._check(public_id="system_id", extra_columns={"system_id": "sead_genus_id"})

        assert len(spec.errors) == 1
        assert "conflicts with an existing result column" in spec.errors[0].message

    @pytest.mark.parametrize(
        "extra_columns",
        [
            {"genus_id": "=to_int(reading)"},
            {"genus_id": "{kind}"},
            {"clean_id": "=to_int(reading)", "genus_id": "=to_int(clean_id)"},
            {"genus_id": "=to_int(family_id)"},
            {"genus_id": "=to_int(system_id)"},
        ],
        ids=["value-name", "var-name", "through-another-extra-column", "foreign-key-column", "system-id"],
    )
    def test_formula_that_needs_a_column_added_after_unnest_is_an_error(self, extra_columns: dict[str, str]):
        """Unnest needs the public_id, and no unnest output or foreign key column exists before it runs."""
        spec = self._check(unnest=self.UNNEST, foreign_keys=[self.FOREIGN_KEY], extra_columns=extra_columns)

        assert len(spec.errors) == 1
        assert "unnest" in spec.errors[0].message

    def test_formula_on_a_foreign_key_column_is_allowed_without_unnest(self):
        assert not self._check(foreign_keys=[self.FOREIGN_KEY], extra_columns={"genus_id": "=to_int(family_id)"}).errors

    def test_formula_on_a_source_column_that_a_foreign_key_also_adds_is_allowed_with_unnest(self):
        spec = self._check(
            columns=["family_id", "genus_name"],
            unnest=self.UNNEST,
            foreign_keys=[self.FOREIGN_KEY],
            extra_columns={"genus_id": "=to_int(family_id)"},
        )

        assert not spec.errors

    def test_public_id_kept_by_unnest_is_allowed(self):
        unnest = {"id_vars": ["genus_id"], "value_vars": ["genus_name"], "var_name": "kind", "value_name": "text"}

        assert not self._check(unnest=unnest).errors

    @pytest.mark.parametrize(
        ("overrides", "reason"),
        [
            ({"columns": ["sead_genus_id", "genus_id"]}, "'columns' already lists it"),
            ({"type": "fixed"}, "type 'fixed'"),
            ({"type": "merged"}, "type 'merged'"),
            ({"append": [{"source": "other"}]}, "'append'"),
            ({"unnest": {"id_vars": ["genus_name"], "value_vars": ["x"], "var_name": "k", "value_name": "v"}}, "'id_vars'"),
            ({"extra_columns": {"genus_id": "sead_genusid"}}, "'sead_genusid'"),
            ({"extra_columns": {"genus_id": 5}}, "constant"),
            ({"extra_columns": {"genus_id": "==5"}}, "constant"),
        ],
        ids=["in-columns", "fixed", "merged", "append", "dropped-by-unnest", "unknown-column", "number", "escaped-literal"],
    )
    def test_unsafe_value_is_an_error_that_names_the_reason(self, overrides: dict[str, Any], reason: str):
        spec = self._check(**overrides)

        assert len(spec.errors) == 1
        assert "'genus_id'" in spec.errors[0].message
        assert reason in spec.errors[0].message

    def test_column_name_cannot_be_checked_without_a_column_list(self):
        """Columns are then detected from the source, so a misspelled name is only known when the data is loaded."""
        spec = self._check(columns=[])

        assert not spec.errors
        assert len(spec.warnings) == 1
        assert "'sead_genus_id'" in spec.warnings[0].message


class TestAppendSpecification:
    """Tests for AppendSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "valid_fixed_append": {
                    "columns": ["system_id", "target_id", "value"],
                    "public_id": "target_id",
                    "append": [{"type": "fixed", "values": [["a"], ["b"]]}],
                    "append_mode": "all",
                },
                "valid_sql_append": {
                    "columns": ["system_id", "target_id", "value"],
                    "public_id": "target_id",
                    "append": [{"type": "sql", "query": "SELECT * FROM table"}],
                },
                "valid_source_append": {
                    "columns": ["system_id", "target_id", "value"],
                    "public_id": "target_id",
                    "append": [{"source": "other_entity"}],
                },
                "valid_source_with_type_entity": {
                    "columns": ["system_id", "target_id", "value"],
                    "public_id": "target_id",
                    "append": [{"type": "entity", "source": "other_entity"}],
                },
                "invalid_source_with_wrong_type": {"append": [{"type": "fixed", "source": "other_entity", "values": []}]},
                "neither_type_nor_source": {"append": [{}]},
                "invalid_mode": {"columns": ["value"], "append": [{"type": "fixed", "values": []}], "append_mode": "invalid"},
                "source_name_mismatch": {
                    "columns": ["system_id", "target_id", "name", "category"],
                    "public_id": "target_id",
                    "append": [{"source": "legacy_entity"}],
                },
                "source_position_match": {
                    "columns": ["system_id", "target_id", "name", "category"],
                    "public_id": "target_id",
                    "append": [{"source": "legacy_entity", "align_by_position": True}],
                },
                "source_position_count_mismatch": {
                    "columns": ["system_id", "target_id", "name", "category"],
                    "public_id": "target_id",
                    "append": [{"source": "short_entity", "align_by_position": True}],
                },
                "other_entity": {"columns": ["system_id", "other_id", "value"], "public_id": "other_id"},
                "legacy_entity": {
                    "columns": ["system_id", "legacy_id", "legacy_name", "legacy_category"],
                    "public_id": "legacy_id",
                },
                "short_entity": {"columns": ["system_id", "short_id", "legacy_name"], "public_id": "short_id"},
            }
        }

    def test_valid_fixed_append(self, project_cfg):
        """Test validation passes for valid fixed append."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_fixed_append")

        assert result is True

    def test_valid_sql_append(self, project_cfg):
        """Test validation passes for valid SQL append."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_sql_append")

        assert result is True

    def test_valid_source_append(self, project_cfg):
        """Test validation passes for valid source append (shorthand form)."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_source_append")

        assert result is True
        assert not spec.warnings

    def test_valid_source_with_type_entity(self, project_cfg):
        """Test validation passes for source append with type: entity (explicit form)."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_source_with_type_entity")

        assert result is True

    def test_invalid_source_with_wrong_type(self, project_cfg):
        """Test validation fails when type is not 'entity' but source is specified."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_source_with_wrong_type")

        assert result is False
        assert any("type must be 'entity'" in str(e) for e in spec.errors)

    def test_neither_type_nor_source(self, project_cfg):
        """Test validation fails when neither type nor source specified."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="neither_type_nor_source")

        assert result is False
        assert any("must specify either" in str(e) for e in spec.errors)

    def test_invalid_append_mode(self, project_cfg):
        """Test validation fails for invalid append_mode."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_mode")

        assert result is False

    @pytest.mark.parametrize(("append_mode", "warned_fields"), [("distinct", ["append_mode"]), ("all", [])])
    def test_append_mode_distinct_gives_a_warning(self, append_mode, warned_fields):
        """The mode 'distinct' removes no rows, so it is reported together with the setting that does."""
        append = [{"type": "fixed", "values": [["a"]]}]
        spec = AppendSpecification({"entities": {"site": {"columns": ["value"], "append": append, "append_mode": append_mode}}})

        assert spec.is_satisfied_by(entity_name="site") is True
        assert [issue.field for issue in spec.warnings] == warned_fields
        assert all("use 'drop_duplicates'" in issue.message for issue in spec.warnings)

    def test_source_append_match_by_name_rejects_missing_payload_columns(self, project_cfg):
        """Name-based source append should fail when payload columns do not match."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="source_name_mismatch")

        assert result is False
        assert any("match-by-name is not possible" in str(e) for e in spec.errors)

    def test_source_append_align_by_position_ignores_identity_columns(self, project_cfg):
        """Position matching should compare payload columns only."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="source_position_match")

        assert result is True, spec.get_report()

    def test_source_append_align_by_position_requires_equal_payload_counts(self, project_cfg):
        """Position matching should fail when payload column counts differ."""
        spec = AppendSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="source_position_count_mismatch")

        assert result is False
        assert any("equal payload column counts" in str(e) for e in spec.errors)


class TestFilterSpecification:
    """Tests for staged filter validation."""

    @pytest.fixture
    def project_cfg(self):
        return {
            "entities": {
                "allowed_measurements": {"type": "entity", "keys": ["value_name"], "columns": ["value_name"]},
                "measurement": {
                    "type": "entity",
                    "columns": ["ph", "loi", "cond"],
                    "unnest": {
                        "value_vars": ["ph", "loi", "cond"],
                        "var_name": "value_name",
                        "value_name": "value",
                    },
                    "filters": [],
                },
            }
        }

    def test_valid_exists_in_after_unnest_filter(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [
            {
                "type": "exists_in",
                "stage": "after_unnest",
                "column": "value_name",
                "other_entity": "allowed_measurements",
                "other_column": "value_name",
            }
        ]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is True
        assert len(spec.errors) == 0

    @pytest.mark.parametrize("filter_type", ["nope", ["query"]])
    def test_unknown_filter_type_is_reported(self, project_cfg, filter_type):
        """An unknown filter type gives an error on the filter instead of stopping validation."""
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [{"type": filter_type}]

        assert spec.is_satisfied_by(entity_name="measurement") is False
        assert len(spec.errors) == 1
        assert "unknown filter type" in spec.errors[0].message
        assert spec.errors[0].field == "filters[0].type"

    def test_invalid_filter_stage(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [{"type": "query", "stage": "postprocess", "query": "value > 0"}]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any("Invalid filter stage" in str(error) for error in spec.errors)

    def test_extract_stage_cannot_reference_unnested_column(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [
            {
                "type": "exists_in",
                "stage": "extract",
                "column": "value_name",
                "other_entity": "allowed_measurements",
                "other_column": "value_name",
            }
        ]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any("not available at stage 'extract'" in str(error) for error in spec.errors)

    def test_nonexistent_other_entity(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [
            {
                "type": "exists_in",
                "stage": "after_unnest",
                "column": "value_name",
                "other_entity": "missing_entity",
            }
        ]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any("non-existent entity 'missing_entity'" in str(error) for error in spec.errors)

    @pytest.mark.parametrize(
        ("old_key", "new_key"),
        [("entity", "other_entity"), ("remote_column", "other_column")],
    )
    def test_exists_in_rejects_keys_the_filter_ignores(self, project_cfg, old_key, new_key):
        spec = FilterSpecification(project_cfg)
        filter_cfg = {"type": "exists_in", "stage": "after_unnest", "column": "value_name", "other_entity": "allowed_measurements"}
        filter_cfg[old_key] = "allowed_measurements" if old_key == "entity" else "value_name"
        if old_key == "entity":
            del filter_cfg["other_entity"]
        project_cfg["entities"]["measurement"]["filters"] = [filter_cfg]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any(f"rename '{old_key}' to '{new_key}'" in str(error) for error in spec.errors)

    def test_missing_other_column_in_reference_entity(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [
            {
                "type": "exists_in",
                "stage": "after_unnest",
                "column": "value_name",
                "other_entity": "allowed_measurements",
                "other_column": "missing_column",
            }
        ]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any("other_column 'missing_column' not found" in str(error) for error in spec.errors)

    def test_query_filter_reports_missing_column_using_pandas(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [
            {"type": "query", "stage": "after_unnest", "query": "~missing_column.isnull()"}
        ]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any("missing_column" in str(error) and "not available" in str(error) for error in spec.errors)

    def test_query_filter_reports_invalid_pandas_syntax(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["filters"] = [{"type": "query", "stage": "after_unnest", "query": "value >>> 0"}]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is False
        assert any("invalid pandas query syntax" in str(error) for error in spec.errors)

    def test_query_filter_accepts_backticks_and_external_variables(self, project_cfg):
        spec = FilterSpecification(project_cfg)
        project_cfg["entities"]["measurement"]["columns"].append("measure name")
        project_cfg["entities"]["measurement"]["filters"] = [
            {"type": "query", "stage": "after_unnest", "query": "`measure name` in @allowed_names"}
        ]

        result = spec.is_satisfied_by(entity_name="measurement")

        assert result is True
        assert len(spec.errors) == 0

    def test_query_filter_skips_column_check_when_source_schema_is_unknown(self):
        project_cfg = {
            "entities": {
                "dynamic_query": {
                    "type": "sql",
                    "auto_detect_columns": True,
                    "filters": [{"type": "query", "query": "detected_column > 0"}],
                }
            }
        }
        spec = FilterSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="dynamic_query")

        assert result is True
        assert len(spec.errors) == 0


class TestDependsOnSpecification:
    """Tests for DependsOnSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "entity1": {"depends_on": ["entity2"]},
                "entity2": {},
                "invalid_dep": {"depends_on": ["nonexistent"]},
            }
        }

    def test_valid_dependency(self, project_cfg):
        """Test validation passes for valid dependency."""
        spec = DependsOnSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="entity1")

        assert result is True

    def test_nonexistent_dependency(self, project_cfg):
        """Test validation fails for nonexistent dependency."""
        spec = DependsOnSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_dep")

        assert result is False
        assert any("non-existent entity" in str(e) for e in spec.errors)


class TestEntityReferencesExistSpecification:
    """Tests for EntityReferencesExistSpecification."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "entity1": {
                    "source": "entity2",
                    "depends_on": ["entity2"],
                    "foreign_keys": [{"entity": "entity2", "local_keys": ["id"], "remote_keys": ["id"]}],
                },
                "entity2": {},
                "invalid_refs": {
                    "source": "missing",
                    "depends_on": ["missing2"],
                    "foreign_keys": [{"entity": "missing3", "local_keys": ["id"], "remote_keys": ["id"]}],
                },
            }
        }

    def test_valid_references(self, project_cfg):
        """Test validation passes when all references exist."""
        spec = EntityReferencesExistSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="entity1")

        assert result is True

    def test_missing_source_reference(self, project_cfg):
        """Test validation fails for missing source reference."""
        spec = EntityReferencesExistSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_refs")

        assert result is False
        assert any("source" in str(e).lower() for e in spec.errors)

    def test_missing_dependency_reference(self, project_cfg):
        """Test validation fails for missing dependency reference."""
        spec = EntityReferencesExistSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_refs")

        assert result is False
        assert any("depends on non-existent" in str(e) for e in spec.errors)

    def test_missing_foreign_key_reference(self, project_cfg):
        """Test validation fails for missing foreign key reference."""
        spec = EntityReferencesExistSpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid_refs")

        assert result is False
        assert any("foreign key" in str(e).lower() for e in spec.errors)


class TestEntitySpecification:
    """Tests for EntitySpecification composite."""

    @pytest.fixture
    def project_cfg(self):
        """Sample project configuration."""
        return {
            "entities": {
                "valid_entity": {
                    "type": "sql",
                    "columns": ["id", "col1"],
                    "keys": ["id"],
                    "data_source": "db1",
                    "query": "SELECT *",
                    "public_id": "entity_id",
                }
            }
        }

    def test_valid_entity_passes_all_specs(self, project_cfg):
        """Test that valid entity passes all specifications."""
        spec = EntitySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="valid_entity")

        assert result is True
        assert len(spec.errors) == 0

    def test_get_specifications_returns_list(self, project_cfg):
        """Test get_specifications returns proper list."""
        spec = EntitySpecification(project_cfg)

        specs = spec.get_specifications()

        assert isinstance(specs, list)
        assert len(specs) > 0
        assert all(hasattr(s, "is_satisfied_by") for s in specs)

    def test_aggregates_errors_from_subspecs(self, project_cfg):
        """Test that errors from sub-specifications are aggregated."""
        # Create invalid entity
        project_cfg["entities"]["invalid"] = {"type": "sql"}  # Missing required fields

        spec = EntitySpecification(project_cfg)

        result = spec.is_satisfied_by(entity_name="invalid")

        assert result is False
        assert len(spec.errors) > 0


class TestFixedEntityKeyValues:
    """Inline fixed rows must have a value in every business key column."""

    BOUND = {"data_provider_code": "provider-code", "provider_schema": "schema-code"}

    @staticmethod
    def _check(values, *, keys=("Fustel", "EVNr"), metadata=None, columns=("Fustel", "EVNr", "Name")):
        cfg = {
            "metadata": metadata if metadata is not None else {},
            "entities": {"site": {"type": "fixed", "public_id": "site_id", "keys": list(keys), "columns": list(columns), "values": values}},
        }
        spec = FixedEntityFieldsSpecification(cfg)
        spec.is_satisfied_by(entity_name="site")
        return spec

    def test_missing_key_value_in_a_data_only_row_is_an_error_for_a_bound_project(self):
        spec = self._check([["A", "1", "x"], ["B", None, "y"]], metadata=self.BOUND)

        errors = [e for e in spec.errors if e.column == "EVNr"]
        assert len(errors) == 1
        assert errors[0].entity == "site" and errors[0].field == "values"
        assert "row 1" in errors[0].message and "source value" in errors[0].message

    def test_missing_key_value_in_a_full_row_is_found_at_the_right_position(self):
        """Full rows start with system_id and public_id, so the key position shifts by two."""
        spec = self._check([[1, 38, "A", "1", "x"], [2, None, "B", "", "y"]], metadata=self.BOUND)

        assert [(e.column, "row 1" in e.message) for e in spec.errors if e.column] == [("EVNr", True)]

    def test_an_unbound_project_only_gets_a_warning(self):
        spec = self._check([["A", None, "x"]])

        assert not [e for e in spec.errors if e.column == "EVNr"]
        assert [w.column for w in spec.warnings if w.column == "EVNr"] == ["EVNr"]

    def test_present_key_values_give_no_finding(self):
        spec = self._check([["A", "1", "x"], ["B", "2", None]], metadata=self.BOUND)

        assert not [i for i in spec.errors + spec.warnings if i.column in ("Fustel", "EVNr")]

    def test_a_missing_value_outside_the_keys_is_allowed(self):
        spec = self._check([["A", "1", None]], keys=("Fustel", "EVNr"), metadata=self.BOUND)

        assert not [i for i in spec.errors + spec.warnings if i.column == "Name"]

    def test_unassigned_public_id_in_a_key_is_not_reported(self):
        """A public_id key is filled in later from the mapping, so a null there is expected."""
        spec = self._check([[1, None, "A", "1", "x"]], keys=("site_id", "Fustel"), metadata=self.BOUND)

        assert not [i for i in spec.errors + spec.warnings if i.column == "site_id"]


class TestNullableKeysSpecification:
    """Tests for the structural rules of `nullable_keys`."""

    @staticmethod
    def _project_cfg(**entity: object) -> dict:
        return {"entities": {"abundance": {"type": "entity", "columns": ["a", "b", "c"], "keys": ["a", "b", "c"], **entity}}}

    def test_proper_subset_of_keys_is_valid(self):
        spec = NullableKeysSpecification(self._project_cfg(nullable_keys=["b", "c"]))

        assert spec.is_satisfied_by(entity_name="abundance")
        assert not spec.errors

    def test_empty_list_is_valid(self):
        spec = NullableKeysSpecification(self._project_cfg(nullable_keys=[]))

        assert spec.is_satisfied_by(entity_name="abundance")

    def test_absent_field_is_valid(self):
        spec = NullableKeysSpecification(self._project_cfg())

        assert spec.is_satisfied_by(entity_name="abundance")
        assert not spec.errors

    def test_column_that_is_not_a_key_is_an_error(self):
        spec = NullableKeysSpecification(self._project_cfg(nullable_keys=["b", "z", "y"]))

        assert not spec.is_satisfied_by(entity_name="abundance")
        assert [(e.field, e.message) for e in spec.errors] == [
            ("nullable_keys", "Entity 'abundance': nullable_keys lists column(s) ['y', 'z'] that are not in 'keys'.")
        ]

    def test_covering_every_key_column_is_an_error(self):
        spec = NullableKeysSpecification(self._project_cfg(nullable_keys=["c", "b", "a"]))

        assert not spec.is_satisfied_by(entity_name="abundance")
        assert [(e.field, e.message) for e in spec.errors] == [
            (
                "nullable_keys",
                "Entity 'abundance': nullable_keys covers every column in 'keys'; at least one key column must always have a value.",
            )
        ]

    def test_fixed_entity_is_an_error(self):
        cfg = {"entities": {"unit": {"type": "fixed", "columns": ["a", "b"], "keys": ["a", "b"], "values": [], "nullable_keys": ["b"]}}}
        spec = NullableKeysSpecification(cfg)

        assert not spec.is_satisfied_by(entity_name="unit")
        assert [(e.field, e.message) for e in spec.errors] == [
            ("nullable_keys", "Entity 'unit': fixed entities cannot declare nullable_keys.")
        ]

    @pytest.mark.parametrize("value", ["b", 5, {"b": 1}, ["b", 1]])
    def test_value_that_is_not_a_string_list_is_an_error(self, value):
        spec = NullableKeysSpecification(self._project_cfg(nullable_keys=value))

        assert not spec.is_satisfied_by(entity_name="abundance")
        assert all(e.field == "nullable_keys" for e in spec.errors)
        assert "must be a list of strings" in spec.errors[0].message

    def test_unresolved_value_directive_is_not_compared_with_keys(self):
        spec = NullableKeysSpecification(self._project_cfg(nullable_keys="@value: entities.template.nullable_keys"))

        assert spec.is_satisfied_by(entity_name="abundance")

    def test_specification_is_registered_for_every_entity(self):
        cfg = self._project_cfg(nullable_keys=["z"])

        spec = EntitySpecification(cfg)
        spec.is_satisfied_by(entity_name="abundance")

        assert any(e.field == "nullable_keys" for e in spec.errors)


class TestTableConfigNullableKeys:
    """Tests for `TableConfig.nullable_keys`."""

    @staticmethod
    def _table(**entity: object):
        cfg = {"x": {"type": "entity", "columns": ["a", "b"], "keys": ["a", "b"], **entity}}
        return TableConfig(entity_name="x", entities_cfg=cfg)

    def test_keeps_declared_order(self):
        assert self._table(nullable_keys=["b", "a"]).nullable_keys == ["b", "a"]

    def test_scalar_string_becomes_a_one_item_list(self):
        assert self._table(nullable_keys="b").nullable_keys == ["b"]

    def test_non_string_items_are_dropped(self):
        assert self._table(nullable_keys=["b", 3, None]).nullable_keys == ["b"]

    def test_absent_field_gives_an_empty_list(self):
        assert self._table().nullable_keys == []

    def test_fixed_entity_gives_an_empty_list(self):
        assert self._table(type="fixed", values=[], nullable_keys=["b"]).nullable_keys == []


class TestCrossJoinForeignKey:
    """A cross join pairs every row with every parent row, so it has no join keys."""

    @staticmethod
    def _project_cfg(**fk_settings) -> dict[str, Any]:
        """Build a project where ``sample`` has one cross join and one link that uses its result."""
        return {
            "entities": {
                "method": {"type": "sql", "public_id": "method_id", "keys": ["method_name"], "columns": ["method_name"]},
                "method_note": {"type": "sql", "public_id": "method_note_id", "keys": ["method_id"], "columns": ["method_id"]},
                "sample": {
                    "type": "sql",
                    "public_id": "sample_id",
                    "keys": ["sample_name"],
                    "columns": ["sample_name"],
                    "foreign_keys": [
                        {"entity": "method", "how": "cross", **fk_settings},
                        {"entity": "method_note", "local_keys": ["method_id"], "remote_keys": ["method_id"]},
                    ],
                },
            }
        }

    @pytest.mark.parametrize("fk_settings", [{}, {"local_keys": [], "remote_keys": []}])
    @pytest.mark.parametrize("specification", [ForeignKeySpecification, ForeignKeyColumnsSpecification])
    def test_cross_join_without_keys_is_valid(self, specification, fk_settings):
        """No keys are required, and later links can use the column that the cross join adds."""
        spec = specification(self._project_cfg(**fk_settings))

        assert spec.is_satisfied_by(entity_name="sample") is True, [issue.message for issue in spec.errors]

    def test_cross_join_with_keys_is_rejected(self):
        """Join keys on a cross join are reported, because the join would ignore them."""
        spec = ForeignKeySpecification(self._project_cfg(local_keys=["sample_name"], remote_keys=["method_name"]))

        assert spec.is_satisfied_by(entity_name="sample") is False
        assert all("'cross' join should not specify" in issue.message for issue in spec.errors)

    def test_cross_join_without_target_entity_is_rejected(self):
        """The target entity is still required."""
        cfg = self._project_cfg()
        del cfg["entities"]["sample"]["foreign_keys"][0]["entity"]

        assert ForeignKeySpecification(cfg).is_satisfied_by(entity_name="sample") is False
