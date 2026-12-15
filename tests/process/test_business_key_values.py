"""Regression tests for business key values in processed entity output.

A business key cell must be present and the key combination must be unique. Before this rule,
only Change Request dispatch rejected a null key, so the same data passed normalization and
failed later when a fixed entity was saved or dispatched.

The tests call the key check the normalizer runs after each entity is built, so they do not
need a data source or the full pipeline.
"""

from unittest.mock import AsyncMock

import pandas as pd
import pytest

from src.exceptions import MissingBusinessKeyError
from src.extract import SubsetService
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter


def _normalizer(
    keys: list[str], source: pd.DataFrame, monkeypatch: pytest.MonkeyPatch, *, bound: bool = True, enforce: bool = True
) -> ShapeShifter:
    """Returns a ShapeShifter with one entity named `site` whose extracted rows are `source`.

    A bound project names a data provider code and provider schema, as SIMS-tracked projects do.
    """
    metadata: dict[str, str] = {"data_provider_code": "provider-code", "provider_schema": "schema-code"} if bound else {}
    project = ShapeShiftProject(
        cfg={
            "metadata": metadata,
            "entities": {
                "site": {
                    "type": "entity",
                    "public_id": "site_id",
                    "columns": list(source.columns),
                    "keys": keys,
                }
            },
        }
    )
    normalizer = ShapeShifter(project=project, enforce_business_keys=enforce)
    monkeypatch.setattr(normalizer, "get_subset", AsyncMock(return_value=source))
    return normalizer


async def _process_site(normalizer: ShapeShifter) -> pd.DataFrame:
    """Runs the site entity through the pipeline and always releases the workspace."""
    try:
        await normalizer._process_entity("site", SubsetService())  # pylint: disable=protected-access
        return normalizer.table_store["site"]
    finally:
        normalizer.duckdb_workspace.close()
        normalizer.loaders.close_all()


class TestBusinessKeyValues:
    """Keys that identify rows must have a value in every row."""

    @pytest.mark.asyncio
    async def test_null_key_value_is_rejected_with_entity_row_and_column(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A null in one key column of one row names the entity, column and row."""
        source = pd.DataFrame({"Fustel": ["A", "B", "C"], "EVNr": ["1", None, "3"]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch)

        with pytest.raises(MissingBusinessKeyError) as excinfo:
            await _process_site(normalizer)

        assert excinfo.value.entity_name == "site"
        assert excinfo.value.missing_keys == ["EVNr"]
        assert "row" in str(excinfo.value)

    @pytest.mark.asyncio
    async def test_blank_key_value_is_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An empty or whitespace-only text value counts as missing, as in the fixed-entity save."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", "  "]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch)

        with pytest.raises(MissingBusinessKeyError):
            await _process_site(normalizer)

    @pytest.mark.asyncio
    async def test_unbound_project_only_warns_about_null_key_value(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A project without a provider binding keeps its rows and gets a warning instead of an error."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", None]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, bound=False)

        output = await _process_site(normalizer)

        assert len(output) == 2

    @pytest.mark.asyncio
    async def test_bound_project_keeps_rows_when_enforcement_is_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Validation and preview turn enforcement off, so they can show every row and report the finding."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", None]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, bound=True, enforce=False)

        output = await _process_site(normalizer)

        assert len(output) == 2

    @pytest.mark.asyncio
    async def test_duplicate_key_values_are_rejected_in_a_bound_project(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Two rows with the same key combination fail instead of only logging an error."""
        source = pd.DataFrame({"Fustel": ["A", "A"], "EVNr": ["1", "1"]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch)

        with pytest.raises(MissingBusinessKeyError) as excinfo:
            await _process_site(normalizer)

        assert excinfo.value.entity_name == "site"
        assert "same value" in str(excinfo.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bound, enforce", [(False, True), (True, False)])
    async def test_duplicate_key_values_only_log_when_not_enforced(
        self, monkeypatch: pytest.MonkeyPatch, bound: bool, enforce: bool
    ) -> None:
        """An unbound project, or a run with enforcement off, keeps the rows and logs the duplicate."""
        source = pd.DataFrame({"Fustel": ["A", "A"], "EVNr": ["1", "1"]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, bound=bound, enforce=enforce)

        output = await _process_site(normalizer)

        assert len(output) == 2

    @pytest.mark.asyncio
    async def test_nullable_column_outside_keys_is_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Keying on Fustel alone lets EVNr stay null: only key columns are checked."""
        source = pd.DataFrame({"Fustel": ["A", "B", "C"], "EVNr": ["1", None, "3"]})
        normalizer = _normalizer(["Fustel"], source, monkeypatch)

        output = await _process_site(normalizer)

        assert output["Fustel"].tolist() == ["A", "B", "C"]
        assert output["EVNr"].isna().tolist() == [False, True, False]

    @pytest.mark.asyncio
    async def test_entity_without_keys_is_not_checked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Empty `keys` is allowed, so null values and repeated rows pass."""
        source = pd.DataFrame({"Fustel": ["A", "A"], "EVNr": [None, None]})
        normalizer = _normalizer([], source, monkeypatch)

        output = await _process_site(normalizer)

        assert len(output) == 2

    @pytest.mark.asyncio
    async def test_managed_identity_key_is_not_reported_as_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """`system_id` is added after the key check, so a key list that names it still passes."""
        source = pd.DataFrame({"Fustel": ["A", "B"]})
        normalizer = _normalizer(["system_id", "Fustel"], source, monkeypatch)

        output = await _process_site(normalizer)

        assert output["system_id"].tolist() == [1, 2]
