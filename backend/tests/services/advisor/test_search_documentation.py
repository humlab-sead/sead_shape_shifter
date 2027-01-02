"""Tests for the Advisor tool that searches the documentation. They read the real guides in docs/."""

from collections.abc import Iterator

import pytest
import yaml
from pydantic_ai import ModelRetry, models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.tools import AdvisorDeps, AdvisorSource, search_documentation
from backend.app.services.advisor.tools.search_documentation import (
    DOCS_DIR,
    GUIDES,
    MAX_SECTION_LENGTH,
    MAX_WHOLE_SECTION_LENGTH,
    RULES,
    RULES_FILE,
    Section,
    find_sections,
    split_guide,
)


@pytest.fixture(autouse=True)
def no_model_requests() -> Iterator[None]:
    """Fail when a test would contact a real model."""
    with models.override_allow_model_requests(False):
        yield


async def search(query: str) -> tuple[ToolReturnPart, AdvisorDeps, list[str]]:
    """Let a scripted model search the documentation, and return what the model got back."""
    received: list[ToolReturnPart] = []
    progress: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        received.extend(part for part in messages[-1].parts if isinstance(part, ToolReturnPart))
        return ModelResponse(parts=[TextPart("done") if received else ToolCallPart("search_documentation", {"query": query})])

    deps = AdvisorDeps(project_name="demo", report=progress.append, sources=[])
    await build_agent(FunctionModel(respond)).run("question", deps=deps)
    return received[0], deps, progress


@pytest.mark.parametrize("file_name", [*GUIDES.values(), RULES_FILE])
def test_document_exists(file_name: str) -> None:
    """A guide that is moved must be changed in the list as well, or the search would fail."""
    assert (DOCS_DIR / file_name).is_file()


def test_the_list_of_documents_is_fixed() -> None:
    """The proposal names the documents that the Advisor may read."""
    assert GUIDES == {
        "user guide": "USER_GUIDE.md",
        "configuration guide": "CONFIGURATION_GUIDE.md",
        "target model guide": "TARGET_MODEL_GUIDE.md",
        "glossary": "GLOSSARY.md",
    }
    assert RULES_FILE == "rules/semantic_rules.yml"


def test_short_section_is_kept_with_its_subheadings() -> None:
    """A section is named by its headings. The title of the guide is not part of the name."""
    guide = "# The Guide\n\nAbout.\n\n## Links\n\nA link.\n\n### Keys\n\nA key.\n\n## Rows\n\nA row.\n"

    assert split_guide("user guide", guide) == [
        Section("user guide", "The Guide", "About."),
        Section("user guide", "Links", "A link.\n\n### Keys\n\nA key."),
        Section("user guide", "Rows", "A row."),
    ]


def test_long_section_is_split_at_its_subheadings() -> None:
    """Each part keeps the path of headings above it."""
    long_text = "x" * MAX_WHOLE_SECTION_LENGTH
    guide = f"# The Guide\n\n## Links\n\nA link.\n\n### Keys\n\n{long_text}\n\n#### Types\n\nA type.\n\n### Order\n\nAn order.\n"

    assert split_guide("user guide", guide) == [
        Section("user guide", "Links", "A link."),
        Section("user guide", "Links > Keys", long_text),
        Section("user guide", "Links > Keys > Types", "A type."),
        Section("user guide", "Links > Order", "An order."),
    ]


def test_chapter_is_always_split() -> None:
    """In the user guide, a heading of level 1 is a whole chapter. A chapter without own text is not a section."""
    guide = "# The Guide\n\n# 1. Start\n\n---\n\n## Export\n\nSelect it.\n\n# 2. More\n\nText.\n"

    assert split_guide("user guide", guide) == [
        Section("user guide", "1. Start > Export", "Select it."),
        Section("user guide", "2. More", "Text."),
    ]


@pytest.mark.parametrize(
    "block",
    [
        pytest.param("```yaml\n# Comment\n```", id="code block"),
        pytest.param("  ```yaml\n# Comment\n  ```", id="in a list"),
        pytest.param("```\n```yaml\n# Comment\n```", id="fence with text does not close"),
        pytest.param("````markdown\n```\n# Comment\n```\n````", id="shorter fence does not close"),
    ],
)
def test_comment_in_a_code_block_is_not_a_heading(block: str) -> None:
    """YAML comments look like headings."""
    guide = f"# The Guide\n\n## Links\n\n{block}\n\n## Rows\n\nA row.\n"

    assert split_guide("user guide", guide) == [Section("user guide", "Links", block), Section("user guide", "Rows", "A row.")]


