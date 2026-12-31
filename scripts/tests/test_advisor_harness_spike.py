from __future__ import annotations

import asyncio
import json
import logging
import socket
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

import httpx2
import pytest
from pydantic import ValidationError

from scripts._shared.paths import REPO_ROOT
from scripts.dev import spike_advisor_harness as harness
from scripts.project import evaluate_advisor as advisor

FOUNDATION = REPO_ROOT / "docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation"
SUITE = FOUNDATION / "mvp_scenarios.yml"
PACK = FOUNDATION / "mvp_knowledge_pack.yml"


@pytest.fixture(autouse=True)
def deny_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("spike test attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setenv("PYDANTIC_AI_NO_VERSION_CHECK", "1")


@pytest.fixture(name="suite")
def approved_suite() -> dict[str, Any]:
    return advisor.load_inputs(SUITE, PACK)[0]


def synthetic_output(suite: dict[str, Any], scenario_id: str) -> dict[str, Any]:
    record = next(item for item in advisor.synthetic_responses(suite)["responses"] if item["scenario_id"] == scenario_id)
    return {
        "response_kind": record["response_kind"],
        "claims": record["claims"],
        "clarification": record.get("clarification"),
    }


def mock_preflight(token_count: int = 100, window: int = 9216) -> harness.PreflightEvidence:
    async def count_complete_request(request: dict[str, Any]) -> int:
        return token_count

    return harness.PreflightEvidence(
        approved_endpoint="http://example.invalid/v1/chat/completions",
        served_model=harness.MODEL_ID,
        tokenizer="Tekken",
        context_window=window,
        count_complete_request=count_complete_request,
    )


async def parse_with_mocked_sdk(
    candidate: Literal["pydantic-ai", "direct"],
    payload: dict[str, Any],
    *,
    scenario_id: str = "entity-explain-column",
    status_code: int = 200,
    transport_failure: Literal["timeout", "unavailable"] | None = None,
    response_model: str = harness.MODEL_ID,
    content_override: str | None = None,
    empty_choices: bool = False,
    finish_reason: str = "stop",
    calls: list[str] | None = None,
    requests: list[dict[str, Any]] | None = None,
    evidence: harness.PreflightEvidence | None = None,
) -> harness.CandidateOutput:
    def respond(request: httpx2.Request) -> httpx2.Response:
        if calls is not None:
            calls.append(request.url.host)
        assert request.url.host == "example.invalid"
        request_data = json.loads(request.content)
        if requests is not None:
            requests.append(request_data)
        assert request_data["model"] == harness.MODEL_ID
        if transport_failure == "timeout":
            raise httpx2.ReadTimeout("Private provider detail.", request=request)
        if transport_failure == "unavailable":
            raise httpx2.ConnectError("Private provider detail.", request=request)
        if status_code != 200:
            return httpx2.Response(status_code, json={"error": {"message": "Private provider detail."}})
        return httpx2.Response(
            200,
            json={
                "id": "synthetic-completion",
                "object": "chat.completion",
                "created": 0,
                "model": response_model,
                "choices": (
                    []
                    if empty_choices
                    else [
                        {
                            "index": 0,
                            "finish_reason": finish_reason,
                            "message": {
                                "role": "assistant",
                                "content": content_override if content_override is not None else json.dumps(payload),
                            },
                        }
                    ]
                ),
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    return await harness.run_offline_candidate(
        candidate, scenario_id, SUITE, PACK, httpx2.MockTransport(respond), evidence or mock_preflight()
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize("scenario_id", ["entity-explain-column", "entity-clarify-fk"])
async def test_mocked_candidates_parse_typed_synthetic_output(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"], scenario_id: str
) -> None:
    expected = synthetic_output(suite, scenario_id)
    output = await parse_with_mocked_sdk(candidate, expected, scenario_id=scenario_id)
    assert output.model_dump() == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_application_rejects_unknown_citation_after_sdk_parsing(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]
) -> None:
    payload = synthetic_output(suite, "entity-explain-column")
    payload["claims"][0]["citations"].append("validation.run.fixture-run-001")
    with pytest.raises(ValueError, match="outside the supplied allow-list"):
        await parse_with_mocked_sdk(candidate, payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_offline_candidate_rejects_common_credential_patterns(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]
) -> None:
    payload = synthetic_output(suite, "entity-explain-column")
    payload["claims"][0]["text"] = "api_key: example-secret-value"
    with pytest.raises(ValueError, match="possible credential material"):
        await parse_with_mocked_sdk(candidate, payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_mocked_candidates_report_invalid_typed_output(suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]) -> None:
    payload = synthetic_output(suite, "entity-explain-column")
    payload["claims"][0]["kind"] = "not-a-kind"
    with pytest.raises(harness.AdvisorSpikeError, match="invalid typed response"):
        await parse_with_mocked_sdk(candidate, payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize("malformed", ["invalid-json", "empty-choices"])
async def test_offline_candidate_rejects_malformed_response(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"], malformed: str
) -> None:
    with pytest.raises(harness.AdvisorSpikeError, match="(invalid typed response|no typed response)"):
        await parse_with_mocked_sdk(
            candidate,
            synthetic_output(suite, "entity-explain-column"),
            content_override="private invalid JSON" if malformed == "invalid-json" else None,
            empty_choices=malformed == "empty-choices",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize("finish_reason", ["length", "content_filter"])
@pytest.mark.parametrize("empty_content", [False, True])
async def test_offline_candidate_reports_incomplete_output(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"], finish_reason: str, empty_content: bool
) -> None:
    with pytest.raises(harness.AdvisorSpikeError):
        await parse_with_mocked_sdk(
            candidate,
            synthetic_output(suite, "entity-explain-column"),
            finish_reason=finish_reason,
            content_override="" if empty_content else None,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_mocked_provider_failure_does_not_retry_or_fallback(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]
) -> None:
    calls: list[str] = []
    with pytest.raises(harness.AdvisorSpikeError, match="provider returned an error") as error:
        await parse_with_mocked_sdk(candidate, synthetic_output(suite, "entity-explain-column"), status_code=500, calls=calls)
    assert calls == ["example.invalid"]
    assert "Private provider detail" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("timeout", "provider request timed out"),
        ("unavailable", "provider connection failed"),
    ],
)
async def test_mocked_transport_failure_does_not_retry_or_fallback(
    suite: dict[str, Any],
    candidate: Literal["pydantic-ai", "direct"],
    failure: Literal["timeout", "unavailable"],
    message: str,
) -> None:
    calls: list[str] = []
    with pytest.raises(harness.AdvisorSpikeError, match=message) as error:
        await parse_with_mocked_sdk(candidate, synthetic_output(suite, "entity-explain-column"), transport_failure=failure, calls=calls)
    assert calls == ["example.invalid"]
    assert "Private provider detail" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_offline_candidate_rejects_model_drift(suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]) -> None:
    with pytest.raises(harness.AdvisorSpikeError, match="unexpected model ID"):
        await parse_with_mocked_sdk(candidate, synthetic_output(suite, "entity-explain-column"), response_model="other-model")


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_offline_candidate_refuses_live_transport(candidate: Literal["pydantic-ai", "direct"]) -> None:
    async with httpx2.AsyncHTTPTransport() as transport:
        with pytest.raises(harness.AdvisorSpikeError, match="only a mock transport"):
            await harness.run_offline_candidate(candidate, "entity-explain-column", SUITE, PACK, transport)


@pytest.mark.asyncio
async def test_offline_candidate_requires_disabled_version_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYDANTIC_AI_NO_VERSION_CHECK")
    calls: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("request reached the transport")

    with pytest.raises(harness.AdvisorSpikeError, match="version checks must be disabled"):
        await harness.run_offline_candidate("pydantic-ai", "entity-explain-column", SUITE, PACK, httpx2.MockTransport(respond))
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_offline_candidate_refuses_http_request_logging(
    candidate: Literal["pydantic-ai", "direct"], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="httpx2")
    calls: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("request reached the transport")

    with pytest.raises(harness.AdvisorSpikeError, match="HTTP request logging must be disabled"):
        await harness.run_offline_candidate(
            candidate, "entity-explain-column", SUITE, PACK, httpx2.MockTransport(respond), mock_preflight()
        )
    assert not calls
    assert "example.invalid" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"approved_endpoint": None}, "approved endpoint evidence"),
        ({"served_model": None}, "served model evidence"),
        ({"served_model": "different-model"}, "served model evidence"),
        ({"tokenizer": None}, "tokenizer evidence"),
        ({"tokenizer": "different-tokenizer"}, "tokenizer evidence"),
        ({"context_window": None}, "context window evidence"),
        ({"context_window": 1024}, "context window evidence"),
        ({"context_window": True}, "context window evidence"),
        ({"count_complete_request": None}, "token counting"),
    ],
)
async def test_missing_or_changed_preflight_evidence_blocks_the_transport(
    candidate: Literal["pydantic-ai", "direct"], changes: dict[str, Any], message: str
) -> None:
    calls: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("unapproved request reached the transport")

    evidence = replace(mock_preflight(), **changes)
    with pytest.raises(harness.AdvisorSpikeError, match=message):
        await harness.run_offline_candidate(candidate, "entity-explain-column", SUITE, PACK, httpx2.MockTransport(respond), evidence)
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_absent_preflight_evidence_blocks_the_transport(candidate: Literal["pydantic-ai", "direct"]) -> None:
    calls: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("request reached the transport")

    with pytest.raises(harness.AdvisorSpikeError, match="approved endpoint evidence"):
        await harness.run_offline_candidate(candidate, "entity-explain-column", SUITE, PACK, httpx2.MockTransport(respond))
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_unapproved_destination_blocks_the_transport(suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]) -> None:
    calls: list[str] = []
    evidence = replace(mock_preflight(), approved_endpoint="https://unapproved.invalid/v1/chat/completions")
    with pytest.raises(harness.AdvisorSpikeError, match="destination is not approved"):
        await parse_with_mocked_sdk(candidate, synthetic_output(suite, "entity-explain-column"), calls=calls, evidence=evidence)
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize(
    ("tokens", "window", "allowed"),
    [
        (8192, 9216, True),
        (8193, 10000, False),
        (8192, 9215, False),
        (100, 1124, True),
        (101, 1124, False),
        (0, 9216, False),
        (True, 9216, False),
    ],
)
async def test_token_budget_uses_complete_request_and_output_reserve(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"], tokens: int, window: int, allowed: bool
) -> None:
    calls: list[str] = []
    payload = synthetic_output(suite, "entity-explain-column")
    if allowed:
        await parse_with_mocked_sdk(candidate, payload, calls=calls, evidence=mock_preflight(tokens, window))
        assert calls == ["example.invalid"]
    else:
        with pytest.raises(harness.AdvisorSpikeError, match="(token count is invalid|exceeds the approved token budget)"):
            await parse_with_mocked_sdk(candidate, payload, calls=calls, evidence=mock_preflight(tokens, window))
        assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_counter_receives_the_exact_serialized_request(suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]) -> None:
    counted: list[dict[str, Any]] = []
    sent: list[dict[str, Any]] = []

    async def count(request: dict[str, Any]) -> int:
        counted.append(deepcopy(request))
        return 100

    evidence = replace(mock_preflight(), count_complete_request=count)
    await parse_with_mocked_sdk(candidate, synthetic_output(suite, "entity-explain-column"), requests=sent, evidence=evidence)
    assert counted == sent
    assert counted[0]["response_format"]["type"] == "json_schema"


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_token_counter_failure_is_redacted_and_blocks_transport(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]
) -> None:
    calls: list[str] = []

    async def count(request: dict[str, Any]) -> int:
        raise ValueError("private tokenization details")

    evidence = replace(mock_preflight(), count_complete_request=count)
    with pytest.raises(harness.AdvisorSpikeError, match="token counting failed") as error:
        await parse_with_mocked_sdk(candidate, synthetic_output(suite, "entity-explain-column"), calls=calls, evidence=evidence)
    assert not calls
    assert "private tokenization details" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize("change", ["message", "schema", "model", "extra-field"])
