"""Tests for validation service."""

from unittest.mock import AsyncMock, Mock, patch

import psycopg
import pytest

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.project import Project, ProjectMetadata
from backend.app.models.validation import (
    DataValidationMode,
    DataValidationStatus,
    EntityDataValidationResult,
    EntityDataValidationStatus,
    ValidationCategory,
    ValidationError,
    ValidationPriority,
    ValidationResult,
)
from backend.app.services import validation_service as validation_service_module
from backend.app.services.ingester_runtime import SeadChangeRequestTargetCollisionChecker
from backend.app.services.validation_service import ValidationService, get_validation_service
from src.model import ShapeShiftProject
from src.validators.data_validators import DataValidationIssue

# pylint: disable=redefined-outer-name, unused-argument

FIXED_PROVIDER_ENTITY = {
    "type": "fixed",
    "public_id": "data_provider_id",
    "keys": ["data_provider_code"],
    "columns": ["data_provider_id", "data_provider_code"],
    "values": [[51, "test-provider"]],
}
"""Fixed data provider row required of every project bound to a provider-schema pair."""


def valid_project_configuration() -> dict:
    """Build a minimal project configuration that passes structural validation."""
    return {
        "metadata": {
            "type": "shapeshifter-project",
            "name": "test",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
        },
        "entities": {
            "data_provider": FIXED_PROVIDER_ENTITY,
            "site": {"type": "entity", "keys": ["site_id"], "columns": ["site_id", "name"]},
        },
    }


@pytest.fixture
def validation_service():
    """Create ValidationService instance."""
    return ValidationService()


@pytest.fixture
def reset_validation_singleton():
    """Reset validation service singleton between tests."""
    original = validation_service_module._validation_service
    validation_service_module._validation_service = None
    yield
    validation_service_module._validation_service = original


