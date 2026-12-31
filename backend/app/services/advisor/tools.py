"""Read-only tools that the Advisor's model can call.

The application chooses the project, so no tool has a project argument. Every result goes through
`prepare_for_model`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic_ai import ModelRetry, RunContext

from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.project_service import get_project_service
from src.model import TableConfig

MAX_FIXED_ROWS = 20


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
        names = ", ".join(sorted(entities))
        raise ModelRetry(prepare_for_model(f"There is no entity named '{entity_name}'. Entities in this project: {names}"))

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
