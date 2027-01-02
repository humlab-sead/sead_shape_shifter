"""The Advisor tool that searches the user documentation and the configuration rules."""

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic_ai import ModelRetry, RunContext

from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools

DOCS_DIR = Path(__file__).resolve().parents[5] / "docs"

# The only documents that the Advisor reads. The model cannot name a file.
GUIDES = {
    "user guide": "USER_GUIDE.md",
    "configuration guide": "CONFIGURATION_GUIDE.md",
    "target model guide": "TARGET_MODEL_GUIDE.md",
    "glossary": "GLOSSARY.md",
}
RULES = "configuration rules"
RULES_FILE = "rules/semantic_rules.yml"

MAX_RESULTS = 3
"""How many guide sections, and how many rules, one search returns."""

MAX_WHOLE_SECTION_LENGTH = 6_000
"""A longer section is split at its subheadings."""

MAX_SECTION_LENGTH = 8_000
"""A section without subheadings can be longer than this. The model gets only the first part of it."""

_HEADING = re.compile(r"(#{1,6})\s+(.+?)\s*$")
_FENCE = re.compile(r"\s*(`{3,}|~{3,})(.*)$")
_WORD = re.compile(r"[^\W_]\w*")

# Left out of a query, because they occur in most sections and hide the words that matter.
_COMMON_WORDS = frozenset("""
    a about after all am an and any are as at be been but by can could did do does for from get give had has have how i if in
    into is it its just make may me mean means my need no not of on one or our please shall should so some such tell than that
    the their them then there these they this those to up us use used using want was we were what when where which who whose
    why will with without work would you your
    """.split())


@dataclass(frozen=True)
class Section:
    """A part of a document that the search can return."""

    document: str
    path: str
    """The headings that lead to the section, or the title of a rule."""
    text: str


@Tools.register()
async def search_documentation(ctx: RunContext[AdvisorDeps], query: str) -> str:
    """Search the Shape Shifter user guide, configuration guide, target model guide, glossary and configuration rules.

    Use it for questions about how to use the application, what a setting does, and what a term means. Returns the
    best three sections of the guides and the best three rules, which can be about something else than the question.
    The severity of a rule says whether breaking it is an error or only a warning.
    The documentation describes the application in general. It says nothing about this project.

    Args:
        query: A few English search words, such as "export result" or "allow_null_keys". Use the words that a guide would
            use, and the exact name of a setting. Do not write a whole question.
    """
    ctx.deps.report("Searching the documentation")
    sections = find_sections(query)
    if not sections:
        return prepare_for_model(f"Nothing in the documentation matches '{query}'. Try other words, such as the name of a setting or tab.")

    text = prepare_for_model("\n\n".join(_describe_section(section) for section in sections))
    for section in sections:
        label = f"Read the {RULES}" if section.document == RULES else f"Read the {section.document}: {section.path}"
        ctx.deps.add_source(AdvisorSource(kind="document", label=label))
    return text


def find_sections(query: str) -> list[Section]:
    """Return the best guide sections and then the best rules for a few search words.

    Reads the documents for each search. The guides and the rules are searched separately, because the short rules
    would otherwise come before the guide sections.

    Raises:
        ModelRetry: If the query has no word, so that the model can write another one.
    """
    words = _WORD.findall(query.lower())
    if not words:
        raise ModelRetry("The query has no search words. Give a few English words, such as 'export result'.")
    words = [word for word in words if word not in _COMMON_WORDS] or words

    guides = [section for name, file in GUIDES.items() for section in split_guide(name, (DOCS_DIR / file).read_text(encoding="utf-8"))]
    return _find_best(guides, words) + _find_best(_read_rules(), words)


