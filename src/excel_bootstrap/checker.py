"""Runs all checks on a workbook and returns the loaded sheets, the blocking errors and the warnings."""

from pathlib import Path

from loguru import logger

from src.excel_bootstrap.checks import IdentityValues, SheetLayout, check_identities, check_layout, check_references
from src.excel_bootstrap.models import CheckedSheet, CheckResult, ColumnReference, workbook_issue
from src.excel_bootstrap.naming import NamingResult, resolve_names
from src.excel_bootstrap.options import BootstrapOptions, load_options
from src.excel_bootstrap.reader import SheetData, read_workbook
from src.issues import CoreIssue
from src.target_model.models import TargetModel


def check_workbook(workbook_path: Path, target_model: TargetModel, options_path: Path | None = None) -> CheckResult:
    """Checks a workbook against the rules for creating a project from it.

    Returns all blocking errors and all warnings, and the loaded sheets when there is no blocking error. Both lists
    are in workbook order, with options errors first. An unreadable workbook or an invalid options file stops the
    run. Logs each warning. Does not write any files and does not change any cell values.
    """
    options: BootstrapOptions | CoreIssue = load_options(options_path)
    sheets: list[SheetData] | CoreIssue = read_workbook(workbook_path)
    if isinstance(options, CoreIssue) or isinstance(sheets, CoreIssue):
        return CheckResult(errors=[issue for issue in (options, sheets) if isinstance(issue, CoreIssue)])

    naming: NamingResult = resolve_names([sheet.name for sheet in sheets], target_model, options)
    ignored_columns, ignore_issues = _validate_ignored_columns(sheets, naming, options, target_model)
    naming.options_issues.extend(ignore_issues)
    layouts: list[SheetLayout] = []
    identities: list[IdentityValues] = []
    sheet_issues: list[list[CoreIssue]] = []

    loaded: list[SheetData] = [sheet for sheet in sheets if sheet.name not in naming.skipped]
    for sheet, names, naming_issues in zip(loaded, naming.sheets, naming.sheet_issues, strict=True):
        layout, layout_issues = check_layout(sheet, names, ignored_columns.get(sheet.name, set()))
        values, identity_issues = check_identities(layout)
        layouts.append(layout)
        identities.append(values)
        sheet_issues.append(naming_issues + layout_issues + identity_issues)

    # References are checked last, because a column may refer to a sheet that comes later in the workbook.
    references: list[list[ColumnReference]] = []
    for position, found in enumerate(sheet_issues):
        sheet_references, reference_issues = check_references(position, layouts, identities, naming, target_model)
        references.append(sheet_references)
        found.extend(reference_issues)

    issues: list[CoreIssue] = _in_workbook_order(sheets, naming, sheet_issues)
    errors: list[CoreIssue] = [issue for issue in issues if issue.severity == "error"]
    warnings: list[CoreIssue] = [issue for issue in issues if issue.severity == "warning"]

    for warning in warnings:
        # Passed as arguments, because sheet names and headers can contain braces.
        logger.warning("{}: {}", warning.code, warning.message)

    if errors:
        return CheckResult(errors=errors, warnings=warnings)

    return CheckResult(warnings=warnings, sheets=[_checked_sheet(layout, found) for layout, found in zip(layouts, references, strict=True)])


