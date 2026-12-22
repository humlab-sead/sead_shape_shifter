"""Tests for project-effective target-model documentation."""

from unittest.mock import Mock

from backend.app.models.project import Project, ProjectMetadata
from backend.app.services.documentation_service import DocumentationService
from backend.app.services.project_service import ProjectService
from src.target_model import DocumentFormat


def test_generated_sims_documentation_uses_project_identity_override() -> None:
    shared_model = {
        "model": {"name": "Shared Model", "version": "1.0.0"},
        "entities": {"term": {"role": "lookup", "public_id": "term_id"}},
    }
    project = Project(
        metadata=ProjectMetadata(
            name="pilot",
            entity_count=0,
            target_model=shared_model,
            identity_overrides={"term": {"identity_tracking": "tracked", "reconciliation": "allocate"}},
        ),
        entities={},
        options={},
    )
    project_service = Mock(spec=ProjectService)
    project_service.load_project.return_value = project

    content = DocumentationService(project_service).generate_target_model_docs("pilot", DocumentFormat.SIMS).decode("utf-8")

    assert "Target-model `identity_tracking: tracked` | 1" in content
    assert "Shared metadata (reconciled) | 0" in content
    assert shared_model["entities"]["term"] == {"role": "lookup", "public_id": "term_id"}
