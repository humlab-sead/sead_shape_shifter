"""Specifications for validating entity configurations."""

import re
from typing import Any, ClassVar

import pandas as pd

from src.business_keys import is_missing_key_value, is_provider_bound
from src.model import TableConfig
from src.transforms.dsl import FormulaEngine, extract_column_references
from src.transforms.extra_columns import EscapedEqualsStrategy, ExtraColumnEvaluator, FormulaStrategy, InterpolationStrategy
from src.transforms.filter import Filters, normalize_filter_stage
from src.types.fixed_entity_types import (
    FixedEntityColumnTypeDeclarationError,
    FixedEntityTypeConvention,
    FixedEntityTypeConventionDeclarationError,
    build_fixed_entity_full_columns,
    find_duplicate_fixed_entity_columns,
    is_valid_fixed_entity_value,
    normalize_fixed_entity_column_types,
    normalize_fixed_entity_type_conventions,
    resolve_fixed_entity_runtime_type,
)
from src.utility import Registry, dotget

from .base import ProjectSpecification


class EntitySpecificationRegistry(Registry[type[ProjectSpecification]]):
    """Registry for field validators."""

    items: dict[str, type[ProjectSpecification]] = {}


class EntityTypeSpecificationRegistry(Registry[type[ProjectSpecification]]):
    """Registry for entity type validators."""

    items: dict[str, type[ProjectSpecification]] = {}


ENTITY_SPECIFICATION = EntitySpecificationRegistry()
ENTITY_TYPE_SPECIFICATION = EntityTypeSpecificationRegistry()


@ENTITY_TYPE_SPECIFICATION.register(key="other")
class EntityFieldsBaseSpecification(ProjectSpecification):
    """Validates that fields are present for a single entity."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that fields are for the entity."""
        self.clear()

        for field in ["keys", "columns"]:
            self.check_fields(entity_name, [field], "exists/E")
            if self.field_exists(f"entities.{entity_name}.{field}"):
                self.check_fields(entity_name, [field], "is_string_list/E")

        self.check_fields(entity_name, ["keys"], "keys_subset_of_columns/E")

        self.check_fields(entity_name, ["type"], "exists/E")
        if self.field_exists(f"entities.{entity_name}.type"):
            self.check_fields(entity_name, ["type"], "of_type/E", expected_types=(str,))

        return not self.has_errors()


@ENTITY_TYPE_SPECIFICATION.register(key="entity")
class DataEntityFieldsSpecification(EntityFieldsBaseSpecification):
    """Validates that fields are present for a data entity."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that fields are for the data entity."""
        super().is_satisfied_by(entity_name=entity_name, **kwargs)
        self.check_fields(
            entity_name,
            ["data_source", "query"],
            "is_absent/E",
            message="Non-sql data entities should not have data_source or query fields",
        )
        return not self.has_errors()


@ENTITY_TYPE_SPECIFICATION.register(key="fixed")
class FixedEntityFieldsSpecification(DataEntityFieldsSpecification):

    def _validate_column_types(
        self,
        entity_name: str,
        values: list[Any],
        columns: list[str],
        public_id: str,
        column_types: dict[str, str],
        conventions: list[FixedEntityTypeConvention],
    ) -> None:
        """Validate that fixed-entity values match declared or inferred backend types."""
        full_columns = build_fixed_entity_full_columns(columns, public_id)

        for row_idx, row in enumerate(values):
            row_columns = columns if len(row) == len(columns) else full_columns

            for col_idx, value in enumerate(row):
                col_name = row_columns[col_idx]
                expected_type_name = resolve_fixed_entity_runtime_type(col_name, column_types, conventions)

                if value is None or expected_type_name is None:
                    continue

                if not is_valid_fixed_entity_value(value, expected_type_name):
                    self.add_error(
                        (
                            f"Column '{col_name}' (row {row_idx}) has value '{value}' "
                            f"(type {type(value).__name__}), expected {expected_type_name} or null"
                        ),
                        entity=entity_name,
                        field="values",
                        column=col_name,
                    )

    def _validate_key_values(self, entity_name: str, keys: list[str], values: list[Any], columns: list[str], public_id: str) -> None:
        """Report business key columns that have a missing value in the inline rows.

        A row is either data-only (it matches ``columns``) or a full row that starts with the
        managed ``system_id`` and ``public_id``. A missing key value is an error for a project
        bound to a data provider and a warning for an unbound project. The managed identity
        columns are not checked: ``public_id`` is filled in later from the mapping.
        """
        full_columns: list[str] = build_fixed_entity_full_columns(columns, public_id)
        managed_columns: set[str] = {"system_id", public_id}
        bound: bool = is_provider_bound(self.project_cfg.get("metadata"))

        for key in keys:
            if key in managed_columns:
                continue
            missing_rows: list[int] = []
            for row_idx, row in enumerate(values):
                row_columns: list[str] = columns if len(row) == len(columns) else full_columns
                if key in row_columns and is_missing_key_value(row[row_columns.index(key)]):
                    missing_rows.append(row_idx)
            if not missing_rows:
                continue

            message: str = (
                f"Fixed entity '{entity_name}': business key '{key}' has a missing or blank value in {len(missing_rows)} row(s) "
                f"of 'values', first at row {missing_rows[0]}. Fill in the source value, or choose keys that are always populated."
            )
            report = self.add_error if bound else self.add_warning
            report(message, entity=entity_name, field="values", column=key)

    def _validate_fixed_duplicate_columns(self, entity_name: str, entity_cfg: dict[str, Any]) -> None:
        """Check that a fixed entity does not declare the same column twice.

        ``TableConfig.safe_columns`` removes duplicates silently, which can hide the
        mistake until a later row-width error. Report the raw duplicates instead.
        """
        raw_columns: Any = entity_cfg.get("columns")
        if not isinstance(raw_columns, list):
            return

        declared_columns: list[str] = [column for column in raw_columns if isinstance(column, str)]
        duplicates: list[str] = find_duplicate_fixed_entity_columns(declared_columns)
        if duplicates:
            self.add_error(
                f"Fixed data entity '{entity_name}' declares duplicate columns: {', '.join(duplicates)}. "
                "Column names in 'columns' must be unique.",
                entity=entity_name,
                field="columns",
                code="DUPLICATE_COLUMNS",
            )

    def _validate_fixed_schema_keys(
        self,
        entity_name: str,
        entity_cfg: dict[str, Any],
        public_id: str,
    ) -> None:
        """Check that fixed business keys belong to the fixed schema.

        The fixed schema is the managed identity columns plus ``columns``. A key that is
        produced only by ``extra_columns``, a foreign key, or ``unnest`` is part of the
        generic producer set, but it has no positional slot in fixed rows, so the entity
        cannot address it during a values round-trip. Such keys are reported here. Keys
        that no producer creates are reported by the shared keys field rule instead.
        """
        raw_columns: Any = entity_cfg.get("columns")
        if not isinstance(raw_columns, list):
            return

        declared_columns: list[str] = [column for column in raw_columns if isinstance(column, str)]

        raw_keys: Any = entity_cfg.get("keys")
        if not isinstance(raw_keys, list):
            return

        keys: list[str] = [key for key in raw_keys if isinstance(key, str)]
        if not keys:
            return

        full_columns: list[str] = build_fixed_entity_full_columns(declared_columns, public_id)
        produced_columns: set[str] = self.get_entity_columns(entity_name)
        keys_outside_schema: list[str] = [key for key in keys if key not in full_columns and key in produced_columns]

        if keys_outside_schema:
            self.add_error(
                f"Fixed data entity '{entity_name}' uses business key(s) {sorted(keys_outside_schema)} "
                "that are not part of the fixed schema (managed identity columns plus 'columns'). "
                "A key produced only by extra_columns, a foreign key, or unnest cannot be addressed in fixed rows. "
                f"Expected positional column order: {full_columns}",
                entity=entity_name,
                field="keys",
                code="KEY_OUTSIDE_FIXED_SCHEMA",
            )

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that fields are for the fixed entity."""
        super().is_satisfied_by(entity_name=entity_name, **kwargs)

        table: TableConfig = self.get_entity(entity_name)

        if table.type != "fixed":
            self.add_error(f"Entity '{entity_name}' is not of type 'fixed'", entity=entity_name, field="type")

        # Validate required identity fields
        entity_cfg = self.get_entity_cfg(entity_name)

        # Check for public_id (required for fixed entities)
        public_id = entity_cfg.get("public_id") or entity_cfg.get("surrogate_id")
        if not public_id:
            self.add_error(f"Entity '{entity_name}': Field 'public_id' is required but missing.", entity=entity_name, field="public_id")
            return not self.has_errors()  # Can't proceed without public_id

        # Note: system_id is always "system_id" (standardized name, auto-generated)

        self._validate_fixed_duplicate_columns(entity_name, entity_cfg)
        self._validate_fixed_schema_keys(entity_name, entity_cfg, public_id)

        # A fixed entity can be populated entirely by its append branches. In that
        # case explicit values are optional, so only require them (and warn when they
        # are empty) for fixed entities that do not use append.
        values_provided: bool = self.field_exists(f"entities.{entity_name}.values")

        if not table.has_append:
            self.check_fields(entity_name, ["values"], "exists/E")
            # warn if values is empty since fixed entities are expected to have data
            self.check_fields(entity_name, ["values"], "not_empty/W")

        self.check_fields(entity_name, ["type"], "has_value/E", expected_value="fixed")
        self.check_fields(entity_name, ["source", "data_source", "query"], "is_empty/W")

        # Validate the declared type when values are provided, or when they are
        # required because the entity has no append branches.
        if values_provided or not table.has_append:
            self.check_fields(entity_name, ["values"], "of_type/E", expected_types=(list,))

        columns: list[str] = table.safe_columns
        raw_values: list[Any] | None = table.values if isinstance(table.values, list) else None
        dict_rows = raw_values is not None and len(raw_values) > 0 and all(isinstance(row, dict) for row in raw_values)
        values: list[Any] = raw_values if dict_rows and raw_values is not None else table.safe_values

        # `column_types` may name the identity columns even when `columns` does not list them. Entities with
        # `append` do not keep unlisted identity values, so their types must name configured columns only.
        typed_columns: list[str] = columns if table.has_append or not columns else build_fixed_entity_full_columns(columns, public_id)
        try:
            column_types = normalize_fixed_entity_column_types(entity_name, typed_columns, table.column_types)
        except FixedEntityColumnTypeDeclarationError as exc:
            self.add_error(str(exc), entity=entity_name, field="column_types")
            return not self.has_errors()

        try:
            conventions = normalize_fixed_entity_type_conventions(self.project_cfg.get("options", {}))
        except FixedEntityTypeConventionDeclarationError as exc:
            self.add_error(str(exc), entity=entity_name, field="options.fixed_entity_types")
            return not self.has_errors()

        if dict_rows:
            row_keys = set().union(*(row.keys() for row in raw_values)) if raw_values else set()
            missing_columns = set(columns) - row_keys
            if missing_columns:
                full_columns = build_fixed_entity_full_columns(columns, public_id)
                self.add_error(
                    f"Fixed data entity '{entity_name}' has externally loaded rows missing columns {sorted(missing_columns)}. "
                    f"Expected positional column order: {full_columns}",
                    entity=entity_name,
                    field="values",
                )
                return not self.has_errors()
        elif not all(isinstance(row, list) for row in values):
            self.add_error(f"Fixed data entity '{entity_name}' must have values as a list of lists", entity=entity_name, field="values")

        # Check for empty columns with non-empty values (mixed format error)
        if not columns and values:
            self.add_error(
                f"Fixed data entity '{entity_name}' has values but no columns defined. "
                f"Either specify column names in 'columns' field or use dict-style values.",
                entity=entity_name,
                field="columns",
            )
            return not self.has_errors()  # Cannot proceed with further validation

        # Validate values array length
        # Two valid formats:
        # 1. Old format: values match columns exactly (backward compatibility)
        # 2. New format: values include identity columns (system_id, public_id)
        #    Using set union elegantly deduplicates if identity columns are mistakenly in columns
        shape_is_valid = True
        if values and not dict_rows:
            full_columns = build_fixed_entity_full_columns(columns, public_id)
            expected_with_identity: int = len(full_columns)
            expected_without_identity: int = len(columns)
            values_length: int = len(values[0]) if values else 0

            # Check all rows have consistent length
            if not all(len(row) == values_length for row in values):
                shape_is_valid = False
                self.add_error(
                    f"Fixed data entity '{entity_name}' has inconsistent row lengths in values. "
                    f"Expected positional column order: {full_columns}",
                    entity=entity_name,
                    field="values",
                )
            # Accept either old format (data only) or new format (with identity columns)
            elif values_length not in (expected_without_identity, expected_with_identity):
                shape_is_valid = False
                self.add_error(
                    f"Fixed data entity '{entity_name}' has mismatched number of columns and values "
                    f"(got {values_length} values per row, expected {expected_without_identity} for data-only "
                    f"or {expected_with_identity} with identity columns). Expected positional column order: {full_columns}",
                    entity=entity_name,
                    field="values",
                )

        if values and not dict_rows and shape_is_valid:
            self._validate_column_types(entity_name, values, columns, public_id, column_types, conventions)
            self._validate_key_values(entity_name, table.safe_keys, values, columns, public_id)

        return not self.has_errors()


@ENTITY_TYPE_SPECIFICATION.register(key="sql")
class SqlEntityFieldsSpecification(EntityFieldsBaseSpecification):
    """Validates that fields are present for a SQL entity."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that fields are for the SQL entity."""
        super().is_satisfied_by(entity_name=entity_name, **kwargs)
        self.check_fields(entity_name, ["data_source", "query"], "not_empty_string/E")
        return not self.has_errors()


