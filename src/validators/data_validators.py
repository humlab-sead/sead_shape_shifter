"""Pure domain validators for data quality - no infrastructure dependencies.

These validators receive DataFrames and configurations as input and return validation issues.
They contain only business logic and can be used in Core, Backend, or CLI contexts.
"""

import math
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Sequence

import numpy as np
import pandas as pd

from src.business_keys import find_missing_key_values, normalize_missing_key_values
from src.issues import CoreIssue
from src.validation_messages import format_validation_message_with_context

ComparisonStatus = Literal["invalid_input", "remote_empty", "matched", "unmatched"]
"""Outcome of comparing one foreign key's local and remote keys."""

MAX_REPEATED_KEYS_SHOWN: int = 5
"""The highest number of repeated keys that a `NON_UNIQUE_KEYS` message lists."""


@dataclass(frozen=True)
class ForeignKeyComparison:
    """Result of comparing local and remote key values for one foreign key.

    Attributes:
        status: What the comparison found. ``invalid_input`` means the keys or
            columns cannot be compared, ``remote_empty`` means the remote key has
            no values to match against, ``matched`` means every local key has a
            remote match, and ``unmatched`` means at least one local key has no
            remote match.
        unmatched_keys: Distinct unmatched local key tuples, normalized to Python
            scalars. Order is unspecified; callers that page results sort them.
        orphan_count: Number of distinct unmatched local key tuples.
    """

    status: ComparisonStatus
    unmatched_keys: tuple[tuple[Any, ...], ...] = ()
    orphan_count: int = 0


def to_key_scalar(value: Any) -> Any:
    """Return a JSON-friendly Python scalar for one DataFrame key value.

    Null-like values become ``None`` and NumPy scalar types become their Python
    equivalent. Other values are returned unchanged so callers keep the type they
    need for matching.

    Args:
        value: One cell from a key column.

    Returns:
        A Python scalar or the original value when it cannot be normalized.
    """
    if value is None:
        return None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if np.isnan(value) else float(value)
    if isinstance(value, np.str_):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _to_key_tuple(values: Iterable[Any]) -> tuple[Any, ...]:
    """Return a tuple of Python scalars for one local or remote key row."""
    return tuple(to_key_scalar(value) for value in values)


def compare_foreign_key_values(local_df: pd.DataFrame, remote_df: pd.DataFrame, fk_config: dict[str, Any]) -> ForeignKeyComparison:
    """Compare distinct local foreign-key values with distinct remote key values.

    This is the shared comparison used by the integrity warning and the inspection
    service. It keeps the validator's null rules: null key parts are dropped unless
    the link sets ``null_keys_equal``, and an empty or all-null remote key is
    reported separately so callers can name the data problem.

    Args:
        local_df: Local DataFrame with foreign key columns.
        remote_df: Remote DataFrame with referenced key columns.
        fk_config: Foreign key configuration with ``local_keys``, ``remote_keys``,
            ``entity``, and optional ``constraints``. ``remote_keys`` must name the parent
            columns that the link compares, see ``ForeignKeyConfig.compared_remote_keys``.

    Returns:
        ForeignKeyComparison describing whether the keys are comparable, whether the
        remote side is empty, and the distinct unmatched local keys.
    """
    local_keys: list[str] = fk_config.get("local_keys", [])
    remote_keys: list[str] = fk_config.get("remote_keys", [])
    constraints: dict[str, Any] = fk_config.get("constraints") or {}
    null_keys_equal: bool = constraints.get("null_keys_equal", False)

    if not local_keys or not remote_keys:
        return ForeignKeyComparison(status="invalid_input")
    if null_keys_equal and len(local_keys) != len(remote_keys):
        return ForeignKeyComparison(status="invalid_input")
    if not all(key in local_df.columns for key in local_keys):
        return ForeignKeyComparison(status="invalid_input")
    if not all(key in remote_df.columns for key in remote_keys):
        return ForeignKeyComparison(status="invalid_input")

    local_fk_values: pd.DataFrame = local_df[local_keys].drop_duplicates()  # type: ignore
    remote_key_values: pd.DataFrame = remote_df[remote_keys].drop_duplicates()  # type: ignore
    if not null_keys_equal:
        local_fk_values = local_fk_values.dropna()
        remote_key_values = remote_key_values.dropna()

    if local_fk_values.empty:
        return ForeignKeyComparison(status="matched")

    if remote_key_values.empty:
        return ForeignKeyComparison(status="remote_empty")

    if null_keys_equal:
        comparison_columns = [f"__fk_key_{index}" for index in range(len(local_keys))]
        local_comparable = local_fk_values.copy()
        remote_comparable = remote_key_values.copy()
        local_comparable.columns = comparison_columns
        remote_comparable.columns = comparison_columns
        comparison = pd.merge(
            local_comparable,
            remote_comparable,
            how="left",
            on=comparison_columns,
            indicator=True,
        )
        orphaned_rows = comparison.loc[comparison["_merge"] == "left_only", comparison_columns]
        unmatched_keys = tuple(_to_key_tuple(row) for row in orphaned_rows.itertuples(index=False, name=None))
    else:
        # Create composite keys for comparison.
        local_composite: pd.Series = local_fk_values.apply(tuple, axis=1) if len(local_keys) > 1 else local_fk_values[local_keys[0]]
        remote_composite: pd.Series = remote_key_values.apply(tuple, axis=1) if len(remote_keys) > 1 else remote_key_values[remote_keys[0]]
        orphaned: set = set(local_composite.unique()) - set(remote_composite.unique())
        unmatched_keys = tuple(_to_key_tuple(value if isinstance(value, tuple) else (value,)) for value in orphaned)

    if not unmatched_keys:
        return ForeignKeyComparison(status="matched")

    return ForeignKeyComparison(status="unmatched", unmatched_keys=unmatched_keys, orphan_count=len(unmatched_keys))


