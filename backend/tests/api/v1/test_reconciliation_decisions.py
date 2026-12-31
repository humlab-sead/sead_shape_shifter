"""Tests for keyed reconciliation review actions."""

import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import yaml

from backend.app.clients.reconciliation_client import ReconciliationClient
from backend.app.core.config import settings
from backend.app.core.operation_manager import OperationStatus, operation_manager
from backend.app.models.reconciliation import AutoReconcileResult, CandidateVerificationResult, ReconciliationCandidate
from backend.app.services import project_service, validation_service, yaml_service
from backend.app.services.reconciliation.candidate_cache import CachedSearchResult, CandidateCache
from backend.app.services.reconciliation.service import ReconciliationService, ResolvedSourceRows
from src.reconciliation import model as core


def _reset_services() -> None:
    project_service._project_service = None
    validation_service._validation_service = None
    yaml_service._yaml_service = None


async def _create_project(client, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "PROJECTS_DIR", tmp_path)
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "review",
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


def _write_catalog(tmp_path) -> None:
    """Writes a catalog with proposed rows "A" and "B", and caches four candidates for "A"."""
    catalog = {
        "version": "3.0",
        "service_url": "http://localhost:8000",
        "entities": {
            "site": {
                "site_name": {
                    "remote": {"service_type": "site"},
                    "mapping": [
                        {
                            "local_key_value": key,
                            "source_value": "Same",
                            "status": "proposed",
                            "notes": "Keep these notes" if key == "A" else None,
                        }
                        for key in ("A", "B")
                    ],
                }
            }
        },
    }
    (tmp_path / "review" / "shapeshifter.reconciliation.yml").write_text(yaml.safe_dump(catalog), encoding="utf-8")
    candidates = [
        core.ResolutionCandidate(id=f"https://w3id.org/sead/id/site/{target_id}", name=name, score=score)
        for target_id, name, score in (
            (101, "Same", 82),
            (102, "Score unavailable", None),
            (103, "Zero score", 0),
            (104, "Full score", 100),
        )
    ]
    _candidate_cache(tmp_path).replace("site", "site_name", {"A": candidates})


def _candidate_cache(tmp_path) -> CandidateCache:
    return CandidateCache(tmp_path / "review" / ".cache" / "candidates")


