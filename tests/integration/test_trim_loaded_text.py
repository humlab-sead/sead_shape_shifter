from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from src.loaders.base_loader import LoaderType
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter


class _FrameLoader:
    def __init__(self, data: pd.DataFrame, loader_type: LoaderType) -> None:
        self.data = data
        self._loader_type = loader_type

    def loader_type(self) -> LoaderType:
        return self._loader_type

    def require_allowed_files(self, _table_cfg: Any, _roots: tuple[Path, ...] | None) -> None:
        return None

    async def load(self, entity_name: str, table_cfg: Any) -> pd.DataFrame:
        del entity_name, table_cfg
        return self.data.copy()


def _project(tmp_path: Path, entities: dict[str, dict[str, Any]], *, trim_strings: bool | None = None) -> ShapeShiftProject:
    options: dict[str, Any] = {}
    if trim_strings is not None:
        options["trim_strings"] = trim_strings
    return ShapeShiftProject(
        cfg={"options": options, "entities": entities},
        filename=str(tmp_path / "shapeshifter.yml"),
    )


@pytest.mark.asyncio
async def test_fixed_loader_trims_and_deduplicates_before_final_output(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            "author": {
                "type": "fixed",
                "values": [[" L."], ["L. "]],
                "columns": ["author"],
                "keys": ["author"],
                "public_id": "author_id",
                "drop_duplicates": ["author"],
            }
        },
        trim_strings=True,
    )
    normalizer = ShapeShifter(project=project)

    await normalizer.normalize()

    result = normalizer.table_store["author"]
    assert result["author"].tolist() == ["L."]


@pytest.mark.asyncio
async def test_csv_loader_trims_categorical_values_before_deduplication(tmp_path: Path) -> None:
    csv_path = tmp_path / "authors.csv"
    csv_path.write_text("author\n CSV name\nCSV name \n", encoding="utf-8")
    project = _project(
        tmp_path,
        {
            "author": {
                "type": "csv",
                "options": {"filename": str(csv_path), "dtype": {"author": "category"}},
                "columns": ["author"],
                "keys": ["author"],
                "public_id": "author_id",
                "drop_duplicates": ["author"],
            }
        },
        trim_strings=True,
    )
    normalizer = ShapeShifter(project=project)

    await normalizer.normalize()

    assert normalizer.table_store["author"]["author"].tolist() == ["CSV name"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entity_type", "loader_type"),
    [("sql", LoaderType.SQL), ("xlsx", LoaderType.FILE)],
)
async def test_mocked_loader_results_are_trimmed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entity_type: str,
    loader_type: LoaderType,
) -> None:
    project = _project(
        tmp_path,
        {"author": {"type": entity_type, "columns": ["author"], "keys": ["author"], "public_id": "author_id"}},
        trim_strings=True,
    )
    normalizer = ShapeShifter(project=project)
    loader = _FrameLoader(pd.DataFrame({"author": ["  loaded name  "]}), loader_type)
    monkeypatch.setattr(normalizer.loaders, "resolve_loader", lambda table_cfg: loader)

    await normalizer.normalize()

    assert normalizer.table_store["author"]["author"].tolist() == ["loaded name"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_setting", "entity_setting", "expected"),
    [
        (True, None, "name"),
        (True, False, "  name  "),
        (False, True, "name"),
        (False, None, "  name  "),
    ],
)
async def test_project_and_entity_setting_precedence(
    tmp_path: Path,
    project_setting: bool,
    entity_setting: bool | None,
    expected: str,
) -> None:
    entity: dict[str, Any] = {
        "type": "fixed",
        "values": [["  name  "]],
        "columns": ["name"],
        "keys": ["name"],
        "public_id": "sample_id",
    }
    if entity_setting is not None:
        entity["trim_strings"] = entity_setting
    project = _project(tmp_path, {"sample": entity}, trim_strings=project_setting)
    normalizer = ShapeShifter(project=project)

    await normalizer.normalize()

    assert normalizer.table_store["sample"]["name"].tolist() == [expected]


@pytest.mark.asyncio
async def test_direct_append_inherits_parent_trim_setting(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            "sample": {
                "type": "fixed",
                "values": [[" base "]],
                "columns": ["name"],
                "keys": ["name"],
                "public_id": "sample_id",
                "trim_strings": True,
                "append": [{"type": "fixed", "values": [[" appended "]]}],
            }
        },
    )
    normalizer = ShapeShifter(project=project)

    await normalizer.normalize()

    assert normalizer.table_store["sample"]["name"].tolist() == ["base", "appended"]


@pytest.mark.asyncio
async def test_processed_entity_reference_is_not_trimmed_again(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            "raw": {
                "type": "fixed",
                "values": [["  referenced name  "]],
                "columns": ["name"],
                "keys": ["name"],
                "public_id": "raw_id",
                "trim_strings": False,
            },
            "copied": {
                "type": "entity",
                "source": "raw",
                "columns": ["name"],
                "keys": ["name"],
                "public_id": "copied_id",
                "trim_strings": True,
            },
        },
        trim_strings=True,
    )
    normalizer = ShapeShifter(project=project)

    await normalizer.normalize()

    assert normalizer.table_store["raw"]["name"].tolist() == ["  referenced name  "]
    assert normalizer.table_store["copied"]["name"].tolist() == ["  referenced name  "]