@dataclass(slots=True, kw_only=True)
class DataValidationIssue(CoreIssue):
    """Data-oriented issue returned by pure validation functions.

    Attributes:
        suggestion: Optional guidance for resolving the issue.
        priority: Relative urgency used by consumers when ordering issues.
        auto_fixable: Whether the issue can be resolved automatically.
    """

    category: str | None = "data"
    suggestion: str | None = None
    priority: str = "medium"
    auto_fixable: bool = False

    def __post_init__(self) -> None:
        """Ensure data validation issues always carry a machine-readable code."""
        if self.code is None:
            raise ValueError("DataValidationIssue requires a non-empty code")

    def to_csv(self) -> str:
        """Return a CSV representation of the issue."""
        # return super().to_csv() + f";{self.priority}"
        return f"{self.severity};{self.entity};{self.field};{self.column};{self.code};{self.message}"


class ColumnExistsValidator:
    """Validate that configured columns exist in DataFrame."""

    @staticmethod
    def validate(
        df: pd.DataFrame, configured_columns: list[str], entity_name: str, entity_config: dict[str, Any] | None = None
    ) -> list[DataValidationIssue]:
        """
        Check that the expected columns exist in the normalized DataFrame.

        For entities with unnest configuration:
        - id_vars columns must exist because they survive the melt.
        - var_name and value_name columns must exist because the melt creates them.
        - Other source columns are not expected to survive the melt.

        For entities without unnest: all configured columns must exist.

        Args:
            df: DataFrame to validate
            configured_columns: List of column names that should exist
            entity_name: Entity name for error reporting
            entity_config: Full entity configuration (optional, used to check for unnest)

        Returns:
            List of validation issues for missing columns
        """
        if not configured_columns or df.empty:
            return []

        unnest_config = entity_config.get("unnest", {}) if entity_config else {}

        if unnest_config:
            columns_to_check = set(unnest_config.get("id_vars") or [])
            columns_to_check.update(name for name in (unnest_config.get("var_name"), unnest_config.get("value_name")) if name)
        else:
            columns_to_check = set(configured_columns)

        actual_columns = set(df.columns)
        missing_columns = columns_to_check - actual_columns

        return [
            DataValidationIssue(
                severity="error",
                entity=entity_name,
                field="columns",
                message=f"Column '{col}' is configured but does not exist in data",
                code="COLUMN_NOT_FOUND",
                suggestion=(
                    (
                        "Check the unnest configuration and normalized data. "
                        if unnest_config
                        else f"Remove '{col}' from columns list or fix the data source. "
                    )
                    + f"Available columns: {', '.join(sorted(actual_columns))}"
                ),
                category="data",
                priority="high",
                auto_fixable=False,
            )
            for col in sorted(missing_columns)
        ]