class TestReconciliationDecisionRoutes:
    def setup_method(self) -> None:
        _reset_services()

    def teardown_method(self) -> None:
        _reset_services()

    async def test_duplicate_labels_have_independent_review_actions(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"

        accepted = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": 101,
                "candidate_id": "https://w3id.org/sead/id/site/101",
            },
        )
        assert accepted.status_code == 200, accepted.text
        rejected = await authorized_client.post(f"{path}/mapping", json={"local_key_value": "B", "status": "rejected"})
        assert rejected.status_code == 200, rejected.text
        decisions = rejected.json()["entities"]["site"]["site_name"]["mapping"]
        assert {item["local_key_value"]: (item["status"], item["target_id"], item["candidate_id"]) for item in decisions} == {
            "A": ("accepted", 101, "https://w3id.org/sead/id/site/101"),
            "B": ("rejected", None, None),
        }

        preview = await authorized_client.get(f"{path}/preview")
        assert preview.status_code == 200, preview.text
        preview_rows = {row["local_key_value"]: row for row in preview.json()}
        assert {key: row["status"] for key, row in preview_rows.items()} == {"A": "accepted", "B": "rejected"}
        assert preview_rows["A"]["confidence"] == 0.82
        assert preview_rows["A"]["candidate_id"] == "https://w3id.org/sead/id/site/101"
        assert preview_rows["A"]["notes"] == "Keep these notes"
        assert preview_rows["A"]["candidates"][0]["score"] == 82
        assert preview_rows["B"]["confidence"] is None

        rejected_accepted = await authorized_client.post(f"{path}/mapping", json={"local_key_value": "A", "status": "rejected"})
        assert rejected_accepted.status_code == 200, rejected_accepted.text
        rejected_decision = next(
            item for item in rejected_accepted.json()["entities"]["site"]["site_name"]["mapping"] if item["local_key_value"] == "A"
        )
        assert rejected_decision["candidate_id"] is None

    async def test_mark_unmatched_saves_a_row_without_an_entry(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        catalog_path = tmp_path / "review" / "shapeshifter.reconciliation.yml"
        catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
        catalog["entities"]["site"]["site_name"]["mapping"] = []
        catalog_path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
        path = "/api/v1/projects/review/reconciliation/site/site_name/mark-unmatched"

        saved = await authorized_client.post(path, params={"local_key_value": "B"})
        unknown = await authorized_client.post(path, params={"local_key_value": "missing"})

        assert saved.status_code == 200, saved.text
        decisions = saved.json()["entities"]["site"]["site_name"]["mapping"]
        assert [(item["local_key_value"], item["status"], item["source_value"]) for item in decisions] == [("B", "local-only", "Same")]
        assert unknown.status_code == 400, unknown.text

    async def test_accepting_candidate_without_score_does_not_invent_confidence(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"

        accepted = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": 102,
                "candidate_id": "https://w3id.org/sead/id/site/102",
            },
        )

        assert accepted.status_code == 200, accepted.text
        decisions = accepted.json()["entities"]["site"]["site_name"]["mapping"]
        decision = next(item for item in decisions if item["local_key_value"] == "A")
        assert decision["confidence"] is None
        assert decision["notes"] == "Keep these notes"
        assert "candidates" not in decision
        assert len(_candidate_cache(tmp_path).read("site", "site_name")["A"]) == 4

    async def test_preview_shows_the_same_candidates_after_a_restart(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name/preview"
        before = await authorized_client.get(path)
        assert before.status_code == 200, before.text

        _reset_services()
        after = await authorized_client.get(path)

        assert after.status_code == 200, after.text
        candidates = {row["local_key_value"]: row["candidates"] for row in after.json()}
        assert candidates == {row["local_key_value"]: row["candidates"] for row in before.json()}
        assert [candidate["score"] for candidate in candidates["A"]] == [82, None, 0, 100]
        assert candidates["B"] == []

    @pytest.mark.asyncio
    async def test_preview_returns_translation_without_overwriting_source_columns(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        _candidate_cache(tmp_path).replace_results(
            "site",
            "site_name",
            {"A": CachedSearchResult(translation=core.ResolutionTranslation("sv", "en", ["hearth"]))},
        )
        source = ResolvedSourceRows(
            local_key="site_code",
            rows=[
                {"site_code": "A", "site_name": "härd", "translation": "source translation", "reconciliation_metadata": "source metadata"}
            ],
        )
        with patch.object(ReconciliationService, "get_resolved_source_data", new=AsyncMock(return_value=source)):
            preview = await authorized_client.get("/api/v1/projects/review/reconciliation/site/site_name/preview")

        assert preview.status_code == 200, preview.text
        row = preview.json()[0]
        assert row["translation"] == "source translation"
        assert row["reconciliation_metadata"] == {
            "source_value": "source metadata",
            "translation": {"source_language": "sv", "target_language": "en", "terms": ["hearth"]},
        }

    async def test_alternative_uri_with_same_target_id_does_not_reuse_saved_candidate_confidence(
        self, authorized_client, tmp_path, monkeypatch
    ) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"
        alternative_uri = "https://authority.example.test/site/101"

        accepted = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": 101,
                "candidate_id": alternative_uri,
            },
        )

        assert accepted.status_code == 200, accepted.text
        decision = next(item for item in accepted.json()["entities"]["site"]["site_name"]["mapping"] if item["local_key_value"] == "A")
        assert decision["candidate_id"] == alternative_uri
        assert decision["confidence"] is None

    @pytest.mark.parametrize(("target_id", "expected_confidence"), [(103, 0.0), (104, 1.0)])
    async def test_accepting_candidate_preserves_zero_and_full_scores_as_confidence(
        self, target_id, expected_confidence, authorized_client, tmp_path, monkeypatch
    ) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"

        accepted = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": target_id,
                "candidate_id": f"https://w3id.org/sead/id/site/{target_id}",
            },
        )

        assert accepted.status_code == 200, accepted.text
        decisions = accepted.json()["entities"]["site"]["site_name"]["mapping"]
        decision = next(item for item in decisions if item["local_key_value"] == "A")
        assert decision["confidence"] == expected_confidence

    async def test_label_only_and_invalid_edits_are_rejected(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"
        for payload in (
            {"source_value": "Same", "target_id": 101},
            {"local_key_value": "A", "status": "accepted"},
            {"local_key_value": "A", "status": "rejected", "target_id": 101},
            {"local_key_value": "A", "status": "rejected", "candidate_id": "https://w3id.org/sead/id/site/101"},
        ):
            response = await authorized_client.post(f"{path}/mapping", json=payload)
            assert response.status_code == 422, response.text
        catalog_path = tmp_path / "review" / "shapeshifter.reconciliation.yml"
        original_catalog = catalog_path.read_bytes()
        mismatch = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": 101,
                "candidate_id": "https://w3id.org/sead/id/site/102",
            },
        )
        assert mismatch.status_code == 400, mismatch.text
        assert "does not match" in mismatch.json()["detail"]["message"]
        assert catalog_path.read_bytes() == original_catalog
        unknown = await authorized_client.post(f"{path}/mapping", json={"local_key_value": "X", "status": "local-only"})
        assert unknown.status_code == 400, unknown.text
        old_delete = await authorized_client.delete(f"{path}/mapping", params={"source_value": "Same"})
        assert old_delete.status_code == 422, old_delete.text

    async def test_old_catalog_is_ignored_and_recreated(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        path = tmp_path / "review" / "shapeshifter.reconciliation.yml"
        path.write_text("version: '2.0'\nservice_url: http://localhost\nentities: {site: {site_name: {mapping: []}}}\n", encoding="utf-8")
        original = path.read_bytes()
        response = await authorized_client.get("/api/v1/projects/review/reconciliation")
        assert response.status_code == 200, response.text
        assert response.json()["version"] == "3.0"
        assert response.json()["entities"] == {}
        assert path.read_bytes() == original

        created = await authorized_client.post(
            "/api/v1/projects/review/reconciliation/mapping-registry",
            json={"entity_name": "site", "target_field": "site_name", "spec": {"remote": {"service_type": "site"}}},
        )
        assert created.status_code == 201, created.text
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["version"] == "3.0"

    async def test_invalid_catalogs_return_clear_errors_without_rewriting(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        path = tmp_path / "review" / "shapeshifter.reconciliation.yml"
        for contents, message in (
            ("version: '4.0'\nentities: {}\n", "Unsupported reconciliation catalog version"),
            ("version: [\n", "Malformed reconciliation catalog"),
            ("version: '3.0'\nentities: []\n", "Invalid reconciliation catalog"),
        ):
            path.write_text(contents, encoding="utf-8")
            response = await authorized_client.get("/api/v1/projects/review/reconciliation")
            assert response.status_code == 400, response.text
            assert message in response.json()["detail"]["message"]
            assert path.read_text(encoding="utf-8") == contents

    async def test_export_verifies_an_accepted_candidate(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"
        accepted = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": 101,
                "candidate_id": "https://w3id.org/sead/id/site/101",
            },
        )
        assert accepted.status_code == 200, accepted.text

        with patch.object(
            ReconciliationClient,
            "verify_candidates",
            new=AsyncMock(
                return_value=[
                    CandidateVerificationResult(
                        type="site",
                        id="https://w3id.org/sead/id/site/101",
                        outcome="exists",
                        aggregate_id=101,
                    )
                ]
            ),
        ):
            response = await authorized_client.post(f"{path}/export-to-mapping")

        assert response.status_code == 200, response.text
        assert response.json()["outcomes"] == [{"local_key_value": "A", "outcome": "verified", "reason": None}]
        sidecar = yaml.safe_load((tmp_path / "review" / "shapeshifter.mapping.yml").read_text(encoding="utf-8"))
        assert sidecar["entities"]["site"]["links"]["A"]["verified_at"]

    async def test_sync_and_async_routes_use_keyed_candidate_matching(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        result = AutoReconcileResult(
            proposed=1,
            unmatched=0,
            total=2,
            candidates={"A": [ReconciliationCandidate(id="site/101", name="Same", score=100.0)]},
            errors=[],
        )

        async def run(**kwargs):
            if kwargs["operation_id"]:
                operation_manager.complete_operation(kwargs["operation_id"], "Complete")
            return result

        path = "/api/v1/projects/review/reconciliation/site/site_name"
        with patch.object(ReconciliationService, "auto_reconcile_entity", new=AsyncMock(side_effect=run)) as reconcile:
            sync_response = await authorized_client.post(f"{path}/auto-reconcile-sync")
            async_response = await authorized_client.post(f"{path}/auto-reconcile")
            await asyncio.sleep(0)

        assert sync_response.status_code == 200, sync_response.text
        assert sync_response.json()["proposed"] == 1
        assert sync_response.json()["candidates"]["A"][0]["score"] == 100.0
        assert async_response.status_code == 200, async_response.text
        assert async_response.json()["operation_id"]
        assert reconcile.await_count == 2
        assert all(call.kwargs["entity_mapping"].links[0].local_key_value == "A" for call in reconcile.await_args_list)
        operation_manager.cleanup_operation(async_response.json()["operation_id"])

    async def test_cancelled_async_reconciliation_remains_cancelled(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)

        async def cancel_and_raise(**kwargs):
            assert operation_manager.cancel_operation(kwargs["operation_id"])
            raise RuntimeError("Reconciliation cancelled for site")

        path = "/api/v1/projects/review/reconciliation/site/site_name"
        with patch.object(ReconciliationService, "auto_reconcile_entity", new=AsyncMock(side_effect=cancel_and_raise)):
            response = await authorized_client.post(f"{path}/auto-reconcile")
            operation_id = response.json()["operation_id"]
            await asyncio.sleep(0)

        assert response.status_code == 200, response.text
        progress = operation_manager.get_progress(operation_id)
        assert progress is not None
        assert progress.status == OperationStatus.CANCELLED
        operation_manager.cleanup_operation(operation_id)

    async def test_matching_routes_fail_when_manifest_does_not_support_saved_type(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        catalog_path = tmp_path / "review" / "shapeshifter.reconciliation.yml"
        original_catalog = catalog_path.read_bytes()
        unsupported_manifest = {
            "defaultTypes": [{"id": "site", "name": "Site"}],
            "reconciliation": {"supportedTypes": []},
            "extend": {"property_settings": []},
        }
        path = "/api/v1/projects/review/reconciliation/site/site_name"
        progress = None
        with (
            patch.object(ReconciliationClient, "get_service_manifest", new=AsyncMock(return_value=unsupported_manifest)),
            patch.object(ReconciliationClient, "reconcile_batch", new=AsyncMock()) as reconcile_batch,
        ):
            sync_response = await authorized_client.post(f"{path}/auto-reconcile-sync?threshold=0.8")
            async_response = await authorized_client.post(f"{path}/auto-reconcile?threshold=0.8")
            operation_id = async_response.json()["operation_id"]
            for _ in range(500):  # the background task loads the catalog in a worker thread
                progress = operation_manager.get_progress(operation_id)
                if progress and progress.status == OperationStatus.FAILED:
                    break
                await asyncio.sleep(0.01)

        assert sync_response.status_code == 400
        assert "not supported for reconciliation" in sync_response.json()["detail"]["message"]
        assert async_response.status_code == 200
        assert progress is not None
        assert progress.status == OperationStatus.FAILED
        assert "not supported for reconciliation" in (progress.error or "")
        assert reconcile_batch.await_count == 0
        assert catalog_path.read_bytes() == original_catalog
        operation_manager.cleanup_operation(operation_id)

    async def test_suggestions_block_saved_properties_not_declared_for_type(self, authorized_client, tmp_path, monkeypatch) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        catalog_path = tmp_path / "review" / "shapeshifter.reconciliation.yml"
        catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
        catalog["entities"]["site"]["site_name"]["property_mappings"] = {"old_property": "site_name"}
        catalog_path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
        manifest = {
            "defaultTypes": [{"id": "site", "name": "Site"}],
            "reconciliation": {"supportedTypes": ["site"]},
            "extend": {"property_settings": [{"name": "place_name", "entity_types": ["site"]}]},
        }
        path = "/api/v1/projects/review/reconciliation/site/site_name/suggest?query=Sa"

        with (
            patch.object(ReconciliationClient, "get_service_manifest", new=AsyncMock(return_value=manifest)),
            patch.object(ReconciliationClient, "suggest_entities", new=AsyncMock()) as suggest_entities,
        ):
            response = await authorized_client.get(path)

        assert response.status_code == 400
        assert "old_property" in response.json()["detail"]["message"]
        suggest_entities.assert_not_awaited()

    async def test_matching_routes_return_503_when_manifest_is_unavailable_or_invalid(
        self, authorized_client, tmp_path, monkeypatch
    ) -> None:
        await _create_project(authorized_client, tmp_path, monkeypatch)
        _write_catalog(tmp_path)
        path = "/api/v1/projects/review/reconciliation/site/site_name"

        with (
            patch.object(
                ReconciliationClient,
                "get_service_manifest",
                new=AsyncMock(side_effect=[httpx.ConnectError("service offline"), {}]),
            ),
            patch.object(ReconciliationClient, "reconcile_batch", new=AsyncMock()) as reconcile_batch,
            patch.object(ReconciliationClient, "suggest_entities", new=AsyncMock()) as suggest_entities,
        ):
            suggestion_response = await authorized_client.get(f"{path}/suggest?query=Sa")
            sync_response = await authorized_client.post(f"{path}/auto-reconcile-sync?threshold=0.8")

        assert suggestion_response.status_code == 503
        assert "manifest is unavailable" in suggestion_response.json()["detail"]["message"]
        assert sync_response.status_code == 503
        assert "manifest" in sync_response.json()["detail"]["message"]
        reconcile_batch.assert_not_awaited()
        suggest_entities.assert_not_awaited()

    async def test_preview_reports_invalid_legacy_accepted_references(self, authorized_client, tmp_path, monkeypatch) -> None:
        """Invalid legacy accepted references remain readable and repairable."""
        await _create_project(authorized_client, tmp_path, monkeypatch)
        catalog = {
            "version": "3.0",
            "service_url": "http://localhost:8000",
            "entities": {
                "site": {
                    "site_name": {
                        "remote": {"service_type": "site"},
                        "mapping": [
                            {
                                "local_key_value": "A",
                                "source_value": "Same",
                                "status": "accepted",
                                "target_id": 101,
                                "candidate_id": "",
                            },
                            {
                                "local_key_value": "B",
                                "source_value": "Same",
                                "status": "accepted",
                                "target_id": 101,
                                "candidate_id": "https://w3id.org/sead/id/site/999",
                            },
                        ],
                    }
                }
            },
        }
        (tmp_path / "review" / "shapeshifter.reconciliation.yml").write_text(yaml.safe_dump(catalog), encoding="utf-8")
        path = "/api/v1/projects/review/reconciliation/site/site_name"

        preview = await authorized_client.get(f"{path}/preview")

        assert preview.status_code == 200, preview.text
        rows = {row["local_key_value"]: row for row in preview.json()}
        assert rows["A"]["status"] == "accepted"
        assert any("candidate URI" in message for message in rows["A"]["errors"])
        assert any("does not match" in message for message in rows["B"]["errors"])

        repaired = await authorized_client.post(
            f"{path}/mapping",
            json={
                "local_key_value": "A",
                "status": "accepted",
                "target_id": 101,
                "candidate_id": "https://w3id.org/sead/id/site/101",
            },
        )

        assert repaired.status_code == 200, repaired.text
        repaired_preview = await authorized_client.get(f"{path}/preview")
        repaired_rows = {row["local_key_value"]: row for row in repaired_preview.json()}
        assert repaired_rows["A"]["errors"] == []
        assert any("does not match" in message for message in repaired_rows["B"]["errors"])
