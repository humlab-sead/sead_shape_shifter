"""What all Advisor tools use: the registry, the data they get for a question, and shared functions."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar

from pydantic_ai import ModelRetry, RunContext

from backend.app.models.project import Project
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.project_service import get_project_service
from src.utility import Registry


@dataclass(frozen=True)
class AdvisorSource:
    """Something the Advisor looked at to answer a question."""

    kind: Literal["project", "entity", "check", "preview", "target_model", "document"]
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


def load_project(ctx: RunContext[AdvisorDeps]) -> Project:
    """Load the saved project that the question is about."""
    return get_project_service().load_project(ctx.deps.project_name)


def ask_for_entity(problem: str, entities: Iterable[str], place: str = "this project") -> ModelRetry:
    """Return the error that lets the model call the tool again with the name of an entity that exists in the given place."""
    return ModelRetry(prepare_for_model(f"{problem} Entities in {place}: {', '.join(sorted(entities))}"))
