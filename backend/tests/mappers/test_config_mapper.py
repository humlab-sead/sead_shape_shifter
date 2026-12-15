"""Tests for ProjectMapper."""

import pytest
from loguru import logger

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.entity import AppendConfig, Entity, FilterConfig, ForeignKeyConfig, ForeignKeyConstraints, UnnestConfig
from backend.app.models.project import Project, ProjectMetadata

# pylint: disable=no-member


def create_valid_config_dict(entities: dict, options: dict | None = None, metadata: dict | None = None) -> dict:
    """Helper to create a valid config dict with all required sections."""
    return {
        "metadata": metadata
        or {
            "name": "Test Project",
            "description": "Test configuration description",
            "version": "1.0.0",
        },
        "entities": entities,
        "options": options or {},
    }


class TestProjectMapperToApiConfig:
    """Tests for to_api_config method."""

    def test_minimal_config(self):
        """Test converting minimal core config to API config."""
        core_dict = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["id"],
                    "columns": ["name", "value"],
                }
            }
        }

        result: Project = ProjectMapper.to_api_config(core_dict, "test_project")

        assert isinstance(result, Project)
        assert result.metadata is not None
        assert result.metadata.name == "test_project"
        assert result.metadata.entity_count == 1
        assert "sample" in result.entities
        assert result.entities["sample"]["type"] == "entity"
        assert result.entities["sample"]["keys"] == ["id"]
        assert result.entities["sample"]["columns"] == ["name", "value"]

    def test_project_with_options(self):
        """Test converting config with options."""
        core_dict = {
            "entities": {
                "sample": {"type": "entity", "keys": ["id"]},
            },
            "options": {"some_option": "value", "another_option": 123},
        }

        result = ProjectMapper.to_api_config(core_dict, "test_project")

        assert result.options == {"some_option": "value", "another_option": 123}

    def test_empty_entities(self):
        """Test converting config with no entities."""
        core_dict = {"entities": {}}

        result: Project = ProjectMapper.to_api_config(core_dict, "test_project")

        assert isinstance(result, Project)
        assert result.metadata is not None

        assert result.metadata.entity_count == 0
        assert result.entities == {}

    def test_entity_with_all_primitive_fields(self):
        """Test entity with all primitive fields."""
        core_dict = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "source": "raw_sample",
                    "data_source": "postgres",
                    "query": "SELECT * FROM samples",
                    "system_id": "system_id",
                    "public_id": "sample_id",
                    "keys": ["natural_key"],
                    "columns": ["col1", "col2"],
                    "extra_columns": {"computed": "expression"},
                    "values": [["val1", "val2"]],
                    "depends_on": ["entity1"],
                    "drop_duplicates": True,
                    "drop_empty_rows": ["col1"],
                    "check_column_names": False,
                }
            }
        }

        result = ProjectMapper.to_api_config(core_dict, "test_project")
        entity = result.entities["sample"]

        assert entity["type"] == "entity"
        assert entity["source"] == "raw_sample"
        assert entity["data_source"] == "postgres"
        assert entity["query"] == "SELECT * FROM samples"
        assert entity["system_id"] == "system_id"
        assert entity["public_id"] == "sample_id"
        assert entity["keys"] == ["natural_key"]
        assert entity["columns"] == ["col1", "col2"]
        assert entity["extra_columns"] == {"computed": "expression"}
        assert entity["values"] == [["val1", "val2"]]
        assert entity["depends_on"] == ["entity1"]
        assert entity["drop_duplicates"] is True
        assert entity["drop_empty_rows"] == ["col1"]
        assert entity["check_column_names"] is False

    def test_entity_with_foreign_keys(self):
        """Test entity with foreign keys."""
        core_dict = {
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["id"],
                    "foreign_keys": {
                        "site_fk": {"entity": "sites", "key": "site_id"},
                        "method_fk": {"entity": "methods", "key": "method_id"},
                    },
                }
            }
        }

        result = ProjectMapper.to_api_config(core_dict, "test_project")
        entity = result.entities["sample"]

        assert "foreign_keys" in entity
        assert len(entity["foreign_keys"]) == 2
        # Foreign keys should be plain dicts (not ForeignKeyConfig objects)
        assert all(isinstance(fk, dict) for fk in entity["foreign_keys"])
        assert entity["foreign_keys"][0]["entity"] in ["sites", "methods"]
        assert entity["foreign_keys"][1]["entity"] in ["sites", "methods"]


