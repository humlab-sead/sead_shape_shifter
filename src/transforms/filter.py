from typing import Any, ClassVar

import pandas as pd
from loguru import logger

from src.model import TableConfig
from src.table_store import TableStore
from src.transforms.filter_metadata import FilterFieldMetadata, FilterSchema
from src.utility import Registry


class FilterRegistry(Registry):

    items: dict[str, Any] = {}


Filters = FilterRegistry()  # pylint: disable=invalid-name

VALID_FILTER_STAGES: tuple[str, ...] = ("extract", "after_link", "after_unnest")


def normalize_filter_stage(filter_cfg: dict[str, Any]) -> str:
    """Resolve a filter stage, defaulting to the legacy extract timing."""
    stage = filter_cfg.get("stage") or "extract"

    if stage not in VALID_FILTER_STAGES:
        raise ValueError(f"Invalid filter stage: {stage!r}. Expected one of {VALID_FILTER_STAGES}")

    return stage


def apply_filters(
    name: str,
    df: pd.DataFrame,
    cfg: TableConfig,
    data_store: TableStore,
    stage: str = "extract",
) -> pd.DataFrame:
    """Apply filters defined in the entity config for a specific execution stage."""
    if stage not in VALID_FILTER_STAGES:
        raise ValueError(f"Invalid filter stage: {stage!r}. Expected one of {VALID_FILTER_STAGES}")

    for f in cfg.filters:
        if normalize_filter_stage(f) != stage:
            continue

        ftype = f.get("type")
        if not ftype:
            logger.warning(f"Filter for entity {name!r} missing 'type' field")
            continue

        filter_cls = Filters.get(ftype)
        if filter_cls is None:
            raise ValueError(f"Unknown filter type for entity {name!r}: {ftype!r}")
        try:
            df = filter_cls().apply(df, f, data_store)
        except Exception as e:  # pylint: disable=broad-except
            cause = e.__cause__ or e
            logger.error(
                f"Could not apply {ftype!r} filter for entity {name!r} at stage {stage!r}; "
                f"continuing without this filter ({type(cause).__name__}: {cause})"
            )

    return df


@Filters.register(key="exists_in")
class ExistsInFilter:
    """Filter to keep rows where a column's value exists in another entity's column."""

    key: str = "exists_in"

    schema: ClassVar[FilterSchema] = FilterSchema(
        key="exists_in",
        display_name="Exists In",
        description="Keep rows where column value exists in another entity",
        fields=[
            FilterFieldMetadata(
                name="other_entity",
                type="entity",
                required=True,
                description="Entity to check against",
                placeholder="Select entity",
                options_source="entities",
            ),
            FilterFieldMetadata(
                name="column",
                type="column",
                required=True,
                description="Column in current entity",
                placeholder="column_name",
            ),
            FilterFieldMetadata(
                name="other_column",
                type="column",
                required=False,
                description="Column in other entity (defaults to same column name)",
                placeholder="column_name",
            ),
            FilterFieldMetadata(
                name="drop_duplicates",
                type="string",
                required=False,
                description="Columns to use for deduplication (comma-separated)",
                placeholder="column1,column2",
            ),
        ],
    )

    def apply(self, df: pd.DataFrame, filter_cfg: dict[str, Any], data_store: TableStore) -> pd.DataFrame:

        if any(k not in filter_cfg for k in ("column", "other_entity")):
            raise ValueError("Filter 'exists_in' requires 'column' and 'other_entity' parameters")

        column: str = filter_cfg["column"]
        other_entity: str = filter_cfg["other_entity"]
        other_column: str = filter_cfg.get("other_column", column)

        if other_entity not in data_store:
            raise ValueError(f"Filter 'exists_in' references unknown entity: {other_entity!r}")

        other_df: pd.DataFrame = data_store[other_entity]

        values: set[Any] = set(other_df[other_column].unique())
        filtered_df = df[df[column].isin(values)]

        # Optionally drop duplicates
        drop_duplicates_cols = filter_cfg.get("drop_duplicates")
        if isinstance(drop_duplicates_cols, str):
            # The filter form sends several columns as one comma-separated text.
            drop_duplicates_cols = [name.strip() for name in drop_duplicates_cols.split(",") if name.strip()]
        if drop_duplicates_cols:
            filtered_df: pd.DataFrame = filtered_df.drop_duplicates(subset=drop_duplicates_cols)

        return filtered_df


@Filters.register(key="query")
class QueryFilter:
    """Filter to keep rows using Pandas query method.
    See https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.query.html
    """

    key: str = "query"

    schema: ClassVar[FilterSchema] = FilterSchema(
        key="query",
        display_name="Pandas Query",
        description="Filter rows using Pandas query syntax",
        fields=[
            FilterFieldMetadata(
                name="query",
                type="string",
                required=True,
                description="Pandas query expression",
                placeholder="column_name > 100",
            ),
        ],
    )

    def apply(
        self,
        df: pd.DataFrame,
        filter_cfg: dict[str, Any],
        data_store: TableStore,  # pylint: disable=unused-argument
    ) -> pd.DataFrame:

        if not filter_cfg.get("query"):
            logger.warning("no query defined, ignoring filter")
            return df

        query: str = filter_cfg["query"]

        try:
            filtered_df: pd.DataFrame = df.query(query)
        except Exception as e:
            raise ValueError(f"Invalid query in filter: {query!r}") from e

        return filtered_df
