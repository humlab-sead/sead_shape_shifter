"""Rejects a proposed Binding Set when the run failed for a reason that confirming the set would not fix."""

from typing import Any

import httpx
from loguru import logger

from ingesters.sead_change_request.contracts import TargetProjectionResult

BINDING_SET_REJECTED_MESSAGE = (
    "Binding Set '{binding_set_uuid}' was rejected because the run failed for a reason that confirming the set would not fix. "
    "Start the next run with a new run_id."
)
BINDING_SET_REJECT_FAILED_MESSAGE = (
    "Binding Set '{binding_set_uuid}' could not be rejected ({reason}). Reject it in SIMS by hand before the next run for the same rows."
)


def is_rejectable_binding_set(sims_client: Any | None, binding_set_uuid: str | None, binding_set_state: str | None) -> bool:
    """Returns True only for a SIMS-reported proposed Binding Set; every other state keeps the set."""
    return sims_client is not None and bool(binding_set_uuid) and binding_set_state == "proposed"


def confirming_cannot_fix(package_diagnostics: list[str], projection_if_confirmed: TargetProjectionResult) -> bool:
    """Returns True when the run would still fail after the Binding Set is confirmed.

    A package diagnostic (direct foreign key or tracked row) is about a packaged row, and a row that
    waits for confirmation is not packaged. A projection
    diagnostic that remains when projection is run with the assignments from before the rows were
    blocked would also appear on the rerun after a confirm.
    """
    return bool(package_diagnostics) or bool(projection_if_confirmed.diagnostics)


async def reject_binding_set(sims_client: Any, binding_set_uuid: str) -> str:
    """Calls SIMS once to reject the Binding Set and returns the diagnostic text to add to the run result.

    Never raises: a failed reject returns a message that names the set, so the original failure stays.
    """
    try:
        await sims_client.reject_binding_set(binding_set_uuid)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        if isinstance(exc, httpx.HTTPStatusError):
            reason = f"HTTP {exc.response.status_code}: {exc.response.text}"
        else:
            reason = f"{type(exc).__name__}: {exc}"
        logger.warning(f"Binding Set '{binding_set_uuid}' could not be rejected: {reason}")
        return BINDING_SET_REJECT_FAILED_MESSAGE.format(binding_set_uuid=binding_set_uuid, reason=reason)
    logger.warning(f"Binding Set '{binding_set_uuid}' was rejected")
    return BINDING_SET_REJECTED_MESSAGE.format(binding_set_uuid=binding_set_uuid)