class BusinessKeyProducedValidator:
    """Validate that configured business keys are produced by the entity output.

    A business key must reference a field the entity actually produces, such as a
    configured column, an ``extra_columns`` value, a foreign-key column, or an
    ``unnest`` output. Keys never create output columns. Running this check during
    data validation reports a key that the loaded data does not contain, including
    loader-discovered fields that structural validation could not see.
    """

    @staticmethod
    def validate(df: pd.DataFrame, key_columns: list[str], entity_name: str) -> list[DataValidationIssue]:
        """Return one issue for each business key missing from the DataFrame.

        Args:
            df: DataFrame produced for the entity.
            key_columns: Configured business keys that must be present.
            entity_name: Entity name used for error reporting.

        Returns:
            One issue per key that is absent from the DataFrame columns.
        """
        if not key_columns or df.empty:
            return []

        actual_columns: set[str] = set(df.columns)
        missing_keys: list[str] = [key for key in key_columns if key not in actual_columns]

        return BusinessKeyProducedValidator.issues_for_missing_keys(entity_name, missing_keys)

    @staticmethod
    def issues_for_missing_keys(entity_name: str, missing_keys: list[str]) -> list[DataValidationIssue]:
        """Return one key-not-produced issue per missing key.

        Args:
            entity_name: Entity name used for error reporting.
            missing_keys: Business keys that the entity does not produce.

        Returns:
            One issue per key in ``missing_keys``.
        """
        return [
            DataValidationIssue(
                severity="error",
                entity=entity_name,
                field="keys",
                column=key,
                message=(
                    f"Entity '{entity_name}': business key '{key}' is not produced by this entity. " "'keys' do not create output columns."
                ),
                code="BUSINESS_KEY_NOT_PRODUCED",
                suggestion=(
                    f"Add '{key}' to 'columns' or configure the producer " "(extra_columns, foreign_keys, or unnest) that creates it."
                ),
                category="data",
                priority="high",
                auto_fixable=False,
            )
            for key in missing_keys
        ]


class BusinessKeyValuesValidator:
    """Validate that every business key value is present in the entity output.

    A key value is missing when it is null, NaN, empty, or only whitespace. A missing key
    value stops the row from being identified, so it blocks saving a fixed entity and
    dispatching a Change Request.
    """

    @staticmethod
    def validate(
        df: pd.DataFrame,
        key_columns: list[str],
        entity_name: str,
        *,
        bound: bool,
        nullable_keys: Sequence[str] = (),
    ) -> list[DataValidationIssue]:
        """Return one issue for each key column that has missing values.

        Args:
            df: DataFrame produced for the entity.
            key_columns: Configured business keys.
            entity_name: Entity name used for error reporting.
            bound: True when the project names a data provider code and provider schema. The
                issue is an error for a bound project and a warning for an unbound one.
            nullable_keys: Key columns declared in ``nullable_keys``. A missing value in one of
                these is a warning in every project.

        Returns:
            One issue per key column with missing values. A key column that is not in the
            DataFrame is skipped, because ``BusinessKeyProducedValidator`` reports it.
        """
        if not key_columns or df.empty:
            return []

        issues: list[DataValidationIssue] = []
        for missing in find_missing_key_values(df, key_columns):
            if missing.column in nullable_keys:
                issues.append(
                    DataValidationIssue(
                        severity="warning",
                        entity=entity_name,
                        field="keys",
                        column=missing.column,
                        message=(
                            f"Entity '{entity_name}': nullable business key '{missing.column}' has a missing value in "
                            f"{missing.row_count} row(s), first at row {missing.first_row}."
                        ),
                        code="MISSING_KEY_VALUE",
                        suggestion=(
                            f"These rows keep NULL in '{missing.column}' and get a null key part in their identity. "
                            "Where the target column is not nullable, the Change Request is not dispatched until the "
                            "values are supplied or the rows are removed."
                        ),
                        category="data",
                        priority="high",
                        auto_fixable=False,
                    )
                )
                continue
            issues.append(
                DataValidationIssue(
                    severity="error" if bound else "warning",
                    entity=entity_name,
                    field="keys",
                    column=missing.column,
                    message=(
                        f"Entity '{entity_name}': business key '{missing.column}' has a missing or blank value in "
                        f"{missing.row_count} row(s), first at row {missing.first_row}."
                    ),
                    code="MISSING_KEY_VALUE",
                    suggestion=(
                        f"Fill in the source value for '{missing.column}', or choose keys that are always populated. "
                        "A key value must be present to identify the row."
                    ),
                    category="data",
                    priority="high",
                    auto_fixable=False,
                )
            )
        return issues


