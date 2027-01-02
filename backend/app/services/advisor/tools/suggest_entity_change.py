"""The Advisor tool that checks a change to one entity, so that the author can review and save it.

The change exists only in memory. An accepted one is put in the answer, and the user saves it in the entity editor.
"""

import copy
import difflib
from collections import Counter
from collections.abc import Iterator
from typing import Any, get_args

import yaml
from loguru import logger
from pydantic_ai import RunContext

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.advisor import AdvisorSuggestion, AdvisorSuggestionMessage, IssueSeverity
from backend.app.models.entity import Entity, ForeignKeyConfig, ForeignKeyConstraints
from backend.app.models.project import Project
from backend.app.models.shapeshift import PreviewResult
from backend.app.models.validation import ValidationError, ValidationResult
from backend.app.services.advisor.outbound import REDACTED, prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, load_project
from backend.app.services.advisor.tools.preview_entity import MAX_PREVIEW_ROWS, count_rows
from backend.app.services.advisor.tools.read_entity import MAX_FIXED_ROWS, find_users
from backend.app.services.advisor.tools.run_checks import describe_missing_target_entity, run_structural_checks
from backend.app.services.project.entity_operations import compute_entity_etag
from backend.app.services.shapeshift_service import get_shapeshift_service
from backend.app.services.validation_service import get_validation_service
from backend.app.utils.safe_logging import describe_exception
from src.model import TableConfig

MAX_REFUSED_DRAFTS = 3
"""How many refused drafts one question can have. Each one processes the entity and everything it depends on."""

MAX_MESSAGES = 20

PROTECTED_SETTINGS = frozenset({"name", "type", "system_id", "surrogate_id", "values", "materialized"})
PROTECTED_FIXED_SETTINGS = frozenset({"columns", "public_id"})
"""Also protected in a fixed entity, because its rows depend on them."""

NO_MORE_DRAFTS = "No more drafts are checked for this question. Explain the change in words, and say that it was not checked."
TRY_AGAIN = "Correct the draft, or tell the author why there is no suggestion."

_SEVERITIES: tuple[IssueSeverity, ...] = get_args(IssueSeverity)
_ITEM_NAMES = ("entity", "name", "source", "type")
"""The fields that name an item in a list of links, branches, append items or filters."""


