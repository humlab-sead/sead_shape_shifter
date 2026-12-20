"""Deploy one delivery on a disposable SEAD database, with every strategy, and roll it back.

The delivery adds a submission, a dataset and a sample that refer to existing rows. With
``inline_staging`` it also adds an analysis entity, whose ID the deployment takes from a
sequence. SIMS is a double that returns IDs above the highest ones in the database. The
generated deploy file runs with ``psql``, with its ``COMMIT`` replaced by queries for the
written rows and a ``ROLLBACK``.

The database must be built by ``sead_change_control`` v1.26.0 or later. Set
``SEAD_DISPOSABLE_POSTGRES_HOST``, ``_PORT``, ``_DB``, ``_USER`` and, when needed,
``_PASSWORD``. A skipped run does not satisfy the phase validation milestones.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd
import psycopg
import pytest
import yaml
from psycopg import sql
from psycopg.rows import dict_row

from backend.app.ingesters import IngesterConfig
from backend.app.services.ingester_runtime import SeadChangeRequestTargetCollisionChecker
from ingesters.sead_change_request.contracts import TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester

pytestmark = pytest.mark.integration

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
TARGET_MODEL = Path(__file__).parents[3] / "resources" / "target_models" / "sead_standard_model.yml"
TRACKED_TABLES = {
    "submission": ("public.tbl_submissions", "submission_id"),
    "dataset": ("public.tbl_datasets", "dataset_id"),
    "sample": ("public.tbl_physical_samples", "physical_sample_id"),
}
CHECK_MARKER = "==written rows=="


class _SimsClient:
    """Allocate IDs above the highest existing ones, each with a new UUID."""

    def __init__(self, first_ids: dict[str, int]) -> None:
        self.next_ids = dict(first_ids)
        self.allocated: dict[str, tuple[int, str]] = {}

    async def resolve_batch(self, items, submission_context) -> dict[str, Any]:  # pylint: disable=unused-argument
        outcomes = []
        for item in items:
            target_id, identity_uuid = self.next_ids[item.entity_name], str(uuid4())
            self.next_ids[item.entity_name] += 1
            self.allocated[item.entity_name] = (target_id, identity_uuid)
            outcomes.append({"target_id": target_id, "tracked_identity_uuid": identity_uuid})
        return {"outcomes": outcomes, "binding_set_uuid": str(uuid4()), "binding_set_state": "confirmed"}

    async def get_binding_set_state(self, binding_set_uuid: str) -> str:  # pylint: disable=unused-argument
        return "confirmed"

    async def associate_change_request(self, binding_set_uuid: str, change_request_name: str) -> None:  # pylint: disable=unused-argument
        return None


def _connection_parameters() -> dict[str, Any]:
    """Return disposable connection parameters or skip the test."""
    host = os.getenv("SEAD_DISPOSABLE_POSTGRES_HOST")
    port = os.getenv("SEAD_DISPOSABLE_POSTGRES_PORT")
    dbname = os.getenv("SEAD_DISPOSABLE_POSTGRES_DB")
    user = os.getenv("SEAD_DISPOSABLE_POSTGRES_USER")
    if not all((host, port, dbname, user)):
        pytest.skip("Set SEAD_DISPOSABLE_POSTGRES_* variables for the loopback disposable database test")
    if host not in LOOPBACK_HOSTS:
        pytest.fail("The disposable PostgreSQL integration test only accepts a loopback host")
    if shutil.which("psql") is None:
        pytest.skip("psql is required to run a deploy file")

    parameters: dict[str, Any] = {"host": host, "port": int(str(port)), "dbname": dbname, "user": user}
    password = os.getenv("SEAD_DISPOSABLE_POSTGRES_PASSWORD")
    if password:
        parameters["password"] = password
    return parameters


def _fetch_one(parameters: dict[str, Any], query: str) -> dict[str, Any]:
    with psycopg.connect(**parameters, row_factory=dict_row) as connection:
        row = connection.execute(query).fetchone()  # type: ignore[arg-type]
    assert row is not None, f"The database has no row for: {query}"
    return row


def _sequence_states(parameters: dict[str, Any]) -> dict[str, Any]:
    """Return the state of each tracked table's ID sequence, or None for a table without one."""
    states: dict[str, Any] = {}
    with psycopg.connect(**parameters) as connection:
        for entity_name, (table, column) in TRACKED_TABLES.items():
            row = connection.execute("SELECT pg_get_serial_sequence(%s, %s)", (table, column)).fetchone()
            assert row is not None
            if row[0] is None:
                states[entity_name] = None
                continue
            sequence = sql.Identifier(*(part.strip('"') for part in row[0].split(".")))
            states[entity_name] = connection.execute(sql.SQL("SELECT last_value, is_called FROM {}").format(sequence)).fetchone()
    return states


