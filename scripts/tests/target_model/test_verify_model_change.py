"""Tests for the target-model coverage verification script."""

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[3] / ".agents" / "skills" / "add-target-model-entity" / "scripts" / "verify_model_change.py"


@pytest.fixture(scope="module", name="verifier")
def _verifier() -> ModuleType:
    spec = importlib.util.spec_from_file_location("verify_model_change", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("table", "excluded"),
    [
        ("tbl_colours", False),
        ("tbl_sample_colours", False),
        ("tbl_other_colours", True),
        ("tbl_sample_images", True),
        ("tbl_ceramics", True),
        ("tbl_sites", False),
    ],
)
def test_coverage_exclusions(verifier: ModuleType, table: str, excluded: bool) -> None:
    assert verifier.is_excluded(table) is excluded


def test_report_counts_colour_tables_as_mapped(
    verifier: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tables = {"tbl_colours", "tbl_sample_colours", "tbl_sample_images", "tbl_ceramics", "tbl_sites"}
    monkeypatch.setattr(verifier, "export_tables", lambda: tables)
    model = SimpleNamespace(
        model=SimpleNamespace(version="test"),
        entities={
            "colour": SimpleNamespace(target_table="tbl_colours"),
            "sample_colour": SimpleNamespace(target_table="tbl_sample_colours"),
        },
    )

    verifier.report_counts(model, show_unmapped=True)

    output = capsys.readouterr().out
    assert "excluded tables:                2" in output
    assert "effective surface:              3" in output
    assert "mapped:                         2" in output
    assert "unmapped:                       1" in output
    assert "  tbl_sites" in output
    assert "  tbl_colours" not in output
    assert "  tbl_sample_colours" not in output
