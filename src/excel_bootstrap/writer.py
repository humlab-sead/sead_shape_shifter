"""Writes the project file and one Parquet file per entity into a new project directory."""

import shutil
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from src.excel_bootstrap.models import ProjectEntity, ProjectSettings

PROJECT_FILE: str = "shapeshifter.yml"
DATA_DIRECTORY: str = "materialized"
TARGET_MODEL_REFERENCE: str = "@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml"

# Nullable pandas types, so that blank cells stay empty. Dates are stored as `YYYY-MM-DD` text.
PARQUET_TYPES: dict[str, str] = {"int": "Int64", "string": "string", "bool": "boolean", "float": "Float64", "date": "string"}


def output_path_problem(output_directory: Path) -> str | None:
    """Returns why a project cannot be written to this path, or None when it can.

    The path must not exist, or be an empty directory that is not a symbolic link. Its parent directory must exist.
    """
    if output_directory.is_symlink():
        return f"The output path '{output_directory}' is a symbolic link."
    if output_directory.exists():
        if not output_directory.is_dir():
            return f"The output path '{output_directory}' is a file."
        if any(output_directory.iterdir()):
            return f"The output directory '{output_directory}' is not empty."
    if not output_directory.absolute().parent.is_dir():
        return f"The parent directory of the output path '{output_directory}' does not exist."
    return None


def write_project(entities: list[ProjectEntity], settings: ProjectSettings, output_directory: Path) -> None:
    """Creates the project directory with `shapeshifter.yml` and the Parquet files.

    The files are written to a temporary directory beside the output, which is then renamed. A failure leaves no
    new files. Raises `ValueError` when the output path cannot be used. Never overwrites a file.
    """
    problem: str | None = output_path_problem(output_directory)
    if problem:
        raise ValueError(problem)

    target: Path = output_directory.absolute()
    staging: Path = target.parent / f".{target.name}.{uuid.uuid4().hex}.tmp"
    staging.mkdir()  # Unlike `tempfile.mkdtemp`, this gives the normal permissions of the current user.
    try:
        (staging / DATA_DIRECTORY).mkdir()
        for entity in entities:
            _write_data(entity, staging / DATA_DIRECTORY / f"{entity.name}.parquet")
        _write_project_file(entities, settings, staging / PROJECT_FILE)
        staging.rename(target)  # Fails if files appeared in the output directory in the meantime.
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _write_data(entity: ProjectEntity, path: Path) -> None:
    data: dict[str, Any] = {
        column: pd.array(entity.data[column], dtype=PARQUET_TYPES[entity.column_types[column]]) for column in entity.columns
    }
    pd.DataFrame(data, columns=entity.columns).to_parquet(path, index=False)


def _write_project_file(entities: list[ProjectEntity], settings: ProjectSettings, path: Path) -> None:
    content: dict[str, Any] = {
        "metadata": {
            "type": "shapeshifter-project",
            "name": settings.name,
            "version": "1.0.0",
            "data_provider_code": settings.data_provider_code,
            "provider_schema": settings.provider_schema,
            "target_model": TARGET_MODEL_REFERENCE,
        },
        "entities": {entity.name: _entity_definition(entity) for entity in entities},
    }
    path.write_text(yaml.safe_dump(content, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _entity_definition(entity: ProjectEntity) -> dict[str, Any]:
    definition: dict[str, Any] = {
        "type": "fixed",
        "public_id": entity.public_id,
        "keys": [],
        "columns": list(entity.columns),
        "column_types": dict(entity.column_types),
        "values": f"@load:{DATA_DIRECTORY}/{entity.name}.parquet",
    }
    if entity.foreign_keys:
        definition["foreign_keys"] = entity.foreign_keys
    if entity.foreign_key_value_sources:
        definition["foreign_key_value_sources"] = dict(entity.foreign_key_value_sources)
    return definition
