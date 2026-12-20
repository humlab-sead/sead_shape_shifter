"""Tests for the version bump that semantic-release runs when it publishes a release."""

import json
import shlex
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
VERSIONED_FILES = ["pyproject.toml", "uv.lock", "backend/app/__init__.py"]
NEW_VERSION = "999.1.2"


def _plugin_options(name: str) -> dict[str, Any]:
    """Return the options of one semantic-release plugin in ``.releaserc.json``."""
    config = json.loads((REPOSITORY_ROOT / ".releaserc.json").read_text(encoding="utf-8"))
    return next(plugin[1] for plugin in config["plugins"] if isinstance(plugin, list) and plugin[0] == name)


@pytest.fixture(name="bumped_files")
def _bumped_files(tmp_path: Path) -> Path:
    """Copy the versioned files and run the release's ``sed`` version bumps on the copies."""
    for name in VERSIONED_FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPOSITORY_ROOT / name, tmp_path / name)

    prepare_command = _plugin_options("@semantic-release/exec")["prepareCmd"].replace("${nextRelease.version}", NEW_VERSION)
    for command in prepare_command.split(" && "):
        if command.startswith("sed "):
            subprocess.run(shlex.split(command), cwd=tmp_path, check=True)
    return tmp_path


def test_release_bumps_the_project_version_in_uv_lock(bumped_files: Path):
    lock = tomllib.loads((bumped_files / "uv.lock").read_text(encoding="utf-8"))
    project_name = tomllib.loads((bumped_files / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]

    assert [package["version"] for package in lock["package"] if package["name"] == project_name] == [NEW_VERSION]


def test_release_changes_no_other_package_in_uv_lock(bumped_files: Path):
    before = (REPOSITORY_ROOT / "uv.lock").read_text(encoding="utf-8").splitlines()
    after = (bumped_files / "uv.lock").read_text(encoding="utf-8").splitlines()

    assert len(before) == len(after)
    assert [new for old, new in zip(before, after) if old != new] == [f'version = "{NEW_VERSION}"']


def test_release_commit_includes_every_bumped_file():
    assets = _plugin_options("@semantic-release/git")["assets"]

    assert set(VERSIONED_FILES) <= set(assets)