class TestProjectMapperToCoreDict:
    """Tests for to_core_dict method."""

    def test_minimal_config(self):
        """Test converting minimal API config to core dict."""
        api_config = Project(
            metadata=ProjectMetadata(
                name="test_project",
                file_path="/path/to/file.yml",
                entity_count=1,
                created_at=1234567890,
                modified_at=1234567890,
                is_valid=True,
            ),
            entities={
                "sample": {
                    "type": "entity",
                    "keys": ["id"],
                    "columns": ["name", "value"],
                }
            },
            options={},
        )

        result = ProjectMapper.to_core_dict(api_config)

        assert "metadata" in result
        assert result["metadata"]["name"] == "test_project"
        assert "sample" in result["entities"]
        assert result["entities"]["sample"]["type"] == "entity"

    def test_project_with_options(self):
        """Test converting config with options."""
        api_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=0),
            entities={},
            options={"option1": "value1", "option2": 42},
        )

        result = ProjectMapper.to_core_dict(api_config)

        assert result["options"] == {"option1": "value1", "option2": 42}

    def test_project_without_options(self):
        """Test config without options doesn't include options key."""
        api_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=0),
            entities={},
            options={},
        )

        result = ProjectMapper.to_core_dict(api_config)

        # Empty options should not be included
        assert "options" not in result or result["options"] == {}

    def test_entities_as_dicts(self):
        """Test that dict entities are passed through correctly."""
        api_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=1),
            entities={
                "sample": {
                    "type": "entity",
                    "keys": ["id"],
                    "columns": ["name"],
                    "public_id": "sample_id",
                }
            },
            options={},
        )

        result = ProjectMapper.to_core_dict(api_config)

        assert result["entities"]["sample"]["type"] == "entity"
        assert result["entities"]["sample"]["keys"] == ["id"]
        assert result["entities"]["sample"]["columns"] == ["name"]
        assert result["entities"]["sample"]["public_id"] == "sample_id"


class TestDictToApiEntity:
    """Tests for _dict_to_api_entity method."""

    def test_minimal_entity(self):
        """Test minimal entity conversion."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
        }

        result = ProjectMapper._dict_to_api_entity("sample", entity_dict)

        assert result["name"] == "sample"
        assert result["type"] == "entity"
        assert result["keys"] == ["id"]

    def test_default_type(self):
        """Test type is only included if explicitly set."""
        entity_dict = {"keys": ["id"]}

        result = ProjectMapper._dict_to_api_entity("sample", entity_dict)

        # Type should not be added if not in original
        assert "type" not in result
        assert result["name"] == "sample"

    def test_none_fields_excluded(self):
        """Test that None values are preserved (not excluded)."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
            "source": None,
            "columns": ["name"],
        }

        result = ProjectMapper._dict_to_api_entity("sample", entity_dict)

        # None values should now be preserved for fields like source
        assert "source" in result
        assert result["source"] is None
        assert "columns" in result

    def test_foreign_keys_converted_to_list(self):
        """Test foreign keys dict is converted to list of plain dicts."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
            "foreign_keys": {
                "site_fk": {"entity": "sites", "key": "site_id"},
            },
        }

        result = ProjectMapper._dict_to_api_entity("sample", entity_dict)

        assert "foreign_keys" in result
        assert len(result["foreign_keys"]) == 1
        # Foreign keys are now plain dicts (not ForeignKeyConfig objects)
        assert isinstance(result["foreign_keys"][0], dict)
        assert result["foreign_keys"][0]["entity"] == "sites"

    def test_foreign_keys_with_key_field(self):
        """Test foreign key dict uses key field for local and remote keys."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
            "foreign_keys": {"sample_fk": {"entity": "targets", "key": ["target_id"]}},
        }

        result = ProjectMapper._dict_to_api_entity("sample", entity_dict)

        assert "foreign_keys" in result
        foreign_key = result["foreign_keys"][0]
        assert foreign_key["entity"] == "targets"
        assert foreign_key["local_keys"] == ["target_id"]
        assert foreign_key["remote_keys"] == ["target_id"]

    def test_all_fields_preserved(self):
        """Test all supported fields are preserved."""
        entity_dict = {
            "type": "sql",
            "source": "raw_data",
            "data_source": "postgres",
            "query": "SELECT * FROM table",
            "public_id": "id",
            "keys": ["natural_key"],
            "columns": ["col1", "col2"],
            "extra_columns": {"computed": "expr"},
            "values": [["a", "b"]],
            "depends_on": ["entity1"],
            "drop_duplicates": True,
            "drop_empty_rows": False,
            "check_column_names": True,
        }

        result = ProjectMapper._dict_to_api_entity("test", entity_dict)

        for key in entity_dict:
            assert key in result or key == "type"  # type is always included
        assert result["type"] == "sql"