class NaturalKeyUniquenessValidator:
    """Validate that natural keys are unique in DataFrame."""

    @staticmethod
    def validate(
        df: pd.DataFrame, key_columns: list[str], entity_name: str, *, nullable_keys: Sequence[str] = ()
    ) -> list[DataValidationIssue]:
        """
        Check that natural keys are unique.

        Args:
            df: DataFrame to validate
            key_columns: List of column names forming the natural key
            entity_name: Entity name for error reporting
            nullable_keys: Key columns declared in ``nullable_keys``. Every kind of missing value
                in these columns counts as the same value.

        Returns:
            One issue when any key occurs in more than one row, otherwise an empty list. Its message
            lists the first repeated keys with the number of rows in ``df`` that have each key.
        """
        if not key_columns or len(df) < 2:
            return []

        # Check if all key columns exist
        missing_keys = set(key_columns) - set(df.columns)
        if missing_keys:
            # Missing keys are reported by BusinessKeyProducedValidator.
            return []

        df = normalize_missing_key_values(df, [column for column in nullable_keys if column in key_columns])

        # Check for duplicates
        duplicates = df[df.duplicated(subset=key_columns, keep=False)]

        if duplicates.empty:
            return []

        # Give the number of rows for each key. A plain list of repeated keys reads as if the listed keys were duplicates of each other.
        rows_per_key: pd.Series = duplicates.groupby(key_columns, sort=False, dropna=False, observed=True).size()
        key_count: int = len(rows_per_key)
        examples: str = ", ".join(
            f"{key if isinstance(key, tuple) else (key,)} in {row_count} rows"
            for key, row_count in rows_per_key.head(MAX_REPEATED_KEYS_SHOWN).items()
        )
        found: str = "1 key occurs in more than one row" if key_count == 1 else f"{key_count} keys occur in more than one row"
        if key_count > MAX_REPEATED_KEYS_SHOWN:
            found += ", for example"

        return [
            DataValidationIssue(
                severity="error",
                entity=entity_name,
                field="keys",
                message=f"Natural keys are not unique. {found}: {examples}",
                code="NON_UNIQUE_KEYS",
                suggestion="Fix data source to ensure uniqueness.",
                category="data",
                priority="high",
                auto_fixable=False,
            )
        ]


class NonEmptyResultValidator:
    """Validate that DataFrame contains data."""

    @staticmethod
    def validate(df: pd.DataFrame, entity_name: str) -> list[DataValidationIssue]:
        """
        Check that DataFrame is not empty.

        Args:
            df: DataFrame to validate
            entity_name: Entity name for error reporting

        Returns:
            List of validation issues if DataFrame is empty
        """
        if not df.empty:
            return []

        return [
            DataValidationIssue(
                severity="warning",
                entity=entity_name,
                field=None,
                message=f"Entity '{entity_name}' returns no data",
                code="EMPTY_RESULT",
                suggestion="Check data source query or filters to ensure data is available",
                category="data",
                priority="medium",
                auto_fixable=False,
            )
        ]


class UnresolvedExtraColumnsValidator:
    """Validate unresolved extra_columns left after full normalization."""

    @staticmethod
    def validate(unresolved_extra_columns: dict[str, dict[str, Any]], entity_name: str) -> list[DataValidationIssue]:
        """Convert unresolved extra_columns metadata into structured validation issues."""
        if not unresolved_extra_columns:
            return []

        issues: list[DataValidationIssue] = []

        for column_name, details in sorted(unresolved_extra_columns.items()):
            expression = details.get("expression")
            missing_dependencies = details.get("missing_dependencies", [])
            field_name = f"extra_columns.{column_name}"

            if missing_dependencies:
                base_message = (
                    f"extra_columns '{column_name}' could not be resolved after normalization because "
                    f"these referenced columns are still missing: {', '.join(missing_dependencies)}"
                )
                suggestion = "Reference only columns available after all transformations, or add the missing source/FK/unnest columns."
            else:
                base_message = f"extra_columns '{column_name}' could not be resolved after normalization"
                suggestion = "Check the expression and ensure its dependencies are available during normalization."

            message = format_validation_message_with_context(
                message=base_message,
                entity=entity_name,
                field=field_name,
                expression=expression,
            )

            issues.append(
                DataValidationIssue(
                    severity="error",
                    entity=entity_name,
                    field=field_name,
                    message=message,
                    code="EXTRA_COLUMN_UNRESOLVED",
                    suggestion=suggestion,
                    category="data",
                    priority="high",
                    auto_fixable=False,
                )
            )

        return issues


