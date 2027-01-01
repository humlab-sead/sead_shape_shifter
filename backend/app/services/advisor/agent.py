"""Builds the Pydantic AI agent that answers questions about a project."""

from pathlib import Path

import httpx2
from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

from backend.app.core.config import settings
from backend.app.services.advisor.tools import AdvisorDeps, Tools

# Part of the application, not a setting: the text describes what the tools can do.
INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text(encoding="utf-8")


def build_model(transport: httpx2.AsyncBaseTransport | None = None) -> OpenAIChatModel:
    """Return the configured model. Tests pass a transport that answers without a network.

    Requests go only to the configured URL: redirects are not followed and proxy variables are ignored.

    Raises:
        ValueError: If the model URL or name is not set. The client would otherwise use the public OpenAI service.
    """
    if not settings.advisor_enabled:
        raise ValueError("The Advisor is not configured: set ADVISOR_BASE_URL and ADVISOR_MODEL")

    client = AsyncOpenAI(
        base_url=(settings.ADVISOR_BASE_URL or "").strip(),
        # Always set a key. Without one the client sends OPENAI_API_KEY, which belongs to another service.
        api_key=settings.advisor_api_key or "not-set",
        max_retries=1,
        http_client=httpx2.AsyncClient(transport=transport, follow_redirects=False, trust_env=False),
    )
    return OpenAIChatModel(
        (settings.ADVISOR_MODEL or "").strip(),
        provider=OpenAICompatibleProvider("advisor", openai_client=client),
        settings=OpenAIChatModelSettings(openai_reasoning_effort=settings.ADVISOR_REASONING_EFFORT),
    )


def build_agent(model: Model | None = None) -> Agent[AdvisorDeps, str]:
    """Return the Advisor agent with the registered tools. Uses the configured model unless a test passes another one."""
    return Agent(
        model or build_model(),
        name="advisor",
        deps_type=AdvisorDeps,
        instructions=INSTRUCTIONS,
        tools=list(Tools.items.values()),
    )
