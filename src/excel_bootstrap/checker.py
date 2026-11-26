"""Runs all checks on a workbook and returns the checked sheets or the blocking errors."""

from pathlib import Path

from src.excel_bootstrap.checks import IdentityValues, SheetLayout, check_identities, check_layout, check_references
from src.excel_bootstrap.models import CheckedSheet, CheckResult, ColumnReference
from src.excel_bootstrap.naming import NamingResult, resolve_names
from src.excel_bootstrap.options import BootstrapOptions, load_options
from src.excel_bootstrap.reader import SheetData, read_workbook
from src.issues import CoreIssue
from src.target_model.models import TargetModel


def check_workbook(workbook_path: Path, target_model: TargetModel, options_path: Path | None = None) -> CheckResult:
    """Checks a workbook against the rules for creating a project from it.

    Returns every checked sheet, or all blocking errors and no sheets. Errors are ordered with options errors
    first, then by sheet in workbook order. An unreadable workbook or an invalid options file stops the run.
    Does not write any files and does not change any values.
    """
    options: BootstrapOptions | CoreIssue = load_options(options_path)
    sheets: list[SheetData] | CoreIssue = read_workbook(workbook_path)
    if isinstance(options, CoreIssue) or isinstance(sheets, CoreIssue):
        return CheckResult(errors=[issue for issue in (options, sheets) if isinstance(issue, CoreIssue)])

    naming: NamingResult = resolve_names([sheet.name for sheet in sheets], target_model, options)
    layouts: list[SheetLayout] = []
    identities: list[IdentityValues] = []
    sheet_issues: list[list[CoreIssue]] = []

    for sheet, names, naming_issues in zip(sheets, naming.sheets, naming.sheet_issues, strict=True):
        layout, layout_issues = check_layout(sheet, names)
        values, identity_issues = check_identities(layout)
        layouts.append(layout)
        identities.append(values)
        sheet_issues.append(naming_issues + layout_issues + identity_issues)

    # References are checked last, because a column may refer to a sheet that comes later in the workbook.
    references: list[list[ColumnReference]] = []
    for position, issues in enumerate(sheet_issues):
        found, reference_issues = check_references(position, layouts, identities, naming, target_model)
        references.append(found)
        issues.extend(reference_issues)

    errors: list[CoreIssue] = naming.options_issues + [issue for issues in sheet_issues for issue in issues]
    if errors:
        return CheckResult(errors=errors)

    return CheckResult(sheets=[_checked_sheet(layout, found) for layout, found in zip(layouts, references, strict=True)])


def _checked_sheet(layout: SheetLayout, references: list[ColumnReference]) -> CheckedSheet:
    entity_name: str | None = layout.names.entity_name
    public_id: str | None = layout.names.public_id
    assert entity_name is not None and public_id is not None, "A sheet without names has a blocking error"

    return CheckedSheet(
        sheet_name=layout.names.sheet_name,
        entity_name=entity_name,
        public_id=public_id,
        in_target_model=layout.names.in_target_model,
        columns=[str(column.header) for column in layout.columns.values()],
        rows=[[row.values[position] for position in layout.columns] for row in layout.rows],
        row_numbers=[row.number for row in layout.rows],
        references=references,
    )
