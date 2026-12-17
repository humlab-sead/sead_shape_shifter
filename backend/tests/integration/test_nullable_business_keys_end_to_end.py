"""End-to-end test for `nullable_keys`, using a project shaped like the Strucke case.

A CSV file has rows with no material and rows with no species. The `abundance` entity declares both columns
in `nullable_keys`. The `species` and `abundance_element` entities are parents built from those columns and drop
the empty rows with `drop_empty_rows` instead of declaring the column.

The test follows the data through three steps without any external service:

1. normalization keeps the missing values as NULL and writes no placeholder text;
2. data validation reports the missing values as warnings;
3. the Change Request ingester reports the missing required `taxon_id` before SIMS is called, so nothing is dispatched.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pandas as pd
import pytest

from backend.app.ingesters import IngesterConfig
from backend.app.validators.data_validation_orchestrator import DataValidationOrchestrator, TableStoreDataFetchStrategy
from ingesters.sead_change_request.contracts import TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter

# pylint: disable=redefined-outer-name

RAW_CSV = "row_no,sample_name,material,species,count\n1,S1,leaf,Betula,3\n2,S1,,Pinus,1\n3,S1,leaf,,2\n4,S2,leaf,,5\n"
SCOPE_NAME = "provider://nullable-e2e/test-schema"
PLACEHOLDERS = {"", "<missing>"}


def _project(csv_path: Path, tmp_path: Path) -> ShapeShiftProject:
    """Builds a bound project with the Strucke-shaped entities."""
    return ShapeShiftProject(
        cfg={
            "metadata": {"data_provider_code": "nullable-e2e", "provider_schema": "test-schema"},
            "entities": {
                "raw": {
                    "type": "csv",
                    "options": {"filename": str(csv_path)},
                    "columns": ["row_no", "sample_name", "material", "species", "count"],
                    "keys": ["row_no"],
                },
                "species": {
                    "type": "entity",
                    "source": "raw",
                    "columns": ["species"],
                    "keys": ["species"],
                    "public_id": "taxon_id",
                    "drop_duplicates": ["species"],
                    "drop_empty_rows": ["species"],
                },
                "abundance_element": {
                    "type": "entity",
                    "source": "raw",
                    "columns": ["material"],
                    "keys": ["material"],
                    "public_id": "abundance_element_id",
                    "drop_duplicates": ["material"],
                    "drop_empty_rows": ["material"],
                },
                "abundance": {
                    "type": "entity",
                    "source": "raw",
                    "columns": ["row_no", "sample_name", "material", "species", "count"],
                    "keys": ["sample_name", "material", "species"],
                    "nullable_keys": ["material", "species"],
                    "public_id": "abundance_id",
                    "foreign_keys": [
                        {
                            "entity": "abundance_element",
                            "local_keys": ["material"],
                            "remote_keys": ["material"],
                            "how": "left",
                            "constraints": {"allow_null_keys": True},
                        },
                        {
                            "entity": "species",
                            "local_keys": ["species"],
                            "remote_keys": ["species"],
                            "how": "left",
                            "constraints": {"allow_null_keys": True},
                        },
                    ],
                },
            },
        },
        filename=str(tmp_path / "project.yml"),
    )


def _target_model() -> dict[str, Any]:
    """Builds a small target model in which `abundance` requires a taxon and allows a missing abundance element."""
    return {
        "model": {"name": "Nullable Keys Test Model", "version": "0.1.0"},
        "entities": {
            "species": {"role": "lookup", "public_id": "taxon_id", "target_table": "tbl_taxa_tree_master"},
            "abundance_element": {"role": "lookup", "public_id": "abundance_element_id", "target_table": "tbl_abundance_elements"},
            "abundance": {
                "role": "fact",
                "public_id": "abundance_id",
                "target_table": "tbl_abundances",
                "foreign_keys": [
                    {"entity": "species", "required": True},
                    {"entity": "abundance_element", "required": False},
                ],
            },
        },
        "constraints": [],
    }


def _string_cells(frame: pd.DataFrame) -> list[str]:
    """Returns every non-missing text cell of a frame."""
    return [value for column in frame.columns for value in frame[column] if isinstance(value, str)]


@pytest.fixture
async def normalized(tmp_path: Path):
    """Normalizes the project with business keys enforced, then releases the workspace."""
    csv_path = tmp_path / "raw.csv"
    csv_path.write_text(RAW_CSV, encoding="utf-8")
    project = _project(csv_path, tmp_path)
    normalizer = ShapeShifter(project=project)
    try:
        await normalizer.normalize()
        yield project, normalizer
    finally:
        normalizer.duckdb_workspace.close()
        normalizer.loaders.close_all()


@pytest.mark.asyncio
async def test_missing_declared_key_values_stay_null_and_are_reported_as_warnings_and_the_change_request_is_not_dispatched(
    normalized, tmp_path: Path
) -> None:
    project, normalizer = normalized
    species: pd.DataFrame = normalizer.table_store["species"]
    element: pd.DataFrame = normalizer.table_store["abundance_element"]
    abundance: pd.DataFrame = normalizer.table_store["abundance"]

    # Step 1: normalization passed with the default `enforce_business_keys=True`.
    assert element["material"].tolist() == ["leaf"]
    assert sorted(species["species"].tolist()) == ["Betula", "Pinus"]
    assert pd.isna(abundance.loc[abundance["row_no"] == 2, "abundance_element_id"]).all()
    assert pd.isna(abundance.loc[abundance["row_no"] == 2, "material"]).all()
    assert pd.isna(abundance.loc[abundance["row_no"].isin([3, 4]), "taxon_id"]).all()
    assert pd.isna(abundance.loc[abundance["row_no"].isin([3, 4]), "species"]).all()
    for name in ("species", "abundance_element", "abundance"):
        cells = _string_cells(normalizer.table_store[name])
        assert not [cell for cell in cells if cell in PLACEHOLDERS or not cell.strip()], name

    # Step 2: data validation reports warnings only.
    orchestrator = DataValidationOrchestrator(TableStoreDataFetchStrategy(normalizer.table_store))
    issues = await orchestrator.validate_all_entities(project, "nullable-e2e")
    missing = [issue for issue in issues if issue.code == "MISSING_KEY_VALUE"]
    assert sorted((issue.entity, issue.column, issue.severity) for issue in missing) == [
        ("abundance", "material", "warning"),
        ("abundance", "species", "warning"),
    ]
    assert {issue.column: "row(s)" in issue.message for issue in missing} == {"material": True, "species": True}
    assert "has a missing value in 1 row(s)" in next(i.message for i in missing if i.column == "material")
    assert "has a missing value in 2 row(s)" in next(i.message for i in missing if i.column == "species")
    assert not [issue for issue in issues if issue.severity == "error"]

    # Step 3: the Change Request stops at the missing `taxon_id` before SIMS is called.
    tables = {name: normalizer.table_store[name] for name in ("species", "abundance_element", "abundance")}
    sims_client = AsyncMock()
    output_folder = tmp_path / "output"
    output_folder.mkdir()
    trusted_context = TrustedProjectContext(
        project_name="nullable-e2e",
        provider_code="nullable-e2e",
        provider_schema="test-schema",
        scope_name=SCOPE_NAME,
        data_provider_id=51,
        business_keys={name: tuple(project.get_table(name).safe_keys) for name in tables},
        nullable_keys={name: tuple(project.get_table(name).nullable_keys) for name in tables if project.get_table(name).nullable_keys},
    )
    ingester = SeadChangeRequestIngester(
        IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            output_folder=str(output_folder),
            extra={
                "tables": tables,
                "target_model": _target_model(),
                "submission_context": {
                    "submission_name": "nullable-e2e",
                    "project_name": "nullable-e2e",
                    "timestamp": "2026-12-17T09:00:00",
                    "datatype": "mal",
                    "identifier": "NULLABLE_E2E",
                    "description": "nullable keys end-to-end test",
                    "issue_identifier": "NNN",
                    "author": "test",
                    "data_provider_code": "nullable-e2e",
                    "scope_name": SCOPE_NAME,
                },
                "trusted_project_context": trusted_context,
                "sims_client": sims_client,
            },
        )
    )

    validation = await ingester.validate_tables(tables)
    dispatch = await ingester.ingest_tables(tables, validate_first=False)

    assert validation.is_valid is False
    assert any("Entity 'abundance' has 2 missing required FK value(s) for 'taxon_id'" in error for error in validation.errors)
    assert dispatch.success is False
    assert not sims_client.mock_calls
    assert not list(output_folder.iterdir())