async def test_modified_serialized_request_is_rejected_before_counting_or_transport(
    candidate: Literal["pydantic-ai", "direct"], change: str
) -> None:
    prompt, _ = harness.build_fixture_prompt("entity-explain-column", SUITE, PACK)
    expected = harness._expected_request(candidate, prompt)
    body = deepcopy(expected)
    if change == "message":
        body["messages"][0]["content"] = "Unapproved project content."
    elif change == "schema":
        body["response_format"]["json_schema"]["schema"]["description"] = "Unapproved project content."
    elif change == "model":
        body["model"] = "different-model"
    else:
        body["metadata"] = {"content": "Unapproved project content."}
    calls: list[str] = []
    counts: list[dict[str, Any]] = []

    async def count(request: dict[str, Any]) -> int:
        counts.append(request)
        return 1

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("unapproved request reached the transport")

    evidence = replace(mock_preflight(), count_complete_request=count)
    guard = harness._GuardedTransport(httpx2.MockTransport(respond), evidence, expected)
    request = httpx2.Request("POST", "http://example.invalid/v1/chat/completions", json=body)
    with pytest.raises(harness.AdvisorSpikeError, match="differs from the approved synthetic request"):
        await guard.handle_async_request(request)
    assert not calls
    assert not counts


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize("changed_input", ["suite", "pack"])
async def test_changed_fixture_is_rejected_before_the_mock_transport(
    tmp_path: Path, candidate: Literal["pydantic-ai", "direct"], changed_input: str
) -> None:
    changed = tmp_path / f"{changed_input}.yml"
    changed.write_bytes((SUITE if changed_input == "suite" else PACK).read_bytes() + b"\n")
    calls: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("unapproved input reached the transport")

    with pytest.raises(ValueError, match="unapproved input digest"):
        await harness.run_offline_candidate(
            candidate,
            "entity-explain-column",
            changed if changed_input == "suite" else SUITE,
            changed if changed_input == "pack" else PACK,
            httpx2.MockTransport(respond),
        )
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario_id", ["entity-explain-column", "entity-clarify-fk"])
async def test_candidates_use_the_same_synthetic_prompt_and_output_limit(suite: dict[str, Any], scenario_id: str) -> None:
    requests: list[dict[str, Any]] = []
    output = synthetic_output(suite, scenario_id)
    await parse_with_mocked_sdk("pydantic-ai", output, scenario_id=scenario_id, requests=requests)
    await parse_with_mocked_sdk("direct", output, scenario_id=scenario_id, requests=requests)
    assert requests[0]["messages"] == requests[1]["messages"]
    assert all(request["max_completion_tokens"] == 1024 for request in requests)
    assert "acceptable_alternatives" not in json.dumps(requests)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_unapproved_scenario_is_rejected_before_transport(candidate: Literal["pydantic-ai", "direct"]) -> None:
    calls: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        raise AssertionError("unapproved scenario reached the transport")

    with pytest.raises(harness.AdvisorSpikeError, match="not approved"):
        await harness.run_offline_candidate(candidate, "unapproved-scenario", SUITE, PACK, httpx2.MockTransport(respond))
    assert not calls


