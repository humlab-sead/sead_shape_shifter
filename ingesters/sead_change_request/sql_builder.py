"""Deploy SQL generation for the SEAD change request ingester."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
from numbers import Integral, Real
from typing import Any, Protocol, cast

import pandas as pd

from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRequestTable,
    ChangeRowState,
    DeployArtifact,
    PlannedRowAction,
    SubmissionContext,
    resolve_bundle_name,
)
from ingesters.sead_change_request.deploy_guards import render_guarded_update, render_reference_check, render_tracked_records
from ingesters.sead_change_request.inline_staging_sql import render_inline_staging_deploy
from ingesters.sead_change_request.sql_rendering import (
    drop_timezone,
    encode_bundle_file_content,
    is_date_type,
    is_midnight,
    is_timezone_aware_type,
    normalize_column_type,
)
from ingesters.sead_change_request.sql_rendering import quote_identifier as _quote_identifier
from ingesters.sead_change_request.sql_rendering import render_literal as _render_literal
from ingesters.sead_change_request.sql_rendering import renderable_columns as _renderable_columns
from ingesters.sead_change_request.sql_rendering import validate_target_temporal_types as _validate_target_temporal_types
from src.target_model.models import EntitySpec, TargetModel

DEFAULT_DEPLOY_ARTIFACT_STRATEGY = "inline_insert"
COPY_CSV_DEPLOY_ARTIFACT_STRATEGY = "copy_csv"
INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY = "inline_staging"
STAGING_TARGET_SCHEMA_KEY = "staging_target_schema"
SAFE_BUNDLE_TABLE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")
SAFE_SCHEMA_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _insert_row_columns(package_table: ChangeRequestTable, row_index: object, generated_columns: set[str]) -> list[str]:
    """Return the renderable columns present for one insert row."""
    row = package_table.frame.loc[row_index]
    present_columns = package_table.columns_present_for_row(row_index)
    return [column for column in _renderable_columns(row, generated_columns) if column in present_columns]


class DeployArtifactStrategy(Protocol):
    """Strategy boundary for rendering deploy artifacts from a prepared change package."""

    def build_artifact(
        self,
        change_package: ChangeRequestPackage,
        target_model: TargetModel,
        submission_context: SubmissionContext,
    ) -> DeployArtifact: ...


class InlineInsertDeployStrategy:
    """Default deploy strategy that uses inline INSERT statements."""

    strategy_name = DEFAULT_DEPLOY_ARTIFACT_STRATEGY

    def build_artifact(
        self,
        change_package: ChangeRequestPackage,
        target_model: TargetModel,
        submission_context: SubmissionContext,
    ) -> DeployArtifact:
        statements: list[str] = []

        for entity_name, package_table in change_package.tables.items():
            entity_spec = target_model.entities[entity_name]
            table_name = entity_spec.target_table or entity_name
            column_types = _declared_column_types(entity_spec)
            _validate_target_temporal_types(entity_name, package_table.frame.columns, column_types)
            generated_columns = {name for name, column in entity_spec.columns.items() if column.generated}
            for row_index, row in package_table.frame.iterrows():
                if _is_update_row(package_table, row_index):
                    statements.append(
                        _render_update_statement(
                            table_name,
                            row,
                            entity_spec.public_id,
                            package_table.mutable_fields,
                            column_types,
                            public_uuid_column=entity_spec.public_uuid,
                        )
                    )
                else:
                    present_columns = package_table.columns_present_for_row(row_index)
                    insert_row = row.loc[[column for column in row.index if column in present_columns]]
                    statements.append(_render_insert_statement(table_name, insert_row, generated_columns, column_types))

        statements.extend(_render_final_checks(change_package, target_model))
        deploy_sql_lines = ["BEGIN;", "SET CONSTRAINTS ALL DEFERRED;"]
        deploy_sql_lines.extend(statements)
        deploy_sql_lines.append("COMMIT;")
        return _build_deploy_artifact_payload(
            strategy_name=self.strategy_name,
            submission_context=submission_context,
            deploy_sql_body="\n".join(deploy_sql_lines),
            statements=statements,
            artifact_metadata={
                "deploy_statement_count": len(statements),
                **_direct_fk_metadata(change_package, target_model),
                "skipped_columns": change_package.skipped_columns,
                **_common_contract_metadata(submission_context, statements=statements, bundle_files={}),
            },
        )


class CopyCsvDeployStrategy:
    """CSV plus \\copy deploy strategy for artifact-oriented bulk loading."""

    strategy_name = COPY_CSV_DEPLOY_ARTIFACT_STRATEGY

    def build_artifact(
        self,
        change_package: ChangeRequestPackage,
        target_model: TargetModel,
        submission_context: SubmissionContext,
    ) -> DeployArtifact:
        statements: list[str] = []
        bundle_files: dict[str, str] = {}
        emitted_table_order: list[str] = []
        emitted_row_counts: dict[str, int] = {}

        for entity_name, package_table in change_package.tables.items():
            entity_spec = target_model.entities[entity_name]
            table_name = entity_spec.target_table or entity_name
            column_types = _declared_column_types(entity_spec)
            _validate_target_temporal_types(entity_name, package_table.frame.columns, column_types)
            insert_mask, update_mask = _package_row_masks(package_table)

            if bool(insert_mask.any()):
                generated_columns = {name for name, column in entity_spec.columns.items() if column.generated}
                insert_indexes = list(package_table.frame.index[insert_mask])
                column_groups: dict[tuple[str, ...], list[object]] = {}
                default_indexes: list[object] = []
                for row_index in insert_indexes:
                    columns = tuple(_insert_row_columns(package_table, row_index, generated_columns))
                    if columns:
                        column_groups.setdefault(columns, []).append(row_index)
                    else:
                        default_indexes.append(row_index)

                if column_groups or default_indexes:
                    emitted_table_order.append(table_name)
                    emitted_row_counts[table_name] = len(insert_indexes)
                    bundle_name = _artifact_directory_name(submission_context)
                    multiple_groups = len(column_groups) > 1
                    for group_index, (columns, row_indexes) in enumerate(sorted(column_groups.items()), start=1):
                        payload_relative_path = _build_bundle_payload_relative_path(bundle_name, table_name)
                        if multiple_groups:
                            payload_relative_path = f"{payload_relative_path[:-3]}.columns_{group_index:03d}.gz"
                        group_frame = package_table.frame.loc[row_indexes]
                        bundle_files[f"deploy/{payload_relative_path}"] = _render_copy_csv_bundle_file(
                            group_frame, list(columns), column_types
                        )
                        statements.append(_render_copy_statement(table_name, list(columns), payload_relative_path))
                    statements.extend(_render_default_insert_statement(table_name) for _ in default_indexes)

            if bool(update_mask.any()):
                for _, row in package_table.frame.loc[update_mask].iterrows():
                    statements.append(
                        _render_update_statement(
                            table_name,
                            row,
                            entity_spec.public_id,
                            package_table.mutable_fields,
                            column_types,
                            public_uuid_column=entity_spec.public_uuid,
                        )
                    )

        statements.extend(_render_final_checks(change_package, target_model))
        deploy_sql_lines = ["BEGIN;", "SET CONSTRAINTS ALL DEFERRED;"]
        deploy_sql_lines.extend(statements)
        deploy_sql_lines.append("COMMIT;")
        return _build_deploy_artifact_payload(
            strategy_name=self.strategy_name,
            submission_context=submission_context,
            deploy_sql_body="\n".join(deploy_sql_lines),
            statements=statements,
            artifact_metadata={
                "deploy_statement_count": len(statements),
                "bundle_file_count": len(bundle_files),
                **_direct_fk_metadata(change_package, target_model),
                "skipped_columns": change_package.skipped_columns,
                **_common_contract_metadata(
                    submission_context,
                    statements=statements,
                    bundle_files=bundle_files,
                    table_order=emitted_table_order,
                    row_counts=emitted_row_counts,
                ),
            },
            bundle_files=bundle_files,
        )


class InlineStagingDeployStrategy:
    """Deploy strategy that stages rows and allocates child IDs during deployment."""

    strategy_name = INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY

    def __init__(self, *, target_schema: str) -> None:
        self.target_schema = target_schema

    def build_artifact(
        self,
        change_package: ChangeRequestPackage,
        target_model: TargetModel,
        submission_context: SubmissionContext,
    ) -> DeployArtifact:
        """Render the transactional staging artifact for one explicit schema."""
        if change_package.target_schema not in (None, self.target_schema):
            raise ValueError(
                f"Staging package targets schema '{change_package.target_schema}' but the deployment schema is " f"'{self.target_schema}'"
            )

        statements = render_inline_staging_deploy(change_package, target_model, self.target_schema)
        deploy_sql_lines = ["BEGIN;", "SET CONSTRAINTS ALL DEFERRED;"]
        deploy_sql_lines.extend(statements)
        deploy_sql_lines.append("COMMIT;")
        return _build_deploy_artifact_payload(
            strategy_name=self.strategy_name,
            submission_context=submission_context,
            deploy_sql_body="\n".join(deploy_sql_lines),
            statements=statements,
            artifact_metadata={
                "deploy_statement_count": len(statements),
                "staging_target_schema": self.target_schema,
                "staged_table_count": len(change_package.tables),
                "known_id_mapping_count": len(change_package.known_id_mappings),
                **_direct_fk_metadata(change_package, target_model),
                "skipped_columns": change_package.skipped_columns,
                **_common_contract_metadata(submission_context, statements=statements, bundle_files={}),
            },
        )


def build_deploy_artifact(
    change_package: ChangeRequestPackage,
    target_model: TargetModel,
    submission_context: SubmissionContext,
    strategy: DeployArtifactStrategy | str | None = None,
) -> DeployArtifact:
    """Build the in-memory deploy artifact."""
    resolved_strategy = resolve_deploy_artifact_strategy(strategy, staging_target_schema=change_package.target_schema)
    return resolved_strategy.build_artifact(change_package, target_model, submission_context)


def resolve_deploy_artifact_strategy(
    strategy: DeployArtifactStrategy | str | None = None,
    *,
    staging_target_schema: str | None = None,
) -> DeployArtifactStrategy:
    """Resolve the configured deploy artifact strategy to a concrete renderer.

    ``inline_staging`` requires an explicit ``staging_target_schema`` because the
    deployed database contains the target table names in more than one schema. A
    schema supplied for any other strategy is rejected so the configuration cannot
    imply staging while rendering direct inserts.
    """
    normalized_schema = _validate_staging_target_schema(staging_target_schema)

    if strategy is None or (isinstance(strategy, str) and strategy.strip().lower() == DEFAULT_DEPLOY_ARTIFACT_STRATEGY):
        _reject_unexpected_staging_schema(normalized_schema, DEFAULT_DEPLOY_ARTIFACT_STRATEGY)
        return InlineInsertDeployStrategy()

    if isinstance(strategy, str):
        normalized_strategy = strategy.strip().lower()
        if normalized_strategy == COPY_CSV_DEPLOY_ARTIFACT_STRATEGY:
            _reject_unexpected_staging_schema(normalized_schema, COPY_CSV_DEPLOY_ARTIFACT_STRATEGY)
            return CopyCsvDeployStrategy()
        if normalized_strategy == INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY:
            if normalized_schema is None:
                raise ValueError(
                    "Deploy strategy 'inline_staging' requires a non-empty 'staging_target_schema'; "
                    "target table names exist in more than one schema"
                )
            return InlineStagingDeployStrategy(target_schema=normalized_schema)
        raise ValueError(
            "Unsupported deploy strategy "
            f"'{strategy}'; expected '{DEFAULT_DEPLOY_ARTIFACT_STRATEGY}', '{COPY_CSV_DEPLOY_ARTIFACT_STRATEGY}', "
            f"or '{INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY}'"
        )

    return strategy


def _validate_staging_target_schema(staging_target_schema: str | None) -> str | None:
    """Return a validated schema identifier or ``None``."""
    if staging_target_schema is None:
        return None
    if not isinstance(staging_target_schema, str) or not staging_target_schema.strip():
        raise ValueError("'staging_target_schema' must be a non-empty string when provided")
    normalized = staging_target_schema.strip()
    if not SAFE_SCHEMA_NAME_PATTERN.fullmatch(normalized):
        raise ValueError(f"Unsafe 'staging_target_schema' value '{normalized}'; expected only letters, digits, and underscores")
    return normalized


def _reject_unexpected_staging_schema(staging_target_schema: str | None, strategy_name: str) -> None:
    """Reject a staging schema supplied for a strategy that does not stage."""
    if staging_target_schema is not None:
        raise ValueError(f"Deploy strategy '{strategy_name}' does not accept 'staging_target_schema'")


def _build_revert_placeholder_sql() -> str:
    """Build the revert placeholder that fails loudly."""
    return "\n".join(
        [
            "BEGIN;",
            "DO $$ BEGIN",
            "    RAISE EXCEPTION 'Rollback is not implemented for this MVP Delivery change package.';",
            "END $$;",
            "ROLLBACK;",
        ]
    )


def _build_verify_placeholder_sql() -> str:
    """Build the verify placeholder that fails loudly."""
    return "\n".join(
        [
            "BEGIN;",
            "DO $$ BEGIN",
            "    RAISE EXCEPTION 'Verification is not implemented for this MVP Delivery change package.';",
            "END $$;",
            "ROLLBACK;",
        ]
    )


def _block_dry_run_deploy(deploy_sql_body: str) -> str:
    """Return the deploy body with an error as the first statement after ``BEGIN;``.

    PostgreSQL then rejects the rest of the transaction, so no row or sequence changes. Raises
    ValueError when the body does not start a transaction.
    """
    begin = "BEGIN;\n"
    if not deploy_sql_body.startswith(begin):
        raise ValueError("The deploy SQL of a dry run must start with 'BEGIN;'")
    block = [
        "DO $dry_run$",
        "BEGIN",
        "    RAISE EXCEPTION 'This change request is from a dry run. It has placeholder IDs and must not be deployed.';",
        "END",
        "$dry_run$;",
    ]
    return begin + "\n".join(block) + "\n" + deploy_sql_body.removeprefix(begin)


def _build_deploy_artifact_payload(
    *,
    strategy_name: str,
    submission_context: SubmissionContext,
    deploy_sql_body: str,
    statements: list[str],
    artifact_metadata: dict[str, object] | None = None,
    metadata: dict[str, object] | None = None,
    revert_placeholder_sql: str | None = None,
    verify_placeholder_sql: str | None = None,
    bundle_files: dict[str, str] | None = None,
) -> DeployArtifact:
    """Build a deploy artifact with shared metadata for all renderer strategies."""
    payload_metadata = _base_deploy_metadata(submission_context, strategy_name)
    if metadata:
        payload_metadata.update(metadata)

    payload_artifact_metadata = _base_deploy_artifact_metadata(submission_context, strategy_name)
    if artifact_metadata:
        payload_artifact_metadata.update(artifact_metadata)

    if submission_context.dry_run:
        deploy_sql_body = _block_dry_run_deploy(deploy_sql_body)
        payload_artifact_metadata["dry_run"] = True

    return DeployArtifact(
        deploy_sql=_render_sql_file("deploy", submission_context, deploy_sql_body),
        statements=statements,
        metadata=payload_metadata,
        revert_sql=_render_sql_file("revert", submission_context, revert_placeholder_sql or _build_revert_placeholder_sql()),
        verify_sql=_render_sql_file("verify", submission_context, verify_placeholder_sql or _build_verify_placeholder_sql()),
        metadata_artifact=payload_artifact_metadata,
        bundle_files=bundle_files or {},
    )


def _base_deploy_metadata(submission_context: SubmissionContext, strategy_name: str) -> dict[str, object]:
    """Build the shared runtime metadata for a rendered deploy artifact."""
    return {
        "submission_name": submission_context.submission_name,
        "project_name": submission_context.project_name,
        "timestamp": submission_context.timestamp.isoformat(),
        "binding_set_uuid": submission_context.binding_set_uuid,
        "change_request_name": submission_context.change_request_name,
        "scope_name": submission_context.scope_name,
        "run_id": submission_context.run_id,
        "deploy_strategy": strategy_name,
        "non_revertible": True,
        "verify_placeholder": True,
    }


def _base_deploy_artifact_metadata(submission_context: SubmissionContext, strategy_name: str) -> dict[str, object]:
    """Build the shared persisted metadata artifact payload for a rendered deploy artifact."""
    return {
        "artifact_type": "mvp_delivery_change_package",
        "contract_version": 1,
        "deploy_strategy": strategy_name,
        "non_revertible": True,
        "verify_placeholder": True,
        "submission_name": submission_context.submission_name,
        "project_name": submission_context.project_name,
        "binding_set_uuid": submission_context.binding_set_uuid,
        "change_request_name": submission_context.change_request_name,
        "scope_name": submission_context.scope_name,
        "run_id": submission_context.run_id,
        "cr_name": _artifact_directory_name(submission_context),
        "datatype": _resolved_datatype(submission_context),
        "identifier": _resolved_identifier(submission_context),
        "dispatch_date": submission_context.timestamp.date().isoformat(),
        "description": _resolved_description(submission_context),
        "issue_identifier": _resolved_issue_identifier(submission_context),
    }


def _direct_fk_metadata(change_package: ChangeRequestPackage, target_model: TargetModel) -> dict[str, object]:
    """Return manifest entries for direct FKs with a non-null packaged value."""
    used_foreign_keys: list[dict[str, str]] = []
    for direct_fk in change_package.direct_foreign_keys:
        package_table = change_package.tables.get(direct_fk.source_entity)
        source_spec = target_model.entities.get(direct_fk.source_entity)
        if package_table is None or source_spec is None or direct_fk.column_name not in package_table.frame.columns:
            continue
        column_spec = source_spec.columns.get(direct_fk.column_name)
        if column_spec is not None and column_spec.generated:
            continue
        used = False
        for iter_index, row in package_table.frame.iterrows():
            row_index = cast(int, iter_index)
            if _is_update_row(package_table, row_index):
                assigned_columns = update_assignment_columns(row, source_spec.public_id or "", package_table.mutable_fields)
                if direct_fk.column_name not in assigned_columns:
                    continue
            elif package_table.row_states.loc[row_index] not in {
                ChangeRowState.NEWLY_ALLOCATED_ENTITY,
                ChangeRowState.DERIVED_BRIDGE_ROW,
                ChangeRowState.PENDING_DEPLOYMENT_ID,
            }:
                continue
            if pd.notna(row[direct_fk.column_name]):
                used = True
                break
        if not used:
            continue
        used_foreign_keys.append(
            {
                "source_entity": direct_fk.source_entity,
                "target_entity": direct_fk.target_entity,
                "column": direct_fk.column_name,
            }
        )

    if not used_foreign_keys:
        return {}
    return {
        "direct_target_id_foreign_keys": sorted(
            used_foreign_keys,
            key=lambda item: (item["source_entity"], item["target_entity"], item["column"]),
        )
    }


def _common_contract_metadata(
    submission_context: SubmissionContext,  # pylint: disable=unused-argument
    *,
    statements: list[str],
    bundle_files: dict[str, str],
    table_order: list[str] | None = None,
    row_counts: dict[str, int] | None = None,
) -> dict[str, object]:
    """Build the shared contract metadata expected in the manifest."""
    file_paths = sorted(bundle_files)
    checksums = {path: sha256(encode_bundle_file_content(path, content)).hexdigest() for path, content in bundle_files.items()}
    resolved_row_counts = row_counts or {}
    resolved_table_order = table_order or []
    return {
        "files": file_paths,
        "checksums": checksums,
        "row_counts": resolved_row_counts,
        "table_order": resolved_table_order,
        "payload_format": "csv",
        "payload_encoding": "utf-8",
        "payload_delimiter": "\t",
        "payload_compression": "gzip" if bundle_files else None,
        "header_row": False,
        "payload_null_rule": "unquoted_empty_field",
        "payload_empty_string_rule": "quoted_empty_field",
        "sccs_runtime_assumption": "psql+zcat",
        "statement_count": len(statements),
    }


def _render_sql_file(file_type: str, submission_context: SubmissionContext, body: str) -> str:
    """Render a CR SQL file with the standard metadata header."""
    header_lines = [
        f"-- {file_type} {_resolved_datatype(submission_context)}: {_artifact_directory_name(submission_context)}",
        "/***************************************************************************",
        f"  Author            {_resolved_author(submission_context)}",
        f"  Date              {submission_context.timestamp.date().isoformat()}",
        f"  Description       {_resolved_description(submission_context)}",
        (f"  Issue             https://github.com/humlab-sead/sead_change_control/issues/{_resolved_issue_identifier(submission_context)}"),
        "***************************************************************************/",
        "",
    ]
    return "\n".join(header_lines) + body


def _resolved_datatype(submission_context: SubmissionContext) -> str:
    return submission_context.datatype or submission_context.project_name


def _resolved_identifier(submission_context: SubmissionContext) -> str:
    return submission_context.identifier or _artifact_directory_name(submission_context)


def _resolved_description(submission_context: SubmissionContext) -> str:
    return submission_context.description or submission_context.submission_name


def _resolved_issue_identifier(submission_context: SubmissionContext) -> str:
    return submission_context.issue_identifier or "NNN"


def _resolved_author(submission_context: SubmissionContext) -> str:
    return submission_context.author or "unknown"


def _declared_column_types(entity_spec: EntitySpec) -> dict[str, str | None]:
    """Return the declared target type for each column of one entity."""
    return {column_name: column_spec.type for column_name, column_spec in entity_spec.columns.items()}


def _render_insert_statement(
    table_name: str,
    row: pd.Series,
    generated_columns: set[str] | None = None,
    column_types: dict[str, str | None] | None = None,
) -> str:
    """Render a single INSERT statement from a projected row."""
    declared_types = column_types or {}
    columns = _renderable_columns(row, generated_columns)
    if not columns:
        return _render_default_insert_statement(table_name)
    identifiers = ", ".join(_quote_identifier(column) for column in columns)
    values = ", ".join(_render_literal(row[column], declared_types.get(column)) for column in columns)
    return f"INSERT INTO {_quote_identifier(table_name)} ({identifiers}) VALUES ({values});"


def _render_default_insert_statement(table_name: str) -> str:
    """Render an INSERT that lets the target table supply every column value."""
    return f"INSERT INTO {_quote_identifier(table_name)} DEFAULT VALUES;"


def _render_update_statement(
    table_name: str,
    row: pd.Series,
    public_id_column: str | None,
    mutable_fields: list[str] | None,
    column_types: dict[str, str | None] | None = None,
    public_uuid_column: str | None = None,
) -> str:
    """Render an UPDATE for an accepted existing-row update that fails when it matches no row.

    Never sets the UUID column.
    """
    if not public_id_column:
        raise ValueError(f"Cannot render update statement for '{table_name}' without public_id metadata")
    if public_id_column not in row.index:
        raise ValueError(
            f"Cannot render update statement for '{table_name}' because '{public_id_column}' is missing from the projected row"
        )

    declared_types = column_types or {}
    set_columns = [column for column in update_assignment_columns(row, public_id_column, mutable_fields) if column != public_uuid_column]
    if not set_columns:
        raise ValueError(f"Cannot render update statement for '{table_name}' because no mutable columns were available")

    assignments = ", ".join(
        f"{_quote_identifier(column)} = {_render_literal(row[column], declared_types.get(column))}" for column in set_columns
    )
    id_literal = _render_literal(row[public_id_column], declared_types.get(public_id_column))
    update_sql = f"UPDATE {_quote_identifier(table_name)} SET {assignments} WHERE {_quote_identifier(public_id_column)} = {id_literal};"
    return render_guarded_update(update_sql, table_name, public_id_column, id_literal)


def _render_final_checks(change_package: ChangeRequestPackage, target_model: TargetModel) -> list[str]:
    """Return the blocks that run after all inserts and updates: reference checks, then tracked-row records."""
    return _render_written_reference_checks(change_package, target_model) + render_tracked_records(change_package, target_model)


def _render_written_reference_checks(change_package: ChangeRequestPackage, target_model: TargetModel) -> list[str]:
    """Return one check per column with ``reference_entity`` for which the package writes an ID."""
    statements: list[str] = []
    for entity_name, package_table in change_package.tables.items():
        entity_spec = target_model.entities[entity_name]
        for column, column_spec in entity_spec.columns.items():
            if column_spec.reference_entity is None or column not in package_table.frame.columns:
                continue
            ids = _written_reference_ids(package_table, entity_spec, column)
            if not ids:
                continue
            referenced_spec = target_model.entities[column_spec.reference_entity]
            values = ", ".join(f"({value})" for value in ids)
            statements.append(
                render_reference_check(
                    source_table=entity_spec.target_table or entity_name,
                    column=column,
                    referenced_rows=f"(VALUES {values}) AS referenced({_quote_identifier(column)})",
                    target_relation=_quote_identifier(str(referenced_spec.target_table)),
                    target_id_column=str(referenced_spec.public_id),
                )
            )
    return statements


def _written_reference_ids(package_table: ChangeRequestTable, entity_spec: EntitySpec, column: str) -> list[str]:
    """Return the distinct non-null IDs that the package writes to one column, as SQL literals.

    An updated row counts only when the update sets the column.
    """
    generated_columns = {name for name, column_spec in entity_spec.columns.items() if column_spec.generated}
    ids: dict[str, None] = {}
    for row_index, row in package_table.frame.iterrows():
        if _is_update_row(package_table, row_index):
            written = column in update_assignment_columns(row, entity_spec.public_id or "", package_table.mutable_fields)
        else:
            written = column in _insert_row_columns(package_table, row_index, generated_columns)
        value = cast(Any, package_table.frame.at[row_index, column])
        if written and pd.notna(value):
            ids[_render_id_literal(value)] = None
    return list(ids)


def _render_id_literal(value: object) -> str:
    """Render one referenced ID so that the values of a column compare as integers."""
    if isinstance(value, Real) and not isinstance(value, bool) and float(value).is_integer():
        return str(int(value))
    return f"{_render_literal(value)}::bigint"


def _render_copy_statement(table_name: str, columns: list[str], relative_path: str) -> str:
    """Render a psql \\copy statement for a CSV sidecar file."""
    identifiers = ", ".join(_quote_identifier(column) for column in columns)
    return (
        f"\\copy {_quote_identifier(table_name)} ({identifiers}) "
        f"FROM program 'zcat -qac {_quote_copy_path(relative_path)}' "
        "WITH (FORMAT csv, DELIMITER E'\\t', ENCODING 'utf-8');"
    )


def _render_copy_csv_bundle_file(
    frame: pd.DataFrame,
    columns: list[str],
    column_types: dict[str, str | None] | None = None,
) -> str:
    """Render a tab-delimited PostgreSQL CSV payload sidecar file for a prepared table."""
    declared_types = column_types or {}
    buffer = StringIO()

    for _, row in frame.loc[:, columns].iterrows():
        rendered_fields = [_render_copy_csv_field(row[column], declared_types.get(column)) for column in columns]
        buffer.write("\t".join(rendered_fields))
        buffer.write("\n")

    return buffer.getvalue()


def _render_copy_csv_field(value: object, column_type: str | None = None) -> str:
    """Render one field according to the hardened copy_csv contract."""
    scalar_value = cast(Any, value)
    if value is None or pd.isna(scalar_value):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Integral):
        return str(value)
    if isinstance(value, Real):
        return _render_copy_csv_real(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        return _quote_copy_csv_text(_render_copy_csv_timestamp(pd.Timestamp(value), column_type))

    return _quote_copy_csv_text(str(value))


def _render_copy_csv_timestamp(value: pd.Timestamp, column_type: str | None = None) -> str:
    """Render pandas timestamps using the target column type and copy_csv date-only contract."""
    if is_timezone_aware_type(column_type):
        raise ValueError(f"Target column type '{column_type}' is timezone-aware; normalized values must target a timezone-naive column")
    if is_date_type(column_type):
        return value.date().isoformat()

    naive_value = drop_timezone(value)
    if not normalize_column_type(column_type) and is_midnight(naive_value):
        return naive_value.date().isoformat()

    return naive_value.isoformat()


def _render_copy_csv_real(value: Real) -> str:
    """Render real numbers without scientific notation while preserving input precision."""
    rendered = str(value)

    if "e" in rendered.lower():
        try:
            rendered = format(Decimal(rendered), "f")
        except InvalidOperation:
            rendered = format(value, "f")

    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")

    return "0" if rendered == "-0" else rendered


def _package_row_masks(package_table: ChangeRequestTable) -> tuple[pd.Series, pd.Series]:
    """Return the insert and update masks for one packaged table."""
    insert_mask = package_table.row_states.isin({ChangeRowState.NEWLY_ALLOCATED_ENTITY, ChangeRowState.DERIVED_BRIDGE_ROW})
    update_mask = pd.Series(False, index=package_table.frame.index)
    if package_table.planned_actions is not None:
        update_mask = package_table.planned_actions == PlannedRowAction.UPDATE_EXISTING_CANDIDATE
    return insert_mask, update_mask


def _is_update_row(package_table: ChangeRequestTable, row_index: object) -> bool:
    """Return True when one packaged row should be rendered as an UPDATE statement."""
    if package_table.planned_actions is None:
        return False
    return package_table.planned_actions.loc[row_index] == PlannedRowAction.UPDATE_EXISTING_CANDIDATE  # type: ignore


def update_assignment_columns(row: pd.Series, public_id_column: str, mutable_fields: list[str] | None) -> list[str]:
    """Return the columns that should be updated for one existing-row update."""
    if mutable_fields is not None:
        columns: list[str] = []
        for column_name in mutable_fields:
            if not isinstance(column_name, str) or not column_name.strip():
                continue
            if column_name in {public_id_column, "system_id"}:
                continue
            if column_name not in row.index:
                continue
            if f"{column_name}__existing" not in row.index:
                continue
            columns.append(column_name)
        return columns

    columns: list[str] = []
    for column_name in row.index:
        if str(column_name).startswith("_"):
            continue
        if column_name in {public_id_column, "system_id"}:
            continue
        if str(column_name).endswith("__existing"):
            continue
        if f"{column_name}__existing" not in row.index:
            continue
        columns.append(str(column_name))
    return columns


def _quote_copy_path(value: str) -> str:
    """Escape a relative artifact path for use inside a quoted \\copy path literal."""
    return value.replace("'", "''")


def _quote_copy_csv_text(value: str) -> str:
    """Quote and escape text according to PostgreSQL CSV rules with tab delimiter."""
    if value == "":
        return '""'

    needs_quotes = any(character in value for character in ("\t", "\n", "\r", '"'))
    escaped = value.replace('"', '""')
    return f'"{escaped}"' if needs_quotes else escaped


def _build_bundle_payload_relative_path(bundle_name: str, table_name: str) -> str:
    """Build a safe relative payload path for a rendered CSV sidecar."""
    validated_table_name = _validate_bundle_table_name(table_name)
    return f"{bundle_name}/{validated_table_name}.gz"


def _validate_bundle_table_name(table_name: str) -> str:
    """Reject table names that are unsafe to embed in bundle paths or shell commands."""
    if SAFE_BUNDLE_TABLE_NAME_PATTERN.fullmatch(table_name):
        return table_name

    raise ValueError(f"Unsafe table name '{table_name}' for copy_csv deploy artifact; expected only letters, digits, and underscores")


def _artifact_directory_name(submission_context: SubmissionContext) -> str:
    """Build the artifact directory name used by emitted deploy bundles."""
    return resolve_bundle_name(submission_context)
