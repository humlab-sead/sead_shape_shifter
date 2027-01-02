"""The Advisor tool that runs the project's checks."""

from typing import Any, Literal

from pydantic_ai import RunContext

from backend.app.models.project import Project
from backend.app.models.validation import (
    DataValidationMode,
    DataValidationStatus,
    ValidationCategory,
    ValidationError,
    ValidationResult,
)
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools.base import (
    AdvisorDeps,
    AdvisorSource,
    Tools,
    ask_for_entity,
    find_similar_target_entity,
    load_project,
    load_target_model,
    show_progress,
)
from backend.app.services.validation_service import get_validation_service

MAX_ISSUES = 50

_CHECK_LABELS = {"structural": "structural checks", "target_model": "target model checks", "data": "data checks"}
_ISSUE_FIELDS = ("severity", "entity", "field", "code", "message", "suggestion")


@Tools.register()
async def run_checks(
    ctx: RunContext[AdvisorDeps],
    check: Literal["structural", "target_model", "data"],
    entity_name: str | None = None,
    full_data: bool = False,
) -> str:
    """Run one of the project's checks now and return the errors and warnings that it finds.

    When ran is false, the check did not run and reason says why; the listed issues can be the cause. At most
    50 issues are shown, and issues_left_out says how many are missing. A sample has only some of the rows, so
    its foreign-key warnings can name values that do exist in the full data.
    When entity_not_covered is set, the target model has no entity with the name you gave. similar_target_entity is
    a target entity with almost the same name. Tell the author about both.

    Args:
        check: structural checks the configuration, target_model compares the project with its target model, and
            data checks the rows that one entity produces.
        entity_name: Name of the entity, exactly as written in the project. Required for data. Limits structural to
            this entity. target_model always covers the whole project, and lists this entity's issues first.
        full_data: Only for data. Checks all rows instead of a sample, which is slow. Use it only when the user asks
            for a full check.
    """
    project_name = ctx.deps.project_name
    project = load_project(ctx)
    if entity_name and entity_name not in project.entities:
        raise ask_for_entity(f"There is no entity named '{entity_name}'.", project.entities)
    if check == "data" and not entity_name:
        raise ask_for_entity("Data checks run for one entity at a time. Give an entity_name.", project.entities)

    checked_entity = entity_name if check != "target_model" else None
    subject = f"`{checked_entity}`" if checked_entity else "the project"
    await show_progress(ctx.deps, f"Running {_CHECK_LABELS[check]} for {subject}")

    outcome: dict[str, Any] = {"check": check, "scope": f"entity '{checked_entity}'" if checked_entity else "whole project"}
    label = f"{subject}: {_CHECK_LABELS[check]}"
    if check == "data":
        assert entity_name is not None
        mode = DataValidationMode.COMPLETE if full_data else DataValidationMode.SAMPLE
        result = await get_validation_service().validate_project_data(project_name, [entity_name], validation_mode=mode)
        label = f"{label}, {mode.value} mode"
        outcome |= {"mode": mode.value, **describe_data_run(result, entity_name)}
        if outcome["ran"]:
            result = without_unrelated_warnings(result, entity_name)
    else:
        if check == "structural":
            result = run_structural_checks(project, entity_name)
        else:
            result = get_validation_service().validate_target_model(project_name)
        # The service gives a reason only when something stopped the check before it started.
        outcome["ran"] = result.status_reason is None
        if result.status_reason:
            outcome["reason"] = result.status_reason
        elif check == "target_model" and entity_name:
            outcome |= describe_missing_target_entity(project, project_name, entity_name)

    # Last, so that only the issues are cut when the text is too long.
    outcome |= describe_issues(result, entity_name)
    text = prepare_for_model(outcome)
    ctx.deps.add_source(AdvisorSource(kind="check", label=f"{'Checked' if outcome['ran'] else 'Could not check'} {label}"))
    return text


def run_structural_checks(project: Project, entity_name: str | None) -> ValidationResult:
    """Check the configuration of one entity, or of the whole project including the errors found while loading it."""
    service = get_validation_service()
    if entity_name:
        return service.validate_entity(project, entity_name)
    result = service.validate_project(project.model_dump(mode="python"), source_path=project.filename)
    return result.model_copy(update={"errors": project.load_errors + result.errors})


def describe_missing_target_entity(project: Project, project_name: str, entity_name: str) -> dict[str, str]:
    """Return that the target model check does not cover an entity, or nothing when the target model has the entity."""
    target_model, _ = load_target_model(project, project_name)
    if target_model is None or entity_name in target_model.entities:
        return {}
    missing = {"entity_not_covered": f"The target model has no entity named '{entity_name}', so this check says nothing about it."}
    if similar := find_similar_target_entity(target_model, entity_name):
        missing["similar_target_entity"] = similar
    return missing


def describe_data_run(result: ValidationResult, entity_name: str) -> dict[str, Any]:
    """Return whether the data check of one entity ran, its status, and the reason when it did not complete."""
    status = result.status or DataValidationStatus.FAILED
    run: dict[str, Any] = {"ran": status == DataValidationStatus.COMPLETED, "status": status.value}
    entity_status = result.entity_statuses.get(entity_name)
    reason = (entity_status.reason if entity_status else None) or result.status_reason
    if reason:
        run["reason"] = reason
    return run


def without_unrelated_warnings(result: ValidationResult, entity_name: str) -> ValidationResult:
    """Leave out the structural warnings of other entities, which the service adds to each data check."""
    warnings = [
        issue for issue in result.warnings if issue.category != ValidationCategory.STRUCTURAL or issue.entity in (None, entity_name)
    ]
    return result.model_copy(update={"warnings": warnings})


def describe_issues(result: ValidationResult, entity_name: str | None) -> dict[str, Any]:
    """Return the number of errors and warnings, and the first issues without their metadata.

    The issues of the given entity come first, then errors before warnings. Metadata is left out because it can
    contain source values.
    """
    issues: list[ValidationError] = result.errors + result.warnings + result.info
    if entity_name:
        issues.sort(key=lambda issue: issue.entity != entity_name)
    description: dict[str, Any] = {"errors": len(result.errors), "warnings": len(result.warnings)}
    if len(issues) > MAX_ISSUES:
        description["issues_left_out"] = len(issues) - MAX_ISSUES
    description["issues"] = [{name: value for name in _ISSUE_FIELDS if (value := getattr(issue, name))} for issue in issues[:MAX_ISSUES]]
    return description