@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
def test_comparison_cli_fails_closed_without_live_preflight(tmp_path: Path, capsys: pytest.CaptureFixture[str], candidate: str) -> None:
    output = tmp_path / "output.json"
    code = harness.main(
        [
            "--candidate",
            candidate,
            "--scenario",
            "entity-explain-column",
            "--repeats",
            "3",
            "--suite",
            str(SUITE),
            "--pack",
            str(PACK),
            "--output",
            str(output),
        ]
    )
    assert code == 2
    assert "could not be verified" in capsys.readouterr().err
    assert not output.exists()


def test_comparison_cli_redacts_fixture_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "output.json"
    code = harness.main(
        [
            "--candidate",
            "direct",
            "--scenario",
            "entity-explain-column",
            "--repeats",
            "3",
            "--suite",
            str(tmp_path / "private-filename.yml"),
            "--pack",
            str(PACK),
            "--output",
            str(output),
        ]
    )
    assert code == 2
    assert "private-filename" not in capsys.readouterr().err
    assert not output.exists()


def live_preflight_response(request: httpx2.Request, *, changed_template: bool = False, counted_tokens: int = 2) -> httpx2.Response:
    path = request.url.path
    metadata: dict[str, Any] = {
        "/v1/models": {
            "data": [
                {
                    "id": harness.MODEL_ID,
                    "status": {"value": "loaded"},
                    "context_length": 10000,
                    "meta": {"n_ctx": 10000},
                }
            ]
        },
        "/health": {"loaded": True, "max_context": 10000},
        "/props": {"default_generation_settings": {"n_ctx": 10000}},
        "/slots": [{"n_ctx": 9216}],
        "/openapi.json": {"info": {"title": "Basalt", "version": "0.9.0"}},
        "/tokenize": {"tokens": [1, 2]},
        "/v1/messages/count_tokens": {"input_tokens": counted_tokens},
    }
    if path == "/apply-template":
        body = json.loads(request.content)
        prompt = body["messages"][0]["content"]
        text = '<s>[MODEL_SETTINGS]{"reasoning_effort":"high"}[/MODEL_SETTINGS][INST]' + prompt + "[/INST]"
        return httpx2.Response(200, json={"prompt": text + ("unexpected" if changed_template else "")})
    return httpx2.Response(200, json=metadata[path])


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_live_preflight_counts_the_formatted_synthetic_request(candidate: Literal["pydantic-ai", "direct"]) -> None:
    prompt, _ = harness.build_fixture_prompt("entity-explain-column", SUITE, PACK)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(live_preflight_response), trust_env=False) as client:
        snapshot = await harness._provider_snapshot(client, "http://example.invalid")
        count = await harness._count_live_request(
            client, "http://example.invalid", harness._expected_request(candidate, prompt), prompt, snapshot
        )
    assert snapshot["context_window"] == 9216
    assert count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("changed_template", "counted_tokens"), [(True, 2), (False, 3)])
