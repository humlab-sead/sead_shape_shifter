#!/usr/bin/env python3
"""Find projects whose data provider would disappear from the provider registry.

``sync-to-deploy`` runs this check before it replaces the registry on a host. It
compares provider and schema codes, not file names, so renaming a file is allowed
while removing a provider, or one of its schemas, is reported if a project uses it.

Reads files only. Exit status: 0 when no project is affected, 3 when a project
uses something that would be removed or a needed file cannot be read.
"""

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

EXIT_IN_USE = 3

Pair = tuple[str, str]


class UnreadableFile(Exception):
    """Report a YAML file that cannot be checked."""


def load_mapping(path: Path) -> dict[str, Any]:
    """Return the YAML mapping in a file, or raise UnreadableFile."""
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise UnreadableFile(f"{path.name}: {str(exc).splitlines()[0]}") from exc
    if not isinstance(data, dict):
        raise UnreadableFile(f"{path.name}: not a YAML mapping")
    return data


def text(value: Any) -> str:
    """Return a trimmed string, or an empty string for a missing value."""
    return "" if value is None else str(value).strip()


def registry_pairs(directory: Path) -> set[Pair]:
    """Return every (provider code, schema code) pair in a registry directory."""
    pairs: set[Pair] = set()
    for path in sorted(directory.glob("*.yml")):
        record = load_mapping(path)
        schemas = record.get("schemas")
        for schema in schemas if isinstance(schemas, list) else []:
            if isinstance(schema, dict):
                pairs.add((text(record.get("code")), text(schema.get("provider_schema"))))
    return pairs


def find_problems(current: Path, new: Path, projects: Path) -> list[str]:
    """Return one line for each project that blocks replacing ``current`` with ``new``.

    Projects are read only when the new registry lacks something the current one has.
    A project that names no provider, or one the current registry does not have
    either, is not affected by the sync and is not reported.
    """
    try:
        current_pairs, new_pairs = registry_pairs(current), registry_pairs(new)
    except UnreadableFile as exc:
        return [f"provider file cannot be read: {exc}"]

    removed_pairs = current_pairs - new_pairs
    removed_codes = {code for code, _ in current_pairs} - {code for code, _ in new_pairs}
    if not removed_pairs:
        return []

    problems: list[str] = []
    for path in sorted(projects.rglob("shapeshifter.yml")):
        name = path.parent.relative_to(projects).as_posix()
        try:
            metadata = load_mapping(path).get("metadata")
        except UnreadableFile as exc:
            problems.append(f"project {name} cannot be read: {exc}")
            continue
        if not isinstance(metadata, dict):
            continue
        code, schema = text(metadata.get("data_provider_code")), text(metadata.get("provider_schema"))
        if (code, schema) in removed_pairs or code in removed_codes:
            problems.append(f"project {name} uses {code} / {schema or '(no schema)'}")
    return problems


def main() -> int:
    """Print the projects that block the sync and return the exit status."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--current", type=Path, required=True, help="Registry directory in use on the host")
    parser.add_argument("--new", type=Path, required=True, help="Registry directory that will replace it")
    parser.add_argument("--projects", type=Path, required=True, help="Directory searched for shapeshifter.yml files")
    args = parser.parse_args()

    problems = find_problems(args.current, args.new, args.projects)
    for problem in problems:
        print(f"  - {problem}")
    return EXIT_IN_USE if problems else 0


if __name__ == "__main__":
    sys.exit(main())
