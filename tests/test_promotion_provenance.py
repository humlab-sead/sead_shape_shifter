"""Tests for scripts/ci/verify_promotion_provenance.sh.

A dev to staging promotion passes ``main`` as a second base, so commits that already
reached ``main`` are not reported. The version file the release writes,
``backend/app/__init__.py``, needs no pull request, so ``main`` can also be merged
back by hand.
"""

import os
import subprocess
from pathlib import Path

import pytest

VERIFIER = Path(__file__).resolve().parents[1] / "scripts" / "ci" / "verify_promotion_provenance.sh"
PROTECTED_PATHS = "scripts/:src/:backend/:frontend/:ingesters/:tests/:.github/workflows/"
RELEASE_SUBJECT = "chore(release): 1.0.1 [skip ci]"
MAIN_ONLY_SUBJECT = "fix: change code directly on main"
VERSION_FILE = "backend/app/__init__.py"
RELEASE_FILES = ["CHANGELOG.md", "pyproject.toml", "uv.lock", VERSION_FILE, "docs/whats-new/v1.0.1.md"]


def _run_git(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )


IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]


def _stage_files(repository: Path, files: dict[str, str]) -> None:
    """Write the files and add them to the index."""
    for relative_path, content in files.items():
        changed = repository / relative_path
        changed.parent.mkdir(parents=True, exist_ok=True)
        changed.write_text(content, encoding="utf-8")
        _run_git(repository, "add", "--", relative_path)


def _stage(repository: Path, content: str, *relative_paths: str) -> None:
    """Write the same content to the files and add them to the index."""
    _stage_files(repository, {path: f"{content}\n" for path in relative_paths})


def _commit_files(repository: Path, message: str, files: dict[str, str]) -> None:
    """Write the files and commit them with an identity that needs no global git config."""
    _stage_files(repository, files)
    _run_git(
        repository,
        *IDENTITY,
        "commit",
        "--quiet",
        "-m",
        message,
    )


def _commit(repository: Path, message: str, *relative_paths: str) -> None:
    """Write the message to the files and commit them."""
    _commit_files(repository, message, {path: f"{message}\n" for path in relative_paths})


def _write_fake_gh(directory: Path) -> None:
    """Write a ``gh`` stub that reports no associated pull requests for any commit."""
    stub = directory / "gh"
    stub.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    stub.chmod(0o755)


@pytest.fixture(name="repository")
def repository_fixture(tmp_path: Path) -> Path:
    """Build a repository where ``main`` holds a code commit without a pull request.

    ``staging`` stops before that commit, and ``dev`` carries it plus one later
    documentation commit.
    """
    repository = tmp_path / "repository"
    repository.mkdir()
    _run_git(repository, "init", "--quiet", "--initial-branch", "main")

    _commit(repository, "docs: initial", "docs/README.md")
    _run_git(repository, "branch", "staging")
    _commit(repository, MAIN_ONLY_SUBJECT, "backend/app/main.py")
    _run_git(repository, "checkout", "--quiet", "-b", "dev")
    _commit(repository, "docs: add proposal", "docs/proposals/example.md")
    return repository


def _verify(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    gh_directory = repository.parent / "bin"
    gh_directory.mkdir(exist_ok=True)
    _write_fake_gh(gh_directory)

    environment = os.environ.copy()
    environment.pop("GITHUB_STEP_SUMMARY", None)
    environment["GITHUB_REPOSITORY"] = "humlab-sead/sead_shape_shifter"
    environment["PROTECTED_PATHS"] = PROTECTED_PATHS
    environment["PATH"] = f"{gh_directory}{os.pathsep}{environment['PATH']}"
    # A developer BASH_ENV file can rewrite PATH and hide the stub; the check must
    # resolve `gh` from the PATH assembled above.
    environment["BASH_ENV"] = ""

    return subprocess.run(
        ["bash", str(VERIFIER), *arguments],
        cwd=repository,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_commit_reachable_from_main_is_outside_the_range(repository: Path) -> None:
    result = _verify(repository, "--base", "staging", "--base", "main", "--head", "dev")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Verified 0 commit(s) touching protected paths" in result.stdout


def test_commit_without_main_base_is_reported(repository: Path) -> None:
    result = _verify(repository, "--base", "staging", "--head", "dev")

    assert result.returncode == 1
    assert MAIN_ONLY_SUBJECT in result.stdout
    assert "backend/app/main.py" in result.stdout


def test_unknown_base_ref_is_a_usage_error(repository: Path) -> None:
    result = _verify(repository, "--base", "staging", "--base", "no-such-branch", "--head", "dev")

    assert result.returncode == 2
    assert "unknown base ref: no-such-branch" in result.stderr


def test_release_merged_back_by_hand_needs_no_pull_request(repository: Path) -> None:
    _run_git(repository, "checkout", "--quiet", "main")
    release_content = {path: f"{RELEASE_SUBJECT}\n" for path in RELEASE_FILES}
    release_content[VERSION_FILE] = '__version__ = "1.0.1"\n'
    _commit_files(repository, RELEASE_SUBJECT, release_content)
    _run_git(repository, "checkout", "--quiet", "dev")
    _run_git(repository, *IDENTITY, "merge", "--quiet", "--no-ff", "-m", "Merge branch 'main' into dev", "main")

    result = _verify(repository, "--base", "staging", "--base", "main", "--head", "dev")

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("path", ["backend/app/main.py", "backend/app/__init__.py.orig", "backend/__init__.py"])
def test_other_protected_paths_are_not_exempt(repository: Path, path: str) -> None:
    _commit(repository, "fix: change code directly on dev", path)

    result = _verify(repository, "--base", "staging", "--base", "main", "--head", "dev")

    assert result.returncode == 1
    assert path in result.stdout


def test_version_assignment_needs_no_pull_request(repository: Path) -> None:
    _commit_files(repository, "chore(release): 1.0.1 [skip ci]", {VERSION_FILE: '__version__ = "1.0.1"\n'})

    result = _verify(repository, "--base", "staging", "--base", "main", "--head", "dev")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Verified 0 commit(s) touching protected paths" in result.stdout


@pytest.mark.parametrize(
    "content",
    [
        '__version__ = "1.0.1"\n\nVALUE = 1\n',
        '"""Docstring changed."""\n\n__version__ = "1.0.1"\n',
    ],
)
def test_version_file_change_beyond_the_assignment_needs_a_pull_request(repository: Path, content: str) -> None:
    _commit_files(repository, "fix: change the version file", {VERSION_FILE: content})

    result = _verify(repository, "--base", "staging", "--base", "main", "--head", "dev")

    assert result.returncode == 1
    assert VERSION_FILE in result.stdout


def test_local_commit_of_only_a_version_assignment_is_allowed_on_dev(repository: Path) -> None:
    _stage_files(repository, {VERSION_FILE: '__version__ = "1.0.1"\n'})
    version_only = _verify(repository, "--check-local-commit")
    _stage_files(repository, {VERSION_FILE: '__version__ = "1.0.1"\n\nVALUE = 1\n'})
    with_code = _verify(repository, "--check-local-commit")

    assert version_only.returncode == 0, version_only.stderr
    assert with_code.returncode == 1
    assert VERSION_FILE in with_code.stderr
