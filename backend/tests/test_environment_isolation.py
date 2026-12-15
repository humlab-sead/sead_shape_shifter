"""Tests for the helper that keeps `Settings` from changing the environment of later tests.

Creating a `Settings` object writes the resolver directory variables to `os.environ`, see
`Settings.export_resolver_directory_vars`. A later test that loads a project then expands
`${GLOBAL_DATA_SOURCE_DIR}` to the temporary directory of an earlier test.
"""

import os
from pathlib import Path

import pytest

from backend.app.core.config import Settings
from backend.tests.environment_isolation import RESOLVER_DIRECTORY_VARIABLES, restore_environment_after


def test_restores_a_variable_that_was_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ISOLATION_TEST_VARIABLE", "before")

    with restore_environment_after(["ISOLATION_TEST_VARIABLE"]):
        os.environ["ISOLATION_TEST_VARIABLE"] = "during"

    assert os.environ["ISOLATION_TEST_VARIABLE"] == "before"


def test_removes_a_variable_that_was_not_set_before(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ISOLATION_TEST_VARIABLE", raising=False)

    with restore_environment_after(["ISOLATION_TEST_VARIABLE"]):
        os.environ["ISOLATION_TEST_VARIABLE"] = "during"

    assert "ISOLATION_TEST_VARIABLE" not in os.environ


def test_sets_back_a_variable_that_was_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ISOLATION_TEST_VARIABLE", "before")

    with restore_environment_after(["ISOLATION_TEST_VARIABLE"]):
        del os.environ["ISOLATION_TEST_VARIABLE"]

    assert os.environ["ISOLATION_TEST_VARIABLE"] == "before"


def test_restores_the_variables_even_when_the_block_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ISOLATION_TEST_VARIABLE", "before")

    with pytest.raises(RuntimeError):
        with restore_environment_after(["ISOLATION_TEST_VARIABLE"]):
            os.environ["ISOLATION_TEST_VARIABLE"] = "during"
            raise RuntimeError("test failed")

    assert os.environ["ISOLATION_TEST_VARIABLE"] == "before"


def test_leaves_other_variables_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ISOLATION_TEST_OTHER", "before")

    with restore_environment_after(["ISOLATION_TEST_VARIABLE"]):
        os.environ["ISOLATION_TEST_OTHER"] = "during"

    assert os.environ["ISOLATION_TEST_OTHER"] == "during"


def test_creating_settings_changes_the_resolver_variables_unless_restored(tmp_path: Path) -> None:
    """Shows the source of the leak, and that the helper undoes it for every variable `Settings` sets."""
    before: dict[str, str | None] = {name: os.environ.get(name) for name in RESOLVER_DIRECTORY_VARIABLES}

    with restore_environment_after(RESOLVER_DIRECTORY_VARIABLES):
        Settings(APPLICATION_ROOT=tmp_path)
        assert os.environ["GLOBAL_DATA_SOURCE_DIR"].startswith(str(tmp_path))

    assert {name: os.environ.get(name) for name in RESOLVER_DIRECTORY_VARIABLES} == before


def test_the_helper_covers_every_variable_that_settings_changes(tmp_path: Path) -> None:
    """A variable that `Settings` starts to export must be added to the helper, or it leaks between tests again."""
    before: dict[str, str] = dict(os.environ)
    try:
        Settings(APPLICATION_ROOT=tmp_path)
        after: dict[str, str] = dict(os.environ)
    finally:
        os.environ.clear()
        os.environ.update(before)

    changed: set[str] = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}

    assert changed, "Settings changed no variable, so this test no longer checks anything"
    assert changed <= set(
        RESOLVER_DIRECTORY_VARIABLES
    ), f"not restored by the helper: {sorted(changed - set(RESOLVER_DIRECTORY_VARIABLES))}"
