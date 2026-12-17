"""Opt-in end-to-end check of a `nullable_keys` row against a local Authority Service.

A row with a missing value in a declared nullable key column gets the business ID part `[column, "null", ""]`.
The test submits the same row twice. SIMS must give both runs the same identity and use only one ID.

The test mints IDs, which cannot be returned. Run it only against a local Authority Service at version
2.1.0 or later and a disposable database; never against ``authority-service.sead.se`` or another shared instance.

Setup:

1. In the Authority Service, run ``scripts/verify_sims_identity_candidates.sh setup`` and
   ``bootstrap all``. Use ``dump --yes`` first if there is no archive.
2. Create the ``feature_type`` allocator with ``scripts/verify_sims_identity_candidates.sh sql -``.
   Copy the ``site`` block of the script's bootstrap SQL, and use ``feature_type``,
   ``public.tbl_feature_types`` and ``feature_type_id``. If ``public.tbl_data_providers``
   is empty, insert one row the same way; the test uses the first provider row.
3. Copy ``config/identity_policy.yml`` to a scratch file and set ``feature_type`` to
   ``allocate_new: true`` and ``auto_confirm: true``.
4. Copy ``config/config.yml`` to a scratch file and add ``identity.contract_registration.callers``
   with one entry (``name``, ``token``, and ``scope_prefixes`` equal to ``SIMS_NULLABLE_E2E_SCOPE_PREFIX``).
5. Start the service with ``CONFIG_FILE=<scratch config> IDENTITY_POLICY_FILE=<scratch policy>``,
   ``SEAD_AUTHORITY_OPTIONS_DATABASE_*`` from ``verify_sims_identity_candidates.sh credentials``,
   and ``make serve``. ``GET /identity/capabilities`` must report ``allocate_new: true`` for ``feature_type``.

Then set ``SEAD_DISPOSABLE_POSTGRES_HOST``, ``_PORT``, ``_DB``, ``_USER`` (and ``_PASSWORD``),
``SIMS_NULLABLE_E2E_SERVICE_URL``, ``SIMS_NULLABLE_E2E_CONTRACT_CALLER``,
``SIMS_NULLABLE_E2E_CONTRACT_TOKEN`` and ``SIMS_NULLABLE_E2E_SCOPE_PREFIX``.
"""

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, LiteralString, cast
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
from ingesters.sead_change_request.contracts import SimsResolveItem, SubmissionContext, TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester

LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
ENTITY = "feature_type"
BUSINESS_KEYS: tuple[str, ...] = ("feature_type_name", "feature_type_description")
NULLABLE_KEYS: tuple[str, ...] = ("feature_type_description",)


class RecordingSimsAdapter(SeadChangeRequestSimsAdapter):
    """The real SIMS adapter, keeping every batch result for assertions."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.batches: list[dict[str, Any]] = []

    async def resolve_batch(self, items: list[SimsResolveItem], submission_context: SubmissionContext) -> dict[str, Any]:
        batch = await super().resolve_batch(items, submission_context)
        self.batches.append(batch)
        return batch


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
        return f"ss-null-e2e-{name}-{self.suffix}"

    async def fetch_one(self, query: str, params: tuple[object, ...] = ()) -> TupleRow:
        async with await psycopg.AsyncConnection.connect(**self.connection_kwargs) as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(cast(LiteralString, query), params)
                row = await cursor.fetchone()
        assert row is not None
        return row

    async def next_feature_type_id(self) -> int:
        row = await self.fetch_one("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = %s", (ENTITY,))
        return int(row[0])

    async def submit(self, tmp_path: Path, name: str) -> IngestionResult:
        """Run one change request, with a new run ID, for one row whose description is missing."""
        context = TrustedProjectContext(
            project_name="local-nullable-key-verification",
            provider_code=self.provider_code,
            provider_schema="nullable-e2e",
            scope_name=self.scope_name,
            data_provider_id=self.provider_id,
            business_keys={ENTITY: BUSINESS_KEYS},
            nullable_keys={ENTITY: NULLABLE_KEYS},
        )
        tables = {
            ENTITY: pd.DataFrame(
                {"system_id": [1], "feature_type_id": [None], "feature_type_name": [name], "feature_type_description": [None]}
            )
        }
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
                        "submission_name": f"ss-nullable-{uuid4().hex[:8]}",
                        "project_name": "local-nullable-key-verification",
                        "timestamp": datetime.now().isoformat(),
                        "datatype": "mal",
                        "identifier": "NULLABLE_KEY_E2E",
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
            ENTITY: {
                "role": "fact",
                "public_id": "feature_type_id",
                "target_table": "tbl_feature_types",
                "unique_sets": [["feature_type_name"]],
                "columns": {
                    "feature_type_id": {"type": "integer"},
                    "feature_type_name": {"type": "string", "required": True, "nullable": False},
                    "feature_type_description": {"type": "string", "nullable": True},
                },
            }
        },
    }


@pytest_asyncio.fixture(name="environment")
async def environment_fixture() -> AsyncIterator[LocalEnvironment]:
    """Connect to the configured local services, or skip when they are not configured."""
    database = {name: os.getenv(f"SEAD_DISPOSABLE_POSTGRES_{name}") for name in ("HOST", "PORT", "DB", "USER")}
    sims = {name: os.getenv(f"SIMS_NULLABLE_E2E_{name}") for name in ("SERVICE_URL", "CONTRACT_CALLER", "CONTRACT_TOKEN", "SCOPE_PREFIX")}
    if not all(database.values()) or not all(sims.values()):
        pytest.skip("Set SEAD_DISPOSABLE_POSTGRES_* and SIMS_NULLABLE_E2E_* variables for the local nullable key test")
    if database["HOST"] not in LOOPBACK_HOSTS or urlsplit(str(sims["SERVICE_URL"])).hostname not in LOOPBACK_HOSTS:
        pytest.fail("The nullable key integration test only accepts loopback hosts")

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
        adapter=RecordingSimsAdapter(sims_client, business_keys={ENTITY: BUSINESS_KEYS}, nullable_keys={ENTITY: NULLABLE_KEYS}),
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
async def test_null_key_part_resolves_to_the_same_identity_across_runs(environment: LocalEnvironment, tmp_path: Path) -> None:
    name = environment.label("N")
    next_id = await environment.next_feature_type_id()

    first = await environment.submit(tmp_path, name)
    second = await environment.submit(tmp_path, name)

    assert first.success is True, first.error_details
    assert second.success is True, second.error_details
    assert len(environment.adapter.batches) == 2
    first_outcome = environment.adapter.batches[0]["outcomes"][0]
    second_outcome = environment.adapter.batches[1]["outcomes"][0]
    assert first_outcome["target_id"] == next_id
    assert second_outcome["outcome"] == "matched"
    assert second_outcome["tracked_identity_uuid"] == first_outcome["tracked_identity_uuid"]
    assert second_outcome["target_id"] == first_outcome["target_id"]
    assert await environment.next_feature_type_id() == next_id + 1
