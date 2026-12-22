"""Opt-in end-to-end check that a rejected Binding Set lets a new run resolve the same rows.

The test mints IDs, which cannot be returned. Run it only against a local Authority Service
at release ``v2.1.0`` or later and a disposable database; never against
``authority-service.sead.se`` or another shared instance.

Setup:

1. In the Authority Service checkout (tag ``v2.1.0`` or later), run
   ``scripts/verify_sims_identity_candidates.sh setup`` and ``bootstrap all``.
   Use ``dump --yes`` first if there is no archive.
2. Create the ``feature_type`` allocator with ``scripts/verify_sims_identity_candidates.sh sql -``.
   Copy the ``site`` block of the script's bootstrap SQL, and use ``feature_type``,
   ``public.tbl_feature_types`` and ``feature_type_id``. If ``public.tbl_data_providers``
   is empty, insert one row the same way; the test uses the first provider row.
3. Copy ``config/identity_policy.yml`` to a scratch file and set ``feature_type`` to
   ``allocate_new: true`` and ``auto_confirm: false``, so that resolve returns a ``proposed`` set.
4. Copy ``config/config.yml`` to a scratch file and add ``identity.contract_registration.callers``
   with one entry (``name``, ``token``, and ``scope_prefixes`` equal to ``SIMS_REJECT_E2E_SCOPE_PREFIX``).
5. Start the service with ``CONFIG_FILE=<scratch config> IDENTITY_POLICY_FILE=<scratch policy>``,
   ``SEAD_AUTHORITY_OPTIONS_DATABASE_*`` from ``verify_sims_identity_candidates.sh credentials``,
   and ``make serve``. ``GET /identity/capabilities`` must report ``allocate_new: true`` for ``feature_type``.

Then set ``SEAD_DISPOSABLE_POSTGRES_HOST``, ``_PORT``, ``_DB``, ``_USER`` (and ``_PASSWORD``),
``SIMS_REJECT_E2E_SERVICE_URL``, ``SIMS_REJECT_E2E_CONTRACT_CALLER``,
``SIMS_REJECT_E2E_CONTRACT_TOKEN`` and ``SIMS_REJECT_E2E_SCOPE_PREFIX``.
"""

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, LiteralString, cast
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit
from uuid import uuid4

import pandas as pd
import psycopg
import pytest
import pytest_asyncio
from psycopg.rows import TupleRow

from backend.app.clients.sims_client import SimsClient
from backend.app.ingesters import IngesterConfig
from backend.app.ingesters.protocol import IngestionResult
from backend.app.services.ingester_runtime import SeadChangeRequestSimsAdapter, SeadChangeRequestTargetCollisionChecker
from backend.tests.ingesters.tracked_model_helpers import SUBMISSION_COLUMNS
from ingesters.sead_change_request.contracts import SimsResolveItem, SubmissionContext, TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester
from ingesters.sead_change_request.submission_tables import SUBMISSION_BUSINESS_KEYS
from src.reconciliation.mapping_model import LinkOwner, LocalOnlyApproval, encode_local_key

LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
ENTITY = "feature_type"
KEY_COLUMN = "feature_type_name"


