"""Rejects a proposed Binding Set when a Change Request run closes it without confirming."""

from dataclasses import dataclass
from typing import Any

import httpx
from loguru import logger

BINDING_SET_REJECTED_MESSAGE = "Binding Set '{binding_set_uuid}' was rejected. Start the next run with a new run_id."
BINDING_SET_REJECT_FAILED_MESSAGE = "Binding Set '{binding_set_uuid}' could not be rejected ({reason})."
BINDING_SET_REJECT_MANUAL_HINT = " Reject it in SIMS by hand before the next run for the same rows."


@dataclass(frozen=True, slots=True)
class BindingSetRejection:
    """Outcome of one attempt to reject a proposed Binding Set."""

    rejected: bool
    message: str


def is_rejectable_binding_set(sims_client: Any | None, binding_set_uuid: str | None, binding_set_state: str | None) -> bool:
    """Returns True only for a SIMS-reported proposed Binding Set; every other state keeps the set."""
    return sims_client is not None and bool(binding_set_uuid) and binding_set_state == "proposed"


async def reject_binding_set(sims_client: Any, binding_set_uuid: str) -> BindingSetRejection:
    """Calls SIMS once to reject the Binding Set and returns the outcome and diagnostic text.

    Never raises: a failed reject returns a message that names the set, so the original failure stays.
    """
    try:
        state = await sims_client.reject_binding_set(binding_set_uuid)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        reason = _reject_failure_reason(exc)
        logger.warning(f"Binding Set '{binding_set_uuid}' could not be rejected: {reason}")
        return BindingSetRejection(rejected=False, message=_reject_failed_message(binding_set_uuid, reason))
    if state != "rejected":
        reason = f"unexpected state '{state}'"
        logger.warning(f"Binding Set '{binding_set_uuid}' could not be rejected: {reason}")
        return BindingSetRejection(rejected=False, message=_reject_failed_message(binding_set_uuid, reason))
    logger.warning(f"Binding Set '{binding_set_uuid}' was rejected")
    return BindingSetRejection(
        rejected=True,
        message=BINDING_SET_REJECTED_MESSAGE.format(binding_set_uuid=binding_set_uuid),
    )


def _reject_failure_reason(exc: BaseException) -> str:
    """Return the reason text for a failed reject call."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}: {exc.response.text}"
    return f"{type(exc).__name__}: {exc}"


def _reject_failed_message(binding_set_uuid: str, reason: str) -> str:
    """Build the failed-reject message, omitting manual-reject advice for a confirmed set."""
    message = BINDING_SET_REJECT_FAILED_MESSAGE.format(binding_set_uuid=binding_set_uuid, reason=reason)
    if "confirmed" not in reason.lower():
        message += BINDING_SET_REJECT_MANUAL_HINT
    return message
