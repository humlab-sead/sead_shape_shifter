"""Bootstraps a project from a workbook, then loads it, normalizes it and compares the values.

The `system_id` values used here are not 1, 2, 3, so that generated values cannot pass for stored ones.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml

from src.dispatch import Dispatchers
from src.excel_bootstrap import CheckResult, ProjectEntity, ProjectSettings, build_project, check_workbook, write_project
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter
from src.specifications import CompositeProjectSpecification
from src.target_model.models import TargetModel
from src.types.fixed_entity_types import is_missing_fixed_entity_value as is_blank
from tests.excel_bootstrap.workbook_builder import target_model, write_workbook

SETTINGS = ProjectSettings(name="round_trip", data_provider_code="code", provider_schema="test/code")


class Bootstrapped:
    """A written project with the check result and entities it was built from."""

    def __init__(self, directory: Path, checked: CheckResult, entities: list[ProjectEntity]) -> None:
        self.checked: CheckResult = checked
        self.entities: dict[str, ProjectEntity] = {entity.name: entity for entity in entities}
        self.project: ShapeShiftProject = ShapeShiftProject.from_file(str(directory / "shapeshifter.yml"))
        self.tables: dict[str, pd.DataFrame] = {}

    async def normalize(self) -> "Bootstrapped":
        self.tables = dict((await ShapeShifter(project=self.project).normalize()).table_store.items())
        return self

    def column(self, entity: str, name: str) -> list[Any]:
        return [None if is_blank(value) else value for value in self.tables[entity][name].tolist()]

    def assert_values_unchanged(self) -> None:
        """Compares every column of every sheet with the workbook, and checks that no other column appears."""
        assert self.checked.sheets
        for sheet in self.checked.sheets:
            entity: ProjectEntity = self.entities[sheet.entity_name]
            assert sorted(self.tables[sheet.entity_name].columns) == sorted(entity.columns)
            for position, name in enumerate(sheet.columns):
                expected: list[Any] = [_expected(row[position], entity.column_types[name]) for row in sheet.rows]
                assert self.column(sheet.entity_name, name) == expected, (sheet.entity_name, name)
            for name in set(entity.columns) - set(sheet.columns):
                assert self.column(sheet.entity_name, name) == [None] * len(sheet.rows), (sheet.entity_name, name)


def _expected(value: Any, column_type: str) -> Any:
    if is_blank(value):
        return None
    if column_type == "string":
        return value if isinstance(value, str) else str(value)
    if column_type == "date":
        return value.strftime("%Y-%m-%d")
    return value


@pytest.fixture(name="bootstrap")
def fixture_bootstrap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Returns a function that checks a workbook, writes its project and loads the project file."""

    def run(
        sheets: dict[str, list[list[Any]]] | Path, model: TargetModel | None = None, name: str = "project", validate: bool = True
    ) -> Bootstrapped:
        model = model or target_model()
        model_directory: Path = tmp_path / f"{name}-model"
        model_directory.mkdir()
        (model_directory / "sead_standard_model.yml").write_text(yaml.safe_dump(model.model_dump(exclude_unset=True)), encoding="utf-8")
        # An unprefixed value, which other code can leave in the environment, takes precedence over the prefixed one.
        monkeypatch.delenv("GLOBAL_TARGET_MODEL_DIR", raising=False)
        monkeypatch.setenv("SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR", str(model_directory))

        workbook: Path = sheets if isinstance(sheets, Path) else write_workbook(tmp_path, sheets, f"{name}.xlsx")
        checked: CheckResult = check_workbook(workbook, model)
        assert not checked.is_blocked, [issue.message for issue in checked.errors]
        entities: list[ProjectEntity] = build_project(checked.sheets, model)
        write_project(entities, SETTINGS, tmp_path / name)

        result = Bootstrapped(tmp_path / name, checked, entities)
        assert result.project.metadata.target_model["model"]["name"] == "Bootstrap test model"
        if validate and not checked.warnings:
            specification = CompositeProjectSpecification(result.project.cfg)
            assert specification.is_satisfied_by(), specification.get_report()
        return result

    return run


LINKED: dict[str, list[list[Any]]] = {
    "tbl_physical_samples": [
        ["system_id", "physical_sample_id", "site_id", "method_id", "empty", "empty_id"],
        [143, 9001, 7, 800, None, None],
        [12, None, 900001, None, "  ", None],
        [2000, 9003, None, 801, None, None],
    ],
    "tbl_sites": [["system_id", "site_id", "region_id"], [900001, 501, 31], [7, None, 31]],
    "region": [["system_id", "region_id"], [31, None]],
}


