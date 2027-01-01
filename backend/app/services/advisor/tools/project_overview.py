"""The Advisor tool that gives an overview of the project."""

from typing import Any

from loguru import logger
from pydantic_ai import RunContext

from backend.app.exceptions import DataIntegrityError
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.project import Project
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, load_project
from backend.app.services.dependency_service import DependencyGraph, get_dependency_service


@Tools.register()
async def project_overview(ctx: RunContext[AdvisorDeps]) -> str:
    """Read an overview of the project: its entities, how they depend on each other, and its target model.

    For each entity, depends_on names the entities that are processed before it. Foreign keys with a deferred
    dependency are not included; read_entity shows them. A cycle is a chain of entities that depend on each other.
    """
    ctx.deps.report("Reading the project overview")
    text = prepare_for_model(_describe_project(load_project(ctx)))
    ctx.deps.add_source(AdvisorSource(kind="project", label="Read project overview"))
    return text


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
