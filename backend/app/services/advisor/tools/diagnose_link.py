"""The Advisor tool that finds out whether the warnings about a link are real, and how many rows they affect."""

import asyncio
from collections.abc import Iterable, Sequence
from itertools import islice
from typing import Any

from loguru import logger
from pydantic_ai import RunContext

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.integrity_troubleshooter import IntegrityTroubleshootValue
from backend.app.models.validation import DataValidationMode, ValidationError, ValidationResult
from backend.app.services.advisor.outbound import REDACTED, prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, load_project
from backend.app.services.advisor.tools.preview_entity import describe_value
from backend.app.services.advisor.tools.run_checks import describe_data_run, describe_issues, without_unrelated_warnings
from backend.app.services.integrity_troubleshooter_service import IntegrityTroubleshooterService
from backend.app.services.link_baseline_service import LinkBaselineService
from backend.app.services.link_experiment_context_store import (
    LinkExperimentContextStore,
    LinkExperimentDiagnostics,
    TrialExceptionGroup,
)
from backend.app.services.link_troubleshooter_service import LinkTroubleshooterService
from backend.app.services.project_service import get_project_service
from backend.app.services.validation_service import get_validation_service
from backend.app.utils.safe_logging import describe_exception
from src.model import ForeignKeyConfig, ShapeShiftProject
from src.validators.data_validators import to_key_scalar

MAX_DIAGNOSES = 5
"""How many warnings one call examines. Each one processes the project again."""

MAX_VALUES = 20
"""How many affected values of each warning the model gets."""

PROGRESS_PAUSE_SECONDS = 0.6
"""How long a progress message waits for the user's page. The progress stream reads the message every 0.5 seconds."""

UNMATCHED_VALUES = "FK_DATA_INTEGRITY"
CHANGED_ROW_COUNT = "ROW_COUNT_MISMATCH"

# The reasons of a diagnosis that ran and did not find the same warning. The services use the same status when they could
# not examine the link at all.
_WARNING_IS_DIFFERENT = frozenset({"count_changed", "no_unmatched_values", "remote_empty", "warning_not_raised", "warning_changed"})

# The store of each diagnosis has only one user.
_OWNER = "advisor"


@Tools.register()
async def diagnose_link(ctx: RunContext[AdvisorDeps], entity_name: str, parent_entity: str | None = None) -> str:
    """Check all rows of an entity, and find out whether the warnings about its links are real and how many rows they affect.

    Lists each link of the entity with the warnings about it. This is a full check, so do not call run_checks as well.

    - reproduced: true means that the warning occurs when all rows are checked. False means that a second run gave another
      result, and reason says which.
    - not_examined: the warning could not be examined, and this is why. It says nothing about whether the warning is real.
    - values_compared and rows_compared count all values of the local keys, and values_without_match and rows_without_match
      those that the parent does not have. unmatched_values has at most 20 of them, with the number of rows of each.
    - rows_before and rows_after are the entity's rows before and after the link. The examples are some of the key values.
    - compares_with_local_identity: true means that the link compares with the numbers that Shape Shifter gives to the
      parent's rows. Codes from the source can equal such a number by chance, and then get the wrong parent without a warning.
    - row_count_checked: false means that the link has no constraints, so rows can be lost or repeated without a warning.
    - other_messages: what the same check found about the entity. It can explain the link.

    When ran is false, the check did not run, and nothing is known about the links.

    Args:
        entity_name: Name of the entity that has the link, which is the one with foreign_keys, not the parent.
        parent_entity: Name of the entity that the link goes to. Leave it out to diagnose all links of the entity.
    """
    deps = ctx.deps
    project = load_project(ctx)
    if entity_name not in project.entities:
        # A normal result, because asking the model to call the tool again would end the question after the second wrong name.
        unknown = {"ran": False, "reason": f"There is no entity named '{entity_name}'.", "entities": sorted(project.entities)}
        return prepare_for_model({"entity": entity_name, **unknown})

    await _show_progress(deps, f"Checking all rows of `{entity_name}`")
    # The current warnings come from this check. The one that the author selected can be from a sample or an older version.
    result = await get_validation_service().validate_project_data(
        deps.project_name, [entity_name], validation_mode=DataValidationMode.COMPLETE
    )
    outcome: dict[str, Any] = {"entity": entity_name, **describe_data_run(result, entity_name)}
    if not outcome["ran"]:
        text = prepare_for_model(outcome | describe_issues(result, entity_name))
        deps.add_source(AdvisorSource(kind="check", label=f"Could not diagnose the links of `{entity_name}`"))
        return text

    core_project = ProjectMapper.to_core(project)
    all_links = core_project.get_table(entity_name).foreign_keys
    links = [link for link in all_links if not parent_entity or link.remote_entity == parent_entity]
    labels: list[str] = []
    if links:
        result = _hide_credentials(without_unrelated_warnings(result, entity_name), all_links)
        outcome |= await _diagnose_links(deps, core_project, entity_name, links, result, labels)
    elif all_links:
        outcome["reason"] = f"'{entity_name}' has no link to '{parent_entity}'."
        outcome["links_to"] = sorted({link.remote_entity for link in all_links})
    else:
        outcome["reason"] = f"'{entity_name}' has no links."
        outcome["entities_with_links"] = sorted(name for name in core_project.entities if core_project.get_table(name).foreign_keys)

    text = prepare_for_model(outcome)
    for label in labels or [f"Checked `{entity_name}`: data checks, {DataValidationMode.COMPLETE.value} mode"]:
        deps.add_source(AdvisorSource(kind="check", label=label))
    return text