@ENTITY_TYPE_SPECIFICATION.register(key="merged")
class MergedEntityFieldsSpecification(ProjectSpecification):
    """Validates that fields are present and valid for a merged entity.

    Note: Merged entities have different validation rules than standard entities:
    - keys/columns are defined per branch, not at entity level
    - branches field is required and validated separately
    - public_id is required since merged entities often act as FK targets
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that merged entity configuration is valid."""
        self.clear()

        table: TableConfig = self.get_entity(entity_name)

        if table.type != "merged":
            self.add_error(f"Entity '{entity_name}' is not of type 'merged'", entity=entity_name, field="type")
            return not self.has_errors()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)

        # Check for public_id (required for merged entities since they act as FK targets)
        public_id = entity_cfg.get("public_id") or entity_cfg.get("surrogate_id")
        if not public_id:
            self.add_error(
                f"Entity '{entity_name}': Field 'public_id' is required for merged entities.",
                entity=entity_name,
                field="public_id",
            )

        # Validate branches field exists and is not empty
        self.check_fields(entity_name, ["branches"], "exists/E")

        branches_raw = entity_cfg.get("branches")
        if not branches_raw:
            self.add_error(
                f"Entity '{entity_name}': merged entities must define at least one branch in 'branches' field.",
                entity=entity_name,
                field="branches",
            )
            return not self.has_errors()

        # Normalize branches to list
        branches: list[dict[str, Any]] = branches_raw if isinstance(branches_raw, list) else [branches_raw]

        # Validate branches is a list
        self.check_fields(entity_name, ["branches"], "of_type/E", expected_types=(list,))

        # Track branch names for uniqueness validation
        branch_names: set[str] = set()

        # Validate each branch configuration
        for idx, branch_cfg in enumerate(branches):
            branch_id = f"Entity '{entity_name}', branch #{idx + 1}"

            # Validate branch is a dict
            if not isinstance(branch_cfg, dict):
                self.add_error(
                    f"{branch_id}: branch configuration must be a dictionary",
                    entity=entity_name,
                    field="branches",
                    branch_source=None,
                )
                continue

            branch_name = branch_cfg.get("name")
            branch_source = branch_cfg.get("source")

            # Validate required fields
            self.check_fields(entity_name, ["name", "source"], "of_type/E", expected_types=(str,), target_cfg=branch_cfg, message=branch_id)

            if not branch_name:
                self.add_error(
                    f"{branch_id}: 'name' field is required",
                    entity=entity_name,
                    field="branches",
                    branch_source=branch_source,
                )
                continue

            if not branch_source:
                self.add_error(
                    f"{branch_id}: 'source' field is required",
                    entity=entity_name,
                    field="branches",
                    branch_name=branch_name,
                )
                continue

            # Validate name uniqueness
            if branch_name in branch_names:
                self.add_error(
                    f"{branch_id}: duplicate branch name '{branch_name}' - branch names must be unique",
                    entity=entity_name,
                    field="branches",
                    branch_name=branch_name,
                    branch_source=branch_source,
                )
            else:
                branch_names.add(branch_name)

            # Validate source entity exists
            if not self.entity_exists(branch_source):
                self.add_error(
                    f"{branch_id} (source='{branch_source}'): source entity '{branch_source}' does not exist",
                    entity=entity_name,
                    field="branches",
                    branch_name=branch_name,
                    branch_source=branch_source,
                    source=branch_source,
                )

            # Validate keys field if present
            if "keys" in branch_cfg:
                self.check_fields(
                    entity_name,
                    ["keys"],
                    "of_type/E",
                    expected_types=(list,),
                    target_cfg=branch_cfg,
                    message=f"{branch_id} (source='{branch_source}')",
                )

        # Warn if merged entity also has incompatible source/data_source/query fields
        self.check_fields(entity_name, ["source", "data_source", "query"], "is_empty/W")

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="sql_column_configuration")
class SqlColumnConfigurationSpecification(ProjectSpecification):
    """Validates SQL column configuration that can be checked without executing the query."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        self.clear()

        table: TableConfig = self.get_entity(entity_name)
        if table.type != "sql":
            return True

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        raw_columns = entity_cfg.get("columns") or []
        configured_columns: list[str] = table.safe_columns
        auto_detect_columns: bool = True if table.auto_detect_columns is None else bool(table.auto_detect_columns)

        if isinstance(raw_columns, list) and len(raw_columns) != len(set(raw_columns)):
            self.add_error(
                f"Entity '{entity_name}': configured columns contain duplicates, which is not allowed.",
                entity=entity_name,
                field="columns",
            )

        if not auto_detect_columns and not configured_columns:
            self.add_error(
                f"Entity '{entity_name}': no columns specified in configuration, and auto-detect is disabled.",
                entity=entity_name,
                field="columns",
            )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="non_fixed_identity_columns")
class NonFixedIdentityColumnsSpecification(ProjectSpecification):
    """Warns when non-fixed entities declare system_id in `columns`."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        self.clear()

        table: TableConfig = self.get_entity(entity_name)
        if table.type == "fixed":
            return True

        configured_columns: set[str] = set(table.safe_columns)
        configured_system_ids: list[str] = sorted(configured_columns & {table.system_id})

        if configured_system_ids:
            self.add_warning(
                f"Entity '{entity_name}': non-fixed entities declare system_id in 'columns': {configured_system_ids}. "
                "Runtime preserves supplied values, but non-fixed IDs are not checked for positive, unique integer values.",
                entity=entity_name,
                field="columns",
            )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="fixed_entity_system_id")