class TestApiEntityToDict:
    """Tests for _api_entity_to_dict method."""

    def test_dict_passthrough(self):
        """Test that dict input is copied (to remove 'name' field)."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
            "columns": ["name"],
        }

        result = ProjectMapper._api_entity_to_dict(entity_dict)

        # Should be a copy (not same object) since we remove 'name'
        assert result is not entity_dict
        assert result == entity_dict  # But values should match

    def test_minimal_entity_dict_output(self):
        """Test minimal entity produces minimal dict."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
        }

        result = ProjectMapper._api_entity_to_dict(entity_dict)

        assert result["type"] == "entity"
        assert result["keys"] == ["id"]

    def test_pydantic_entity_conversion_strips_defaults(self):
        """Test conversion strips API-only name and default flags while dumping nested models."""
        entity = Entity(
            name="sample_entity",
            type="entity",
            keys=["id"],
            columns=["name"],
            foreign_keys=[
                ForeignKeyConfig(
                    entity="sites",
                    local_keys=["site_id"],
                    remote_keys=["site_id"],
                    constraints=ForeignKeyConstraints(require_unique_left=True),
                )
            ],
            filters=[FilterConfig(stage="after_link", type="exists_in", other_entity="sites", column="site_id", other_column="site_id")],
            unnest=UnnestConfig(id_vars=["id"], value_vars=["name"], var_name="field", value_name="value"),
            append=[AppendConfig(type="fixed", values=[["value"]])],
            drop_duplicates=False,
            drop_empty_rows=False,
            check_column_names=True,
        )

        result = ProjectMapper._api_entity_to_dict(entity)

        assert "name" not in result
        assert isinstance(result["foreign_keys"][0], dict)
        assert result["foreign_keys"][0]["constraints"]["require_unique_left"] is True
        assert isinstance(result["filters"][0], dict)
        assert result["filters"][0]["stage"] == "after_link"
        assert isinstance(result["unnest"], dict)
        assert isinstance(result["append"][0], dict)
        assert "drop_duplicates" not in result
        assert "drop_empty_rows" not in result
        assert "check_column_names" not in result

    def test_flags_preserved_when_truthy(self):
        """Test conversion keeps explicit True/False flags for drop and column checks."""
        entity = Entity(
            name="another_entity",
            type="entity",
            keys=["id"],
            drop_duplicates=True,
            drop_empty_rows=["col1"],
            check_column_names=False,
        )

        result = ProjectMapper._api_entity_to_dict(entity)

        assert result["drop_duplicates"] is True
        assert result["drop_empty_rows"] == ["col1"]
        assert result["check_column_names"] is False


