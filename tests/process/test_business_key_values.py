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
from src.validators.data_validators import BusinessKeyValuesValidator


def _normalizer(
    keys: list[str],
    source: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
    *,
    bound: bool = True,
    enforce: bool = True,
    entity_config: dict | None = None,
) -> ShapeShifter:
    """Returns a ShapeShifter with one entity named `site` whose extracted rows are `source`.

    A bound project names a data provider code and provider schema, as SIMS-tracked projects do.
    `entity_config` is merged into the `site` entity config, for example to set `drop_empty_rows` or `unnest`.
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
                    **(entity_config or {}),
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


_UNNEST_CONFIG: dict = {
    "unnest": {
        "id_vars": ["site_code"],
        "value_vars": ["measure_a", "measure_b"],
        "var_name": "variable",
        "value_name": "value",
    },
    "check_functional_dependency": False,
}


class TestKeyCheckAfterDropEmptyRows:
    """The key check runs on the rows that remain after `drop_empty_rows`."""

    @pytest.mark.asyncio
    async def test_dropped_rows_with_missing_key_pass(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Rows with a null or empty `EVNr` are dropped, so they are not checked."""
        source = pd.DataFrame({"Fustel": ["A", "B", "C"], "EVNr": ["1", None, ""]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, entity_config={"drop_empty_rows": ["EVNr"]})

        output = await _process_site(normalizer)

        assert output["EVNr"].tolist() == ["1"]

    @pytest.mark.asyncio
    async def test_dropped_rows_that_repeat_a_key_pass(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Two dropped rows that would repeat the same key combination are not reported."""
        source = pd.DataFrame({"Fustel": ["A", "A", "B"], "EVNr": [None, None, "2"]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, entity_config={"drop_empty_rows": ["EVNr"]})

        output = await _process_site(normalizer)

        assert output["Fustel"].tolist() == ["B"]

    @pytest.mark.asyncio
    async def test_unnest_early_path_dropped_row_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The subset is available right after unnest, so the melted row without a value is dropped there."""
        source = pd.DataFrame({"site_code": ["a", "b"], "measure_a": [1.0, 2.0], "measure_b": [None, 3.0]})
        normalizer = _normalizer(
            ["site_code", "variable", "value"],
            source,
            monkeypatch,
            entity_config={**_UNNEST_CONFIG, "drop_empty_rows": ["value"]},
        )

        output = await _process_site(normalizer)

        assert len(output) == 3
        assert output["value"].notna().all()

    @pytest.mark.asyncio
    async def test_unnest_late_path_dropped_row_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When the early drop cannot run, for example a subset column added by the `after_unnest` link, the final drop still runs first."""
        source = pd.DataFrame({"site_code": ["a", "b"], "measure_a": [1.0, 2.0], "measure_b": [None, 3.0]})
        normalizer = _normalizer(
            ["site_code", "variable", "value"],
            source,
            monkeypatch,
            entity_config={**_UNNEST_CONFIG, "drop_empty_rows": ["value"]},
        )
        monkeypatch.setattr(normalizer, "_drop_empty_rows_if_ready", lambda *_args, **_kwargs: False)

        output = await _process_site(normalizer)

        assert len(output) == 3
        assert output["value"].notna().all()

    @pytest.mark.asyncio
    async def test_kept_row_with_missing_key_still_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """`drop_empty_rows` on `Fustel` keeps a row whose `EVNr` is null, so the key check rejects it."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", None]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, entity_config={"drop_empty_rows": ["Fustel"]})

        with pytest.raises(MissingBusinessKeyError) as excinfo:
            await _process_site(normalizer)

        assert excinfo.value.missing_keys == ["EVNr"]

    @pytest.mark.asyncio
    async def test_whitespace_only_key_is_dropped_before_check(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """`drop_empty_rows` treats whitespace-only text as empty before the key check."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", "  "]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, entity_config={"drop_empty_rows": ["EVNr"]})

        output = await _process_site(normalizer)

        assert output["Fustel"].tolist() == ["A"]
        assert output["EVNr"].tolist() == ["1"]

    @pytest.mark.asyncio
    async def test_repeated_key_on_kept_rows_still_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Rows that remain after `drop_empty_rows` are still checked for repeated key combinations."""
        source = pd.DataFrame({"Fustel": ["A", "A", "B"], "EVNr": ["1", "1", None]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, entity_config={"drop_empty_rows": ["EVNr"]})

        with pytest.raises(MissingBusinessKeyError) as excinfo:
            await _process_site(normalizer)

        assert "same value" in str(excinfo.value)

    @pytest.mark.asyncio
    async def test_data_validation_reports_no_missing_key_for_dropped_rows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Data validation reads the output built with enforcement off, so dropped rows are not reported."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", None]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, enforce=False, entity_config={"drop_empty_rows": ["EVNr"]})

        output = await _process_site(normalizer)

        assert not BusinessKeyValuesValidator.validate(output, ["Fustel", "EVNr"], "site", bound=True)

    @pytest.mark.asyncio
    async def test_data_validation_reports_missing_key_without_drop_empty_rows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Control case: the same data without `drop_empty_rows` gives one `MISSING_KEY_VALUE` error."""
        source = pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", None]})
        normalizer = _normalizer(["Fustel", "EVNr"], source, monkeypatch, enforce=False)

        output = await _process_site(normalizer)

        issues = BusinessKeyValuesValidator.validate(output, ["Fustel", "EVNr"], "site", bound=True)
        assert [issue.code for issue in issues] == ["MISSING_KEY_VALUE"]


class TestNullableKeys:
    """A column declared in `nullable_keys` may hold a missing value; the data stays NULL."""

    @pytest.mark.asyncio
    async def test_blank_in_declared_column_passes_and_becomes_na(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A bound, enforced project accepts a blank in a declared column and writes NA to the output."""
        source = pd.DataFrame({"a": ["A", "B"], "b": ["", "x"]})
        normalizer = _normalizer(["a", "b"], source, monkeypatch, entity_config={"nullable_keys": ["b"]})

        output = await _process_site(normalizer)

        assert pd.isna(output.loc[0, "b"])
        assert output.loc[1, "b"] == "x"

    @pytest.mark.asyncio
    async def test_same_data_without_the_declaration_is_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Control: without `nullable_keys` the blank is a missing key value."""
        source = pd.DataFrame({"a": ["A", "B"], "b": ["", "x"]})
        normalizer = _normalizer(["a", "b"], source, monkeypatch)

        with pytest.raises(MissingBusinessKeyError) as excinfo:
            await _process_site(normalizer)

        assert excinfo.value.missing_keys == ["b"]

    @pytest.mark.asyncio
    async def test_missing_value_in_undeclared_column_is_still_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Only the declared column is allowed to be missing."""
        source = pd.DataFrame({"a": [None, "B"], "b": ["", "x"]})
        normalizer = _normalizer(["a", "b"], source, monkeypatch, entity_config={"nullable_keys": ["b"]})

        with pytest.raises(MissingBusinessKeyError) as excinfo:
            await _process_site(normalizer)

        assert excinfo.value.missing_keys == ["a"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("first", "second"),
        [("", float("nan")), ("  ", None), ("", "   "), (None, float("nan"))],
        ids=["empty-nan", "whitespace-none", "empty-whitespace", "none-nan"],
    )
    async def test_kinds_of_missing_value_count_as_one_value(self, monkeypatch: pytest.MonkeyPatch, first, second) -> None:
        """Two rows that differ only in the kind of missing value are repeated rows."""
        source = pd.DataFrame({"a": ["A", "A"], "b": pd.Series([first, second], dtype=object)})
        normalizer = _normalizer(["a", "b"], source, monkeypatch, entity_config={"nullable_keys": ["b"]})

        with pytest.raises(MissingBusinessKeyError, match="more than one row has the same value"):
            await _process_site(normalizer)

    @pytest.mark.asyncio
    async def test_numeric_declared_column_keeps_its_dtype(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A missing value in a numeric declared column stays NaN, so the output column stays numeric."""
        source = pd.DataFrame({"a": ["A", "B", "C"], "depth": [1.5, None, 2.0]})
        normalizer = _normalizer(["a", "depth"], source, monkeypatch, entity_config={"nullable_keys": ["depth"]})

        output = await _process_site(normalizer)

        assert output["depth"].dtype == "float64"
        assert output["depth"].isna().tolist() == [False, True, False]

    @pytest.mark.asyncio
    async def test_two_missing_values_in_a_numeric_declared_column_are_repeated_keys(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Two NaN values in a numeric declared column count as the same value."""
        source = pd.DataFrame({"a": ["A", "A"], "depth": [None, float("nan")]}).astype({"depth": "float64"})
        normalizer = _normalizer(["a", "depth"], source, monkeypatch, entity_config={"nullable_keys": ["depth"]})

        with pytest.raises(MissingBusinessKeyError, match="more than one row has the same value"):
            await _process_site(normalizer)

    @pytest.mark.asyncio
    async def test_row_with_every_key_column_missing_is_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """At least one key column must have a value in every row."""
        source = pd.DataFrame({"a": ["A", None], "b": ["x", ""], "c": ["p", "q"]})
        normalizer = _normalizer(["a", "b"], source, monkeypatch, entity_config={"nullable_keys": ["a", "b"]})

        with pytest.raises(MissingBusinessKeyError, match="no value in any key column"):
            await _process_site(normalizer)

    @pytest.mark.asyncio
    async def test_unbound_project_logs_and_does_not_raise(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An unbound project only gets warnings for a row with no key value."""
        source = pd.DataFrame({"a": ["A", None], "b": ["x", ""]})
        normalizer = _normalizer(["a", "b"], source, monkeypatch, bound=False, entity_config={"nullable_keys": ["a", "b"]})

        output = await _process_site(normalizer)

        assert len(output) == 2
