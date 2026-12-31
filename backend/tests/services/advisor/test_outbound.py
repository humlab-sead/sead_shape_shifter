"""Tests for the text that the Advisor sends to the model."""

import pytest
from ruamel.yaml.comments import CommentedSeq

from backend.app.core.config import settings
from backend.app.services.advisor.outbound import MAX_MODEL_TEXT_LENGTH, prepare_for_model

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


def test_structured_values_become_yaml_and_the_input_is_unchanged() -> None:
    """Mappings are written as YAML in their own order."""
    value = {"type": "fixed", "columns": ["name", "code"], "api_key": "k-123", "label": "Växt"}

    text = prepare_for_model(value)

    assert text == "type: fixed\ncolumns: [name, code]\napi_key: [REDACTED]\nlabel: Växt\n"
    assert value == {"type": "fixed", "columns": ["name", "code"], "api_key": "k-123", "label": "Växt"}
    assert not isinstance(value["columns"], CommentedSeq)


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