class TestRoundTripConversion:
    """Tests for round-trip conversion (API -> Core -> API)."""

    def test_simple_config_round_trip(self):
        """Test simple config survives round-trip."""
        original_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=1),
            entities={
                "sample": {
                    "type": "entity",
                    "keys": ["id"],
                    "columns": ["name", "value"],
                }
            },
            options={"option1": "value1"},
        )
        assert original_config.metadata is not None

        # API -> Core
        core_dict = ProjectMapper.to_core_dict(original_config)

        # Core -> API
        restored_config = ProjectMapper.to_api_config(core_dict, "test")
        assert isinstance(restored_config, Project)
        assert restored_config.metadata is not None

        assert restored_config.metadata.name == original_config.metadata.name
        assert len(restored_config.entities) == len(original_config.entities)
        assert restored_config.entities["sample"]["type"] == original_config.entities["sample"]["type"]
        assert restored_config.entities["sample"]["keys"] == original_config.entities["sample"]["keys"]
        assert restored_config.options == original_config.options

    def test_data_provider_code_and_ingester_defaults_round_trip(self):
        """Project provider identity and stable ingester defaults survive mapping."""
        original_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=0, data_provider_code="SEAD"),
            entities={},
            options={
                "ingesters": {
                    "sead_change_request": {
                        "defaults": {
                            "datatype": "bugs",
                            "deploy_strategy": "copy_csv",
                            "author": "SEAD Lab",
                        }
                    }
                }
            },
        )

        core_dict = ProjectMapper.to_core_dict(original_config)
        restored_config = ProjectMapper.to_api_config(core_dict, "test")

        assert restored_config.metadata is not None
        assert restored_config.metadata.data_provider_code == "SEAD"
        assert restored_config.options == original_config.options


