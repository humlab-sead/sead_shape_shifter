"""Tests for the command that creates a project from a workbook. The workbooks use standard target model names."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml
from click.testing import CliRunner, Result

from scripts._shared.paths import REPO_ROOT
from scripts.project.bootstrap_project_from_excel import main
from tests.excel_bootstrap.workbook_builder import write_workbook

REQUIRED: dict[str, str] = {"--name": "my_project", "--data-provider-code": "no-such-code", "--provider-schema": "no/such-schema"}

# One warning each from a skipped sheet and a non-positive `system_id`.
WARNINGS_ONLY: dict[str, list[list[Any]]] = {"tbl_sites": [["system_id", "site_name"], [0, "a"]], "notes": [["system_id"], [1]]}

BLOCKED: dict[str, list[list[Any]]] = {
    "tbl_sites": [["site_name"], ["a"]],
    "notes": [["system_id"], [1]],
    "tbl_locations": [["system_id"], [1], [None], [2]],
}

BLOCKED_OUTPUT: str = (
    "SYSTEM_ID_COLUMN_MISSING: Sheet 'tbl_sites' has no 'system_id' column, so no row has a system_id: row 2.\n"
    "DATA_AFTER_EMPTY_ROW: Sheet 'tbl_locations' has data after an empty row in row 4. "
    "A sheet holds one block of data; these rows are not checked further.\n"
)


def arguments(workbook: Path, output: Path, *extra: str, **values: str | None) -> list[str]:
    """Returns the command arguments. `values` replaces required options; None leaves one out."""
    options: dict[str, str | None] = {**REQUIRED, **{f"--{key.replace('_', '-')}": value for key, value in values.items()}}
    return [str(workbook), str(output), *(part for key, value in options.items() if value is not None for part in (key, value)), *extra]


def run(workbook: Path, output: Path, *extra: str, **values: str | None) -> Result:
    return CliRunner().invoke(main, arguments(workbook, output, *extra, **values))


def snapshot(directory: Path) -> dict[str, bytes | None]:
    return {str(path.relative_to(directory)): path.read_bytes() if path.is_file() else None for path in sorted(directory.rglob("*"))}


def test_project_is_created(tmp_path: Path) -> None:
    result = run(write_workbook(tmp_path, {"tbl_sites": [["system_id"], [4]]}), tmp_path / "project")

    assert (result.exit_code, result.stdout) == (0, "")
    assert str(tmp_path / "project") in result.stderr
    assert "3 entities and 0 warnings" in result.stderr
    content = yaml.safe_load((tmp_path / "project" / "shapeshifter.yml").read_text(encoding="utf-8"))
    assert list(content["entities"]) == ["site", "submission", "data_provider"]
    metadata = content["metadata"]
    assert (metadata["name"], metadata["data_provider_code"], metadata["provider_schema"]) == (
        "my_project",
        "no-such-code",
        "no/such-schema",
    )
    assert sorted(path.name for path in (tmp_path / "project" / "materialized").iterdir()) == [
        "data_provider.parquet",
        "site.parquet",
        "submission.parquet",
    ]


def test_warnings_do_not_stop_the_project(tmp_path: Path) -> None:
    result = run(write_workbook(tmp_path, WARNINGS_ONLY), tmp_path / "project")

    assert (result.exit_code, result.stdout) == (0, "")
    assert "3 entities and 2 warnings" in result.stderr
    assert (tmp_path / "project" / "shapeshifter.yml").is_file()


def test_blocked_run_prints_only_the_errors_and_writes_nothing(tmp_path: Path) -> None:
    workbook: Path = write_workbook(tmp_path, BLOCKED)
    before = snapshot(tmp_path)

    result = run(workbook, tmp_path / "project")

    assert result.exit_code == 1
    assert result.stdout == BLOCKED_OUTPUT
    assert "2 errors and 1 warning" in result.stderr
    assert snapshot(tmp_path) == before


def test_options_file_maps_sheets(tmp_path: Path) -> None:
    options: Path = tmp_path / "options.yml"
    options.write_text("sheets:\n  places: tbl_sites\n", encoding="utf-8")

    result = run(write_workbook(tmp_path, {"places": [["system_id"], [1]]}), tmp_path / "project", "--options", str(options))

    assert result.exit_code == 0
    assert "site" in yaml.safe_load((tmp_path / "project" / "shapeshifter.yml").read_text(encoding="utf-8"))["entities"]


@pytest.mark.parametrize("options_text", [None, "sheets: [unclosed\n"])
def test_unusable_options_file_gives_one_error_line(tmp_path: Path, options_text: str | None) -> None:
    options: Path = tmp_path / "options.yml"
    if options_text:
        options.write_text(options_text, encoding="utf-8")
    workbook: Path = write_workbook(tmp_path, BLOCKED)
    before = snapshot(tmp_path)

    result = run(workbook, tmp_path / "project", "--options", str(options))

    assert result.exit_code == 1
    assert result.stdout.startswith("OPTIONS_INVALID: ")
    assert len(result.stdout.splitlines()) == 1
    assert snapshot(tmp_path) == before


def test_missing_workbook_is_an_error_line(tmp_path: Path) -> None:
    result = run(tmp_path / "missing.xlsx", tmp_path / "project")

    assert result.exit_code == 1
    assert result.stdout.startswith("WORKBOOK_UNREADABLE: ")
    assert snapshot(tmp_path) == {}


@pytest.mark.parametrize("kind", ["non-empty directory", "file", "missing parent"])
def test_used_output_path_is_refused_before_the_workbook_is_read(tmp_path: Path, kind: str) -> None:
    output: Path = tmp_path / "project"
    if kind == "non-empty directory":
        output.mkdir()
        (output / "keep.txt").write_text("keep", encoding="utf-8")
    elif kind == "file":
        output.write_text("keep", encoding="utf-8")
    else:
        output = tmp_path / "missing" / "project"
    before = snapshot(tmp_path)

    result = run(tmp_path / "missing.xlsx", output)

    assert (result.exit_code, result.stdout) == (1, "")
    assert "output" in result.stderr
    assert snapshot(tmp_path) == before


def test_failed_write_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workbook: Path = write_workbook(tmp_path, WARNINGS_ONLY)
    before = snapshot(tmp_path)

    def fail(*_: Any, **__: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail)

    result = run(workbook, tmp_path / "project")

    assert (result.exit_code, result.stdout) == (1, "")
    assert "disk full" in result.stderr
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("option", ["name", "data_provider_code", "provider_schema"])
@pytest.mark.parametrize("value", [None, "", "  ", "a ${HOME}", "x @value: y", "@include: file.yml", "@load:file.csv"])
def test_missing_blank_and_directive_values_are_usage_errors(tmp_path: Path, option: str, value: str | None) -> None:
    workbook: Path = write_workbook(tmp_path, WARNINGS_ONLY)
    before = snapshot(tmp_path)

    result = run(workbook, tmp_path / "project", **{option: value})

    assert (result.exit_code, result.stdout) == (2, "")
    assert f"--{option.replace('_', '-')}" in result.stderr
    assert snapshot(tmp_path) == before


def test_missing_argument_is_a_usage_error(tmp_path: Path) -> None:
    result = CliRunner().invoke(main, [str(tmp_path / "workbook.xlsx")])

    assert (result.exit_code, result.stdout) == (2, "")


@pytest.mark.parametrize("sheets, exit_code, output", [(BLOCKED, 1, BLOCKED_OUTPUT), (WARNINGS_ONLY, 0, "")])
def test_script_keeps_warnings_out_of_standard_output(tmp_path: Path, sheets: dict[str, Any], exit_code: int, output: str) -> None:
    script: Path = REPO_ROOT / "scripts" / "project" / "bootstrap_project_from_excel.py"
    command: list[str] = [sys.executable, str(script), *arguments(write_workbook(tmp_path, sheets), tmp_path / "project")]

    completed = subprocess.run(command, cwd=REPO_ROOT, env=dict(os.environ), capture_output=True, text=True, check=False)

    assert completed.returncode == exit_code, completed.stderr
    assert completed.stdout == output
    assert "ENTITY_SKIPPED: Sheet 'notes' is skipped" in completed.stderr
    assert "ENTITY_SKIPPED" not in completed.stdout
