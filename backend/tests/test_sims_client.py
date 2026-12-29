"""Tests for the SIMS client provider-scope contract registration."""

import json
from typing import Any
from uuid import UUID

import httpx
import pytest
from loguru import logger
from pydantic import SecretStr

from backend.app.clients.sims_client import SimsClient
from backend.app.core.config import Settings
from backend.app.models.sims import (
    CapabilitiesResponse,
    EntityContractDeclaration,
    IdentitySignal,
    IdentityType,
    RegisterScopeContractsRequest,
    ResolutionRequest,
    ResolveRequest,
)

SCOPE_NAME = "provider://mal/test-pilot"


def _recording_client(
    payload: dict[str, Any],
    *,
    status_code: int = 200,
    caller: str | None = "shape-shifter",
    token: str | None = "s3cret",
) -> tuple[SimsClient, list[httpx.Request]]:
    """Build a SimsClient whose transport records the outgoing request."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status_code, json=payload)

    client = SimsClient(
        "http://sims.test",
        contract_caller=caller,
        contract_registration_token=token,
    )
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))  # pylint: disable=protected-access
    return client, requests


def _registration_request() -> RegisterScopeContractsRequest:
    return RegisterScopeContractsRequest(
        scope_name=SCOPE_NAME,
        entities=[
            EntityContractDeclaration(entity_type="site", business_keys=["site_name", "country"]),
        ],
        created_by="operator@example.com",
    )


def _resolve_request(*, shares_identity_with: int | None = None) -> ResolveRequest:
    return ResolveRequest(
        scope_name=SCOPE_NAME,
        run_id="run-001",
        submission_name="test-batch",
        requests=[
            ResolutionRequest(
                entity_type="site",
                shares_identity_with=shares_identity_with,
                primary_signal=IdentitySignal(
                    identity_type=IdentityType.BUSINESS_KEY,
                    identity_value="site_name=Nordic Site",
                ),
            )
        ],
    )


def _resolve_response() -> dict[str, Any]:
    return {
        "submission_uuid": "11111111-1111-1111-1111-111111111111",
        "scope_uuid": "22222222-2222-2222-2222-222222222222",
        "binding_set": {
            "binding_set_uuid": "33333333-3333-3333-3333-333333333333",
            "lifecycle_state": "confirmed",
            "binding_count": 1,
            "created_at": "2026-01-01T00:00:00Z",
        },
        "outcomes": [],
    }


@pytest.mark.asyncio
async def test_registers_contracts_with_caller_headers_and_ordered_keys():
    payload = {
        "scope_name": SCOPE_NAME,
        "scope_uuid": "11111111-1111-1111-1111-111111111111",
        "entities": [
            {"entity_type": "site", "business_keys": ["site_name", "country"], "state": "created"},
        ],
    }
    client, requests = _recording_client(payload)

    registration = await client.register_scope_contracts(_registration_request())

    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == "http://sims.test/identity/scope-contracts"
    assert request.headers["X-SIMS-Caller"] == "shape-shifter"
    assert request.headers["X-SIMS-Caller-Token"] == "s3cret"
    assert request.content is not None
    assert b'"business_keys":["site_name","country"]' in request.content
    assert registration.scope_name == SCOPE_NAME
    assert registration.entities[0].state == "created"
    assert registration.entities[0].business_keys == ["site_name", "country"]

    await client.close()


@pytest.mark.asyncio
async def test_resolve_request_without_shared_identity_omits_field():
    client, requests = _recording_client(_resolve_response())

    await client.resolve(_resolve_request())

    body = json.loads(requests[0].content)
    assert "shares_identity_with" not in body["requests"][0]
    assert body["requests"][0]["entity_type"] == "site"
    await client.close()


@pytest.mark.asyncio
async def test_resolve_request_sends_shared_identity_reference():
    client, requests = _recording_client(_resolve_response())

    await client.resolve(_resolve_request(shares_identity_with=0))

    body = json.loads(requests[0].content)
    assert body["requests"][0]["shares_identity_with"] == 0
    await client.close()


def test_capabilities_default_shared_identity_requests_false():
    response = CapabilitiesResponse.model_validate({"version": "1.0", "entities": []})

    assert response.shared_identity_requests is False


@pytest.mark.asyncio
async def test_omits_caller_headers_when_client_has_no_registration_credentials():
    payload = {
        "scope_name": SCOPE_NAME,
        "scope_uuid": "11111111-1111-1111-1111-111111111111",
        "entities": [{"entity_type": "site", "business_keys": ["site_name"], "state": "existing"}],
    }
    client, requests = _recording_client(payload, caller=None, token=None)

    await client.register_scope_contracts(_registration_request())

    assert "X-SIMS-Caller" not in requests[0].headers
    assert "X-SIMS-Caller-Token" not in requests[0].headers

    await client.close()


@pytest.mark.asyncio
async def test_conflict_response_raises_status_error_with_detail():
    payload = {
        "detail": {
            "message": "Business-key contract conflict",
            "conflicts": [
                {
                    "entity_type": "site",
                    "registered": ["site_name", "country"],
                    "submitted": ["site_name"],
                }
            ],
        }
    }
    client, _requests = _recording_client(payload, status_code=409)

    with pytest.raises(httpx.HTTPStatusError) as error:
        await client.register_scope_contracts(_registration_request())

    assert error.value.response.status_code == 409
    assert "Business-key contract conflict" in error.value.response.text

    await client.close()


def _binding_set_payload(state: str) -> dict[str, Any]:
    return {
        "binding_set_uuid": BINDING_SET_UUID,
        "lifecycle_state": state,
        "binding_count": 1,
        "created_at": "2026-12-17T10:00:00Z",
    }


BINDING_SET_UUID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


@pytest.mark.asyncio
async def test_reject_binding_set_posts_empty_body_and_returns_rejected_state():
    client, requests = _recording_client(_binding_set_payload("rejected"))

    response = await client.reject_binding_set(UUID(BINDING_SET_UUID))

    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert str(requests[0].url) == f"http://sims.test/identity/binding-sets/{BINDING_SET_UUID}/reject"
    assert json.loads(requests[0].content) == {}
    assert response.lifecycle_state.value == "rejected"
    await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [404, 409])
async def test_reject_binding_set_raises_on_unknown_or_confirmed_set(status_code):
    client, _ = _recording_client({"detail": "no"}, status_code=status_code)

    with pytest.raises(httpx.HTTPStatusError) as raised:
        await client.reject_binding_set(UUID(BINDING_SET_UUID))

    assert raised.value.response.status_code == status_code
    await client.close()


def _token_client(token: str | None) -> tuple[SimsClient, list[httpx.Request]]:
    """Build a SimsClient that creates its own HTTP client and records each request."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/scope-contracts"):
            return httpx.Response(
                200, json={"scope_name": SCOPE_NAME, "scope_uuid": "11111111-1111-1111-1111-111111111111", "entities": []}
            )
        return httpx.Response(200, json=_binding_set_payload("confirmed"))

    client = SimsClient(
        "http://sims.test",
        api_token=token,
        contract_caller="shape-shifter",
        contract_registration_token="registration-s3cret",
        transport=httpx.MockTransport(handler),
    )
    return client, requests