class TestEdgeCases:
    """Tests for edge cases and error conditions."""

    def test_missing_metadata_raises_assertion(self):
        """Test that missing metadata raises AssertionError."""
        api_config = Project(
            metadata=None,
            entities={},
            options={},
        )

        with pytest.raises(AssertionError):
            ProjectMapper.to_core_dict(api_config)

    def test_empty_config(self):
        """Test empty configuration."""
        core_dict = {"entities": {}}

        result = ProjectMapper.to_api_config(core_dict, "empty")
        assert isinstance(result, Project)
        assert result.metadata is not None

        assert result.metadata.entity_count == 0
        assert result.entities == {}

    def test_entity_with_empty_lists(self):
        """Test entity with empty lists."""
        entity_dict = {
            "type": "entity",
            "keys": [],
            "columns": [],
            "depends_on": [],
        }

        result = ProjectMapper._dict_to_api_entity("test", entity_dict)

        # Empty lists should still be included
        assert result["keys"] == []
        assert result["columns"] == []
        assert result["depends_on"] == []

    def test_entity_with_empty_dict(self):
        """Test entity with empty dict for extra_columns."""
        entity_dict = {
            "type": "entity",
            "keys": ["id"],
            "extra_columns": {},
        }

        result = ProjectMapper._dict_to_api_entity("test", entity_dict)

        assert result["extra_columns"] == {}

    def test_fixed_type_entity_with_values(self):
        """Test that fixed type entity with values is handled correctly."""
        entity_dict = {
            "type": "fixed",
            "keys": ["id"],
            "columns": ["name", "value"],
            "values": [
                ["row1", "value1"],
                ["row2", "value2"],
                ["row3", "value3"],
            ],
        }

        result = ProjectMapper._dict_to_api_entity("fixed_entity", entity_dict)

        assert result["type"] == "fixed"
        assert result["values"] == [["row1", "value1"], ["row2", "value2"], ["row3", "value3"]]
        assert len(result["values"]) == 3

    def test_fixed_entity_round_trip_with_values(self):
        """Test round-trip conversion preserves values for fixed entities."""
        original_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=1),
            entities={
                "contact_type": {
                    "type": "fixed",
                    "keys": ["contact_type_id"],
                    "columns": ["contact_type_name", "description"],
                    "values": [
                        ["Archaeologist", "Responsible for archaeological material"],
                        ["Botanist", "Responsible for botanical analysis"],
                    ],
                }
            },
            options={},
        )

        # API -> Core
        core_dict = ProjectMapper.to_core_dict(original_config)
        assert "values" in core_dict["entities"]["contact_type"]
        assert core_dict["entities"]["contact_type"]["values"] == [
            ["Archaeologist", "Responsible for archaeological material"],
            ["Botanist", "Responsible for botanical analysis"],
        ]

        # Core -> API
        restored_config = ProjectMapper.to_api_config(core_dict, "test")
        assert restored_config.entities["contact_type"]["values"] == original_config.entities["contact_type"]["values"]

    def test_fixed_entity_round_trip_preserves_column_types(self):
        """Fixed entity column_types should survive API/Core round-trip unchanged."""
        original_config = Project(
            metadata=ProjectMetadata(name="test", entity_count=1),
            entities={
                "method": {
                    "type": "fixed",
                    "keys": ["label"],
                    "public_id": "method_id",
                    "columns": ["system_id", "method_id", "label", "created_at"],
                    "column_types": {
                        "system_id": "int",
                        "method_id": "int",
                        "label": "string",
                        "created_at": "date",
                    },
                    "values": [[1, 53, "Sampling", "2026-05-19"]],
                }
            },
            options={},
        )

        core_dict = ProjectMapper.to_core_dict(original_config)
        assert core_dict["entities"]["method"]["column_types"] == {
            "system_id": "int",
            "method_id": "int",
            "label": "string",
            "created_at": "date",
        }

        restored_config = ProjectMapper.to_api_config(core_dict, "test")
        assert restored_config.entities["method"]["column_types"] == original_config.entities["method"]["column_types"]

    def test_to_api_config_exposes_fixed_entity_load_warnings(self):
        """Project load should surface successful fixed-entity normalizations as warnings."""
        core_dict = {
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {
                "method": {
                    "type": "fixed",
                    "columns": ["system_id", "method_id", "name"],
                    "values": [[1, "53", "Sampling"]],
                }
            },
            "options": {},
        }

        result = ProjectMapper.to_api_config(core_dict, "test")

        assert result.entities["method"]["values"] == [[1, "53", "Sampling"]]
        assert result.load_warnings == ["Entity 'method', row 1, column 'method_id': normalized '53' to 53 (int)"]

    def test_to_api_config_exposes_load_warnings_for_project_conventions(self):
        """Project load warnings should include successful convention-based normalizations."""
        core_dict = {
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {
                "abundance_source": {
                    "type": "fixed",
                    "columns": ["system_id", "label", "abundance"],
                    "values": [[1, "Oak", "12"]],
                }
            },
            "options": {
                "fixed_entity_types": {
                    "conventions": [{"pattern": "abundance", "type": "int"}],
                }
            },
        }

        result = ProjectMapper.to_api_config(core_dict, "test")

        assert result.load_warnings == ["Entity 'abundance_source', row 1, column 'abundance': normalized '12' to 12 (int)"]

    @pytest.mark.parametrize(
        ("entity_config", "options", "expected_reason"),
        [
            (
                {
                    "type": "fixed",
                    "columns": ["method_id"],
                    "column_types": {"method_id": "unsupported"},
                    "values": [[1]],
                },
                {},
                "unsupported type 'unsupported'",
            ),
            (
                {
                    "type": "fixed",
                    "columns": ["method_id", "name"],
                    "values": [[1]],
                },
                {},
                "expected 2 based on declared columns",
            ),
            (
                {
                    "type": "fixed",
                    "columns": ["method_id"],
                    "values": [["not-an-int"]],
                },
                {},
                "not-an-int",
            ),
            (
                {
                    "type": "fixed",
                    "columns": ["name"],
                    "values": [["Sampling"]],
                },
                {"fixed_entity_types": {"conventions": [{"pattern": "name"}]}},
                "must declare 'type'",
            ),
        ],
    )
    def test_to_api_config_logs_fixed_entity_validation_errors(self, entity_config: dict, options: dict, expected_reason: str):
        """Invalid fixed-entity declarations remain editable and are logged separately from normalization warnings."""
        core_dict = {
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {"method": entity_config},
            "options": options,
        }
        messages: list[str] = []
        sink_id = logger.add(lambda message: messages.append(str(message)), level="ERROR")
        try:
            result = ProjectMapper.to_api_config(core_dict, "test")
        finally:
            logger.remove(sink_id)

        assert result.load_warnings == []
        assert len(result.load_errors) == 1
        assert result.load_errors[0].severity == "error"
        assert result.load_errors[0].entity == "method"
        assert result.load_errors[0].message
        assert result.load_errors[0].suggestion
        assert len(messages) == 1
        assert "Fixed-entity validation error on load" in messages[0]
        assert "project='test'" in messages[0]
        assert "entity='method'" in messages[0]
        assert expected_reason in messages[0]
