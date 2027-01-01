"""Tests for the text that the Advisor sends to the model."""

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import numpy as np
import pandas as pd
import pytest
import yaml
from ruamel.yaml.comments import CommentedSeq

from backend.app.core.config import settings
from backend.app.services.advisor.outbound import MAX_MODEL_TEXT_LENGTH, prepare_for_model
from backend.app.services.yaml_service import get_yaml_service

SHARED_DATA = "/srv/shape-shifter/shared/shared-data"


@pytest.fixture(autouse=True)
def resolver_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the variables that project files may reference known values."""
    monkeypatch.setattr(settings, "RESOLVER_ALLOWED_ENV_VARS", "APPLICATION_ROOT,GLOBAL_DATA_DIR,SEAD_HOST,SEAD_PORT,SEAD_DBNAME,SEAD_USER")
    monkeypatch.setenv("APPLICATION_ROOT", "/srv/shape-shifter")
    monkeypatch.setenv("GLOBAL_DATA_DIR", SHARED_DATA)
    monkeypatch.setenv("SEAD_HOST", "db.internal.test")
    monkeypatch.setenv("SEAD_PORT", "5433")
    monkeypatch.setenv("SEAD_DBNAME", "sead_test")
    monkeypatch.setenv("SEAD_USER", "bob")


def test_password_in_connection_url_is_removed() -> None:
    """Error text from a database driver can contain a full connection URL."""
    text = prepare_for_model("cannot connect to postgresql+psycopg://reader:hunter2@other.test:5432/app")

    assert "hunter2" not in text
    assert "other.test" in text


def test_password_line_in_multiline_yaml_is_removed() -> None:
    """Only the credential is removed, and line breaks are kept."""
    text = prepare_for_model("host: other.test\npassword: hunter2\ndatabase: app\n")

    assert text == "host: other.test\npassword: [REDACTED]\ndatabase: app\n"


@pytest.mark.parametrize("password", ["hunter2 with spaces", "hunter2,tail", "hunter2\nwith tail", ["hunter2", "tail"], "${DB_TAIL}"])
def test_credential_fields_are_removed_completely(password: object) -> None:
    """A credential field in structured data is removed whatever its value looks like."""
    text = prepare_for_model({"source": {"password": password, "database": "app"}})

    assert "hunter2" not in text
    assert "tail" not in text.lower()
    assert "database: app" in text


@pytest.mark.parametrize("quote", ["'", '"'])
@pytest.mark.parametrize(
    "wrap",
    [
        pytest.param(lambda text: {"message": text}, id="value"),
        pytest.param(lambda text: {"issues": [{"message": text}]}, id="nested value"),
        pytest.param(lambda text: [text], id="list item"),
        pytest.param(lambda text: {text: "found"}, id="key"),
        pytest.param(lambda text: {"error": ValueError(text)}, id="converted value"),
        pytest.param(lambda text: text, id="text"),
    ],
)
def test_quoted_password_in_a_text_is_removed_completely(wrap: Callable[[str], Any], quote: str) -> None:
    """A line break makes YAML put the text in quotation marks and change those around the password."""
    text = prepare_for_model(wrap(f'Login failed\nit\'s "x", password = {quote}first hunter2{quote} for app'))

    assert "Login failed" in text
    assert "first" not in text
    assert "hunter2" not in text
    assert "for app" in text


def test_structured_values_become_yaml_and_the_input_is_unchanged() -> None:
    """Mappings are written as YAML in their own order."""
    value = {"type": "fixed", "columns": ["name", "code"], "api_key": "k-123", "label": "Växt"}

    text = prepare_for_model(value)

    assert text == "type: fixed\ncolumns: [name, code]\napi_key: [REDACTED]\nlabel: Växt\n"
    assert value == {"type": "fixed", "columns": ["name", "code"], "api_key": "k-123", "label": "Växt"}
    assert not isinstance(value["columns"], CommentedSeq)


@pytest.mark.parametrize(
    "value, text",
    [
        pytest.param(pd.Timestamp("2026-05-04 03:02:01"), "2026-05-04 03:02:01", id="Timestamp"),
        pytest.param(pd.NaT, "NaT", id="NaT"),
        pytest.param(Decimal("1.50"), "1.50", id="Decimal"),
        pytest.param(UUID("12345678-1234-5678-1234-567812345678"), "12345678-1234-5678-1234-567812345678", id="UUID"),
        pytest.param(b"raw", "b'raw'", id="bytes"),
        pytest.param(np.int64(7), "7", id="NumPy integer"),
        pytest.param(np.float64(1.5), "1.5", id="NumPy float"),
    ],
)
def test_values_that_yaml_cannot_write_become_text(value: Any, text: str) -> None:
    """One failed write would damage the YAML writer that also saves the project files."""
    as_value = prepare_for_model({"found": value, "listed": [value]})
    as_key = prepare_for_model({value: "found"})

    assert yaml.safe_load(as_value) == {"found": text, "listed": [text]}
    assert yaml.safe_load(as_key) == {text: "found"}
    assert text in prepare_for_model(value)
    assert get_yaml_service().dumps({"a": 1}) == "a: 1\n"


def test_ordinary_values_keep_their_type() -> None:
    """A number, date or missing value must not look like text to the model."""
    value = {
        "number": 1,
        "share": 0.5,
        "used": True,
        "missing": None,
        "day": date(2026, 5, 4),
        "time": datetime(2026, 5, 4, 3, 2),
        7: "key",
    }

    assert yaml.safe_load(prepare_for_model(value)) == value
    assert prepare_for_model(7) == "7"


def test_credential_field_is_recognized_when_its_name_is_converted() -> None:
    """A column name from a data frame can be a NumPy string."""
    assert "hunter2" not in prepare_for_model({np.str_("password"): "hunter2 with spaces"})


def test_resolved_values_are_replaced_by_their_variable() -> None:
    """The longest matching value is replaced, so nested directories keep the most specific name."""
    text = prepare_for_model(f"File not found: {SHARED_DATA}/sites.csv in /srv/shape-shifter/logs on db.internal.test")

    assert text == "File not found: ${GLOBAL_DATA_DIR}/sites.csv in ${APPLICATION_ROOT}/logs on ${SEAD_HOST}"


def test_only_whole_tokens_are_replaced() -> None:
    """A longer word that contains a value is ordinary project text."""
    assert prepare_for_model("sead_test, sead_test_2, my_sead_test") == "${SEAD_DBNAME}, sead_test_2, my_sead_test"


def test_short_and_numeric_values_are_kept() -> None:
    """Replacing a port number or a three-letter name would damage ordinary text."""
    assert prepare_for_model("bob has 5433 rows") == "bob has 5433 rows"


def test_directives_are_unchanged() -> None:
    """Directives show how the project is configured and contain no resolved value."""
    value = {"host": "${SEAD_HOST}", "values": "@load: ${GLOBAL_DATA_DIR}/sites.csv", "keys": "@value: entities.site.keys"}

    text = prepare_for_model(value)

    assert "${SEAD_HOST}" in text
    assert "@load: ${GLOBAL_DATA_DIR}/sites.csv" in text
    assert "@value: entities.site.keys" in text


def test_text_over_the_limit_is_cut_and_says_so() -> None:
    """The model must be able to tell that something is missing."""
    text = prepare_for_model("a" * (MAX_MODEL_TEXT_LENGTH + 1))

    body, notice = text.split("\n")
    assert body == "a" * MAX_MODEL_TEXT_LENGTH
    assert "cut" in notice.lower()
    assert "40,001" in notice


def test_text_at_the_limit_is_not_cut() -> None:
    """The limit itself is allowed."""
    text = "a" * MAX_MODEL_TEXT_LENGTH

    assert prepare_for_model(text) == text
