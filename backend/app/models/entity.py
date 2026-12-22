"""Pydantic models for an entity."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UnnestConfig(BaseModel):
    """Configuration for unnesting (melting) wide data to long format."""

    id_vars: list[str] = Field(..., description="Identifier columns to keep")
    value_vars: list[str] = Field(..., description="Columns to melt")
    var_name: str = Field(..., description="Name for the variable column")
    value_name: str = Field(..., description="Name for the value column")


class ForeignKeyConstraints(BaseModel):
    """Constraints for foreign key relationships."""

    cardinality: Literal["one_to_one", "many_to_one", "one_to_many", "many_to_many"] | None = None
    allow_unmatched_left: bool | None = None
    allow_unmatched_right: bool | None = None
    allow_row_decrease: bool | None = None
    require_unique_left: bool = False
    require_unique_right: bool = False
    allow_null_keys: bool = False
    null_keys_equal: bool = False

    @property
    def has_constraints(self) -> bool:
        """Check if any constraints are defined."""
        return any(
            [
                self.cardinality is not None,
                self.allow_unmatched_left is not None,
                self.allow_unmatched_right is not None,
                self.allow_row_decrease is not None,
                self.require_unique_left,
                self.require_unique_right,
                self.allow_null_keys,
                self.null_keys_equal,
            ]
        )

    @property
    def has_match_constraints(self) -> bool:
        """Check if match constraints are defined."""
        return self.allow_unmatched_left is not None or self.allow_unmatched_right is not None


class ForeignKeyConfig(BaseModel):
    """Configuration for a foreign key relationship."""

    entity: str = Field(..., description="Remote entity name")
    local_keys: list[str] = Field(default_factory=list, description="Local key columns")
    remote_keys: list[str] = Field(default_factory=list, description="Remote key columns")
    how: Literal["left", "inner", "outer", "right", "cross"] = Field(default="inner", description="Join type")
    extra_columns: dict[str, str] | list[str] | str | None = Field(
        default=None, description="Additional columns to include from remote entity"
    )
    drop_remote_id: bool = Field(default=False, description="Drop remote surrogate ID after merge")
    constraints: ForeignKeyConstraints | None = Field(default=None, description="Foreign key constraints")
    defer_dependency: bool = Field(
        default=False,
        description="Break a dependency cycle by deferring the FK link to a final pass. Use only when circular references are unavoidable.",
    )

    @field_validator("local_keys", "remote_keys", mode="before")
    @classmethod
    def ensure_list(cls, v: Any) -> list[str]:
        """Ensure keys are lists."""
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return list(v)


class FilterConfig(BaseModel):
    """Configuration for staged entity filters.

    Each filter type defines its own settings, so keys not listed here are kept.
    """

    model_config = ConfigDict(extra="allow")

    stage: Literal["extract", "after_link", "after_unnest"] | None = Field(
        default=None,
        description="Execution stage for this filter; omitted means the legacy extract-stage default",
    )

    type: str = Field(..., description="Filter type (e.g., 'exists_in')")
    query: str | None = Field(default=None, description="Pandas query expression for 'query'; matching rows are kept")
    column: str | None = Field(default=None, description="Column in this entity to check, for 'exists_in'")
    other_entity: str | None = Field(default=None, description="Entity to check against, for 'exists_in'")
    other_column: str | None = Field(default=None, description="Column in the other entity; defaults to 'column'")
    drop_duplicates: str | list[str] | None = Field(default=None, description="Columns to deduplicate on after 'exists_in'")


class AppendConfig(BaseModel):
    """Configuration for appending data to an entity.

    Supports three append strategies:
    1. type='fixed': Hardcoded values to append
    2. type='sql': SQL query results to append
    3. source: Rows from another entity to append
    """

    # Type-based append (fixed or sql)
    type: Literal["fixed", "sql"] | None = Field(default=None, description="Type of data to append (fixed or sql)")
    values: list[list[Any]] | None = Field(default=None, description="Fixed values to append (for type='fixed')")
    data_source: str | None = Field(default=None, description="Data source name for SQL (for type='sql')")
    query: str | None = Field(default=None, description="SQL query for appending data (for type='sql')")

    # Entity-based append (source)
    source: str | None = Field(default=None, description="Entity name to append rows from")
    columns: list[str] | None = Field(default=None, description="Columns to append (inherits from parent if not specified)")
    align_by_position: bool = Field(default=False, description="Align columns by position instead of name")
    column_mapping: dict[str, str] | None = Field(default=None, description="Explicit column name mapping (source_col: target_col)")


class BranchConfig(BaseModel):
    """Configuration for a branch in a merged parent entity.

    Each branch defines a source entity that contributes rows to the merged parent.
    Branches are merged sequentially in declaration order with automatic:
    - Branch discriminator column ({entity}_branch)
    - Branch FK propagation (sparse FK columns for lineage tracking)
    - Column union (all columns from all branches)
    - Type conflict handling (safe numeric upcasts, datetime→string, fail fast)
    """

    name: str = Field(..., description="Branch identifier (must be unique within merged parent)")
    source: str = Field(..., description="Source entity name providing rows for this branch")
    keys: list[str] = Field(
        default_factory=list,
        description="Business keys to validate against source (optional, used for branch-level validation)",
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """Validate branch name is snake_case."""
        if not v.islower() or " " in v:
            raise ValueError(f"Branch name must be snake_case: {v}")
        return v


class Entity(BaseModel):
    """Entity (table) configuration."""

    name: str = Field(..., description="Entity name (snake_case)")
    type: Literal["entity", "sql", "fixed", "csv", "xlsx", "openpyxl", "merged"] | None = Field(
        default=None, description="Data source type"
    )
    source: str | None = Field(default=None, description="Source entity name")
    data_source: str | None = Field(default=None, description="Data source name for SQL type")
    query: str | None = Field(default=None, description="SQL query for SQL type")
    trim_strings: bool = Field(
        default=False,
        description="Trim leading and trailing whitespace from text loaded for this entity.",
    )

    # Identity fields (three-tier model)
    system_id: str | None = Field(default="system_id", description="Local auto-incrementing identifier (always 'system_id')")
    public_id: str | None = Field(
        default=None, description="Public identifier for target system and FK column naming (e.g., 'sample_type_id')"
    )
    surrogate_id: str | None = Field(
        default=None, description="DEPRECATED: Use system_id/public_id instead. Kept for backward compatibility."
    )
    keys: list[str] = Field(default_factory=list, description="Business/natural key columns from source data")
    nullable_keys: list[str] = Field(
        default_factory=list,
        description="Business key columns that may hold a missing value. A proper subset of keys; not allowed on fixed entities.",
    )

    columns: list[str] = Field(default_factory=list, description="Columns to extract")
    column_types: dict[str, str] | None = Field(
        default=None,
        description="Optional explicit fixed-entity column type declarations (for example int, string, float, bool, date)",
    )
    extra_columns: dict[str, Any] = Field(default_factory=dict, description="Additional computed columns")
    foreign_keys: list[ForeignKeyConfig] = Field(default_factory=list, description="Foreign key relationships")
    foreign_key_value_sources: dict[str, Literal["system_id", "public_id"]] = Field(
        default_factory=dict,
        json_schema_extra={"default": {}},
        description=(
            "Per-target-model-FK value source: system_id uses the local Core link; public_id supplies an existing target ID "
            "to the SEAD change-request package without creating a Core link. Omitted entries use system_id."
        ),
    )
    unnest: UnnestConfig | None = Field(default=None, description="Unnest configuration")
    filters: list[FilterConfig] = Field(default_factory=list, description="Entity filters with optional staged execution")
    append: list[AppendConfig] = Field(default_factory=list, description="Data to append")
    branches: list[BranchConfig] = Field(
        default_factory=list,
        description="Branch configurations for merged parent entities (type='merged' only)",
    )
    depends_on: list[str] = Field(default_factory=list, description="Processing dependencies")
    drop_duplicates: bool | list[str] = Field(default=False, description="Drop duplicate rows")
    drop_empty_rows: bool | list[str] = Field(default=False, description="Drop empty rows")
    check_column_names: bool = Field(default=True, description="Validate column names")
    values: list[list[Any]] | None = Field(default=None, description="Fixed values for 'fixed' type entities")
    options: dict[str, Any] = Field(
        default_factory=dict,
        description="Loader-specific options (filename, sheet_name, range, etc.). Required keys depend on entity type.",
    )
    check_functional_dependency: bool = Field(
        default=True,
        description="Whether to check functional dependency when dropping duplicates. Default True.",
    )
    type_names: list[str] = Field(
        default_factory=list,
        description="Column name list for unnest type columns, referenced by @value: in other entities.",
    )
    replacements: dict[str, Any] = Field(
        default_factory=dict,
        description="Value replacement rules applied during data extraction.",
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """Validate entity name is snake_case."""
        if not v.islower() or " " in v:
            raise ValueError(f"Entity name must be snake_case: {v}")
        return v

    @field_validator("public_id")
    @classmethod
    def validate_public_id(cls, v: str | None) -> str | None:
        """Validate public_id ends with _id."""
        if v and not v.endswith("_id"):
            raise ValueError(f"public_id must end with '_id': {v}")
        return v

    @field_validator("surrogate_id")
    @classmethod
    def migrate_surrogate_id(cls, v: str | None, info) -> str | None:
        """Handle backward compatibility: copy surrogate_id to public_id if not set."""
        if v is not None:
            # Get the current values dict
            values = info.data
            # If surrogate_id is set but public_id is not, migrate it
            if values.get("public_id") is None:
                values["public_id"] = v
        return v