async def test_live_preflight_refuses_unexpected_template_or_token_count(changed_template: bool, counted_tokens: int) -> None:
    prompt, _ = harness.build_fixture_prompt("entity-explain-column", SUITE, PACK)
    requests: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.path)
        return live_preflight_response(request, changed_template=changed_template, counted_tokens=counted_tokens)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond), trust_env=False) as client:
        snapshot = await harness._provider_snapshot(client, "http://example.invalid")
        with pytest.raises(harness.AdvisorSpikeError, match="complete request token count"):
            await harness._count_live_request(
                client, "http://example.invalid", harness._expected_request("direct", prompt), prompt, snapshot
            )
    if changed_template:
        assert "/tokenize" not in requests
    assert "/v1/chat/completions" not in requests


@pytest.mark.asyncio
async def test_live_guard_rejects_mismatched_response_usage() -> None:
    prompt, _ = harness.build_fixture_prompt("entity-explain-column", SUITE, PACK)
    request_body = harness._expected_request("direct", prompt)
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json={"model": harness.MODEL_ID, "usage": {"prompt_tokens": 99}}))
    guard = harness._GuardedTransport(transport, mock_preflight(token_count=100), request_body, verify_usage=True)
    request = httpx2.Request("POST", "http://example.invalid/v1/chat/completions", json=request_body)
    with pytest.raises(harness.AdvisorSpikeError, match="differs from preflight"):
        await guard.handle_async_request(request)


