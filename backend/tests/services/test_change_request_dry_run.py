"""Tests for the dry-run stand-in for SIMS, the SEAD checker wrapper and the saved files."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import httpx
import numpy as np
import pandas as pd
import pytest

from backend.app.clients.sims_client import SimsClient
from backend.app.core.config import Settings
from backend.app.models.sims import CapabilitiesResponse, ChangeDetectionRequest, EntityCapabilityResponse
from backend.app.services import change_request_dry_run as dry_run_module
from backend.app.services.change_request_dry_run import (
    DryRunTargetChecker,
    PlaceholderIds,
    SimsDryRunTransport,
    UnexpectedSimsRequestError,
    count_new_identities,
    reserve_dry_run_folder,
    write_request_files,
)
from backend.app.services.ingester_runtime import (
    SeadChangeRequestSimsAdapter,
    use_dry_run_dependencies,
    use_validation_dependencies,
)
from ingesters.sead_change_request.contracts import SimsResolveItem, SubmissionContext, TrustedProjectContext
from ingesters.sead_change_request.input_resolution import TRUSTED_PROJECT_CONTEXT_KEY

FIRST_PLACEHOLDER = -1000000001
SCOPE_NAME = "provider://mal/test-pilot"
TOKEN = "s3cret-token"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch) -> None:
    """Fail the test when a request reaches the transport that uses the network."""

    async def refuse(self, request):  # pylint: disable=unused-argument
        raise AssertionError(f"A dry run must not send {request.method} {request.url}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)


def _transport(*entity_names: str) -> SimsDryRunTransport:
    return SimsDryRunTransport(entity_names or ("site", "sample_group"), PlaceholderIds())


def _client(transport: SimsDryRunTransport, base_url: str = "http://sims.test") -> SimsClient:
    return SimsClient(base_url, contract_caller="shape-shifter", contract_registration_token=TOKEN, transport=transport)


def _adapter(transport: SimsDryRunTransport) -> SeadChangeRequestSimsAdapter:
    return SeadChangeRequestSimsAdapter(
        _client(transport),
        business_keys={"site": ("site_name",), "sample_group": ("group_name",)},
    )


def _context(**overrides: Any) -> SubmissionContext:
    values: dict[str, Any] = {
        "submission_name": "pilot-run",
        "project_name": "pilot",
        "timestamp": datetime(2026, 12, 20, 12, 0),
        "run_id": "run-1",
        "scope_name": SCOPE_NAME,
        **overrides,
    }
    return SubmissionContext(**values)


def _site(name: str, **values: Any) -> SimsResolveItem:
    return SimsResolveItem(entity_name="site", row={"site_name": name}, **values)


class TestPlaceholderIds:
    """The counter for placeholder IDs."""

    def test_counts_down_from_the_first_placeholder(self) -> None:
        ids = PlaceholderIds()

        assert [ids.next_id() for _ in range(3)] == [FIRST_PLACEHOLDER, FIRST_PLACEHOLDER - 1, FIRST_PLACEHOLDER - 2]

    def test_recognizes_only_numbers_it_has_issued(self) -> None:
        ids = PlaceholderIds()
        assert ids.is_placeholder(FIRST_PLACEHOLDER) is False
        issued = ids.next_id()

        assert ids.is_placeholder(issued) is True
        assert ids.is_placeholder(np.int64(issued)) is True
        assert ids.is_placeholder(issued - 1) is False
        for value in (-1, 0, 51, None, pd.NA, float("nan"), float("inf"), True, False, np.bool_(True), str(issued), issued + 0.5):
            assert ids.is_placeholder(value) is False, value

    def test_recognizes_a_placeholder_that_pandas_stored_as_a_float(self) -> None:
        """A row with only numeric columns, or a column with a missing value, holds its integers as floats."""
        ids = PlaceholderIds()
        issued = ids.next_id()
        row = next(pd.DataFrame({"site_id": [issued], "depth": [1.5]}).iterrows())[1]

        assert isinstance(row["site_id"], float)
        assert ids.is_placeholder(row["site_id"]) is True


class TestSimsDryRunTransport:
    """The stand-in's answer to each request the client can send."""

    @pytest.mark.asyncio
    async def test_capabilities_allow_every_entity_and_shared_identities(self) -> None:
        transport = _transport("site", "dataset")

        capabilities = await _client(transport).get_capabilities()

        assert [entity.entity_type for entity in capabilities.entities] == ["site", "dataset"]
        assert all(entity.allocate_new and entity.bind_existing and entity.auto_confirm for entity in capabilities.entities)
        assert capabilities.shared_identity_requests is True

    @pytest.mark.asyncio
    async def test_resolves_new_existing_and_shared_rows_in_one_batch(self) -> None:
        transport = _transport()
        items = [
            _site("New"),
            _site("Known", approved_aggregate_id=700),
            SimsResolveItem(entity_name="sample_group", row={"group_name": "G1"}),
            _site("Alias", shares_identity_with=0),
        ]

        result = await _adapter(transport).resolve_batch(items, _context())

        assert [outcome["target_id"] for outcome in result["outcomes"]] == [
            FIRST_PLACEHOLDER,
            700,
            FIRST_PLACEHOLDER - 1,
            FIRST_PLACEHOLDER,
        ]
        assert [outcome["outcome"] for outcome in result["outcomes"]] == ["new", "matched", "new", "new"]
        uuids = [outcome["tracked_identity_uuid"] for outcome in result["outcomes"]]
        assert all(UUID(value) for value in uuids)
        assert uuids[3] == uuids[0]
        assert len(set(uuids)) == 3
        assert result["binding_set_state"] == "confirmed"

    @pytest.mark.asyncio
    async def test_a_repeated_business_key_gets_the_same_identity(self) -> None:
        transport = _transport()

        result = await _adapter(transport).resolve_batch([_site("A"), _site("B"), _site("A")], _context())

        first, second, third = result["outcomes"]
        assert third["target_id"] == first["target_id"]
        assert third["tracked_identity_uuid"] == first["tracked_identity_uuid"]
        assert second["target_id"] != first["target_id"]

    @pytest.mark.asyncio
    async def test_binding_set_is_confirmed_and_accepts_a_change_request_name(self) -> None:
        transport = _transport()
        adapter = _adapter(transport)
        result = await adapter.resolve_batch([_site("A")], _context())

        assert await adapter.get_binding_set_state(result["binding_set_uuid"]) == "confirmed"
        await adapter.associate_change_request(result["binding_set_uuid"], "20261220_PILOT")

        assert transport.exchanges[-1]["answer"]["change_request_name"] == "20261220_PILOT"
        assert transport.exchanges[-1]["answer"]["binding_set_uuid"] == result["binding_set_uuid"]

    @pytest.mark.asyncio
    async def test_records_each_request_body_and_path_without_headers(self) -> None:
        transport = _transport()

        await _adapter(transport).resolve_batch([_site("A"), _site("Alias", shares_identity_with=0)], _context())

        assert len(transport.exchanges) == 2
        registration, resolve = transport.exchanges[0], transport.exchanges[1]
        assert set(registration) == {"method", "path", "body", "answer"}
        assert (registration["method"], registration["path"]) == ("POST", "/identity/scope-contracts")
        # The client leaves out an empty created_by here, and sends it as null in the resolve request.
        assert registration["body"] == {"scope_name": SCOPE_NAME, "entities": [{"entity_type": "site", "business_keys": ["site_name"]}]}
        assert registration["answer"]["entities"] == [{"entity_type": "site", "business_keys": ["site_name"], "state": "created"}]
        assert resolve["path"] == "/identity/resolve"
        assert resolve["body"]["created_by"] is None
        assert resolve["body"]["run_id"] == "run-1"
        assert "shares_identity_with" not in resolve["body"]["requests"][0]
        assert resolve["body"]["requests"][1]["shares_identity_with"] == 0
        assert TOKEN not in json.dumps(transport.exchanges)
        assert "X-SIMS" not in json.dumps(transport.exchanges)

    @pytest.mark.asyncio
    async def test_answers_when_the_service_url_has_a_path(self) -> None:
        transport = _transport()

        await _client(transport, "http://sims.test/authority").get_capabilities()

        assert transport.exchanges[0]["path"] == "/authority/identity/capabilities"

    @pytest.mark.asyncio
    async def test_unknown_request_stops_with_its_method_and_path(self) -> None:
        transport = _transport()
        client = _client(transport)

        with pytest.raises(UnexpectedSimsRequestError, match="POST /identity/detect-change"):
            await client.detect_change(ChangeDetectionRequest(tracked_identity_uuid=uuid4(), content_hash="x"))
        with pytest.raises(UnexpectedSimsRequestError, match="GET /identity/scopes"):
            await client.list_scopes()

        assert [(entry["path"], entry["answer"]) for entry in transport.exchanges] == [
            ("/identity/detect-change", None),
            ("/identity/scopes", None),
        ]

    @pytest.mark.asyncio
    async def test_unknown_binding_set_and_forward_reference_stop_the_run(self) -> None:
        transport = _transport()

        with pytest.raises(UnexpectedSimsRequestError):
            await _client(transport).get_binding_set(uuid4())
        with pytest.raises(UnexpectedSimsRequestError, match="position 1"):
            await _adapter(transport).resolve_batch([_site("A", shares_identity_with=1), _site("B")], _context())


