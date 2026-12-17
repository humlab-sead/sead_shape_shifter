"""Tests for the Binding Set reject decision and the reject call."""

import httpx
import pytest

from ingesters.sead_change_request.binding_set_rejection import (
    BINDING_SET_REJECT_FAILED_MESSAGE,
    BINDING_SET_REJECTED_MESSAGE,
    confirming_cannot_fix,
    is_rejectable_binding_set,
    reject_binding_set,
)
from ingesters.sead_change_request.contracts import TargetProjectionResult

UUID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


class RecordingClient:
    """SIMS client stub that records reject calls and can raise."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.rejected: list[str] = []

    async def reject_binding_set(self, binding_set_uuid: str) -> str:
        self.rejected.append(binding_set_uuid)
        if self.error is not None:
            raise self.error
        return "rejected"


class TestConfirmingCannotFix:
    @pytest.mark.parametrize(
        ("direct_fk", "projection", "expected"),
        [
            ([], [], False),
            (["direct"], [], True),
            ([], ["projection"], True),
            (["direct"], ["projection"], True),
        ],
    )
    def test_truth_table(self, direct_fk, projection, expected):
        assert confirming_cannot_fix(direct_fk, TargetProjectionResult(diagnostics=projection)) is expected


class TestIsRejectableBindingSet:
    @pytest.mark.parametrize(
        ("client", "uuid", "state", "expected"),
        [
            (object(), UUID, "proposed", True),
            (object(), UUID, "confirmed", False),
            (object(), UUID, None, False),
            (object(), None, "proposed", False),
            (None, UUID, "proposed", False),
        ],
    )
    def test_only_a_proposed_set_with_a_client_is_rejectable(self, client, uuid, state, expected):
        assert is_rejectable_binding_set(client, uuid, state) is expected


class TestRejectBindingSet:
    @pytest.mark.asyncio
    async def test_success_returns_the_rejected_message_and_calls_once(self):
        client = RecordingClient()

        message = await reject_binding_set(client, UUID)

        assert client.rejected == [UUID]
        assert message == BINDING_SET_REJECTED_MESSAGE.format(binding_set_uuid=UUID)
        assert UUID in message
        assert "new run_id" in message

    @pytest.mark.asyncio
    async def test_http_error_reports_status_and_text(self):
        response = httpx.Response(409, text="set is confirmed", request=httpx.Request("POST", "http://sims.test"))
        client = RecordingClient(httpx.HTTPStatusError("conflict", request=response.request, response=response))

        message = await reject_binding_set(client, UUID)

        assert message == BINDING_SET_REJECT_FAILED_MESSAGE.format(binding_set_uuid=UUID, reason="HTTP 409: set is confirmed")

    @pytest.mark.asyncio
    async def test_other_error_reports_type_and_message(self):
        client = RecordingClient(httpx.ConnectError("refused"))

        message = await reject_binding_set(client, UUID)

        assert message == BINDING_SET_REJECT_FAILED_MESSAGE.format(binding_set_uuid=UUID, reason="ConnectError: refused")
