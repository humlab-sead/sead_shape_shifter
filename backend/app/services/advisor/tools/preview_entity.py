"""The Advisor tool that shows the first rows of an entity."""

from bisect import bisect_right
from datetime import date
from typing import Any

import pandas as pd
from loguru import logger
from pydantic_ai import RunContext

from backend.app.models.shapeshift import PreviewResult
from backend.app.services.advisor.outbound import MAX_MODEL_TEXT_LENGTH, prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, ask_for_entity, load_project
from backend.app.services.shapeshift_service import get_shapeshift_service
from backend.app.utils.safe_logging import describe_exception

MAX_PREVIEW_ROWS = 20
MAX_VALUE_LENGTH = 200


@Tools.register()
async def preview_entity(ctx: RunContext[AdvisorDeps], entity_name: str) -> str:
    """Show the columns and the first rows that one entity produces, after all transformations.

    total_rows is the number of rows that the entity has, and rows_shown is how many of them are listed. They are
    the first 20, or fewer when the rows are long, so do not draw conclusions about the other rows. An empty value is
    missing. A value that ends in … was cut at 200 characters. The data can be up to five minutes old. A preview does
    not check anything: use run_checks to find errors. When ran is false, the entity could not be processed and reason
    says why.

    Args:
        entity_name: Name of the entity, exactly as written in the project.
    """
    project = load_project(ctx)
    if entity_name not in project.entities:
        raise ask_for_entity(f"There is no entity named '{entity_name}'.", project.entities)

    ctx.deps.report(f"Previewing `{entity_name}`")
    outcome: dict[str, Any] = {"entity": entity_name}
    try:
        preview = await get_shapeshift_service().preview_entity(ctx.deps.project_name, entity_name, limit=MAX_PREVIEW_ROWS)
    except Exception as error:  # pylint: disable=broad-exception-caught
        # Loaders raise many types of error. Each one means that the entity cannot be shown, which is an answer in itself.
        logger.warning("The Advisor could not preview an entity: {}", type(error).__name__)
        outcome |= {"ran": False, "reason": describe_exception(error)}
        label = f"Could not preview `{entity_name}`"
    else:
        outcome = _keep_rows_that_fit({**outcome, "ran": True, **_describe_preview(preview)})
        label = f"Previewed `{entity_name}`: {outcome['rows_shown']} of {outcome['total_rows']:,} rows"

    text = prepare_for_model(outcome)
    ctx.deps.add_source(AdvisorSource(kind="preview", label=label))
    return text


def count_rows(preview: PreviewResult) -> int:
    """Return how many rows the entity has, which can be more than the preview shows."""
    return preview.total_rows_in_preview if preview.estimated_total_rows is None else preview.estimated_total_rows


def _describe_preview(preview: PreviewResult) -> dict[str, Any]:
    """Return the row counts, columns and rows of a preview.

    Leaves out whether a column is nullable, because the service only looks at the rows that it returns. Each row is
    a mapping, so that `prepare_for_model` finds credential columns by name.
    """
    return {
        "total_rows": count_rows(preview),
        "rows_shown": len(preview.rows),
        "columns": [{"name": column.name, "type": column.data_type, "is_key": column.is_key} for column in preview.columns],
        "rows": [{column: _describe_value(value) for column, value in row.items()} for row in preview.rows],
    }


def _keep_rows_that_fit(outcome: dict[str, Any]) -> dict[str, Any]:
    """Return a preview with as many of its first rows as fit in the text for the model, and with their number.

    `prepare_for_model` would otherwise cut the text within a row, and `rows_shown` would count rows that the model
    does not get.
    """
    rows = outcome["rows"]

    def keep(count: int) -> dict[str, Any]:
        return {**outcome, "rows_shown": count, "rows": rows[:count]}

    def measure(count: int) -> int:
        # A text that is cut is still longer than the limit, because a note is added to it.
        return len(prepare_for_model(keep(count)))

    if measure(len(rows)) <= MAX_MODEL_TEXT_LENGTH:
        return outcome
    # Each row makes the text longer, so a binary search finds the largest number of rows that fit.
    return keep(bisect_right(range(1, len(rows)), MAX_MODEL_TEXT_LENGTH, key=measure))


def _describe_value(value: Any) -> Any:
    """Return a value for the model: None when it is missing, and at most `MAX_VALUE_LENGTH` characters of a long one."""
    if pd.api.types.is_scalar(value) and pd.isna(value):
        return None
    if isinstance(value, date):
        # As text, because YAML writes a date that occurs again as a reference to the first one.
        return str(value)
    if len(str(value)) <= MAX_VALUE_LENGTH:
        return value
    # Prepared before it is cut, because a credential is not recognized when the text after it is missing.
    text = prepare_for_model(value)
    return text if len(text) <= MAX_VALUE_LENGTH else f"{text[:MAX_VALUE_LENGTH]}…"
