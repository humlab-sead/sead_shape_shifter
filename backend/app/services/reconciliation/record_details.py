"""Turns the values of one SEAD record, as the Authority Service returns them, into the API model."""

from typing import Any

from backend.app.models.reconciliation import ReconciliationRecordDetails

_NAME_COLUMNS = ("Name", "Place Name", "Region", "Title")
_PROPERTY_IDS = {"Latitude": "latitude", "Longitude": "longitude", "National ID": "national_id", "place_names": "place_name"}


def record_details_from_values(values: dict[str, Any], record_type: str, target_id: int) -> ReconciliationRecordDetails:
    """Build the record details from the service's column values.

    The name is the first filled name column. `ID`, `Description` and the name column are not
    repeated in `fields`; coordinate, national ID and place columns are renamed to property IDs.
    """
    name_column = next((column for column in _NAME_COLUMNS if str(values.get(column) or "").strip()), None)
    description = values.get("Description")
    used = {"ID", "Description", name_column}
    return ReconciliationRecordDetails(
        target_id=target_id,
        type=record_type,
        name=None if name_column is None else str(values[name_column]),
        description=None if description is None else str(description),
        fields={_PROPERTY_IDS.get(column, column): value for column, value in values.items() if column not in used},
    )