async def _diagnose_links(
    deps: AdvisorDeps,
    core_project: ShapeShiftProject,
    entity_name: str,
    links: list[ForeignKeyConfig],
    result: ValidationResult,
    labels: list[str],
) -> dict[str, Any]:
    """Return each link with the warnings about it, and the other messages about the entity.

    Examines the first `MAX_DIAGNOSES` warnings. Adds the label of a source to `labels` for each link with an examined warning.
    """
    positions = {link.fk_index for link in links}
    link_warnings = [issue for issue in result.warnings if _is_link_warning(issue) and issue.metadata.get("fk_index") in positions]
    examined = link_warnings[:MAX_DIAGNOSES]

    described: list[dict[str, Any]] = []
    for link in links:
        subject = f"the link from `{entity_name}` to `{link.remote_entity}`"
        findings: list[dict[str, Any]] = []
        for issue in link_warnings:
            if issue.metadata["fk_index"] != link.fk_index:
                continue
            finding: dict[str, Any] = {"code": issue.code, "message": issue.message}
            if any(issue is other for other in examined):
                if not findings:
                    await _show_progress(deps, f"Diagnosing {subject}")
                finding |= await _diagnose_warning(deps.project_name, entity_name, link, issue)
            else:
                finding["not_examined"] = f"One call examines only the first {MAX_DIAGNOSES} warnings. Give the parent_entity of this link."
            if "reproduced" in finding:
                labels.append(f"Diagnosed {subject}, all rows")
            findings.append(finding)
        described.append({**_describe_link(core_project, link), "warnings": findings})

    diagnosis: dict[str, Any] = {"links": described}
    if len(link_warnings) > len(examined):
        diagnosis["warnings_not_diagnosed"] = len(link_warnings) - len(examined)
    # Last, so that only these are cut when the text is too long.
    diagnosis["other_messages"] = describe_issues(_keep_other_issues(result, entity_name, link_warnings), entity_name)
    return diagnosis


async def _show_progress(deps: AdvisorDeps, message: str) -> None:
    """Report progress, and wait until the user's page has received it.

    The checks that follow keep the server busy for seconds. Without the wait, the page shows the message when they are done.
    """
    # The model can call several tools at once. The others are quick, so their messages come first and do not replace this one.
    await asyncio.sleep(0)
    deps.report(message)
    await asyncio.sleep(PROGRESS_PAUSE_SECONDS)


def _is_link_warning(issue: ValidationError) -> bool:
    """Return whether the troubleshooters can examine a message."""
    return issue.code in (UNMATCHED_VALUES, CHANGED_ROW_COUNT)


def _keep_other_issues(result: ValidationResult, entity_name: str, link_warnings: list[ValidationError]) -> ValidationResult:
    """Return a copy of a result that has only the entity's messages that are not shown with a link."""

    def keep(issues: list[ValidationError]) -> list[ValidationError]:
        return [issue for issue in issues if issue.entity == entity_name and not any(issue is shown for shown in link_warnings)]

    return result.model_copy(update={name: keep(getattr(result, name)) for name in ("errors", "warnings", "info")})


def _hide_credentials(result: ValidationResult, links: list[ForeignKeyConfig]) -> ValidationResult:
    """Return a copy of a result without the values that a warning lists, for each link that compares a credential column.

    `prepare_for_model` recognizes such a column by its name, which is not in the message.
    """
    hidden = {
        link.fk_index: f"foreign key value(s) not found in '{link.remote_entity}'. They are not shown, because they can be credentials."
        for link in links
        if REDACTED in prepare_for_model(dict.fromkeys(link.local_keys, "value"))
    }

    def clean(issue: ValidationError) -> ValidationError:
        text = hidden.get(issue.metadata.get("fk_index")) if issue.code == UNMATCHED_VALUES else None
        return issue.model_copy(update={"message": f"{issue.metadata.get('orphan_count')} {text}"}) if text else issue

    return result.model_copy(update={"warnings": [clean(issue) for issue in result.warnings]})


def _describe_link(core_project: ShapeShiftProject, link: ForeignKeyConfig) -> dict[str, Any]:
    """Return what a link compares, and whether a change in the number of rows would give a warning."""
    how = link.how or "inner"
    identities = {"system_id", core_project.get_table(link.remote_entity).public_id}
    return {
        "parent": link.remote_entity,
        "local_keys": link.local_keys,
        "remote_keys": link.remote_keys,
        "how": how,
        "compares_with_local_identity": not identities.isdisjoint(link.remote_keys),
        # Core also leaves out the comparison for a cross join, which is meant to change the number of rows.
        "row_count_checked": bool(link.has_constraints) and how != "cross",
    }


