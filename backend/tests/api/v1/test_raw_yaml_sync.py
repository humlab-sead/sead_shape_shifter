"""Tests for raw YAML update sync with cached project state."""

from __future__ import annotations

import contextlib

import pytest

from backend.app.core.config import settings
from backend.app.core.state_manager import get_app_state
from backend.app.services import dependency_service, documentation_service, project_service, validation_service, yaml_service

# pylint: disable=redefined-outer-name, unused-argument, protected-access


@pytest.fixture
def reset_services_and_state():
    """Reset service singletons and in-memory project cache between tests."""

    project_service._project_service = None
    dependency_service._dependency_service = None
    documentation_service._documentation_service = None
    validation_service._validation_service = None
    yaml_service._yaml_service = None

    with contextlib.suppress(RuntimeError):
        app_state = get_app_state()
        app_state._active_projects.clear()
        app_state._project_versions.clear()
        app_state._project_dirty.clear()

    yield

    project_service._project_service = None
    dependency_service._dependency_service = None
    documentation_service._documentation_service = None
    validation_service._validation_service = None
    yaml_service._yaml_service = None

    with contextlib.suppress(RuntimeError):
        app_state = get_app_state()
        app_state._active_projects.clear()
        app_state._project_versions.clear()
        app_state._project_dirty.clear()


async def test_update_raw_yaml_forces_reload(tmp_path, monkeypatch, reset_services_and_state, authorized_client):
    """PUT /raw-yaml must invalidate cache so subsequent reads see new entities."""

    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)

    # Create initial project with 3 entities
    entities_v1 = {
        "datasheet": {"type": "openpyxl", "columns": ["a"], "options": {"filename": "x.xlsx", "sheet_name": "s"}},
        "sample": {"type": "entity", "source": "datasheet", "columns": ["a"], "depends_on": ["datasheet"]},
        "site": {"type": "openpyxl", "columns": ["b"], "options": {"filename": "x.xlsx", "sheet_name": "t"}},
    }

    create_resp = await authorized_client.post(
        "/api/v1/projects",
        json={
            "name": "test_project",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": entities_v1,
        },
    )
    assert create_resp.status_code == 201

    # Prime ApplicationState cache (this is what used to cause staleness)
    list_resp_v1 = await authorized_client.get("/api/v1/projects/test_project/entities")
    assert list_resp_v1.status_code == 200
    assert {e["name"] for e in list_resp_v1.json()} == {"datasheet", "sample", "site"}

    # Update YAML to include 2 more entities
    yaml_v2 = """
metadata:
  name: test_project
  type: shapeshifter-project
  description: test
  version: 1.0.0
  data_provider_code: test-provider
  provider_schema: schema-one
entities:
  datasheet:
    type: openpyxl
    columns: [a]
    options:
      filename: x.xlsx
      sheet_name: s
  sample:
    type: entity
    source: datasheet
    columns: [a]
    depends_on: [datasheet]
  site:
    type: openpyxl
    columns: [b]
    options:
      filename: x.xlsx
      sheet_name: t
  location:
    type: openpyxl
    columns: [c]
    options:
      filename: x.xlsx
      sheet_name: u
  site_location:
    type: openpyxl
    columns: [d]
    foreign_keys:
      - entity: site
        local_keys: [site_id]
        remote_keys: [system_id]
    options:
      filename: x.xlsx
      sheet_name: v
""".lstrip()

    update_resp = await authorized_client.put("/api/v1/projects/test_project/raw-yaml", json={"yaml_content": yaml_v2})
    assert update_resp.status_code == 200

    # Entity list should now reflect 5 entities (not stale 3)
    list_resp_v2 = await authorized_client.get("/api/v1/projects/test_project/entities")
    assert list_resp_v2.status_code == 200
    assert {e["name"] for e in list_resp_v2.json()} == {"datasheet", "sample", "site", "location", "site_location"}

    # Dependency graph should include nodes for all entities
    deps_resp = await authorized_client.get("/api/v1/projects/test_project/dependencies")
    assert deps_resp.status_code == 200
    graph = deps_resp.json()
    assert {n["name"] for n in graph["nodes"]} == {"datasheet", "sample", "site", "location", "site_location"}


async def _create_project_with_local_target_model(tmp_path, client) -> None:
    """Create ``test_project`` with the target model file ``model.yml`` in the project folder."""
    created = await client.post(
        "/api/v1/projects",
        json={"name": "test_project", "data_provider_code": "test-provider", "provider_schema": "schema-one", "entities": {}},
    )
    assert created.status_code == 201, created.text
    (tmp_path / "test_project" / "model.yml").write_text("model: {name: First}\nentities: {}\n", encoding="utf-8")
    updated = await client.patch("/api/v1/projects/test_project/metadata", json={"target_model": "@load: model.yml"})
    assert updated.status_code == 200, updated.text


