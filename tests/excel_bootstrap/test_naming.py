"""Tests for the sheet naming rules."""

from pathlib import Path

import pytest
import yaml

from src.excel_bootstrap.naming import NamingResult, resolve_names
from src.excel_bootstrap.options import BootstrapOptions
from src.target_model.models import TargetModel
from tests.excel_bootstrap.workbook_builder import TARGET_MODEL, target_model

STANDARD_MODEL_PATH: Path = Path(__file__).parents[2] / "resources" / "target_models" / "sead_standard_model.yml"


def resolve(sheet_names: list[str], sheets: dict[str, str] | None = None, model: TargetModel | None = None) -> NamingResult:
    return resolve_names(sheet_names, model or target_model(), BootstrapOptions(sheets=sheets or {}))


def names(result: NamingResult) -> list[tuple[str, str, str | None]]:
    return [(sheet.sheet_name, sheet.entity_name, sheet.public_id) for sheet in result.sheets]


def codes(result: NamingResult) -> list[str | None]:
    return [issue.code for issue in result.issues]


def skipped(result: NamingResult) -> list[str]:
    return list(result.skipped)


def test_options_mapping_to_a_table_name_gives_the_entity_with_that_table() -> None:
    result = resolve(["altered"], sheets={"altered": "tbl_physical_samples"})

    assert names(result) == [("altered", "sample", "physical_sample_id")]
    assert result.issues == []


def test_options_mapping_to_an_entity_name_gives_that_entity() -> None:
    assert names(resolve(["altered"], sheets={"altered": "sample"})) == [("altered", "sample", "physical_sample_id")]


def test_options_mapping_is_applied_before_the_sheet_name() -> None:
    assert names(resolve(["site"], sheets={"site": "tbl_locations"})) == [("site", "location", "location_id")]


def test_sheet_named_after_an_entity_uses_that_entity() -> None:
    assert names(resolve(["sample"])) == [("sample", "sample", "physical_sample_id")]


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

    assert names(resolve(["second"], model=model)) == [("second", "second", "second_id")]


def test_sheet_named_after_a_table_uses_that_entity() -> None:
    assert names(resolve(["tbl_physical_samples"])) == [("tbl_physical_samples", "sample", "physical_sample_id")]


@pytest.mark.parametrize("sheet_name", ["tbl_local_things", "Site", "TBL_SITES", " site"])
def test_sheet_that_matches_nothing_is_skipped(sheet_name: str) -> None:
    result = resolve([sheet_name, "region"])

    assert names(result) == [("region", "region", "region_id")]
    assert skipped(result) == [sheet_name]
    assert result.issues == []
    issue = result.skipped[sheet_name]
    assert (issue.code, issue.severity, issue.entity) == ("ENTITY_SKIPPED", "warning", None)
    assert issue.metadata == {"sheet": sheet_name, "value": sheet_name}
    assert f"'{sheet_name}'" in issue.message
    assert "not a target model entity or table name" in issue.message
    assert "'sheets' mapping" in issue.message


def test_sheet_with_an_unmatched_mapped_name_is_skipped_even_if_its_own_name_matches() -> None:
    result = resolve(["site"], sheets={"site": "tbl_unknown"})

    assert names(result) == []
    assert result.issues == []
    issue = result.skipped["site"]
    assert issue.metadata == {"sheet": "site", "value": "tbl_unknown"}
    assert "'site'" in issue.message and "'tbl_unknown'" in issue.message


def test_entity_without_a_public_id_name_blocks() -> None:
    model = target_model(unnamed={"target_table": "tbl_unnamed"})

    result = resolve(["tbl_unnamed"], model=model)

    (issue,) = result.issues
    assert (issue.code, issue.entity, issue.severity) == ("PUBLIC_ID_NAME_MISSING", "unnamed", "error")
    assert issue.metadata == {"sheet": "tbl_unnamed"}
    assert names(result) == [("tbl_unnamed", "unnamed", None)]


@pytest.mark.parametrize("public_id", ["odd", "odd_ID", "_id_odd", ""])
def test_public_id_name_without_id_suffix_blocks_and_is_kept(public_id: str) -> None:
    result = resolve(["odd"], model=target_model(odd={"public_id": public_id}))

    assert codes(result) == ["PUBLIC_ID_NAME_INVALID"]
    assert result.sheets[0].public_id == public_id


def test_system_id_is_not_a_public_id_name() -> None:
    result = resolve(["odd"], model=target_model(odd={"public_id": "system_id"}))

    assert codes(result) == ["PUBLIC_ID_NAME_INVALID"]
    assert result.sheets[0].public_id is None


def test_two_sheets_with_the_same_entity_name_block() -> None:
    result = resolve(["tbl_sites", "region", "site"])

    assert codes(result) == ["DUPLICATE_ENTITY_NAME", "DUPLICATE_PUBLIC_ID_NAME"]
    assert result.issues[0].metadata == {"sheets": ["tbl_sites", "site"], "value": "site"}
    assert result.issues[0].entity == "site"
    assert "'tbl_sites'" in result.issues[0].message and "'site'" in result.issues[0].message


def test_two_entities_with_the_same_public_id_name_block() -> None:
    result = resolve(["site", "twin"], model=target_model(twin={"public_id": "site_id"}))

    assert codes(result) == ["DUPLICATE_PUBLIC_ID_NAME"]
    assert result.issues[0].column == "site_id"
    assert result.issues[0].metadata == {"sheets": ["site", "twin"], "value": "site_id"}
    assert (result.repeated_entity_names, result.repeated_public_ids) == (set(), {"site_id"})


def test_skipped_sheet_takes_no_part_in_repeated_names() -> None:
    result = resolve(["site", "tbl_sites"], sheets={"tbl_sites": "nothing"})

    assert result.issues == []
    assert skipped(result) == ["tbl_sites"]


def test_options_entry_for_a_sheet_not_in_the_workbook_blocks() -> None:
    result = resolve(["site"], sheets={"missing": "tbl_sites"})

    assert codes(result) == ["OPTIONS_UNKNOWN_SHEET"]
    assert result.options_issues[0].metadata == {"sheet": "missing", "value": "tbl_sites"}


def test_all_naming_errors_are_returned_together() -> None:
    model = target_model(unnamed={}, odd={"public_id": "odd_key"})

    result = resolve(["unnamed", "odd", "site"], sheets={"gone": "tbl_sites"}, model=model)

    assert codes(result) == ["OPTIONS_UNKNOWN_SHEET", "PUBLIC_ID_NAME_MISSING", "PUBLIC_ID_NAME_INVALID"]
    assert [len(issues) for issues in result.sheet_issues] == [1, 1, 0]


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