class FixedEntitySystemIdSpecification(ProjectSpecification):
    """Validates system_id integrity for fixed entities.

    Ensures that fixed entities have valid, stable system_id values:
    - All system_id values must be present (no nulls)
    - All system_id values must be unique
    - All system_id values must be positive integers

    This is critical for FK relationship stability when rows are added/deleted/reordered.
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that system_id values are valid for fixed entity."""
        self.clear()

        table: TableConfig = self.get_entity(entity_name)

        # Only validate fixed entities
        if table.type != "fixed":
            return True

        columns: list[str] = table.safe_columns
        raw_values: list[Any] | None = table.values if isinstance(table.values, list) else None
        dict_rows = raw_values is not None and len(raw_values) > 0 and all(isinstance(row, dict) for row in raw_values)
        values: list[list[Any]] = table.safe_values

        # Check if system_id column exists
        if "system_id" not in columns:
            # system_id is optional, but if missing it will be auto-generated
            return True

        if dict_rows and raw_values is not None:
            system_id_values = [row.get("system_id") for row in raw_values]
        else:
            system_id_index = columns.index("system_id")
            system_id_values = [row[system_id_index] for row in values]

        # Validate: No null/None values
        null_count = sum(
            1
            for val in system_id_values
            if val is None or (isinstance(val, float) and val != val)  # pylint: disable=comparison-with-itself
        )
        if null_count > 0:
            self.add_error(
                f"Entity '{entity_name}': system_id column has {null_count} null value(s). All system_id values must be present.",
                entity=entity_name,
                field="values",
                code="SYSTEM_ID_NULL_VALUES",
            )

        # Filter out nulls for uniqueness/type checks
        non_null_values = [
            val
            for val in system_id_values
            if val is not None and not (isinstance(val, float) and val != val)  # pylint: disable=comparison-with-itself
        ]

        if non_null_values:
            # Validate: All values are positive integers
            for i, val in enumerate(non_null_values):
                try:
                    int_val = int(val)
                    if int_val <= 0:
                        self.add_error(
                            f"Entity '{entity_name}': system_id value '{val}' at row {i} must be a positive integer.",
                            entity=entity_name,
                            field="values",
                            code="SYSTEM_ID_INVALID_VALUE",
                        )
                except (ValueError, TypeError):
                    self.add_error(
                        f"Entity '{entity_name}': system_id value '{val}' at row {i} is not a valid integer.",
                        entity=entity_name,
                        field="values",
                        code="SYSTEM_ID_INVALID_TYPE",
                    )

            # Validate: All values are unique
            seen = set()
            duplicates = set()
            for val in non_null_values:
                if val in seen:
                    duplicates.add(val)
                seen.add(val)

            if duplicates:
                dup_list = ", ".join(str(d) for d in sorted(duplicates))
                self.add_error(
                    f"Entity '{entity_name}': system_id has duplicate values: {dup_list}. All system_id values must be unique.",
                    entity=entity_name,
                    field="values",
                    code="SYSTEM_ID_DUPLICATE_VALUES",
                )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="entity_fields")
class EntityFieldsSpecification(ProjectSpecification):
    """Validates that all required fields are present in all entities."""

    def get_specification(self, *, entity_type: str) -> ProjectSpecification:
        """Get the appropriate specification based on entity type."""
        spec_cls: type[ProjectSpecification] = (
            ENTITY_TYPE_SPECIFICATION.get(entity_type)
            if ENTITY_TYPE_SPECIFICATION.is_registered(entity_type)
            else EntityFieldsBaseSpecification
        )

        return spec_cls(self.project_cfg)

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that entity's fields are valid (based on entity type)."""
        self.clear()
        entity: TableConfig = self.get_entity(entity_name)
        specification: ProjectSpecification = self.get_specification(entity_type=str(entity.type))
        specification.is_satisfied_by(entity_name=entity_name)
        self.merge(specification)
        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="unnest")
class UnnestSpecification(ProjectSpecification):
    """Validates unnest setups."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that entity's unnest setups are valid."""
        self.clear()

        unnest_cfgs = self.get_entity_cfg(entity_name).get("unnest", []) or []
        if not unnest_cfgs:
            return True

        self.check_fields(entity_name, ["unnest.value_vars", "unnest.var_name", "unnest.value_name"], "exists/E")
        self.check_fields(entity_name, ["unnest.id_vars"], "exists/W")
        self.check_fields(entity_name, ["unnest.value_vars"], "is_string_list/E")
        self.check_fields(entity_name, ["unnest.var_name", "unnest.value_name"], "not_empty_string/E")

        unnest_cfg = self.get_entity_cfg(entity_name).get("unnest")
        if isinstance(unnest_cfg, dict):
            var_name = unnest_cfg.get("var_name")
            value_name = unnest_cfg.get("value_name")
            id_vars = unnest_cfg.get("id_vars")

            if isinstance(var_name, str) and isinstance(value_name, str):
                if var_name == value_name:
                    self.add_error(
                        "Unnest configuration requires `var_name` and `value_name` to be different.",
                        entity=entity_name,
                        field="unnest.value_name",
                    )

                if isinstance(id_vars, list):
                    conflicting_id_vars = {name for name in (var_name, value_name) if name in id_vars}
                    if conflicting_id_vars:
                        self.add_error(
                            f"Unnest output names must not match `id_vars`: {sorted(conflicting_id_vars)}.",
                            entity=entity_name,
                            field="unnest.id_vars",
                        )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="drop_duplicates")
