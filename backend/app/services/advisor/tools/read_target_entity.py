"""The Advisor tool that reads what the project's target model requires."""

from collections.abc import Collection
from dataclasses import asdict
from typing import Any

from pydantic_ai import RunContext

from backend.app.exceptions import DomainException
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, load_project
from backend.app.services.target_model_entity_options_service import TargetModelEntityOptionsService
from backend.app.utils.exceptions import BadRequestError
from src.target_model import TargetModel
from src.target_model.effective_identity import resolve_effective_identity


@Tools.register()
async def read_target_entity(ctx: RunContext[AdvisorDeps], entity_name: str | None = None) -> str:
    """Read what the project's target model requires: the columns, links and identity settings of one entity.

    The target model describes the SEAD database, not the current state of the project. An entity in the project is
    matched with the target entity of the same name. A column or link without required: true is optional. A link with
    required_when is required only under that condition, and a link with via goes through the entity named there.
    public_id is the identity column of the linked entity, and in_project says whether the project has that entity.
    When available is false, the target model could not be read and reason says why.
    When found is false, the target model has no entity of that name, and the names of all its entities are listed. The
    entity can have another name there, or no target entity at all, which is not an error.

    The result has only the links from this entity to others. Two entities can also be linked by a third one that has a
    link to both, as site_location does for site and location. When the question is how to link two entities and neither
    has a link to the other, list the names of all target entities and read the one that links them.

    Args:
        entity_name: Name of the entity in the target model. Leave it out to list the names of all target entities,
            including the required ones that the project does not have.
    """
    project = load_project(ctx)
    ctx.deps.report(f"Reading target entity `{entity_name}`" if entity_name else "Reading the target model")

    reason = "The target model is not set in this project."
    try:
        target_model = TargetModelEntityOptionsService().load_target_model(project, ctx.deps.project_name)
    except BadRequestError as error:
        target_model, reason = None, error.message
    except DomainException as error:
        # The whole project is converted to load the target model, so the error can be in another part of it.
        target_model, reason = None, f"The target model could not be loaded: {error.message}"

    if target_model is None:
        result: dict[str, Any] = {"available": False, "reason": reason}
        label = "Could not read the target model"
    elif entity_name in target_model.entities:
        result = {
            "available": True,
            "target_model": target_model.model.name,
            **_describe_entity(target_model, entity_name, project.entities),
        }
        label = f"Read target entity `{entity_name}`"
    else:
        # An unknown name is an answer, not a wrong call: many entities of a project have no target entity. Asking the model
        # to call the tool again would end the question after the second unknown name.
        unknown = {"entity": entity_name, "found": False} if entity_name else {}
        result = {"available": True, "target_model": target_model.model.name, **unknown, **_list_entities(target_model, project.entities)}
        label = "Read the entity names in the target model"

    text = prepare_for_model(result)
    ctx.deps.add_source(AdvisorSource(kind="target_model", label=label))
    return text


def _describe_entity(target_model: TargetModel, entity_name: str, project_entities: Collection[str]) -> dict[str, Any]:
    """Return one target entity without default values, and its identity settings with the defaults filled in."""
    entity = target_model.entities[entity_name]
    identity = asdict(resolve_effective_identity(entity))
    definition = entity.model_dump(exclude_defaults=True, exclude=set(identity))
    for link in definition.get("foreign_keys", []):
        link["public_id"] = target_model.entities[link["entity"]].public_id
        link["in_project"] = link["entity"] in project_entities
    return {"entity": entity_name, "identity": identity, "definition": definition}


def _list_entities(target_model: TargetModel, project_entities: Collection[str]) -> dict[str, list[str]]:
    """Return the names of the target entities in three groups."""
    missing = [name for name in sorted(target_model.entities) if name not in project_entities]
    return {
        "in_project": sorted(name for name in target_model.entities if name in project_entities),
        "required_but_missing": [name for name in missing if target_model.entities[name].required],
        "other": [name for name in missing if not target_model.entities[name].required],
    }