@pytest.mark.asyncio
async def test_identity_and_foreign_key_values_are_unchanged(bootstrap) -> None:
    result = await bootstrap(LINKED).normalize()

    assert not result.checked.warnings
    assert result.column("sample", "system_id") == [143, 12, 2000]
    assert result.column("sample", "physical_sample_id") == [9001, None, 9003]
    assert result.column("sample", "site_id") == [7, 900001, None]
    assert result.column("sample", "method_id") == [800, None, 801]
    assert result.column("sample", "empty") == result.column("sample", "empty_id") == [None, None, None]
    assert result.column("site", "system_id") == [900001, 7]
    assert result.column("region", "region_id") == [None]
    result.assert_values_unchanged()


@pytest.mark.asyncio
async def test_largest_allowed_ids_in_columns_with_blanks_are_unchanged(bootstrap) -> None:
    largest: int = 2**53
    sheets: dict[str, list[list[Any]]] = {"site": [["system_id", "site_id", "region_id"], [largest, largest, -largest], [5, None, None]]}

    result = await bootstrap(sheets).normalize()

    assert [int(value) for value in result.column("site", "system_id")] == [largest, 5]
    assert result.column("site", "site_id") == [largest, None]
    assert result.column("site", "region_id") == [-largest, None]


@pytest.mark.asyncio
async def test_declared_links_are_skipped_because_the_child_holds_the_column(bootstrap) -> None:
    result = await bootstrap(LINKED).normalize()

    sample = result.project.get_table("sample")
    (foreign_key,) = sample.foreign_keys
    assert foreign_key.remote_entity == "site"
    assert foreign_key.has_foreign_key_link(result.project.get_table("site").public_id, result.tables["sample"])
    # A link would have replaced the stored values with matched `system_id` values.
    assert result.column("sample", "site_id") == [7, 900001, None]


@pytest.mark.asyncio
async def test_created_entities_load_without_rows(bootstrap) -> None:
    result = await bootstrap(LINKED).normalize()

    for name in ("submission", "data_provider"):
        assert result.tables[name].empty
        assert sorted(result.tables[name].columns) == sorted(result.entities[name].columns)


@pytest.mark.asyncio
async def test_sheet_without_rows_loads_with_its_columns(bootstrap) -> None:
    result = await bootstrap({"region": [["system_id", "name"]], "site": [["note"]]}).normalize()

    assert result.tables["region"].empty and result.tables["site"].empty
    assert sorted(result.tables["region"].columns) == sorted(result.entities["region"].columns)
    assert "note" in result.tables["site"].columns


@pytest.mark.parametrize("column_type", [None, "string"])
@pytest.mark.asyncio
async def test_mixed_and_model_text_columns_keep_every_value(bootstrap, column_type: str | None) -> None:
    columns: dict[str, Any] = {"value": {"type": column_type}} if column_type else {}
    model: TargetModel = target_model(note={"target_table": "tbl_notes", "public_id": "note_id", "columns": columns})
    values: list[Any] = [
        datetime(2024, 11, 5),
        datetime(2024, 11, 5, 13, 30, 15),
        12,
        2.5,
        True,
        "  padded  ",
        "007",
        "line one\nline two",
        None,
        "${HOME}",
        "@value: x",
    ]
    sheets: dict[str, list[list[Any]]] = {"note": [["system_id", "value"]] + [[100 + n, value] for n, value in enumerate(values)]}

    result = await bootstrap(sheets, model=model).normalize()

    assert result.column("note", "value") == [
        "2024-11-05 00:00:00",
        "2024-11-05 13:30:15",
        "12",
        "2.5",
        "True",
        "  padded  ",
        "007",
        "line one\nline two",
        None,
        "${HOME}",
        "@value: x",
    ]
    result.assert_values_unchanged()