class DropDuplicatesSpecification(ProjectSpecification):
    """Validates drop_duplicates configurations."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that drop_duplicates configurations are valid."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        drop_dup = entity_cfg.get("drop_duplicates")

        if drop_dup is None:
            return True

        # Can be bool, string (include directive), list, or dict
        self.check_fields(entity_name, ["drop_duplicates"], "of_type/E", expected_types=(bool, str, list, dict))

        if isinstance(drop_dup, list):
            self.check_fields(entity_name, ["drop_duplicates"], "is_string_list/E")
        elif isinstance(drop_dup, dict):
            # Dict format must have a "columns" key
            if "columns" not in drop_dup:
                self.add_error("dict format requires 'columns' key", entity=entity_name, field="drop_duplicates")
            else:
                columns = drop_dup["columns"]
                # Columns must be bool, string, or list
                if not isinstance(columns, (bool, str, list)):
                    self.add_error(
                        f"must be bool, string, or list[string], got {type(columns).__name__}",
                        entity=entity_name,
                        field="drop_duplicates.columns",
                    )
                elif isinstance(columns, list):
                    # If list, all items must be strings
                    non_strings = [item for item in columns if not isinstance(item, str)]
                    if non_strings:
                        self.add_error("list items must all be strings", entity=entity_name, field="drop_duplicates.columns")
            # Optional functional dependency settings
            for opt_key in ["check_functional_dependency", "strict_functional_dependency"]:
                if opt_key in drop_dup and not isinstance(drop_dup[opt_key], bool):
                    self.add_error(
                        f"must be bool, got {type(drop_dup[opt_key]).__name__}",
                        entity=entity_name,
                        field=f"drop_duplicates.{opt_key}",
                    )
        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="nullable_keys")
class NullableKeysSpecification(ProjectSpecification):
    """Validates the ``nullable_keys`` declaration of an entity.

    ``nullable_keys`` lists business key columns that may hold a missing value. The list must be a
    proper subset of ``keys``, so at least one key column always has a value, and a fixed entity
    cannot declare it. An empty list is valid.
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Reports an error for a malformed, non-key, all-key or fixed-entity declaration."""
        self.clear()

        declared: Any = self.get_entity_cfg(entity_name).get("nullable_keys")
        if declared is None:
            return True

        self.check_fields(entity_name, ["nullable_keys"], "is_string_list/E")
        if self.has_errors():
            return False

        if isinstance(declared, str):
            # An unresolved directive such as "@value: ..." cannot be compared with 'keys' until it is resolved.
            return True

        table: TableConfig = self.get_entity(entity_name)
        columns: list[str] = list(declared)

        if table.type == "fixed":
            self.add_error(
                f"Entity '{entity_name}': fixed entities cannot declare nullable_keys.", entity=entity_name, field="nullable_keys"
            )
            return False

        key_columns: list[str] = table.safe_keys
        not_keys: list[str] = sorted(set(columns) - set(key_columns))
        if not_keys:
            self.add_error(
                f"Entity '{entity_name}': nullable_keys lists column(s) {not_keys} that are not in 'keys'.",
                entity=entity_name,
                field="nullable_keys",
            )

        if key_columns and set(key_columns) <= set(columns):
            self.add_error(
                f"Entity '{entity_name}': nullable_keys covers every column in 'keys'; at least one key column must always have a value.",
                entity=entity_name,
                field="nullable_keys",
            )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="foreign_keys")
class ForeignKeySpecification(ProjectSpecification):
    """Validates active foreign key setups and their constraints.

    Saved foreign keys in ``materialized.source_state`` are not active configuration.
    They are validated after restoration moves them back to ``entity.foreign_keys``.
    """

    _foreign_key_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "entity",
            "local_keys",
            "remote_keys",
            "how",
            "extra_columns",
            "drop_remote_id",
            "defer_dependency",
            "constraints",
        }
    )
    _cardinalities: ClassVar[tuple[str, ...]] = ("one_to_one", "many_to_one", "one_to_many", "many_to_many")
    _boolean_constraint_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "allow_unmatched_left",
            "allow_unmatched_right",
            "allow_row_decrease",
            "require_unique_left",
            "require_unique_right",
            "allow_null_keys",
            "null_keys_equal",
        }
    )
    _constraint_fields: ClassVar[frozenset[str]] = _boolean_constraint_fields | {"cardinality"}

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that foreign key configurations are valid."""
        self.clear()

        entity_cfg = self.get_entity_cfg(entity_name)

        fk_cfgs = entity_cfg.get("foreign_keys", []) or []

        for idx, fk in enumerate(fk_cfgs):
            fk_id: str = f"Entity '{entity_name}', foreign key #{idx + 1}"

            if not isinstance(fk, dict):
                self.add_error(
                    f"{fk_id}: configuration must be a mapping",
                    entity=entity_name,
                    field=f"foreign_keys[{idx}]",
                    foreign_key=fk_id,
                )
                continue

            self._validate_fk_fields(entity_name=entity_name, fk_index=idx, fk=fk, fk_id=fk_id)

            self.check_fields(entity_name, ["entity"], "exists/E", target_cfg=fk, message=fk_id)
            if fk.get("how") != "cross":  # a cross join pairs every row with every parent row and has no keys
                self.check_fields(entity_name, ["local_keys", "remote_keys"], "exists/E", target_cfg=fk, message=fk_id)
                self.check_fields(entity_name, ["local_keys", "remote_keys"], "is_string_list/E", target_cfg=fk, message=fk_id)

            if fk.get("how") is not None:
                self.check_fields(
                    entity_name,
                    ["how"],
                    "is_of_categorical_values/E",
                    categories=["inner", "left", "right", "outer", "cross"],
                    target_cfg=fk,
                    message=fk_id,
                )

            if fk.get("how") == "cross":
                self.check_fields(
                    entity_name,
                    ["local_keys", "remote_keys"],
                    "is_empty/E",
                    target_cfg=fk,
                    message=f"{fk_id}: 'cross' join should not specify local_keys or remote_keys",
                )

            self.same_number_of_join_keys(entity_name, fk, fk_id)

            if fk.get("extra_columns") is not None:
                self.check_fields(
                    entity_name, ["extra_columns"], "of_type/E", expected_types=(str, list, dict), target_cfg=fk, message=fk_id
                )

        return not self.has_errors()

    def _validate_fk_fields(self, *, entity_name: str, fk_index: int, fk: dict[str, Any], fk_id: str) -> None:
        """Report unknown FK fields and malformed constraint settings."""
        for key in sorted((key for key in fk if key not in self._foreign_key_fields), key=str):
            self.add_error(
                f"{fk_id}: unknown foreign key key {key!r}",
                entity=entity_name,
                field=f"foreign_keys[{fk_index}].{key}",
                foreign_key=fk_id,
            )

        if "constraints" not in fk:
            return

        constraints: Any = fk["constraints"]
        constraints_field: str = f"foreign_keys[{fk_index}].constraints"
        if not isinstance(constraints, dict):
            self.add_error(
                f"{fk_id}: 'constraints' must be a mapping, got {type(constraints).__name__}",
                entity=entity_name,
                field=constraints_field,
                foreign_key=fk_id,
            )
            return

        for key in sorted((key for key in constraints if key not in self._constraint_fields), key=str):
            self.add_error(
                f"{fk_id}: unknown constraint key {key!r}",
                entity=entity_name,
                field=f"{constraints_field}.{key}",
                foreign_key=fk_id,
            )

        if "cardinality" in constraints:
            cardinality: Any = constraints["cardinality"]
            if not isinstance(cardinality, str) or cardinality not in self._cardinalities:
                supported: str = ", ".join(self._cardinalities)
                self.add_error(
                    f"{fk_id}: 'constraints.cardinality' must be one of {supported}, got {cardinality!r}",
                    entity=entity_name,
                    field=f"{constraints_field}.cardinality",
                    foreign_key=fk_id,
                )

        for key in sorted(self._boolean_constraint_fields):
            if key in constraints and not isinstance(constraints[key], bool):
                self.add_error(
                    f"{fk_id}: 'constraints.{key}' must be a boolean, got {type(constraints[key]).__name__}",
                    entity=entity_name,
                    field=f"{constraints_field}.{key}",
                    foreign_key=fk_id,
                )

    def same_number_of_join_keys(self, entity_name: str, fk: dict[str, Any], fk_id: str):
        """Check that local_keys and remote_keys have the same length."""
        local_keys: list[str] = fk.get("local_keys", []) or []
        remote_keys: list[str] = fk.get("remote_keys", []) or []

        if isinstance(local_keys, list) and isinstance(remote_keys, list):

            if len(local_keys) != len(remote_keys):
                self.add_error(
                    f"{fk_id}: 'local_keys' length ({len(local_keys)}) does not match 'remote_keys' length ({len(remote_keys)})",
                    entity=entity_name,
                    foreign_key=fk_id,
                )


