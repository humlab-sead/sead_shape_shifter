"""Tests for how EntityMappingManager parses, caches and returns reconciliation catalogs."""

# pytest passes fixtures as arguments named after the fixture functions.
# pylint: disable=redefined-outer-name

import os
import threading
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
import yaml

from backend.app.exceptions import ValidationError
from backend.app.services.reconciliation import mapping_manager as mapping_manager_module
from backend.app.services.reconciliation.mapping_manager import EntityMappingManager
from src.reconciliation import model as core

PROJECT = "project"


def _write_catalog(directory: Path, service_type: str = "feature_type") -> Path:
    path = directory / PROJECT / EntityMappingManager.CATALOG_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    decision = {"local_key_value": "A", "source_value": "Hearth", "status": "accepted", "target_id": 19}
    catalog = {
        "version": "3.0",
        "service_url": "http://localhost:8000",
        "entities": {"feature": {"name": {"remote": {"service_type": service_type}, "mapping": [decision]}}},
    }
    path.write_text(yaml.safe_dump(catalog, sort_keys=False), encoding="utf-8")
    return path


def _service_type(catalog: core.EntityResolutionCatalog) -> str | None:
    return catalog.entities["feature"]["name"].metadata.remote.service_type


@pytest.fixture
def manager(tmp_path: Path) -> EntityMappingManager:
    return EntityMappingManager(project_service=MagicMock(), config_dir=tmp_path)


@pytest.fixture
def parses(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, int]]:
    """Records the loader class and thread of every YAML parse made by the mapping manager."""
    calls: list[tuple[Any, int]] = []
    real_load = yaml.load

    def recording_load(stream: Any, Loader: Any) -> Any:  # pylint: disable=invalid-name
        calls.append((Loader, threading.get_ident()))
        return real_load(stream, Loader=Loader)

    fake_yaml = MagicMock(wraps=yaml)
    fake_yaml.load = recording_load
    fake_yaml.YAMLError = yaml.YAMLError
    fake_yaml.safe_load = lambda stream: recording_load(stream, yaml.SafeLoader)
    monkeypatch.setattr(mapping_manager_module, "yaml", fake_yaml)
    return calls


def test_unchanged_catalog_is_parsed_once(manager: EntityMappingManager, tmp_path: Path, parses: list):
    _write_catalog(tmp_path)

    first = manager.load_catalog(PROJECT)
    second = EntityMappingManager(project_service=MagicMock(), config_dir=tmp_path).load_catalog(PROJECT)

    assert len(parses) == 1
    assert second == first


def test_changes_to_a_returned_catalog_do_not_reach_later_loads(manager: EntityMappingManager, tmp_path: Path):
    _write_catalog(tmp_path)

    for _ in range(2):  # the parsed result first, then a cached one
        catalog = manager.load_catalog(PROJECT)
        assert catalog.entities["feature"]["name"].links[0].target_id == 19
        catalog.entities["feature"]["name"].links[0].target_id = 999
        catalog.entities["feature"]["name"].links.clear()
        catalog.entities.clear()

    assert manager.load_catalog(PROJECT).entities["feature"]["name"].links[0].target_id == 19


def test_changed_file_is_parsed_again_even_with_same_size_and_modification_time(manager: EntityMappingManager, tmp_path: Path):
    path = _write_catalog(tmp_path, service_type="site_type")
    before = path.stat()
    assert _service_type(manager.load_catalog(PROJECT)) == "site_type"

    _write_catalog(tmp_path, service_type="data_type")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size

    assert _service_type(manager.load_catalog(PROJECT)) == "data_type"


def test_saved_decisions_are_returned_by_the_next_load(manager: EntityMappingManager, tmp_path: Path):
    _write_catalog(tmp_path)
    catalog = manager.load_catalog(PROJECT)
    catalog.entities["feature"]["name"].links[0].target_id = 42

    manager.save_catalog(PROJECT, catalog)

    assert manager.load_catalog(PROJECT).entities["feature"]["name"].links[0].target_id == 42


def test_removed_or_broken_file_is_not_answered_from_the_cache(manager: EntityMappingManager, tmp_path: Path):
    path = _write_catalog(tmp_path)
    manager.load_catalog(PROJECT)

    path.write_text("entities: [unclosed", encoding="utf-8")
    with pytest.raises(ValidationError):
        manager.load_catalog(PROJECT)

    path.unlink()
    assert manager.load_catalog(PROJECT).entities == {}


@pytest.mark.skipif(not yaml.__with_libyaml__, reason="PyYAML was built without libyaml")
def test_catalog_is_parsed_with_the_c_loader(manager: EntityMappingManager, tmp_path: Path, parses: list):
    _write_catalog(tmp_path)

    manager.load_catalog(PROJECT)

    assert [loader for loader, _ in parses] == [yaml.CSafeLoader]