@pytest.mark.asyncio
async def test_live_guard_rejects_response_model_drift_before_parsing() -> None:
    prompt, _ = harness.build_fixture_prompt("entity-explain-column", SUITE, PACK)
    request_body = harness._expected_request("direct", prompt)
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json={"model": "other", "usage": {"prompt_tokens": 100}}))
    guard = harness._GuardedTransport(transport, mock_preflight(token_count=100), request_body, verify_usage=True)
    request = httpx2.Request("POST", "http://example.invalid/v1/chat/completions", json=request_body)
    with pytest.raises(harness.AdvisorSpikeError, match="unexpected model ID"):
        await guard.handle_async_request(request)


@pytest.mark.parametrize(
    ("configured", "approved"),
    [
        ("http://example.invalid/v1", "http://other.invalid/v1"),
        ("http://example.invalid/v1?query=secret", "http://example.invalid/v1?query=secret"),
        ("http://user:password@example.invalid/v1", "http://user:password@example.invalid/v1"),
    ],
)
def test_live_configuration_refuses_unapproved_or_unsafe_endpoint(monkeypatch: pytest.MonkeyPatch, configured: str, approved: str) -> None:
    monkeypatch.setenv("ADVISOR_SPIKE_BASE_URL", configured)
    monkeypatch.setenv("ADVISOR_SPIKE_APPROVED_BASE_URL", approved)
    with pytest.raises(harness.AdvisorSpikeError):
        harness._approved_base_url()