def _validate_ignored_columns(
    sheets: list[SheetData], naming: NamingResult, options: BootstrapOptions, target_model: TargetModel
) -> tuple[dict[str, set[str]], list[CoreIssue]]:
    """Checks ignore entries and returns the valid columns to remove from each loaded sheet."""
    sheet_by_name: dict[str, SheetData] = {sheet.name: sheet for sheet in sheets}
    names_by_sheet = {names.sheet_name: names for names in naming.sheets}
    configured: dict[str, list[str]] = options.ignore.columns
    issues: list[CoreIssue] = []
    ignored_columns: dict[str, set[str]] = {}

    for sheet_name, columns in configured.items():
        if sheet_name == "wildcard":
            continue
        sheet: SheetData | None = sheet_by_name.get(sheet_name)
        if sheet is None:
            issues.append(
                workbook_issue(
                    "OPTIONS_UNKNOWN_SHEET",
                    f"The options file lists sheet '{sheet_name}' under 'ignore.columns', but the workbook has no sheet with that name.",
                    sheet=sheet_name,
                    value=sheet_name,
                )
            )
            continue

        headers: set[str] = {column.header.strip() for column in sheet.columns if column.header is not None}
        for column in dict.fromkeys(columns):
            if column not in headers:
                issues.append(
                    workbook_issue(
                        "OPTIONS_UNKNOWN_COLUMN",
                        f"The options file lists column '{column}' for sheet '{sheet_name}', but the workbook has no such column.",
                        entity=names_by_sheet[sheet_name].entity_name if sheet_name in names_by_sheet else None,
                        column=column,
                        sheet=sheet_name,
                        value=column,
                    )
                )

    wildcard_columns: list[str] = configured.get("wildcard", [])
    wildcard_conflict: bool = bool(wildcard_columns) and "wildcard" in sheet_by_name
    if wildcard_conflict:
        issues.append(
            workbook_issue(
                "OPTIONS_WILDCARD_SHEET",
                (
                    "The workbook has a sheet named 'wildcard', which cannot be combined with the global "
                    + "'ignore.columns.wildcard' option."
                ),
                sheet="wildcard",
                value="wildcard",
            )
        )

    for sheet in sheets:
        names = names_by_sheet.get(sheet.name)
        if names is None or names.public_id is None:
            continue

        headers: set[str] = {column.header.strip() for column in sheet.columns if column.header is not None}
        sheet_columns: list[str] = configured.get(sheet.name, []) if sheet.name != "wildcard" else []
        requested: list[str] = list(dict.fromkeys(sheet_columns + ([] if wildcard_conflict else wildcard_columns)))
        spec = target_model.entities[names.entity_name]
        protected_columns: set[str] = {
            "system_id",
            names.public_id,
            *(
                entity.public_id
                for entity_name, entity in target_model.entities.items()
                if entity_name != names.entity_name and entity.public_id is not None
            ),
        }
        required_columns: set[str] = {column for column, column_spec in spec.columns.items() if column_spec.required}
        accepted: set[str] = set()

        for column in requested:
            if column not in headers:
                continue
            if column in protected_columns:
                message: str = (
                    f"Column '{column}' on sheet '{sheet.name}' is an identity, foreign key or public-ID reference "
                    "column and cannot be ignored."
                )
                issues.append(
                    workbook_issue(
                        "OPTIONS_PROTECTED_COLUMN",
                        message,
                        entity=names.entity_name,
                        column=column,
                        sheet=sheet.name,
                        value=column,
                    )
                )
            elif column in required_columns:
                issues.append(
                    workbook_issue(
                        "OPTIONS_REQUIRED_COLUMN",
                        f"Column '{column}' on sheet '{sheet.name}' is required by the target model and cannot be ignored.",
                        entity=names.entity_name,
                        column=column,
                        sheet=sheet.name,
                        value=column,
                    )
                )
            else:
                accepted.add(column)

        ignored_columns[sheet.name] = accepted

    return ignored_columns, issues


def _in_workbook_order(sheets: list[SheetData], naming: NamingResult, sheet_issues: list[list[CoreIssue]]) -> list[CoreIssue]:
    """Joins the options errors, the warnings of skipped sheets and the findings of loaded sheets."""
    issues: list[CoreIssue] = list(naming.options_issues)
    loaded = iter(sheet_issues)
    for sheet in sheets:
        issues.extend([naming.skipped[sheet.name]] if sheet.name in naming.skipped else next(loaded))
    return issues


def _checked_sheet(layout: SheetLayout, references: list[ColumnReference]) -> CheckedSheet:
    public_id: str | None = layout.names.public_id
    assert public_id is not None, "A sheet without a public ID name has a blocking error"

    return CheckedSheet(
        sheet_name=layout.names.sheet_name,
        entity_name=layout.names.entity_name,
        public_id=public_id,
        columns=[str(column.header) for column in layout.columns.values()],
        rows=[[row.values[position] for position in layout.columns] for row in layout.rows],
        row_numbers=[row.number for row in layout.rows],
        references=references,
    )
