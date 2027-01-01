"""Check docs/CONFIGURATION_GUIDE.md against the code, its links, and the search that the AI Advisor uses.

Changes no files. Prints two kinds of results:

- PROBLEM: a broken link, a repeated heading, an example that is not valid YAML, or a section that the Advisor
  gets only a part of. The script ends with exit status 1.
- REVIEW: something that can be right, but that a person or agent must look at:
  - a setting in the code that the guide does not mention
  - a section that the Advisor search splits at its subheadings
  - a setting that had its own heading in the old version of the guide and has none in the new one
  - a name that the old version has and the new one does not
  - a search that found this guide with the old version and does not find it with the new one

The old version is the one in Git at `--base` (default HEAD). After a commit, give the commit before the change.

Run from the repository root with the project environment:

    .venv/bin/python .agents/skills/update-configuration-guide/scripts/check_configuration_guide.py
    .venv/bin/python .agents/skills/update-configuration-guide/scripts/check_configuration_guide.py --base dev
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import yaml

from backend.app.models import entity as entity_models
from backend.app.services.advisor.tools import search_documentation as advisor
from scripts._shared.paths import REPO_ROOT
from src.loaders.base_loader import DataLoaders
from src.target_model.conformance import CONFORMANCE_VALIDATORS
from src.transforms.dsl import DEFAULT_FUNCTIONS
from src.transforms.filter import Filters
from src.transforms.replace import ReplacementRules

DOCS: Path = REPO_ROOT / "docs"
GUIDE: Path = DOCS / "CONFIGURATION_GUIDE.md"
GUIDE_NAME: str = "configuration guide"

# Folders with old or finished documents. Their links are not kept up to date.
HISTORICAL: tuple[str, ...] = ("docs/archive/", "docs/proposals/", "docs/investigations/")

# Names in the code that the guide leaves out on purpose.
LEFT_OUT: dict[str, str] = {
    "source_type_appropriateness": "a conformance rule that is always off",
    "transform": "the internal name of a replacement rule with only `normalize` or `coerce`",
    "type_names": "only a place to keep a list for `@value`; no code reads it",
}

SETTING_MODELS: tuple[str, ...] = (
    "Entity",
    "ForeignKeyConfig",
    "ForeignKeyConstraints",
    "UnnestConfig",
    "FilterConfig",
    "AppendConfig",
    "BranchConfig",
)

FENCED_BLOCK = re.compile(r"^(\s*)(`{3,})(\w*)[^\n]*\n(.*?)^\s*\2\s*$", re.S | re.M)
LINK = re.compile(r"\]\(([^)#\s]*)#([^)\s]+)\)")
CODE_NAME = re.compile(r"`(@?[a-z][a-z0-9]*(?:[_.][a-z0-9]+)*)`")
ANCHOR = re.compile(r'<a id="([^"]+)"')


def names_in_code() -> dict[str, set[str]]:
    """Return the setting names that the code knows, grouped by where they come from."""
    names: dict[str, set[str]] = {model: set(getattr(entity_models, model).model_fields) for model in SETTING_MODELS}
    names["entity types and drivers"] = set(DataLoaders.items)
    names["loader options"] = {field.name for loader in DataLoaders.items.values() if loader.schema for field in loader.schema.fields}
    names["filters"] = set(Filters.items)
    names["filter settings"] = {field.name for item in Filters.items.values() for field in item.schema.fields}
    names["replacement rules"] = set(ReplacementRules.items)
    names["formula functions"] = set(DEFAULT_FUNCTIONS)
    names["conformance rules"] = set(CONFORMANCE_VALIDATORS.items)
    return names


def mentions(text: str, name: str) -> bool:
    """Return whether a name occurs in a text as a whole word."""
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) is not None


def unmentioned_names(text: str) -> list[str]:
    """Return the names in the code that do not occur in the guide."""
    return [
        f"{name} ({source})"
        for source, names in names_in_code().items()
        for name in sorted(names - set(LEFT_OUT))
        if not mentions(text, name)
    ]


def headings(text: str) -> list[str]:
    """Return the headings of a document, without the lines in code blocks that look like headings."""
    return [title for _, _, title in advisor._find_headings(text.splitlines())]  # pylint: disable=protected-access


def names_in_headings(text: str) -> set[str]:
    """Return the setting names that are marked as code in the headings of a document."""
    return {name for title in headings(text) for name in CODE_NAME.findall(title)}


def slug(heading: str) -> str:
    """Return the link name of a heading. Uses the same rule as `slugifyHeading` in frontend/src/composables/useHelp.ts."""
    text = re.sub(r"[!\"#$%&'()*+,./:;<=>?@\[\\\]^`{|}~]", "", heading.strip().lower())
    return re.sub(r"\s", "-", text).strip("-")


def link_names(text: str) -> set[str]:
    """Return everything in a document that a `#link` can point at."""
    return {slug(title) for title in headings(text)} | set(ANCHOR.findall(text))


def broken_links(guide_text: str) -> list[str]:
    """Return the `#section` links from the guide, and from current documents to the guide, that lead nowhere."""
    listed = subprocess.run(["git", "ls-files", "README.md", "docs/*.md"], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    broken: list[str] = []
    for name in listed.stdout.splitlines():
        document = REPO_ROOT / name
        if name.startswith(HISTORICAL) or not document.exists():
            continue
        text = guide_text if document == GUIDE else document.read_text(encoding="utf-8")
        for file, target in LINK.findall(FENCED_BLOCK.sub("", text)):
            linked = (document.parent / file).resolve() if file else document
            if linked.suffix != ".md" or GUIDE not in (document, linked) or "://" in file:
                continue
            if not linked.exists():
                broken.append(f"{name}: {file} does not exist")
            elif target not in link_names(guide_text if linked == GUIDE else linked.read_text(encoding="utf-8")):
                broken.append(f"{name}: {file}#{target}")
    return list(dict.fromkeys(broken))


def invalid_examples(text: str) -> list[str]:
    """Return the YAML examples that cannot be read. Does not run them."""
    invalid: list[str] = []
    for block in FENCED_BLOCK.finditer(text):
        indent, _, language, content = block.groups()
        if language not in ("yaml", "yml"):
            continue
        try:
            yaml.safe_load("\n".join(line.removeprefix(indent) for line in content.splitlines()))
        except yaml.YAMLError as error:
            invalid.append(f"line {text[: block.start()].count(chr(10)) + 1}: {str(error).splitlines()[0]}")
    return invalid


def found_sections(guide_text: str, queries: Iterable[str]) -> dict[str, list[str]]:
    """Return the sections of this guide that the Advisor search finds for each query, with the given text as the guide."""
    original = advisor.DOCS_DIR
    with tempfile.TemporaryDirectory() as folder:
        for file in [*advisor.GUIDES.values(), advisor.RULES_FILE]:
            (Path(folder) / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(DOCS / file, Path(folder) / file)
        (Path(folder) / GUIDE.name).write_text(guide_text, encoding="utf-8")
        advisor.DOCS_DIR = Path(folder)
        try:
            return {query: [s.path for s in advisor.find_sections(query) if s.document == GUIDE_NAME] for query in queries}
        finally:
            advisor.DOCS_DIR = original


def lost_searches(old: str, new: str) -> list[str]:
    """Return the searches that found this guide with the old text only.

    Searches for each heading of the old text, and for each setting name in those headings.
    """
    titles = [title for title in headings(old)[1:] if re.search(r"\w", title)]
    queries = dict.fromkeys(titles + sorted(names_in_headings(old)))
    before, after = found_sections(old, queries), found_sections(new, queries)
    return [f"{query}  (was: {before[query][0]})" for query in queries if before[query] and not after[query]]


def report(title: str, items: list[str]) -> int:
    """Print one result with its details, and return how many there are."""
    print(f"\n{title}: {len(items) or 'none'}")
    for item in items:
        print(f"  - {item}")
    return len(items)


def main() -> int:
    """Run all checks. Return 1 if there is a problem, otherwise 0."""
    parser = argparse.ArgumentParser(description="Check docs/CONFIGURATION_GUIDE.md. Changes no files.")
    parser.add_argument("--base", default="HEAD", help="Git revision with the old version of the guide (default: HEAD)")
    base: str = parser.parse_args().base

    new = GUIDE.read_text(encoding="utf-8")
    shown = subprocess.run(["git", "show", f"{base}:docs/{GUIDE.name}"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if shown.returncode:
        parser.error(f"cannot read the guide at {base}: {shown.stderr.strip()}")
    old = shown.stdout

    sections = advisor.split_guide(GUIDE_NAME, new)
    whole, cut = advisor.MAX_WHOLE_SECTION_LENGTH, advisor.MAX_SECTION_LENGTH
    chapters = re.split(r"^## ", FENCED_BLOCK.sub(lambda m: re.sub(r"(?m)^#", " ", m[0]), new), flags=re.M)[1:]

    problems = report("PROBLEM  Broken #section links", broken_links(new))
    problems += report("PROBLEM  Repeated headings", [name for name, count in Counter(map(slug, headings(new))).items() if count > 1])
    problems += report("PROBLEM  Examples that are not valid YAML", invalid_examples(new))
    problems += report(
        f"PROBLEM  Sections over {cut:,} characters, which the Advisor gets only a part of",
        [f"{section.path}: {len(section.text):,}" for section in sections if len(section.text) > cut],
    )
    report("REVIEW   Names in the code that the guide does not mention", unmentioned_names(new))
    report(
        f"REVIEW   Chapters over {whole:,} characters, which the Advisor gets one subsection at a time",
        [f"{chapter.splitlines()[0]}: {len(chapter):,}" for chapter in chapters if len(chapter) > whole],
    )
    report(f"REVIEW   Settings with a heading at {base} and without one now", sorted(names_in_headings(old) - names_in_headings(new)))
    gone = [name for name in sorted(set(CODE_NAME.findall(old))) if not mentions(new, name)]
    report(f"REVIEW   Names in the guide at {base} that are gone", gone)
    report(f"REVIEW   Searches that found the guide at {base} and no longer do", lost_searches(old, new))

    print(f"\n{problems} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
