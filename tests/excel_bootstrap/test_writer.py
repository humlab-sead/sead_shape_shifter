"""Tests for writing the project file and the Parquet files."""

import os
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml

from src.excel_bootstrap import ProjectEntity, ProjectSettings, output_path_problem, write_project

SETTINGS = ProjectSettings(name="my project", data_provider_code="code: 1", provider_schema="test/schema")


def entities() -> list[ProjectEntity]:
    return [
        ProjectEntity(
            name="site",
            public_id="site_id",
            columns=["system_id", "site_id", "region_id", "name", "area", "open", "taken", "yes"],
            column_types={
                "system_id": "int",
                "site_id": "int",
                "region_id": "int",
                "name": "string",
                "area": "float",
                "open": "bool",
                "taken": "date",
                "yes": "string",
            },
            data={
                "system_id": [7, None],
                "site_id": [None, 2**63 - 1],
                "region_id": [1, 1],
                "name": ["  ${HOME} ", None],
                "area": [1.5, None],
                "open": [True, None],
                "taken": ["2024-11-05", None],
                "yes": ["null", "Å"],
            },
            foreign_keys=[{"entity": "region", "local_keys": ["region_id"], "remote_keys": ["system_id"]}],
            foreign_key_value_sources={"method": "public_id"},
        ),
        ProjectEntity(
            name="region",
            public_id="region_id",
            columns=["system_id", "region_id"],
            column_types={"system_id": "int", "region_id": "int"},
            data={"system_id": [], "region_id": []},
        ),
    ]


def files(directory: Path) -> list[str]:
    return sorted(str(path.relative_to(directory)) for path in directory.rglob("*"))


def test_project_file_and_parquet_files_are_written(tmp_path: Path) -> None:
    output: Path = tmp_path / "project"

    write_project(entities(), SETTINGS, output)

    assert files(tmp_path) == [
        "project",
        "project/materialized",
        "project/materialized/region.parquet",
        "project/materialized/site.parquet",
        "project/shapeshifter.yml",
    ]
    content: dict[str, Any] = yaml.safe_load((output / "shapeshifter.yml").read_text(encoding="utf-8"))
    assert list(content) == ["metadata", "entities"]
    assert content["metadata"] == {
        "type": "shapeshifter-project",
        "name": "my project",
        "version": "1.0.0",
        "data_provider_code": "code: 1",
        "provider_schema": "test/schema",
        "target_model": "@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml",
    }
    assert list(content["entities"]) == ["site", "region"]
    site: dict[str, Any] = content["entities"]["site"]
    assert list(site) == ["type", "public_id", "keys", "columns", "column_types", "values", "foreign_keys", "foreign_key_value_sources"]
    assert (site["type"], site["public_id"], site["keys"], site["values"]) == ("fixed", "site_id", [], "@load:materialized/site.parquet")
    assert site["columns"] == entities()[0].columns
    assert site["column_types"] == entities()[0].column_types
    assert site["foreign_keys"] == entities()[0].foreign_keys
    assert site["foreign_key_value_sources"] == {"method": "public_id"}
    assert list(content["entities"]["region"]) == ["type", "public_id", "keys", "columns", "column_types", "values"]


def test_parquet_files_hold_typed_columns_in_order(tmp_path: Path) -> None:
    write_project(entities(), SETTINGS, tmp_path / "project")

    site: pd.DataFrame = pd.read_parquet(tmp_path / "project" / "materialized" / "site.parquet")
    region: pd.DataFrame = pd.read_parquet(tmp_path / "project" / "materialized" / "region.parquet")

    assert list(site.columns) == entities()[0].columns
    assert [str(dtype) for dtype in site.dtypes] == ["Int64", "Int64", "Int64", "string", "Float64", "boolean", "string", "string"]
    assert site["site_id"].iloc[1] == 2**63 - 1
    assert site["name"].iloc[0] == "  ${HOME} "
    assert list(region.columns) == ["system_id", "region_id"]
    assert region.empty


def test_new_directory_has_the_normal_permissions_of_the_user(tmp_path: Path) -> None:
    (tmp_path / "normal").mkdir()

    write_project(entities(), SETTINGS, tmp_path / "project")

    assert (tmp_path / "project").stat().st_mode == (tmp_path / "normal").stat().st_mode


def test_empty_directory_is_accepted(tmp_path: Path) -> None:
    (tmp_path / "project").mkdir()

    assert output_path_problem(tmp_path / "project") is None
    write_project(entities(), SETTINGS, tmp_path / "project")

    assert (tmp_path / "project" / "shapeshifter.yml").is_file()


def non_empty_directory(path: Path) -> None:
    path.mkdir()
    (path / "shapeshifter.yml").write_text("keep", encoding="utf-8")


def file(path: Path) -> None:
    path.write_text("keep", encoding="utf-8")


def link_to_empty_directory(path: Path) -> None:
    target: Path = path.parent / "target"
    target.mkdir()
    os.symlink(target, path)


def link_to_nothing(path: Path) -> None:
    os.symlink(path.parent / "missing", path)


@pytest.mark.parametrize("prepare", [non_empty_directory, file, link_to_empty_directory, link_to_nothing])
def test_used_output_path_is_refused_and_unchanged(tmp_path: Path, prepare: Any) -> None:
    prepare(tmp_path / "project")
    before: list[str] = files(tmp_path)

    assert output_path_problem(tmp_path / "project")
    with pytest.raises(ValueError, match="project"):
        write_project(entities(), SETTINGS, tmp_path / "project")

    assert files(tmp_path) == before
    if (tmp_path / "project").is_file():
        assert (tmp_path / "project").read_text(encoding="utf-8") == "keep"


def test_output_path_without_a_parent_directory_is_refused(tmp_path: Path) -> None:
    assert "does not exist" in str(output_path_problem(tmp_path / "missing" / "project"))
    with pytest.raises(ValueError):
        write_project(entities(), SETTINGS, tmp_path / "missing" / "project")

    assert files(tmp_path) == []


@pytest.mark.parametrize("existing", [False, True])
def test_failed_parquet_write_leaves_no_new_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing: bool) -> None:
    if existing:
        (tmp_path / "project").mkdir()
    before: list[str] = files(tmp_path)
    original = pd.DataFrame.to_parquet

    def fail_on_second(frame: pd.DataFrame, path: Path, **kwargs: Any) -> None:
        if Path(path).stem == "region":
            raise OSError("disk full")
        original(frame, path, **kwargs)

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail_on_second)

    with pytest.raises(OSError, match="disk full"):
        write_project(entities(), SETTINGS, tmp_path / "project")

    assert files(tmp_path) == before
