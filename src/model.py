import copy
import hashlib
import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Generator, Literal, Self

import pandas as pd
import xxhash
from loguru import logger

from src.configuration import find_unresolved_directives, is_yaml_file, load_resolved_yaml, resolve_directives
from src.exceptions import UnnestConfigurationError
from src.sidecars import LayoutOptions, TaskList
from src.types.fixed_entity_types import (
    FixedEntityTypeConvention,
    include_stored_fixed_identity_columns,
    normalize_fixed_entity_type_conventions,
)
from src.utility import dotget, unique


# pylint: disable=line-too-long
class UnnestConfig:
    """Configuration for unnesting a column. Wraps unnest setting from table config."""

    def __init__(self, *, data: dict[str, Any], entity_name: str | None = None) -> None:
        self.data = data.get("unnest", {})

        missing_fields = [field for field in ("var_name", "value_name") if not self.data.get(field)]
        if missing_fields:
            raise UnnestConfigurationError(entity_name=entity_name, missing_fields=missing_fields)

    @property
    def id_vars(self) -> list[str]:
        return self.data.get("id_vars", []) or []

    @property
    def value_vars(self) -> list[str]:
        return self.data.get("value_vars", []) or []

    @property
    def var_name(self) -> str:
        return self.data.get("var_name", "") or ""

    @property
    def value_name(self) -> str:
        return self.data.get("value_name", "") or ""


class ForeignKeyConstraints:
    """Constraints for foreign key relationships. Read-Only. Wraps constraints setting from foreign key config."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Initialize constraints from configuration data."""
        self.data: dict[str, Any] = data or {}

    @property
    def cardinality(self) -> Literal["one_to_one", "many_to_one", "one_to_many", "many_to_many"] | None:
        """Get cardinality constraint."""
        return self.data.get("cardinality")

    @property
    def allow_unmatched_left(self) -> bool | None:
        return self.data.get("allow_unmatched_left")

    @property
    def allow_unmatched_right(self) -> bool | None:
        return self.data.get("allow_unmatched_right")

    @property
    def allow_row_decrease(self) -> bool | None:
        return self.data.get("allow_row_decrease")

    @property
    def require_unique_left(self) -> bool:
        return self.data.get("require_unique_left", False)

    @property
    def require_unique_right(self) -> bool:
        return self.data.get("require_unique_right", False)

    @property
    def allow_null_keys(self) -> bool:
        return self.data.get("allow_null_keys", False)

    @property
    def null_keys_equal(self) -> bool:
        return self.data.get("null_keys_equal", False)

    @property
    def allow_null_keys_is_explicit(self) -> bool:
        return "allow_null_keys" in self.data

    @property
    def null_keys_equal_is_explicit(self) -> bool:
        return "null_keys_equal" in self.data

    @property
    def is_empty(self) -> bool:
        """Check if no constraints are set."""
        return bool(self.data) is False

    @property
    def has_constraints(self) -> bool:
        return not self.is_empty

    def has_match_constraints(self) -> bool:
        return self.allow_unmatched_left is not None or self.allow_unmatched_right is not None


@dataclass
class ForeignKeyMergeSetup:
    """Setup configuration for foreign key merge operation.

    Attributes:
        remote_columns: Filtered list of remote columns to select (excludes duplicate targets)
        rename_map: Column renaming dictionary (source -> target)
    """

    remote_columns: list[str]
    rename_map: dict[str, str]


