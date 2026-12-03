"""Builds small made-up workbooks and a small target model for the Excel bootstrap tests."""

import re
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import openpyxl

from src.target_model.models import TargetModel

# `site` has a direct and a `via` foreign key, `value_class` references itself,
# and the test workbooks leave `method` out.
TARGET_MODEL: dict[str, Any] = {
    "model": {"name": "Bootstrap test model", "version": "1.0.0"},
    "entities": {
        "location": {"target_table": "tbl_locations", "public_id": "location_id"},
        "region": {"target_table": "tbl_regions", "public_id": "region_id"},
        "site": {
            "target_table": "tbl_sites",
            "public_id": "site_id",
            "foreign_keys": [{"entity": "region"}, {"entity": "location", "via": "site_location"}],
        },
        "site_location": {
            "target_table": "tbl_site_locations",
            "public_id": "site_location_id",
            "foreign_keys": [{"entity": "site"}, {"entity": "location"}],
        },
        "sample": {
            "target_table": "tbl_physical_samples",
            "public_id": "physical_sample_id",
            "foreign_keys": [{"entity": "site"}, {"entity": "method"}],
        },
        "value_class": {
            "target_table": "tbl_value_classes",
            "public_id": "value_class_id",
            "foreign_keys": [{"entity": "value_class"}],
        },
        "method": {"target_table": "tbl_methods", "public_id": "method_id"},
        "note": {"target_table": "tbl_notes", "public_id": "note_id"},
        "submission_state": {"target_table": "tbl_submission_states", "public_id": "submission_state_id"},
        "submission": {
            "target_table": "tbl_submissions",
            "public_id": "submission_id",
            "columns": {
                "submission_state_id": {"required": True, "type": "integer"},
                "data_provider_id": {"required": True, "type": "integer"},
                "submission_name": {"required": True, "type": "string"},
                "submission_uuid": {"type": "uuid"},
                "upload_date": {"type": "date"},
                "created_at": {"required": True, "generated": True, "type": "date"},
            },
            "foreign_keys": [{"entity": "submission_state"}, {"entity": "data_provider"}],
        },
        "data_provider": {
            "target_table": "tbl_data_providers",
            "public_id": "data_provider_id",
            "columns": {"data_provider_code": {"required": True, "type": "string"}, "notes": {"type": "string"}},
            "foreign_keys": [{"entity": "method"}],
        },
    },
}


def target_model(**entities: dict[str, Any]) -> TargetModel:
    """Returns the small target model used by the tests. Keyword arguments add or replace entities."""
    return TargetModel.model_validate({**TARGET_MODEL, "entities": {**TARGET_MODEL["entities"], **entities}})


def write_workbook(directory: Path, sheets: dict[str, list[list[Any]]], filename: str = "workbook.xlsx") -> Path:
    """Writes a workbook with one worksheet per entry. The first row of each entry is the header row."""
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for sheet_name, rows in sheets.items():
        worksheet = workbook.create_sheet(sheet_name)
        for row_number, row in enumerate(rows, start=1):
            for column_number, value in enumerate(row, start=1):
                if value is not None:
                    worksheet.cell(row=row_number, column=column_number, value=value)
    path: Path = directory / filename
    workbook.save(path)
    return path


def _rewrite_cell(path: Path, sheet_name: str, cell_reference: str, change: Callable[[str], str]) -> None:
    """Replaces the XML of one cell in a workbook made by `write_workbook`."""
    workbook = openpyxl.load_workbook(path)
    member: str = f"xl/worksheets/sheet{workbook.sheetnames.index(sheet_name) + 1}.xml"

    with zipfile.ZipFile(path) as archive:
        contents: dict[str, bytes] = {name: archive.read(name) for name in archive.namelist()}

    sheet_xml: str = contents[member].decode("utf-8")
    start: int = sheet_xml.index(f'<c r="{cell_reference}"')
    end: int = sheet_xml.index("</c>", start)
    contents[member] = (sheet_xml[:start] + change(sheet_xml[start:end]) + sheet_xml[end:]).encode("utf-8")

    with zipfile.ZipFile(path, "w") as archive:
        for name, content in contents.items():
            archive.writestr(name, content)


def save_exact_integer(path: Path, sheet_name: str, cell_reference: str, value: int) -> None:
    """Stores every digit of an integer in a number cell.

    `openpyxl` rounds large integers to about 16 digits when it writes them.
    """
    _rewrite_cell(path, sheet_name, cell_reference, lambda cell: re.sub(r"<v>[^<]*</v>", f"<v>{value}</v>", cell))


def save_formula_result(path: Path, sheet_name: str, cell_reference: str, result: int | float | str) -> None:
    """Adds a saved result to a formula cell, as Excel does when it saves a workbook.

    `openpyxl` cannot write a saved result, so this rewrites the sheet XML of a workbook made by `write_workbook`.
    """

    def add_result(cell_xml: str) -> str:
        if "<v />" not in cell_xml or "<f>" not in cell_xml:
            raise ValueError(f"Cell {cell_reference} is not a formula without a saved result: {cell_xml}")
        cell_xml = cell_xml.replace("<v />", f"<v>{escape(str(result))}</v>")
        if isinstance(result, str):
            cell_xml = cell_xml.replace(f'<c r="{cell_reference}"', f'<c r="{cell_reference}" t="str"')
        return cell_xml

    _rewrite_cell(path, sheet_name, cell_reference, add_result)
