"""Checks and records that run inside a change request when it is deployed.

Each check is a ``DO`` block that raises when the target database does not match what the change
request expects, so the deployment transaction stops and nothing is written.
"""

from collections.abc import Callable

from ingesters.sead_change_request.contracts import ChangeRequestPackage
from ingesters.sead_change_request.sql_rendering import quote_identifier, quote_string
from ingesters.sead_change_request.tracked_rows import tracked_insert_mask
from src.target_model.models import TargetModel

SUBMISSION_RECORD_TABLE = "tbl_submission_tracked_entities"
ENTITY_TYPE_TABLE = "tbl_tracked_entity_types"


def render_do_block(tag: str, body_lines: list[str]) -> str:
    """Return one ``DO`` statement with a dollar-quote tag that does not occur in the body.

    The body can contain project values, so a fixed tag could end the block early.
    """
    body = "\n".join(body_lines)
    quote = f"${tag}$"
    attempt = 0
    while quote in body:
        attempt += 1
        quote = f"${tag}_{attempt}$"
    return f"DO {quote}\n{body}\n{quote};"


def render_guarded_update(update_sql: str, table_name: str, public_id_column: str, id_literal: str) -> str:
    """Return an ``UPDATE`` that fails when it matches no row."""
    return render_do_block(
        "shape_shifter_update",
        [
            "BEGIN",
            f"    {update_sql}",
            "    IF NOT FOUND THEN",
            "        RAISE EXCEPTION 'Update of % matched no row with % = %',",
            f"            {quote_string(table_name)}, {quote_string(public_id_column)}, {id_literal};",
            "    END IF;",
            "END",
        ],
    )


def render_reference_check(
    *,
    source_table: str,
    column: str,
    referenced_rows: str,
    target_relation: str,
    target_id_column: str,
) -> str:
    """Return a check that fails when a written ID has no row in the referenced table.

    ``referenced_rows`` is the ``FROM`` item that supplies the written IDs as ``referenced``,
    in a column with the same name as the source column. Null IDs are allowed.
    """
    value = f"referenced.{quote_identifier(column)}"
    return render_do_block(
        "shape_shifter_reference",
        [
            "DECLARE",
            "    missing_id text;",
            "BEGIN",
            f"    SELECT {value} INTO missing_id",
            f"    FROM {referenced_rows}",
            f"    WHERE {value} IS NOT NULL",
            f"      AND NOT EXISTS (SELECT 1 FROM {target_relation} AS target WHERE target.{quote_identifier(target_id_column)} = {value})",
            f"    ORDER BY {value}",
            "    LIMIT 1;",
            "    IF FOUND THEN",
            "        RAISE EXCEPTION '%.% refers to a missing row with ID %',",
            f"            {quote_string(source_table)}, {quote_string(column)}, missing_id;",
            "    END IF;",
            "END",
        ],
    )


def render_tracked_records(
    change_package: ChangeRequestPackage,
    target_model: TargetModel,
    relation: Callable[[str], str] = quote_identifier,
) -> list[str]:
    """Return one block per entity that records its tracked inserts under the submission.

    ``relation`` turns a table name into the quoted relation name to write to. Each block fails
    when it records fewer rows than the entity adds, which happens when the target database does
    not have the entity type.

    Covers the entities that declare ``public_uuid``. ``tracked_row_diagnostics`` stops a run
    that adds tracked rows to any other entity before SQL is rendered. Raises ``ValueError`` when
    a covered row lacks a UUID or the package lacks a submission ID.
    """
    statements: list[str] = []
    for entity_name, package_table in change_package.tables.items():
        spec = target_model.entities[entity_name]
        mask = tracked_insert_mask(spec, package_table.row_states)
        column = spec.public_uuid
        if not column or not mask.any():
            continue

        if (
            change_package.submission_id is None
            or column not in package_table.frame.columns
            or package_table.frame.loc[mask, column].isna().any()
        ):
            raise ValueError(f"Cannot record the tracked rows of '{entity_name}': each needs a UUID and the package a submission ID")

        uuids = [str(value) for value in package_table.frame.loc[mask, column]]
        values = ", ".join(f"({quote_string(value)})" for value in uuids)
        statements.append(
            render_do_block(
                "shape_shifter_record",
                [
                    "DECLARE",
                    "    recorded_count bigint;",
                    "BEGIN",
                    f'    INSERT INTO {relation(SUBMISSION_RECORD_TABLE)} ("submission_id", "tracked_entity_type_id", "entity_uuid")',
                    f'    SELECT {change_package.submission_id}, entity_type."tracked_entity_type_id", added.entity_uuid::uuid',
                    f"    FROM {relation(ENTITY_TYPE_TABLE)} AS entity_type",
                    f"    CROSS JOIN (VALUES {values}) AS added(entity_uuid)",
                    f'    WHERE entity_type."entity_type" = {quote_string(entity_name)};',
                    "    GET DIAGNOSTICS recorded_count = ROW_COUNT;",
                    f"    IF recorded_count <> {len(uuids)} THEN",
                    "        RAISE EXCEPTION 'Recorded % of % tracked row(s) of %',",
                    f"            recorded_count, {len(uuids)}, {quote_string(entity_name)};",
                    "    END IF;",
                    "END",
                ],
            )
        )
    return statements
