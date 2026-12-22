"""Opt-in checks of two deliveries, and of a link to ID ``0``, against a local Authority Service.

The tests allocate IDs, which cannot be returned, and leave rows in the database. Run them only
against a local Authority Service and a disposable database; never against
``authority-service.sead.se`` or another shared instance.

Setup, in the Authority Service repository:

1. Restore a SEAD database built by ``sead_change_control`` v1.26.0 or later with
   ``scripts/verify_sims_identity_candidates.sh setup``.
2. Run ``scripts/verify_sims_identity_candidates.sh sql tests/identity/sql/make_state_s.sql``.
3. Run ``python -m src.scripts.backfill_identities --execute`` with both database connections
   pointing at that database.
4. Copy ``config/identity_policy.yml`` to a scratch file and set ``record_type`` to
   ``bind_existing: true`` and ``auto_confirm: true``.
5. Start the service with ``IDENTITY_POLICY_FILE=<scratch policy>``, both database connections
   pointing at that database, and ``SIMS_CONTRACT_REGISTRATION_TOKEN=<token>``.

Then set ``SEAD_DISPOSABLE_POSTGRES_HOST``, ``_PORT``, ``_DB``, ``_USER`` (and ``_PASSWORD``),
``SIMS_DELIVERY_E2E_SERVICE_URL``, ``SIMS_DELIVERY_E2E_CONTRACT_CALLER``,
``SIMS_DELIVERY_E2E_CONTRACT_TOKEN`` and ``SIMS_DELIVERY_E2E_SCOPE_PREFIX``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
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

from backend.app.clients.sims_client import SimsClient
from backend.app.ingesters import IngesterConfig
from backend.app.ingesters.protocol import IngestionResult
from backend.app.services.ingester_runtime import SeadChangeRequestSimsAdapter, SeadChangeRequestTargetCollisionChecker
from backend.tests.ingesters.tracked_model_helpers import SUBMISSION_COLUMNS
from ingesters.sead_change_request.contracts import SimsResolveItem, SubmissionContext, TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester
from ingesters.sead_change_request.submission_tables import SUBMISSION_BUSINESS_KEYS
from src.business_keys import business_id_for_row
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter
from src.reconciliation.mapping_model import LinkOwner, LocalOnlyApproval, encode_local_key

pytestmark = pytest.mark.integration

LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
KEY_COLUMNS = {"site": "site_name", "record_type": "record_type_name"}
# SIMS takes identity work in a provider scope only for entity types with a business-key contract.
# A saved project takes the keys from its own entities, and the backend adds the ``submission`` key.
BUSINESS_KEYS = {
    **{name: (column,) for name, column in {**KEY_COLUMNS, "sample_group": "sample_group_name"}.items()},
    "submission": SUBMISSION_BUSINESS_KEYS,
}


class RecordingSimsAdapter(SeadChangeRequestSimsAdapter):
    """The real SIMS adapter, keeping each requested item with its outcome."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.resolved: list[tuple[str, dict[str, Any]]] = []
        self.serialized_business_ids: list[tuple[str, str]] = []
        self.scope_names: list[str | None] = []

    def _build_identity_value(self, entity_name: str, row: dict[str, Any]) -> str:
        identity_value = super()._build_identity_value(entity_name, row)
        self.serialized_business_ids.append((entity_name, identity_value))
        return identity_value

    async def resolve_batch(self, items: list[SimsResolveItem], submission_context: SubmissionContext) -> dict[str, Any]:
        self.scope_names.append(submission_context.scope_name)
        batch = await super().resolve_batch(items, submission_context)
        self.resolved = [(item.entity_name, outcome) for item, outcome in zip(items, batch["outcomes"])]
        return batch

    def outcome(self, entity_name: str) -> dict[str, Any]:
        (outcome,) = [outcome for name, outcome in self.resolved if name == entity_name]
        return outcome


def _key(entity_name: str, label: str) -> str:
    return encode_local_key([KEY_COLUMNS[entity_name]], [label])


