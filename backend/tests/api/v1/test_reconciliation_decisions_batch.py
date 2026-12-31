"""Tests for atomic batch decision saves.

These cover the Phase 2 save contract: first-time accepted and local-only drafts,
one save per batch, source-row change detection, local reference validation, and
repairable legacy catalog entries.
"""

from unittest.mock import AsyncMock, patch

import pytest
import yaml

from backend.app.clients.reconciliation_client import ReconciliationClient
from backend.app.core.config import settings
from backend.app.models.reconciliation import ReconciliationCandidate, ReconciliationQueryResult
from backend.app.services import project_service, validation_service, yaml_service
from backend.app.services.reconciliation.candidate_cache import CandidateCache
from backend.app.services.reconciliation.mapping_manager import EntityMappingManager
from backend.app.services.reconciliation.service import ReconciliationService
from src.reconciliation import model as core
from src.target_model.models import TargetModel


def _reset_services() -> None:
    project_service._project_service = None
    validation_service._validation_service = None
    yaml_service._yaml_service = None


async def _create_project(client, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "batch",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": {
                "site": {
                    "type": "fixed",
                    "public_id": "site_id",
                    "keys": ["site_code"],
                    "columns": ["system_id", "site_id", "site_code", "site_name"],
                    "values": [[1, None, "A", "Same"], [2, None, "B", "Same"]],
                }
            },
        },
    )
    assert response.status_code == 201, response.text


def _catalog_path(tmp_path):
    return tmp_path / "batch" / "shapeshifter.reconciliation.yml"


def _write_catalog(tmp_path, mapping: list[dict] | None = None, version: str = "3.0") -> None:
    catalog = {
        "version": version,
        "service_url": "http://localhost:8000",
        "entities": {
            "site": {
                "site_name": {
                    "remote": {"service_type": "site"},
                    "mapping": mapping or [],
                }
            }
        },
    }
    _catalog_path(tmp_path).write_text(yaml.safe_dump(catalog, sort_keys=False), encoding="utf-8")


def _write_sidecar(tmp_path, links: dict[str, dict]) -> None:
    sidecar = {
        "version": "2.0",
        "metadata": {
            "project": "batch",
            "created_at": "2026-06-15T00:00:00Z",
            "updated_at": "2026-06-15T00:00:00Z",
        },
        "entities": {
            "site": {
                "local_key": "site_code",
                "public_id": "site_id",
                "entity_type": "primary",
                "links": links,
                "local_only_approvals": {},
            }
        },
    }
    (tmp_path / "batch" / "shapeshifter.mapping.yml").write_text(yaml.safe_dump(sidecar, sort_keys=False), encoding="utf-8")


def _accepted_draft(key: str = "A", target_id: int = 101, candidate_id: str | None = None, **extra) -> dict:
    return {
        "local_key_value": key,
        "displayed_values": {"site_name": "Same"},
        "status": "accepted",
        "target_id": target_id,
        "candidate_id": candidate_id or f"https://w3id.org/sead/id/site/{target_id}",
        **extra,
    }


def _local_only_draft(key: str = "B", **extra) -> dict:
    return {
        "local_key_value": key,
        "displayed_values": {"site_name": "Same"},
        "status": "local-only",
        "notes": "No SEAD match",
        **extra,
    }


def _rejected_draft(key: str = "B", **extra) -> dict:
    return {
        "local_key_value": key,
        "displayed_values": {"site_name": "Same"},
        "status": "rejected",
        **extra,
    }


def _accepted_entry(key: str = "A", **extra) -> dict:
    return {
        "local_key_value": key,
        "source_value": "Same",
        "status": "accepted",
        "target_id": 101,
        "candidate_id": "https://w3id.org/sead/id/site/101",
        "confidence": 0.9,
        "notes": "Earlier note",
        "created_at": "2024-01-01T00:00:00+00:00",
        "created_by": "system",
        **extra,
    }


def _read_decisions(tmp_path) -> dict[str, dict]:
    catalog = yaml.safe_load(_catalog_path(tmp_path).read_text(encoding="utf-8"))
    return {item["local_key_value"]: item for item in catalog["entities"]["site"]["site_name"]["mapping"]}


