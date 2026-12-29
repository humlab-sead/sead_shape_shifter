"""Tests for TaskService initialize_task_list functionality."""

from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from backend.app.core.config import settings
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.project import Project, ProjectMetadata
from backend.app.services.project_service import ProjectService
from backend.app.services.task_service import TaskService

# pylint: disable=redefined-outer-name


@pytest.fixture
def mock_project():
    """Create a mock project with entities."""
    return Project(
        entities={
            "location": {
                "type": "entity",
                "keys": ["location_id"],
                "columns": ["name", "latitude"],
            },
            "site": {
                "type": "entity",
                "keys": ["site_id"],
                "columns": ["name", "location_id"],
                "foreign_keys": [
                    {
                        "entity": "location",
                        "local_keys": ["location_id"],
                        "remote_keys": ["location_id"],
                    }
                ],
            },
            "sample": {
                "type": "entity",
                "keys": ["sample_id"],
                "columns": ["name", "site_id"],
                "foreign_keys": [
                    {
                        "entity": "site",
                        "local_keys": ["site_id"],
                        "remote_keys": ["site_id"],
                    }
                ],
            },
        },
        options={},
        metadata=ProjectMetadata(
            name="test_project",
            description="Test project",
            version="1.0.0",
            file_path="test_project.yml",
            entity_count=3,
            created_at=0,
            modified_at=0,
            is_valid=True,
            type="shapeshifter-project",
        ),
    )


@pytest.mark.asyncio
class TestInitializeTaskList:
    """Tests for initialize_task_list method."""

    async def test_initialize_all_strategy(self, mock_project, tmp_path: Path):
        """Test initializing task list with 'all' strategy."""
        service = TaskService()
        project_file_path = tmp_path / "shapeshifter.yml"

        # Mock dependencies
        with (
            patch.object(service.project_service, "load_project", return_value=mock_project),
            patch("backend.app.mappers.project_mapper.ProjectMapper.to_core") as mock_to_core,
            patch.object(service, "_get_project_file_path", return_value=project_file_path),
            patch.object(service.sidecar_manager, "save_task_list") as mock_save_task_list,
        ):

            # Mock core project
            mock_core_project = Mock()
            mock_core_project.tables = {
                "location": Mock(foreign_keys=[]),
                "site": Mock(foreign_keys=[Mock()]),
                "sample": Mock(foreign_keys=[Mock()]),
            }
            mock_to_core.return_value = mock_core_project

            result = await service.initialize_task_list("test_project", "all")

            # Verify result
            assert result["success"] is True
            assert result["strategy"] == "all"
            assert len(result["required_entities"]) == 3
            assert set(result["required_entities"]) == {"location", "site", "sample"}

            mock_save_task_list.assert_called_once()
            saved_task_list = mock_save_task_list.call_args.args[1]
            assert saved_task_list.todo == ["location", "site", "sample"]
            assert saved_task_list.completed == []
            assert saved_task_list.ignored == []

    async def test_initialize_required_only_strategy(self, mock_project, tmp_path: Path):
        """Test initializing task list with 'required-only' strategy."""
        service = TaskService()
        project_file_path = tmp_path / "shapeshifter.yml"

        with (
            patch.object(service.project_service, "load_project", return_value=mock_project),
            patch("backend.app.mappers.project_mapper.ProjectMapper.to_core") as mock_to_core,
            patch.object(service, "_get_project_file_path", return_value=project_file_path),
            patch.object(service.sidecar_manager, "save_task_list") as mock_save_task_list,
        ):

            # Mock core project with foreign keys
            mock_core_project = Mock()
            mock_core_project.tables = {
                "location": Mock(foreign_keys=[]),  # No FKs
                "site": Mock(foreign_keys=[Mock()]),  # Has FKs
                "sample": Mock(foreign_keys=[Mock()]),  # Has FKs
            }
            mock_core_project.cfg = {}
            mock_to_core.return_value = mock_core_project

            result = await service.initialize_task_list("test_project", "required-only")

            # Should only include entities with foreign keys
            assert result["success"] is True
            assert len(result["required_entities"]) == 2
            assert set(result["required_entities"]) == {"site", "sample"}
            saved_task_list = mock_save_task_list.call_args.args[1]
            assert set(saved_task_list.todo) == {"site", "sample"}

    async def test_initialize_invalid_strategy(self, mock_project):
        """Test that invalid strategy raises ValueError."""
        service = TaskService()

        with patch.object(service.project_service, "load_project", return_value=mock_project):
            with pytest.raises(ValueError, match="Invalid strategy"):
                await service.initialize_task_list("test_project", "invalid-strategy")

    async def test_initialize_dependency_order_strategy(self, mock_project, tmp_path: Path):
        """Test initializing with dependency-order strategy."""
        service = TaskService()
        project_file_path = tmp_path / "shapeshifter.yml"

        with (
            patch.object(service.project_service, "load_project", return_value=mock_project),
            patch("backend.app.mappers.project_mapper.ProjectMapper.to_core") as mock_to_core,
            patch.object(service, "_get_project_file_path", return_value=project_file_path),
            patch.object(service.sidecar_manager, "save_task_list") as mock_save_task_list,
            patch("backend.app.services.task_service.get_dependency_service") as mock_get_dep_service,
        ):

            mock_core_project = Mock()
            mock_core_project.tables = {"location": Mock(), "site": Mock(), "sample": Mock()}
            mock_to_core.return_value = mock_core_project

            # Mock dependency service returning resolved dependency graph
            mock_dep_service = Mock()
            mock_dep_service.analyze_dependencies.return_value = {"topological_order": ["location", "site", "sample"]}
            mock_get_dep_service.return_value = mock_dep_service

            result = await service.initialize_task_list("test_project", "dependency-order")

            assert result["success"] is True
            assert result["strategy"] == "dependency-order"
            assert result["required_entities"] == ["location", "site", "sample"]
            saved_task_list = mock_save_task_list.call_args.args[1]
            assert saved_task_list.todo == ["location", "site", "sample"]

    async def test_initialize_preserves_project_directives_and_notes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Initialization writes task state to the sidecar without changing project YAML."""
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        monkeypatch.setenv("SEAD_HOST", "task-service-test-host")

        project_dir = tmp_path / "test_project"
        project_dir.mkdir()
        project_file = project_dir / "shapeshifter.yml"
        original_yaml = """\
