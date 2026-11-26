"""Gives each sheet its entity name and public ID name, and reports naming errors."""

from dataclasses import dataclass, field

from src.excel_bootstrap.models import blocking_error
from src.excel_bootstrap.options import BootstrapOptions
from src.issues import CoreIssue
from src.target_model.models import TargetModel


@dataclass(slots=True)
class SheetNames:
    """The names of one sheet.

    `entity_name` is None when the sheet is mapped to an unknown table. `public_id` is None when no usable
    public ID name is known.
    """

    sheet_name: str
    entity_name: str | None
    public_id: str | None
    in_target_model: bool


@dataclass(slots=True)
class NamingResult:
    """The names of all sheets, in workbook order, with the naming errors.

    `sheet_issues` has one list per sheet. An error about a repeated name is listed on the first sheet that uses it.
    """

    sheets: list[SheetNames] = field(default_factory=list)
    options_issues: list[CoreIssue] = field(default_factory=list)
    sheet_issues: list[list[CoreIssue]] = field(default_factory=list)
    repeated_entity_names: set[str] = field(default_factory=set)
    repeated_public_ids: set[str] = field(default_factory=set)

    @property
    def issues(self) -> list[CoreIssue]:
        """Returns all naming errors: options errors first, then in workbook order."""
        return self.options_issues + [issue for issues in self.sheet_issues for issue in issues]


def resolve_names(sheet_names: list[str], target_model: TargetModel, options: BootstrapOptions) -> NamingResult:
    """Names each sheet using the first rule that matches.

    1. The options map the sheet to a target model table.
    2. The sheet is named after a target model entity.
    3. The sheet is named after a target model table.
    4. The sheet is outside the target model: it keeps its name and takes its public ID name from the options.

    All errors are collected.
    """
    result = NamingResult()

    for sheet_name in sheet_names:
        issues: list[CoreIssue] = []
        result.sheets.append(_resolve_sheet(sheet_name, target_model, options, issues))
        result.sheet_issues.append(issues)

    result.options_issues = _check_option_entries(result.sheets, options)
    result.repeated_entity_names = _report_repeated_names(result, "entity_name", "DUPLICATE_ENTITY_NAME", "entity name")
    result.repeated_public_ids = _report_repeated_names(result, "public_id", "DUPLICATE_PUBLIC_ID_NAME", "public ID name")

    return result


def _resolve_sheet(sheet_name: str, target_model: TargetModel, options: BootstrapOptions, issues: list[CoreIssue]) -> SheetNames:
    tables: dict[str, str] = {spec.target_table: name for name, spec in target_model.entities.items() if spec.target_table}
    entity_name: str | None

    if sheet_name in options.sheets:
        table: str = options.sheets[sheet_name]
        entity_name = tables.get(table)
        if entity_name is None:
            issues.append(
                blocking_error(
                    "MAPPED_TABLE_UNKNOWN",
                    f"Sheet '{sheet_name}' is mapped to table '{table}', which is not in the target model.",
                    sheet=sheet_name,
                    value=table,
                )
            )
            return SheetNames(sheet_name, entity_name=None, public_id=None, in_target_model=False)
    elif sheet_name in target_model.entities:
        entity_name = sheet_name
    else:
        entity_name = tables.get(sheet_name)

    in_target_model: bool = entity_name is not None
    if entity_name is None:
        entity_name = sheet_name
        public_id: str | None = options.public_ids.get(sheet_name)
    else:
        public_id = target_model.entities[entity_name].public_id

    if public_id is None:
        hint: str = (
            "The target model gives this entity no public ID name."
            if in_target_model
            else "The sheet is not in the target model: add its public ID name under 'public_ids' in the options file. "
            "If the sheet name is an altered SEAD table name, add a 'sheets' mapping instead."
        )
        issues.append(
            blocking_error(
                "PUBLIC_ID_NAME_MISSING", f"Sheet '{sheet_name}' has no public ID name. {hint}", entity=entity_name, sheet=sheet_name
            )
        )
    elif public_id == "system_id" or not public_id.endswith("_id"):
        issues.append(
            blocking_error(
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

    return SheetNames(sheet_name, entity_name=entity_name, public_id=public_id, in_target_model=in_target_model)


def _check_option_entries(sheets: list[SheetNames], options: BootstrapOptions) -> list[CoreIssue]:
    by_name: dict[str, SheetNames] = {sheet.sheet_name: sheet for sheet in sheets}
    issues: list[CoreIssue] = []

    for key, entries in (("sheets", options.sheets), ("public_ids", options.public_ids)):
        for sheet_name, value in entries.items():
            sheet: SheetNames | None = by_name.get(sheet_name)
            if sheet is None:
                issues.append(
                    blocking_error(
                        "OPTIONS_UNKNOWN_SHEET",
                        f"The options file lists sheet '{sheet_name}' under '{key}', but the workbook has no sheet with that name.",
                        sheet=sheet_name,
                        value=value,
                    )
                )
            elif key == "public_ids" and sheet.in_target_model:
                issues.append(
                    blocking_error(
                        "OPTIONS_UNUSED_PUBLIC_ID",
                        f"The options file gives sheet '{sheet_name}' the public ID name '{value}', but the sheet matches "
                        f"target model entity '{sheet.entity_name}', whose public ID name applies. Remove the entry.",
                        entity=sheet.entity_name,
                        sheet=sheet_name,
                        value=value,
                    )
                )

    return issues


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
            blocking_error(
                code,
                f"Sheets {listed} have the same {label} '{name}'.",
                entity=name if attribute == "entity_name" else None,
                column=name if attribute == "public_id" else None,
                sheets=sheet_names,
                value=name,
            )
        )

    return set(repeated)