@pytest.mark.asyncio
async def test_token_is_sent_with_get_post_and_registration():
    client, requests = _token_client("service-t0ken")

    await client.get_binding_set(UUID(BINDING_SET_UUID))
    await client.confirm_binding_set(UUID(BINDING_SET_UUID))
    await client.register_scope_contracts(_registration_request())
    await client.close()

    assert [request.method for request in requests] == ["GET", "POST", "POST"]
    assert {request.headers["Authorization"] for request in requests} == {"Bearer service-t0ken"}
    assert requests[2].headers["X-SIMS-Caller"] == "shape-shifter"
    assert requests[2].headers["X-SIMS-Caller-Token"] == "registration-s3cret"


@pytest.mark.asyncio
@pytest.mark.parametrize("token", [None, ""])
async def test_no_authorization_header_without_a_token(token: str | None):
    client, requests = _token_client(token)

    await client.get_binding_set(UUID(BINDING_SET_UUID))
    await client.close()

    assert "Authorization" not in requests[0].headers


@pytest.mark.asyncio
async def test_environment_proxy_is_ignored(monkeypatch: pytest.MonkeyPatch):
    """Requests go straight to the service, so a proxy never receives the tokens."""
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.test:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    client = SimsClient("http://sims.test", api_token="service-t0ken")
    http_client = await client._get_client()

    assert http_client._transport_for_url(httpx.URL("http://sims.test")) is http_client._transport
    await client.close()


@pytest.mark.asyncio
async def test_tokens_are_absent_from_logs():
    messages: list[str] = []
    handler_id = logger.add(lambda message: messages.append(str(message)), level="DEBUG")
    try:
        client, _ = _token_client("service-t0ken")
        await client.get_binding_set(UUID(BINDING_SET_UUID))
        await client.register_scope_contracts(_registration_request())
        await client.close()
    finally:
        logger.remove(handler_id)

    assert messages
    assert "service-t0ken" not in "".join(messages)
    assert "registration-s3cret" not in "".join(messages)


def test_settings_hide_the_token_and_treat_blank_as_unset():
    settings = Settings(AUTHORITY_SERVICE_TOKEN=SecretStr("service-t0ken"))

    assert settings.authority_service_token == "service-t0ken"
    assert "service-t0ken" not in repr(settings)
    assert Settings(AUTHORITY_SERVICE_TOKEN=SecretStr(" ")).authority_service_token is None
