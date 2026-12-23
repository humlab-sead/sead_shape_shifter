"""Tests for loading the output expectations sidecar file."""

from pathlib import Path

import pytest
import yaml

from src.sidecars.expectations import (
    IN_MEMORY_PROJECT_FILENAME,
    SIDECAR_FILENAME,
    ExpectationsSidecar,
    load_expectations_sidecar,
)


def write_sidecar(folder: Path, content: str) -> Path:
    """Write the expectations sidecar in a project folder."""
    sidecar = folder / SIDECAR_FILENAME
    sidecar.write_text(content, encoding="utf-8")
    return sidecar


def test_loads_valid_expectations_list(tmp_path: Path) -> None:
    expectations = [{"name": "site-count", "entity": "site", "metric": "row_count", "equals": 7}]
    write_sidecar(tmp_path, yaml.safe_dump({"expectations": expectations}))

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert snapshot.valid
    assert snapshot.configured
    assert list(snapshot.expectations) == expectations


def test_empty_expectations_list_is_valid(tmp_path: Path) -> None:
    write_sidecar(tmp_path, "expectations: []\n")

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert snapshot.valid
    assert not snapshot.configured
    assert not snapshot.issues


def test_missing_file_is_empty_and_quiet(tmp_path: Path) -> None:
    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert snapshot == ExpectationsSidecar()
    assert snapshot.valid
    assert not snapshot.configured


@pytest.mark.parametrize("filename", [None, "", IN_MEMORY_PROJECT_FILENAME])
def test_default_and_absent_filenames_do_not_probe_working_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    filename: str | None,
) -> None:
    write_sidecar(
        tmp_path,
        yaml.safe_dump({"expectations": [{"name": "x", "entity": "site", "metric": "row_count", "equals": 1}]}),
    )
    monkeypatch.chdir(tmp_path)

    snapshot = load_expectations_sidecar(filename)

    assert snapshot == ExpectationsSidecar()


@pytest.mark.parametrize(
    "content",
    [
        "expectations: [unclosed\n",
        "",
        "- name: site\n",
        "42\n",
        "name: site\n",
        "other: []\n",
        "expectations: {}\n",
        "expectations: []\nextra: true\n",
        "expectations: !unknown [1]\n",
    ],
)
def test_unusable_file_reports_file_naming_issue(tmp_path: Path, content: str) -> None:
    write_sidecar(tmp_path, content)

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert not snapshot.valid
    assert not snapshot.expectations
    assert all(SIDECAR_FILENAME in issue.field for issue in snapshot.issues)


def test_does_not_resolve_directive_like_values(tmp_path: Path) -> None:
    write_sidecar(
        tmp_path,
        """
expectations:
  - name: "@value: something"
    entity: "${SOME_ENTITY}"
    metric: row_count
    equals: 1
""",
    )

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert snapshot.valid
    assert snapshot.expectations[0]["name"] == "@value: something"
    assert snapshot.expectations[0]["entity"] == "${SOME_ENTITY}"


def test_read_error_is_reported_not_treated_as_absence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_sidecar(tmp_path, "expectations: []\n")

    def fail_read(_path: Path) -> str:
        raise PermissionError("denied")

    monkeypatch.setattr("src.sidecars.expectations._read_text", fail_read)

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert not snapshot.valid
    assert SIDECAR_FILENAME in snapshot.issues[0].field
    assert "Could not read" in snapshot.issues[0].message


def test_directory_at_sidecar_path_is_reported(tmp_path: Path) -> None:
    (tmp_path / SIDECAR_FILENAME).mkdir()

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert not snapshot.valid
    assert SIDECAR_FILENAME in snapshot.issues[0].field


def test_symlink_outside_project_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path / "outside.yml"
    outside.write_text("expectations: []\n", encoding="utf-8")
    project_folder = tmp_path / "project"
    project_folder.mkdir()
    (project_folder / SIDECAR_FILENAME).symlink_to(outside)

    snapshot = load_expectations_sidecar(str(project_folder / "shapeshifter.yml"))

    assert not snapshot.valid
    assert SIDECAR_FILENAME in snapshot.issues[0].field


def test_dangling_symlink_is_not_absence(tmp_path: Path) -> None:
    project_folder = tmp_path / "project"
    project_folder.mkdir()
    (project_folder / SIDECAR_FILENAME).symlink_to(project_folder / "missing.yml")

    snapshot = load_expectations_sidecar(str(project_folder / "shapeshifter.yml"))

    assert not snapshot.valid
    assert SIDECAR_FILENAME in snapshot.issues[0].field


def test_symlink_inside_project_is_read(tmp_path: Path) -> None:
    target = tmp_path / "actual-expectations.yml"
    target.write_text("expectations: []\n", encoding="utf-8")
    (tmp_path / SIDECAR_FILENAME).symlink_to(target)

    snapshot = load_expectations_sidecar(str(tmp_path / "shapeshifter.yml"))

    assert snapshot.valid
    assert not snapshot.configured