class TestDecisionBatchRoutes:
    """Route tests for POST /reconciliation/{entity}/{field}/decisions."""

    def setup_method(self) -> None:
        _reset_services()

    def teardown_method(self) -> None:
        _reset_services()

    async def test_batch_saves_first_time_accepted_and_local_only_decisions(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(path, json={"drafts": [_accepted_draft("A"), _local_only_draft("B")]})

        assert response.status_code == 200, response.text
        body = response.json()
        assert [item["local_key_value"] for item in body["saved"]] == ["A", "B"]
        assert [item["status"] for item in body["saved"]] == ["accepted", "local-only"]
        assert body["saved"][0]["candidate_id"] == "https://w3id.org/sead/id/site/101"
        assert body["saved"][0]["last_modified"]
        assert body["counts"] == {
            "saved": 2,
            "accepted": 1,
            "local_only": 1,
            "rejected": 0,
            "grouped": 0,
            "ungrouped": 0,
            "specification": {"accepted": 1, "local_only": 1, "proposed": 0, "rejected": 0, "total": 2, "grouped": 0},
        }
        decisions = _read_decisions(tmp_path)
        assert decisions["A"]["status"] == "accepted"
        assert decisions["A"]["source_value"] == "Same"
        assert decisions["A"]["created_by"] == "user"
        assert decisions["B"]["status"] == "local-only"
        assert "candidate_id" not in decisions["B"]

    async def test_batch_rejects_changed_rows_and_leaves_the_catalog_unchanged(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(
            path,
            json={"drafts": [_accepted_draft("A", displayed_values={"site_name": "Different"})]},
        )

        assert response.status_code == 400, response.text
        detail = response.json()["detail"]
        assert detail["issues"][0]["local_key_value"] == "A"
        assert detail["issues"][0]["field"] == "site_name"
        assert detail["issues"][0]["code"] == "row_changed"
        assert _catalog_path(tmp_path).read_bytes() == original

    async def test_batch_rejects_duplicate_and_missing_rows(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(
            path,
            json={"drafts": [_accepted_draft("A"), _accepted_draft("A"), _local_only_draft("Z")]},
        )

        assert response.status_code == 400, response.text
        codes = {(issue["local_key_value"], issue["code"]) for issue in response.json()["detail"]["issues"]}
        assert ("A", "duplicate_draft") in codes
        assert ("Z", "row_not_found") in codes
        assert _catalog_path(tmp_path).read_bytes() == original

    async def test_batch_reports_every_invalid_reference(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(
            path,
            json={
                "drafts": [
                    _accepted_draft("A", target_id=-1, candidate_id="https://w3id.org/sead/id/site/-1"),
                    _accepted_draft("B", target_id=101, candidate_id="https://w3id.org/sead/id/location/101"),
                ]
            },
        )

        assert response.status_code == 400, response.text
        issues = response.json()["detail"]["issues"]
        assert {issue["local_key_value"] for issue in issues} == {"A", "B"}
        assert {issue["code"] for issue in issues} == {"invalid_reference"}
        assert _catalog_path(tmp_path).read_bytes() == original

    async def test_batch_accepts_target_id_zero(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)

        response = await authorized_client.post(
            "/api/v1/projects/batch/reconciliation/site/site_name/decisions",
            json={"drafts": [_accepted_draft("A", target_id=0)]},
        )

        assert response.status_code == 200, response.text
        assert "target_id: 0" in _catalog_path(tmp_path).read_text(encoding="utf-8")

    async def test_batch_returns_404_for_unknown_specification(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)

        response = await authorized_client.post(
            "/api/v1/projects/batch/reconciliation/site/site_name/decisions",
            json={"drafts": [_accepted_draft("A")]},
        )

        assert response.status_code == 404

    async def test_batch_rejects_empty_and_blank_drafts(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        empty = await authorized_client.post(path, json={"drafts": []})
        assert empty.status_code == 400, empty.text
        assert empty.json()["detail"]["issues"][0]["code"] == "invalid_draft"

        blank = await authorized_client.post(path, json={"drafts": [_local_only_draft("")]})
        assert blank.status_code == 400, blank.text
        assert blank.json()["detail"]["issues"][0]["code"] == "invalid_draft"
        assert _catalog_path(tmp_path).read_bytes() == original

    async def test_batch_preserves_existing_decision_metadata(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(
            tmp_path,
            [
                {
                    "local_key_value": "A",
                    "source_value": "Same",
                    "status": "proposed",
                    "created_at": "2024-01-01T00:00:00+00:00",
                    "created_by": "system",
                }
            ],
        )
        cache = CandidateCache(tmp_path / "batch" / ".cache" / "candidates")
        cache.replace("site", "site_name", {"A": [core.ResolutionCandidate(id="https://w3id.org/sead/id/site/101", name="Same", score=90)]})
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(path, json={"drafts": [_accepted_draft("A")]})

        assert response.status_code == 200, response.text
        decision = _read_decisions(tmp_path)["A"]
        assert decision["created_at"] == "2024-01-01T00:00:00+00:00"
        assert decision["created_by"] == "system"
        assert "candidates" not in decision
        assert decision["confidence"] == pytest.approx(0.9)
        assert decision["last_modified"]

    async def test_batch_takes_confidence_from_the_cache_for_a_row_without_an_entry(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        cache = CandidateCache(tmp_path / "batch" / ".cache" / "candidates")
        cache.replace("site", "site_name", {"A": [core.ResolutionCandidate(id="https://w3id.org/sead/id/site/101", name="Same", score=90)]})
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(path, json={"drafts": [_accepted_draft("A")]})

        assert response.status_code == 200, response.text
        assert _read_decisions(tmp_path)["A"]["confidence"] == pytest.approx(0.9)
        assert _read_decisions(tmp_path)["A"]["source_value"] == "Same"

    async def test_batch_rejects_local_only_over_a_protected_manual_link(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        _write_sidecar(
            tmp_path,
            {"A": {"target_id": 999, "source": "manual", "created_at": "2026-06-15T00:00:00Z", "created_by": "operator"}},
        )
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(path, json={"drafts": [_local_only_draft("A")]})

        assert response.status_code == 400, response.text
        assert response.json()["detail"]["issues"][0]["code"] == "protected_link"
        assert _catalog_path(tmp_path).read_bytes() == original

    async def test_batch_saves_once_and_leaves_the_catalog_on_write_failure(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"
        saves: list[str] = []
        original_save = EntityMappingManager.save_catalog

        def counting_save(self, project_name, catalog, filename=None):
            saves.append(project_name)
            return original_save(self, project_name, catalog, filename)

        with patch.object(EntityMappingManager, "save_catalog", counting_save):
            response = await authorized_client.post(path, json={"drafts": [_accepted_draft("A"), _local_only_draft("B")]})

        assert response.status_code == 200, response.text
        assert saves == ["batch"]

        after_first_batch = _catalog_path(tmp_path).read_bytes()

        def failing_save(self, project_name, catalog, filename=None):
            raise OSError("catalog write failed")

        with patch.object(EntityMappingManager, "save_catalog", failing_save):
            failed = await authorized_client.post(path, json={"drafts": [_accepted_draft("A")]})

        assert failed.status_code == 500, failed.text
        assert _catalog_path(tmp_path).read_bytes() == after_first_batch

    async def test_batch_runs_its_catalog_write_under_the_project_lock(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"
        lock = project_service.ProjectService._get_lock("batch")
        observed: list[bool] = []
        original_save = EntityMappingManager.save_catalog

        def locked_save(self, project_name, catalog, filename=None):
            observed.append(lock.locked())
            return original_save(self, project_name, catalog, filename)

        with patch.object(EntityMappingManager, "save_catalog", locked_save):
            response = await authorized_client.post(path, json={"drafts": [_accepted_draft("A")]})

        assert response.status_code == 200, response.text
        assert observed == [True]

    async def test_batch_saves_rejected_with_accepted_and_local_only_decisions(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path, [_accepted_entry("A")])
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(path, json={"drafts": [_rejected_draft("A")]})

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["saved"][0]["status"] == "rejected"
        assert body["saved"][0]["target_id"] is None
        assert body["saved"][0]["notes"] == "Earlier note"
        assert body["counts"]["rejected"] == 1
        assert body["counts"]["accepted"] == body["counts"]["local_only"] == 0
        assert body["counts"]["specification"]["rejected"] == 1
        decision = _read_decisions(tmp_path)["A"]
        assert decision["status"] == "rejected"
        assert decision.get("target_id") is None
        assert decision.get("candidate_id") is None
        assert decision.get("confidence") is None
        assert decision["notes"] == "Earlier note"
        assert decision["created_at"] == "2024-01-01T00:00:00+00:00"
        assert decision["created_by"] == "system"

    async def test_batch_saves_all_three_statuses_in_one_write(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        response = await authorized_client.put(
            "/api/v1/projects/batch/entities/site",
            json={
                "entity_data": {
                    "type": "fixed",
                    "public_id": "site_id",
                    "keys": ["site_code"],
                    "columns": ["system_id", "site_id", "site_code", "site_name"],
                    "values": [[1, None, "A", "Same"], [2, None, "B", "Same"], [3, None, "C", "Same"]],
                }
            },
        )
        assert response.status_code == 200, response.text
        _write_catalog(tmp_path)
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(
            path, json={"drafts": [_rejected_draft("A", notes="Wrong place"), _accepted_draft("B"), _local_only_draft("C")]}
        )

        assert response.status_code == 200, response.text
        counts = response.json()["counts"]
        assert (counts["saved"], counts["accepted"], counts["local_only"], counts["rejected"]) == (3, 1, 1, 1)
        decisions = _read_decisions(tmp_path)
        assert [decisions[key]["status"] for key in "ABC"] == ["rejected", "accepted", "local-only"]
        assert decisions["A"]["notes"] == "Wrong place"

    @pytest.mark.parametrize(
        "extra, field",
        [
            ({"target_id": 101}, "target_id"),
            ({"candidate_id": "https://w3id.org/sead/id/site/101"}, "candidate_id"),
            ({"curated_values": {"site_name": "New"}}, "curated_values"),
        ],
    )
    async def test_batch_rejects_an_invalid_rejected_draft_and_saves_nothing(
        self, extra, field, authorized_client, tmp_path, monkeypatch
    ) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        response = await authorized_client.post(path, json={"drafts": [_accepted_draft("A"), _rejected_draft("B", **extra)]})

        assert response.status_code == 400, response.text
        issues = response.json()["detail"]["issues"]
        assert [(issue["local_key_value"], issue["field"], issue["code"]) for issue in issues] == [("B", field, "invalid_draft")]
        assert _catalog_path(tmp_path).read_bytes() == original

    async def test_batch_rejected_needs_confirmation_to_discard_curated_values(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        curated = {"site_name": "Curated"}
        _write_catalog(
            tmp_path,
            [{"local_key_value": "A", "source_value": "Same", "status": "local-only", "curated_values": curated}],
            version="3.1",
        )
        original = _catalog_path(tmp_path).read_bytes()
        path = "/api/v1/projects/batch/reconciliation/site/site_name/decisions"

        unconfirmed = await authorized_client.post(path, json={"drafts": [_rejected_draft("A")]})

        assert unconfirmed.status_code == 400, unconfirmed.text
        assert unconfirmed.json()["detail"]["issues"][0]["code"] == "confirmation_required"
        assert _catalog_path(tmp_path).read_bytes() == original

        confirmed = await authorized_client.post(path, json={"drafts": [_rejected_draft("A", expected_curated_values=curated)]})

        assert confirmed.status_code == 200, confirmed.text
        decision = _read_decisions(tmp_path)["A"]
        assert decision["status"] == "rejected"
        assert not decision.get("curated_values")


_COLOUR_PATH = "/api/v1/projects/groups/reconciliation/colour/colour_name"


def _colour_model(role: str = "classifier") -> TargetModel:
    return TargetModel.model_validate(
        {
            "model": {"name": "test", "version": "1.0"},
            "entities": {
                "method": {"public_id": "method_id", "columns": {"method_id": {"type": "integer"}}},
                "colour": {
                    "role": role,
                    "public_id": "colour_id",
                    "columns": {"colour_name": {"type": "string"}, "method_id": {"type": "integer"}},
                    "foreign_keys": [{"entity": "method"}],
                },
            },
        }
    )


async def _create_colour_project(client, tmp_path, monkeypatch, values: list[list] | None = None) -> None:
    """Creates a project whose colour rows A-C use method 1 and row D uses method 2."""
    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
    rows = values or [[1, None, "A", "Red", 1], [2, None, "B", "Reddish", 1], [3, None, "C", "Rd", 1], [4, None, "D", "Red", 2]]
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "groups",
            "data_provider_code": "test-provider",
            "provider_schema": "schema-one",
            "entities": {
                "colour": {
                    "type": "fixed",
                    "public_id": "colour_id",
                    "keys": ["colour_code"],
                    "columns": ["system_id", "colour_id", "colour_code", "colour_name", "method_id"],
                    "values": rows,
                }
            },
        },
    )
    assert response.status_code == 201, response.text


def _colour_catalog_path(tmp_path):
    return tmp_path / "groups" / "shapeshifter.reconciliation.yml"


def _write_colour_catalog(tmp_path, mapping: list[dict] | None = None, groups: dict | None = None) -> None:
    spec = {"remote": {"service_type": "colour"}, "mapping": mapping or []}
    if groups:
        spec["groups"] = groups
    curated = any(item.get("curated_values") for item in mapping or [])
    catalog = {
        "version": "3.2" if groups else "3.1" if curated else "3.0",
        "service_url": "http://localhost:8000",
        "entities": {"colour": {"colour_name": spec}},
    }
    _colour_catalog_path(tmp_path).write_text(yaml.safe_dump(catalog, sort_keys=False), encoding="utf-8")


def _read_colour_spec(tmp_path) -> dict:
    return yaml.safe_load(_colour_catalog_path(tmp_path).read_text(encoding="utf-8"))["entities"]["colour"]["colour_name"]


def _entry(key: str, status: str, **extra) -> dict:
    entry = {"local_key_value": key, "source_value": key, "status": status, **extra}
    if status == "accepted":
        entry |= {"target_id": 101, "candidate_id": "https://w3id.org/sead/id/colour/101"}
    return entry


def _grouped(key: str, parent: str = "A", **extra) -> dict:
    return {"local_key_value": key, "status": "grouped", "parent_key": parent, "displayed_values": {"method_id": 1}, **extra}


def _ungrouped(key: str, parent: str = "A") -> dict:
    return {"local_key_value": key, "status": "ungrouped", "parent_key": parent}


class TestDecisionBatchGroups:
    """Grouping and ungrouping through the batch save."""

    @pytest.fixture(autouse=True)
    def colour_target_model(self):
        _reset_services()
        with patch.object(ReconciliationService, "_resolve_curation_target_model", return_value=_colour_model()):
            yield
        _reset_services()

    async def _save(self, client, *drafts: dict):
        return await client.post(f"{_COLOUR_PATH}/decisions", json={"drafts": list(drafts)})

    @pytest.mark.parametrize("mapping", [[], [_entry("A", "accepted")], [_entry("A", "local-only")]])
    async def test_groups_under_undecided_accepted_and_new_parents(self, authorized_client, tmp_path, monkeypatch, mapping) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, mapping)

        response = await self._save(authorized_client, _grouped("B"), _grouped("C"))

        assert response.status_code == 200, response.text
        body = response.json()
        assert [(item["local_key_value"], item["status"], item["parent_key"]) for item in body["saved"]] == [
            ("B", "grouped", "A"),
            ("C", "grouped", "A"),
        ]
        assert body["counts"]["grouped"] == 2
        assert body["counts"]["specification"]["grouped"] == 2
        assert body["counts"]["specification"]["total"] == len(mapping)
        spec = _read_colour_spec(tmp_path)
        assert spec["groups"] == {"A": ["B", "C"]}
        assert [item["local_key_value"] for item in spec["mapping"]] == [item["local_key_value"] for item in mapping]

        preview = await authorized_client.get(f"{_COLOUR_PATH}/preview")
        rows = {row["local_key_value"]: row for row in preview.json()}
        assert rows["A"]["group_child_keys"] == ["B", "C"]
        assert rows["A"]["parent_key"] is None
        assert (rows["B"]["parent_key"], rows["B"]["group_child_keys"], rows["B"]["status"]) == ("A", [], None)

    async def test_grouping_removes_the_entry_and_reports_its_notes(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, [_entry("B", "accepted", notes="Check the shade")])

        response = await self._save(authorized_client, _grouped("B"))

        assert response.status_code == 200, response.text
        assert response.json()["saved"][0]["dropped_notes"] == "Check the shade"
        assert _read_colour_spec(tmp_path)["mapping"] == []

    async def test_ungroup_leaves_the_row_undecided_and_restores_the_old_version(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        curated = {"colour_name": "Curated"}
        _write_colour_catalog(tmp_path, [_entry("A", "local-only", curated_values=curated)], {"A": ["B", "gone"]})

        response = await self._save(authorized_client, _ungrouped("B"), _ungrouped("gone"))

        assert response.status_code == 200, response.text
        assert response.json()["counts"]["ungrouped"] == 2
        catalog = yaml.safe_load(_colour_catalog_path(tmp_path).read_text(encoding="utf-8"))
        assert catalog["version"] == "3.1"
        spec = catalog["entities"]["colour"]["colour_name"]
        assert "groups" not in spec
        assert [(item["local_key_value"], item["curated_values"]) for item in spec["mapping"]] == [("A", curated)]

    async def test_ungroup_requires_the_current_parent(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups={"A": ["B"]})
        original = _colour_catalog_path(tmp_path).read_bytes()

        response = await self._save(authorized_client, _ungrouped("B", "C"))

        assert response.status_code == 400, response.text
        assert response.json()["detail"]["issues"][0]["code"] == "not_grouped"
        assert _colour_catalog_path(tmp_path).read_bytes() == original

    @pytest.mark.parametrize("groups", [None, {"A": ["B"]}])
    async def test_different_foreign_keys_cannot_be_grouped(self, authorized_client, tmp_path, monkeypatch, groups) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups=groups)
        original = _colour_catalog_path(tmp_path).read_bytes()

        response = await self._save(authorized_client, _grouped("D", displayed_values={"method_id": 2}))

        assert response.status_code == 400, response.text
        issue = response.json()["detail"]["issues"][0]
        assert (issue["code"], issue["field"]) == ("foreign_key_mismatch", "method_id")
        assert "'method_id'" in issue["message"] and "'D'" in issue["message"]
        assert _colour_catalog_path(tmp_path).read_bytes() == original

    async def test_existing_member_missing_from_the_source_blocks_more_children(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups={"A": ["gone"]})
        original = _colour_catalog_path(tmp_path).read_bytes()

        response = await self._save(authorized_client, _grouped("B"))

        assert response.status_code == 400, response.text
        issue = response.json()["detail"]["issues"][0]
        assert (issue["code"], issue["local_key_value"]) == ("group_member_unavailable", "gone")
        assert _colour_catalog_path(tmp_path).read_bytes() == original
        preview = await authorized_client.get(f"{_COLOUR_PATH}/preview")
        parent = next(row for row in preview.json() if row["local_key_value"] == "A")
        assert parent["group_child_keys"] == ["gone"]

    @pytest.mark.parametrize(
        "drafts, code",
        [
            ([_grouped("C", "B")], "group_conflict"),
            ([_grouped("A", "C")], "group_conflict"),
            ([_grouped("B", "C")], "group_conflict"),
            ([_grouped("C", "C")], "group_conflict"),
            ([_grouped("C", "D"), _grouped("D", "A", displayed_values={})], "group_conflict"),
            ([_grouped("C", "missing")], "row_not_found"),
            ([_grouped("missing", "A")], "row_not_found"),
            ([_grouped("C", displayed_values={"method_id": 9})], "row_changed"),
            ([_grouped("C", notes="x")], "invalid_draft"),
            ([_grouped("C", target_id=1)], "invalid_draft"),
            ([_grouped("C", parent_key=None)], "invalid_draft"),
            ([{"local_key_value": "C", "status": "rejected", "parent_key": "A"}], "invalid_draft"),
            ([{"local_key_value": "B", "status": "local-only"}], "group_conflict"),
            ([{"local_key_value": "A", "status": "rejected"}], "group_conflict"),
            ([_grouped("D", "C", displayed_values={}), {"local_key_value": "C", "status": "rejected"}], "group_conflict"),
        ],
    )
    async def test_invalid_group_batches_change_nothing(self, authorized_client, tmp_path, monkeypatch, drafts, code) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups={"A": ["B"]})
        original = _colour_catalog_path(tmp_path).read_bytes()

        response = await self._save(authorized_client, *drafts)

        assert response.status_code == 400, response.text
        assert code in [issue["code"] for issue in response.json()["detail"]["issues"]]
        assert _colour_catalog_path(tmp_path).read_bytes() == original

    async def test_ungrouping_every_child_allows_rejecting_the_parent(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups={"A": ["B"]})

        response = await self._save(authorized_client, {"local_key_value": "A", "status": "rejected"}, _ungrouped("B"))

        assert response.status_code == 200, response.text
        assert [item["local_key_value"] for item in response.json()["saved"]] == ["A", "B"]

    async def test_curated_child_needs_confirmation(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        curated = {"colour_name": "Curated"}
        _write_colour_catalog(tmp_path, [_entry("B", "local-only", curated_values=curated)])
        original = _colour_catalog_path(tmp_path).read_bytes()

        for draft, code in [
            (_grouped("B"), "confirmation_required"),
            (_grouped("B", expected_curated_values={"colour_name": "Older"}), "stale_confirmation"),
        ]:
            response = await self._save(authorized_client, draft)
            assert response.status_code == 400, response.text
            assert response.json()["detail"]["issues"][0]["code"] == code
            assert _colour_catalog_path(tmp_path).read_bytes() == original

        confirmed = await self._save(authorized_client, _grouped("B", expected_curated_values=curated))

        assert confirmed.status_code == 200, confirmed.text
        assert _read_colour_spec(tmp_path)["mapping"] == []

    @pytest.mark.parametrize("model, reason", [(_colour_model("fact"), "role 'fact'"), (None, "target model")])
    async def test_grouping_is_rejected_unless_the_entity_is_a_classifier(
        self, authorized_client, tmp_path, monkeypatch, model, reason
    ) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path)
        original = _colour_catalog_path(tmp_path).read_bytes()

        with patch.object(ReconciliationService, "_resolve_curation_target_model", return_value=model):
            response = await self._save(authorized_client, _grouped("B"))
            options = await authorized_client.get(f"{_COLOUR_PATH}/curation-options")

        assert response.status_code == 400, response.text
        issue = response.json()["detail"]["issues"][0]
        assert issue["code"] == "grouping_unavailable" and reason in issue["message"]
        assert options.json()["grouping_available"] is False
        assert reason in options.json()["grouping_unavailable_reason"]
        assert options.json()["group_foreign_key_columns"] == []
        assert _colour_catalog_path(tmp_path).read_bytes() == original

    async def test_curation_options_report_grouping_for_a_classifier(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path)

        options = (await authorized_client.get(f"{_COLOUR_PATH}/curation-options")).json()

        assert options["grouping_available"] is True
        assert options["grouping_unavailable_reason"] is None
        assert options["group_foreign_key_columns"] == ["method_id"]

    async def test_single_writes_cannot_break_a_group(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, [_entry("A", "local-only")], {"A": ["B"]})
        original = _colour_catalog_path(tmp_path).read_bytes()

        child = await authorized_client.post(f"{_COLOUR_PATH}/mapping", json={"local_key_value": "B", "status": "local-only"})
        parent = await authorized_client.post(f"{_COLOUR_PATH}/mapping", json={"local_key_value": "A", "status": "rejected"})
        unmatched = await authorized_client.post(f"{_COLOUR_PATH}/mark-unmatched", params={"local_key_value": "B"})
        deleted = await authorized_client.delete(f"{_COLOUR_PATH}/mapping", params={"local_key_value": "A"})
        missing = await authorized_client.delete(f"{_COLOUR_PATH}/mapping", params={"local_key_value": "B"})

        assert child.status_code == 400 and "ungroup this row first" in child.text
        assert parent.status_code == 400 and "ungroup them" in parent.text
        assert unmatched.status_code == 400, unmatched.text
        assert deleted.status_code == 409 and "ungroup" in deleted.text, deleted.text
        assert missing.status_code == 404, missing.text
        assert _colour_catalog_path(tmp_path).read_bytes() == original

    async def test_whole_catalog_writes_cannot_change_groups(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups={"A": ["B"]})
        original = _colour_catalog_path(tmp_path).read_bytes()
        catalog = yaml.safe_load(original)
        catalog["entities"]["colour"]["colour_name"]["groups"] = {"A": ["C"]}
        base = "/api/v1/projects/groups/reconciliation"

        replaced = await authorized_client.put(f"{base}/raw", content=yaml.safe_dump(catalog), headers={"content-type": "text/plain"})
        created = await authorized_client.post(
            f"{base}/mapping-registry",
            json={
                "entity_name": "colour",
                "target_field": "colour_code",
                "spec": {"remote": {"service_type": "colour"}, "groups": {"A": ["B"]}},
            },
        )

        assert replaced.status_code == 400 and "groups" in replaced.text, replaced.text
        assert created.status_code == 400 and "groups" in created.text, created.text
        assert _colour_catalog_path(tmp_path).read_bytes() == original

    async def test_candidate_search_leaves_children_alone(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, [_entry("C", "proposed", notes="Keep")], {"A": ["B"]})
        candidate = ReconciliationCandidate(id="https://w3id.org/sead/id/colour/7", name="Red", score=90)
        cache = CandidateCache(tmp_path / "groups" / ".cache" / "candidates")
        cache.replace("colour", "colour_name", {"B": [core.ResolutionCandidate(id=candidate.id, name="Red")]})
        searched: list[str] = []

        async def reconcile(queries):
            searched.extend(query.query for query in queries.values())
            return {query_id: ReconciliationQueryResult(candidates=[candidate]) for query_id in queries}

        with patch.object(ReconciliationClient, "reconcile_batch", new=AsyncMock(side_effect=reconcile)):
            with patch.object(ReconciliationService, "ensure_reconciliation_eligibility", new=AsyncMock()):
                response = await authorized_client.post(f"{_COLOUR_PATH}/auto-reconcile-sync")

        assert response.status_code == 200, response.text
        assert sorted(searched) == ["Rd", "Red", "Red"]
        assert response.json()["proposed"] == 3
        assert "B" not in response.json()["candidates"]
        spec = _read_colour_spec(tmp_path)
        assert spec["groups"] == {"A": ["B"]}
        assert [(item["local_key_value"], item["notes"]) for item in spec["mapping"]] == [("C", "Keep")]
        preview = (await authorized_client.get(f"{_COLOUR_PATH}/preview")).json()
        child = next(row for row in preview if row["local_key_value"] == "B")
        assert (child["status"], child["target_id"], child["candidate_id"]) == (None, None, None)
        assert [item["id"] for item in child["candidates"]] == [candidate.id]

    async def test_deleting_a_specification_removes_its_aliases(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_colour_project(authorized_client, tmp_path, monkeypatch)
        _write_colour_catalog(tmp_path, groups={"A": ["B"]})
        sidecar_path = tmp_path / "groups" / "shapeshifter.mapping.yml"
        owner = {"entity_name": "colour", "target_field": "colour_name"}
        other = {"entity_name": "colour", "target_field": "colour_code"}
        sidecar_path.write_text(
            yaml.safe_dump(
                {
                    "version": "2.2",
                    "metadata": {"project": "groups", "created_at": "2026-06-15T00:00:00Z", "updated_at": "2026-06-15T00:00:00Z"},
                    "entities": {
                        "colour": {
                            "local_key": "colour_code",
                            "public_id": "colour_id",
                            "aliases": {"B": {"parent_key": "A", "owner": owner}, "D": {"parent_key": "A", "owner": other}},
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

        response = await authorized_client.delete("/api/v1/projects/groups/reconciliation/mapping-registry/colour/colour_name?force=true")

        assert response.status_code == 200, response.text
        assert list(yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))["entities"]["colour"]["aliases"]) == ["D"]