def _existing_rows(parameters: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return the existing rows that the delivery refers to, with the columns the target model requires of them."""
    rows = {
        "provider": _fetch_one(
            parameters,
            "SELECT data_provider_id, data_provider_code FROM public.tbl_data_providers ORDER BY data_provider_id LIMIT 1",
        ),
        "group": _fetch_one(
            parameters,
            "SELECT sample_group_id, site_id, method_id, sample_group_name, site_name FROM public.tbl_sample_groups "
            "JOIN public.tbl_sites USING (site_id) WHERE method_id IS NOT NULL ORDER BY sample_group_id LIMIT 1",
        ),
        "location": _fetch_one(parameters, "SELECT location_id, location_name FROM public.tbl_locations ORDER BY location_id LIMIT 1"),
        "sample_type": _fetch_one(
            parameters,
            "SELECT sample_type_id, type_name FROM public.tbl_sample_types "
            "JOIN public.tbl_physical_samples USING (sample_type_id) ORDER BY physical_sample_id LIMIT 1",
        ),
        "dataset": _fetch_one(
            parameters,
            "SELECT data_type_id, data_type_name, method_id, master_set_id, project_id FROM public.tbl_datasets "
            "JOIN public.tbl_data_types USING (data_type_id) "
            "WHERE master_set_id IS NOT NULL AND project_id IS NOT NULL AND method_id IS NOT NULL ORDER BY dataset_id LIMIT 1",
        ),
    }
    for role in ("group", "dataset"):
        rows[f"{role}_method"] = _fetch_one(
            parameters,
            "SELECT method_id, method_name, description, method_group_id FROM public.tbl_methods "
            f"WHERE method_id = {int(rows[role]['method_id'])}",
        )
    methods = (rows["group_method"], rows["dataset_method"])
    group_ids = sorted({int(method["method_group_id"]) for method in methods})
    with psycopg.connect(**parameters, row_factory=dict_row) as connection:
        rows["method_groups"] = {
            "rows": connection.execute(
                "SELECT method_group_id, group_name, description FROM public.tbl_method_groups WHERE method_group_id = ANY(%s)",
                (group_ids,),
            ).fetchall()
        }
    return rows


def _lookup(system_id: int, **values: Any) -> pd.DataFrame:
    """Return a table with one existing row."""
    return pd.DataFrame({"system_id": [system_id], **{column: [value] for column, value in values.items()}})


def _delivery(existing: dict[str, dict[str, Any]], suffix: str, *, with_analysis_entity: bool) -> dict[str, pd.DataFrame]:
    """Return the tables of one new dataset and sample, referring to existing rows by local ID."""
    group, dataset = existing["group"], existing["dataset"]
    methods = {row["method_id"]: row for row in (existing["group_method"], existing["dataset_method"])}
    method_system_ids = {method_id: 80 + position for position, method_id in enumerate(methods)}
    method_groups = existing["method_groups"]["rows"]
    group_system_ids = {row["method_group_id"]: 90 + position for position, row in enumerate(method_groups)}
    tables = {
        # A saved project declares its fixed provider row, so the delivery supplies it.
        "data_provider": _lookup(1, **existing["provider"]),
        "method_group": pd.DataFrame([{"system_id": group_system_ids[row["method_group_id"]], **row} for row in method_groups]),
        "location": _lookup(2, **existing["location"]),
        "site": _lookup(3, site_id=group["site_id"], site_name=group["site_name"], location_id=2),
        "method": pd.DataFrame(
            [
                {"system_id": method_system_ids[method_id], **row, "method_group_id": group_system_ids[row["method_group_id"]]}
                for method_id, row in methods.items()
            ]
        ),
        "sample_group": _lookup(
            40,
            sample_group_id=group["sample_group_id"],
            site_id=3,
            method_id=method_system_ids[group["method_id"]],
            sample_group_name=group["sample_group_name"],
        ),
        "sample_type": _lookup(50, **existing["sample_type"]),
        "data_type": _lookup(51, data_type_id=dataset["data_type_id"], data_type_name=dataset["data_type_name"]),
        "master_dataset": _lookup(52, master_set_id=dataset["master_set_id"]),
        "project": _lookup(53, project_id=dataset["project_id"]),
        "sample": pd.DataFrame(
            {
                "system_id": [20],
                "physical_sample_id": [None],
                "sample_group_id": [40],
                "sample_type_id": [50],
                "sample_name": [f"ss-s-{suffix}"],
            }
        ),
        "dataset": pd.DataFrame(
            {
                "system_id": [30],
                "dataset_id": [None],
                "dataset_name": [f"ss-ds-{suffix}"],
                "data_type_id": [51],
                "method_id": [method_system_ids[dataset["method_id"]]],
                "master_set_id": [52],
                "project_id": [53],
            }
        ),
    }
    if with_analysis_entity:
        tables["analysis_entity"] = pd.DataFrame(
            {"system_id": [60], "analysis_entity_id": [None], "physical_sample_id": [20], "dataset_id": [30]}
        )
    return tables


def _written_rows_query(suffix: str) -> str:
    """Return a query that gives the written rows and records as one JSON object."""
    return (
        "SELECT json_build_object("
        "'submission', (SELECT json_agg(json_build_array(submission_id, submission_uuid, data_provider_id)) "
        f"FROM public.tbl_submissions WHERE submission_name = 'ss-sub-{suffix}'), "
        "'dataset', (SELECT json_agg(json_build_array(dataset_id, dataset_uuid, submission_id)) "
        f"FROM public.tbl_datasets WHERE dataset_name = 'ss-ds-{suffix}'), "
        "'sample', (SELECT json_agg(json_build_array(physical_sample_id, physical_sample_uuid, sample_group_id)) "
        f"FROM public.tbl_physical_samples WHERE sample_name = 'ss-s-{suffix}'), "
        "'analysis_entity', (SELECT json_agg(json_build_array(physical_sample_id, dataset_id)) "
        "FROM public.tbl_analysis_entities JOIN public.tbl_physical_samples USING (physical_sample_id) "
        f"WHERE sample_name = 'ss-s-{suffix}'), "
        "'records', (SELECT json_agg(json_build_array(entity_type, submission_id, entity_uuid) ORDER BY entity_type) "
        "FROM public.tbl_submission_tracked_entities JOIN public.tbl_tracked_entity_types USING (tracked_entity_type_id) "
        "WHERE submission_id IN (SELECT submission_id FROM public.tbl_submissions "
        f"WHERE submission_name = 'ss-sub-{suffix}')));"
    )


def _deploy_and_roll_back(deploy_directory: Path, parameters: dict[str, Any], suffix: str, work_directory: Path) -> dict[str, Any]:
    """Run the deploy file without committing it, and return the rows it wrote."""
    deploy_file = next(deploy_directory.glob("*.sql"))
    script, commit, rest = deploy_file.read_text(encoding="utf-8").rpartition("\nCOMMIT;")
    assert commit and not rest.strip(), "The deploy file must end with COMMIT"
    rollback_file = work_directory / f"rollback-{suffix}.sql"
    rollback_file.write_text(f"{script}\n\\echo {CHECK_MARKER}\n{_written_rows_query(suffix)}\nROLLBACK;\n", encoding="utf-8")

    completed = subprocess.run(
        ["psql", "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1", "-f", str(rollback_file)],
        cwd=deploy_directory,
        env={
            **os.environ,
            "PGHOST": parameters["host"],
            "PGPORT": str(parameters["port"]),
            "PGDATABASE": parameters["dbname"],
            "PGUSER": parameters["user"],
            "PGPASSWORD": parameters.get("password", ""),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return json.loads(completed.stdout.split(CHECK_MARKER, 1)[1])


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["inline_insert", "copy_csv", "inline_staging"])
async def test_delivery_deploys_and_is_recorded(tmp_path: Path, strategy: str) -> None:
    parameters = _connection_parameters()
    existing = _existing_rows(parameters)
    first_ids = {
        entity_name: _fetch_one(parameters, f"SELECT coalesce(max({column}), 0) + 1 AS next_id FROM {table}")["next_id"]
        for entity_name, (table, column) in TRACKED_TABLES.items()
    }
    sims = _SimsClient(first_ids)
    suffix = uuid4().hex[:12]
    provider = existing["provider"]
    with_analysis_entity = strategy == "inline_staging"
    tables = _delivery(existing, suffix, with_analysis_entity=with_analysis_entity)
    extra: dict[str, Any] = {
        "tables": tables,
        "target_model": yaml.safe_load(TARGET_MODEL.read_text(encoding="utf-8")),
        "submission_context": {
            "submission_name": f"ss-sub-{suffix}",
            "project_name": "local-disposable-verification",
            "timestamp": datetime.now().isoformat(),
            "datatype": "mal",
            "identifier": suffix,
        },
        "trusted_project_context": TrustedProjectContext(
            project_name="local-disposable-verification",
            provider_code=provider["data_provider_code"],
            provider_schema="disposable",
            scope_name=f"provider://disposable/{suffix}",
            data_provider_id=provider["data_provider_id"],
        ),
        "sims_client": sims,
        "collision_checker": SeadChangeRequestTargetCollisionChecker(**parameters),
        "deploy_strategy": strategy,
    }
    if strategy == "inline_staging":
        extra["staging_target_schema"] = "public"
    ingester = SeadChangeRequestIngester(
        IngesterConfig(
            host=parameters["host"],
            port=parameters["port"],
            dbname=parameters["dbname"],
            user=parameters["user"],
            output_folder=str(tmp_path / "bundle"),
            extra=extra,
        )
    )
    sequences = _sequence_states(parameters)

    result = await ingester.ingest_tables(tables)

    assert result.success is True, result.error_details
    assert result.output_path is not None
    written = _deploy_and_roll_back(Path(result.output_path) / "deploy", parameters, suffix, tmp_path)
    submission_id, submission_uuid = sims.allocated["submission"]
    dataset_id, dataset_uuid = sims.allocated["dataset"]
    sample_id, sample_uuid = sims.allocated["sample"]
    assert written["submission"] == [[submission_id, submission_uuid, provider["data_provider_id"]]]
    assert written["dataset"] == [[dataset_id, dataset_uuid, submission_id]]
    assert written["sample"] == [[sample_id, sample_uuid, existing["group"]["sample_group_id"]]]
    assert written["analysis_entity"] == ([[sample_id, dataset_id]] if with_analysis_entity else None)
    assert written["records"] == [
        ["dataset", submission_id, dataset_uuid],
        ["sample", submission_id, sample_uuid],
        ["submission", submission_id, submission_uuid],
    ]
    assert _sequence_states(parameters) == sequences
    after = _fetch_one(parameters, f"SELECT count(*) AS rows FROM public.tbl_submissions WHERE submission_name = 'ss-sub-{suffix}'")
    assert after["rows"] == 0
