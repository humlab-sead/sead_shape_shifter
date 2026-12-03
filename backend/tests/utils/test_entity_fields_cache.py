"""Tests for EntityFieldsCache, which stores entity column names per loaded project."""

import gc
from types import SimpleNamespace

import pytest

from backend.app.utils import caches
from backend.app.utils.caches import EntityFieldsCache
from src.model import ShapeShiftProject


def _project() -> ShapeShiftProject:
    return ShapeShiftProject(cfg={"entities": {}})


class TestEntityFieldsCache:
    def test_returns_none_when_nothing_is_stored(self):
        cache = EntityFieldsCache(ttl_seconds=60)

        assert cache.get(_project(), "site") is None

    def test_returns_a_copy_of_stored_fields(self):
        cache = EntityFieldsCache(ttl_seconds=60)
        project = _project()
        fields = ["site_code", "site_name"]

        cache.set(project, "site", fields)
        fields.append("changed_after_set")
        returned = cache.get(project, "site")
        assert returned is not None
        returned.append("changed_after_get")

        assert cache.get(project, "site") == ["site_code", "site_name"]

    def test_keeps_entries_per_project_object(self):
        cache = EntityFieldsCache(ttl_seconds=60)
        old_project, new_project = _project(), _project()

        cache.set(old_project, "site", ["site_code"])

        assert cache.get(new_project, "site") is None

    def test_expires_entries_after_ttl(self, monkeypatch: pytest.MonkeyPatch):
        cache = EntityFieldsCache(ttl_seconds=60)
        project = _project()
        now = 1_000.0
        monkeypatch.setattr(caches, "time", SimpleNamespace(time=lambda: now))
        cache.set(project, "site", ["site_code"])

        now = 1_059.0
        assert cache.get(project, "site") == ["site_code"]

        now = 1_060.0
        assert cache.get(project, "site") is None

    def test_drops_entries_when_project_object_is_released(self):
        cache = EntityFieldsCache(ttl_seconds=60)
        project = _project()
        cache.set(project, "site", ["site_code"])

        del project
        gc.collect()

        assert len(cache._entries) == 0  # pylint: disable=protected-access
