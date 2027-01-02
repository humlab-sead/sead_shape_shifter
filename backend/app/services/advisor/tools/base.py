"""What all Advisor tools use: the registry, the data they get for a question, and shared functions."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Any, Literal, TypeVar

from pydantic_ai import ModelRetry, RunContext

from backend.app.exceptions import DomainException
from backend.app.models.advisor import AdvisorSuggestion
from backend.app.models.project import Project
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.project_service import get_project_service
from backend.app.services.target_model_entity_options_service import TargetModelEntityOptionsService
from backend.app.utils.exceptions import BadRequestError
from src.target_model import TargetModel
from src.utility import Registry

MIN_NAME_SIMILARITY = 0.8
"""How similar two entity names must be, from 0 to 1. It is high enough to match a plural with its singular."""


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
    suggestion: AdvisorSuggestion | None = None
    """The last change that passed the checks. It is shown with the answer."""
    refused_drafts: int = 0
    """How many changes did not pass the checks."""

    def add_source(self, source: AdvisorSource) -> None:
        """Add a source unless the list already has it."""
        if source not in self.sources:
            self.sources.append(source)


ToolFunction = TypeVar("ToolFunction", bound=Callable[..., Awaitable[str]])


class ToolsRegistry(Registry[Callable[..., Awaitable[str]]]):
    """Registry for the tools that the Advisor's model can call, in the order they are offered.

    Register a tool without a key. The model sees the function's name, which is also the default key. Other arguments
    are options of the Pydantic AI `Tool`, such as `sequential=True` for a tool that must not run together with others.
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


def load_target_model(project: Project, project_name: str) -> tuple[TargetModel | None, str]:
    """Return the project's target model, or None and the reason why it is not available."""
    try:
        target_model = TargetModelEntityOptionsService().load_target_model(project, project_name)
    except BadRequestError as error:
        return None, error.message
    except DomainException as error:
        # The whole project is converted to load the target model, so the error can be in another part of it.
        return None, f"The target model could not be loaded: {error.message}"
    return target_model, "" if target_model else "The target model is not set in this project."


def find_similar_target_entity(target_model: TargetModel, entity_name: str) -> str | None:
    """Return the target entity with the most similar name, such as `dataset_contact` for `dataset_contacts`, or None."""
    return next(iter(get_close_matches(entity_name, target_model.entities, n=1, cutoff=MIN_NAME_SIMILARITY)), None)


def ask_for_entity(problem: str, entities: Iterable[str]) -> ModelRetry:
    """Return the error that lets the model call the tool again with the name of an existing entity."""
    return ModelRetry(prepare_for_model(f"{problem} Entities in this project: {', '.join(sorted(entities))}"))
