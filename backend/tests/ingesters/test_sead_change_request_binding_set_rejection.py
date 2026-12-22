"""Tests for the Binding Set reject decision and the reject call."""

import httpx
import pytest

from ingesters.sead_change_request.binding_set_rejection import (
    BINDING_SET_REJECT_FAILED_MESSAGE,
    BINDING_SET_REJECT_MANUAL_HINT,
    BINDING_SET_REJECTED_MESSAGE,
    is_rejectable_binding_set,
    reject_binding_set,
)

UUID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


class RecordingClient:
    """SIMS client stub that records reject calls and returns a state or raises."""

    def __init__(self, *, state: str = "rejected", error: Exception | None = None) -> None:
        self.state = state
        self.error = error
        self.rejected: list[str] = []

    async def reject_binding_set(self, binding_set_uuid: str) -> str:
        self.rejected.append(binding_set_uuid)
        if self.error is not None:
            raise self.error
        return self.state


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

        rejection = await reject_binding_set(client, UUID)

        assert client.rejected == [UUID]
        assert rejection.rejected is True
        assert rejection.message == BINDING_SET_REJECTED_MESSAGE.format(binding_set_uuid=UUID)
        assert UUID in rejection.message
        assert "new run_id" in rejection.message

    @pytest.mark.asyncio
    async def test_unexpected_state_returns_a_failed_rejection(self):
        client = RecordingClient(state="pending")

        rejection = await reject_binding_set(client, UUID)

        assert rejection.rejected is False
        assert rejection.message == (
            BINDING_SET_REJECT_FAILED_MESSAGE.format(binding_set_uuid=UUID, reason="unexpected state 'pending'")
            + BINDING_SET_REJECT_MANUAL_HINT
        )

    @pytest.mark.asyncio
    async def test_confirmed_refusal_keeps_the_reason_without_manual_reject_advice(self):
        response = httpx.Response(
            409, text="Binding set is confirmed and cannot be rejected", request=httpx.Request("POST", "http://sims.test")
        )
        client = RecordingClient(error=httpx.HTTPStatusError("conflict", request=response.request, response=response))

        rejection = await reject_binding_set(client, UUID)

        assert rejection.rejected is False
        assert rejection.message == BINDING_SET_REJECT_FAILED_MESSAGE.format(
            binding_set_uuid=UUID,
            reason="HTTP 409: Binding set is confirmed and cannot be rejected",
        )
        assert "by hand" not in rejection.message

    @pytest.mark.asyncio
    async def test_other_error_reports_type_and_message(self):
        client = RecordingClient(error=httpx.ConnectError("refused"))

        rejection = await reject_binding_set(client, UUID)

        assert rejection.rejected is False
        assert rejection.message == (
            BINDING_SET_REJECT_FAILED_MESSAGE.format(binding_set_uuid=UUID, reason="ConnectError: refused") + BINDING_SET_REJECT_MANUAL_HINT
        )