class ForeignKeyConfig:
    """Configuration for a foreign key. Read-Only. Wraps foreign key setting from table config."""

    def __init__(self, *, local_entity: str, fk_cfg: dict[str, Any], fk_index: int | None = None) -> None:
        """Initialize ForeignKeyConfig with configuration data.
        Args:
            local_entity (str): Name of the local entity/table.
            fk_cfg (dict): Foreign key configuration data.
            fk_index (int | None): Position of this entry in the owning entity's saved
                ``foreign_keys`` list, or None when the entry was not built from a saved list.
        Raises:
            ValueError: If required fields are missing or invalid."""
        self.fk_cfg: dict[str, Any] = fk_cfg
        self.local_entity: str = local_entity
        self.fk_index: int | None = fk_index

    @property
    def local_keys(self) -> list[str]:
        return unique(self.fk_cfg.get("local_keys"))

    @property
    def extra_columns(self) -> dict[str, Any]:
        """Return the extra columns as a mapping of new column name to the parent's column name.

        The configuration can also give one column name or a list of names. Those columns keep their name.
        """
        value: Any = self.fk_cfg.get("extra_columns") or {}
        if isinstance(value, str):
            value = [value]
        if isinstance(value, list):
            return {column: column for column in value}
        return value

    @property
    def drop_remote_id(self) -> bool:
        return self.fk_cfg.get("drop_remote_id", False)

    @property
    def defer_dependency(self) -> bool:
        """Whether to defer hard dependency on the remote entity.

        When True, the FK target is not treated as a hard dependency during
        topological sorting, allowing circular references. The FK will be linked
        in a final linking pass after all entities are processed.

        Default: False (safe, backward compatible)
        Use with caution: Only enable when circular references are unavoidable.
        """
        return self.fk_cfg.get("defer_dependency", False)

    @property
    def remote_entity(self) -> str:
        return self.fk_cfg.get("entity", "")

    @cached_property
    def remote_keys(self) -> list[str]:
        return unique(self.fk_cfg.get("remote_keys"))

    @cached_property
    def how(self) -> Literal["left", "inner", "outer", "right", "cross"]:
        return self.fk_cfg.get("how", "inner")

    @cached_property
    def constraints(self) -> ForeignKeyConstraints:
        return ForeignKeyConstraints(self.fk_cfg.get("constraints"))

    def resolved_extra_columns(self) -> dict[str, str]:
        """Resolve extra columns for the foreign key configuration.

        The mapping returned by `extra_columns` is defined as "ExtraColumn": "ExistingColumn" in the configuration.
        This function inverts that mapping to "ExistingColumn": "ExtraColumn" for easier lookup during processing.

        Args:
            data (dict): Foreign key configuration data.
        Returns:
            dict: Resolved extra columns mapping local column names to remote column names.
        """

        cfg_value: dict[str, str] = self.extra_columns

        if not isinstance(cfg_value, dict):
            raise ValueError(f"Invalid extra_columns format in FK config for '{self.local_entity}'")

        return {v: k for k, v in cfg_value.items()}  # invert mapping

    @property
    def has_constraints(self) -> bool:
        return self.constraints and self.constraints.has_constraints

    @property
    def identity_signature(self) -> str:
        """Return a SHA-256 digest of the settings that change how this link merges.

        The digest covers the remote entity, both key lists, the join type, the
        dependency flag, and the full resolved constraints block. It leaves out
        ``extra_columns``, ``drop_remote_id``, and the list index, which do not
        change which rows survive the link.

        Returns:
            str: Hex digest of the canonical JSON form of those settings.
        """
        payload: dict[str, Any] = {
            "remote_entity": self.remote_entity,
            "local_keys": self.local_keys,
            "remote_keys": self.remote_keys,
            "how": self.how or "inner",
            "defer_dependency": self.defer_dependency,
            "constraints": self.constraints.data,
        }
        canonical: str = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get_valid_remote_columns(self, candidate_columns: list[str]) -> list[str]:
        """Get list of valid remote columns to select from the remote dataframe based on the
        foreign key configuration and the dataframe's columns.
        Valid remote columns include the remote keys and any extra columns that exist in the dataframe.
        """
        extra_columns: dict[str, str] = self.resolved_extra_columns()
        columns: list[str] = unique(self.remote_keys + list(extra_columns.keys()))
        missing_columns: list[str] = [col for col in columns if col not in candidate_columns]
        if missing_columns:
            logger.warning(
                f"{self.local_entity}[linking]: Skipping extra link columns for entity "
                f"'{self.local_entity}' to '{self.remote_entity}': missing remote columns {missing_columns} in remote table"
            )
            columns = [col for col in columns if col in candidate_columns]
        return columns

    def generate_link_setup(self, remote_columns: list[str], remote_cfg: "TableConfig") -> "ForeignKeyMergeSetup":
        """Generate the setup for linking based on the foreign key configuration.

        Determines which remote columns to select and how to rename them, avoiding duplicate
        columns from non-identity renames.

        We need to rename remote `system_id` to value of remote `public_id` before the merge.
        The local FK will hence be named after the remote public id, but it will contain the remote `system_id`s.

        Edge case: When a fixed entity has its public_id as a column name (e.g., master_dataset
        with public_id="master_dataset_id" AND columns=["master_dataset_id", ...]), we would
        create duplicate columns if we select both system_id and master_dataset_id, then rename
        system_id -> master_dataset_id. Solution: Filter out columns that will be created by
        non-identity renames (allow identity renames like {'name': 'name'}).

        Args:
            remote_columns: List of columns available in the remote dataframe
            remote_cfg: Configuration of the remote table

        Returns:
            ForeignKeyMergeSetup with columns to select and rename mappings
        """

        default_renames: dict[str, str] = self._link_renames(remote_cfg)

        # Identify rename targets that aren't identity renames
        rename_targets: set[str] = {target for source, target in default_renames.items() if source != target}

        # Filter remote columns to select based on configuration and avoid duplicates
        remote_extra_cols: list[str] = self.get_valid_remote_columns(remote_columns)

        # Build final list of remote columns to select, excluding those that would create duplicates
        remote_cols_to_select: list[str] = [col for col in remote_extra_cols if col not in rename_targets]

        return ForeignKeyMergeSetup(remote_columns=remote_cols_to_select, rename_map=default_renames)

    def _link_renames(self, remote_cfg: "TableConfig") -> dict[str, str]:
        """Return the new name of each parent column that linking renames: the `system_id` and the extra columns."""
        return {remote_cfg.system_id: remote_cfg.public_id} | self.resolved_extra_columns()

    def compared_remote_keys(self, remote_cfg: "TableConfig") -> list[str]:
        """Return the parent columns whose values the link compares, in the order of `remote_keys`.

        Linking renames the parent's `system_id` to the name of its `public_id` before the join. A remote key with
        the name of the `public_id` is therefore compared with the `system_id` values, not with the public IDs.

        No link is made when a local key also has the name of the `public_id`, because the child already has the foreign
        key column. The remote keys are then returned as they are configured.

        Args:
            remote_cfg: Configuration of the parent entity.
        """
        if remote_cfg.public_id in self.local_keys:
            return list(self.remote_keys)
        source_by_name: dict[str, str] = {name: source for source, name in self._link_renames(remote_cfg).items() if source != name}
        return [source_by_name.get(key, key) for key in self.remote_keys]

    def has_foreign_key_link(self, remote_id: str, table: pd.DataFrame) -> bool:
        """Check if the foreign key linking has already been added to the table."""
        if remote_id in table.columns:
            return True
        extra_columns: dict[str, str] = self.resolved_extra_columns()
        if extra_columns and all(col in table.columns for col in extra_columns.values()):
            return True
        return False


class MaterializationConfig:
    """Configuration for materialized entity state. Read-Only."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Initialize materialization config from data."""
        self.data: dict[str, Any] = data or {}

    @property
    def enabled(self) -> bool:
        """Check if entity is materialized."""
        return self.data.get("enabled", False)

    @property
    def source_state(self) -> dict[str, Any] | None:
        """Get saved pre-materialization entity config."""
        return self.data.get("source_state")

    @property
    def materialized_at(self) -> str | None:
        """Get materialization timestamp (ISO format)."""
        return self.data.get("materialized_at")


