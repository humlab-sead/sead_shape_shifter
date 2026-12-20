"""Build submission metadata tables for SEAD change requests."""

import pandas as pd

from ingesters.sead_change_request.contracts import SourceTableBundle, SubmissionContext

PENDING_SUBMISSION_STATE_ID = 1
DERIVED_REFERENCE_TABLES = frozenset({"submission_state", "data_provider"})
"""Derived tables whose rows only give an existing target ID. No row is written for them."""
DERIVED_SUBMISSION_TABLES = DERIVED_REFERENCE_TABLES | {"submission"}
SUBMISSION_BUSINESS_KEYS: tuple[str, ...] = ("submission_name",)
"""Key that identifies a submission in SIMS. A project cannot declare one, because it cannot supply the table."""


def build_submission_source_bundle(
    bundle: SourceTableBundle,
    submission_context: SubmissionContext,
    data_provider_id: int,
) -> SourceTableBundle:
    """Prepend derived submission tables and link new datasets to the submission.

    A ``data_provider`` table that holds only the trusted provider row is replaced by the derived one, because a
    saved project has to declare that row. Raises ValueError for any other table with a derived table's name.
    """
    reserved_names = set(DERIVED_SUBMISSION_TABLES.intersection(bundle.tables))
    if _is_trusted_provider_table(bundle.tables.get("data_provider"), data_provider_id, submission_context.data_provider_code):
        reserved_names.remove("data_provider")
    reserved_tables = sorted(reserved_names)
    if reserved_tables:
        raise ValueError("Source bundle contains reserved submission table(s): " + ", ".join(reserved_tables))
    if not submission_context.data_provider_code:
        raise ValueError("Submission context requires data_provider_code")

    submission_system_id = 1
    derived_tables: dict[str, pd.DataFrame] = {
        "submission_state": pd.DataFrame(
            {
                "system_id": [PENDING_SUBMISSION_STATE_ID],
                "submission_state_id": [PENDING_SUBMISSION_STATE_ID],
                "submission_state": ["Pending"],
            }
        ),
        "data_provider": pd.DataFrame(
            {
                "system_id": [1],
                "data_provider_id": [data_provider_id],
                "data_provider_code": [submission_context.data_provider_code],
            }
        ),
        "submission": pd.DataFrame(
            {
                "system_id": [submission_system_id],
                "submission_id": [None],
                "submission_state_id": [PENDING_SUBMISSION_STATE_ID],
                "biblio_id": [None],
                "upload_date": [submission_context.timestamp.date()],
                "submission_date": [None],
                "submission_identifier": [submission_context.identifier],
                "issue_identifier": [submission_context.issue_identifier],
                "author": [submission_context.author],
                "notes": [submission_context.description],
                "data_provider_id": [1],
                "submission_name": [submission_context.submission_name],
                "source_name": [submission_context.project_name],
                "data_types": [submission_context.datatype],
            }
        ),
    }

    source_tables: dict[str, pd.DataFrame] = {}
    for entity_name, source_frame in bundle.tables.items():
        if entity_name in DERIVED_SUBMISSION_TABLES:
            continue
        frame = source_frame.copy()
        if entity_name == "dataset":
            if "dataset_id" not in frame.columns:
                raise ValueError("Dataset table requires dataset_id before submission links can be derived")
            if "submission_id" not in frame.columns:
                frame["submission_id"] = pd.NA
            new_dataset_mask = frame["dataset_id"].isna()
            frame.loc[new_dataset_mask, "submission_id"] = submission_system_id
        source_tables[entity_name] = frame

    return SourceTableBundle(
        tables={**derived_tables, **source_tables},
        source_name=bundle.source_name,
        warnings=list(bundle.warnings),
    )


def _is_trusted_provider_table(table: pd.DataFrame | None, data_provider_id: int, data_provider_code: str | None) -> bool:
    """Return whether the table holds exactly one row with the trusted provider ID and code."""
    if table is None or len(table.index) != 1 or not {"data_provider_id", "data_provider_code"}.issubset(table.columns):
        return False
    row = table.iloc[0]
    return str(row["data_provider_id"]) == str(data_provider_id) and str(row["data_provider_code"]).strip() == data_provider_code