class RecordingSimsAdapter(SeadChangeRequestSimsAdapter):
    """The real SIMS adapter, keeping every batch result and lifecycle call for assertions."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.batches: list[dict[str, Any]] = []
        self.rejected: list[str] = []
        self.confirmed: list[str] = []

    async def resolve_batch(self, items: list[SimsResolveItem], submission_context: SubmissionContext) -> dict[str, Any]:
        batch = await super().resolve_batch(items, submission_context)
        self.batches.append(batch)
        return batch

    async def confirm_binding_set(self, binding_set_uuid: str) -> str:
        self.confirmed.append(binding_set_uuid)
        return await super().confirm_binding_set(binding_set_uuid)

    async def reject_binding_set(self, binding_set_uuid: str) -> str:
        self.rejected.append(binding_set_uuid)
        return await super().reject_binding_set(binding_set_uuid)


@dataclass
class LocalEnvironment:
    """A local Authority Service, its disposable database, and one scope for one test."""

    connection_kwargs: dict[str, Any]
    adapter: RecordingSimsAdapter
    provider_id: int
    provider_code: str
    scope_name: str
    suffix: str = field(default_factory=lambda: uuid4().hex[:12])

    def label(self, name: str) -> str:
        return f"ss-e2e-{name}-{self.suffix}"

    async def fetch_one(self, query: str, params: tuple[object, ...] = ()) -> TupleRow:
        async with await psycopg.AsyncConnection.connect(**self.connection_kwargs) as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(cast(LiteralString, query), params)
                row = await cursor.fetchone()
        assert row is not None
        return row

    async def submit(self, tmp_path: Path, name: str, run_id: str) -> IngestionResult:
        """Run one change request for one New label, with the given run ID."""
        owner = LinkOwner(entity_name=ENTITY, target_field=KEY_COLUMN)
        key = encode_local_key([KEY_COLUMN], [name])
        approval = LocalOnlyApproval(owner=owner, committed_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00"))
        context = TrustedProjectContext(
            project_name="local-reject-verification",
            provider_code=self.provider_code,
            provider_schema="reject-e2e",
            scope_name=self.scope_name,
            data_provider_id=self.provider_id,
            business_keys={ENTITY: (KEY_COLUMN,), "submission": SUBMISSION_BUSINESS_KEYS},
            mapping_project_name="local-reject-verification",
            local_key_columns_by_entity={ENTITY: (KEY_COLUMN,)},
            local_only_approvals={ENTITY: {key: approval}},
            verified_local_only_approval_owners={ENTITY: {key: owner}},
        )
        tables = {ENTITY: pd.DataFrame({"system_id": [1], "feature_type_id": [None], KEY_COLUMN: [name]})}
        ingester = SeadChangeRequestIngester(
            IngesterConfig(
                host=self.connection_kwargs["host"],
                port=self.connection_kwargs["port"],
                dbname=self.connection_kwargs["dbname"],
                user=self.connection_kwargs["user"],
                output_folder=str(tmp_path / uuid4().hex),
                extra={
                    "target_model": _target_model(),
                    "submission_context": {
                        "submission_name": f"ss-reject-{uuid4().hex[:8]}",
                        "project_name": "local-reject-verification",
                        "timestamp": datetime.now().isoformat(),
                        "datatype": "mal",
                        "identifier": "REJECT_E2E",
                        "run_id": run_id,
                    },
                    "trusted_project_context": context,
                    "sims_client": self.adapter,
                    "collision_checker": SeadChangeRequestTargetCollisionChecker(**self.connection_kwargs),
                },
            )
        )
        return await ingester.ingest_tables(tables)


def _target_model() -> dict[str, Any]:
    return {
        "model": {"name": "Disposable SEAD Model", "version": "1.0.0"},
        "constraints": [],
        "entities": {
            "submission_state": {
                "role": "classifier",
                "public_id": "submission_state_id",
                "target_table": "tbl_submission_states",
            },
            "data_provider": {
                "role": "lookup",
                "public_id": "data_provider_id",
                "target_table": "tbl_data_providers",
            },
            "submission": {
                "role": "fact",
                "public_id": "submission_id",
                "public_uuid": "submission_uuid",
                "target_table": "tbl_submissions",
                "columns": SUBMISSION_COLUMNS,
            },
            ENTITY: {
                "role": "classifier",
                "public_id": "feature_type_id",
                "public_uuid": "feature_type_uuid",
                "target_table": "tbl_feature_types",
                "reconciliation": "reconcile-exact",
                "unique_sets": [[KEY_COLUMN]],
                "columns": {
                    "feature_type_id": {"type": "integer"},
                    KEY_COLUMN: {"type": "string", "required": True, "nullable": False},
                },
            },
        },
    }


@pytest_asyncio.fixture(name="environment")
async def environment_fixture() -> AsyncIterator[LocalEnvironment]:
    """Connect to the configured local services, or skip when they are not configured."""
    database = {name: os.getenv(f"SEAD_DISPOSABLE_POSTGRES_{name}") for name in ("HOST", "PORT", "DB", "USER")}
    sims = {name: os.getenv(f"SIMS_REJECT_E2E_{name}") for name in ("SERVICE_URL", "CONTRACT_CALLER", "CONTRACT_TOKEN", "SCOPE_PREFIX")}
    if not all(database.values()) or not all(sims.values()):
        pytest.skip("Set SEAD_DISPOSABLE_POSTGRES_* and SIMS_REJECT_E2E_* variables for the local reject test")
    if database["HOST"] not in LOOPBACK_HOSTS or urlsplit(str(sims["SERVICE_URL"])).hostname not in LOOPBACK_HOSTS:
        pytest.fail("The reject integration test only accepts loopback hosts")

    connection_kwargs: dict[str, Any] = {
        "host": database["HOST"],
        "port": int(str(database["PORT"])),
        "dbname": database["DB"],
        "user": database["USER"],
    }
    if password := os.getenv("SEAD_DISPOSABLE_POSTGRES_PASSWORD"):
        connection_kwargs["password"] = password

    sims_client = SimsClient(
        str(sims["SERVICE_URL"]), contract_caller=sims["CONTRACT_CALLER"], contract_registration_token=sims["CONTRACT_TOKEN"]
    )
    environment = LocalEnvironment(
        connection_kwargs=connection_kwargs,
        adapter=RecordingSimsAdapter(sims_client, business_keys={ENTITY: (KEY_COLUMN,), "submission": SUBMISSION_BUSINESS_KEYS}),
        provider_id=0,
        provider_code="",
        scope_name=f"{sims['SCOPE_PREFIX']}{uuid4()}",
    )
    provider = await environment.fetch_one(
        "SELECT data_provider_id, data_provider_code FROM public.tbl_data_providers ORDER BY data_provider_id LIMIT 1"
    )
    environment.provider_id, environment.provider_code = int(provider[0]), str(provider[1])
    try:
        yield environment
    finally:
        await sims_client.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_rejected_run_lets_a_new_run_resolve_the_same_rows(environment: LocalEnvironment, tmp_path: Path) -> None:
    name = environment.label("R")

    # Run 1: a failure that confirming the set cannot fix, so the set is rejected.
    with patch(
        "ingesters.sead_change_request.preparation.validate_direct_foreign_keys",
        AsyncMock(return_value=["forced direct FK failure"]),
    ):
        first = await environment.submit(tmp_path, name, run_id=f"reject-e2e-a-{environment.suffix}")

    assert first.success is False
    first_set = environment.adapter.batches[0]["binding_set_uuid"]
    assert environment.adapter.batches[0]["binding_set_state"] == "proposed"
    assert environment.adapter.rejected == [first_set]
    assert await environment.adapter.get_binding_set_state(first_set) == "rejected"
    assert f"Binding Set '{first_set}' was rejected" in (first.error_details or "")

    # Run 2: a new run ID resolves the same key without a binding conflict.
    # When SIMS returns a proposed set, Dispatch now confirms it and publishes the bundle.
    second = await environment.submit(tmp_path, name, run_id=f"reject-e2e-b-{environment.suffix}")

    second_batch = environment.adapter.batches[1]
    assert "error" not in second_batch, second_batch.get("error")
    assert "IdentityBindingConflict" not in (second.error_details or "")
    assert "409" not in (second.error_details or "")
    assert second_batch["binding_set_uuid"] != first_set
    assert second_batch["binding_set_state"] == "proposed"
    assert second.success is True, second.error_details
    assert second.output_path is not None
    assert environment.adapter.confirmed == [second_batch["binding_set_uuid"]]
    assert await environment.adapter.get_binding_set_state(second_batch["binding_set_uuid"]) == "confirmed"