class TestValidationServiceBasic:
    """Tests for basic validation functionality."""

    def test_validate_empty_configuration(self, validation_service: ValidationService):
        """Test validating empty configuration."""
        config = {}
        result: validation_service_module.ValidationResult = validation_service.validate_project(config)

        assert result.is_valid is False
        assert result.error_count > 0
        assert any("metadata" in e.message.lower() or "entities" in e.message.lower() for e in result.errors)

    def test_validate_valid_configuration(self, validation_service):
        """Test validating valid configuration."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "data_provider": FIXED_PROVIDER_ENTITY,
                "sample": {"type": "entity", "keys": ["sample_id"], "columns": ["sample_id", "name", "value"]},
            },
        }
        result = validation_service.validate_project(config)

        assert result.is_valid is True
        assert result.error_count == 0

    def test_validate_project_with_foreign_key(self, validation_service):
        """Test validating configuration with foreign keys."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "data_provider": FIXED_PROVIDER_ENTITY,
                "site": {"type": "entity", "keys": ["site_id"], "columns": ["site_id", "name"]},
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": ["sample_id", "name", "site_id"],
                    "foreign_keys": [
                        {
                            "entity": "site",
                            "local_keys": ["site_id"],
                            "remote_keys": ["site_id"],
                            "how": "left",
                        }
                    ],
                },
            },
        }
        result = validation_service.validate_project(config)

        assert result.is_valid is True
        assert result.error_count == 0

    def test_reports_sidecar_expectation_declaration_errors_with_file_field_paths(self, validation_service, tmp_path):
        """Explicit validation reports the same sidecar field path as a full-run check."""
        sidecar = tmp_path / "shapeshifter.expectations.yml"
        sidecar.write_text(
            "expectations:\n  - name: bad\n    entity: missing\n    metric: row_count\n    equals: 1\n",
            encoding="utf-8",
        )

        result = validation_service.validate_project(valid_project_configuration(), source_path=str(tmp_path / "shapeshifter.yml"))

        assert result.is_valid is False
        issue = next(error for error in result.errors if error.code == "OUTPUT_EXPECTATION_INVALID")
        assert issue.field == "shapeshifter.expectations.yml: expectations[0].entity"

    def test_reports_malformed_sidecar_expectation_with_file_field(self, validation_service, tmp_path):
        """A broken sidecar is reported as a declaration error naming the file."""
        (tmp_path / "shapeshifter.expectations.yml").write_text("expectations: [unclosed\n", encoding="utf-8")

        result = validation_service.validate_project(valid_project_configuration(), source_path=str(tmp_path / "shapeshifter.yml"))

        assert result.is_valid is False
        issue = next(error for error in result.errors if error.code == "OUTPUT_EXPECTATION_INVALID")
        assert issue.field == "shapeshifter.expectations.yml"
        assert "shapeshifter.expectations.yml" in issue.message

    def test_reports_retired_expectation_options_key_with_replacement_file(self, validation_service):
        """The retired options key fails validation and names the sidecar replacement."""
        config = valid_project_configuration()
        config["options"] = {"output_expectations": []}

        result = validation_service.validate_project(config)

        assert result.is_valid is False
        issue = next(error for error in result.errors if error.code == "OUTPUT_EXPECTATION_INVALID")
        assert issue.field == "options.output_expectations"
        assert "shapeshifter.expectations.yml" in issue.message

    def test_sidecar_expectation_validation_without_source_path_does_not_probe_working_directory(
        self, validation_service, tmp_path, monkeypatch
    ):
        """A missing source path must not read a sidecar from the working directory."""
        (tmp_path / "shapeshifter.expectations.yml").write_text("expectations: [unclosed\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        result = validation_service.validate_project(valid_project_configuration())

        assert result.is_valid is True

    def test_expectation_validation_reports_sidecar_errors_without_evaluating_output(self, validation_service, tmp_path, monkeypatch):
        """Explicit project validation never measures output tables."""
        (tmp_path / "shapeshifter.expectations.yml").write_text(
            "expectations:\n  - name: site-count\n    entity: site\n    metric: row_count\n    equals: 1\n",
            encoding="utf-8",
        )

        def fail_evaluation(*_args, **_kwargs):
            raise AssertionError("Validation must not evaluate output expectations")

        monkeypatch.setattr("src.output_expectations.evaluate_output_expectations", fail_evaluation)
        monkeypatch.setattr("src.workflow.evaluate_output_expectations", fail_evaluation)

        result = validation_service.validate_project(valid_project_configuration(), source_path=str(tmp_path / "shapeshifter.yml"))

        assert result.is_valid is True


class TestValidationServiceErrors:
    """Tests for error detection."""

    def test_missing_entity_reference(self, validation_service):
        """Test detecting missing entity reference in foreign key."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": [],
                    "foreign_keys": [
                        {
                            "entity": "nonexistent",
                            "local_keys": ["site_id"],
                            "remote_keys": ["site_id"],
                            "how": "left",
                        }
                    ],
                }
            },
        }
        result = validation_service.validate_project(config)

        assert result.is_valid is False
        assert result.error_count > 0
        # Check that error was parsed correctly
        errors_for_sample = result.get_errors_for_entity("sample")
        assert len(errors_for_sample) > 0
        assert any("nonexistent" in e.message for e in errors_for_sample)

    def test_circular_dependency(self, validation_service):
        """Test detecting circular dependencies."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "entity_a": {"type": "entity", "columns": [], "keys": ["id"], "depends_on": ["entity_b"]},
                "entity_b": {"type": "entity", "columns": [], "keys": ["id"], "depends_on": ["entity_a"]},
            },
        }
        result = validation_service.validate_project(config)

        assert result.is_valid is False
        assert result.error_count > 0
        assert any("circular" in e.message.lower() for e in result.errors)

    def test_missing_required_fields(self, validation_service):
        """Test detecting missing required fields."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "sample": {
                    "type": "entity"
                    # Missing 'keys' field
                }
            },
        }
        result = validation_service.validate_project(config)

        assert result.is_valid is False
        assert result.error_count > 0

    def test_invalid_foreign_key_mismatched_keys(self, validation_service):
        """Test detecting foreign key with mismatched number of keys."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "site": {"type": "entity", "keys": ["site_id"], "columns": ["name"]},
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": ["name", "site_id"],
                    "foreign_keys": [
                        {
                            "entity": "site",
                            "local_keys": ["site_id", "extra_key"],  # Mismatched count
                            "remote_keys": ["site_id"],
                            "how": "left",
                        }
                    ],
                },
            },
        }
        result = validation_service.validate_project(config)

        assert result.is_valid is False
        assert result.error_count > 0
        assert any("does not match" in e.message.lower() for e in result.errors)

    def test_invalid_filter_stage_is_reported(self, validation_service):
        """Stage-aware filter validation should surface invalid stage values."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": ["value"],
                    "filters": [{"type": "query", "stage": "postprocess", "query": "value > 0"}],
                }
            },
        }

        result = validation_service.validate_project(config)

        assert result.is_valid is False
        assert any("invalid filter stage" in e.message.lower() for e in result.errors)


class TestValidationServiceEntity:
    """Tests for entity-specific validation."""

    def test_validate_single_entity(self, validation_service):
        """Test validating single entity."""
        entity_data = {"type": "entity", "keys": ["sample_id"], "columns": ["sample_id", "name", "value"]}
        project = Project(
            metadata=ProjectMetadata(
                type="shapeshifter-project",
                name="test",
                entity_count=1,
                data_provider_code="test-provider",
                provider_schema="schema-one",
            ),
            entities={"sample": entity_data},
            options={},
        )

        result = validation_service.validate_entity(project, "sample")

        assert result.is_valid is True
        assert result.error_count == 0

    def test_include_that_cannot_be_read_gives_the_reason(self, validation_service: ValidationService):
        """Nothing was checked, and the Validate tab must not show the result as a data validation run."""
        result = validation_service.validate_project({"entities": {"site": {"type": "fixed", "values": "@include: no_such_file.yml"}}})

        assert "no_such_file.yml" in (result.status_reason or "")
        assert (result.status, result.validation_mode) == (None, None)

    def test_validate_entity_with_errors(self, validation_service: ValidationService):
        """Test validating entity with errors."""
        entity_data = {
            "type": "entity"
            # Missing required 'keys' field
        }
        project: Project = Project(
            metadata=ProjectMetadata(
                type="shapeshifter-project",
                name="test",
                entity_count=1,
                data_provider_code="test-provider",
                provider_schema="schema-one",
            ),
            entities={"sample": entity_data},
            options={},
        )

        result = validation_service.validate_entity(project, "sample")

        assert result.is_valid is False
        assert result.error_count > 0

    def test_validate_entity_filters_errors(self, validation_service):
        """Test that entity validation only returns errors for that entity."""
        project_cfg = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "natural_region": {"type": "entity", "keys": ["region_id"], "columns": ["name"]},
                "site": {
                    "type": "entity",
                    "keys": ["site_id"],
                    "columns": ["name", "location"],
                },
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "foreign_keys": [
                        {
                            "entity": "nonexistent",
                            "local_keys": ["site_id"],
                            "remote_keys": ["site_id"],
                            "how": "left",
                        }
                    ],
                },
            },
            "options": {"verbose": True},
        }
        project: Project = ProjectMapper.to_api_config(project_cfg, "test")

        result = validation_service.validate_entity(project, "sample")

        # Should only contain errors related to 'sample' entity
        assert result.is_valid is False
        for error in result.errors:
            assert error.entity is None or error.entity == "sample"


class TestValidationServiceErrorParsing:
    """Tests for error message parsing."""

    def test_parse_entity_from_error(self, validation_service):
        """Test parsing entity name from error message."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "foreign_keys": [{"entity": "missing", "local_keys": ["x"], "remote_keys": ["y"]}],
                }
            },
        }

        result = validation_service.validate_project(config)

        # Check that entity was extracted correctly
        assert any(e.entity == "sample" for e in result.errors)

    def test_error_codes_assigned(self, validation_service):
        """Test that error codes are assigned."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "foreign_keys": [{"entity": "missing", "local_keys": ["x"], "remote_keys": ["y"]}],
                }
            },
        }

        result = validation_service.validate_project(config)

        # All errors should have codes
        assert all(e.code is not None for e in result.errors)

    def test_extra_columns_errors_include_entity_field_and_expression_context(self, validation_service):
        """Derived-value validation messages should include entity, field, and expression context."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": ["sample_name"],
                    "extra_columns": {
                        "sample_label": "=unknown_func(sample_name)",
                    },
                }
            },
        }

        result = validation_service.validate_project(config)

        matching_errors = [error for error in result.errors if error.field == "extra_columns.sample_label"]
        assert len(matching_errors) == 1
        assert "Entity 'sample', field 'extra_columns.sample_label':" in matching_errors[0].message
        assert "=unknown_func(sample_name)" in matching_errors[0].message

    def test_merged_entity_branch_errors_include_branch_metadata(self, validation_service):
        """Merged entity branch-scoped validation should expose branch metadata for UI grouping."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "source": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": ["sample_id"],
                    "public_id": "source_id",
                },
                "analysis_entity": {
                    "type": "merged",
                    "public_id": "analysis_entity_id",
                    "branches": [
                        {"name": "abundance", "source": "missing_entity", "keys": ["sample_id"]},
                    ],
                },
            },
        }

        result = validation_service.validate_project(config)

        matching_errors = [error for error in result.errors if error.entity == "analysis_entity" and error.branch_name == "abundance"]
        assert len(matching_errors) == 1
        assert matching_errors[0].branch_source == "missing_entity"
        assert "missing_entity" in matching_errors[0].message


class TestValidationServiceIntegration:
    """Integration tests with complex configurations."""

    def test_complex_valid_configuration(self, validation_service):
        """Test complex but valid configuration."""
        config = {
            "metadata": {
                "type": "shapeshifter-project",
                "name": "test",
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
            },
            "entities": {
                "data_provider": FIXED_PROVIDER_ENTITY,
                "natural_region": {
                    "type": "entity",
                    "keys": ["region_id"],
                    "columns": ["region_id", "name"],
                },
                "site": {
                    "type": "entity",
                    "keys": ["site_id"],
                    "columns": ["site_id", "name", "location"],
                },
                "sample": {
                    "type": "entity",
                    "keys": ["sample_id"],
                    "columns": ["sample_id", "name", "site_id"],
                    "foreign_keys": [
                        {
                            "entity": "site",
                            "local_keys": ["site_id"],
                            "remote_keys": ["site_id"],
                            "how": "left",
                        }
                    ],
                },
            },
            "options": {"verbose": True},
        }

        result = validation_service.validate_project(config)

        assert result.is_valid is True
        assert result.error_count == 0


class TestDataValidation:
    """Tests for data-aware validation that depends on preview and data validators."""

    @pytest.mark.asyncio
    async def test_structural_errors_skip_data_validation_before_core_mapping(self):
        """Structural errors are returned without mapping, fetching, or normalizing project data."""
        project = Project(entities={"broken": {"type": "entity"}})
        project_service = Mock()
        project_service.load_project.return_value = project
        orchestrator_factory = Mock()
        service = ValidationService(data_orchestrator_factory=orchestrator_factory)

        with (
            patch("backend.app.services.validation_service.get_project_service", return_value=project_service),
            patch("backend.app.services.validation_service.ProjectMapper.to_core") as mapper,
        ):
            result = await service.validate_project_data("broken-project")

        assert result.status == DataValidationStatus.SKIPPED
        assert result.validation_mode is not None
        assert result.errors
        assert result.errors[0].category == ValidationCategory.STRUCTURAL
        assert result.entity_statuses["broken"].status == EntityDataValidationStatus.SKIPPED
        mapper.assert_not_called()
        orchestrator_factory.assert_not_called()

    @pytest.mark.asyncio
    async def test_validate_project_data_groups_by_severity(self, reset_validation_singleton):
        """Test data validation groups issues by severity using dependency injection."""
        captured: dict[str, object] = {}

        class DummyDataValidationOrchestrator:
            status = DataValidationStatus.COMPLETED
            status_reason = None
            entity_statuses = {
                "entity1": EntityDataValidationResult(status=EntityDataValidationStatus.COMPLETED),
            }

            async def validate_all_entities(
                self,
                core_project,
                project_name: str,
                entity_names: list[str] | None = None,
                validators=None,
            ):

                captured["args"] = (core_project, project_name, entity_names)
                captured["validators"] = validators
                # Return domain ValidationIssues (not API models)
                return [
                    DataValidationIssue(
                        severity="error", entity="a", field=None, message="err", code="E1", category="data", priority="high"
                    ),
                    DataValidationIssue(
                        severity="warning", entity="b", field=None, message="warn", code="W1", category="data", priority="medium"
                    ),
                    DataValidationIssue(
                        severity="info", entity="c", field=None, message="info", code="I1", category="data", priority="low"
                    ),
                ]

        # Create factory that returns our mock orchestrator
        def mock_orchestrator_factory():
            orchestrator = DummyDataValidationOrchestrator()
            captured["orchestrator"] = orchestrator
            return orchestrator

        # Mock project loading and resolution
        mock_api_project = Mock(spec=Project)
        mock_api_project.model_dump.return_value = {}
        mock_api_project.filename = None
        mock_api_project.entities = {}
        mock_api_project.load_warnings = ["Entity 'method' was normalized while loading"]
        mock_api_project.load_errors = []
        mock_core_project = Mock()
        mock_core_project.cfg = {"entities": {}}

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with (
                patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=mock_core_project),
                patch.object(
                    validation_service_module.ValidationService,
                    "validate_project",
                    return_value=ValidationResult(
                        is_valid=True,
                        warnings=[ValidationError(severity="warning", message="Structural warning")],
                    ),
                ),
            ):
                # Inject the factory via constructor
                service = ValidationService(data_orchestrator_factory=mock_orchestrator_factory)  # type: ignore
                result = await service.validate_project_data("cfg-name", ["entity1"])

        assert result.is_valid is False
        assert result.error_count == 1
        assert result.warning_count == 3
        assert result.warnings[0].code == "FIXED_ENTITY_VALUE_NORMALIZED"
        assert result.warnings[0].suggestion == "The project file is updated the next time you open and save the named entity."
        assert len(result.info) == 1
        assert result.status == DataValidationStatus.COMPLETED
        assert result.entity_statuses["entity1"].status == EntityDataValidationStatus.COMPLETED
        # Verify captured arguments (core_project is Mock object, project_name, entity_names)
        assert captured["args"][1] == "cfg-name"  # project_name # type: ignore
        assert captured["args"][2] == ["entity1"]  # entity_names # type: ignore
        assert captured["validators"] is None
        assert isinstance(captured["orchestrator"], DummyDataValidationOrchestrator)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("options", "expected_limit"), [({}, 1000), ({"sample_size": 25}, 25)])
    async def test_sample_mode_reads_the_requested_number_of_rows(self, options, expected_limit):
        """The sample size sets how many rows are read for each entity."""
        cfg = {
            "metadata": {"name": "p", "type": "shapeshifter-project"},
            "entities": {"site": {"type": "sql", "public_id": "site_id", "keys": ["name"], "columns": ["name"]}},
        }
        project_service = Mock()
        project_service.load_project.return_value = Project(
            metadata=ProjectMetadata(name="p", type="shapeshifter-project", entity_count=1), entities=cfg["entities"]
        )
        shapeshift_service = Mock()
        shapeshift_service.preview_entity = AsyncMock(return_value=Mock(rows=[{"name": "A"}], validation_issues=[]))

        with (
            patch("backend.app.services.validation_service.get_project_service", return_value=project_service),
            patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=ShapeShiftProject(cfg=cfg)),
            patch.object(ValidationService, "validate_project", return_value=ValidationResult(is_valid=True)),
            patch("backend.app.services.shapeshift_service.get_shapeshift_service", return_value=shapeshift_service),
        ):
            await ValidationService().validate_project_data("p", validation_mode=DataValidationMode.SAMPLE, **options)

        shapeshift_service.preview_entity.assert_awaited_once_with(project_name="p", entity_name="site", limit=expected_limit)

    @staticmethod
    async def _run_with_orchestrator_outcome(status, status_reason, entity_statuses):
        """Runs data validation with an orchestrator that returns no issues and the given outcome."""

        class Orchestrator:
            def __init__(self) -> None:
                self.status, self.status_reason, self.entity_statuses = status, status_reason, entity_statuses

            async def validate_all_entities(self, core_project, project_name, entity_names=None, validators=None):
                return []

        project_service = Mock()
        project_service.load_project.return_value = Project(
            metadata=ProjectMetadata(name="p", type="shapeshifter-project", entity_count=1),
            entities={"feature_type": {"type": "fixed", "public_id": "feature_type_id", "columns": ["a"], "values": [["x"]]}},
        )
        service = ValidationService(data_orchestrator_factory=Orchestrator)  # type: ignore[arg-type]
        with (
            patch("backend.app.services.validation_service.get_project_service", return_value=project_service),
            patch("backend.app.services.validation_service.ProjectMapper.to_core"),
            patch.object(ValidationService, "validate_project", return_value=ValidationResult(is_valid=True)),
        ):
            return await service.validate_project_data("p")

    @pytest.mark.asyncio
    async def test_failed_entity_is_reported_as_an_error(self):
        result = await self._run_with_orchestrator_outcome(
            DataValidationStatus.FAILED,
            "19 invalid typed value(s)",
            {
                "feature_type": EntityDataValidationResult(status=EntityDataValidationStatus.FAILED, reason="19 invalid typed value(s)"),
                "feature": EntityDataValidationResult(status=EntityDataValidationStatus.SKIPPED, reason="Skipped"),
            },
        )

        assert not result.is_valid
        assert result.error_count == 1
        error = result.errors[0]
        assert (error.severity, error.entity, error.code) == ("error", "feature_type", "DATA_VALIDATION_NOT_RUN")
        assert error.category == ValidationCategory.DATA
        assert "19 invalid typed value(s)" in error.message

    @pytest.mark.asyncio
    async def test_incomplete_run_without_a_failed_entity_is_reported_as_an_error(self):
        result = await self._run_with_orchestrator_outcome(DataValidationStatus.FAILED, "Normalization stopped", {})

        assert result.error_count == 1
        assert result.errors[0].entity is None
        assert "Normalization stopped" in result.errors[0].message

    @pytest.mark.asyncio
    async def test_completed_run_without_issues_has_no_errors(self):
        result = await self._run_with_orchestrator_outcome(
            DataValidationStatus.COMPLETED,
            None,
            {"feature_type": EntityDataValidationResult(status=EntityDataValidationStatus.COMPLETED)},
        )

        assert result.is_valid
        assert result.error_count == 0

    def test_get_validation_service_singleton(self, reset_validation_singleton):
        """Test get_validation_service returns a singleton instance."""
        first = get_validation_service()
        second = get_validation_service()

        assert isinstance(first, ValidationService)
        assert first is second


class TestValidateTargetModel:
    """Tests for validate_target_model error-handling path."""

    def test_projects_without_target_model_return_empty_valid_result(self, validation_service: ValidationService):
        """Projects without a target model should skip conformance cleanly."""
        mock_api_project = Mock(spec=Project)
        mock_core_project = Mock()
        mock_core_project.metadata.target_model = None

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=mock_core_project):
                result = validation_service.validate_target_model("test-project")

        assert result.is_valid is True
        assert result.errors == []
        assert "no target model" in (result.status_reason or "")

    def test_direct_fk_declaration_without_target_model_returns_specific_error(self, validation_service: ValidationService):
        mock_api_project = Mock(spec=Project)
        mock_api_project.entities = {"location": {"foreign_key_value_sources": {"location_type": "public_id"}}}
        mock_core_project = Mock()
        mock_core_project.metadata.target_model = None

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=mock_core_project):
                result = validation_service.validate_target_model("test-project")

        assert result.is_valid is False
        assert [(issue.code, issue.entity, issue.field) for issue in result.errors] == [
            ("DIRECT_FK_TARGET_MODEL_UNAVAILABLE", "location", "metadata.target_model")
        ]
        assert "not compared" in (result.status_reason or "")

    def test_direct_fk_declaration_with_missing_target_model_file_returns_specific_error(self, validation_service: ValidationService):
        mock_api_project = Mock(spec=Project)
        mock_api_project.entities = {"location": {"foreign_key_value_sources": {"location_type": "public_id"}}}

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch(
                "backend.app.services.validation_service.ProjectMapper.to_core",
                side_effect=FileNotFoundError("missing_target_model.yml"),
            ):
                result = validation_service.validate_target_model("test-project")

        assert result.is_valid is False
        assert result.errors[0].code == "DIRECT_FK_TARGET_MODEL_UNAVAILABLE"
        assert result.errors[0].entity == "location"
        assert "not compared" in (result.status_reason or "")

    def test_target_model_null_is_treated_as_missing(self, validation_service: ValidationService):
        """A resolved null target_model should behave the same as an absent target model."""
        mock_api_project = Mock(spec=Project)
        mock_core_project = Mock()
        mock_core_project.metadata.target_model = None

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=mock_core_project):
                result = validation_service.validate_target_model("test-project")

        assert result.is_valid is True
        assert result.errors == []
        assert "no target model" in (result.status_reason or "")

    def test_missing_target_model_file_returns_a_validation_error(self, validation_service: ValidationService):
        """A missing configured reference must not produce an empty successful conformance result."""
        mock_api_project = Mock(spec=Project)

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch(
                "backend.app.services.validation_service.ProjectMapper.to_core",
                side_effect=FileNotFoundError("No such file or directory: 'missing_target_model.yml'"),
            ):
                result = validation_service.validate_target_model("test-project")

        assert result.is_valid is False
        assert result.errors[0].code == "TARGET_MODEL_LOAD_FAILED"
        assert result.errors[0].suggestion
        assert "not compared" in (result.status_reason or "")
        # The Validate tab shows a result with a status or a mode as a data validation run.
        assert (result.status, result.validation_mode) == (None, None)

    def test_project_that_cannot_be_prepared_gives_the_reason(self, validation_service: ValidationService):
        """An error that stops the preparation is the reason that nothing was compared."""
        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_get_service.return_value.load_project.return_value = Mock(spec=Project)

            with patch("backend.app.services.validation_service.ProjectMapper.to_core", side_effect=ValueError("Refused directive")):
                result = validation_service.validate_target_model("test-project")

        assert [issue.code for issue in result.errors] == ["PROJECT_PREPARATION_FAILED"]
        assert "Refused directive" in (result.status_reason or "")

    @pytest.mark.parametrize("include_static_error", [False, True])
    def test_conditional_foreign_key_adds_no_findings(self, validation_service: ValidationService, include_static_error: bool):
        target_model_data = {
            "model": {"name": "Test Model", "version": "1.0.0"},
            "entities": {
                "location": {
                    "public_id": "location_id",
                    "foreign_keys": [{"entity": "location_type", "required_when": {"has_new_rows": "location"}}],
                },
                "location_type": {"public_id": "location_type_id"},
            },
        }
        if include_static_error:
            target_model_data["entities"]["site"] = {"required": True, "public_id": "site_id"}

        mock_api_project = Mock(spec=Project)
        mock_core_project = ShapeShiftProject(
            cfg={
                "metadata": {
                    "name": "test-project",
                    "type": "shapeshifter-project",
                    "target_model": target_model_data,
                },
                "entities": {
                    "location": {
                        "system_id": "system_id",
                        "data": {"type": "fixed", "values": []},
                        "public_id": "location_id",
                        "columns": ["location_name"],
                    }
                },
            },
            filename="test.yml",
        )

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=mock_core_project):
                result = validation_service.validate_target_model("test-project")

        assert result.is_valid is (not include_static_error)
        assert [issue.code for issue in result.errors] == (["MISSING_REQUIRED_ENTITY"] if include_static_error else [])
        assert result.warnings == []
        assert result.info == []
        assert result.status_reason is None

    def test_project_in_memory_is_compared_instead_of_the_saved_one(self, validation_service: ValidationService):
        """An error that exists only in the given project is found, and the saved project is not loaded."""
        target_model = {
            "model": {"name": "Test Model", "version": "1.0.0"},
            "entities": {"site": {"required": True, "public_id": "site_id"}},
        }

        def make_project(public_id: str) -> Project:
            site = {"name": "site", "type": "fixed", "public_id": public_id, "keys": ["label"], "columns": ["label"], "values": [["A"]]}
            metadata = ProjectMetadata(name="test-project", entity_count=1, target_model=target_model)
            return Project(entities={"site": site}, options={}, metadata=metadata)

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            load_project = mock_get_service.return_value.load_project
            load_project.return_value = make_project("site_id")

            saved = validation_service.validate_target_model("test-project")
            load_project.reset_mock()
            changed = validation_service.validate_target_model("test-project", project=make_project("place_id"))

        assert saved.errors == []
        assert [(issue.entity, issue.severity) for issue in changed.errors] == [("site", "error")]
        load_project.assert_not_called()

    def test_target_model_validation_groups_warnings_by_severity(self, validation_service: ValidationService):
        """Target-model validation should keep conformance warnings out of the error bucket."""
        mock_api_project = Mock(spec=Project)
        mock_core_project = Mock()
        mock_core_project.metadata.target_model = {"model": {"name": "Test Model", "version": "1.0.0"}, "entities": {}}

        with patch("backend.app.services.validation_service.get_project_service") as mock_get_service:
            mock_project_service = Mock()
            mock_project_service.load_project.return_value = mock_api_project
            mock_get_service.return_value = mock_project_service

            with patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=mock_core_project):
                with patch("backend.app.validators.target_model_validator.TargetModelValidator") as mock_validator_cls:
                    mock_validator = Mock()
                    mock_validator.validate.return_value = [
                        validation_service_module.ValidationError(
                            severity="warning",
                            entity="analysis_entity",
                            field=None,
                            message="Warning",
                            code="ORPHAN_FACT_ENTITY",
                            category=ValidationCategory.CONFORMANCE,
                            priority=ValidationPriority.HIGH,
                            auto_fixable=False,
                        )
                    ]
                    mock_validator_cls.return_value = mock_validator

                    result = validation_service.validate_target_model("test-project")

        assert result.is_valid is True
        assert result.errors == []
        assert [warning.code for warning in result.warnings] == ["ORPHAN_FACT_ENTITY"]


class RecordingRowChecker:
    """Target-database stand-in that records lookups and answers with a fixed result or error."""

    def __init__(self, exists: bool = True, error: Exception | None = None) -> None:
        self.exists = exists
        self.error = error
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        self.calls.append((table_name, dict(filters)))
        if self.error is not None:
            raise self.error
        return self.exists


class TestProviderRowTargetCheck:
    """Data validation checks the fixed data provider row against SEAD's tbl_data_providers."""

    PROVIDER_ENTITY = {
        "type": "fixed",
        "public_id": "data_provider_id",
        "keys": ["data_provider_code"],
        "columns": ["data_provider_code", "data_provider_name"],
        "values": [[1, 4, "swedigarch", "Swedigarch"]],
    }

    @staticmethod
    async def _validate(checker_factory, entity_names: list[str] | None = None, provider_code: str | None = "swedigarch"):
        """Runs data validation on a bound project whose orchestrator finds no issues."""

        class Orchestrator:
            status = DataValidationStatus.COMPLETED
            status_reason = None
            entity_statuses: dict = {}

            async def validate_all_entities(self, core_project, project_name, entity_names=None, validators=None):
                return []

        entities = {"data_provider": dict(TestProviderRowTargetCheck.PROVIDER_ENTITY)}
        api_project = Project(
            metadata=ProjectMetadata(
                name="p",
                type="shapeshifter-project",
                entity_count=1,
                data_provider_code=provider_code,
                provider_schema="radiocarbon/strucke-pilot" if provider_code else None,
            ),
            entities=entities,
        )
        core_project = ShapeShiftProject(cfg={"metadata": {"name": "p", "type": "shapeshifter-project"}, "entities": entities})
        project_service = Mock()
        project_service.load_project.return_value = api_project
        service = ValidationService(
            data_orchestrator_factory=Orchestrator,  # type: ignore[arg-type]
            target_row_checker_factory=checker_factory,
        )
        with (
            patch("backend.app.services.validation_service.get_project_service", return_value=project_service),
            patch("backend.app.services.validation_service.ProjectMapper.to_core", return_value=core_project),
            patch.object(ValidationService, "validate_project", return_value=ValidationResult(is_valid=True)),
        ):
            return await service.validate_project_data("p", entity_names)

    @pytest.mark.asyncio
    async def test_matching_target_row_adds_no_issues(self):
        checker = RecordingRowChecker(exists=True)

        result = await self._validate(lambda: checker)

        assert result.is_valid
        assert result.errors == [] and result.warnings == [] and result.info == []
        assert checker.calls == [("tbl_data_providers", {"data_provider_id": 4, "data_provider_code": "swedigarch"})]

    @pytest.mark.asyncio
    async def test_missing_target_row_is_an_error_on_the_provider_row(self):
        result = await self._validate(lambda: RecordingRowChecker(exists=False))

        assert not result.is_valid
        assert result.error_count == 1
        error = result.errors[0]
        assert (error.code, error.entity, error.field) == (
            "PROJECT_DATA_PROVIDER_NOT_IN_TARGET",
            "data_provider",
            "entities.data_provider.values",
        )
        assert error.category == ValidationCategory.DATA
        assert error.message == "No SEAD data provider row has data_provider_id 4 and data_provider_code 'swedigarch'."
        assert error.suggestion is not None and "tbl_data_providers" in error.suggestion

    @pytest.mark.asyncio
    async def test_no_configured_target_database_adds_info_and_stays_valid(self):
        result = await self._validate(lambda: None)

        assert result.is_valid
        assert [(item.severity, item.code) for item in result.info] == [("info", "PROJECT_DATA_PROVIDER_NOT_CHECKED")]

    @pytest.mark.asyncio
    async def test_unreachable_target_database_adds_warning_without_error_text(self):
        checker = RecordingRowChecker(error=psycopg.OperationalError("connection to server at secret-host failed"))

        result = await self._validate(lambda: checker)

        assert result.is_valid
        assert [warning.code for warning in result.warnings] == ["PROJECT_DATA_PROVIDER_NOT_CHECKED"]
        assert "secret-host" not in result.warnings[0].message

    @pytest.mark.asyncio
    async def test_entity_selection_without_data_provider_skips_the_lookup(self):
        checker_factory = Mock()

        result = await self._validate(checker_factory, entity_names=["sample"])

        assert result.is_valid
        checker_factory.assert_not_called()

    @pytest.mark.asyncio
    async def test_entity_selection_with_data_provider_runs_the_lookup(self):
        checker = RecordingRowChecker(exists=False)

        result = await self._validate(lambda: checker, entity_names=["data_provider"])

        assert [error.code for error in result.errors] == ["PROJECT_DATA_PROVIDER_NOT_IN_TARGET"]

    @pytest.mark.asyncio
    async def test_unbound_project_skips_the_lookup(self):
        checker_factory = Mock()

        result = await self._validate(checker_factory, provider_code=None)

        assert result.is_valid
        checker_factory.assert_not_called()

    @pytest.mark.asyncio
    async def test_provider_row_rejected_by_structural_rules_skips_the_lookup(self):
        """A row whose code differs from the metadata is a structural error; there is nothing valid to look up."""
        checker_factory = Mock()

        result = await self._validate(checker_factory, provider_code="strucke")

        assert result.errors == []
        checker_factory.assert_not_called()


class TestDefaultTargetRowChecker:
    """The default checker uses the ingestion target database settings."""

    def test_returns_none_without_target_database_settings(self):
        settings = Mock(INGEST_TARGET_HOST=None, INGEST_TARGET_PORT=5432, INGEST_TARGET_DBNAME="sead", INGEST_TARGET_USER="reader")

        with patch("backend.app.services.validation_service.get_settings", return_value=settings):
            assert validation_service_module._default_target_row_checker() is None

    def test_builds_a_checker_from_target_database_settings(self):
        settings = Mock(INGEST_TARGET_HOST="db", INGEST_TARGET_PORT=5433, INGEST_TARGET_DBNAME="sead", INGEST_TARGET_USER="reader")

        with patch("backend.app.services.validation_service.get_settings", return_value=settings):
            checker = validation_service_module._default_target_row_checker()

        assert isinstance(checker, SeadChangeRequestTargetCollisionChecker)
        assert checker._connection_kwargs == {"host": "db", "port": 5433, "dbname": "sead", "user": "reader"}
