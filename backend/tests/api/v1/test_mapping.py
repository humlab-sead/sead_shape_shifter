"""Tests for mapping sidecar CRUD API endpoints."""

from pathlib import Path
from urllib.parse import quote

import yaml
from httpx import ASGITransport, AsyncClient

from backend.app.core.config import settings
from backend.app.main import app
from backend.app.services import project_service, validation_service, yaml_service
from src.reconciliation.mapping_model import encode_local_key

# pylint: disable=redefined-outer-name, unused-argument


# Fixed entity used by the tests. Projects are created through the API so the
# backend registers them as authorization resources (see authorized_client).
_SITE_ENTITY = {
    "type": "fixed",
    "public_id": "site_id",
    "keys": ["site_code"],
    "columns": ["system_id", "site_id", "site_code"],
    "values": [[1, 10, "A"], [2, 20, "B"]],
}


async def _create_project(client) -> None:
    """Create the test project through the API (registers it as an authorized resource)."""
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "test_project",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": {"site": _SITE_ENTITY},
        },
    )
    assert response.status_code == 201, response.text


def _write_mapping_sidecar(tmp_path: Path) -> None:
    sidecar = {
        "version": "2.0",
        "metadata": {
            "project": "test_project",
            "created_at": "2026-06-15T00:00:00Z",
            "updated_at": "2026-06-15T00:00:00Z",
        },
        "entities": {
            "site": {
                "local_key": "site_code",
                "public_id": "site_id",
                "entity_type": "primary",
                "links": {
                    "A": {
                        "target_id": 10,
                        "source": "manual",
                        "created_at": "2026-06-15T00:00:00Z",
                        "committed_at": "2026-06-15T00:00:00Z",
                        "created_by": "user",
                    }
                },
            }
        },
    }
    with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", "w", encoding="utf-8") as handle:
        yaml.dump(sidecar, handle, sort_keys=False)


def _write_alias_sidecar(tmp_path: Path) -> Path:
    """Writes aliases for key "B", owned by site.site_code, and key "C", owned by another specification."""
    _write_mapping_sidecar(tmp_path)
    path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
    sidecar = yaml.safe_load(path.read_text(encoding="utf-8"))
    sidecar["version"] = "2.2"
    sidecar["entities"]["site"]["aliases"] = {
        key: {"parent_key": "P", "owner": {"entity_name": "site", "target_field": field}, "committed_at": "2026-06-15T00:00:00Z"}
        for key, field in (("B", "site_code"), ("C", "other_field"))
    }
    path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")
    return path


def _reset_singletons() -> None:
    project_service._project_service = None
    validation_service._validation_service = None
    yaml_service._yaml_service = None


