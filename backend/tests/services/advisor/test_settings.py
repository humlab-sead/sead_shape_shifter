"""Tests for the Advisor settings."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings

URL = "http://model.test/v1"
MODEL = "test-model"


def make_settings(tmp_path: Path, **values: Any) -> Settings:
    """Create settings that ignore the local .env file."""
    return Settings(_env_file=None, APPLICATION_ROOT=tmp_path, **values)  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize(
    ("base_url", "model", "expected"),
    [
        (URL, MODEL, True),
        (None, None, False),
        (URL, None, False),
        (None, MODEL, False),
        ("", MODEL, False),
        (URL, "  ", False),
    ],
)
def test_advisor_is_enabled_only_with_url_and_model(tmp_path: Path, base_url: str | None, model: str | None, expected: bool) -> None:
    """A missing or blank URL or model turns the Advisor off."""
    settings = make_settings(tmp_path, ADVISOR_BASE_URL=base_url, ADVISOR_MODEL=model)

    assert settings.advisor_enabled is expected


def test_advisor_defaults(tmp_path: Path) -> None:
    """The Advisor is off by default and has conservative limits."""
    settings = make_settings(tmp_path)

    assert settings.advisor_enabled is False
    assert settings.advisor_api_key is None
    assert settings.ADVISOR_REASONING_EFFORT == "low"
    assert settings.ADVISOR_MAX_CONCURRENT_QUESTIONS == 2
    assert settings.ADVISOR_TIMEOUT_SECONDS == 180


def test_advisor_settings_are_read_from_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The settings use the SHAPE_SHIFTER_ prefix."""
    monkeypatch.setenv("SHAPE_SHIFTER_ADVISOR_BASE_URL", URL)
    monkeypatch.setenv("SHAPE_SHIFTER_ADVISOR_MODEL", MODEL)
    monkeypatch.setenv("SHAPE_SHIFTER_ADVISOR_API_KEY", "key-value")
    monkeypatch.setenv("SHAPE_SHIFTER_ADVISOR_REASONING_EFFORT", "high")

    settings = make_settings(tmp_path)

    assert settings.advisor_enabled is True
    assert settings.advisor_api_key == "key-value"
    assert settings.ADVISOR_REASONING_EFFORT == "high"
    assert "key-value" not in repr(settings)


def test_blank_advisor_api_key_counts_as_unset(tmp_path: Path) -> None:
    """The example environment files leave the key empty."""
    assert make_settings(tmp_path, ADVISOR_API_KEY=" ").advisor_api_key is None


@pytest.mark.parametrize(
    "values",
    [{"ADVISOR_REASONING_EFFORT": "extreme"}, {"ADVISOR_MAX_CONCURRENT_QUESTIONS": 0}, {"ADVISOR_TIMEOUT_SECONDS": 0}],
)
def test_invalid_advisor_settings_are_rejected(tmp_path: Path, values: dict[str, Any]) -> None:
    """An unknown effort or a limit below one stops startup."""
    with pytest.raises(ValidationError):
        make_settings(tmp_path, **values)