class _RecordingChecker:
    """Record each SEAD lookup and refuse to use a sequence."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool:
        self.calls.append(("target_id_exists", table_name, public_id_column, target_id))
        return True

    async def target_id_column_type(self, table_name: str, public_id_column: str) -> str | None:
        self.calls.append(("target_id_column_type", table_name, public_id_column))
        return "integer"

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        self.calls.append(("row_exists", table_name, filters))
        return True

    async def reserve_database_id(self, table_name: str, public_id_column: str) -> int:
        raise AssertionError("A dry run must not call nextval")


class TestDryRunTargetChecker:
    """SEAD lookups with real values run; lookups with a placeholder do not."""

    @pytest.mark.asyncio
    async def test_real_values_reach_sead_and_placeholders_are_counted(self) -> None:
        ids = PlaceholderIds()
        placeholder = ids.next_id()
        sead = _RecordingChecker()
        checker = DryRunTargetChecker(sead, ids)

        assert await checker.target_id_exists("tbl_sites", "site_id", 700) is True
        assert await checker.target_id_exists("tbl_sites", "site_id", placeholder) is False
        assert await checker.row_exists("tbl_links", {"site_id": 700, "type_id": -1}) is True
        assert await checker.row_exists("tbl_links", {"site_id": float(placeholder), "type_id": 1.0}) is False
        assert await checker.row_exists("tbl_links", {"site_id": 700, "type_id": placeholder}) is False
        assert await checker.target_id_column_type("tbl_sites", "site_id") == "integer"

        assert sead.calls == [
            ("target_id_exists", "tbl_sites", "site_id", 700),
            ("row_exists", "tbl_links", {"site_id": 700, "type_id": -1}),
            ("target_id_column_type", "tbl_sites", "site_id"),
        ]
        assert checker.skipped_checks == {"tbl_sites": 1, "tbl_links": 2}

    @pytest.mark.asyncio
    async def test_sequence_ids_come_from_the_shared_counter(self) -> None:
        ids = PlaceholderIds()
        ids.next_id()
        checker = DryRunTargetChecker(_RecordingChecker(), ids)

        reserved = await checker.reserve_database_id("tbl_sites", "site_id")

        assert reserved == FIRST_PLACEHOLDER - 1
        assert ids.is_placeholder(reserved)
        assert not checker.skipped_checks


class TestUseDryRunDependencies:
    """The swap of the SIMS client and SEAD checker for one dry run."""

    @pytest.mark.asyncio
    async def test_replaces_both_dependencies_without_changing_the_input(self) -> None:
        context = TrustedProjectContext(
            project_name="pilot",
            provider_code="SEAD",
            provider_schema="pilot",
            scope_name=SCOPE_NAME,
            data_provider_id=51,
            business_keys={"site": ("site_name",)},
        )
        sead = _RecordingChecker()
        extra = {TRUSTED_PROJECT_CONTEXT_KEY: context, "sims_client": object(), "collision_checker": sead, "other": 1}
        before = dict(extra)
        ids = PlaceholderIds()
        transport = SimsDryRunTransport(["site"], ids)
        settings = Settings(SIMS_SERVICE_URL="http://sims.test", SIMS_CONTRACT_REGISTRATION_TOKEN=TOKEN)

        resolved = use_dry_run_dependencies(extra, settings, transport, ids)

        assert extra == before
        assert resolved["dry_run"] is True
        assert resolved["other"] == 1
        assert isinstance(resolved["collision_checker"], DryRunTargetChecker)
        await resolved["sims_client"].resolve_batch([_site("A")], _context())
        # The trusted business keys reach the adapter, as in a normal run.
        assert [entry["path"] for entry in transport.exchanges] == ["/identity/scope-contracts", "/identity/resolve"]
        assert not sead.calls


class TestUseValidationDependencies:
    """Validation keeps the live capability check and simulates all other identity work."""

    @pytest.mark.asyncio
    async def test_only_capabilities_reach_the_live_client_and_sequences_use_placeholders(self) -> None:
        capabilities = CapabilitiesResponse(
            version="1.0",
            entities=[
                EntityCapabilityResponse(
                    entity_type="site",
                    entity_subtype="shared_metadata",
                    bind_existing=False,
                    allocate_new=False,
                    auto_confirm=False,
                    accept_uuid=False,
                )
            ],
        )

        class LiveCapabilitiesClient:
            """Record the only request Validate may send to SIMS."""

            def __init__(self) -> None:
                self.calls: list[str] = []

            async def get_capabilities(self) -> CapabilitiesResponse:
                self.calls.append("get_capabilities")
                return capabilities

        live_client = LiveCapabilitiesClient()
        context = TrustedProjectContext(
            project_name="pilot",
            provider_code="SEAD",
            provider_schema="pilot",
            scope_name=SCOPE_NAME,
            data_provider_id=51,
            business_keys={"site": ("site_name",)},
        )
        checker = _RecordingChecker()
        ids = PlaceholderIds()
        transport = SimsDryRunTransport(["site"], ids)
        settings = Settings(SIMS_SERVICE_URL="http://sims.test", SIMS_CONTRACT_REGISTRATION_TOKEN=TOKEN)
        extra = {
            TRUSTED_PROJECT_CONTEXT_KEY: context,
            "target_model": SimpleNamespace(entities={"site": object()}),
            "sims_client": live_client,
            "collision_checker": checker,
        }

        resolved = use_validation_dependencies(extra, settings, transport, ids)
        validation_client = resolved["sims_client"]
        live_capabilities = await validation_client.get_capabilities()
        await validation_client.resolve_batch([_site("A")], _context())
        reserved = await resolved["collision_checker"].reserve_database_id("tbl_sites", "site_id")

        assert live_capabilities == capabilities
        assert [item.entity_type for item in live_capabilities.entities] == ["site"]
        assert live_capabilities.entities[0].allocate_new is False
        assert live_client.calls == ["get_capabilities"]
        assert [entry["path"] for entry in transport.exchanges] == ["/identity/scope-contracts", "/identity/resolve"]
        assert ids.is_placeholder(reserved)
        assert not checker.calls
        assert resolved["dry_run"] is True


class TestFiles:
    """The dry-run folder and the two request files."""

    def test_dry_runs_in_the_same_second_get_their_own_folder(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setattr(dry_run_module, "utc_now", lambda: datetime(2026, 12, 20, 9, 8, 7, tzinfo=UTC))

        folders = [reserve_dry_run_folder(tmp_path) for _ in range(3)]

        root = tmp_path / "output" / "dry-runs"
        assert folders == [root / "20261220T090807Z", root / "20261220T090807Z-2", root / "20261220T090807Z-3"]
        assert all(folder.is_dir() for folder in folders)

    @pytest.mark.asyncio
    async def test_writes_the_requests_and_one_row_per_identity(self, tmp_path: Path) -> None:
        transport = _transport()
        items = [_site("Nyå, öst"), _site("Known", approved_aggregate_id=700), _site("Alias", shares_identity_with=0), _site("Nyå, öst")]
        await _adapter(transport).resolve_batch(items, _context())

        write_request_files(tmp_path, transport.exchanges)

        assert json.loads((tmp_path / "sims-requests.json").read_text(encoding="utf-8")) == transport.exchanges
        with (tmp_path / "identities.csv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        sent = [request["primary_signal"]["identity_value"] for request in transport.exchanges[-1]["body"]["requests"]]
        new_id = str(FIRST_PLACEHOLDER)
        assert rows == [
            {"entity": "site", "business_key": sent[0], "id": new_id, "kind": "new"},
            {"entity": "site", "business_key": sent[1], "id": "700", "kind": "existing"},
            {"entity": "site", "business_key": sent[2], "id": new_id, "kind": "shared"},
            {"entity": "site", "business_key": sent[3], "id": new_id, "kind": "new"},
        ]
        assert count_new_identities(transport.exchanges) == {"site": 1}

    @pytest.mark.asyncio
    async def test_an_unanswered_resolve_request_has_no_identities(self, tmp_path: Path) -> None:
        transport = _transport()
        with pytest.raises(UnexpectedSimsRequestError):
            await _adapter(transport).resolve_batch([_site("A", shares_identity_with=0)], _context())

        write_request_files(tmp_path, transport.exchanges)

        assert (tmp_path / "identities.csv").read_text(encoding="utf-8").splitlines() == ["entity,business_key,id,kind"]
        assert count_new_identities(transport.exchanges) == {}