class _RefusedDraft(Exception):
    """A draft that is not shown to the author. The message says why, and `errors` are the ones that it would add."""

    def __init__(self, reason: str, errors: list[ValidationError] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.errors = errors or []


# Calls in one response run one after another. Otherwise all of them could be checked before one counts as refused, and the
# change whose check ends last would be kept instead of the last one.
@Tools.register(sequential=True)
async def suggest_entity_change(
    ctx: RunContext[AdvisorDeps], entity_name: str, settings: dict[str, Any], remove: list[str] | None = None
) -> str:
    """Check a change to one saved entity. An accepted change is shown to the author, who decides whether to save it.

    Nothing is saved. The change is applied to the saved entity, checked together with the whole project, and previewed.
    When accepted is true, the application shows the author the difference and these results below your answer. When
    accepted is false, the author sees nothing, and reason says why. At most three drafts can be refused for a question.
    removed_settings lists everything that the saved entity has and the change does not. Check that you meant to remove
    it, and call the tool again with the missing parts if you did not. A later accepted change replaces an earlier one.

    It is not possible to add, rename or delete an entity, to change name, type, system_id, surrogate_id, values or
    materialized, to remove public_id, or to change a materialized entity. In a fixed entity, columns and public_id cannot
    be changed either. Say so, and describe how the author can make the change in the entity editor, where a materialized
    entity has to be unmaterialized first.

    Args:
        entity_name: Name of the saved entity, exactly as written in the project. Read it with read_entity first.
        settings: The new value of each setting that changes, such as {"keys": ["site_name"]}. Give the complete value,
            including the parts that stay the same, such as the other links in foreign_keys. Leave out all other
            settings. Use {} when the change only removes settings.
        remove: Names of whole settings to remove, such as ["filters"]. To remove a part of a setting, give the setting
            without that part in settings.
    """
    deps = ctx.deps
    if deps.refused_drafts >= MAX_REFUSED_DRAFTS:
        return prepare_for_model({"entity": entity_name, "accepted": False, "reason": NO_MORE_DRAFTS})

    project = load_project(ctx)
    deps.report(f"Checking a change to `{entity_name}`")
    completed_checks: list[str] = []
    outcome: dict[str, Any] = {"entity": entity_name}
    try:
        suggestion = await _check_change(deps.project_name, project, entity_name, settings, remove or [], completed_checks)
    except Exception as error:  # pylint: disable=broad-exception-caught
        # A setting with a wrong type can raise any error in the checks, which are written for a project that loads.
        deps.refused_drafts += 1
        if isinstance(error, _RefusedDraft):
            outcome |= {"accepted": False, "reason": error.reason}
            if error.errors:
                outcome["errors"] = [_describe_error(issue) for issue in error.errors[:MAX_MESSAGES]]
        else:
            logger.warning("The Advisor could not check a change to an entity: {}", type(error).__name__)
            outcome |= {"accepted": False, "reason": f"The change could not be checked: {describe_exception(error)}"}
        outcome["next_step"] = TRY_AGAIN if deps.refused_drafts < MAX_REFUSED_DRAFTS else NO_MORE_DRAFTS
    else:
        deps.suggestion = suggestion
        # The application has the configuration and the difference. The model knows them, because it wrote the change.
        outcome |= {"accepted": True, **suggestion.model_dump(exclude={"entity_name", "base_etag", "configuration", "difference"})}

    text = prepare_for_model(outcome)
    if completed_checks:
        deps.add_source(AdvisorSource(kind="check", label=f"Checked a change to `{entity_name}`: {', '.join(completed_checks)}"))
    return text


async def _check_change(
    project_name: str, project: Project, entity_name: str, settings: dict[str, Any], remove: list[str], completed_checks: list[str]
) -> AdvisorSuggestion:
    """Return the suggestion for a change that passes all checks. Adds the name of each check that ran to `completed_checks`.

    Raises:
        _RefusedDraft: If the change is not allowed, adds an error to the project, or cannot be checked.
    """
    project_cfg = ProjectMapper.to_core_dict(project)
    entities: dict[str, dict[str, Any]] = project_cfg["entities"]
    saved, draft = _apply_change(entities, entity_name, settings, remove)
    changed_project = ProjectMapper.to_api_config(
        {**project_cfg, "entities": {**entities, entity_name: copy.deepcopy(draft)}}, project_cfg["metadata"]["name"], project.filename
    )

    structure = run_structural_checks(changed_project, None)
    if structure.status_reason:
        raise _RefusedDraft(structure.status_reason)
    completed_checks.append("structural checks")
    target = get_validation_service().validate_target_model(project_name, project=changed_project)
    if not target.status_reason:
        completed_checks.append("target model checks")
    not_compared = _refuse_added_errors(
        {
            "structural checks": (run_structural_checks(project, None), structure),
            "target model checks": (get_validation_service().validate_target_model(project_name, project=project), target),
        }
    )

    rows_before = await _count_saved_rows(project_name, entity_name)
    try:
        # The service changes the configuration that it gets, for example to an absolute file path.
        preview = await get_shapeshift_service().preview_entity(
            project_name, entity_name, limit=MAX_PREVIEW_ROWS, override_config=copy.deepcopy(draft)
        )
    except Exception as error:
        raise _RefusedDraft(f"The entity cannot be previewed with this change: {describe_exception(error)}") from error
    completed_checks.append("preview")

    return AdvisorSuggestion(
        entity_name=entity_name,
        base_etag=compute_entity_etag(project.entities[entity_name]),
        configuration=draft,
        changed_settings=[name for name in {**saved, **draft} if name not in saved or name not in draft or saved[name] != draft[name]],
        removed_settings=list(_find_removed_settings(saved, draft)),
        difference=_describe_difference(saved, draft),
        rows_before=rows_before,
        rows_after=count_rows(preview),
        messages=_collect_messages(entity_name, [structure, target], preview),
        not_checked=_list_unchecked(project_name, changed_project, entity_name, entities, target) + not_compared,
    )


def _apply_change(
    entities: dict[str, dict[str, Any]], entity_name: str, settings: dict[str, Any], remove: list[str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the saved configuration of an entity and a copy with the change.

    A setting that the model repeats without a change is ignored. One with the value null is removed, because the entity
    editor does not save empty values.

    Raises:
        _RefusedDraft: If the change is not allowed or changes nothing. The message names all problems.
    """
    if entity_name not in entities:
        raise _RefusedDraft(
            f"There is no saved entity named '{entity_name}', and a suggestion cannot add one. Entities in this project: "
            f"{', '.join(sorted(entities))}"
        )
    if TableConfig(entities_cfg=entities, entity_name=entity_name).is_materialized:
        raise _RefusedDraft(f"'{entity_name}' is materialized, so its configuration cannot be changed until it is unmaterialized.")

    saved = entities[entity_name]
    current = {"name": entity_name, **saved}
    different = {name: value for name, value in settings.items() if current.get(name) != value}
    changed = {name: value for name, value in different.items() if value is not None}
    removed = {*remove, *(different.keys() - changed.keys())}

    if problems := [
        *_find_setting_problems(saved, changed, removed),
        *_find_link_problems(changed.get("foreign_keys")),
        *_find_value_problems(saved, changed, removed),
    ]:
        raise _RefusedDraft(" ".join(problems))
    # A setting that is already empty stays as it is written.
    removed = {name for name in removed if saved.get(name) is not None}
    if not changed and not removed:
        raise _RefusedDraft("The change is the same as the saved entity.")
    draft = copy.deepcopy({name: value for name, value in {**saved, **changed}.items() if name not in removed})
    return saved, draft


def _find_setting_problems(saved: dict[str, Any], changed: dict[str, Any], removed: set[str]) -> Iterator[str]:
    """Yield why settings cannot be changed or removed."""
    is_fixed = saved.get("type") == "fixed"
    protected = PROTECTED_SETTINGS | PROTECTED_FIXED_SETTINGS if is_fixed else PROTECTED_SETTINGS
    names = changed.keys() | removed
    if found := sorted(names & protected):
        yield f"A suggestion cannot change these settings of {'a fixed' if is_fixed else 'an'} entity: {', '.join(found)}."
    if "public_id" in removed - protected:
        # Saving an entity puts it back, so the saved entity would differ from the one that was checked.
        yield "public_id can be changed, but not removed."
    if unknown := sorted(names - protected - set(Entity.model_fields) - set(saved)):
        yield f"An entity has no settings with these names: {', '.join(unknown)}. Use the names of whole settings, not of their parts."
    if both := sorted(changed.keys() & removed):
        yield f"These settings are both changed and removed: {', '.join(both)}."


def _find_link_problems(foreign_keys: Any) -> Iterator[str]:
    """Yield the fields of each link that do not exist. The checks would ignore most of them."""
    link_fields, constraint_fields = set(ForeignKeyConfig.model_fields), set(ForeignKeyConstraints.model_fields)
    for link in foreign_keys if isinstance(foreign_keys, list) else []:
        if not isinstance(link, dict):
            continue
        constraints = link.get("constraints")
        unknown = [str(field) for field in link if field not in link_fields]
        if isinstance(constraints, dict):
            unknown += [f"constraints.{field}" for field in constraints if field not in constraint_fields]
        if unknown:
            yield f"The link to '{link.get('entity')}' has fields that do not exist: {', '.join(unknown)}."


def _find_value_problems(saved: dict[str, Any], changed: dict[str, Any], removed: set[str]) -> Iterator[str]:
    """Yield why the values would lose data that the model has not seen."""
    if _contains(changed, REDACTED):
        yield f"{REDACTED} stands for a credential that is not shown to you. Leave out the setting that contains it."
    append = saved.get("append")
    if "append" in changed.keys() | removed and any(
        isinstance(item, dict) and isinstance(item.get("values"), list) and len(item["values"]) > MAX_FIXED_ROWS
        for item in (append if isinstance(append, list) else [append])
    ):
        yield f"append cannot be changed, because it has a list of more than {MAX_FIXED_ROWS} rows, which are not all shown to you."


def _contains(value: Any, text: str) -> bool:
    """Return whether a text occurs anywhere in a value, including the names in mappings."""
    if isinstance(value, dict):
        return any(_contains(item, text) for pair in value.items() for item in pair)
    if isinstance(value, list):
        return any(_contains(item, text) for item in value)
    return isinstance(value, str) and text in value


def _refuse_added_errors(results: dict[str, tuple[ValidationResult, ValidationResult]]) -> list[str]:
    """Compare the results of each check for the saved and the changed project. Return which checks could not be compared.

    A check that could not run on the saved project found only what stopped it. When the change repairs this, the check
    finds all errors of the project for the first time, and they can be older than the change.

    Raises:
        _RefusedDraft: If a check that can be compared has an error that the saved project does not have.
    """
    saved_errors: list[ValidationError] = []
    changed_errors: list[ValidationError] = []
    not_compared: list[str] = []
    for check, (saved, changed) in results.items():
        if not saved.status_reason or changed.status_reason:
            saved_errors += saved.errors
            changed_errors += changed.errors
        elif unknown := _find_added_errors(saved.errors, changed.errors):
            not_compared.append(
                f"It is unknown whether the change adds errors to the {check}, because they could not run on the saved project. "
                f"Errors that were not found before: {len(unknown)}."
            )
    if added := _find_added_errors(saved_errors, changed_errors):
        raise _RefusedDraft("The change adds errors that the saved project does not have.", added)
    return not_compared


def _find_added_errors(saved: list[ValidationError], changed: list[ValidationError]) -> list[ValidationError]:
    """Return the errors of each entity, code and field that has more of them than in the saved project."""

    def key(error: ValidationError) -> tuple[str | None, str | None, str | None]:
        return error.entity, error.code, error.field

    added = Counter(map(key, changed)) - Counter(map(key, saved))
    candidates = [error for error in changed if key(error) in added]
    known = {(key(error), error.message) for error in saved}
    # The errors with a new text explain the increase best. An error can also occur once more with the same text.
    return [error for error in candidates if (key(error), error.message) not in known] or candidates


async def _count_saved_rows(project_name: str, entity_name: str) -> int | None:
    """Return the number of rows of the saved entity, or None when it cannot be previewed, which can be why it is changed."""
    try:
        return count_rows(await get_shapeshift_service().preview_entity(project_name, entity_name, limit=MAX_PREVIEW_ROWS))
    except Exception as error:  # pylint: disable=broad-exception-caught
        logger.warning("The Advisor could not preview a saved entity: {}", type(error).__name__)
        return None


def _find_removed_settings(saved: Any, draft: Any, path: str = "") -> Iterator[str]:
    """Yield the path of everything that is in the saved configuration and not in the draft.

    Examples are `filters`, `columns[note]` and `foreign_keys[sample_type].constraints`. A part that got another name is
    included, because the old one is gone. A whole setting with the value null is left out, because it has no effect. Inside
    a setting, null can have a meaning, such as an extra column without values.
    """
    if isinstance(saved, dict) and isinstance(draft, dict):
        for name, value in saved.items():
            name_path = f"{path}.{name}" if path else str(name)
            if name in draft:
                yield from _find_removed_settings(value, draft[name], name_path)
            elif path or value is not None:
                yield name_path
    elif isinstance(saved, list) and isinstance(draft, list):
        # Equal items are left out first, so that a changed item is compared with the right one of several with its name.
        remaining = [item for item in draft if item not in saved]
        for position, item in enumerate(saved):
            if item in draft:
                continue
            label = _name_item(item, position)
            match = next((other for other in remaining if _name_item(other, position) == label), None)
            if match is None:
                yield f"{path}[{label}]"
            else:
                remaining.remove(match)
                yield from _find_removed_settings(item, match, f"{path}[{label}]")
    elif isinstance(saved, (dict, list)):
        # Some settings can be a mapping, a list or one name, such as the extra columns of a link.
        kept = draft if isinstance(draft, (dict, list)) else [draft]
        yield from (f"{path}[{_name_item(item, position)}]" for position, item in enumerate(saved) if item not in kept)
    elif isinstance(saved, str) and isinstance(draft, (dict, list)) and saved not in draft:
        yield f"{path}[{saved}]"


def _name_item(item: Any, position: int) -> str:
    """Return the name of an item in a list: a text itself, the entity of a link, or otherwise its number from 1."""
    if isinstance(item, dict):
        return next((str(item[field]) for field in _ITEM_NAMES if item.get(field)), str(position + 1))
    return str(position + 1) if isinstance(item, list) else str(item)


class _DifferenceDumper(yaml.SafeDumper):
    """Writes each list item and each line of a query on a line of its own, so that the difference shows only what changed.

    The writer of `YamlService` puts short lists on one line. It also saves the project files, and does not work any more
    after it has failed once.
    """

    def ignore_aliases(self, data: Any) -> bool:
        """Write a value that occurs again in full."""
        return True


_DifferenceDumper.add_representer(
    str, lambda dumper, text: dumper.represent_scalar("tag:yaml.org,2002:str", text, style="|" if "\n" in text else None)
)


def _describe_difference(saved: dict[str, Any], draft: dict[str, Any]) -> str:
    """Return the unified diff of the two configurations as YAML.

    The fixed rows are left out. They cannot change, and there can be thousands of them.
    """

    def write(configuration: dict[str, Any]) -> list[str]:
        shown = {name: value for name, value in configuration.items() if name != "values"}
        return yaml.dump(shown, Dumper=_DifferenceDumper, sort_keys=False, allow_unicode=True, width=float("inf")).splitlines()

    return "\n".join(difflib.unified_diff(write(saved), write(draft), "saved", "suggested", lineterm=""))


def _collect_messages(entity_name: str, results: list[ValidationResult], preview: PreviewResult) -> list[AdvisorSuggestionMessage]:
    """Return the issues that the changed entity still has, errors first. An error from loading is in both results."""
    found: list[tuple[IssueSeverity, str]] = [
        (issue.severity, issue.message)
        for result in results
        for issue in result.errors + result.warnings + result.info
        if issue.entity == entity_name
    ]
    found += [(issue["severity"], issue["message"]) for issue in preview.validation_issues if issue["local_entity"] == entity_name]
    unique = sorted(dict.fromkeys(found), key=lambda issue: _SEVERITIES.index(issue[0]))
    return [AdvisorSuggestionMessage(severity=severity, text=text) for severity, text in unique[:MAX_MESSAGES]]


def _list_unchecked(
    project_name: str, changed_project: Project, entity_name: str, entities: dict[str, dict[str, Any]], target: ValidationResult
) -> list[str]:
    """Return what the checks do not cover."""
    unchecked = ["The data checks were not run. They need the saved entity, so run them after you save."]
    if users := find_users(entities, entity_name):
        names = ", ".join(f"`{name}`" for name in users)
        unchecked.append(f"The rows of the entities that use `{entity_name}` were not checked: {names}.")
    if target.status_reason:
        unchecked.append(f"The target model check did not run. {target.status_reason}")
    elif missing := describe_missing_target_entity(changed_project, project_name, entity_name):
        similar = missing.get("similar_target_entity")
        unchecked.append(missing["entity_not_covered"] + (f" It has a similar one: `{similar}`." if similar else ""))
    return unchecked


def _describe_error(error: ValidationError) -> dict[str, Any]:
    """Return the parts of an error that help to correct the draft."""
    return {name: value for name in ("entity", "field", "code", "message", "suggestion") if (value := getattr(error, name))}