@dataclass
class LocalEnvironment:
    """A local Authority Service, its disposable database and the provider row the deliveries use."""

    connection_kwargs: dict[str, Any]
    adapter: RecordingSimsAdapter
    scope_prefix: str
    provider_id: int = 0
    provider_code: str = ""
    suffix: str = field(default_factory=lambda: uuid4().hex[:12])

    def query(self, query: str, params: tuple[object, ...] = ()) -> list[tuple]:
        with psycopg.connect(**self.connection_kwargs) as connection:
            cursor = connection.execute(cast(LiteralString, query), params)
            return cursor.fetchall() if cursor.description else []

    def records(self, submission_id: int) -> list[tuple]:
        """Return the tracked rows that one submission added, by entity type."""
        return self.query(
            "SELECT entity_type, entity_uuid::text FROM public.tbl_submission_tracked_entities "
            "JOIN public.tbl_tracked_entity_types USING (tracked_entity_type_id) WHERE submission_id = %s ORDER BY entity_type",
            (submission_id,),
        )

    async def deliver(
        self,
        output_folder: Path,
        tables: dict[str, pd.DataFrame],
        *,
        approved: dict[str, str] | None = None,
        links: dict[str, dict[str, int]] | None = None,
        scope_name: str | None = None,
    ) -> IngestionResult:
        """Build one change request in its own scope.

        ``approved`` names the new label of an entity; ``links`` maps labels to accepted target IDs.
        ``scope_name`` reuses a provider scope when comparing an existing identity.
        """
        owners = {name: LinkOwner(entity_name=name, target_field=column) for name, column in KEY_COLUMNS.items()}
        approval_time = datetime.fromisoformat("2026-12-01T10:00:00+00:00")
        approvals = {
            entity_name: {_key(entity_name, label): LocalOnlyApproval(owner=owners[entity_name], committed_at=approval_time)}
            for entity_name, label in (approved or {}).items()
        }
        context = TrustedProjectContext(
            project_name="local-delivery-verification",
            provider_code=self.provider_code,
            provider_schema="delivery-e2e",
            scope_name=scope_name or f"{self.scope_prefix}{uuid4()}",
            data_provider_id=self.provider_id,
            business_keys=BUSINESS_KEYS,
            mapping_project_name="local-delivery-verification",
            local_key_columns_by_entity={name: (column,) for name, column in KEY_COLUMNS.items()},
            local_only_approvals=approvals,
            verified_local_only_approval_owners={
                entity_name: {key: owners[entity_name] for key in entity_approvals} for entity_name, entity_approvals in approvals.items()
            },
            verified_reconciliation_links={
                entity_name: {_key(entity_name, label): target_id for label, target_id in entity_links.items()}
                for entity_name, entity_links in (links or {}).items()
            },
        )
        run_id = uuid4().hex[:12]
        ingester = SeadChangeRequestIngester(
            IngesterConfig(
                host=self.connection_kwargs["host"],
                port=self.connection_kwargs["port"],
                dbname=self.connection_kwargs["dbname"],
                user=self.connection_kwargs["user"],
                output_folder=str(output_folder / run_id),
                extra={
                    "target_model": _target_model(),
                    "submission_context": {
                        "submission_name": f"ss-delivery-{run_id}",
                        "project_name": "local-delivery-verification",
                        "timestamp": datetime.now().isoformat(),
                        "datatype": "mal",
                        "identifier": run_id,
                    },
                    "trusted_project_context": context,
                    "sims_client": self.adapter,
                    "collision_checker": SeadChangeRequestTargetCollisionChecker(**self.connection_kwargs),
                },
            )
        )
        return await ingester.ingest_tables(tables)

    def deploy(self, result: IngestionResult) -> None:
        """Run the deploy file of a change request and commit it."""
        assert result.success is True, result.error_details
        assert result.output_path is not None
        deploy_directory = Path(result.output_path) / "deploy"
        completed = subprocess.run(
            ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", next(deploy_directory.glob("*.sql")).name],
            cwd=deploy_directory,
            env={
                **os.environ,
                "PGHOST": self.connection_kwargs["host"],
                "PGPORT": str(self.connection_kwargs["port"]),
                "PGDATABASE": self.connection_kwargs["dbname"],
                "PGUSER": self.connection_kwargs["user"],
                "PGPASSWORD": self.connection_kwargs.get("password", ""),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr


def _target_model() -> dict[str, Any]:
    """Return a target model with the tables the two deliveries use."""

    reconciled = {"identity_tracking": "reconciled", "reconciliation": "reconcile-exact"}

    def tracked(name: str, table: str, **extra: Any) -> dict[str, Any]:
        return {"role": "fact", "public_id": f"{name}_id", "public_uuid": f"{name}_uuid", "target_table": table, **extra}

    return {
        "model": {"name": "Disposable Delivery Model", "version": "1.0.0"},
        "constraints": [],
        "entities": {
            "submission_state": {"role": "classifier", "public_id": "submission_state_id", "target_table": "tbl_submission_states"},
            "data_provider": {"role": "lookup", "public_id": "data_provider_id", "target_table": "tbl_data_providers"},
            "submission": tracked("submission", "tbl_submissions", columns=SUBMISSION_COLUMNS),
            "method": {"role": "classifier", "public_id": "method_id", "target_table": "tbl_methods"},
            "record_type": {
                "role": "classifier",
                "public_id": "record_type_id",
                "public_uuid": "record_type_uuid",
                "target_table": "tbl_record_types",
                **reconciled,
                "unique_sets": [["record_type_name"]],
                "columns": {"record_type_name": {}},
            },
            "site": tracked("site", "tbl_sites", unique_sets=[["site_name"]], columns={"site_name": {}}, **reconciled),
            "sample_group": tracked(
                "sample_group",
                "tbl_sample_groups",
                columns={"sample_group_name": {}},
                foreign_keys=[{"entity": "site", "required": True}, {"entity": "method", "required": True}],
            ),
        },
    }


def _site_table(label: str, target_id: int | None = None) -> pd.DataFrame:
    """Return one site row; a linked row carries its target ID, as normalization leaves it."""
    return pd.DataFrame({"system_id": [1], "site_id": [target_id], "site_name": [label]})


def _record_type_table(label: str, target_id: int) -> pd.DataFrame:
    return pd.DataFrame({"system_id": [1], "record_type_id": [target_id], "record_type_name": [label]})


@pytest_asyncio.fixture(name="environment")
async def environment_fixture() -> AsyncIterator[LocalEnvironment]:
    """Connect to the configured local services, or skip when they are not configured."""
    database = {name: os.getenv(f"SEAD_DISPOSABLE_POSTGRES_{name}") for name in ("HOST", "PORT", "DB", "USER")}
    sims = {name: os.getenv(f"SIMS_DELIVERY_E2E_{name}") for name in ("SERVICE_URL", "CONTRACT_CALLER", "CONTRACT_TOKEN", "SCOPE_PREFIX")}
    if not all(database.values()) or not all(sims.values()):
        pytest.skip("Set SEAD_DISPOSABLE_POSTGRES_* and SIMS_DELIVERY_E2E_* variables for the local delivery test")
    if database["HOST"] not in LOOPBACK_HOSTS or urlsplit(str(sims["SERVICE_URL"])).hostname not in LOOPBACK_HOSTS:
        pytest.fail("The delivery integration test only accepts loopback hosts")
    if shutil.which("psql") is None:
        pytest.skip("psql is required to run a deploy file")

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
        adapter=RecordingSimsAdapter(sims_client, business_keys=BUSINESS_KEYS),
        scope_prefix=str(sims["SCOPE_PREFIX"]),
    )
    ((environment.provider_id, environment.provider_code),) = environment.query(
        "SELECT data_provider_id, data_provider_code FROM public.tbl_data_providers ORDER BY data_provider_id LIMIT 1"
    )
    try:
        yield environment
    finally:
        await sims_client.close()


@pytest.mark.asyncio
async def test_second_delivery_refers_to_the_site_of_the_first_and_to_record_type_zero(
    environment: LocalEnvironment, tmp_path: Path
) -> None:
    site_name = f"ss-e2e-site-{environment.suffix}"
    group_name = f"ss-e2e-group-{environment.suffix}"
    ((method_id,),) = environment.query("SELECT method_id FROM public.tbl_methods ORDER BY method_id LIMIT 1")
    ((record_type_name,),) = environment.query("SELECT record_type_name FROM public.tbl_record_types WHERE record_type_id = 0")

    first = await environment.deliver(tmp_path, {"site": _site_table(site_name)}, approved={"site": site_name})
    environment.deploy(first)

    site = environment.adapter.outcome("site")
    first_submission = environment.adapter.outcome("submission")
    assert environment.query("SELECT site_id, site_uuid::text FROM public.tbl_sites WHERE site_name = %s", (site_name,)) == [
        (site["target_id"], site["tracked_identity_uuid"])
    ]
    assert environment.records(first_submission["target_id"]) == [
        ("site", site["tracked_identity_uuid"]),
        ("submission", first_submission["tracked_identity_uuid"]),
    ]

    second = await environment.deliver(
        tmp_path,
        {
            "method": pd.DataFrame({"system_id": [2], "method_id": [method_id]}),
            "record_type": _record_type_table(record_type_name, 0),
            "site": _site_table(site_name, site["target_id"]),
            "sample_group": pd.DataFrame(
                {"system_id": [3], "sample_group_id": [None], "site_id": [1], "method_id": [2], "sample_group_name": [group_name]}
            ),
        },
        links={"site": {site_name: site["target_id"]}, "record_type": {record_type_name: 0}},
    )
    environment.deploy(second)

    linked_site = environment.adapter.outcome("site")
    assert (linked_site["target_id"], linked_site["tracked_identity_uuid"]) == (site["target_id"], site["tracked_identity_uuid"])
    assert environment.adapter.outcome("record_type")["target_id"] == 0
    sample_group = environment.adapter.outcome("sample_group")
    second_submission = environment.adapter.outcome("submission")
    assert environment.query(
        "SELECT sample_group_id, site_id FROM public.tbl_sample_groups WHERE sample_group_name = %s", (group_name,)
    ) == [(sample_group["target_id"], site["target_id"])]
    assert environment.query("SELECT count(*) FROM public.tbl_sites WHERE site_name = %s", (site_name,)) == [(1,)]
    assert environment.records(second_submission["target_id"]) == [
        ("sample_group", sample_group["tracked_identity_uuid"]),
        ("submission", second_submission["tracked_identity_uuid"]),
    ]


@pytest.mark.asyncio
async def test_link_to_an_invalidated_identity_is_refused(environment: LocalEnvironment, tmp_path: Path) -> None:
    ((record_type_name,),) = environment.query("SELECT record_type_name FROM public.tbl_record_types WHERE record_type_id = 1")
    set_state = "UPDATE sead_identity.tracked_identities SET lifecycle_state = %s WHERE entity_type = 'record_type' AND aggregate_id = 1"
    environment.query(set_state, ("invalidated",))
    try:
        result = await environment.deliver(
            tmp_path, {"record_type": _record_type_table(record_type_name, 1)}, links={"record_type": {record_type_name: 1}}
        )
    finally:
        environment.query(set_state, ("materialized",))

    assert result.success is False
    assert "aggregate ID 1 is invalidated" in (result.error_details or "")
    assert result.output_path is None


@pytest.mark.asyncio
async def test_trim_loaded_text_default_off_preserves_existing_identity(environment: LocalEnvironment, tmp_path: Path) -> None:
    padded_site_name = "  trim-loaded-text-v6-baseline  "
    scope_name = f"{environment.scope_prefix}trim-loaded-text-default-off"
    expected_business_id = '[1,[["site_name","string","  trim-loaded-text-v6-baseline  "]]]'
    project = ShapeShiftProject(
        cfg={
            "metadata": {"data_provider_code": environment.provider_code, "provider_schema": "delivery-e2e"},
            "entities": {
                "site": {
                    "type": "fixed",
                    "values": [[padded_site_name]],
                    "columns": ["site_name"],
                    "public_id": "site_id",
                    "keys": ["site_name"],
                    "depends_on": [],
                }
            },
        },
        filename=str(tmp_path / "provider-bound-project.yml"),
    )
    normalizer = ShapeShifter(project=project)
    await normalizer.normalize()
    normalized_site_name = normalizer.table_store["site"].iloc[0]["site_name"]

    assert project.metadata.data["data_provider_code"] == environment.provider_code
    assert project.metadata.data["provider_schema"] == "delivery-e2e"
    assert project.options.get("trim_strings") is None
    assert project.get_table("site").entity_cfg.get("trim_strings") is None
    assert normalized_site_name == padded_site_name
    assert business_id_for_row(["site_name"], {"site_name": normalized_site_name}) == expected_business_id

    existing_sites = environment.query(
        "SELECT site_id, site_uuid::text FROM public.tbl_sites WHERE site_name = %s ORDER BY site_id",
        (padded_site_name,),
    )
    assert len(existing_sites) <= 1
    if existing_sites:
        baseline_target_id, baseline_identity_uuid = existing_sites[0]
    else:
        baseline = await environment.deliver(
            tmp_path,
            {"site": _site_table(normalized_site_name)},
            approved={"site": normalized_site_name},
            scope_name=scope_name,
        )
        environment.deploy(baseline)
        baseline_target_id, baseline_identity_uuid = environment.query(
            "SELECT site_id, site_uuid::text FROM public.tbl_sites WHERE site_name = %s",
            (padded_site_name,),
        )[0]

    assert baseline_target_id is not None
    assert baseline_identity_uuid is not None
    assert environment.query(
        "SELECT tracked_identity_uuid::text FROM sead_identity.tracked_identities " "WHERE entity_type = 'site' AND aggregate_id = %s",
        (baseline_target_id,),
    ) == [(baseline_identity_uuid,)]

    first_request_index = len(environment.adapter.serialized_business_ids)
    saved_mapping_target = baseline_target_id
    result = await environment.deliver(
        tmp_path,
        {"site": _site_table(normalized_site_name, saved_mapping_target)},
        links={"site": {normalized_site_name: saved_mapping_target}},
        scope_name=scope_name,
    )
    environment.deploy(result)

    site_business_ids = [
        business_id
        for entity_name, business_id in environment.adapter.serialized_business_ids[first_request_index:]
        if entity_name == "site"
    ]
    assert site_business_ids == [expected_business_id]
    assert environment.adapter.scope_names[-1] == scope_name
    outcome = environment.adapter.outcome("site")
    assert outcome["target_id"] == saved_mapping_target
    assert outcome["tracked_identity_uuid"] == baseline_identity_uuid
    assert environment.query(
        "SELECT site_id, site_uuid::text FROM public.tbl_sites WHERE site_name = %s",
        (padded_site_name,),
    ) == [(saved_mapping_target, baseline_identity_uuid)]
