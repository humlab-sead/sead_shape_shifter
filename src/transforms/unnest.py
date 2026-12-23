from typing import Any

import pandas as pd
from loguru import logger

from src.model import TableConfig, UnnestConfig


class UnnestSkippedError(ValueError):
    """Raised when no value columns remain to melt after overlap recovery."""


def unnest(entity: str, table: pd.DataFrame, table_cfg: TableConfig) -> pd.DataFrame:

    unnest_config: UnnestConfig | None = table_cfg.unnest

    if unnest_config is None:
        return table

    id_vars: list[str] = unnest_config.id_vars or []
    value_vars: list[str] = unnest_config.value_vars or []
    var_name: str = unnest_config.var_name or "variable"
    value_name: str = unnest_config.value_name or "value"

    if var_name == value_name:
        raise ValueError(f"{entity}[unnesting]: `var_name` and `value_name` must be different.")

    conflicting_id_vars = {name for name in (var_name, value_name) if name in id_vars}
    if conflicting_id_vars:
        raise ValueError(f"{entity}[unnesting]: Output names must not match `id_vars`: {sorted(conflicting_id_vars)}.")

    if value_name and value_name in table.columns:
        logger.debug(f"{entity}[unnesting]: is melted already, skipping unnesting")
        return table

    if not var_name or not value_name:
        raise ValueError(f"{entity}[unnesting]: Invalid configuration: {unnest_config}")

    overlap: set[str] = set(id_vars) & set(value_vars)
    if overlap:
        logger.warning(
            f"{entity}[unnesting]: Columns listed in both `id_vars` and `value_vars`: {sorted(overlap)}. "
            "Keeping them as identifiers and excluding them from the melted values."
        )
        value_vars = [column for column in value_vars if column not in overlap]
        if not value_vars:
            raise UnnestSkippedError(
                f"{entity}[unnesting]: Unnest skipped because all `value_vars` columns overlap with `id_vars`: {sorted(overlap)}"
            )

    opts: dict[str, Any] = {
        "var_name": var_name,
        "value_name": value_name,
    }

    if id_vars:
        if not all(col in table.columns for col in id_vars):
            missing: list[str] = [col for col in id_vars if col not in table.columns]
            raise ValueError(f"{entity}[unnesting]: Cannot unnest entity, missing `id_vars` columns: {missing}")
        opts["id_vars"] = id_vars

    if value_vars:
        missing_value_vars: list[str] = [col for col in value_vars if col not in table.columns]
        if len(missing_value_vars) > 0:
            # By the time unnest runs, all extra_columns should be evaluated
            # Missing columns at this point indicate a configuration error
            raise ValueError(
                f"{entity}[unnesting]: Cannot unnest entity, missing `value_vars` columns: {missing_value_vars}. "
                f"Available columns: {sorted(table.columns.tolist())}. "
                f"Check that value_vars columns are defined in 'columns', 'keys', 'extra_columns', or added by foreign keys."
            )
        opts["value_vars"] = value_vars

    table_unnested: pd.DataFrame = pd.melt(table, **opts)

    return table_unnested