def split_guide(document: str, text: str) -> list[Section]:
    """Split a guide at its headings.

    A heading of level 2 or lower is kept together with everything below it, up to `MAX_WHOLE_SECTION_LENGTH`
    characters. Otherwise, its own text and each of its subheadings become sections. Sections without text are left out.
    """
    lines = text.splitlines()
    headings = _find_headings(lines)
    sections: list[Section] = []
    parents: list[tuple[int, str]] = []
    covered_until = 0

    for position, (line, level, title) in enumerate(headings):
        if line < covered_until:
            continue
        parents = [parent for parent in parents if parent[0] < level]
        path = " > ".join([name for _, name in parents] + [title])
        # The first heading is the title of the guide, which would only repeat the name of the document.
        if position > 0:
            parents.append((level, title))

        following = headings[position + 1 :]
        whole_end = next((start for start, other_level, _ in following if other_level <= level), len(lines))
        content = _join_lines(lines[line + 1 : whole_end])
        if level == 1 or len(content) > MAX_WHOLE_SECTION_LENGTH:
            content = _join_lines(lines[line + 1 : following[0][0] if following else len(lines)])
        else:
            covered_until = whole_end
        if content:
            sections.append(Section(document, path, content))
    return sections


def _find_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """Return the line number, level and title of each heading. Lines in code blocks are not headings.

    A code block ends at a fence of the same kind that is at least as long as the first one and has no text after it.
    """
    headings: list[tuple[int, int, str]] = []
    open_fence = ""
    for number, line in enumerate(lines):
        if fence := _FENCE.match(line):
            marks, info = fence.groups()
            if not open_fence:
                open_fence = marks
            elif marks.startswith(open_fence) and not info.strip():
                open_fence = ""
        elif not open_fence and (heading := _HEADING.match(line)):
            headings.append((number, len(heading[1]), heading[2]))
    return headings


def _join_lines(lines: list[str]) -> str:
    """Return the text of a section without the horizontal line that separates it from the next one."""
    return "\n".join(lines).strip("\n").rstrip().removesuffix("---").rstrip()


def _read_rules() -> list[Section]:
    """Return each configuration rule as one section."""
    rules = yaml.safe_load((DOCS_DIR / RULES_FILE).read_text(encoding="utf-8"))["rules"]
    return [Section(RULES, rule["title"], _describe_rule(rule)) for rule in rules]


def _describe_rule(rule: dict[str, Any]) -> str:
    """Return the severity, message and fix of a rule, and the explanation and repair steps of a rule that has guidance."""
    parts = [f"Severity: {rule['severity']}", rule["message"], f"Fix: {rule['fix']}"]
    if guidance := rule.get("agent_guidance"):
        steps = "\n".join(f"- {step}" for step in guidance["repair_strategy"])
        parts += [f"Explanation: {guidance['explanation'].strip()}", f"Repair steps:\n{steps}"]
    return "\n\n".join(parts)


def _find_best(sections: list[Section], words: list[str]) -> list[Section]:
    """Return the sections that match any of the words best. A word in the headings counts three times as much.

    Each word is quoted, so that it is not read as part of the FTS5 query language. FTS5 treats a name with
    underscores, such as `allow_null_keys`, as a phrase.
    """
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("CREATE VIRTUAL TABLE sections USING fts5(path, text, tokenize='porter unicode61')")
        connection.executemany(
            "INSERT INTO sections (rowid, path, text) VALUES (?, ?, ?)",
            [(position, section.path, section.text) for position, section in enumerate(sections)],
        )
        rows = connection.execute(
            "SELECT rowid FROM sections WHERE sections MATCH ? ORDER BY bm25(sections, 3.0, 1.0) LIMIT ?",
            (" OR ".join(f'"{word}"' for word in words), MAX_RESULTS),
        ).fetchall()
    return [sections[position] for (position,) in rows]


def _describe_section(section: Section) -> str:
    """Return a section as Markdown, with its document and headings as the title."""
    text = section.text
    if len(text) > MAX_SECTION_LENGTH:
        text = (
            f"{text[:MAX_SECTION_LENGTH]}\n"
            f"[Cut: only the first {MAX_SECTION_LENGTH:,} of {len(text):,} characters of this section are shown.]"
        )
    return f"# {section.document.capitalize()}: {section.path}\n\n{text}"
