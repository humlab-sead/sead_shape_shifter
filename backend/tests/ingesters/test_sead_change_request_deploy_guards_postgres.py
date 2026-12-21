"""Disposable PostgreSQL tests for the checks and records in a deployed change request.

Each test builds a change request through the ingester and runs its deploy file with ``psql``
against its own schema on a loopback database.

Set ``SEAD_DISPOSABLE_POSTGRES_HOST``, ``_PORT``, ``_DB``, ``_USER`` and, when
needed, ``_PASSWORD``. A skipped run does not satisfy the phase validation
milestones.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd
import psycopg
import pytest
from psycopg import sql

from backend.app.ingesters.protocol import IngesterConfig
from backend.tests.ingesters.tracked_model_helpers import PROVIDER_ID, SUBMISSION_COLUMNS, ProviderRowChecker, tracked_uuid
from ingesters.sead_change_request.contracts import TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester

pytestmark = pytest.mark.integration

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
DIRECT_STRATEGIES = ["inline_insert", "copy_csv"]
ALL_STRATEGIES = [*DIRECT_STRATEGIES, "inline_staging"]
EXISTING_SITE_ID = 700
MISSING_ID = 999
FIRST_IDS = {"submission": 77, "site": 501, "sample_group": 601}


# pylint: disable=unused-argument


class _SimsClient:
    """Allocate IDs in order for each entity, with the UUID that belongs to each ID."""

    def __init__(self) -> None:
        self.next_ids = dict(FIRST_IDS)

    async def resolve_batch(self, items, submission_context) -> dict[str, Any]:
        outcomes = []
        for item in items:
            target_id = self.next_ids[item.entity_name]
            self.next_ids[item.entity_name] += 1
            outcomes.append({"target_id": target_id, "tracked_identity_uuid": tracked_uuid(item.entity_name, target_id)})
        return {"outcomes": outcomes, "binding_set_uuid": "binding-guards", "binding_set_state": "confirmed"}

    async def get_binding_set_state(self, binding_set_uuid: str) -> str:
        return "confirmed"

    async def associate_change_request(self, binding_set_uuid: str, change_request_name: str) -> None:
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


DDL = [
    "CREATE TABLE tbl_tracked_entity_types (tracked_entity_type_id serial PRIMARY KEY, entity_type text NOT NULL UNIQUE)",
    (
        "CREATE TABLE tbl_submissions (submission_id integer PRIMARY KEY, submission_uuid uuid NOT NULL, submission_state_id integer, "
        "biblio_id integer, upload_date date, submission_date date, submission_identifier text, issue_identifier text, author text, "
        "notes text, data_provider_id integer, submission_name text, source_name text, data_types text)"
    ),
    (
        "CREATE TABLE tbl_submission_tracked_entities (submission_tracked_entity_id serial PRIMARY KEY, "
        "submission_id integer NOT NULL REFERENCES tbl_submissions, "
        "tracked_entity_type_id integer NOT NULL REFERENCES tbl_tracked_entity_types, entity_uuid uuid NOT NULL UNIQUE)"
    ),
    "CREATE TABLE tbl_sites (site_id integer PRIMARY KEY, site_uuid uuid NOT NULL, site_name text NOT NULL)",
    (
        "CREATE TABLE tbl_sample_groups (sample_group_id integer PRIMARY KEY, sample_group_uuid uuid NOT NULL, "
        "site_id integer NOT NULL, related_site_id integer)"
    ),
    "CREATE TABLE tbl_site_notes (site_note_id serial PRIMARY KEY, site_id integer NOT NULL, note text NOT NULL)",
    "INSERT INTO tbl_tracked_entity_types (entity_type) VALUES ('submission'), ('site'), ('sample_group')",
    f"INSERT INTO tbl_sites (site_id, site_uuid, site_name) VALUES ({EXISTING_SITE_ID}, gen_random_uuid(), 'Old name')",
]
TABLES = ["tbl_submissions", "tbl_submission_tracked_entities", "tbl_sites", "tbl_sample_groups", "tbl_site_notes"]


@pytest.fixture(name="schema")
def _schema() -> Generator[str, None, None]:
    """Create the target tables in their own schema and drop it afterwards."""
    parameters = _connection_parameters()
    schema_name = f"shifter_guards_{uuid4().hex[:12]}"
    identifier = sql.Identifier(schema_name)
    with psycopg.connect(**parameters, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        connection.execute(sql.SQL("SET search_path TO {}").format(identifier))
        for statement in DDL:
            connection.execute(statement)  # type: ignore[arg-type]
    try:
        yield schema_name
    finally:
        with psycopg.connect(**parameters, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(identifier))


def _query(schema: str, query: str) -> list[tuple]:
    with psycopg.connect(**_connection_parameters(), autocommit=True) as connection:
        connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        cursor = connection.execute(query)  # type: ignore[arg-type]
        return cursor.fetchall() if cursor.description else []


def _row_counts(schema: str) -> dict[str, int]:
    return {table: _query(schema, f"SELECT count(*) FROM {table}")[0][0] for table in TABLES}


def _sequence_values(schema: str) -> dict[str, int | None]:
    """Return the last value of each sequence in the schema; None for a sequence that was never used."""
    return dict(_query(schema, f"SELECT sequencename::text, last_value FROM pg_sequences WHERE schemaname = '{schema}'"))


def _target_model() -> dict[str, Any]:
    """Return a tracked parent, a tracked table with an unconstrained reference and a child table."""
    return {
        "model": {"name": "Disposable Guard Model", "version": "0.1.0"},
        "constraints": [],
        "entities": {
            "submission_state": {"role": "classifier", "public_id": "submission_state_id", "target_table": "tbl_submission_states"},
            "data_provider": {"role": "lookup", "public_id": "data_provider_id", "target_table": "tbl_data_providers"},
            "submission": {
                "role": "fact",
                "public_id": "submission_id",
                "public_uuid": "submission_uuid",
                "target_table": "tbl_submissions",
                "columns": SUBMISSION_COLUMNS,
            },
            "site": {
                "role": "fact",
                "public_id": "site_id",
                "public_uuid": "site_uuid",
                "target_table": "tbl_sites",
                "columns": {"site_name": {}},
            },
            "sample_group": {
                "role": "fact",
                "public_id": "sample_group_id",
                "public_uuid": "sample_group_uuid",
                "target_table": "tbl_sample_groups",
                "columns": {"related_site_id": {"type": "integer", "reference_entity": "site"}},
                "foreign_keys": [{"entity": "site", "required": True}],
            },
            "site_note": {
                "role": "fact",
                "public_id": "site_note_id",
                "target_table": "tbl_site_notes",
                "columns": {"note": {}},
                "aggregate_parent": "site",
                "foreign_keys": [{"entity": "site", "required": True}],
            },
        },
    }


def _tables(related_site_ids: tuple[int | None, ...] = (None,), *, site_note: bool = False) -> dict[str, pd.DataFrame]:
    """Return one new site with a sample group for each related site ID, and optionally a note on the site."""
    count = len(related_site_ids)
    tables = {
        "site": pd.DataFrame({"system_id": [1], "site_id": [None], "site_name": ["New site"]}),
        "sample_group": pd.DataFrame(
            {
                "system_id": list(range(10, 10 + count)),
                "sample_group_id": [None] * count,
                "site_id": [1] * count,
                "related_site_id": pd.Series(list(related_site_ids), dtype="Int64"),
            }
        ),
    }
    if site_note:
        tables["site_note"] = pd.DataFrame({"system_id": [100], "site_note_id": [None], "site_id": [1], "note": ["A note"]})
    return tables


def _update_tables(site_id: int) -> dict[str, pd.DataFrame]:
    """Return a rename of one existing site, with a new sample group in it."""
    tables = _tables()
    tables["site"] = pd.DataFrame({"system_id": [1], "site_id": [site_id], "site_name": ["New name"], "site_name__existing": ["Old name"]})
    return tables


async def _generate(tables: dict[str, pd.DataFrame], strategy: str, schema: str, output_folder: Path, **extra: Any) -> Path:
    """Build a change request and return the directory with its deploy file."""
    config_extra: dict[str, Any] = {
        "tables": tables,
        "target_model": _target_model(),
        "submission_context": {
            "submission_name": "guard-submission",
            "project_name": "guard-project",
            "timestamp": "2026-12-20T10:00:00",
            "datatype": "mal",
            "identifier": "GUARD_CASE",
        },
        "trusted_project_context": TrustedProjectContext(
            project_name="guard-project",
            provider_code="SEAD",
            provider_schema="test-pilot",
            scope_name="provider://guard-test",
            data_provider_id=PROVIDER_ID,
        ),
        "sims_client": _SimsClient(),
        "collision_checker": ProviderRowChecker(),
        "deploy_strategy": strategy,
        **extra,
    }
    if strategy == "inline_staging":
        config_extra["staging_target_schema"] = schema
    ingester = SeadChangeRequestIngester(
        IngesterConfig(
            host="localhost",
            port=5432,
            dbname="disposable",
            user="disposable",
            output_folder=str(output_folder),
            extra=config_extra,
        )
    )

    result = await ingester.ingest_tables(tables)

    assert result.success is True, result.error_details
    assert result.output_path is not None
    return Path(result.output_path) / "deploy"


def _deploy(deploy_directory: Path, schema: str, *, stop_on_error: bool = True) -> subprocess.CompletedProcess[str]:
    """Run the deploy file with ``psql``, with the test schema as the search path."""
    parameters = _connection_parameters()
    deploy_file = next(deploy_directory.glob("*.sql"))
    command = ["psql", "-X", "-q", "-v", f"ON_ERROR_STOP={int(stop_on_error)}", "-f", deploy_file.name]
    environment = {
        **os.environ,
        "PGHOST": parameters["host"],
        "PGPORT": str(parameters["port"]),
        "PGDATABASE": parameters["dbname"],
        "PGUSER": parameters["user"],
        "PGPASSWORD": parameters.get("password", ""),
        "PGOPTIONS": f"-c search_path={schema}",
    }
    return subprocess.run(command, cwd=deploy_directory, env=environment, capture_output=True, text=True, check=False)


def _assert_fails_without_writing(deploy_directory: Path, schema: str, message: str) -> None:
    before = _row_counts(schema)

    completed = _deploy(deploy_directory, schema)

    assert completed.returncode != 0
    assert message in completed.stderr
    assert _row_counts(schema) == before


UPDATE_SETTINGS = {"mutable_fields_by_entity": {"site": ["site_name"]}, "existing_row_update_entities": ["site"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", DIRECT_STRATEGIES)
async def test_update_of_an_existing_row_succeeds(schema: str, tmp_path: Path, strategy: str) -> None:
    directory = await _generate(_update_tables(EXISTING_SITE_ID), strategy, schema, tmp_path, **UPDATE_SETTINGS)

    completed = _deploy(directory, schema)

    assert completed.returncode == 0, completed.stderr
    assert _query(schema, "SELECT site_name FROM tbl_sites") == [("New name",)]


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", DIRECT_STRATEGIES)
async def test_update_of_a_missing_row_fails(schema: str, tmp_path: Path, strategy: str) -> None:
    directory = await _generate(_update_tables(MISSING_ID), strategy, schema, tmp_path, **UPDATE_SETTINGS)

    _assert_fails_without_writing(directory, schema, f"matched no row with site_id = {MISSING_ID}")


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ALL_STRATEGIES)
async def test_reference_to_a_missing_row_fails(schema: str, tmp_path: Path, strategy: str) -> None:
    directory = await _generate(_tables((MISSING_ID,)), strategy, schema, tmp_path)

    _assert_fails_without_writing(directory, schema, f"tbl_sample_groups.related_site_id refers to a missing row with ID {MISSING_ID}")


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ALL_STRATEGIES)
async def test_references_to_an_existing_row_an_added_row_and_null_succeed(schema: str, tmp_path: Path, strategy: str) -> None:
    directory = await _generate(_tables((EXISTING_SITE_ID, FIRST_IDS["site"], None)), strategy, schema, tmp_path)

    completed = _deploy(directory, schema)

    assert completed.returncode == 0, completed.stderr
    assert _query(schema, "SELECT related_site_id FROM tbl_sample_groups ORDER BY sample_group_id") == [
        (EXISTING_SITE_ID,),
        (FIRST_IDS["site"],),
        (None,),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ALL_STRATEGIES)
async def test_each_tracked_insert_is_recorded_once(schema: str, tmp_path: Path, strategy: str) -> None:
    """Child rows, which only inline staging can add, are not recorded."""
    has_child = strategy == "inline_staging"
    directory = await _generate(_tables((None, None), site_note=has_child), strategy, schema, tmp_path)

    completed = _deploy(directory, schema)

    assert completed.returncode == 0, completed.stderr
    records = _query(
        schema,
        "SELECT entity_type, submission_id, entity_uuid::text FROM tbl_submission_tracked_entities "
        "JOIN tbl_tracked_entity_types USING (tracked_entity_type_id) ORDER BY entity_type, entity_uuid",
    )
    submission_id = FIRST_IDS["submission"]
    added = [("submission", submission_id), ("site", 501), ("sample_group", 601), ("sample_group", 602)]
    assert records == sorted(
        ((entity, submission_id, tracked_uuid(entity, target_id)) for entity, target_id in added), key=lambda row: (row[0], row[2])
    )
    stored = _query(
        schema,
        "SELECT submission_uuid::text FROM tbl_submissions UNION ALL SELECT site_uuid::text FROM tbl_sites WHERE site_id <> 700 "
        "UNION ALL SELECT sample_group_uuid::text FROM tbl_sample_groups",
    )
    assert sorted(uuid for (uuid,) in stored) == sorted(uuid for _, _, uuid in records)
    assert _query(schema, "SELECT count(*) FROM tbl_site_notes") == [(1 if has_child else 0,)]


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ALL_STRATEGIES)
async def test_an_entity_type_missing_from_the_database_fails(schema: str, tmp_path: Path, strategy: str) -> None:
    _query(schema, "DELETE FROM tbl_tracked_entity_types WHERE entity_type = 'sample_group'")
    directory = await _generate(_tables(), strategy, schema, tmp_path)

    _assert_fails_without_writing(directory, schema, "Recorded 0 of 1 tracked row(s) of sample_group")


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_on_error", [True, False])
@pytest.mark.parametrize("strategy", ALL_STRATEGIES)
async def test_a_dry_run_deploy_file_changes_no_rows_or_sequences(schema: str, tmp_path: Path, strategy: str, stop_on_error: bool) -> None:
    """The error at the start holds even when ``psql`` continues with the remaining statements."""
    has_child = strategy == "inline_staging"
    directory = await _generate(_tables((None, None), site_note=has_child), strategy, schema, tmp_path, dry_run=True)
    rows_before, sequences_before = _row_counts(schema), _sequence_values(schema)
    assert len(sequences_before) == 3

    completed = _deploy(directory, schema, stop_on_error=stop_on_error)

    assert "This change request is from a dry run" in completed.stderr
    assert (completed.returncode != 0) is stop_on_error
    assert _row_counts(schema) == rows_before
    assert _sequence_values(schema) == sequences_before
