"""Collect TM-3 comparisons and aggregate local snapshot counts without changing projects."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import yaml
from pyarrow import ArrowException
from pyarrow.parquet import ParquetFile

from src.model import TableConfig
from src.reconciliation.curation import editable_columns
from src.target_model.models import TargetModel

ROOT = Path(__file__).resolve().parents[3]
SKIP = {"archived", "backups", "materialized"}
SHAPE_KEYS = ("type", "columns", "extra_columns", "unnest", "foreign_keys", "public_id", "append", "branches")
DIRECTIVES = ("@include:", "@load:", "@value:", "${")


def has_directive(value: Any) -> bool:
    if isinstance(value, str):
        return any(token in value for token in DIRECTIVES)
    if isinstance(value, list):
        return any(has_directive(item) for item in value)
    if isinstance(value, dict):
        return any(has_directive(item) for item in value.values())
    return False


def model_reference(metadata: Any) -> str:
    if not isinstance(metadata, dict):
        return "metadata-unresolved"
    value = metadata.get("target_model")
    if value is None:
        return "not-declared"
    if isinstance(value, dict):
        return "inline"
    if isinstance(value, str) and value.rsplit("/", 1)[-1] == "sead_standard_model.yml":
        return "standard-reference-unresolved"
    return "other-reference-unresolved"


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"No rows to write to {path.name}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def collect_differences(model: TargetModel, export: Path) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    with export.open(newline="", encoding="utf-8") as handle:
        schema_rows = list(csv.DictReader(handle))
    schema: dict[tuple[str, str], str] = {}
    for row in schema_rows:
        if row["table_schema"] != "public":
            continue
        key = (row["table_name"], row["column_name"])
        if key in schema and schema[key] != row["is_nullable"]:
            raise ValueError(f"Conflicting nullability in schema export for {key}")
        if row["is_nullable"] not in {"YES", "NO"}:
            raise ValueError(f"Unknown schema nullability for {key}")
        schema[key] = row["is_nullable"]

    differences: list[dict[str, Any]] = []
    unmapped: list[str] = []
    unspecified: list[str] = []
    for entity_name, entity in model.entities.items():
        if not entity.target_table:
            continue
        editable = editable_columns(entity, model)
        for column_name, column in entity.columns.items():
            key = (entity.target_table, column_name)
            if key not in schema:
                unmapped.append(f"{entity_name}.{column_name}")
                continue
            if column.nullable is None:
                unspecified.append(f"{entity_name}.{column_name}")
                continue
            database_nullable = schema[key] == "YES"
            if column.nullable == database_nullable:
                continue
            foreign_keys = [
                fk.entity
                for fk in entity.foreign_keys
                if not fk.via and model.entities.get(fk.entity) is not None and model.entities[fk.entity].public_id == column_name
            ]
            differences.append(
                {
                    "entity": entity_name,
                    "table": entity.target_table,
                    "column": column_name,
                    "model_nullable": column.nullable,
                    "schema_nullable": database_nullable,
                    "model_required": column.required,
                    "generated": column.generated,
                    "direct_fk_targets": ";".join(foreign_keys),
                    "curation_editable": column_name in editable,
                }
            )
    return differences, unmapped, unspecified


def project_paths(root: Path) -> tuple[list[Path], list[str], list[str]]:
    paths: list[Path] = []
    skipped: list[str] = []
    symlinks: list[str] = []
    for current, dirs, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(dirs):
            path = current_path / name
            if name in SKIP:
                skipped.append(str(path.relative_to(root)))
                dirs.remove(name)
            elif path.is_symlink():
                symlinks.append(str(path.relative_to(root)))
                dirs.remove(name)
        paths.extend(current_path / name for name in files if name in {"shapeshifter.yml", "shapeshifter.yaml"})
    return sorted(paths), sorted(skipped), sorted(symlinks)


def snapshot_counts(project_dir: Path, entity: dict[str, Any], columns: list[str]) -> dict[str, tuple[str, Any, Any]]:
    source = entity.get("values")
    if not isinstance(source, str) or not source.startswith("@load:"):
        return {}
    path = (project_dir / source[len("@load:") :].strip()).resolve()
    if not path.is_relative_to(project_dir.resolve()) or path.suffix.lower() != ".parquet":
        return {}
    if not path.is_file():
        return {column: ("file-missing", "", "") for column in columns}
    try:
        parquet = ParquetFile(path)
        names = set(parquet.schema_arrow.names)
        frame = parquet.read(columns=[column for column in columns if column in names]).to_pandas()
        return {
            column: (
                "counted" if column in names else "column-absent",
                parquet.metadata.num_rows,
                int(pd.isna(frame[column]).sum()) if column in names else "",
            )
            for column in columns
        }
    except (OSError, ValueError, ArrowException) as exc:
        return {column: (f"read-error:{type(exc).__name__}", "", "") for column in columns}


def collect_projects(root: Path, differences: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    paths, skipped, symlinks = project_paths(root)
    matrix: list[dict[str, Any]] = []
    for path in paths:
        project = str(path.relative_to(root))
        try:
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            raw = yaml.safe_load(data)
            status = "parsed" if isinstance(raw, dict) and isinstance(raw.get("entities"), dict) else "entities-unresolved"
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raw, digest, status = {}, "", f"read-error:{type(exc).__name__}"
        entities = raw.get("entities", {}) if isinstance(raw, dict) else {}
        reference = model_reference(raw.get("metadata")) if isinstance(raw, dict) else "metadata-unresolved"
        entities = entities if isinstance(entities, dict) else {}
        snapshot_cache: dict[str, dict[str, tuple[str, Any, Any]]] = {}
        for difference in differences:
            name, column = difference["entity"], difference["column"]
            entity = entities.get(name)
            column_status = "entity-not-declared-raw" if status == "parsed" else "project-unresolved"
            direct = "no"
            if name in entities and not isinstance(entity, dict):
                column_status = "entity-config-unresolved"
            elif isinstance(entity, dict):
                shape_unresolved = has_directive({key: entity.get(key) for key in SHAPE_KEYS})
                try:
                    table = TableConfig(entities_cfg=entities, entity_name=name)
                    if column in table.get_target_facing_columns():
                        column_status = "target-facing-static"
                        if shape_unresolved:
                            column_status += "-shape-unresolved"
                    else:
                        column_status = "not-identified-shape-unresolved" if shape_unresolved else "not-identified-static"
                except (AssertionError, AttributeError, KeyError, TypeError, ValueError) as exc:
                    column_status = f"shape-error:{type(exc).__name__}"
                sources = entity.get("foreign_key_value_sources")
                if isinstance(sources, dict):
                    targets = difference["direct_fk_targets"].split(";") if difference["direct_fk_targets"] else []
                    if any(sources.get(target) == "public_id" for target in targets):
                        direct = "yes"
                    elif has_directive(sources):
                        direct = "unresolved"
                if name not in snapshot_cache:
                    selected = [item["column"] for item in differences if item["entity"] == name]
                    snapshot_cache[name] = snapshot_counts(path.parent, entity, selected)
            snapshot = snapshot_cache.get(name, {}).get(column, ("not-checked", "", ""))
            matrix.append(
                {
                    "project": project,
                    "project_sha256": digest,
                    "project_status": status,
                    "model_reference": reference,
                    **difference,
                    "project_column_status": column_status,
                    "direct_id_source": direct,
                    "snapshot_status": snapshot[0],
                    "snapshot_rows": snapshot[1],
                    "snapshot_nulls": snapshot[2],
                }
            )
    return matrix, skipped, symlinks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projects", type=Path, default=ROOT / "sead-tools/shape-shifter.sead.se/container-data/projects")
    parser.add_argument("--model-path", type=Path, default=ROOT / "resources/target_models/sead_standard_model.yml")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.resolve().is_relative_to(args.projects.resolve()):
        raise ValueError("Output directory must not be inside the projects directory")
    model = TargetModel.model_validate(yaml.safe_load(args.model_path.read_text(encoding="utf-8")))
    differences, unmapped, unspecified = collect_differences(model, ROOT / "docs/sead/columns.csv")
    matrix, skipped, symlinks = collect_projects(args.projects, differences)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_rows(args.output_dir / "column-differences.csv", differences)
    write_rows(args.output_dir / "project-impact.csv", matrix)
    summary = {
        "model_version": model.model.version,
        "differences": len(differences),
        "model_stricter": sum(not row["model_nullable"] and row["schema_nullable"] for row in differences),
        "model_looser": sum(row["model_nullable"] and not row["schema_nullable"] for row in differences),
        "required_true": sum(row["model_required"] for row in differences),
        "unmapped_model_columns": unmapped,
        "unspecified_nullability": unspecified,
        "projects": len({row["project"] for row in matrix}),
        "matrix_rows": len(matrix),
        "snapshot_columns_counted": sum(row["snapshot_status"] == "counted" for row in matrix),
        "snapshot_columns_with_nulls": sum(row["snapshot_status"] == "counted" and row["snapshot_nulls"] > 0 for row in matrix),
        "skipped_directories": skipped,
        "nested_symlink_directories": symlinks,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
