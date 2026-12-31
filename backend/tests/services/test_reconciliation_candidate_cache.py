"""Tests for the per-specification candidate cache files."""

# pytest passes fixtures as arguments named after the fixture functions.
# pylint: disable=redefined-outer-name

import os
from pathlib import Path
from unittest.mock import MagicMock

import pyarrow as pa
import pytest
from loguru import logger
from pyarrow import feather

from backend.app.services.reconciliation.candidate_cache import CachedSearchResult, CandidateCache
from backend.app.services.reconciliation.mapping_manager import EntityMappingManager
from src.reconciliation import model as core


@pytest.fixture
def cache(tmp_path: Path) -> CandidateCache:
    return CandidateCache(tmp_path / "candidates")


@pytest.fixture
def warnings():
    messages: list[str] = []
    sink = logger.add(messages.append, level="WARNING")
    yield messages
    logger.remove(sink)


def _candidate(candidate_id: str, **extra) -> core.ResolutionCandidate:
    return core.ResolutionCandidate(id=candidate_id, name=f"Name {candidate_id}", **extra)


def test_read_of_a_missing_file_returns_nothing(cache: CandidateCache, warnings: list[str]):
    assert cache.read("site", "site_name") == {}
    assert warnings == []


def test_candidates_keep_their_order_and_empty_values(cache: CandidateCache):
    first = _candidate("b", score=91.5, match=True, distance_km=1.25, description="Near")
    second = _candidate("a")

    cache.replace("site", "site_name", {"A": [first, second]})

    assert cache.read("site", "site_name") == {"A": [first, second]}


def test_replace_changes_only_the_searched_keys(cache: CandidateCache):
    cache.replace("site", "site_name", {"A": [_candidate("old-a")], "B": [_candidate("old-b")]})

    cache.replace("site", "site_name", {"A": [_candidate("new-a")]})

    assert cache.read("site", "site_name") == {"A": [_candidate("new-a")], "B": [_candidate("old-b")]}

    cache.replace("site", "site_name", {"A": []})

    assert cache.read("site", "site_name") == {"B": [_candidate("old-b")]}


def test_search_details_survive_reopening_and_partial_replacement(cache: CandidateCache):
    translation = core.ResolutionTranslation("sv", "en", ["hearth", "fireplace"])
    candidate = _candidate("1", matched_term="hearth", match=False)
    cache.replace_results(
        "site",
        "site_name",
        {
            "A": CachedSearchResult(candidates=[candidate], translation=translation),
            "B": CachedSearchResult(translation=translation),
            "C": CachedSearchResult(candidates=[_candidate("stale")]),
        },
    )
    reopened = CandidateCache(cache.folder)
    reopened.replace_results("site", "site_name", {"C": CachedSearchResult(error="Matching service omitted query result")})

    results = reopened.read_results("site", "site_name")
    assert results["A"] == CachedSearchResult(candidates=[candidate], translation=translation)
    assert results["B"] == CachedSearchResult(translation=translation)
    assert results["C"] == CachedSearchResult(error="Matching service omitted query result")
    assert reopened.read("site", "site_name") == {"A": [candidate]}

    reopened.replace_results("site", "site_name", {"A": CachedSearchResult(candidates=[_candidate("new")])})
    assert reopened.read_results("site", "site_name")["A"] == CachedSearchResult(candidates=[_candidate("new")])
    assert reopened.read_results("site", "site_name")["B"].translation == translation


def test_legacy_candidate_only_file_remains_readable(cache: CandidateCache):
    path = cache.path("site", "site_name")
    path.parent.mkdir(parents=True)
    feather.write_feather(
        pa.table(
            {
                "local_key_value": ["A"],
                "id": ["old"],
                "name": ["Old"],
                "score": [90.0],
                "match": [False],
                "description": [None],
                "distance_km": [None],
            }
        ),
        path,
    )
    assert cache.read("site", "site_name") == {"A": [core.ResolutionCandidate(id="old", name="Old", score=90.0, match=False)]}
    cache.replace_results("site", "site_name", {"B": CachedSearchResult(translation=core.ResolutionTranslation("sv", "en", ["pit"]))})
    assert cache.read_results("site", "site_name")["A"].translation is None
    assert cache.read("site", "site_name")["A"][0].id == "old"


def test_a_file_with_random_bytes_reads_as_empty_and_is_logged(cache: CandidateCache, warnings: list[str]):
    path = cache.path("site", "site_name")
    path.parent.mkdir(parents=True)
    path.write_bytes(os.urandom(256))

    assert cache.read("site", "site_name") == {}
    assert len(warnings) == 1


def test_a_file_without_a_required_column_reads_as_empty_and_is_logged(cache: CandidateCache, warnings: list[str]):
    path = cache.path("site", "site_name")
    path.parent.mkdir(parents=True)
    feather.write_feather(pa.table({"local_key_value": ["A"], "name": ["No id column"]}), path)

    assert cache.read("site", "site_name") == {}
    assert len(warnings) == 1


def test_an_unreadable_file_is_replaced_by_the_next_write(cache: CandidateCache):
    path = cache.path("site", "site_name")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a feather file")

    cache.replace("site", "site_name", {"A": [_candidate("new")]})

    assert cache.read("site", "site_name") == {"A": [_candidate("new")]}


def test_different_specifications_never_share_a_file(cache: CandidateCache):
    assert cache.path("a-", "b") != cache.path("a", "-b")
    assert cache.path("a--b", "c") != cache.path("a", "b--c")
    assert cache.path("a%2D", "b") != cache.path("a-", "b")


@pytest.mark.parametrize(("entity_name", "target_field"), [("../x", "y/z"), ("..", ".."), ("x\\y", "/etc/passwd")])
def test_file_names_stay_inside_the_cache_folder(cache: CandidateCache, entity_name: str, target_field: str):
    assert cache.path(entity_name, target_field).resolve().parent == cache.folder.resolve()


@pytest.mark.parametrize(("entity_name", "target_field"), [("", "field"), ("entity", "")])
def test_an_empty_name_is_rejected(cache: CandidateCache, entity_name: str, target_field: str):
    with pytest.raises(ValueError):
        cache.path(entity_name, target_field)


def test_a_failed_write_keeps_the_old_file(cache: CandidateCache, monkeypatch: pytest.MonkeyPatch):
    cache.replace("site", "site_name", {"A": [_candidate("old")]})
    original = cache.path("site", "site_name").read_bytes()

    def fail_replace(*_args, **_kwargs):
        raise OSError("rename failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="rename failed"):
        cache.replace("site", "site_name", {"A": [_candidate("new")]})

    assert cache.path("site", "site_name").read_bytes() == original
    assert [path.name for path in cache.folder.iterdir()] == ["site--site_name.feather"]


def test_delete_removes_only_the_named_file(cache: CandidateCache):
    cache.replace("site", "site_name", {"A": [_candidate("a")]})
    cache.replace("site", "site_code", {"A": [_candidate("b")]})

    assert cache.delete("site", "site_name") is True

    assert not cache.path("site", "site_name").exists()
    assert cache.path("site", "site_code").exists()
    assert cache.delete("site", "site_name") is False


def test_catalog_manager_places_the_cache_inside_the_project(tmp_path: Path):
    manager = EntityMappingManager(project_service=MagicMock(), config_dir=tmp_path)

    path = manager.candidate_cache("p").path("e", "f")

    assert path == tmp_path / "p" / ".cache" / "candidates" / "e--f.feather"