@pytest.mark.parametrize(
    "query, document, path",
    [
        pytest.param("How do I reconcile an entity?", "user guide", "3. Typical Workflow > Step 4 — Reconcile Values", id="question"),
        pytest.param("export the result", "user guide", "2. Quick Start > Export the Result", id="heading"),
        pytest.param("allow_null_keys", "configuration guide", "Foreign Key Constraints", id="setting"),
        pytest.param("unnest id_vars", "configuration guide", "Unnest", id="two settings"),
        pytest.param(
            "identity_tracking reconciled",
            "target model guide",
            "Target Model File Format > Identity And Reconciliation Fields",
            id="setting and value",
        ),
        pytest.param("filter rows that exist in another entity", "user guide", "5. Working with Entities > Filtering Rows", id="task"),
    ],
)
def test_right_section_is_among_the_first_three(query: str, document: str, path: str) -> None:
    """The guides answer these questions. Three guide sections and three rules are returned at most."""
    sections = find_sections(query)
    guide_sections = [section for section in sections if section.document in GUIDES]

    assert len(guide_sections) <= 3
    assert len(sections) - len(guide_sections) <= 3
    assert (document, path) in [(section.document, section.path) for section in guide_sections]


def test_rules_do_not_replace_guide_sections() -> None:
    """The short rules would otherwise come first."""
    sections = find_sections("xlsx filename")

    assert {section.document for section in sections[:3]} <= set(GUIDES)
    rule = sections[3]
    assert rule.document == "configuration rules"
    assert "options.filename" in rule.text


def find_rules(query: str) -> dict[str, str]:
    """Return the title and text of each configuration rule that a search finds."""
    return {section.path: section.text for section in find_sections(query) if section.document == RULES}


def test_rule_has_its_severity_and_guidance() -> None:
    """The model must know whether a rule is an error, why it exists, and how to repair the configuration."""
    text = find_rules("xlsx entities require a workbook file")["xlsx entities require a workbook file"]

    assert text.startswith("Severity: error\n\nxlsx entities must supply a workbook file.\n\nFix: Add options.filename")
    assert "\n\nExplanation: FileLoader.get_loader_opts uses a data source's options first" in text
    assert "\n\nRepair steps:\n- Check options.filename first.\n- For a file data source, check" in text


def test_rule_without_guidance_has_only_its_severity_message_and_fix() -> None:
    """Most rules have no guidance, which must not leave an empty heading."""
    rules = yaml.safe_load((DOCS_DIR / RULES_FILE).read_text(encoding="utf-8"))["rules"]
    rule = next(rule for rule in rules if rule["severity"] == "warning" and "agent_guidance" not in rule)

    assert find_rules(rule["title"])[rule["title"]] == f"Severity: warning\n\n{rule['message']}\n\nFix: {rule['fix']}"


def test_rule_is_found_by_its_guidance() -> None:
    """Only the explanation of this rule names the setting."""
    assert any("allow_null_keys: true" in text for text in find_rules("allow_null_keys").values())


@pytest.mark.parametrize(
    "query", ['"export" the "result', "export* result*", "export NEAR result", "NEAR(export result)", "path:export -result ^"]
)
def test_search_syntax_is_ordinary_text(query: str) -> None:
    """The query comes from the model, and must not be read as an FTS5 expression."""
    assert "2. Quick Start > Export the Result" in [section.path for section in find_sections(query)]


def test_query_with_only_common_words_uses_them() -> None:
    """Common words are better than nothing."""
    assert find_sections("how to do it")


@pytest.mark.parametrize("query", ["", " ?! ", "_"])
def test_query_without_a_word(query: str) -> None:
    """The model gets a chance to write another query."""
    with pytest.raises(ModelRetry, match="search words"):
        find_sections(query)


@pytest.mark.asyncio
async def test_result_names_each_document_and_lists_it_as_a_source() -> None:
    """Each guide section is a source of its own. All rules together are one source."""
    result, deps, progress = await search("export the result")

    text = str(result.content)
    assert "# User guide: 2. Quick Start > Export the Result\n" in text
    assert "# Configuration rules: " in text
    sections = find_sections("export the result")
    guide_sections = [section for section in sections if section.document in GUIDES]
    assert deps.sources == [
        *(AdvisorSource(kind="document", label=f"Read the {section.document}: {section.path}") for section in guide_sections),
        AdvisorSource(kind="document", label="Read the configuration rules"),
    ]
    assert AdvisorSource(kind="document", label="Read the user guide: 2. Quick Start > Export the Result") in deps.sources
    assert progress == ["Searching the documentation"]


@pytest.mark.asyncio
async def test_search_without_a_match() -> None:
    """The model is told that nothing was found, and no source is added."""
    result, deps, _ = await search("zzyzx quux")

    assert result.outcome == "success"
    assert "Nothing in the documentation matches" in str(result.content)
    assert "other" in str(result.content)
    assert deps.sources == []


@pytest.mark.asyncio
async def test_long_section_is_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """The model is told that it does not see the whole section."""
    section = Section("user guide", "Links", "x" * (MAX_SECTION_LENGTH + 1))
    monkeypatch.setattr(search_documentation, "find_sections", lambda _query: [section])

    result, _, _ = await search("links")

    text = str(result.content)
    assert text.count("x" * MAX_SECTION_LENGTH) == 1
    assert "x" * (MAX_SECTION_LENGTH + 1) not in text
    assert "[Cut: only the first 8,000 of 8,001 characters of this section are shown.]" in text


@pytest.mark.asyncio
async def test_result_is_filtered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The result goes through the function that prepares text for the model."""
    monkeypatch.setattr(search_documentation, "prepare_for_model", lambda _value: "prepared text")

    result, _, _ = await search("export")

    assert result.content == "prepared text"
