"""Preview and batch runs must not stop at a missing business key value.

The editor preview and the single-pass data validation need every row, so that a missing key
value is shown as a finding instead of an exception. Dispatch and materialization keep the
enforcing default.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

from backend.app.services.shapeshift_service import ShapeShiftService
from src.model import ShapeShiftProject
from src.table_store import TableStore


@pytest.fixture(name="project")
def _project() -> ShapeShiftProject:
    return ShapeShiftProject(
        cfg={
            "metadata": {"data_provider_code": "provider-code", "provider_schema": "schema-code"},
            "entities": {"site": {"type": "entity", "keys": ["Fustel"], "columns": ["Fustel"]}},
        }
    )


@pytest.fixture(name="normalizer")
def _normalizer() -> MagicMock:
    normalizer = MagicMock()
    normalizer.table_store = TableStore({"site": pd.DataFrame({"Fustel": [None]})})
    normalizer.normalize = AsyncMock()
    return normalizer


@pytest.mark.asyncio
async def test_entity_preview_does_not_enforce_business_keys(project: ShapeShiftProject, normalizer: MagicMock) -> None:
    service = ShapeShiftService(project_service=MagicMock())

    with patch("backend.app.services.shapeshift_service.ShapeShifter", return_value=normalizer) as shape_shifter:
        await service.shapeshift(project, "site", TableStore())

    assert shape_shifter.call_args.kwargs["enforce_business_keys"] is False


@pytest.mark.asyncio
async def test_batch_run_does_not_enforce_business_keys(project: ShapeShiftProject, normalizer: MagicMock) -> None:
    service = ShapeShiftService(project_service=MagicMock())

    with patch("backend.app.services.shapeshift_service.ShapeShifter", return_value=normalizer) as shape_shifter:
        await service._normalize_batch(project, ["site"], TableStore(), continue_on_error=True)  # pylint: disable=protected-access

    assert shape_shifter.call_args.kwargs["enforce_business_keys"] is False