class DuplicateKeysValidator:
    """Validate that configured keys don't have duplicates."""

    @staticmethod
    def validate(df: pd.DataFrame, key_columns: list[str], entity_name: str) -> list[DataValidationIssue]:
        """
        Alias for NaturalKeyUniquenessValidator for backward compatibility.

        Args:
            df: DataFrame to validate
            key_columns: List of column names forming the key
            entity_name: Entity name for error reporting

        Returns:
            List of validation issues for duplicate keys
        """
        return NaturalKeyUniquenessValidator.validate(df, key_columns, entity_name)


class ForeignKeyDataValidator:
    """Validate foreign key column existence."""

    @staticmethod
    def validate(df: pd.DataFrame, fk_config: dict[str, Any], entity_name: str) -> list[DataValidationIssue]:
        """
        Check that foreign key columns exist in DataFrame.

        Args:
            df: Local DataFrame to validate
            fk_config: Foreign key configuration dict with 'local_keys' and 'remote_keys'
            entity_name: Entity name for error reporting

        Returns:
            List of validation issues for missing FK columns
        """
        issues = []

        local_keys = fk_config.get("local_keys", [])
        if not local_keys:
            return []

        actual_columns = set(df.columns)
        missing_local = set(local_keys) - actual_columns

        if missing_local:
            issues.append(
                DataValidationIssue(
                    severity="error",
                    entity=entity_name,
                    field="foreign_keys[].local_keys",
                    message=f"Local foreign key columns not found in data: {', '.join(sorted(missing_local))}",
                    code="FK_LOCAL_COLUMN_MISSING",
                    suggestion=f"Add missing columns to entity or fix foreign_keys configuration. "
                    f"Available columns: {', '.join(sorted(actual_columns))}",
                    category="data",
                    priority="high",
                    auto_fixable=False,
                )
            )

        return issues


class ForeignKeyIntegrityValidator:
    """Validate referential integrity of foreign keys."""

    @staticmethod
    def validate(local_df: pd.DataFrame, remote_df: pd.DataFrame, fk_config: dict[str, Any], entity_name: str) -> list[DataValidationIssue]:
        """
        Check that all local FK values exist in remote entity.

        When the remote key yields no joinable values, the reported issue separates two
        situations: the remote entity has no rows, or the remote key columns are present
        but entirely null.

        Args:
            local_df: Local DataFrame with foreign key columns
            remote_df: Remote DataFrame with referenced key columns
            fk_config: Foreign key configuration with 'local_keys', 'remote_keys', 'entity'. 'remote_keys' must
                name the parent columns that the link compares, see `ForeignKeyConfig.compared_remote_keys`.
            entity_name: Local entity name for error reporting

        Returns:
            List of validation issues for orphaned FK values
        """
        local_keys: list[str] = fk_config.get("local_keys", [])
        remote_keys: list[str] = fk_config.get("remote_keys", [])
        remote_entity: str = fk_config.get("entity", "unknown")

        comparison: ForeignKeyComparison = compare_foreign_key_values(local_df, remote_df, fk_config)
        if comparison.status in ("invalid_input", "matched"):
            return []

        if comparison.status == "remote_empty":
            # An empty remote frame and a remote frame whose key columns are entirely
            # null both leave nothing to join on, but they need different corrections:
            # missing rows are a data problem, while all-null keys usually mean the
            # configured key carries no identity (for example a public_id assigned later).
            key_list: str = ", ".join(f"'{key}'" for key in remote_keys)

            if remote_df.empty:
                message = f"Referenced entity '{remote_entity}' has no rows to join on (remote key: {key_list})"
                suggestion = f"Ensure '{remote_entity}' returns data before validation"
                field = "foreign_keys[].entity"
            else:
                message = (
                    f"Remote key {key_list} in '{remote_entity}' holds no values: "
                    f"{len(remote_df)} row(s) present after nulls are removed"
                )
                suggestion = (
                    f"Check that '{remote_entity}' exposes the values the child stores for {key_list}. "
                    f"A foreign key holds the parent's 'system_id'; the parent's public_id only names the column. "
                    f"If {key_list} is an identity column, join on '{remote_entity}.system_id' instead."
                )
                field = "foreign_keys[].remote_keys"

            return [
                DataValidationIssue(
                    severity="warning",
                    entity=entity_name,
                    field=field,
                    message=message,
                    code="FK_REMOTE_EMPTY",
                    suggestion=suggestion,
                    category="data",
                    priority="medium",
                )
            ]

        orphan_count: int = comparison.orphan_count
        sample_orphans = [key[0] if len(local_keys) == 1 else key for key in comparison.unmatched_keys[:10]]

        sample_count: int = 10
        sample_orphans = sample_orphans[:sample_count]
        sample_str: str = ", ".join(str(v) for v in sample_orphans)
        if orphan_count > sample_count:
            sample_str += ", ..."

        # The message already names the count and the unmatched values, so a
        # suggestion would only repeat that text. The expanded warning offers the
        # link inspection action for the local rows that carry these values.
        return [
            DataValidationIssue(
                severity="warning",
                entity=entity_name,
                field="foreign_keys[].entity",
                message=f"{orphan_count} foreign key value(s) not found in '{remote_entity}' ({sample_str})",
                code="FK_DATA_INTEGRITY",
                category="data",
                priority="medium",
                auto_fixable=False,
                metadata={"orphan_count": orphan_count},
            )
        ]