metadata:
  type: shapeshifter-project
  name: test_project
  description: "${SEAD_HOST}"
  version: 1.0.0
entities:
  template:
    type: entity
    columns: [id, code]
    keys: [id]
    nullable_keys: [code]
  site:
    type: entity
    columns: [site_id, code]
    keys: [site_id]
    nullable_keys: "@value: entities.template.nullable_keys"
options: {}
"""
        project_file.write_text(original_yaml, encoding="utf-8")
        sidecar_file = project_dir / "shapeshifter.tasks.yml"
        sidecar_file.write_text("notes:\n  site: Keep this note\n", encoding="utf-8")

        state = Mock()
        state.get.return_value = None
        project_service = ProjectService(projects_dir=tmp_path, state=state)
        service = TaskService(project_service=project_service)

        api_project = project_service.load_project("test_project")
        core_project = ProjectMapper.to_core(api_project)
        assert core_project.cfg["metadata"]["description"] == "task-service-test-host"
        assert core_project.get_table("site").nullable_keys == ["code"]

        result = await service.initialize_task_list("test_project", "all")

        assert result["success"] is True
        assert result["required_entities"] == ["template", "site"]
        assert project_file.read_text(encoding="utf-8") == original_yaml

        sidecar_data = service.sidecar_manager.load_sidecar_data(project_file)
        assert sidecar_data["task_list"]["todo"] == ["template", "site"]
        assert sidecar_data["notes"]["site"] == "Keep this note"