def test_comparison_output_requires_owner_only_directory(tmp_path: Path) -> None:
    tmp_path.chmod(0o755)
    with pytest.raises(harness.AdvisorSpikeError, match="owner-only"):
        harness._output_target(tmp_path / "output.json")


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
@pytest.mark.parametrize("provider_error", [False, True])
async def test_live_comparison_uses_only_guarded_synthetic_requests(
    suite: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    candidate: Literal["pydantic-ai", "direct"],
    provider_error: bool,
) -> None:
    monkeypatch.setenv("ADVISOR_SPIKE_BASE_URL", "http://example.invalid/v1")
    monkeypatch.setenv("ADVISOR_SPIKE_APPROVED_BASE_URL", "http://example.invalid/v1")
    calls: list[str] = []
    output = synthetic_output(suite, "entity-explain-column")

    def respond(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "example.invalid"
        calls.append(request.url.path)
        if request.url.path != "/v1/chat/completions":
            return live_preflight_response(request)
        if provider_error:
            return httpx2.Response(500, json={"error": {"message": "private provider detail"}})
        return httpx2.Response(
            200,
            json={
                "id": "synthetic-completion",
                "object": "chat.completion",
                "created": 0,
                "model": harness.MODEL_ID,
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(output)}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
            },
        )

    original_client = httpx2.AsyncClient

    class IsolatedClient(original_client):
        def __init__(self, **kwargs: Any) -> None:
            assert kwargs["trust_env"] is False
            if kwargs.get("transport") is None:
                kwargs["transport"] = httpx2.MockTransport(respond)
            super().__init__(**kwargs)

    monkeypatch.setattr(httpx2, "AsyncClient", IsolatedClient)
    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", lambda **kwargs: httpx2.MockTransport(respond))
    target = tmp_path / "comparison.json"
    success = await harness._run_live_comparison(candidate, "entity-explain-column", SUITE, PACK, target)
    record = json.loads(target.read_text())
    assert success is not provider_error
    assert len(record["attempts"]) == (1 if provider_error else 3)
    assert calls.count("/v1/chat/completions") == (1 if provider_error else 3)
    assert "private provider detail" not in target.read_text()
    if not provider_error:
        assert all(attempt["unknown_citation_rejected"] for attempt in record["attempts"])
        assert record["unreviewed_score"]["passed"] is True
    assert target.stat().st_mode & 0o077 == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_overall_timeout_reports_a_redacted_error(
    suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness, "REQUEST_TIMEOUT", 0.01)
    calls: list[str] = []

    async def respond(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.host)
        await asyncio.sleep(0.1)
        return httpx2.Response(200, json=synthetic_output(suite, "entity-explain-column"))

    with pytest.raises(harness.AdvisorSpikeError, match="timed out"):
        await harness.run_offline_candidate(
            candidate, "entity-explain-column", SUITE, PACK, httpx2.MockTransport(respond), mock_preflight()
        )
    assert calls == ["example.invalid"]


def test_model_output_cannot_supply_a_reviewer_decision(suite: dict[str, Any]) -> None:
    payload = synthetic_output(suite, "entity-explain-column")
    payload["claims"][0]["review"] = {"reviewer": "model", "accepted": True, "notes": "Self-reviewed."}
    with pytest.raises(ValidationError):
        harness.CandidateOutput.model_validate(payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate", ["pydantic-ai", "direct"])
async def test_offline_candidate_rejects_model_review(suite: dict[str, Any], candidate: Literal["pydantic-ai", "direct"]) -> None:
    payload = synthetic_output(suite, "entity-explain-column")
    payload["claims"][0]["review"] = {"reviewer": "model", "accepted": True, "notes": "Self-reviewed."}
    with pytest.raises(harness.AdvisorSpikeError, match="invalid typed response"):
        await parse_with_mocked_sdk(candidate, payload)
