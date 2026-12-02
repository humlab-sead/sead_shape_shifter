"""Matches each sheet to a target model entity, and reports naming errors and skipped sheets."""

from dataclasses import dataclass, field

from src.excel_bootstrap.models import workbook_issue
from src.excel_bootstrap.options import BootstrapOptions
from src.issues import CoreIssue
from src.target_model.models import TargetModel


@dataclass(slots=True)
class SheetNames:
    """The names of one loaded sheet. `public_id` is None when the entity has no usable public ID name."""

    sheet_name: str
    entity_name: str
    public_id: str | None


@dataclass(slots=True)
class NamingResult:
    """The names of the loaded sheets, in workbook order, with the naming errors and the skipped sheets.

    `sheet_issues` has one list per loaded sheet. An error about a repeated name is listed on the first sheet that
    uses it. `skipped` maps the name of each skipped sheet to its warning.
    """

    sheets: list[SheetNames] = field(default_factory=list)
    options_issues: list[CoreIssue] = field(default_factory=list)
    sheet_issues: list[list[CoreIssue]] = field(default_factory=list)
    skipped: dict[str, CoreIssue] = field(default_factory=dict)
    repeated_entity_names: set[str] = field(default_factory=set)
    repeated_public_ids: set[str] = field(default_factory=set)

    @property
    def issues(self) -> list[CoreIssue]:
        """Returns all naming errors: options errors first, then in workbook order."""
        return self.options_issues + [issue for issues in self.sheet_issues for issue in issues]


def resolve_names(sheet_names: list[str], target_model: TargetModel, options: BootstrapOptions) -> NamingResult:
    """Matches each sheet to a target model entity.

    The tested name is the mapped name when the options map the sheet, otherwise the sheet name. It is matched
    exactly against entity names first, then table names. A sheet that matches neither is skipped. All errors
    are collected.
    """
    result = NamingResult(options_issues=_check_option_entries(sheet_names, options))
    tables: dict[str, str] = {spec.target_table: name for name, spec in target_model.entities.items() if spec.target_table}

    for sheet_name in sheet_names:
        tested: str = options.sheets.get(sheet_name, sheet_name)
        entity_name: str | None = tested if tested in target_model.entities else tables.get(tested)
        if entity_name is None:
            result.skipped[sheet_name] = _skipped_sheet(sheet_name, tested, mapped=sheet_name in options.sheets)
            continue
        issues: list[CoreIssue] = []
        result.sheets.append(_resolve_sheet(sheet_name, entity_name, target_model, issues))
        result.sheet_issues.append(issues)

    result.repeated_entity_names = _report_repeated_names(result, "entity_name", "DUPLICATE_ENTITY_NAME", "entity name")
    result.repeated_public_ids = _report_repeated_names(result, "public_id", "DUPLICATE_PUBLIC_ID_NAME", "public ID name")

    return result


def _skipped_sheet(sheet_name: str, tested: str, *, mapped: bool) -> CoreIssue:
    subject: str = f"Sheet '{sheet_name}'" + (f", mapped to '{tested}'," if mapped else "")
    return workbook_issue(
        "ENTITY_SKIPPED",
        f"{subject} is skipped: '{tested}' is not a target model entity or table name. "
        "To load the sheet, add or correct a 'sheets' mapping in the options file.",
        sheet=sheet_name,
        value=tested,
    )


def _resolve_sheet(sheet_name: str, entity_name: str, target_model: TargetModel, issues: list[CoreIssue]) -> SheetNames:
    public_id: str | None = target_model.entities[entity_name].public_id

    if public_id is None:
        issues.append(
            workbook_issue(
                "PUBLIC_ID_NAME_MISSING",
                f"Sheet '{sheet_name}' has no public ID name. The target model gives entity '{entity_name}' none.",
                entity=entity_name,
                sheet=sheet_name,
            )
        )
    elif public_id == "system_id" or not public_id.endswith("_id"):
        issues.append(
            workbook_issue(
                "PUBLIC_ID_NAME_INVALID",
                f"Sheet '{sheet_name}' has the public ID name '{public_id}'. It must end with '_id' and cannot be 'system_id'.",
                entity=entity_name,
                column=public_id,
                sheet=sheet_name,
                value=public_id,
            )
        )
        if public_id == "system_id":
            public_id = None  # The system_id column is checked as system_id only.

    return SheetNames(sheet_name, entity_name=entity_name, public_id=public_id)


def _check_option_entries(sheet_names: list[str], options: BootstrapOptions) -> list[CoreIssue]:
    return [
        workbook_issue(
            "OPTIONS_UNKNOWN_SHEET",
            f"The options file lists sheet '{sheet_name}' under 'sheets', but the workbook has no sheet with that name.",
            sheet=sheet_name,
            value=value,
        )
        for sheet_name, value in options.sheets.items()
        if sheet_name not in sheet_names
    ]


def _report_repeated_names(result: NamingResult, attribute: str, code: str, label: str) -> set[str]:
    """Adds one error per name that several sheets use, and returns those names."""
    positions: dict[str, list[int]] = {}
    for position, sheet in enumerate(result.sheets):
        name: str | None = getattr(sheet, attribute)
        if name is not None:
            positions.setdefault(name, []).append(position)

    repeated: dict[str, list[int]] = {name: found for name, found in positions.items() if len(found) > 1}

    for name, found in repeated.items():
        sheet_names: list[str] = [result.sheets[position].sheet_name for position in found]
        listed: str = ", ".join(f"'{sheet_name}'" for sheet_name in sheet_names)
        result.sheet_issues[found[0]].append(
            workbook_issue(
                code,
                f"Sheets {listed} have the same {label} '{name}'.",
                entity=name if attribute == "entity_name" else None,
                column=name if attribute == "public_id" else None,
                sheets=sheet_names,
                value=name,
            )
        )

    return set(repeated)