@ENTITY_SPECIFICATION.register(key="public_id")
class PublicIdSpecification(ProjectSpecification):
    """Validates public_id configurations (target system PK and FK column pattern)."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that public_id follows naming conventions (must end with _id)."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        public_id = entity_cfg.get("public_id", "")

        self.check_fields(entity_name, ["public_id"], "exists/W")
        if public_id:
            self.check_fields(entity_name, ["public_id"], "of_type/E", expected_types=(str,))
            self.check_fields(entity_name, ["public_id"], "ends_with_id/E")

            source_entity_name = entity_cfg.get("source")
            if isinstance(source_entity_name, str) and source_entity_name:
                source_entity_cfg: dict[str, Any] = self.get_entity_cfg(source_entity_name)
                source_public_id = source_entity_cfg.get("public_id")
                if isinstance(source_public_id, str) and source_public_id == public_id:
                    self.add_error(
                        f"Entity '{entity_name}': public_id '{public_id}' conflicts with source entity '{source_entity_name}'. "
                        "A derived entity cannot use the same public_id as its source because that name is reserved "
                        "for the parent reference column.",
                        entity=entity_name,
                        field="public_id",
                    )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="extra_columns_expressions")
class ExtraColumnsExpressionSpecification(ProjectSpecification):
    """Preflight validation for entity-level extra_columns expressions.

    This validates expression syntax and impossible references before runtime while
    tolerating references that may resolve later through prior extra_columns,
    foreign-key linking, or unnesting.
    """

    def __init__(self, project_cfg: dict[str, Any]) -> None:
        super().__init__(project_cfg)
        self.formula_engine = FormulaEngine()

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that extra_columns expressions are structurally valid."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        extra_columns: Any = entity_cfg.get("extra_columns")

        if extra_columns is None:
            return True

        if not isinstance(extra_columns, dict):
            self.add_error(
                "'extra_columns' must be a dictionary mapping new column names to expressions or constants.",
                entity=entity_name,
                field="extra_columns",
            )
            return False

        current_available: set[str] = self.get_entity_columns(entity_name, include_types={"columns"})
        eventual_available: set[str] = self.get_entity_columns(entity_name, include_types={"columns", "foreign_keys", "unnest"})
        eventual_available.update(extra_columns.keys())

        for new_col, value in extra_columns.items():
            field_name = f"extra_columns.{new_col}"

            if not isinstance(value, str):
                current_available.add(new_col)
                continue

            if EscapedEqualsStrategy.is_escaped_equals_literal(value):
                current_available.add(new_col)
                continue

            if FormulaStrategy.is_dsl_formula(value):
                self._validate_formula_expression(entity_name, field_name, new_col, value, current_available, eventual_available)
                current_available.add(new_col)
                continue

            if InterpolationStrategy.is_interpolated_string(value):
                self._validate_interpolated_expression(entity_name, field_name, new_col, value, current_available, eventual_available)
                current_available.add(new_col)
                continue

            current_available.add(new_col)

        return not self.has_errors()

    def _validate_formula_expression(
        self,
        entity_name: str,
        field_name: str,
        new_col: str,
        expression: str,
        current_available: set[str],
        eventual_available: set[str],
    ) -> None:
        try:
            ast = self.formula_engine.parse(expression)
        except Exception as exc:  # pylint: disable=broad-except
            self.add_error(
                f"Invalid formula for extra_columns '{new_col}': {exc}. Expression: {expression!r}",
                entity=entity_name,
                field=field_name,
                expression=expression,
            )
            return

        references: set[str] = extract_column_references(ast)
        impossible: list[str] = sorted(reference for reference in references if reference not in eventual_available)

        if impossible:
            self.add_error(
                f"Formula for extra_columns '{new_col}' references columns that are never available in this entity: {impossible}. "
                f"Expression: {expression!r}",
                entity=entity_name,
                field=field_name,
                expression=expression,
            )
            return

        stage_order = sorted(reference for reference in references if reference not in current_available)
        if stage_order:
            self.add_warning(
                f"Formula for extra_columns '{new_col}' depends on columns not available at initial extraction time: {stage_order}. "
                f"This will rely on deferred evaluation after prior extra_columns, foreign keys, or unnesting. "
                f"Expression: {expression!r}",
                entity=entity_name,
                field=field_name,
                expression=expression,
            )

        try:
            self.formula_engine.validate(ast, eventual_available)
        except Exception as exc:  # pylint: disable=broad-except
            self.add_error(
                f"Invalid formula for extra_columns '{new_col}': {exc}. Expression: {expression!r}",
                entity=entity_name,
                field=field_name,
                expression=expression,
            )

    def _validate_interpolated_expression(
        self,
        entity_name: str,
        field_name: str,
        new_col: str,
        expression: str,
        current_available: set[str],
        eventual_available: set[str],
    ) -> None:
        references = InterpolationStrategy.extract_column_dependencies(expression)
        impossible = sorted(reference for reference in references if reference not in eventual_available)

        if impossible:
            self.add_error(
                f"Interpolated extra_columns '{new_col}' references columns that are never available in this entity: {impossible}. "
                f"Expression: {expression!r}",
                entity=entity_name,
                field=field_name,
                expression=expression,
            )
            return

        stage_order = sorted(reference for reference in references if reference not in current_available)
        if stage_order:
            self.add_warning(
                f"Interpolated extra_columns '{new_col}' depends on columns not available at initial extraction time: {stage_order}. "
                f"This will rely on deferred evaluation after prior extra_columns, foreign keys, or unnesting. "
                f"Expression: {expression!r}",
                entity=entity_name,
                field=field_name,
                expression=expression,
            )


@ENTITY_SPECIFICATION.register(key="extra_columns_conflicts")
class ExtraColumnsConflictsSpecification(ProjectSpecification):
    """Validates that extra_columns don't conflict with existing columns.

    Checks that extra_column names don't conflict with:
    - Columns from "columns" field
    - System column "system_id"
    - Unnest output columns (value_name, var_name)

    An extra_column may fill the entity's "public_id" column, which is otherwise
    added empty. This is an error when the value could be skipped, lost or wrong;
    see ``_public_id_problem``. A public_id that is also "system_id" or an unnest
    output is a conflict like any other name.

    Business keys from the "keys" field are not checked. A key only marks an
    existing column, so an extra_column name may also be used as a key.

    Unnest "id_vars" are not checked. They are columns that must already exist
    before unnesting and are carried through unchanged, so an extra_column may
    supply one. Foreign key output columns and FK local keys are not checked
    either, because an extra_column may produce a key consumed by a later FK.
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that extra_columns don't conflict with existing columns.

        Note: Keys can be a mix of source columns and extra_columns. Only prevent
        overriding columns that actually exist in the source data or are system-generated.
        """
        self.clear()

        entities_cfg: dict[str, Any] = self.project_cfg.get("entities", {})
        table_cfg = TableConfig(entities_cfg=entities_cfg, entity_name=entity_name)

        if not table_cfg.extra_columns:
            return True

        # Only check produced columns, not keys (keys can be added via extra_columns).
        # Unnest id_vars are passthrough inputs, not outputs, so they are excluded.
        existing_columns: set[str] = set(table_cfg.columns)
        existing_columns.add(table_cfg.system_id)
        existing_columns.update(table_cfg.unnest_columns)

        conflicts: set[str] = set(table_cfg.extra_columns.keys()) & existing_columns

        reserved_names: set[str] = {table_cfg.system_id} | table_cfg.unnest_columns
        if table_cfg.public_id in table_cfg.extra_columns and table_cfg.public_id not in reserved_names:
            conflicts.discard(table_cfg.public_id)
            self._check_public_id(table_cfg)

        if conflicts:
            for conflict in sorted(conflicts):
                self.add_error(
                    f"extra_columns '{conflict}' conflicts with an existing result column in entity '{entity_name}'. "
                    "Rename the derived column instead of overriding source, system_id, or unnest output columns.",
                    entity=entity_name,
                    field="extra_columns",
                    expression=table_cfg.extra_columns.get(conflict),
                )

        return not self.has_errors()

    def _check_public_id(self, table_cfg: TableConfig) -> None:
        """Report an extra_column that cannot safely fill the entity's public_id."""
        public_id: str = table_cfg.public_id
        value: Any = table_cfg.extra_columns[public_id]

        problem: str | None = self._public_id_problem(table_cfg, value)
        if problem:
            self.add_error(
                f"extra_columns '{public_id}' cannot fill the public_id of entity '{table_cfg.entity_name}': {problem}",
                entity=table_cfg.entity_name,
                field="extra_columns",
                expression=value,
            )
        elif not table_cfg.safe_columns and self._is_plain_text(value):
            self.add_warning(
                f"extra_columns '{public_id}' fills the public_id of entity '{table_cfg.entity_name}' from '{value}', but the entity "
                "lists no columns, so the name cannot be checked. "
                f"If the source has no column '{value}', every row gets that text as its ID.",
                entity=table_cfg.entity_name,
                field="extra_columns",
                expression=value,
            )

    def _public_id_problem(self, table_cfg: TableConfig, value: Any) -> str | None:
        """Return why the value cannot fill the public_id, or None when it can."""
        public_id: str = table_cfg.public_id

        if public_id in table_cfg.safe_columns:
            return "'columns' already lists it, so the extra column would be skipped. Remove one of them."
        if table_cfg.type in ("fixed", "merged"):
            return f"this is not supported for entities of type '{table_cfg.type}'."
        if table_cfg.has_append:
            return "this is not supported for entities with 'append', because appended rows may lack the source column."
        if table_cfg.unnest and public_id not in table_cfg.unnest.id_vars:
            return "unnest drops the column. Add it to 'id_vars' to keep it."
        if value is None:
            return None
        if not isinstance(value, str) or EscapedEqualsStrategy.is_escaped_equals_literal(value):
            return "a constant would give every row the same ID. Use a source column or a formula."
        if self._is_plain_text(value):
            # Extra columns are never copied by name, and unnest outputs do not exist yet when the copy is made.
            never_copied: set[str] = {name.lower() for name in [*table_cfg.extra_columns, *table_cfg.unnest_columns]}
            if value.lower() in never_copied or (table_cfg.safe_columns and value.lower() not in self._copy_sources(table_cfg)):
                return (
                    f"'{value}' is not a source column that can be copied, so every row would get that text as its ID. "
                    "Use a column listed in 'columns', or a formula."
                )
        elif table_cfg.unnest and (later := self._columns_added_after_unnest(table_cfg, value)):
            return f"unnest needs this column, but the value depends on {sorted(later)}, which cannot be read before unnest has run."
        return None

    @staticmethod
    def _is_plain_text(value: Any) -> bool:
        """Return True for a value that copies a column, or is stored as text when no such column exists."""
        return (
            isinstance(value, str)
            and not EscapedEqualsStrategy.is_escaped_equals_literal(value)
            and not FormulaStrategy.is_dsl_formula(value)
            and not InterpolationStrategy.is_interpolated_string(value)
        )

    def _copy_sources(self, table_cfg: TableConfig) -> set[str]:
        """Return the lowercase names of columns that are read from the source, so the public_id can be copied from them.

        These are the configured columns, and the foreign key inputs and unnest 'id_vars' that no foreign key adds.
        Column names are matched without regard to case, as they are when the copy is made.
        """
        inputs: set[str] = set(table_cfg.fk_columns)
        if table_cfg.unnest:
            inputs.update(table_cfg.unnest.id_vars)
        added_by_links: set[str] = self.get_entity_columns(table_cfg.entity_name, include_types={"foreign_keys"})
        return {column.lower() for column in set(table_cfg.safe_columns) | (inputs - added_by_links)}

    def _columns_added_after_unnest(self, table_cfg: TableConfig, value: Any) -> set[str]:
        """Return the columns a formula or interpolation needs that do not exist before unnest.

        No foreign key is linked before unnest, so these are unnest outputs, foreign key results and system_id,
        unless 'columns' lists them. References through other extra columns are followed.
        """
        added_later: set[str] = self.get_entity_columns(table_cfg.entity_name, include_types={"foreign_keys"})
        added_later |= table_cfg.unnest_columns
        added_later -= set(table_cfg.safe_columns) | {table_cfg.public_id}

        evaluator = ExtraColumnEvaluator()
        candidates: list[str] = list(added_later | set(table_cfg.extra_columns))
        pending: list[Any] = [value]
        followed: set[str] = set()
        found: set[str] = set()

        while pending:
            expression: Any = pending.pop()
            if self._is_plain_text(expression):
                continue
            references: set[str] = evaluator.collect_source_dependencies(candidates, {table_cfg.public_id: expression})
            found |= references & added_later
            for name in (references & set(table_cfg.extra_columns)) - followed:
                followed.add(name)
                pending.append(table_cfg.extra_columns[name])

        return found


