"""Normalize loaded text values."""

import pandas as pd
from loguru import logger


def trim_loaded_string(value: str) -> str:
    """Remove surrounding whitespace from a string value."""
    return value.strip()


def trim_loaded_text(data: pd.DataFrame, *, entity_name: str) -> pd.DataFrame:
    """Trim surrounding whitespace from loaded strings and log changed-value counts."""
    result = data.copy()

    for column_position, column_name in enumerate(result.columns):
        column = result.iloc[:, column_position]
        if isinstance(column.dtype, pd.CategoricalDtype):
            result.isetitem(column_position, column.astype(object))

        changed_count = 0
        for row_position, value in enumerate(result.iloc[:, column_position].array):
            if not isinstance(value, str) or value == "":
                continue

            trimmed = trim_loaded_string(value)
            if trimmed == value:
                continue

            result.iat[row_position, column_position] = pd.NA if trimmed == "" else trimmed
            changed_count += 1

        if changed_count:
            logger.info(f"{entity_name}[trim_strings]: {column_name}: trimmed {changed_count} value(s)")

    return result
