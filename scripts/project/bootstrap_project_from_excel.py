#!/usr/bin/env python3
"""Create a Shape Shifter project from a curated workbook with one sheet per table.

A blocked run prints one `CODE: message` line per blocking error to standard output and writes no files.
Warnings and everything else go to standard error. See `scripts/README.md` for the rules.

Example:
    uv run python scripts/project/bootstrap_project_from_excel.py workbook.xlsx data/projects/example \
        --name example --data-provider-code CODE --provider-schema SCHEMA --options options.yml
"""

from __future__ import annotations

from pathlib import Path

import click
import yaml

from scripts._shared.paths import REPO_ROOT
from src.excel_bootstrap import (
    CheckResult,
    ProjectEntity,
    ProjectSettings,
    build_project,
    check_workbook,
    output_path_problem,
    write_project,
)
from src.target_model.models import TargetModel

TARGET_MODEL_PATH: Path = REPO_ROOT / "resources" / "target_models" / "sead_standard_model.yml"


def _plain_value(_: click.Context, __: click.Parameter, value: str) -> str:
    """Refuses a blank value, and text that loading the project would read as a directive."""
    if not value.strip():
        raise click.BadParameter("must not be blank.")
    if "${" in value or "@value:" in value or value.startswith(("@include", "@load")):
        raise click.BadParameter("must not contain a directive such as '${...}', '@value:', '@include' or '@load'.")
    return value


def _counted(number: int, word: str, plural: str | None = None) -> str:
    return f"{number} {word if number == 1 else plural or word + 's'}"


@click.command()
@click.argument("workbook", type=click.Path(path_type=Path))
@click.argument("output_directory", type=click.Path(path_type=Path))
@click.option("--name", required=True, callback=_plain_value, help="Name of the new project.")
@click.option("--data-provider-code", required=True, callback=_plain_value, help="Written to metadata.data_provider_code.")
@click.option("--provider-schema", required=True, callback=_plain_value, help="Written to metadata.provider_schema.")
@click.option(
    "--options",
    "options_path",
    type=click.Path(path_type=Path),
    help="YAML file that maps sheet names and lists columns to ignore.",
)
def main(
    workbook: Path, output_directory: Path, name: str, data_provider_code: str, provider_schema: str, options_path: Path | None
) -> None:
    """Create a project in OUTPUT_DIRECTORY from the sheets of WORKBOOK.

    OUTPUT_DIRECTORY must be new or empty.
    """
    problem: str | None = output_path_problem(output_directory)
    if problem:
        raise click.ClickException(problem)

    target_model: TargetModel = TargetModel.model_validate(yaml.safe_load(TARGET_MODEL_PATH.read_text(encoding="utf-8")))
    result: CheckResult = check_workbook(workbook, target_model, options_path)
    warnings: str = _counted(len(result.warnings), "warning")

    if result.is_blocked:
        for error in result.errors:
            click.echo(f"{error.code}: {' '.join(error.message.splitlines())}")
        click.echo(f"No project was created: {_counted(len(result.errors), 'error')} and {warnings}.", err=True)
        raise click.exceptions.Exit(1)

    entities: list[ProjectEntity] = build_project(result.sheets, target_model)
    settings = ProjectSettings(name=name, data_provider_code=data_provider_code, provider_schema=provider_schema)
    try:
        write_project(entities, settings, output_directory)
    except Exception as ex:  # pylint: disable=broad-exception-caught  # file and Parquet errors have many types
        raise click.ClickException(f"Cannot write the project to '{output_directory}': {ex}") from ex

    click.echo(
        f"Created the project in '{output_directory}' with {_counted(len(entities), 'entity', 'entities')} and {warnings}.", err=True
    )


if __name__ == "__main__":
    main()  # pylint: disable=no-value-for-parameter
