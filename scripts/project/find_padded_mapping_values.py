"""Reports values that start or end with whitespace in project mapping and reconciliation files.

Usage: python scripts/project/find_padded_mapping_values.py [FOLDER]   (default: projects)

Checks, under FOLDER (recursively):
  - shapeshifter.mapping.yml:        the local values (keys) under entities.<entity>.links
  - shapeshifter.reconciliation.yml: local_key_value and source_value of each item in entities.<entity>.<field>.mapping

Does not change any file.
"""

import sys
from pathlib import Path

import yaml

root = Path(sys.argv[1] if len(sys.argv) > 1 else "projects")
count = 0


def check(path: Path, where: str, value) -> None:
    """Prints the value if it is text with whitespace at the start or end."""
    global count
    for v in value if isinstance(value, list) else [value]:
        if isinstance(v, str) and v != v.strip():
            count += 1
            print(f"{path}: {where}: {v!r}")


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


for path in sorted(root.rglob("shapeshifter.mapping.yml")):
    for entity, body in (load(path).get("entities") or {}).items():
        for local_value in (body or {}).get("links") or {}:
            check(path, f"{entity}.links", local_value)

for path in sorted(root.rglob("shapeshifter.reconciliation.yml")):
    for entity, fields in (load(path).get("entities") or {}).items():
        for field, spec in (fields or {}).items():
            for item in (spec or {}).get("mapping") or []:
                for name in ("local_key_value", "source_value"):
                    check(path, f"{entity}.{field}.{name}", item.get(name))

print(f"{count} padded value(s) found")
