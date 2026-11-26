"""Tests for the sheet naming rules."""

from pathlib import Path

import pytest
import yaml

from src.excel_bootstrap.naming import NamingResult, resolve_names
from src.excel_bootstrap.options import BootstrapOptions
from src.target_model.models import TargetModel
from tests.excel_bootstrap.workbook_builder import TARGET_MODEL, target_model

STANDARD_MODEL_PATH: Path = Path(__file__).parents[2] / "resources" / "target_models" / "sead_standard_model.yml"


def resolve(sheet_names: list[str], sheets: dict[str, str] | None = None, public_ids: dict[str, str] | None = None) -> NamingResult:
    return resolve_names(sheet_names, target_model(), BootstrapOptions(sheets=sheets or {}, public_ids=public_ids or {}))


def names(result: NamingResult) -> list[tuple[str | None, str | None, bool]]:
    return [(sheet.entity_name, sheet.public_id, sheet.in_target_model) for sheet in result.sheets]


def codes(result: NamingResult) -> list[str | None]:
    return [issue.code for issue in result.issues]


def test_options_mapping_gives_the_entity_with_that_table() -> None:
    result = resolve(["altered"], sheets={"altered": "tbl_physical_samples"})

    assert names(result) == [("sample", "physical_sample_id", True)]
    assert result.issues == []


def test_options_mapping_is_applied_before_the_sheet_name() -> None:
    result = resolve(["site"], sheets={"site": "tbl_locations"})

    assert names(result) == [("location", "location_id", True)]


def test_sheet_named_after_an_entity_uses_that_entity() -> None:
    assert names(resolve(["sample"])) == [("sample", "physical_sample_id", True)]


def test_entity_name_is_matched_before_table_name() -> None:
    model = TargetModel.model_validate(
        {
            "model": TARGET_MODEL["model"],
            "entities": {
                "first": {"target_table": "second", "public_id": "first_id"},
                "second": {"target_table": "tbl_second", "public_id": "second_id"},
            },
        }
    )

    result = resolve_names(["second"], model, BootstrapOptions())

    assert names(result) == [("second", "second_id", True)]


def test_sheet_named_after_a_table_uses_that_entity() -> None:
    assert names(resolve(["tbl_physical_samples"])) == [("sample", "physical_sample_id", True)]


def test_sheet_outside_the_model_uses_its_name_and_the_options_public_id() -> None:
    result = resolve(["tbl_local_notes"], public_ids={"tbl_local_notes": "local_note_id"})

    assert names(result) == [("tbl_local_notes", "local_note_id", False)]
    assert result.issues == []


def test_names_are_matched_exactly() -> None:
    result = resolve(["Site"], public_ids={"Site": "other_id"})

    assert names(result) == [("Site", "other_id", False)]


def test_mapping_to_an_unknown_table_blocks_without_a_second_error() -> None:
    result = resolve(["site"], sheets={"site": "tbl_unknown"})

    assert names(result) == [(None, None, False)]
    assert codes(result) == ["MAPPED_TABLE_UNKNOWN"]
    assert result.issues[0].metadata == {"sheet": "site", "value": "tbl_unknown"}


def test_missing_public_id_name_suggests_a_sheet_mapping() -> None:
    result = resolve(["tbl_local_notes"])

    (issue,) = result.issues
    assert (issue.code, issue.entity, issue.severity) == ("PUBLIC_ID_NAME_MISSING", "tbl_local_notes", "error")
    assert issue.metadata == {"sheet": "tbl_local_notes"}
    assert "'sheets' mapping" in issue.message
    assert names(result) == [("tbl_local_notes", None, False)]


@pytest.mark.parametrize("public_id", ["local_note", "local_note_ID", "_id_local", ""])
def test_public_id_name_without_id_suffix_blocks_and_is_kept(public_id: str) -> None:
    result = resolve(["notes"], public_ids={"notes": public_id})

    assert codes(result) == ["PUBLIC_ID_NAME_INVALID"]
    assert result.sheets[0].public_id == public_id


def test_system_id_is_not_a_public_id_name() -> None:
    result = resolve(["notes"], public_ids={"notes": "system_id"})

    assert codes(result) == ["PUBLIC_ID_NAME_INVALID"]
    assert result.sheets[0].public_id is None


def test_two_sheets_with_the_same_entity_name_block() -> None:
    result = resolve(["tbl_sites", "other", "site"], public_ids={"other": "other_id"})

    assert codes(result) == ["DUPLICATE_ENTITY_NAME", "DUPLICATE_PUBLIC_ID_NAME"]
    assert result.issues[0].metadata == {"sheets": ["tbl_sites", "site"], "value": "site"}
    assert result.issues[0].entity == "site"
    assert "'tbl_sites'" in result.issues[0].message and "'site'" in result.issues[0].message


def test_options_public_id_that_repeats_a_model_name_blocks() -> None:
    result = resolve(["site", "notes"], public_ids={"notes": "site_id"})

    assert codes(result) == ["DUPLICATE_PUBLIC_ID_NAME"]
    assert result.issues[0].column == "site_id"
    assert result.issues[0].metadata == {"sheets": ["site", "notes"], "value": "site_id"}
    assert (result.repeated_entity_names, result.repeated_public_ids) == (set(), {"site_id"})


def test_options_entry_for_a_sheet_not_in_the_workbook_blocks() -> None:
    result = resolve(["site"], sheets={"missing": "tbl_sites"}, public_ids={"missing": "missing_id"})

    assert codes(result) == ["OPTIONS_UNKNOWN_SHEET", "OPTIONS_UNKNOWN_SHEET"]
    assert [issue.metadata["sheet"] for issue in result.options_issues] == ["missing", "missing"]


def test_public_id_option_for_a_model_sheet_blocks_and_the_model_name_applies() -> None:
    result = resolve(["site", "mapped"], sheets={"mapped": "tbl_regions"}, public_ids={"site": "x_id", "mapped": "y_id"})

    assert codes(result) == ["OPTIONS_UNUSED_PUBLIC_ID", "OPTIONS_UNUSED_PUBLIC_ID"]
    assert names(result) == [("site", "site_id", True), ("region", "region_id", True)]


def test_all_naming_errors_are_returned_together() -> None:
    result = resolve(["a", "b", "c", "site"], sheets={"a": "tbl_unknown", "gone": "tbl_sites"}, public_ids={"c": "c_key"})

    assert codes(result) == ["OPTIONS_UNKNOWN_SHEET", "MAPPED_TABLE_UNKNOWN", "PUBLIC_ID_NAME_MISSING", "PUBLIC_ID_NAME_INVALID"]
    assert [len(issues) for issues in result.sheet_issues] == [1, 1, 1, 0]


def test_standard_model_resolves_the_mapped_example_sheets() -> None:
    model = TargetModel.model_validate(yaml.safe_load(STANDARD_MODEL_PATH.read_text(encoding="utf-8")))
    mappings: dict[str, str] = {
        "tbl_s_g_descriptions": "tbl_sample_group_descriptions",
        "tbl_sample_description": "tbl_sample_descriptions",
        "tbl_genera": "tbl_taxa_tree_genera",
    }

    result = resolve_names(list(mappings), model, BootstrapOptions(sheets=mappings))

    assert result.issues == []
    assert [model.entities[str(sheet.entity_name)].target_table for sheet in result.sheets] == list(mappings.values())
