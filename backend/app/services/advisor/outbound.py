"""Prepares everything that the Advisor sends to the model."""

import re
from datetime import date, datetime
from typing import Any

from backend.app.core.config import settings
from backend.app.services.yaml_service import get_yaml_service
from backend.app.utils.safe_logging import redact_credentials
from src.utility import replace_env_vars

MAX_MODEL_TEXT_LENGTH = 40_000

REDACTED = "[REDACTED]"
"""What the model gets instead of a credential. `redact_credentials` writes the same text."""

_MIN_REPLACED_VALUE_LENGTH = 4
_CREDENTIAL_FIELD = re.compile(r"(?i)(?:password|passwd|pwd|token|secret|api[_-]?key)$")
_YAML_TYPES = (type(None), bool, int, float, str, date, datetime)


def prepare_for_model(value: object) -> str:
    """Return a value as text that may be sent to the model.

    Mappings and lists are written as YAML. Credentials are removed, resolved environment values are
    replaced by their ${NAME}, and long text is cut with a note that says so. The input is not changed.
    """
    prepared = _copy_without_credentials(value)
    text = get_yaml_service().dumps(prepared) if isinstance(value, (dict, list, tuple)) else str(prepared)
    text = _restore_variable_names(redact_credentials(text))
    if len(text) > MAX_MODEL_TEXT_LENGTH:
        text = f"{text[:MAX_MODEL_TEXT_LENGTH]}\n[Cut: only the first {MAX_MODEL_TEXT_LENGTH:,} of {len(text):,} characters are shown.]"
    return text


def _copy_without_credentials(value: Any) -> Any:
    """Return a copy in which the whole value of each credential field is removed, and that can be written as YAML.

    The text patterns in `redact_credentials` stop at a space, comma or line break, so they would
    leave the rest of such a password in the YAML.
    """
    if isinstance(value, dict):
        return {
            key: REDACTED if isinstance(key, str) and _CREDENTIAL_FIELD.search(key) else _copy_without_credentials(item)
            for key, item in ((_as_yaml_value(name), item) for name, item in value.items())
        }
    if isinstance(value, (list, tuple)):
        return [_copy_without_credentials(item) for item in value]
    return _as_yaml_value(value)


def _as_yaml_value(value: Any) -> Any:
    """Return the value as text unless YAML can write its type. Credentials in a text are removed.

    A failed write leaves the YAML writer unusable, and the same writer saves the project files. Exact types are
    compared, because the writer also rejects subclasses such as the pandas `Timestamp`.

    The credentials are removed before the text is written, because YAML can change the quotation marks around a
    password. A part of the password would then no longer be recognized.
    """
    if type(value) not in _YAML_TYPES:
        value = str(value)
    return redact_credentials(value) if isinstance(value, str) else value


def _restore_variable_names(text: str) -> str:
    """Replace the current value of each variable that projects may reference with ${NAME}.

    Short and numeric values, such as a port number, are kept because they also occur in ordinary text.
    """
    allowed = settings.resolver_allowed_env_vars
    names: dict[str, str] = {}
    for name in sorted(allowed):
        value = replace_env_vars(f"${{{name}}}", env_prefix=settings.env_prefix, allowed_vars=allowed)
        if len(value) >= _MIN_REPLACED_VALUE_LENGTH and not value.isdigit():
            names.setdefault(value, name)
    if not names:
        return text

    # Longer values come first, so that a directory inside another one gets its own name.
    alternatives = "|".join(re.escape(value) for value in sorted(names, key=len, reverse=True))
    return re.sub(rf"(?<!\w)(?:{alternatives})(?!\w)", lambda match: f"${{{names[match.group()]}}}", text)
