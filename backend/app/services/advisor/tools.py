"""Read-only tools that the Advisor's model can call.

The application chooses the project, so no tool has a project argument. Every result goes through
`prepare_for_model`. The agent offers the functions that are registered with `@Tools.register()`.
"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar

from loguru import logger
from pydantic_ai import ModelRetry, RunContext

from backend.app.exceptions import DataIntegrityError
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.project import Project
from backend.app.models.validation import (
    DataValidationMode,
    DataValidationStatus,
    ValidationCategory,
    ValidationError,
    ValidationResult,
)
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.dependency_service import DependencyGraph, get_dependency_service
from backend.app.services.project_service import get_project_service
from backend.app.services.validation_service import get_validation_service
from src.model import TableConfig
from src.utility import Registry

MAX_FIXED_ROWS = 20
MAX_ISSUES = 50

_CHECK_LABELS = {"structural": "structural checks", "target_model": "target model checks", "data": "data checks"}
_ISSUE_FIELDS = ("severity", "entity", "field", "code", "message", "suggestion")


@dataclass(frozen=True)
class AdvisorSource:
    """Something the Advisor looked at to answer a question."""

    kind: Literal["project", "entity", "check"]
    label: str


@dataclass
class AdvisorDeps:
    """What the tools need to answer one question."""

    project_name: str
    report: Callable[[str], None]
    """Shows a progress message to the user."""
    sources: list[AdvisorSource] = field(default_factory=list)
    """Filled by the tools that succeed, in the order they ran."""

    def add_source(self, source: AdvisorSource) -> None:
        """Add a source unless the list already has it."""
        if source not in self.sources:
            self.sources.append(source)


ToolFunction = TypeVar("ToolFunction", bound=Callable[..., Awaitable[str]])


class ToolsRegistry(Registry[Callable[..., Awaitable[str]]]):
    """Registry for the tools that the Advisor's model can call, in the order they are offered.

    Register a tool without a key. The model sees the function's name, which is also the default key.
    """

    items: dict[str, Callable[..., Awaitable[str]]] = {}

    @classmethod
    def register(cls, **args: Any) -> Callable[[ToolFunction], ToolFunction]:
        """Register a tool. Keeps the function's type, so that direct calls to the tool are type-checked."""
        return super().register(**args)


Tools: ToolsRegistry = ToolsRegistry()  # pylint: disable=invalid-name


@Tools.register()
async def project_overview(ctx: RunContext[AdvisorDeps]) -> str:
    """Read an overview of the project: its entities, how they depend on each other, and its target model.

    For each entity, depends_on names the entities that are processed before it. Foreign keys with a deferred
    dependency are not included; read_entity shows them. A cycle is a chain of entities that depend on each other.
    """
    ctx.deps.report("Reading the project overview")
    text = prepare_for_model(_describe_project(get_project_service().load_project(ctx.deps.project_name)))
    ctx.deps.add_source(AdvisorSource(kind="project", label="Read project overview"))
    return text


