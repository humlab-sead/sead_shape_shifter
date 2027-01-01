"""The Advisor tool that reads the saved configuration of one entity."""

from typing import Any

from pydantic_ai import RunContext

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, ask_for_entity, load_project
from src.model import TableConfig

MAX_FIXED_ROWS = 20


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
    entities: dict[str, dict[str, Any]] = ProjectMapper.to_core_dict(load_project(ctx))["entities"]
    if entity_name not in entities:
        raise ask_for_entity(f"There is no entity named '{entity_name}'.", entities)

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