@pytest.mark.asyncio
async def test_async_load_parses_outside_the_event_loop_thread(manager: EntityMappingManager, tmp_path: Path, parses: list):
    _write_catalog(tmp_path)

    catalog = await manager.load_catalog_async(PROJECT)

    assert _service_type(catalog) == "feature_type"
    assert len(parses) == 1
    assert parses[0][1] != threading.get_ident()


def test_candidates_in_an_existing_catalog_are_ignored_and_not_saved_again(manager: EntityMappingManager, tmp_path: Path):
    path = _write_catalog(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    candidate = {"id": "feature_type/19", "name": "Hearth", "score": 100.0, "type": [{"id": "feature_type", "name": "Feature type"}]}
    data["entities"]["feature"]["name"]["mapping"][0]["candidates"] = [candidate]
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    catalog = manager.load_catalog(PROJECT)
    manager.save_catalog(PROJECT, catalog)

    saved = yaml.safe_load(path.read_text(encoding="utf-8"))["entities"]["feature"]["name"]["mapping"][0]
    assert saved["target_id"] == 19
    assert "candidates" not in saved


def test_save_removes_proposals_without_notes_and_keeps_everything_else(manager: EntityMappingManager, tmp_path: Path):
    path = _write_catalog(tmp_path)
    entries = [
        {"local_key_value": "empty", "source_value": "x", "status": "proposed"},
        {"local_key_value": "blank", "source_value": "x", "status": "proposed", "notes": "  "},
        {"local_key_value": "noted", "source_value": "x", "status": "proposed", "notes": "check"},
        {"local_key_value": "accepted", "source_value": "x", "status": "accepted", "target_id": 19},
        {"local_key_value": "rejected", "source_value": "x", "status": "rejected"},
        {"local_key_value": "local", "source_value": "x", "status": "local-only"},
    ]
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["entities"]["feature"]["name"]["mapping"] = entries
    data["entities"]["feature"]["other"] = {"remote": {"service_type": "feature_type"}, "mapping": [entries[0]]}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    original = path.read_bytes()

    catalog = manager.load_catalog(PROJECT)

    assert len(catalog.entities["feature"]["name"].links) == 6
    assert path.read_bytes() == original

    manager.save_catalog(PROJECT, catalog)

    kept = ["noted", "accepted", "rejected", "local"]
    assert [link.local_key_value for link in catalog.entities["feature"]["name"].links] == kept
    saved = manager.load_catalog(PROJECT)
    assert [link.local_key_value for link in saved.entities["feature"]["name"].links] == kept
    assert saved.entities["feature"]["other"].links == []


def _write_grouped_catalog(directory: Path, version: str) -> Path:
    path = _write_catalog(directory)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["version"] = version
    data["entities"]["feature"]["name"]["groups"] = {"undecided-parent": ["B", "C"]}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_groups_round_trip_in_catalog_version_3_2(manager: EntityMappingManager, tmp_path: Path):
    path = _write_grouped_catalog(tmp_path, "3.2")

    manager.save_catalog(PROJECT, manager.load_catalog(PROJECT))

    assert yaml.safe_load(path.read_text(encoding="utf-8"))["version"] == "3.2"
    reloaded = manager.load_catalog(PROJECT).entities["feature"]["name"]
    assert reloaded.groups == {"undecided-parent": ["B", "C"]}
    assert reloaded.parent_of("C") == "undecided-parent"
    assert reloaded.get("undecided-parent") is None


@pytest.mark.parametrize("curated, version", [(False, "3.0"), (True, "3.1")])
def test_catalog_without_groups_keeps_the_earlier_versions(manager: EntityMappingManager, tmp_path: Path, curated: bool, version: str):
    path = _write_grouped_catalog(tmp_path, "3.2")
    catalog = manager.load_catalog(PROJECT)
    resolution_set = catalog.entities["feature"]["name"]
    for child in ["B", "C"]:
        resolution_set.ungroup("undecided-parent", child)
    if curated:
        resolution_set.add(
            core.ResolvedEntityPair(
                local_key_value="new", source_value="x", status=core.DecisionStatus.LOCAL_ONLY, curated_values={"name": "x"}
            )
        )

    manager.save_catalog(PROJECT, catalog)

    saved = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert saved["version"] == version
    assert "groups" not in saved["entities"]["feature"]["name"]


@pytest.mark.parametrize("version", ["3.0", "3.1"])
def test_groups_under_an_earlier_version_are_rejected(manager: EntityMappingManager, tmp_path: Path, version: str):
    path = _write_grouped_catalog(tmp_path, version)
    original = path.read_bytes()

    with pytest.raises(ValidationError, match=f"groups but declares version '{version}'") as exc_info:
        manager.load_catalog(PROJECT)

    assert path.name in str(exc_info.value)
    assert path.read_bytes() == original


def test_invalid_group_shape_in_a_file_is_rejected(manager: EntityMappingManager, tmp_path: Path):
    path = _write_grouped_catalog(tmp_path, "3.2")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["entities"]["feature"]["name"]["groups"] = {"A": ["B"], "B": ["C"]}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValidationError):
        manager.load_catalog(PROJECT)