class DataTypeCompatibilityValidator:
    """Validate data type compatibility between foreign keys."""

    @staticmethod
    def validate(local_df: pd.DataFrame, remote_df: pd.DataFrame, fk_config: dict[str, Any], entity_name: str) -> list[DataValidationIssue]:
        """
        Check that local and remote FK columns have compatible data types.

        Args:
            local_df: Local DataFrame with foreign key columns
            remote_df: Remote DataFrame with referenced key columns
            fk_config: Foreign key configuration
            entity_name: Local entity name for error reporting

        Returns:
            List of validation issues for type mismatches
        """
        issues: list[DataValidationIssue] = []

        local_keys: list[str] = fk_config.get("local_keys", [])
        remote_keys: list[str] = fk_config.get("remote_keys", [])
        remote_entity: str = fk_config.get("entity", "unknown")

        if not local_keys or not remote_keys or len(local_keys) != len(remote_keys):
            return []

        # Check columns exist
        if not all(k in local_df.columns for k in local_keys):
            return []
        if not all(k in remote_df.columns for k in remote_keys):
            return []

        for local_col, remote_col in zip(local_keys, remote_keys):
            # All-null local FK column: pandas stores it as float64 (NaN), which would
            # cause a spurious numeric-vs-object type mismatch. Emit a targeted warning
            # and skip the type comparison — the data error is more actionable.
            if not local_df.empty and local_df[local_col].isna().all():
                issues.append(
                    DataValidationIssue(  # type: ignore
                        severity="warning",
                        entity=entity_name,
                        field="foreign_keys[].local_keys",
                        message=f"All values in FK column '{local_col}' are null — cannot join to '{remote_entity}.{remote_col}'",
                        code="FK_ALL_NULL",
                        suggestion=f"Check the data source for '{entity_name}': column '{local_col}' has no non-null values to join on",
                        category="data",
                        priority="medium",
                        auto_fixable=False,
                    )
                )
                continue

            local_dtype = str(local_df[local_col].dtype)
            remote_dtype = str(remote_df[remote_col].dtype)

            # Simple compatibility check - pandas is flexible but warn on obvious mismatches
            # int64 vs float64 is OK, but int64 vs object might be problematic
            local_numeric: bool = "int" in local_dtype or "float" in local_dtype
            remote_numeric: bool = "int" in remote_dtype or "float" in remote_dtype

            if local_numeric != remote_numeric:
                issues.append(
                    DataValidationIssue(
                        severity="warning",
                        entity=entity_name,
                        field="foreign_keys[].local_keys",
                        message=f"Type mismatch: '{local_col}' ({local_dtype}) vs '{remote_entity}.{remote_col}' ({remote_dtype})",
                        code="FK_TYPE_MISMATCH",
                        suggestion="Consider converting data types to match or verify join will work correctly",
                        category="data",
                        priority="low",
                        auto_fixable=False,
                    )
                )

        return issues