async def _diagnose_warning(project_name: str, entity_name: str, link: ForeignKeyConfig, issue: ValidationError) -> dict[str, Any]:
    """Return whether a warning is reproduced and what it affects, or why it could not be examined."""
    counts: dict[str, Any] = {}
    if issue.code == CHANGED_ROW_COUNT:
        counts = {"rows_before": issue.metadata.get("row_count_before"), "rows_after": issue.metadata.get("row_count_after")}
    examine = _examine_row_count if issue.code == CHANGED_ROW_COUNT else _examine_values
    try:
        return await examine(project_name, entity_name, link, issue) | counts
    except Exception as error:  # pylint: disable=broad-exception-caught
        # The warning and its counts are still an answer when a link is too large or its data cannot be processed again.
        logger.warning("The Advisor could not diagnose a link: {}", type(error).__name__)
        return {"not_examined": describe_exception(error), **counts}


async def _examine_values(project_name: str, entity_name: str, link: ForeignKeyConfig, issue: ValidationError) -> dict[str, Any]:
    """Compare the values of a link with the parent again. Return how many were compared, and those without a match."""
    # Nothing is stored without an owner.
    response = await IntegrityTroubleshooterService(project_service=get_project_service()).inspect(
        project_name=project_name, issue_type=UNMATCHED_VALUES, local_entity=entity_name, metadata=issue.metadata
    )
    outcome = _describe_status(response.status, response.reason, response.message)
    if response.values is None:
        return outcome

    values = sorted(response.values.values, key=lambda value: -value.local_row_count)
    outcome |= {
        "values_compared": response.compared_value_count,
        "values_without_match": len(values),
        "rows_compared": response.compared_row_count,
        "rows_without_match": sum(value.local_row_count for value in values),
        "unmatched_values": [_describe_unmatched_value(link, value) for value in values[:MAX_VALUES]],
    }
    if len(values) > MAX_VALUES:
        outcome["unmatched_values_left_out"] = len(values) - MAX_VALUES
    return outcome


async def _examine_row_count(project_name: str, entity_name: str, link: ForeignKeyConfig, issue: ValidationError) -> dict[str, Any]:
    """Repeat a link on all rows. Return how many rows have no match or several, and some of their key values."""
    # A store of its own, so that the rows are released with it.
    store = LinkExperimentContextStore()
    service = LinkTroubleshooterService(LinkBaselineService(get_project_service()), context_store=store)
    response = await service.open_context(
        project_name=project_name,
        issue_type=CHANGED_ROW_COUNT.lower(),
        local_entity=entity_name,
        metadata=issue.metadata,
        owner_principal_id=_OWNER,
        project_locator=project_name,
    )
    outcome = _describe_status(response.status, response.reason, response.message)
    if response.context_id is None:
        return outcome

    lookup = await store.lookup_context(response.context_id, owner_principal_id=_OWNER, project_locator=project_name)
    diagnostics: LinkExperimentDiagnostics | None = lookup.context.snapshot.diagnostics if lookup.context else None
    if diagnostics is None or diagnostics.exception_groups is None:
        return outcome | {"details_missing": (diagnostics.message if diagnostics else None) or "The affected rows could not be counted."}

    groups = diagnostics.exception_groups
    return outcome | {
        "rows_without_match": groups.unmatched.total_count,
        "examples_without_match": _describe_examples(link, groups.unmatched),
        "rows_with_several_matches": groups.multiply_matched.total_count,
        "examples_with_several_matches": _describe_examples(link, groups.multiply_matched),
    }


def _describe_status(status: str, reason: str, message: str) -> dict[str, Any]:
    """Return whether a service reproduced a warning, or that it could not examine the link."""
    if status == "reproduced":
        return {"reproduced": True}
    if reason in _WARNING_IS_DIFFERENT:
        return {"reproduced": False, "reason": message}
    return {"not_examined": message}


def _describe_unmatched_value(link: ForeignKeyConfig, value: IntegrityTroubleshootValue) -> dict[str, Any]:
    """Return one value that the parent does not have, and the number of rows with it."""
    return {"value": _describe_key(link.local_keys, value.key_values), "rows": value.local_row_count}


def _describe_examples(link: ForeignKeyConfig, group: TrialExceptionGroup) -> list[dict[str, Any]]:
    """Return the first different key values in a group of rows."""
    keys: Iterable[tuple[Any, ...]] = dict.fromkeys(tuple(to_key_scalar(value) for value in row.key_values) for row in group.rows)
    return [_describe_key(link.local_keys, key) for key in islice(keys, MAX_VALUES)]


def _describe_key(columns: Sequence[str], values: Sequence[Any]) -> dict[str, Any]:
    """Return the values of a key with the names of their columns, by which `prepare_for_model` recognizes credentials."""
    return {column: describe_value(value) for column, value in zip(columns, values)}
