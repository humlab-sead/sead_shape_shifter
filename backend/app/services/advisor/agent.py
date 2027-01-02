"""Builds the Pydantic AI agent that answers questions about a project."""

from pathlib import Path
from typing import Any

import httpx2
import yaml
from openai import AsyncOpenAI
from pydantic_ai import Agent, Tool
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

from backend.app.core.config import settings
from backend.app.services.advisor.tools import AdvisorDeps, Tools

INSTRUCTIONS_FILE = Path(__file__).parent / "instructions.md"
RULES_FILE = Path(__file__).parent / "rules.yml"


def read_instructions() -> str:
    """Return the instructions for the model, followed by the title, text and caveats of each reviewed rule."""
    parts = [INSTRUCTIONS_FILE.read_text(encoding="utf-8").strip(), "## Reviewed rules"]
    rules: list[dict[str, Any]] = yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))["rules"]
    for rule in rules:
        title = f"{rule['title']} (provisional)" if rule["status"] == "provisional" else rule["title"]
        caveats = "\n".join(f"- {caveat}" for caveat in rule["caveats"])
        parts.append(f"### {title}\n\n{rule['rule']}\n\n{caveats}")
    return "\n\n".join(parts)


# Part of the application, not a setting: the text describes what the tools can do.
INSTRUCTIONS = read_instructions()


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
        tools=[Tool(function, **getattr(function, "_registry_opts", {})) for function in Tools.items.values()],
    )