@ENTITY_SPECIFICATION.register(key="append")
class AppendSpecification(ProjectSpecification):
    """Validates append configuration settings."""

    @staticmethod
    def _get_alignable_columns(columns: list[str] | None, public_id: str | None) -> tuple[list[str], list[str]]:
        """Split columns into alignable payload columns and excluded identity columns."""
        excluded_names = {"system_id"}
        if public_id:
            excluded_names.add(public_id)

        alignable: list[str] = []
        excluded: list[str] = []
        for column in columns or []:
            if column in excluded_names:
                excluded.append(column)
            else:
                alignable.append(column)
        return alignable, excluded

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that append configurations are valid."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)

        append_configs: list[dict[str, Any]] = entity_cfg.get("append", []) or []
        if append_configs and not isinstance(append_configs, list):
            append_configs = [append_configs]

        if not append_configs:
            return True

        self.check_fields(
            entity_name,
            ["append_mode"],
            "is_of_categorical_values/E",
            categories=["all", "distinct"],
            message="append_mode must be 'all' or 'distinct'",
        )
        if entity_cfg.get("append_mode") == "distinct":
            self.add_warning(
                f"Entity '{entity_name}': append_mode 'distinct' has no effect. To remove repeated rows, use 'drop_duplicates' instead.",
                entity=entity_name,
                field="append_mode",
            )

        # Validate each append configuration
        for idx, append_cfg in enumerate(append_configs):
            append_id = f"Entity '{entity_name}', append item #{idx + 1}"

            append_type = append_cfg.get("type")
            append_source = append_cfg.get("source")
            align_by_position = append_cfg.get("align_by_position", False)
            column_mapping = append_cfg.get("column_mapping")

            self.check_fields(
                entity_name, ["type", "source"], "of_type/E", expected_types=(str, None), target_cfg=append_cfg, message=append_id
            )

            # Validate append form: either type-only, source-only, or type+source
            if not append_type and not append_source:
                self.add_error(f"{append_id}: must specify either 'type' or 'source'", entity=entity_name, field="append")
                continue

            # If both type and source are specified, type MUST be "entity"
            if append_type and append_source:
                if append_type != "entity":
                    self.add_error(
                        f"{append_id}: when both 'type' and 'source' are specified, type must be 'entity' (got '{append_type}')",
                        entity=entity_name,
                        field="append",
                    )
                    continue

            # Validate type-based append (fixed, sql)
            if append_type and not append_source:
                self.check_fields(
                    entity_name,
                    ["type"],
                    "is_of_categorical_values/E",
                    categories=["fixed", "sql"],
                    target_cfg=append_cfg,
                    message=append_id,
                )
                if append_type == "fixed":
                    self.check_fields(entity_name, ["values"], "exists/E", target_cfg=append_cfg, message=append_id)
                    self.check_fields(
                        entity_name, ["values"], "of_type/E", expected_types=(list,), target_cfg=append_cfg, message=append_id
                    )
                    if isinstance(append_cfg.get("values"), list):
                        if len(append_cfg.get("values") or []) == 0:
                            self.add_warning(f"{append_id}: 'values' is empty", entity=entity_name, field="append")
                elif append_type == "sql":
                    self.check_fields(
                        entity_name, ["query"], "exists/E,of_type/E", expected_types=(str,), target_cfg=append_cfg, message=append_id
                    )

            # Validate source-based append (source alone or type: entity + source)
            if append_source:
                self.check_fields(entity_name, ["source"], "of_type/E", expected_types=(str,), target_cfg=append_cfg, message=append_id)
                self.check_fields(entity_name, ["source"], "is_existing_entity/E", target_cfg=append_cfg, message=append_id)

                source_entity_cfg = self.project_cfg.get("entities", {}).get(append_source, {}) if isinstance(append_source, str) else {}
                target_columns, target_excluded = self._get_alignable_columns(
                    entity_cfg.get("columns", []) or [], entity_cfg.get("public_id")
                )

                source_columns_cfg = append_cfg.get("columns")
                if not isinstance(source_columns_cfg, list):
                    source_columns_cfg = source_entity_cfg.get("columns", []) or []

                source_columns, source_excluded = self._get_alignable_columns(source_columns_cfg, source_entity_cfg.get("public_id"))

                if align_by_position and len(target_columns) != len(source_columns):
                    self.add_error(
                        f"{append_id}: align_by_position requires equal payload column counts after excluding identity columns "
                        f"(target={target_columns}, source={source_columns}, excluded_target={target_excluded}, "
                        f"excluded_source={source_excluded})",
                        entity=entity_name,
                        field="append",
                    )

                if not align_by_position and not column_mapping:
                    missing_columns = [column for column in target_columns if column not in source_columns]
                    if missing_columns:
                        self.add_error(
                            f"{append_id}: match-by-name is not possible because source entity '{append_source}' is missing target columns "
                            f"{missing_columns}; use column_mapping or align_by_position",
                            entity=entity_name,
                            field="append",
                        )

            # Validate column renaming options
            if align_by_position and column_mapping:
                self.add_error(
                    f"{append_id}: cannot specify both 'align_by_position' and 'column_mapping'",
                    entity=entity_name,
                    field="append",
                )

            if align_by_position:
                self.check_fields(
                    entity_name, ["align_by_position"], "of_type/E", expected_types=(bool,), target_cfg=append_cfg, message=append_id
                )

            if column_mapping:
                self.check_fields(
                    entity_name, ["column_mapping"], "of_type/E", expected_types=(dict,), target_cfg=append_cfg, message=append_id
                )
                if isinstance(column_mapping, dict):
                    # Validate that all keys and values are strings
                    for src_col, tgt_col in column_mapping.items():
                        if not isinstance(src_col, str) or not isinstance(tgt_col, str):
                            self.add_error(
                                f"{append_id}: column_mapping keys and values must be strings",
                                entity=entity_name,
                                field="append",
                            )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="depends_on")
