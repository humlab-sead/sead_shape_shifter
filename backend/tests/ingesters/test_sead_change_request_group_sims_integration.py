"""Opt-in end-to-end checks of grouped change requests against a local Authority Service.

The tests mint IDs, which cannot be returned. Run them only against a local Authority Service
and a disposable database; never against ``authority-service.sead.se`` or another shared instance.

Setup:

1. In the Authority Service, run ``scripts/verify_sims_identity_candidates.sh setup`` and
   ``bootstrap all``. Use ``dump --yes`` first if there is no archive.
2. Create the ``feature_type`` allocator with ``scripts/verify_sims_identity_candidates.sh sql -``.
   Copy the ``site`` block of the script's bootstrap SQL, and use ``feature_type``,
   ``public.tbl_feature_types`` and ``feature_type_id``. If ``public.tbl_data_providers``
   is empty, insert one row the same way; the tests use the first provider row.
3. Copy ``config/identity_policy.yml`` to a scratch file and set ``feature_type`` to
   ``allocate_new: true`` and ``auto_confirm: true``.
4. Copy ``config/config.yml`` to a scratch file and add ``identity.contract_registration.callers``
   with one entry (``name``, ``token``, and ``scope_prefixes`` equal to ``SIMS_GROUP_E2E_SCOPE_PREFIX``).
5. Start the service with ``CONFIG_FILE=<scratch config> IDENTITY_POLICY_FILE=<scratch policy>``,
   ``SEAD_AUTHORITY_OPTIONS_DATABASE_*`` from ``verify_sims_identity_candidates.sh credentials``,
   and ``make serve``. ``GET /identity/capabilities`` must report ``version`` ``1.1``,
   ``shared_identity_requests: true``, and ``allocate_new: true`` for ``feature_type``.

Then set ``SEAD_DISPOSABLE_POSTGRES_HOST``, ``_PORT``, ``_DB``, ``_USER`` (and ``_PASSWORD``),
``SIMS_GROUP_E2E_SERVICE_URL``, ``SIMS_GROUP_E2E_CONTRACT_CALLER``,
``SIMS_GROUP_E2E_CONTRACT_TOKEN`` and ``SIMS_GROUP_E2E_SCOPE_PREFIX``.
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
from src.reconciliation.mapping_model import LinkOwner, LocalOnlyApproval, encode_local_key

LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
ENTITY = "feature_type"
KEY_COLUMN = "feature_type_name"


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
    inserted_ids: list[int] = field(default_factory=list)

    def label(self, name: str) -> str:
        return f"ss-e2e-{name}-{self.suffix}"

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

    async def deploy_feature_type(self, target_id: int, name: str) -> None:
        """Insert the row that deploying the change request would insert."""
        async with await psycopg.AsyncConnection.connect(**self.connection_kwargs) as connection:
            await connection.execute(
                "INSERT INTO public.tbl_feature_types (feature_type_id, feature_type_name) VALUES (%s, %s)", (target_id, name)
            )
        self.inserted_ids.append(target_id)

    async def submit(self, tmp_path: Path, parent: str, children: tuple[str, ...] = ()) -> IngestionResult:
        """Run one change request, with a new run ID, for a New parent label and its grouped labels."""
        names = (parent, *children)
        owner = LinkOwner(entity_name=ENTITY, target_field=KEY_COLUMN)
        parent_key = encode_local_key([KEY_COLUMN], [parent])
        approval = LocalOnlyApproval(owner=owner, committed_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00"))
        context = TrustedProjectContext(
            project_name="local-group-verification",
            provider_code=self.provider_code,
            provider_schema="group-e2e",
            scope_name=self.scope_name,
            data_provider_id=self.provider_id,
            business_keys={ENTITY: (KEY_COLUMN,)},
            mapping_project_name="local-group-verification",
            local_key_columns_by_entity={ENTITY: (KEY_COLUMN,)},
            local_only_approvals={ENTITY: {parent_key: approval}},
            verified_local_only_approval_owners={ENTITY: {parent_key: owner}},
            verified_local_only_aliases=(
                {ENTITY: {encode_local_key([KEY_COLUMN], [child]): parent_key for child in children}} if children else {}
            ),
        )
        tables = {
            ENTITY: pd.DataFrame(
                {"system_id": list(range(1, len(names) + 1)), "feature_type_id": [None] * len(names), KEY_COLUMN: list(names)}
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
                        "submission_name": f"ss-group-{uuid4().hex[:8]}",
                        "project_name": "local-group-verification",
                        "timestamp": datetime.now().isoformat(),
                        "datatype": "mal",
                        "identifier": "GROUP_E2E",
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
                "role": "classifier",
                "public_id": "feature_type_id",
                "target_table": "tbl_feature_types",
                "reconciliation": "reconcile-exact",
                "unique_sets": [[KEY_COLUMN]],
                "columns": {
                    "feature_type_id": {"type": "integer"},
                    KEY_COLUMN: {"type": "string", "required": True, "nullable": False},
                },
            }
        },
    }


@pytest_asyncio.fixture(name="environment")
async def environment_fixture() -> AsyncIterator[LocalEnvironment]:
    """Connect to the configured local services, or skip when they are not configured."""
    database = {name: os.getenv(f"SEAD_DISPOSABLE_POSTGRES_{name}") for name in ("HOST", "PORT", "DB", "USER")}
    sims = {name: os.getenv(f"SIMS_GROUP_E2E_{name}") for name in ("SERVICE_URL", "CONTRACT_CALLER", "CONTRACT_TOKEN", "SCOPE_PREFIX")}
    if not all(database.values()) or not all(sims.values()):
        pytest.skip("Set SEAD_DISPOSABLE_POSTGRES_* and SIMS_GROUP_E2E_* variables for the local group submission test")
    if database["HOST"] not in LOOPBACK_HOSTS or urlsplit(str(sims["SERVICE_URL"])).hostname not in LOOPBACK_HOSTS:
        pytest.fail("The group submission integration test only accepts loopback hosts")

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
        adapter=RecordingSimsAdapter(sims_client, business_keys={ENTITY: (KEY_COLUMN,)}),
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
        if environment.inserted_ids:
            async with await psycopg.AsyncConnection.connect(**connection_kwargs) as connection:
                await connection.execute(
                    "DELETE FROM public.tbl_feature_types WHERE feature_type_id = ANY(%s)", (environment.inserted_ids,)
                )
        await sims_client.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_new_group_binds_all_keys_to_one_minted_identity(environment: LocalEnvironment, tmp_path: Path) -> None:
    next_id = await environment.next_feature_type_id()

    result = await environment.submit(tmp_path, environment.label("P"), (environment.label("C1"), environment.label("C2")))

    assert result.success is True, result.error_details
    assert len(environment.adapter.batches) == 1
    outcomes = environment.adapter.batches[0]["outcomes"]
    assert len(outcomes) == 3
    assert len({outcome["tracked_identity_uuid"] for outcome in outcomes}) == 1
    assert outcomes[0]["tracked_identity_uuid"] is not None
    assert {outcome["target_id"] for outcome in outcomes} == {next_id}
    assert await environment.next_feature_type_id() == next_id + 1
    assert result.records_inserted == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_repeated_group_before_and_after_deployment(environment: LocalEnvironment, tmp_path: Path) -> None:
    parent = environment.label("P")
    children = (environment.label("C1"), environment.label("C2"))
    first = await environment.submit(tmp_path, parent, children)
    assert first.success is True, first.error_details
    target_id = int(environment.adapter.batches[0]["outcomes"][0]["target_id"])
    next_id = await environment.next_feature_type_id()

    before = await environment.submit(tmp_path, parent, children)

    assert before.success is True, before.error_details
    assert {outcome["outcome"] for outcome in environment.adapter.batches[1]["outcomes"]} == {"matched"}
    assert await environment.next_feature_type_id() == next_id
    assert before.records_inserted == 1
    assert before.deploy_artifact is not None
    assert "referenced_existing_rows" not in before.deploy_artifact["metadata"]

    await environment.deploy_feature_type(target_id, parent)
    after = await environment.submit(tmp_path, parent, children)

    assert after.success is True, after.error_details
    assert {outcome["outcome"] for outcome in environment.adapter.batches[2]["outcomes"]} == {"matched"}
    assert await environment.next_feature_type_id() == next_id
    assert after.records_inserted == 0
    assert after.deploy_artifact is not None
    assert after.deploy_artifact["metadata"]["referenced_existing_rows"] == [{"entity": ENTITY, "row": "0", "target_id": target_id}]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_group_members_bound_to_different_identities_are_rejected(environment: LocalEnvironment, tmp_path: Path) -> None:
    first_parent, second_parent, child = environment.label("P1"), environment.label("P2"), environment.label("C")
    first = await environment.submit(tmp_path, first_parent, (child,))
    assert first.success is True, first.error_details
    second = await environment.submit(tmp_path, second_parent)
    assert second.success is True, second.error_details
    next_id = await environment.next_feature_type_id()

    conflicting = await environment.submit(tmp_path, second_parent, (child,))

    assert conflicting.success is False
    assert child in (conflicting.error_details or "")
    assert second_parent in (conflicting.error_details or "")
    assert await environment.next_feature_type_id() == next_id