@pytest.mark.asyncio
async def test_typed_columns_and_date_columns(bootstrap) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "note": [
            ["system_id", "count", "area", "open", "taken", "code_id"],
            [5, 1, 1.5, True, datetime(2024, 11, 5, 23, 59), "AB"],
            [9, None, None, None, None, None],
            [11, 3, 2, False, datetime(1999, 1, 2), "007"],
        ]
    }

    result = await bootstrap(sheets).normalize()

    assert result.column("note", "count") == [1, None, 3]
    assert result.column("note", "area") == [1.5, None, 2.0]
    assert result.column("note", "open") == [True, None, False]
    assert [None if value is None else str(value) for value in result.column("note", "taken")] == ["2024-11-05", None, "1999-01-02"]
    assert result.column("note", "code_id") == ["AB", None, "007"]  # An `_id` column that holds no ID values.


@pytest.mark.asyncio
async def test_headers_are_trimmed_and_other_headers_kept(bootstrap) -> None:
    sheets: dict[str, list[list[Any]]] = {"note": [[" system_id ", "höjd_ö", "name", "Name", "NAME\t"], [40, "a", "b", "c", "d"]]}

    result = await bootstrap(sheets).normalize()

    assert [result.column("note", name) for name in ("system_id", "höjd_ö", "name", "Name", "NAME")] == [[40], ["a"], ["b"], ["c"], ["d"]]
    result.assert_values_unchanged()


@pytest.mark.asyncio
async def test_skipped_sheet_and_ignored_column_are_absent(bootstrap) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "region_id", "a note"], [8, 12345, "left out"]],
        "altered_regions": [["system_id", "region_id"], [1, 2]],
    }

    result = await bootstrap(sheets).normalize()

    assert list(result.project.table_names) == ["site", "submission", "data_provider"]
    assert "a note" not in result.tables["site"].columns
    assert result.project.cfg["entities"]["site"]["foreign_key_value_sources"] == {"region": "public_id"}
    assert result.column("site", "region_id") == [12345]
    result.assert_values_unchanged()


@pytest.mark.asyncio
async def test_workbook_with_warnings_loads_with_every_value_unchanged(bootstrap) -> None:
    sheets: dict[str, list[list[Any]]] = {
        "site": [["system_id", "site_id", "region_id", "note_id"], [None, 5, 99, 1], [0, 5, 31, 77], [-4, None, 31, None], [6, 8, 500, 1]],
        "sample": [["system_id", "site_id"], [6, 6], [6, 42]],
        "region": [["system_id", "region_id"], [31, 500]],
        "note": [["system_id", "note_id"], [1, None]],
    }

    result = await bootstrap(sheets).normalize()

    assert sorted({issue.code for issue in result.checked.warnings}) == [
        "PUBLIC_ID_DUPLICATE",
        "REFERENCE_UNMATCHED",
        "SYSTEM_ID_DUPLICATE",
        "SYSTEM_ID_INVALID",
        "SYSTEM_ID_MISSING",
    ]
    assert result.column("site", "system_id") == [None, 0, -4, 6]
    assert result.column("site", "site_id") == [5, 5, None, 8]
    assert result.column("site", "region_id") == [99, 31, 31, 500]
    assert result.column("site", "note_id") == [1, 77, None, 1]
    assert result.column("sample", "system_id") == [6, 6]
    assert result.column("sample", "site_id") == [6, 42]
    result.assert_values_unchanged()


@pytest.mark.asyncio
async def test_circular_links_make_normalization_fail(bootstrap) -> None:
    model: TargetModel = target_model(
        first={"public_id": "first_id", "foreign_keys": [{"entity": "second"}]},
        second={"public_id": "second_id", "foreign_keys": [{"entity": "first"}]},
    )
    sheets: dict[str, list[list[Any]]] = {"first": [["system_id", "second_id"], [3, 4]], "second": [["system_id", "first_id"], [4, 3]]}
    result = bootstrap(sheets, model=model, validate=False)

    with pytest.raises(ValueError, match="[Cc]ircular"):
        await result.normalize()


@pytest.mark.asyncio
async def test_exported_workbook_can_be_bootstrapped_again(bootstrap, tmp_path: Path) -> None:
    first = await bootstrap(LINKED).normalize()
    export: Path = tmp_path / "export.xlsx"
    Dispatchers.get("xlsx")(first.project).dispatch(str(export), first.tables)

    second = await bootstrap(export, name="again").normalize()

    assert sorted(second.tables) == sorted(first.tables)
    for name, entity in first.entities.items():
        for column, column_type in entity.column_types.items():
            if column_type == "int":
                assert second.column(name, column) == first.column(name, column), (name, column)