class TableConfig:
    """Configuration for a database table. Read-Only. Wraps table setting from entities config."""

    def __init__(
        self,
        *,
        entities_cfg: dict[str, dict[str, Any]],
        entity_name: str,
        project_options: dict[str, Any] | None = None,
        inherited_extra_columns: frozenset[str] = frozenset(),
        inherited_trim_strings: bool | None = None,
        is_append_item: bool = False,
    ) -> None:

        self.entities_cfg: dict[str, dict[str, Any]] = entities_cfg
        self.entity_name: str = entity_name
        self.entity_cfg: dict[str, Any] = entities_cfg[entity_name]
        self._project_options: dict[str, Any] = project_options or {}
        self.inherited_extra_columns: frozenset[str] = inherited_extra_columns
        self._inherited_trim_strings = inherited_trim_strings
        self.is_append_item: bool = is_append_item

        assert self.entity_cfg, f"No configuration found for entity '{entity_name}'"

    @property
    def project_options(self) -> dict[str, Any]:
        """Get project-level options available to this entity."""
        return self._project_options

    @property
    def trim_strings(self) -> bool:
        """Return whether this entity should trim text loaded from its source."""
        if self._inherited_trim_strings is not None:
            return self._inherited_trim_strings

        entity_setting = self.entity_cfg.get("trim_strings")
        if isinstance(entity_setting, bool):
            return entity_setting
        return self._project_options.get("trim_strings") is True

    @property
    def fixed_entity_type_conventions(self) -> list[FixedEntityTypeConvention]:
        """Get normalized project fixed-entity type conventions."""
        return normalize_fixed_entity_type_conventions(self._project_options)

    @property
    def type(self) -> Literal["entity", "sql", "fixed", "csv", "xlsx", "openpyxl", "merged"] | None:
        return self.entity_cfg.get("type", None)

    @property
    def source(self) -> str | None:
        return self.entity_cfg.get("source", None)

    @property
    def values(self) -> str | list[Any] | None:
        return self.entity_cfg.get("values", None)

    @property
    def safe_values(self) -> list[list[Any]]:
        """Returns values as a list of lists."""
        values: str | list[Any] = self.values if isinstance(self.values, list) else []
        if all(isinstance(row, list) for row in values):
            return values
        return [[v] for v in values]

    @property
    def sql_query(self) -> str | None:
        return self.entity_cfg.get("query", None)

    @property
    def surrogate_id(self) -> str:
        """Deprecated: Use system_id instead. Kept for backward compatibility."""
        return self.system_id

    @property
    def system_id(self) -> str:
        """Get system_id column name (always 'system_id')."""
        return self.entity_cfg.get("system_id") or "system_id"

    @property
    def public_id(self) -> str:
        """Get public_id column name (defines FK column names in child tables)."""
        return self.entity_cfg.get("public_id") or ""

    @property
    def materialized(self) -> MaterializationConfig:
        """Get materialization configuration."""
        return MaterializationConfig(self.entity_cfg.get("materialized", {}))

    @property
    def is_materialized(self) -> bool:
        """Check if entity is materialized."""
        return self.materialized.enabled

    @property
    def check_column_names(self) -> bool:
        return self.entity_cfg.get("check_column_names", True)

    @property
    def auto_detect_columns(self) -> None | bool:
        return self.entity_cfg.get("auto_detect_columns")

    @property
    def data_source(self) -> str | None:
        return self.entity_cfg.get("data_source", None)

    @property
    def keys(self) -> set[str]:
        return set(self.entity_cfg.get("keys", []) or [])

    @property
    def safe_keys(self) -> list[str]:
        """Return keys as an ordered list, converting scalar values if necessary."""
        keys: str | list[Any] = self.entity_cfg.get("keys", []) or []
        if isinstance(keys, str):
            return [keys]
        return [key for key in keys if isinstance(key, str)]

    @property
    def nullable_keys(self) -> list[str]:
        """Return the business key columns that may hold a missing value, in declared order.

        A scalar string becomes a one-item list and items that are not strings are dropped. The list is
        empty when the field is absent and for a fixed entity, which keeps its own key rules.
        """
        if self.type == "fixed":
            return []
        declared: str | list[Any] = self.entity_cfg.get("nullable_keys", []) or []
        if isinstance(declared, str):
            return [declared]
        if not isinstance(declared, list):
            return []
        return [column for column in declared if isinstance(column, str)]

    @property
    def columns(self) -> list[str]:
        """Return the configured columns.

        For a fixed entity, identity columns that its stored rows hold are included even when not configured.
        Entities with `append`, and append items, return only the configured columns, because their appended rows
        may not hold identity values.
        """
        columns: list[str] = unique(self.entity_cfg.get("columns"))
        if self.type != "fixed" or self.is_append_item or self.has_append or not isinstance(self.entity_cfg.get("columns"), list):
            return columns
        return include_stored_fixed_identity_columns(columns, self.public_id, self.values)

    @property
    def column_types(self) -> dict[str, str]:
        value = self.entity_cfg.get("column_types")
        return value if isinstance(value, dict) else {}

    @property
    def safe_columns(self) -> list[str]:
        """Return the list of columns converting to a list if necessary."""
        columns: str | list[Any] = self.columns or []
        if isinstance(columns, str):
            columns = [columns]
        return columns

    @columns.setter
    def columns(self, value: list[str]) -> None:
        """Set columns list. Used to update columns after auto-detection. Not persistent."""
        self.entity_cfg["columns"] = value

    @property
    def extra_columns(self) -> dict[str, Any]:
        return self.entity_cfg.get("extra_columns", {}) or {}

    @property
    def extra_column_names(self) -> list[str]:
        return list(self.extra_columns.keys())

    @property
    def drop_duplicates(self) -> bool | list[str]:
        value = self.entity_cfg.get("drop_duplicates")
        if isinstance(value, dict):
            return value.get("columns") or False
        return value or False

    @property
    def check_functional_dependency(self) -> bool:
        return dotget(self.entity_cfg, "check_functional_dependency,drop_duplicates.check_functional_dependency", True)

    @property
    def strict_functional_dependency(self) -> bool:
        return dotget(self.entity_cfg, "strict_functional_dependency,drop_duplicates.strict_functional_dependency", True)

    @property
    def drop_empty_rows(self) -> bool | list[str] | dict[str, Any]:
        return self.entity_cfg.get("drop_empty_rows", False)

    @property
    def unnest(self) -> UnnestConfig | None:
        return UnnestConfig(data=self.entity_cfg, entity_name=self.entity_name) if self.entity_cfg.get("unnest") else None

    @cached_property
    def depends_on(self) -> set[str]:
        """Get set of entities this table depends on."""
        append_sources: set[str] = set()
        for append_cfg in self.append_configs:
            if isinstance(append_cfg.get("source"), str):
                append_sources.add(append_cfg["source"])

        # Collect branch source dependencies for merged entities
        branch_sources: set[str] = set()
        for branch_cfg in self.branches:
            if isinstance(branch_cfg.get("source"), str):
                branch_sources.add(branch_cfg["source"])

        # Collect entities referenced in filters via 'other_entity'
        filter_dependencies: set[str] = set()
        for filter_cfg in self.filters:
            if isinstance(filter_cfg.get("other_entity"), str):
                filter_dependencies.add(filter_cfg["other_entity"])

        return (
            set(self.entity_cfg.get("depends_on", []) or [])
            | ({self.source} if self.source else set())
            | {fk.remote_entity for fk in self.foreign_keys if not fk.defer_dependency}
            | append_sources
            | branch_sources
            | filter_dependencies
        )

    @cached_property
    def referenced_entities(self) -> set[str]:
        """Return all entity names referenced by this configuration."""
        references: set[str] = set()

        if isinstance(self.source, str):
            references.add(self.source)

        explicit_dependencies = self.entity_cfg.get("depends_on", []) or []
        if isinstance(explicit_dependencies, str):
            references.add(explicit_dependencies)
        elif isinstance(explicit_dependencies, (list, tuple, set)):
            references.update(value for value in explicit_dependencies if isinstance(value, str))

        foreign_keys = self.entity_cfg.get("foreign_keys", []) or []
        if isinstance(foreign_keys, dict):
            foreign_keys = [foreign_keys]
        for foreign_key in foreign_keys:
            if isinstance(foreign_key, dict):
                target = foreign_key.get("entity") or foreign_key.get("remote_entity")
                if isinstance(target, str):
                    references.add(target)

        for config_key in ("append", "branches"):
            configs = self.entity_cfg.get(config_key, []) or []
            if isinstance(configs, str):
                references.add(configs)
                continue
            if isinstance(configs, dict):
                configs = [configs]
            if isinstance(configs, (list, tuple)):
                references.update(
                    config["source"] for config in configs if isinstance(config, dict) and isinstance(config.get("source"), str)
                )

        filters = self.entity_cfg.get("filters", []) or []
        if isinstance(filters, dict):
            filters = [filters]
        if isinstance(filters, (list, tuple)):
            for filter_config in filters:
                if isinstance(filter_config, dict):
                    references.update(
                        value for value in (filter_config.get("entity"), filter_config.get("other_entity")) if isinstance(value, str)
                    )

        return references

    @cached_property
    def foreign_keys(self) -> list[ForeignKeyConfig]:
        return [
            ForeignKeyConfig(local_entity=self.entity_name, fk_cfg=fk_data, fk_index=index)
            for index, fk_data in enumerate(self.entity_cfg.get("foreign_keys", []) or [])
        ]

    @property
    def foreign_key_value_sources(self) -> dict[str, str]:
        """Return configured target-model FK value sources without adding project links."""
        value_sources = self.entity_cfg.get("foreign_key_value_sources", {})
        return value_sources if isinstance(value_sources, dict) else {}

    def dependent_entities(self) -> Generator[str, None, None]:
        """Yield names of entities that depend on this entity."""
        for entity_name in sorted(self.entities_cfg):
            entity_cfg = self.entities_cfg[entity_name]
            if entity_name == self.entity_name or not isinstance(entity_cfg, dict):
                continue
            referenced_entities = TableConfig(
                entities_cfg=self.entities_cfg,
                entity_name=entity_name,
                project_options=self.project_options,
            ).referenced_entities
            if self.entity_name in referenced_entities:
                yield entity_name

    @cached_property
    def append_configs(self) -> list[dict[str, Any]]:
        # Parse append configuration for union operations
        value: list[dict[str, Any]] = self.entity_cfg.get("append", []) or []
        if value and isinstance(value, dict):
            value = [value]
        return value

    @cached_property
    def branches(self) -> list[dict[str, Any]]:
        """Get branch configurations for merged parent entities.

        Each branch defines a source entity that contributes rows to the merged parent.
        Returns empty list if entity is not type='merged'.
        """
        if self.type != "merged":
            return []
        value: list[dict[str, Any]] = self.entity_cfg.get("branches", []) or []
        if value and isinstance(value, dict):
            value = [value]
        return value

    @property
    def query(self) -> None | str:
        """Get the SQL query string for fixed data, if applicable."""
        if self.type == "sql":
            if self.sql_query:
                return self.sql_query
        return None

    @property
    def has_append(self) -> bool:
        """Check if entity has append configurations."""
        return bool(self.append_configs)

    @property
    def keys_and_columns(self) -> list[str]:
        """Return configured data columns without adding business keys."""
        return list(self.columns)

    @property
    def identity_columns(self) -> list[str]:
        """Get list of identifier columns (system_id + public_id). Business "keys" from source excluded."""
        return ["system_id"] + ([self.public_id] if self.public_id else [])

    @property
    def values_column_order(self) -> list[str]:
        """Get canonical fixed-value order: system_id, public_id, then configured data columns.

        This defines the expected order for the 'values' field in fixed entities:
        1. system_id (local sequential identity)
        2. public_id (target schema identity, if defined)
        3. columns (data columns, excluding identity columns)

        Returns:
            Ordered list of column names

        Example:
            entity_cfg:
              public_id: sample_type_id
              keys: [type_code]
              columns: [type_name, description]

            Returns: ["system_id", "sample_type_id", "type_name", "description"]
        """
        result: list[str] = []

        # 1. system_id (always first)
        result.append(self.system_id)

        # 2. public_id (if defined)
        if self.public_id:
            result.append(self.public_id)

        # 3. data columns (excluding system_id and public_id to avoid duplicates)
        identity_cols = {self.system_id, self.public_id} if self.public_id else {self.system_id}
        data_cols = [c for c in self.safe_columns if c not in identity_cols]
        result.extend(data_cols)

        return result

    @property
    def unnest_columns(self) -> set[str]:
        """Get set of columns that are pending (e.g., from unnesting)."""
        if not self.unnest:
            return set()

        return {self.unnest.var_name, self.unnest.value_name}

    @property
    def surviving_unnest_columns(self) -> set[str]:
        """Return the columns that remain immediately after unnest."""

        if not self.unnest:
            return set()

        return (set(self.unnest.id_vars) - {self.system_id}) | self.unnest_columns

    @property
    def append_mode(self) -> str:
        return self.entity_cfg.get("append_mode", "all")  # "all" or "distinct"

    @property
    def replacements(self) -> dict[str, dict[Any, Any]]:
        return self.entity_cfg.get("replacements", {}) or {}

    @property
    def filters(self) -> list[dict[str, Any]]:
        return self.entity_cfg.get("filters", []) or []

    @property
    def options(self) -> dict[str, Any]:
        return self.entity_cfg.get("options", {}) or {}

    def is_unnested(self, table: pd.DataFrame) -> bool:
        """Check if the table has been unnested based on the presence of unnest columns."""
        if not self.unnest:
            return False
        return all(col in table.columns for col in self.unnest_columns)

    @property
    def fk_columns(self) -> set[str]:
        """Get set of all foreign key columns."""
        return {col for fk in self.foreign_keys or [] for col in fk.local_keys}

    @cached_property
    def extra_fk_columns(self) -> set[str]:
        """Get foreign key columns that are not configured data columns."""
        extra_columns: set[str] = set()
        for fk in self.foreign_keys:
            extra_columns = extra_columns.union(set(fk.local_keys))
        return self.fk_columns - set(self.keys_and_columns)

    @property
    def keys_columns_and_fks(self) -> list[str]:
        """Return configured data and FK input columns, excluding pending unnest outputs."""
        data_columns: list[str] = self.keys_and_columns
        columns = data_columns + unique(list(x for x in self.fk_columns if x not in data_columns and x not in self.unnest_columns))
        if self.unnest:
            columns.extend(self.unnest.id_vars)
        return unique(columns)

    def get_columns(self, include_fks: bool = True, include_extra: bool = True, include_unnest: bool = True) -> list[str]:
        """Return configured and generated output columns based on inclusion criteria."""
        cols: list[str] = [self.system_id]
        cols.extend(self.columns)
        if include_fks:
            cols.extend(list(self.fk_columns))
        if include_extra:
            cols.extend(list(self.extra_columns.keys()))
        if include_unnest and self.unnest:
            cols.extend(self.unnest.id_vars)
            cols.extend([self.unnest.var_name, self.unnest.value_name])
        return unique(cols)

    def drop_fk_columns(self, table: pd.DataFrame) -> pd.DataFrame:
        """Drop foreign key columns used for linking that are no longer needed after linking. Keep if in columns list."""
        columns: list[str] = self.columns or []
        foreign_keys: list[ForeignKeyConfig] = self.foreign_keys or []
        fk_columns: set[str] = set()
        for fk in foreign_keys:
            local_keys: list[str] = fk.local_keys or []
            fk_columns.update(key for key in local_keys if key not in columns)
        if fk_columns:
            table = table.drop(columns=fk_columns, errors="ignore")
        return table

    def add_system_id_column(self, table: pd.DataFrame) -> pd.DataFrame:
        """Add 'system_id' column with auto-incrementing values if not already present.
        Returns:
            pd.DataFrame: DataFrame with 'system_id' column added if it was missing.
        Note: In the new identity model, system_id is always named 'system_id' and contains
        local sequence numbers (1, 2, 3...). The public_id column (if present) contains
        target system identifiers and is used for FK column naming.
        """
        system_id_col: str = self.system_id

        if system_id_col and system_id_col not in table.columns:
            # Add auto-incrementing system_id
            table = table.reset_index(drop=True).copy()
            table[system_id_col] = range(1, len(table) + 1)

        return table

    def add_public_id_column(self, table: pd.DataFrame) -> pd.DataFrame:
        """Add public_id column with None values if not already present.

        For entities with append configurations, the public_id column is excluded
        from append source extractions and added after concatenation.
        This allows the entity to have a proper public_id column structure
        even when building from heterogeneous sources.

        Returns:
            pd.DataFrame: DataFrame with public_id column added if it was missing.
        """
        public_id_col: str = self.public_id

        if public_id_col and public_id_col not in table.columns:
            # Add public_id column initialized to None
            table = table.copy()
            table[public_id_col] = None

        return table

    def apply_column_renaming(self, table: pd.DataFrame, parent_columns: list[str] | None = None) -> pd.DataFrame:
        """Apply column renaming based on align_by_position or column_mapping.

        This is used for append items to rename columns from the source entity
        to match the parent entity's column names.

        Args:
            table: DataFrame to rename
            parent_columns: Parent entity's column names (required for align_by_position)

        Supports two strategies:
        1. align_by_position: Rename columns by position to match parent's columns
        2. column_mapping: Explicit mapping {source_col: target_col}

        Returns:
            pd.DataFrame: DataFrame with renamed columns
        """
        align_by_position: bool = self.entity_cfg.get("align_by_position", False)
        column_mapping: dict[str, str] | None = self.entity_cfg.get("column_mapping")

        if not align_by_position and not column_mapping:
            return table

        table = table.copy()

        if align_by_position:
            if not parent_columns:
                raise ValueError(f"parent_columns required for align_by_position in {self.entity_name}")

            # Position-based renaming: map current columns to parent's columns by position
            current_columns: list[str] = list(table.columns)

            # Filter out system_id and identity/public_id columns from both lists for alignment.
            # For source-based append, the source entity may have a different public_id than the target.
            system_id_col: str = self.system_id
            target_public_id_col: str = self.public_id
            source_public_id_col: str = self.get_source_public_id()

            parent_exclude_cols: set[str] = {system_id_col}
            current_exclude_cols: set[str] = {system_id_col}

            if target_public_id_col:
                parent_exclude_cols.add(target_public_id_col)
                current_exclude_cols.add(target_public_id_col)

            if source_public_id_col:
                current_exclude_cols.add(source_public_id_col)

            parent_cols_filtered: list[str] = [c for c in parent_columns if c not in parent_exclude_cols]
            current_cols_filtered: list[str] = [c for c in current_columns if c not in current_exclude_cols]

            if len(parent_cols_filtered) != len(current_cols_filtered):
                raise ValueError(
                    f"Column count mismatch for align_by_position in {self.entity_name}: "
                    f"parent has {len(parent_cols_filtered)} columns {parent_cols_filtered}, "
                    f"append has {len(current_cols_filtered)} columns {current_cols_filtered}"
                )

            # Create rename mapping
            rename_map: dict[str, str] = dict(zip(current_cols_filtered, parent_cols_filtered))
            table = table.rename(columns=rename_map)

        elif column_mapping:
            # Explicit column mapping
            missing_cols: set[str] = set(column_mapping.keys()) - set(table.columns)
            if missing_cols:
                raise ValueError(f"Columns specified in column_mapping not found in {self.entity_name}: {missing_cols}")
            table = table.rename(columns=column_mapping)

        return table

    def get_source_public_id(self) -> str:
        """Get the public_id of the source entity, if this config references one."""
        source_entity: str | None = self.source
        if not source_entity or source_entity not in self.entities_cfg:
            return ""
        source_cfg = self.entities_cfg[source_entity] or {}
        return source_cfg.get("public_id") or ""

    def is_drop_duplicate_dependent_on_unnesting(self) -> bool:
        """Check if `drop_duplicates` is dependent on columns created during unnesting."""
        if not self.drop_duplicates or not self.unnest:
            return False
        if isinstance(self.drop_duplicates, list):
            return any(col in self.unnest_columns for col in self.drop_duplicates)
        return False

    def create_append_config(self, append_data: dict[str, Any]) -> dict[str, Any]:
        """Create a merged configuration for an append item, inheriting parent properties.

        Special handling:
        - Source-based append (when 'source' is present) blocks inheritance of loader-driving fields
        - Filters out public_id from columns list (will be added after concatenation)
        - Inherits most properties except foreign_keys, unnest, append, append_mode, depends_on
        - Passes through align_by_position and column_mapping from append item
        - When using align_by_position or column_mapping with entity source, columns come from source entity
        """
        merged: dict[str, Any] = {}
        non_inheritable_keys: set[str] = {"foreign_keys", "unnest", "append", "append_mode", "depends_on"}
        append_only_keys: set[str] = {"align_by_position", "column_mapping"}  # Don't inherit from parent
        all_keys: set[str] = set(self.entity_cfg.keys()) | set(append_data.keys())
        special_conversions = {
            "keys": lambda v: list(v) if isinstance(v, set) else v,
        }

        # Check if we're using column renaming with entity source
        has_source: bool = "source" in append_data and append_data["source"] is not None
        has_align: bool = append_data.get("align_by_position", False)
        has_mapping: bool = "column_mapping" in append_data
        use_source_columns: bool = has_source and (has_align or has_mapping) and "columns" not in append_data
        use_source_keys: bool = has_source and (has_align or has_mapping) and "keys" not in append_data

        # Source-based append shouldn't inherit loader-related fields from parent
        if has_source:
            non_inheritable_keys |= {"type", "values", "query", "data_source", "sql"}

        for key in all_keys:

            if key in non_inheritable_keys:
                continue

            # For append-only keys, only use value from append_data, don't inherit
            if key in append_only_keys:
                if key in append_data:
                    merged[key] = append_data[key]
                continue

            # When using column renaming with entity source and no explicit columns/keys,
            # get them from the source entity instead of parent
            if (key == "columns" and use_source_columns) or (key == "keys" and use_source_keys):
                source_entity: str | None = append_data.get("source")
                if source_entity and source_entity in self.entities_cfg:
                    source_value: list[Any] = self.entities_cfg[source_entity].get(key, [])
                    if source_value:
                        merged[key] = source_value
                    continue

            value = append_data[key] if key in append_data else self.entity_cfg[key]

            if key in special_conversions and value:
                value = special_conversions[key](value)

            merged[key] = value

        # Filter out public_id from inherited columns for append sources.
        # The public_id column is added after concatenation with None values,
        # so inherited parent columns must not extract it from the append source.
        # Columns declared explicitly on the append item are kept as-is: they
        # name the source fields to extract, and add_public_id_column preserves
        # values that are already present.
        if "columns" in merged and "columns" not in append_data and self.public_id:
            columns = merged["columns"]
            if isinstance(columns, list) and self.public_id in columns:
                merged["columns"] = [col for col in columns if col != self.public_id]

        return merged

    def get_target_facing_foreign_key_targets(self) -> set[str]:
        """Return FK target entities that contribute to target-facing output."""

        if self.unnest:
            targets: list[str] = []
            available_columns: set[str] = set(self.surviving_unnest_columns)
            for foreign_key in self.foreign_keys:
                local_keys: set[str] = set(foreign_key.local_keys)
                if not local_keys.issubset(available_columns):
                    continue

                targets.append(foreign_key.remote_entity)
                # Add FK remote extra columns to available columns for subsequent FKs in case of chaining
                available_columns.update(foreign_key.resolved_extra_columns().values())
            return set(targets)

        return {foreign_key.remote_entity for foreign_key in self.foreign_keys if foreign_key.remote_entity}

    def get_missing_unnest_foreign_key_local_keys(self, remote_entity: str) -> set[str]:
        """Return local FK keys for a target that are unavailable after unnest."""
        if not self.unnest:
            return set()

        missing_keys: set[str] = set()
        available_columns: set[str] = set(self.surviving_unnest_columns)
        for foreign_key in self.foreign_keys:
            local_keys: set[str] = set(foreign_key.local_keys)
            unavailable_keys: set[str] = local_keys - available_columns
            if foreign_key.remote_entity == remote_entity:
                missing_keys.update(unavailable_keys)

            if not unavailable_keys:
                available_columns.update(foreign_key.resolved_extra_columns().values())

        return missing_keys

    def get_target_facing_columns(self) -> list[str]:
        """Return the columns this entity presents to a target model.

        Contract in v1:
        - without unnest: includes explicit `columns`, `public_id`,
        configured `extra_columns`, and generated FK-facing columns
        - with unnest: first collapse the current table shape the same way `pd.melt`
        does, so only surviving `id_vars`, `var_name`, and `value_name` count as
        direct outputs from that stage
        - with unnest: FK-generated columns only count if the FK local keys still
        exist after unnest, allowing the post-unnest relink pass to recreate them
        - append branches do not widen the target-facing schema; they must conform
        to the parent entity's output contract rather than add new columns

        It intentionally excludes the internal `system_id` column unless it is exposed
        explicitly through some other target-facing mechanism.
        """

        target_columns: list[str] = []

        if self.unnest:
            target_columns.extend(sorted(self.surviving_unnest_columns))
        else:
            system_id: str = self.system_id
            target_columns.extend(column for column in self.safe_columns if column != system_id)
            target_columns.extend(self.extra_column_names)

        if self.public_id:
            target_columns.append(self.public_id)

        for foreign_key in self.foreign_keys:
            if self.unnest and not set(foreign_key.local_keys).issubset(target_columns):
                continue

            remote_cfg: TableConfig = TableConfig(entities_cfg=self.entities_cfg, entity_name=foreign_key.remote_entity)
            target_columns.append(remote_cfg.public_id)

            target_columns.extend(foreign_key.resolved_extra_columns().values())

        return unique([column for column in target_columns if column])

    def get_sub_table_configs(self) -> Generator[Self | "TableConfig", Any, None]:
        """Yield a sequence of resolved TableConfig objects.

        Each item originates from the base entity and its append configurations,
        or from branch sources for merged entities.

        For standard/append entities:
            Yields self first (the base configuration), then creates and yields
            a TableConfig for each append item, if any, with inherited properties.

        For merged entities:
            Yields one TableConfig per branch source (no base config).
            Each branch config references the source entity and includes metadata
            for FK propagation and branch discriminator.

        This allows the shapeshifter to treat the base table and append items
        (or branch sources) uniformly through the same processing pipeline.

        Yields:
            TableConfig: For standard entities: base config first, then one per append item.
                        For merged entities: one per branch source.
        """
        # Handle merged entities differently - they have no base data, only branch sources
        if self.type == "merged":
            for idx, branch_data in enumerate(self.branches):
                branch_name: str = branch_data.get("name", f"branch_{idx}")
                branch_source: str | None = branch_data.get("source")

                # Skip if source is not defined (validation should catch this)
                if not branch_source:
                    continue

                branch_keys: list[str] = branch_data.get("keys", [])

                # Create a temporary config for this branch that references the source entity
                branch_entity_name: str = f"{self.entity_name}__branch_{branch_name}"

                # Get the source entity's configuration
                source_cfg: dict[str, Any] = self.entities_cfg.get(branch_source, {})

                # Include the source entity's system_id column so process_merged_branch
                # can use it as the FK value for this branch's rows.
                source_system_id: str = source_cfg.get("system_id", "system_id")

                # Create branch config that includes metadata for processing.
                # Deliberately omit type/data_source/query so resolve_loader returns None
                # and resolve_source falls through to table_store (source already processed).
                branch_cfg: dict[str, Any] = {
                    "source": branch_source,  # Reference to actual source entity in table_store
                    "columns": ([source_system_id] + source_cfg.get("columns", [])) if source_system_id else source_cfg.get("columns", []),
                    # Branch-specific metadata for processor
                    "_branch_name": branch_name,  # Used for discriminator column
                    "_branch_keys": branch_keys,  # Used for validation
                    "_merged_entity": self.entity_name,  # Back-reference to merged entity
                }

                self.entities_cfg[branch_entity_name] = branch_cfg
                yield TableConfig(entities_cfg=self.entities_cfg, entity_name=branch_entity_name)
                del self.entities_cfg[branch_entity_name]
        else:
            # Standard/append entity processing
            yield self

            for idx, append_data in enumerate(self.append_configs):
                append_entity_name: str = f"{self.entity_name}__append_{idx}"
                self.entities_cfg[append_entity_name] = self.create_append_config(append_data)
                inherited_extra_columns = (
                    frozenset(self.extra_columns) if append_data.get("source") and "extra_columns" not in append_data else frozenset()
                )
                yield TableConfig(
                    entities_cfg=self.entities_cfg,
                    entity_name=append_entity_name,
                    project_options=self.project_options,
                    inherited_extra_columns=inherited_extra_columns,
                    inherited_trim_strings=self.trim_strings,
                    is_append_item=True,
                )
                del self.entities_cfg[append_entity_name]

    def get_key_columns(self) -> set[str]:
        """Get all key columns including system_id and public_id."""
        key_columns: set[str] = set(self.keys or [])
        if self.system_id:
            key_columns.add(self.system_id)
        if self.public_id:
            key_columns.add(self.public_id)
        return key_columns

    def hash(self) -> str:
        """Compute a hash of the metadata for change detection."""
        metadata_str = str(sorted(self.entity_cfg.items()))
        return xxhash.xxh64(metadata_str.encode()).hexdigest()