class DependsOnSpecification(ProjectSpecification):
    """Validates depends_on configurations."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that depends_on references are valid."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)

        if not entity_cfg.get("depends_on"):
            return True

        self.check_fields(entity_name, ["depends_on"], "is_string_list/W")

        if isinstance(entity_cfg.get("depends_on"), list):
            for dep in entity_cfg.get("depends_on", []):
                if not self.entity_exists(dep):
                    self.add_error(f"Entity '{entity_name}': depends on non-existent entity '{dep}'", entity=entity_name, depends_on=dep)

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="depends_on_resolved")
class DependsOnResolvedSpecification(ProjectSpecification):
    """Validates that all dependent entities exist in the project."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that depends_on references are valid."""
        self.clear()

        entity: TableConfig = self.get_entity(entity_name)

        for dep in entity.depends_on:
            if not self.entity_exists(dep):
                self.add_error(f"Entity '{entity_name}': depends on non-existent entity '{dep}'", entity=entity_name, depends_on=dep)

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="entity_references_exist")
class EntityReferencesExistSpecification(ProjectSpecification):
    """Validates that all referenced entities exist in the configuration.
    Note: The checks in this specification are most likely redundant with other specifications.
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        self.clear()
        entity_names: set[str] = set(self.project_cfg.get("entities", {}).keys())
        entity_cfg: dict[str, Any] = dotget(self.project_cfg, f"entities.{entity_name}", {})

        self.is_satisfied_by_foreign_keys(entity_name, entity_names, entity_cfg)
        self.is_satisfied_by_dependencies(entity_name, entity_names, entity_cfg)
        self.is_satisfied_by_source(entity_name, entity_names, entity_cfg)

        return not self.has_errors()

    def is_satisfied_by_source(self, entity_name: str, entity_names: set[str], entity_cfg: dict[str, Any]):
        source: str | None = entity_cfg.get("source", None)
        if source and isinstance(source, str) and source not in entity_names:
            self.add_error(f"Entity '{entity_name}': references non-existent source entity '{source}'", entity=entity_name, source=source)

    def is_satisfied_by_dependencies(self, entity_name: str, entity_names: set[str], entity_cfg: dict[str, Any]):
        depends_on: list[str] = entity_cfg.get("depends_on", []) or []
        for dep in depends_on:
            if dep not in entity_names:
                self.add_error(f"Entity '{entity_name}': depends on non-existent entity '{dep}'", entity=entity_name, depends_on=dep)

    def is_satisfied_by_foreign_keys(self, entity_name: str, entity_names: set[str], entity_cfg: dict[str, Any]):
        foreign_keys: list[dict[str, Any]] = entity_cfg.get("foreign_keys", []) or []
        for fk in foreign_keys:
            remote_entity: str | None = fk.get("entity", None)
            if not remote_entity:
                self.add_error(f"Entity '{entity_name}': foreign key missing 'entity' field", entity=entity_name)
            elif remote_entity not in entity_names:
                self.add_error(
                    f"Entity '{entity_name}': references non-existent entity '{remote_entity}' in foreign key",
                    entity=entity_name,
                )


@ENTITY_SPECIFICATION.register(key="filters")
class FilterSpecification(ProjectSpecification):
    """Validates staged filter configuration and basic stage-aware column availability."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        filters: list[dict[str, Any]] | None = entity_cfg.get("filters")
        if not filters:
            return True

        if not isinstance(filters, list):
            self.add_error("filters must be a list", entity=entity_name, field="filters")
            return False

        for idx, filter_cfg in enumerate(filters):
            filter_id = f"Entity '{entity_name}', filter #{idx + 1}"

            if not isinstance(filter_cfg, dict):
                self.add_error(f"{filter_id}: must be a mapping", entity=entity_name, field=f"filters[{idx}]")
                continue

            filter_type = filter_cfg.get("type")
            if not filter_type:
                self.add_error(f"{filter_id}: missing required 'type' field", entity=entity_name, field=f"filters[{idx}].type")
                continue

            if not isinstance(filter_type, str) or not Filters.is_registered(filter_type):
                self.add_error(
                    f"{filter_id}: unknown filter type '{filter_type}'",
                    entity=entity_name,
                    field=f"filters[{idx}].type",
                )
                continue

            try:
                stage = normalize_filter_stage(filter_cfg)
            except ValueError as exc:
                self.add_error(str(exc), entity=entity_name, field=f"filters[{idx}].stage")
                continue

            available_local_columns = self._get_filter_stage_columns(entity_name, stage)
            explicit_local_column = filter_cfg.get("column")
            if filter_type != "query" and isinstance(explicit_local_column, str) and explicit_local_column not in available_local_columns:
                self.add_error(
                    f"{filter_id}: column '{explicit_local_column}' is not available at stage '{stage}'. "
                    f"Available columns: {sorted(available_local_columns)}.",
                    entity=entity_name,
                    field=f"filters[{idx}].column",
                )

            if filter_type == "exists_in":
                self._validate_exists_in_filter(entity_name, idx, filter_cfg, stage)
            elif filter_type == "query":
                self._validate_query_filter(entity_name, idx, filter_cfg, stage, entity_cfg)

        return not self.has_errors()

    def _validate_query_filter(
        self, entity_name: str, idx: int, filter_cfg: dict[str, Any], stage: str, entity_cfg: dict[str, Any]
    ) -> None:
        query = filter_cfg.get("query")
        if not isinstance(query, str) or not query.strip():
            self.add_error(
                f"Entity '{entity_name}', filter #{idx + 1}: query filter requires a non-empty 'query' expression",
                entity=entity_name,
                field=f"filters[{idx}].query",
            )
            return

        if not self._has_declared_source_columns(entity_cfg):
            return

        available_columns = self._get_filter_stage_columns(entity_name, stage)
        empty_data = pd.DataFrame({column: pd.Series(dtype="object") for column in available_columns})
        local_names = set(re.findall(r"@([A-Za-z_]\w*)", query))
        local_data = {name: pd.Series(dtype="object") for name in local_names}

        try:
            empty_data.query(query, local_dict=local_data)
        except pd.errors.UndefinedVariableError as exc:
            self.add_error(
                f"Entity '{entity_name}', filter #{idx + 1}: query references a column not available at stage '{stage}': "
                f"{exc}. Available columns: {sorted(available_columns)}.",
                entity=entity_name,
                field=f"filters[{idx}].query",
            )
        except SyntaxError as exc:
            self.add_error(
                f"Entity '{entity_name}', filter #{idx + 1}: invalid pandas query syntax: {exc}",
                entity=entity_name,
                field=f"filters[{idx}].query",
            )
        except Exception as exc:  # pylint: disable=broad-except
            self.add_warning(
                f"Entity '{entity_name}', filter #{idx + 1}: pandas could not check this query with an empty "
                f"DataFrame ({type(exc).__name__}: {exc}). Source data types or values may be required.",
                entity=entity_name,
                field=f"filters[{idx}].query",
            )

    @staticmethod
    def _has_declared_source_columns(entity_cfg: dict[str, Any]) -> bool:
        columns = entity_cfg.get("columns")
        if isinstance(columns, list) and columns and all(isinstance(column, str) for column in columns):
            if any(column.startswith("@value:") for column in columns):
                return False
            return True

        entity_type = entity_cfg.get("type")
        if entity_type == "fixed":
            return True
        return False

    def _validate_exists_in_filter(self, entity_name: str, idx: int, filter_cfg: dict[str, Any], stage: str) -> None:
        filter_id = f"Entity '{entity_name}', filter #{idx + 1}"
        column = filter_cfg.get("column")
        other_entity = filter_cfg.get("other_entity")
        other_column = filter_cfg.get("other_column") or column

        # The filter only reads the 'other_*' keys, so reject the names it would silently ignore.
        renamed_keys = {"entity": "other_entity", "remote_column": "other_column"}
        for old_key, new_key in renamed_keys.items():
            if old_key in filter_cfg:
                self.add_error(
                    f"{filter_id}: exists_in filter does not read '{old_key}'; rename '{old_key}' to '{new_key}'",
                    entity=entity_name,
                    field=f"filters[{idx}].{old_key}",
                )
        if any(old_key in filter_cfg for old_key in renamed_keys):
            return

        if not isinstance(column, str) or not column:
            self.add_error(
                f"{filter_id}: exists_in filter requires 'column'",
                entity=entity_name,
                field=f"filters[{idx}].column",
            )
            return

        if not isinstance(other_entity, str) or not other_entity:
            self.add_error(
                f"{filter_id}: exists_in filter requires 'other_entity'",
                entity=entity_name,
                field=f"filters[{idx}].other_entity",
            )
            return

        if not self.entity_exists(other_entity):
            self.add_error(
                f"{filter_id}: references non-existent entity '{other_entity}'",
                entity=entity_name,
                field=f"filters[{idx}].other_entity",
            )
            return

        available_local_columns = self._get_filter_stage_columns(entity_name, stage)
        if column not in available_local_columns:
            self.add_error(
                f"{filter_id}: column '{column}' is not available at stage '{stage}'. "
                f"Available columns: {sorted(available_local_columns)}.",
                entity=entity_name,
                field=f"filters[{idx}].column",
            )

        if isinstance(other_column, str) and other_column:
            available_remote_columns = self.get_entity_columns(other_entity)
            if other_column not in available_remote_columns:
                self.add_error(
                    f"{filter_id}: other_column '{other_column}' not found in entity '{other_entity}'. "
                    f"Available columns: {sorted(available_remote_columns)}.",
                    entity=entity_name,
                    field=f"filters[{idx}].other_column",
                )

    def _get_filter_stage_columns(self, entity_name: str, stage: str) -> set[str]:
        entity_cfg = self.get_entity_cfg(entity_name)
        configured_keys = entity_cfg.get("keys", [])
        key_columns = set(configured_keys) if isinstance(configured_keys, list) else set()

        if stage == "extract":
            return self.get_entity_columns(entity_name, exclude_types={"unnest", "foreign_keys"}) | key_columns
        if stage == "after_link":
            return self.get_entity_columns(entity_name, exclude_types={"unnest"}) | key_columns

        available_columns = self.get_entity_columns(entity_name)
        available_columns.update(key_columns)
        unnest_cfg = entity_cfg.get("unnest") or {}
        pre_unnest_columns = self.get_entity_columns(entity_name, exclude_types={"unnest"})
        value_name = unnest_cfg.get("value_name")
        if value_name and value_name not in pre_unnest_columns:
            value_vars = unnest_cfg.get("value_vars", [])
            if isinstance(value_vars, list):
                available_columns.difference_update(value_vars)
        return available_columns


