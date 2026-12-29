"""Tests for loading the Excel bootstrap options file."""

from pathlib import Path

import pytest

from src.excel_bootstrap.options import BootstrapOptions, IgnoreOptions, load_options
from src.issues import CoreIssue


def write_options(tmp_path: Path, text: str) -> Path:
    path: Path = tmp_path / "options.yml"
    path.write_text(text, encoding="utf-8")
    return path


def test_no_options_file_gives_no_mappings() -> None:
    assert load_options(None) == BootstrapOptions(sheets={})


@pytest.mark.parametrize("text", ["", "   \n", "# only a comment\n"])
def test_empty_options_file_gives_no_mappings(tmp_path: Path, text: str) -> None:
    assert load_options(write_options(tmp_path, text)) == BootstrapOptions()


def test_valid_options_file_is_loaded(tmp_path: Path) -> None:
    path: Path = write_options(tmp_path, "sheets:\n  a: tbl_a\n  b: site\n")

    assert load_options(path) == BootstrapOptions(sheets={"a": "tbl_a", "b": "site"})


def test_column_ignore_options_are_loaded(tmp_path: Path) -> None:
    path: Path = write_options(
        tmp_path,
        "ignore:\n  columns:\n    site: [review_note]\n    wildcard: [helper_column]\n",
    )

    assert load_options(path) == BootstrapOptions(ignore=IgnoreOptions(columns={"site": ["review_note"], "wildcard": ["helper_column"]}))


def test_directives_and_environment_variables_are_not_resolved(tmp_path: Path) -> None:
    path: Path = write_options(tmp_path, "sheets:\n  a: ${HOME}\n  b: '@value: x'\n")

    options = load_options(path)

    assert isinstance(options, BootstrapOptions)
    assert options.sheets == {"a": "${HOME}", "b": "@value: x"}


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("sheets: [unclosed\n", id="bad-yaml"),
        pytest.param("when: 2024-13-45\n", id="bad-yaml-value"),
        pytest.param("- sheets\n", id="top-level-list"),
        pytest.param("[]\n", id="top-level-empty-list"),
        pytest.param("just text\n", id="top-level-text"),
        pytest.param("skip:\n  a: b\n", id="unknown-key"),
        pytest.param("sheets:\n  a: 1\n", id="non-text-value"),
        pytest.param("sheets:\n  1: tbl_a\n", id="non-text-key"),
        pytest.param("public_ids:\n  b: b_id\n", id="removed-public-ids-key"),
        pytest.param("sheets:\n  - a\n", id="sheets-not-a-map"),
        pytest.param("sheets:\n", id="sheets-without-value"),
        pytest.param("ignore:\n  columns:\n    site: review_note\n", id="ignore-columns-not-a-list"),
        pytest.param("ignore:\n  columns:\n    site: [1]\n", id="ignore-column-not-text"),
    ],
)
def test_invalid_options_file_gives_one_issue(tmp_path: Path, text: str) -> None:
    path: Path = write_options(tmp_path, text)

    issue = load_options(path)

    assert isinstance(issue, CoreIssue)
    assert (issue.severity, issue.code) == ("error", "OPTIONS_INVALID")
    assert str(path) in issue.message


def test_missing_options_file_gives_one_issue(tmp_path: Path) -> None:
    issue = load_options(tmp_path / "missing.yml")

    assert isinstance(issue, CoreIssue)
    assert issue.code == "OPTIONS_INVALID"