@Tools.register()
async def read_entity(ctx: RunContext[AdvisorDeps], entity_name: str) -> str:
    """Read the saved configuration of one entity in the project.

    Returns the entity's YAML configuration, its foreign keys, and the entities that use it. Directives such as
    @value:, @load: and ${NAME} are shown as written. At most 20 rows of fixed values are shown; rows_left_out
    says how many are missing from the result.

    Args:
        entity_name: Name of the entity, exactly as written in the project.
    """
    ctx.deps.report(f"Reading `{entity_name}`")
    # The mapper returns the entities as they are written to the project file, with directives unresolved.
    entities: dict[str, dict[str, Any]] = ProjectMapper.to_core_dict(get_project_service().load_project(ctx.deps.project_name))["entities"]
    if entity_name not in entities:
        raise _ask_for_entity(f"There is no entity named '{entity_name}'.", entities)

    configuration, rows_left_out = _limit_fixed_rows(entities[entity_name])
    result: dict[str, Any] = {
        "entity": entity_name,
        "foreign_keys": _summarize_foreign_keys(configuration.get("foreign_keys")),
        "used_by": _find_users(entities, entity_name),
    }
    if rows_left_out:
        result["rows_left_out"] = rows_left_out
    # Last, so that only the configuration is cut when the text is too long.
    result["configuration"] = configuration

    text = prepare_for_model(result)
    ctx.deps.add_source(AdvisorSource(kind="entity", label=f"Read `{entity_name}`: saved configuration"))
    return text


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

    Args:
        check: structural checks the configuration, target_model compares the project with its target model, and
            data checks the rows that one entity produces.
        entity_name: Name of the entity, exactly as written in the project. Required for data. Limits structural to
            this entity. target_model always covers the whole project, and lists this entity's issues first.
        full_data: Only for data. Checks all rows instead of a sample, which is slow. Use it only when the user asks
            for a full check.
    """
    project_name = ctx.deps.project_name
    project = get_project_service().load_project(project_name)
    if entity_name and entity_name not in project.entities:
        raise _ask_for_entity(f"There is no entity named '{entity_name}'.", project.entities)
    if check == "data" and not entity_name:
        raise _ask_for_entity("Data checks run for one entity at a time. Give an entity_name.", project.entities)

    checked_entity = entity_name if check != "target_model" else None
    subject = f"`{checked_entity}`" if checked_entity else "the project"
    ctx.deps.report(f"Running {_CHECK_LABELS[check]} for {subject}")

    outcome: dict[str, Any] = {"check": check, "scope": f"entity '{checked_entity}'" if checked_entity else "whole project"}
    label = f"{subject}: {_CHECK_LABELS[check]}"
    if check == "data":
        assert entity_name is not None
        mode = DataValidationMode.COMPLETE if full_data else DataValidationMode.SAMPLE
        result = await get_validation_service().validate_project_data(project_name, [entity_name], validation_mode=mode)
        label = f"{label}, {mode.value} mode"
        outcome |= {"mode": mode.value, **_describe_data_run(result, entity_name)}
        if outcome["ran"]:
            result = _without_unrelated_warnings(result, entity_name)
    else:
        if check == "structural":
            result = _run_structural_checks(project, entity_name)
        else:
            result = get_validation_service().validate_target_model(project_name)
        # The service gives a reason only when something stopped the check before it started.
        outcome["ran"] = result.status_reason is None
        if result.status_reason:
            outcome["reason"] = result.status_reason

    # Last, so that only the issues are cut when the text is too long.
    outcome |= _describe_issues(result, entity_name)
    text = prepare_for_model(outcome)
    ctx.deps.add_source(AdvisorSource(kind="check", label=f"{'Checked' if outcome['ran'] else 'Could not check'} {label}"))
    return text


def _ask_for_entity(problem: str, entities: Iterable[str]) -> ModelRetry:
    """Return the error that lets the model call the tool again with the name of an existing entity."""
    return ModelRetry(prepare_for_model(f"{problem} Entities in this project: {', '.join(sorted(entities))}"))


def _describe_project(project: Project) -> dict[str, Any]:
    """Return the project's entities, dependencies, target model and provider pair.

    Leaves out the project options, which can hold connection settings. The entities come last, so that
    only they are cut when the text is too long.
    """
    configuration = ProjectMapper.to_core_dict(project)
    metadata: dict[str, Any] = configuration["metadata"]
    entities: dict[str, dict[str, Any]] = {name: {"type": entity.get("type")} for name, entity in configuration["entities"].items()}
    overview: dict[str, Any] = {
        "project": metadata["name"],
        "target_model": _name_target_model(metadata.get("target_model")) or "not set",
        "data_provider_code": metadata["data_provider_code"] or "not set",
        "provider_schema": metadata["provider_schema"] or "not set",
    }

    graph = _analyze_dependencies(project)
    if graph is None:
        overview["dependencies"] = (
            "unavailable: the configuration of at least one entity could not be analyzed. "
            "Run the structural checks, or read one entity to see what it links to."
        )
    else:
        overview["cycles"] = graph["cycles"]
        # The graph also has a node for each planned entity, which is not in the configuration yet.
        for node in graph["nodes"]:
            if node["name"] in entities:
                entities[node["name"]]["depends_on"] = sorted(node["depends_on"], key=str)

    overview["entities"] = entities
    return overview


def _name_target_model(target_model: Any) -> Any:
    """Return the name of a target model that is written in the project, or the reference to its file as written."""
    if not isinstance(target_model, dict):
        return target_model
    model = target_model.get("model")
    return (model.get("name") if isinstance(model, dict) else None) or "set, but without a name"


def _analyze_dependencies(project: Project) -> DependencyGraph | None:
    """Return the dependency graph, or None when an entity's configuration prevents the analysis.

    The service raises AttributeError or TypeError for some of these entities, for example when a directive
    stands where it expects a list.
    """
    try:
        return get_dependency_service().analyze_dependencies(project)
    except (DataIntegrityError, AttributeError, TypeError) as error:
        logger.warning("The Advisor could not analyze the project's dependencies: {}", type(error).__name__)
        return None


def _run_structural_checks(project: Project, entity_name: str | None) -> ValidationResult:
    """Check the configuration of one entity, or of the whole project including the errors found while loading it."""
    service = get_validation_service()
    if entity_name:
        return service.validate_entity(project, entity_name)
    result = service.validate_project(project.model_dump(mode="python"), source_path=project.filename)
    return result.model_copy(update={"errors": project.load_errors + result.errors})


def _describe_data_run(result: ValidationResult, entity_name: str) -> dict[str, Any]:
    """Return whether the data check of one entity ran, its status, and the reason when it did not complete."""
    status = result.status or DataValidationStatus.FAILED
    run: dict[str, Any] = {"ran": status == DataValidationStatus.COMPLETED, "status": status.value}
    entity_status = result.entity_statuses.get(entity_name)
    reason = (entity_status.reason if entity_status else None) or result.status_reason
    if reason:
        run["reason"] = reason
    return run


def _without_unrelated_warnings(result: ValidationResult, entity_name: str) -> ValidationResult:
    """Leave out the structural warnings of other entities, which the service adds to each data check."""
    warnings = [
        issue for issue in result.warnings if issue.category != ValidationCategory.STRUCTURAL or issue.entity in (None, entity_name)
    ]
    return result.model_copy(update={"warnings": warnings})


def _describe_issues(result: ValidationResult, entity_name: str | None) -> dict[str, Any]:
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


def _limit_fixed_rows(configuration: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Return a copy with at most `MAX_FIXED_ROWS` rows in each list of fixed values, and the number of rows left out."""
    limited = dict(configuration)
    rows_left_out = 0

    values = limited.get("values")
    if isinstance(values, list) and len(values) > MAX_FIXED_ROWS:
        limited["values"] = values[:MAX_FIXED_ROWS]
        rows_left_out = len(values) - MAX_FIXED_ROWS

    if isinstance(limited.get("append"), list):
        items = [_limit_fixed_rows(item) if isinstance(item, dict) else (item, 0) for item in limited["append"]]
        limited["append"] = [item for item, _ in items]
        rows_left_out += sum(left_out for _, left_out in items)

    return limited, rows_left_out


def _summarize_foreign_keys(foreign_keys: Any) -> Any:
    """Return the target and key columns of each foreign key. A directive in place of the list is returned as written."""
    if not isinstance(foreign_keys, list):
        return foreign_keys or []
    return [
        {key: item.get(key) for key in ("entity", "local_keys", "remote_keys")} if isinstance(item, dict) else item for item in foreign_keys
    ]


def _find_users(entities: dict[str, dict[str, Any]], entity_name: str) -> list[str]:
    """Return the entities whose configuration refers to this entity, for example as source or foreign-key target."""
    return [
        name
        for name, configuration in entities.items()
        if name != entity_name and configuration and entity_name in TableConfig(entities_cfg=entities, entity_name=name).referenced_entities
    ]