@ENTITY_SPECIFICATION.register(key="materialization")
class MaterializationSpecification(ProjectSpecification):
    """Validates materialized entity configurations."""

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that materialized entity is properly configured."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        materialized_cfg = entity_cfg.get("materialized")

        if materialized_cfg is None or not materialized_cfg.get("enabled"):
            return True

        # Materialized entities must be fixed type
        entity_type = entity_cfg.get("type")
        if entity_type != "fixed":
            self.add_error(
                f"Materialized entity '{entity_name}' must have type='fixed', got '{entity_type}'",
                entity=entity_name,
                field="type",
            )

        # Must have values (inline or @file: directive)
        has_values = bool(entity_cfg.get("values"))

        if not has_values:
            self.add_error(
                "Materialized entity must have 'values' field (inline data or @file: directive)",
                entity=entity_name,
                field="values",
            )

        # Must have source_state (snapshot of original config)
        if not materialized_cfg.get("source_state"):
            self.add_error(
                "Materialized entity must have 'materialized.source_state' to allow unmaterialization",
                entity=entity_name,
                field="materialized.source_state",
            )

        # Validate required metadata fields
        if not materialized_cfg.get("materialized_at"):
            self.add_warning(
                "Materialized entity should have 'materialized_at' metadata",
                entity=entity_name,
                field="materialized.materialized_at",
            )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="unnest_columns")
class UnnestColumnsSpecification(ProjectSpecification):
    """Validates that unnest configuration references existing columns.

    Unnest happens after FK linking, so id_vars can reference:
    - Static columns (columns)
    - Extra columns (extra_columns)
    - FK-added columns (remote entity's public_id + FK extra_columns)
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that unnest configuration is valid."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        if not entity_cfg:
            return True

        unnest_cfg: dict[str, Any] | None = entity_cfg.get("unnest")
        if not unnest_cfg:
            # No unnest configuration
            return True

        # Get id_vars (columns to keep) and value_vars (columns to melt)
        id_vars: list[str] | None = unnest_cfg.get("id_vars")
        value_vars: list[str] | None = unnest_cfg.get("value_vars")

        # Runtime unnesting removes overlapping columns from value_vars. Warn here
        # so structural validation reports the configuration without blocking it.
        if isinstance(id_vars, list) and isinstance(value_vars, list):
            overlap: set[str] = set(id_vars) & set(value_vars)
            if overlap:
                self.add_warning(
                    f"Unnest configuration lists the same columns in both id_vars and value_vars: {sorted(overlap)}. "
                    "Overlapping columns will be kept as identifiers and excluded from the melted values.",
                    entity=entity_name,
                    field="unnest.value_vars",
                )

        # Get all columns available when unnest runs (after FK linking)
        all_columns: set[str] = self.get_entity_columns(entity_name, exclude_types={"unnest"})

        # Check that id_vars exist
        if id_vars and isinstance(id_vars, list):
            missing_id_vars: set[str] = set(id_vars) - all_columns
            if missing_id_vars:
                self.add_error(
                    f"Unnest configuration references missing id_vars columns: {sorted(missing_id_vars)}. "
                    f"Available columns: {sorted(all_columns)}. "
                    f"These columns must be in 'columns', 'extra_columns', or added by foreign keys.",
                    entity=entity_name,
                    field="unnest.id_vars",
                )

        # Check that value_vars exist
        if value_vars and isinstance(value_vars, list):
            missing_value_vars: set[str] = set(value_vars) - all_columns
            if missing_value_vars:
                self.add_error(
                    f"Unnest configuration references missing value_vars columns: {sorted(missing_value_vars)}. "
                    f"Available columns: {sorted(all_columns)}. "
                    f"These columns must be in 'columns', 'extra_columns', or added by foreign keys.",
                    entity=entity_name,
                    field="unnest.value_vars",
                )

        return not self.has_errors()


@ENTITY_SPECIFICATION.register(key="foreign_key_columns")
class ForeignKeyColumnsSpecification(ProjectSpecification):
    """Validates that foreign key local_keys exist in entity columns.

    FK linking happens after load, so local_keys can reference:
    - Static columns (columns)
    - Extra columns (extra_columns)
    - Columns added by previous FKs in the chain (public_id + extra_columns)

    FKs are processed sequentially, so each FK can reference columns added
    by any FK that appears before it in the foreign_keys list.
    """

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that foreign key configurations reference valid columns."""
        self.clear()

        entity_cfg: dict[str, Any] = self.get_entity_cfg(entity_name)
        if not entity_cfg:
            return True

        foreign_keys: list[dict[str, Any]] | None = entity_cfg.get("foreign_keys")
        if not foreign_keys:
            # No foreign keys
            return True

        # Start with columns available before any FK linking
        # (columns, extra_columns, system_id, public_id, unnest result columns)
        available_columns: set[str] = self.get_entity_columns(entity_name, exclude_types={"foreign_keys"})

        # Check each foreign key sequentially, accumulating columns as we go
        for idx, fk_cfg in enumerate(foreign_keys):
            local_keys: list[str] | str | None = fk_cfg.get("local_keys")
            remote_entity: str | None = fk_cfg.get("entity")

            if not local_keys and fk_cfg.get("how") != "cross":
                self.add_error(
                    "Foreign key configuration is missing 'local_keys'",
                    entity=entity_name,
                    field=f"foreign_keys[{idx}].local_keys",
                )
                continue

            # Check that local_keys exist in columns available at this FK's processing time
            missing_local_keys: set[str] = set(local_keys or []) - available_columns
            if missing_local_keys:
                self.add_error(
                    f"Foreign key to '{remote_entity}' references missing local_keys: {missing_local_keys}. "
                    f"These columns must be in 'columns', 'extra_columns', or added by prior foreign keys.",
                    entity=entity_name,
                    field=f"foreign_keys[{idx}].local_keys",
                )

            # After validating this FK, add columns it will contribute for subsequent FKs
            # 1. Add the remote entity's public_id (FK column)
            if remote_entity:
                remote_entity_cfg: dict[str, Any] = self.get_entity_cfg(remote_entity) or {}
                remote_public_id: str | None = remote_entity_cfg.get("public_id")
                if remote_public_id:
                    available_columns.add(remote_public_id)

            # 2. Add any extra_columns from this FK
            extra_columns: dict[str, Any] | list[str] | str | None = fk_cfg.get("extra_columns")
            if isinstance(extra_columns, dict):
                available_columns.update(extra_columns.keys())
            elif isinstance(extra_columns, list):
                available_columns.update(extra_columns)
            elif isinstance(extra_columns, str):
                available_columns.add(extra_columns)

        return not self.has_errors()


class EntitySpecification(ProjectSpecification):
    """Validates that entities are properly configured.

    Composite specification that runs all entity-level validations.
    To extend with custom validators, override get_specifications()
    or add new specifications to the ENTITY_SPECIFICATION registry.
    """

    def get_specifications(self) -> list[ProjectSpecification]:
        """Get the list of specifications to run for entity validation.

        Override this method to customize or extend entity validation rules.

        Returns:
            List of specification instances to execute
        """
        return [spec_cls(self.project_cfg) for spec_cls in ENTITY_SPECIFICATION.items.values()]

    def is_satisfied_by(self, *, entity_name: str = "unknown", **kwargs) -> bool:
        """Check that entities are properly configured."""

        self.clear()
        for spec in self.get_specifications():
            spec.is_satisfied_by(entity_name=entity_name)
            self.merge(spec)

        return not self.has_errors()