class TestMappingApi:
    """CRUD tests for mapping sidecar endpoints."""

    def setup_method(self) -> None:
        _reset_singletons()

    def teardown_method(self) -> None:
        _reset_singletons()

    async def test_get_entity_mapping_returns_default_metadata_when_sidecar_missing(
        self, tmp_path: Path, monkeypatch, authorized_client
    ) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/site")

        assert response.status_code == 200
        body = response.json()
        assert body["entity_name"] == "site"
        assert body["local_key"] == "site_code"
        assert body["public_id"] == "site_id"
        assert body["links"] == {}
        assert body["local_only_approvals"] == {}

    async def test_get_entity_mapping_returns_local_only_approval(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["entities"]["site"]["local_only_approvals"] = {
            "A": {
                "owner": {"entity_name": "site", "target_field": "site_code"},
                "committed_at": "2026-06-15T00:00:00Z",
            }
        }
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/site")

        assert response.status_code == 200, response.text
        assert response.json()["local_only_approvals"] == {
            "A": {
                "owner": {"entity_name": "site", "target_field": "site_code"},
                "committed_at": "2026-06-15T00:00:00Z",
                "protected": None,
            }
        }

    async def test_get_entity_mapping_returns_400_for_newer_sidecar_version(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["version"] = "3.0"
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")
        original = sidecar_path.read_bytes()

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/site")

        assert response.status_code == 400, response.text
        assert "'3.0'" in response.json()["detail"]["message"]
        assert sidecar_path.read_bytes() == original

    async def test_get_entity_mapping_reports_protection_for_target_field(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["entities"]["site"]["links"]["A"].update(
            {
                "source": "reconciliation",
                "owner": {"entity_name": "site", "target_field": "site_code"},
            }
        )
        sidecar["entities"]["site"]["links"]["B"] = {
            "target_id": 20,
            "source": "reconciliation",
            "created_at": "2026-06-15T00:00:00Z",
            "committed_at": "2026-06-15T00:00:00Z",
            "owner": {"entity_name": "site", "target_field": "other_field"},
            "created_by": "reconciliation",
        }
        sidecar["entities"]["site"]["local_only_approvals"] = {
            "C": {
                "owner": {"entity_name": "site", "target_field": "other_field"},
                "committed_at": "2026-06-15T00:00:00Z",
            }
        }
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")

        response = await authorized_client.get(
            "/api/v1/projects/test_project/mapping/site",
            params={"target_field": "site_code"},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["protection_target_field"] == "site_code"
        assert body["links"]["A"]["protected"] is False
        assert body["links"]["B"]["protected"] is True
        assert body["local_only_approvals"]["C"]["protected"] is True

    async def test_get_entity_mapping_returns_404_for_missing_entity(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/missing")

        assert response.status_code == 404
        body = response.json()["detail"]
        assert body["message"] == "Entity 'missing' not found"
        assert body["context"]["resource_type"] == "entity"
        assert body["context"]["resource_id"] == "missing"

    async def test_get_single_mapping_link_returns_saved_link(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/site/A")

        assert response.status_code == 200
        body = response.json()
        assert body["entity_name"] == "site"
        assert body["local_key_value"] == "A"
        assert body["link"]["target_id"] == 10
        assert body["link"]["source"] == "manual"
        assert body["link"]["owner"] is None
        assert body["link"]["verified_at"] is None

    async def test_get_mapping_link_returns_owner_and_verification_time(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["entities"]["site"]["links"]["owned"] = {
            "target_id": 101,
            "source": "reconciliation",
            "created_at": "2026-06-15T00:00:00Z",
            "committed_at": "2026-06-15T00:00:00Z",
            "owner": {"entity_name": "site", "target_field": "site_code"},
            "verified_at": "2026-06-16T00:00:00Z",
            "created_by": "reconciliation",
        }
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/site/owned")

        assert response.status_code == 200
        assert response.json()["link"]["owner"] == {"entity_name": "site", "target_field": "site_code"}
        assert response.json()["link"]["verified_at"] == "2026-06-16T00:00:00Z"

    async def test_get_single_mapping_link_returns_404_for_missing_entity(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/missing/A")

        assert response.status_code == 404
        body = response.json()["detail"]
        assert body["message"] == "Entity 'missing' not found"
        assert body["context"]["resource_type"] == "entity"
        assert body["context"]["resource_id"] == "missing"

    async def test_put_mapping_link_creates_or_updates_manual_link(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.put(
            "/api/v1/projects/test_project/mapping/site/B",
            json={"target_id": 20, "confidence": 0.99, "notes": "Manual override"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["local_key_value"] == "B"
        assert body["link"]["target_id"] == 20
        assert body["link"]["source"] == "manual"
        assert body["link"]["confidence"] == 0.99
        assert body["link"]["notes"] == "Manual override"

        with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", "r", encoding="utf-8") as handle:
            sidecar = yaml.safe_load(handle)
        assert sidecar["entities"]["site"]["links"]["B"]["target_id"] == 20

    async def test_put_mapping_link_returns_404_for_missing_entity(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.put(
            "/api/v1/projects/test_project/mapping/missing/B",
            json={"target_id": 20, "confidence": 0.99, "notes": "Manual override"},
        )

        assert response.status_code == 404
        body = response.json()["detail"]
        assert body["message"] == "Entity 'missing' not found"
        assert body["context"]["resource_type"] == "entity"
        assert body["context"]["resource_id"] == "missing"

    async def test_mapping_link_routes_round_trip_encoded_slashes_and_compound_keys(
        self, tmp_path: Path, monkeypatch, authorized_client
    ) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        keys = ["A/B", encode_local_key(["first", "second"], ["A|B", "C/D"])]
        for target_id, key in enumerate(keys, start=1):
            encoded_key = quote(key, safe="")
            url = f"/api/v1/projects/test_project/mapping/site/{encoded_key}"
            saved = await authorized_client.put(url, json={"target_id": target_id, "notes": "Encoded key"})
            assert saved.status_code == 200, saved.text
            assert saved.json()["local_key_value"] == key
            assert saved.json()["link"]["target_id"] == target_id

            loaded = await authorized_client.get(url)
            assert loaded.status_code == 200, loaded.text
            assert loaded.json()["local_key_value"] == key
            assert loaded.json()["link"]["source"] == "manual"

        sidecar = yaml.safe_load((tmp_path / "test_project" / "shapeshifter.mapping.yml").read_text(encoding="utf-8"))
        assert sidecar["entities"]["site"]["links"]["A/B"]["target_id"] == 1

    async def test_put_mapping_link_rejects_non_integer_target_id(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.put(
            "/api/v1/projects/test_project/mapping/site/A",
            json={"target_id": "not-an-integer"},
        )

        assert response.status_code == 422, response.text

    async def test_put_mapping_link_rejects_negative_target_ids(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.put(
            "/api/v1/projects/test_project/mapping/site/A",
            json={"target_id": -1},
        )

        assert response.status_code == 422, response.text
        assert not (tmp_path / "test_project" / "shapeshifter.mapping.yml").exists()

    async def test_put_mapping_link_accepts_target_id_zero(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.put(
            "/api/v1/projects/test_project/mapping/site/A",
            json={"target_id": 0},
        )

        assert response.status_code == 200, response.text
        assert "target_id: 0" in (tmp_path / "test_project" / "shapeshifter.mapping.yml").read_text(encoding="utf-8")

    async def test_delete_mapping_link_removes_saved_link(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)

        response = await authorized_client.delete("/api/v1/projects/test_project/mapping/site/A")

        assert response.status_code == 200
        assert response.json() == {"entity_name": "site", "local_key_value": "A", "deleted": True}

        with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", "r", encoding="utf-8") as handle:
            sidecar = yaml.safe_load(handle)
        assert sidecar["entities"]["site"]["links"] == {}

    async def test_delete_mapping_entry_removes_owned_link_and_approval_for_one_key(
        self, tmp_path: Path, monkeypatch, authorized_client
    ) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["entities"]["site"]["links"]["A"].update(
            {
                "source": "reconciliation",
                "owner": {"entity_name": "site", "target_field": "site_code"},
            }
        )
        sidecar["entities"]["site"]["links"]["B"] = {
            "target_id": 20,
            "source": "manual",
            "created_at": "2026-06-15T00:00:00Z",
            "committed_at": "2026-06-15T00:00:00Z",
            "created_by": "user",
        }
        sidecar["entities"]["site"]["local_only_approvals"] = {
            "A": {
                "owner": {"entity_name": "site", "target_field": "site_code"},
                "committed_at": "2026-06-15T00:00:00Z",
            }
        }
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")

        response = await authorized_client.delete(
            "/api/v1/projects/test_project/mapping/site",
            params={"local_key_value": "A", "target_field": "site_code"},
        )

        assert response.status_code == 200, response.text
        assert response.json() == {
            "entity_name": "site",
            "local_key_value": "A",
            "deleted_link": True,
            "deleted_local_only_approval": True,
            "deleted_alias": False,
        }
        saved = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        assert "A" not in saved["entities"]["site"]["links"]
        assert saved["entities"]["site"]["links"]["B"]["target_id"] == 20
        assert saved["entities"]["site"]["local_only_approvals"] == {}

    async def test_delete_protected_mapping_entry_requires_confirmation(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["entities"]["site"]["local_only_approvals"] = {
            "A": {
                "owner": {"entity_name": "site", "target_field": "other_field"},
                "committed_at": "2026-06-15T00:00:00Z",
            }
        }
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")
        original_sidecar = sidecar_path.read_bytes()

        blocked = await authorized_client.delete(
            "/api/v1/projects/test_project/mapping/site",
            params={"local_key_value": "A", "target_field": "site_code"},
        )

        assert blocked.status_code == 409, blocked.text
        assert "requires confirmation" in blocked.json()["detail"]["message"]
        assert sidecar_path.read_bytes() == original_sidecar

        confirmed = await authorized_client.delete(
            "/api/v1/projects/test_project/mapping/site",
            params={"local_key_value": "A", "target_field": "site_code", "confirm_protected": "true"},
        )

        assert confirmed.status_code == 200, confirmed.text
        saved = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        assert saved["entities"]["site"]["links"] == {}
        assert saved["entities"]["site"]["local_only_approvals"] == {}

    async def test_entity_mapping_lists_aliases_and_protects_those_of_another_specification(
        self, tmp_path: Path, monkeypatch, authorized_client
    ) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_alias_sidecar(tmp_path)

        response = await authorized_client.get("/api/v1/projects/test_project/mapping/site", params={"target_field": "site_code"})

        assert response.status_code == 200, response.text
        aliases = response.json()["aliases"]
        assert aliases["B"] == {
            "parent_key": "P",
            "owner": {"entity_name": "site", "target_field": "site_code"},
            "committed_at": "2026-06-15T00:00:00Z",
            "protected": False,
        }
        assert aliases["C"]["protected"] is True

    async def test_deleting_a_key_removes_its_alias(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        sidecar_path = _write_alias_sidecar(tmp_path)
        params = {"local_key_value": "B", "target_field": "site_code"}

        response = await authorized_client.delete("/api/v1/projects/test_project/mapping/site", params=params)

        assert response.status_code == 200, response.text
        assert response.json()["deleted_alias"] is True
        assert response.json()["deleted_link"] is False
        assert list(yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))["entities"]["site"]["aliases"]) == ["C"]

    async def test_deleting_an_alias_of_another_specification_requires_confirmation(
        self, tmp_path: Path, monkeypatch, authorized_client
    ) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        sidecar_path = _write_alias_sidecar(tmp_path)
        original = sidecar_path.read_bytes()
        params = {"local_key_value": "C", "target_field": "site_code"}

        response = await authorized_client.delete("/api/v1/projects/test_project/mapping/site", params=params)

        assert response.status_code == 409, response.text
        assert "alias owned by site.other_field" in response.json()["detail"]["message"]
        assert sidecar_path.read_bytes() == original

    async def test_manual_link_replaces_the_alias_of_its_key(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        sidecar_path = _write_alias_sidecar(tmp_path)

        response = await authorized_client.put("/api/v1/projects/test_project/mapping/site/B", json={"target_id": 42})

        assert response.status_code == 200, response.text
        entity = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))["entities"]["site"]
        assert entity["links"]["B"]["target_id"] == 42
        assert list(entity["aliases"]) == ["C"]
        reloaded = await authorized_client.get("/api/v1/projects/test_project/mapping/site")
        assert reloaded.status_code == 200, reloaded.text

    async def test_delete_legacy_mapping_link_for_key_named_entry(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)
        _write_mapping_sidecar(tmp_path)
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        sidecar = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
        sidecar["entities"]["site"]["links"]["entry"] = sidecar["entities"]["site"]["links"].pop("A")
        sidecar_path.write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")

        response = await authorized_client.delete("/api/v1/projects/test_project/mapping/site/entry")

        assert response.status_code == 200, response.text
        assert response.json() == {"entity_name": "site", "local_key_value": "entry", "deleted": True}

    async def test_delete_mapping_link_returns_404_for_missing_entity(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_project(authorized_client)

        response = await authorized_client.delete("/api/v1/projects/test_project/mapping/missing/A")

        assert response.status_code == 404
        body = response.json()["detail"]
        assert body["message"] == "Entity 'missing' not found"
        assert body["context"]["resource_type"] == "entity"
        assert body["context"]["resource_id"] == "missing"


# ---------------------------------------------------------------------------
# Fixed-entity pending mapping retry
# ---------------------------------------------------------------------------

_RETRY_SITE_ENTITY = {
    "type": "fixed",
    "public_id": "site_id",
    "keys": ["site_code"],
    "columns": ["system_id", "site_id", "site_code"],
    "values": [[1, 11, "A"], [2, 20, "B"]],
}


async def _create_retry_project(client, entity: dict | None = None) -> None:
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "test_project",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": {"site": entity or _RETRY_SITE_ENTITY},
        },
    )
    assert response.status_code == 201, response.text


def _write_bare_sidecar(tmp_path: Path, links: dict | None = None) -> None:
    sidecar = {
        "version": "2.0",
        "metadata": {
            "project": "test_project",
            "created_at": "2026-06-15T00:00:00Z",
            "updated_at": "2026-06-15T00:00:00Z",
        },
        "entities": {
            "site": {
                "local_key": "site_code",
                "public_id": "site_id",
                "entity_type": "primary",
                "links": links or {},
            }
        },
    }
    with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", "w", encoding="utf-8") as handle:
        yaml.dump(sidecar, handle, sort_keys=False)


def _pending_payload(**overrides) -> dict:
    payload = {
        "status": "pending",
        "rows_saved": True,
        "project": "test_project",
        "entity": "site",
        "storage_kind": "inline",
        "local_key": "site_code",
        "public_id": "site_id",
        "operations": [
            {
                "op": "upsert",
                "key": "A",
                "target_id": 11,
                "expected_row_present": True,
                "expected_saved_id": 11,
                "prior_link": None,
                "row_index": 0,
            }
        ],
        "entry": None,
        "expected_row_version": "rows-v1",
        "expected_sidecar_version": "sidecar-v1",
    }
    payload.update(overrides)
    return payload


def _retry_url(entity: str = "site") -> str:
    return f"/api/v1/projects/test_project/mapping/retry-fixed-entity/{entity}"


class TestRetryFixedEntityMapping:
    """Retry endpoint behavior for pending fixed-entity mapping changes."""

    def setup_method(self) -> None:
        _reset_singletons()

    def teardown_method(self) -> None:
        _reset_singletons()

    async def test_retry_applies_pending_upsert(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_retry_project(authorized_client)
        _write_bare_sidecar(tmp_path)

        response = await authorized_client.patch(_retry_url(), json=_pending_payload())

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "applied"
        assert body["changed"] is True
        with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", encoding="utf-8") as handle:
            sidecar = yaml.safe_load(handle)
        assert sidecar["entities"]["site"]["links"]["A"]["target_id"] == 11
        assert sidecar["entities"]["site"]["links"]["A"]["source"] == "manual"

    async def test_repeated_retry_is_noop(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_retry_project(authorized_client)
        _write_bare_sidecar(tmp_path)

        first = await authorized_client.patch(_retry_url(), json=_pending_payload())
        sidecar_path = tmp_path / "test_project" / "shapeshifter.mapping.yml"
        after_first = sidecar_path.read_bytes()
        second = await authorized_client.patch(_retry_url(), json=_pending_payload())

        assert first.json()["status"] == "applied"
        assert second.status_code == 200
        assert second.json()["status"] == "noop"
        assert second.json()["changed"] is False
        assert sidecar_path.read_bytes() == after_first

    async def test_unrelated_edits_do_not_block_retry(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_retry_project(authorized_client)
        _write_bare_sidecar(
            tmp_path,
            links={
                "B": {
                    "target_id": 99,
                    "source": "import",
                    "created_at": "2026-06-15T00:00:00Z",
                    "committed_at": "2026-06-15T00:00:00Z",
                    "created_by": "importer",
                }
            },
        )

        response = await authorized_client.patch(_retry_url(), json=_pending_payload())

        assert response.status_code == 200
        with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", encoding="utf-8") as handle:
            sidecar = yaml.safe_load(handle)
        assert sidecar["entities"]["site"]["links"]["A"]["target_id"] == 11
        assert sidecar["entities"]["site"]["links"]["B"]["target_id"] == 99
        assert sidecar["entities"]["site"]["links"]["B"]["source"] == "import"

    async def test_changed_affected_key_returns_409_with_keys(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        changed_entity = dict(_RETRY_SITE_ENTITY)
        changed_entity["values"] = [[1, 99, "A"], [2, 20, "B"]]
        await _create_retry_project(authorized_client, changed_entity)
        _write_bare_sidecar(tmp_path)

        response = await authorized_client.patch(_retry_url(), json=_pending_payload())

        assert response.status_code == 409
        body = response.json()["detail"]
        assert body["context"]["changed_keys"] == ["A"]
        with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", encoding="utf-8") as handle:
            sidecar = yaml.safe_load(handle)
        assert sidecar["entities"]["site"]["links"] == {}

    async def test_body_path_mismatch_returns_422(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_retry_project(authorized_client)
        _write_bare_sidecar(tmp_path)

        response = await authorized_client.patch(_retry_url("other"), json=_pending_payload())

        assert response.status_code == 422

    async def test_malformed_payload_returns_422(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        await _create_retry_project(authorized_client)
        _write_bare_sidecar(tmp_path)

        payload = _pending_payload()
        payload["operations"] = [{"op": "upsert", "key": "A", "expected_row_present": True, "expected_saved_id": 11}]
        response = await authorized_client.patch(_retry_url(), json=payload)

        assert response.status_code == 422

    async def test_non_fixed_entity_returns_error_without_writing(self, tmp_path: Path, monkeypatch, authorized_client) -> None:
        monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
        entity = {"type": "entity", "keys": ["site_code"], "columns": ["name"]}
        await _create_retry_project(authorized_client, entity)
        _write_bare_sidecar(tmp_path)

        response = await authorized_client.patch(_retry_url(), json=_pending_payload())

        assert response.status_code in (400, 409)
        with open(tmp_path / "test_project" / "shapeshifter.mapping.yml", encoding="utf-8") as handle:
            sidecar = yaml.safe_load(handle)
        assert sidecar["entities"]["site"]["links"] == {}


async def test_retry_fixed_entity_mapping_requires_authentication(tmp_path: Path, monkeypatch) -> None:
    """The retry route rejects an unauthenticated request before touching any file."""
    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)

    async def anonymous_app(scope, receive, send) -> None:
        await app(scope, receive, send)

    async with AsyncClient(transport=ASGITransport(app=anonymous_app), base_url="http://testserver") as client:
        response = await client.patch(_retry_url(), json=_pending_payload())

    assert response.status_code == 401