@pytest.mark.parametrize(("resource", "filename"), [("raw-yaml", "shapeshifter.yml"), ("target-model-yaml", "model.yml")])
class TestYamlSaveConflicts:
    """Saving YAML is refused when the file is no longer the one that the user opened."""

    async def test_save_is_refused_after_another_change(
        self, tmp_path, monkeypatch, reset_services_and_state, authorized_client, resource, filename
    ):
        """The other user's change stays in the file, and the message says what to do."""
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project_with_local_target_model(tmp_path, authorized_client)
        url = f"/api/v1/projects/test_project/{resource}"
        opened = (await authorized_client.get(url)).json()["yaml_content"]
        others_text = opened + "# saved by someone else\n"
        project_file = tmp_path / "test_project" / filename
        project_file.write_text(others_text, encoding="utf-8")

        response = await authorized_client.put(url, json={"yaml_content": opened + "# mine\n", "original_content": opened})

        assert response.status_code == 409, response.text
        assert "has changed since you opened it" in response.json()["detail"]["message"]
        assert project_file.read_text(encoding="utf-8") == others_text

    @pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
    async def test_save_of_an_unchanged_file_succeeds(
        self, tmp_path, monkeypatch, reset_services_and_state, authorized_client, resource, filename, line_ending
    ):
        """Two saves in a row succeed when each names the text that was saved last, whatever the line endings."""
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project_with_local_target_model(tmp_path, authorized_client)
        url = f"/api/v1/projects/test_project/{resource}"
        opened = (await authorized_client.get(url)).json()["yaml_content"].replace("\n", line_ending)
        first = f"{opened}# first{line_ending}"
        second = f"{first}# second{line_ending}"

        for original, new in ((opened, first), (first, second)):
            response = await authorized_client.put(url, json={"yaml_content": new, "original_content": original})
            assert response.status_code == 200, response.text

        assert "# second" in (tmp_path / "test_project" / filename).read_text(encoding="utf-8")

    async def test_save_without_original_text_is_not_checked(
        self, tmp_path, monkeypatch, reset_services_and_state, authorized_client, resource, filename
    ):
        """Callers that do not send the original text can still replace the file."""
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project_with_local_target_model(tmp_path, authorized_client)
        url = f"/api/v1/projects/test_project/{resource}"
        opened = (await authorized_client.get(url)).json()["yaml_content"]

        response = await authorized_client.put(url, json={"yaml_content": opened + "# mine\n"})

        assert response.status_code == 200, response.text
        assert (tmp_path / "test_project" / filename).read_text(encoding="utf-8").endswith("# mine\n")


async def test_download_schema_reference_target_model_docs(tmp_path, monkeypatch, reset_services_and_state, authorized_client):
    """GET /target-model-docs with schema-reference returns Markdown and download headers."""

    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)

    create_resp = await authorized_client.post(
        "/api/v1/projects",
        json={"name": "test_project", "data_provider_code": "test-provider", "provider_schema": "schema-one", "entities": {}},
    )
    assert create_resp.status_code == 201

    yaml_with_target_model = """
metadata:
  name: test_project
  type: shapeshifter-project
  description: test
  version: 1.0.0
  data_provider_code: test-provider
  provider_schema: schema-one
  target_model:
    model:
      name: Test Target Model
      version: 0.1.0
    entities:
      site:
        role: fact
        public_id: site_id
entities: {}
""".lstrip()

    update_resp = await authorized_client.put("/api/v1/projects/test_project/raw-yaml", json={"yaml_content": yaml_with_target_model})
    assert update_resp.status_code == 200

    response = await authorized_client.get("/api/v1/projects/test_project/target-model-docs?format=schema-reference")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == 'attachment; filename="test_project_target_model_schema_reference.md"'
    assert response.text.startswith("# Target Model Schema Reference")


async def test_download_shared_target_model_docs(tmp_path, monkeypatch, reset_services_and_state, authorized_client):
    """Shared target models can be exported through the project documentation endpoint."""

    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path / "projects")
    shared_target_model_dir = tmp_path / "shared" / "target-models"
    monkeypatch.setattr(settings, "GLOBAL_TARGET_MODEL_DIR", shared_target_model_dir)
    shared_target_model_dir.mkdir(parents=True)
    (shared_target_model_dir / "model.yml").write_text(
        """
model:
  name: Shared Test Target Model
  version: 1.0.0
entities:
  site:
    role: fact
    public_id: site_id
""".lstrip(),
        encoding="utf-8",
    )

    create_response = await authorized_client.post(
        "/api/v1/projects",
        json={"name": "test_project", "data_provider_code": "test-provider", "provider_schema": "schema-one"},
    )
    assert create_response.status_code == 201

    metadata_response = await authorized_client.patch(
        "/api/v1/projects/test_project/metadata",
        json={"target_model": "@load: ${GLOBAL_TARGET_MODEL_DIR}/model.yml"},
    )
    assert metadata_response.status_code == 200

    response = await authorized_client.get("/api/v1/projects/test_project/target-model-docs?format=markdown")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "Shared Test Target Model" in response.text


@pytest.mark.parametrize(
    ("old_value", "new_value"),
    [
        ("provider_schema: schema-one", "provider_schema: schema-two"),
        ("data_provider_code: test-provider", "data_provider_code: another-provider"),
        ("  provider_schema: schema-one\n", ""),
    ],
)
async def test_raw_yaml_rejects_pair_change_before_backup_or_write(
    tmp_path, monkeypatch, reset_services_and_state, authorized_client, old_value, new_value
):
    """Raw YAML cannot change or remove an assigned pair or create a rejection backup."""
    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
    create_response = await authorized_client.post(
        "/api/v1/projects",
        json={
            "name": "bound-project",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": {},
        },
    )
    assert create_response.status_code == 201

    project_path = tmp_path / "bound-project" / "shapeshifter.yml"
    original = project_path.read_bytes()
    altered_yaml = original.decode("utf-8").replace(old_value, new_value)

    response = await authorized_client.put(
        "/api/v1/projects/bound-project/raw-yaml",
        json={"yaml_content": altered_yaml},
    )

    assert response.status_code == 400
    assert project_path.read_bytes() == original
    assert not (project_path.parent / "backups").exists()
