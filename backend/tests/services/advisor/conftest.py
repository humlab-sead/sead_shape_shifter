"""Shared setup for the Advisor tests."""

import pytest

from backend.app.services.advisor.tools import base


@pytest.fixture(autouse=True)
def no_progress_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not wait for a page that shows the progress."""
    monkeypatch.setattr(base, "PROGRESS_PAUSE_SECONDS", 0)