class Metadata:
    """Configuration metadata. Read-Only. Wraps metadata section from configuration."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        """Initialize metadata from configuration data."""
        self.data: dict[str, Any] = data or {}

    @property
    def name(self) -> str:
        """Configuration name."""
        return self.data.get("name", "Unnamed Configuration")

    @property
    def description(self) -> str:
        """Configuration description."""
        return self.data.get("description", "")

    @property
    def version(self) -> str:
        """Configuration version."""
        return self.data.get("version", "1.0.0")

    @property
    def default_entity(self) -> str | None:
        """Configuration version."""
        return self.data.get("default_entity")  # e.g. "survey"

    @property
    def target_model(self) -> dict[str, Any] | None:
        return self.data.get("target_model")


class ShapeShiftProject:
    """Project configuration for database tables. Read-Only. Wraps overall project configuration."""

    def __init__(self, *, cfg: dict[str, dict[str, Any]], filename: str | None = None, file_roots: tuple[Path, ...] | None = None) -> None:

        if "entities" not in cfg or not isinstance(cfg["entities"], dict):
            raise ValueError("Invalid project configuration: 'entities' section is missing or not a dictionary.")

        self.cfg: dict[str, dict[str, Any]] = cfg
        self.filename: str = filename or "in-memory-config.yml"
        # Folders that loaders may read from. None means no limit, as in the command-line tool.
        self.file_roots: tuple[Path, ...] | None = file_roots

    @cached_property
    def tables(self) -> dict[str, TableConfig]:
        return {key: TableConfig(entities_cfg=self.entities, entity_name=key, project_options=self.options) for key in self.entities.keys()}

    @property
    def metadata(self) -> Metadata:
        """Get configuration metadata."""
        return Metadata(self.cfg.get("metadata", {}))

    @property
    def entities(self) -> dict[str, dict[str, Any]]:
        return self.cfg.get("entities", {}) or {}

    @property
    def options(self) -> dict[str, Any]:
        return self.cfg.get("options", {}) or {}

    @property
    def data_sources(self) -> dict[str, dict[str, Any]]:
        return self.options.get("data_sources", {}) or {}

    @property
    def translations(self) -> dict[str, dict[str, str]]:
        return self.options.get("translations", {}) or {}

    @property
    def mappings(self) -> dict[str, dict[str, str]]:
        return self.options.get("mappings", {}) or {}

    @property
    def ingesters(self) -> dict[str, dict[str, Any]]:
        """Get ingester configurations from project options."""
        return self.options.get("ingesters", {}) or {}

    @cached_property
    def layout_options(self) -> LayoutOptions:
        """Get layout options for dependency graph visualization."""
        layout_data = self.options.get("layout", {})
        return LayoutOptions(layout_data)

    @cached_property
    def task_list(self) -> TaskList:
        """Get task list configuration for entity progress tracking."""
        task_data = self.cfg.get("task_list", {})
        return TaskList(task_data)

    def get_ingester_config(self, ingester_name: str) -> dict[str, Any] | None:
        """Get configuration for a specific ingester."""
        return self.ingesters.get(ingester_name)

    def get_table(self, entity_name: str) -> "TableConfig":
        if entity_name not in self.tables:
            raise KeyError(f"Table 'entities.{entity_name}' not found in configuration")
        return self.tables[entity_name]

    def has_table(self, entity_name: str) -> bool:
        return entity_name in self.tables

    def get_data_source(self, name: str) -> "DataSourceConfig":
        if name not in self.data_sources:
            raise ValueError(f"Data source 'options.data_sources.{name}' not found in configuration")
        raw = self.data_sources[name]
        if not isinstance(raw, dict):
            raise TypeError(f"Data source 'options.data_sources.{name}' is a string reference ('{raw}'), not an inline configuration")
        return DataSourceConfig(cfg=raw, name=name)

    def clone(self) -> "ShapeShiftProject":
        """Create a deep copy of the ShapeShiftProject."""
        return ShapeShiftProject(cfg=copy.deepcopy(self.cfg), filename=self.filename, file_roots=self.file_roots)

    def resolve(self, strict: bool = False, **context) -> "ShapeShiftProject":
        """Resolve and return a new ShapeShiftProject instance."""
        return ShapeShiftProject(
            cfg=resolve_directives(
                self.cfg,
                env_filename=dotget(context, "env_filename, env_file"),
                env_prefix=dotget(context, "env_prefix"),
                runtime_root=dotget(context, "runtime_root, application_root"),
                application_root_env_var=dotget(context, "application_root_env_var", "APPLICATION_ROOT"),
                source_path=dotget(context, "filename, file_path") or self.filename,
                allowed_roots=tuple(context.get("allowed_roots", ())),
                allowed_vars=context.get("allowed_vars"),
                inplace=False,
                strict=strict,
            ),
            filename=context.get("filename") or self.filename,
            file_roots=self.file_roots,
        )

    def is_resolved(self) -> bool:
        """Check if the configuration has any unresolved references."""
        return not find_unresolved_directives(self.cfg)

    def unresolved_directives(self) -> list[str]:
        """Check if the configuration has any unresolved references."""
        return find_unresolved_directives(self.cfg)

    @cached_property
    def table_names(self) -> list[str]:
        return list(self.tables.keys())

    def get_sorted_columns(self, entity_name: str) -> list[str]:
        """Return a list of columns with system_id and FK columns first, then other columns.

        FK columns are named after the parent entity's public_id.
        """
        table: TableConfig = self.get_table(entity_name)
        # Start with system_id and public_id, then add FK columns (named after parent's public_id)
        cols_to_move: list[str] = (
            [table.system_id]
            + ([table.public_id] if table.public_id else [])
            + [self.get_table(fk.remote_entity).public_id for fk in table.foreign_keys]
        )
        existing_cols_to_move: list[str] = [col for col in cols_to_move if col in table.columns]
        other_cols: list[str] = [col for col in table.columns if col not in existing_cols_to_move]
        new_column_order: list[str] = existing_cols_to_move + sorted(other_cols)
        return unique(new_column_order)

    def reorder_columns(self, table_cfg: str | TableConfig, table: pd.DataFrame) -> pd.DataFrame:
        """Reorder columns in the DataFrame to have system_id, public_id, FK columns, extra columns, then others.

        Returns:
            pd.DataFrame: DataFrame with columns reordered.

        FK columns are named after the parent entity's public_id.
        """
        if isinstance(table_cfg, str):
            table_cfg = self.get_table(entity_name=table_cfg)

        # Build ordered list: system_id (if present), public_id, FK columns (parent's public_id), extra columns
        cols_to_move: list[str] = []

        # Add system_id if present in dataframe
        if "system_id" in table.columns:
            cols_to_move.append("system_id")

        # Add entity's own public_id
        if table_cfg.public_id:
            cols_to_move.append(table_cfg.public_id)

        # Add FK columns (use parent's public_id)
        cols_to_move.extend(self.get_table(fk.remote_entity).public_id for fk in table_cfg.foreign_keys)

        # Add extra columns
        cols_to_move.extend(table_cfg.extra_column_names)

        # Remove duplicates while preserving order
        existing_cols_to_move: list[str] = []
        seen: set[str] = set()
        for col in cols_to_move:
            if col in table.columns and col not in seen:
                existing_cols_to_move.append(col)
                seen.add(col)

        configured_columns: list[str] = [
            column for column in table_cfg.safe_columns if column in table.columns and column not in existing_cols_to_move
        ]
        selected_columns: set[str] = set(existing_cols_to_move) | set(configured_columns)
        other_cols: list[str] = [col for col in table.columns if col not in selected_columns]
        new_column_order: list[str] = existing_cols_to_move + configured_columns + other_cols
        table = table[new_column_order]
        return table

    @staticmethod
    def from_file(
        filename: str,
        env_file: str | None = ".env",
        env_prefix: str = "SHAPE_SHIFTER",
        runtime_root: str | Path | None = None,
        application_root_env_var: str = "APPLICATION_ROOT",
    ) -> "ShapeShiftProject":
        """Load ShapeShiftProject from a YAML project file."""

        data: dict[str, Any] = load_resolved_yaml(
            source=filename,
            env_filename=env_file,
            env_prefix=env_prefix,
            runtime_root=runtime_root,
            application_root_env_var=application_root_env_var,
        )

        return ShapeShiftProject(cfg=data, filename=filename)

    @staticmethod
    def from_source(source: "ShapeShiftProject | str | None") -> "ShapeShiftProject":
        """Resolve and return the ShapeShiftProject for the given project name."""

        if isinstance(source, ShapeShiftProject):
            return source

        if isinstance(source, str):
            if is_yaml_file(source, raise_if_missing=False):
                return ShapeShiftProject.from_file(source)

        raise ValueError("ShapeShiftProject source must be a ShapeShiftProject instance or a valid project file path")
        # return ShapeShiftProject.from_context(source)

    # @staticmethod
    # def from_context(source: str | None) -> "ShapeShiftProject":
    #     """Resolve and return the ShapeShiftProject for the given context name."""

    #     context: str = source or "default"

    #     logger.warning(f"[deprecation warning] Resolving ShapeShiftProject from global context '{context}'")

    #     provider: ConfigProvider = get_config_provider()

    #     if not provider.is_configured(context):
    #         raise ValueError(f"Failed to resolve ShapeShiftProject for context '{context}'")

    #     if context == "default":
    #         logger.warning("Using configuration from default context")

    #     config = ShapeShiftProject(cfg=provider.get_config(context).data)

    #     return config

    def resolve_target_entities(self, target_entities: set[str] | None = None) -> set[str]:
        """Resolve target entities including all dependencies. If no target entities are provided, return all entities in the project."""
        if target_entities:
            all_required: set[str] = set()
            for entity in target_entities:
                all_required.update(self.get_required_entities(entity))
            return all_required
        return set(self.tables.keys())

    def get_required_entities(self, entity_name: str) -> set[str]:
        """Get all entities required to process the given entity (including the entity itself)."""
        required_entities: set[str] = {entity_name}
        unprocessed: list[str] = [entity_name]

        while unprocessed:
            current: str = unprocessed.pop()
            if current not in self.tables:
                continue
            for dep in self.get_table(entity_name=current).depends_on:
                if dep in required_entities:
                    continue
                required_entities.add(dep)
                unprocessed.append(dep)

        return required_entities


class DataSourceConfig:
    """Configuration for data sources."""

    def __init__(self, *, cfg: None | dict[str, Any], name: str) -> None:
        self.name: str = name
        self.data_source_cfg: dict[str, Any] = cfg or {}

    @property
    def driver(self) -> str:
        return self.data_source_cfg.get("driver", "")

    @property
    def options(self) -> dict[str, Any]:
        return self.data_source_cfg.get("options", {})
