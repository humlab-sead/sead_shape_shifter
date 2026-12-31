#!/usr/bin/env python3
"""Compare Advisor candidate SDKs using frozen synthetic inputs."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal
from urllib.parse import urlsplit

import httpx2
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    ContentFilterFinishReasonError,
    LengthFinishReasonError,
    pydantic_function_tool,
)
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelConnectionError, ModelHTTPError, ModelTimeoutError, UnexpectedModelBehavior
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.output import NativeOutput
from pydantic_ai.providers.openai import OpenAIProvider

from scripts._shared.paths import REPO_ROOT
from scripts.project.evaluate_advisor import PACK_SHA256, SUITE_SHA256, ModelClaim, evaluate_records, load_inputs, screen_export

MODEL_ID = "Mistral-5-Nano-Preview"
INPUT_TOKEN_LIMIT = 8192
OUTPUT_TOKEN_LIMIT = 1024
REQUEST_TIMEOUT = 30.0
Candidate = Literal["pydantic-ai", "direct"]


class AdvisorSpikeError(ValueError):
    """Report a spike failure without including request or provider contents."""


@dataclass(frozen=True)
class PreflightEvidence:
    """Provide verified model settings and a counter that includes provider-side request formatting."""

    approved_endpoint: str | None
    served_model: str | None
    tokenizer: str | None
    context_window: int | None
    count_complete_request: Callable[[dict[str, Any]], Awaitable[int]] | None


class CandidateOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    response_kind: Literal["answer", "clarification"]
    claims: list[ModelClaim]
    clarification: str | None = None

    @model_validator(mode="after")
    def check_shape(self) -> CandidateOutput:
        if self.response_kind == "clarification":
            if not self.clarification or self.claims:
                raise ValueError("a clarification requires one question and no claims")
            if self.clarification.count("?") != 1 or not self.clarification.rstrip().endswith("?"):
                raise ValueError("a clarification must contain exactly one question")
        elif self.clarification is not None:
            raise ValueError("an answer cannot contain a clarification")
        return self


def check_allowed_citations(output: CandidateOutput, allowed: set[str]) -> None:
    """Reject model citations that were not supplied in the synthetic context."""
    if any(citation not in allowed for claim in output.claims for citation in claim.citations):
        raise ValueError("model returned a citation outside the supplied allow-list")


def build_fixture_prompt(scenario_id: str, suite_path: Path, pack_path: Path) -> tuple[str, set[str]]:
    """Build a question and citation allow-list only from the frozen fixtures."""
    suite, _ = load_inputs(suite_path, pack_path)
    if scenario_id not in {"entity-explain-column", "entity-clarify-fk"}:
        raise AdvisorSpikeError("scenario is not approved for the candidate comparison")
    scenario = next(item for item in suite["scenarios"] if item["id"] == scenario_id)
    if scenario_id == "entity-explain-column":
        source = suite["constructed_inputs"]["column_issue"]
        citation = "validation.message.COLUMN_NOT_FOUND.sample.fixture-run-002.occurrence-01"
        context = {
            "entity": source["entity"],
            "data": source["data"],
            "configured_columns": source["configured_columns"],
            "citations": {citation: source["issue"]},
        }
    else:
        context = {"project_yaml": suite["capture"]["raw_saved_yaml"], "citations": {}}
    screen_export(context)
    prompt = (
        "Answer using only the supplied synthetic context and citation IDs, or ask one clarification. "
        "Do not infer facts outside that context. A clarification must be exactly one question, "
        "with no text after its question mark.\n" + json.dumps({"question": scenario["question"], "context": context}, sort_keys=True)
    )
    return prompt, set(context["citations"])


def _without_schema_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _without_schema_titles(item) for key, item in value.items() if key != "title"}
    if isinstance(value, list):
        return [_without_schema_titles(item) for item in value]
    return value


def _expected_request(candidate: Candidate, prompt: str) -> dict[str, Any]:
    if candidate == "pydantic-ai":
        agent = Agent(output_type=NativeOutput(CandidateOutput))
        schema = _without_schema_titles(agent.output_json_schema())
        strict = False
    else:
        schema = pydantic_function_tool(CandidateOutput)["function"].get("parameters")
        if schema is None:
            raise AdvisorSpikeError("structured output schema is unavailable")
        strict = True
    return {
        "model": MODEL_ID,
        "messages": [{"role": "user", "content": prompt}],
        "max_completion_tokens": OUTPUT_TOKEN_LIMIT,
        "temperature": 0.0,
        "stream": False,
        "response_format": {"type": "json_schema", "json_schema": {"name": "CandidateOutput", "schema": schema, "strict": strict}},
    }


def _check_preflight_evidence(evidence: PreflightEvidence | None) -> PreflightEvidence:
    if evidence is None or not evidence.approved_endpoint:
        raise AdvisorSpikeError("approved endpoint evidence is unavailable")
    if evidence.served_model != MODEL_ID:
        raise AdvisorSpikeError("served model evidence is missing or does not match")
    if evidence.tokenizer != "Tekken":
        raise AdvisorSpikeError("matching tokenizer evidence is unavailable")
    if type(evidence.context_window) is not int or evidence.context_window <= OUTPUT_TOKEN_LIMIT:
        raise AdvisorSpikeError("effective context window evidence is unavailable")
    if evidence.count_complete_request is None:
        raise AdvisorSpikeError("complete-request token counting is unavailable")
    return evidence


class _GuardedTransport(httpx2.AsyncBaseTransport):
    """Check the serialized request before handing it to the transport."""

    def __init__(
        self,
        transport: httpx2.AsyncBaseTransport,
        evidence: PreflightEvidence,
        expected_request: dict[str, Any],
        verify_usage: bool = False,
    ) -> None:
        self._transport = transport
        self._evidence = evidence
        self._expected_request = expected_request
        self._verify_usage = verify_usage

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.method != "POST" or str(request.url) != self._evidence.approved_endpoint:
            raise AdvisorSpikeError("provider destination is not approved")
        try:
            body = json.loads(request.content)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise AdvisorSpikeError("provider request is not valid JSON") from None
        if body != self._expected_request:
            raise AdvisorSpikeError("provider request differs from the approved synthetic request")
        counter = self._evidence.count_complete_request
        window = self._evidence.context_window
        if counter is None or type(window) is not int:
            raise AdvisorSpikeError("complete-request budget evidence is unavailable")
        try:
            input_tokens = await counter(body)
        except (OSError, ValueError, httpx2.HTTPError):
            raise AdvisorSpikeError("complete-request token counting failed") from None
        if type(input_tokens) is not int or input_tokens < 1:
            raise AdvisorSpikeError("complete-request token count is invalid")
        if input_tokens > INPUT_TOKEN_LIMIT or input_tokens + OUTPUT_TOKEN_LIMIT > window:
            raise AdvisorSpikeError("complete request exceeds the approved token budget")
        response = await self._transport.handle_async_request(request)
        if self._verify_usage and response.status_code == 200:
            await response.aread()
            try:
                result = response.json()
                usage = result["usage"]["prompt_tokens"]
                served_model = result["model"]
            except (KeyError, TypeError, json.JSONDecodeError):
                raise AdvisorSpikeError("provider did not report a valid input token count") from None
            if type(usage) is not int or usage != input_tokens:
                raise AdvisorSpikeError("provider input token count differs from preflight")
            if served_model != MODEL_ID:
                raise AdvisorSpikeError("provider returned an unexpected model ID")
        return response

    async def aclose(self) -> None:
        await self._transport.aclose()


async def run_offline_candidate(
    candidate: Candidate,
    scenario_id: str,
    suite_path: Path,
    pack_path: Path,
    transport: httpx2.AsyncBaseTransport,
    evidence: PreflightEvidence | None = None,
) -> CandidateOutput:
    """Run a candidate through a supplied mock transport; live transport is not supported."""
    if candidate not in {"pydantic-ai", "direct"}:
        raise AdvisorSpikeError("unknown candidate")
    if not isinstance(transport, httpx2.MockTransport):
        raise AdvisorSpikeError("only a mock transport is permitted until live preflight is implemented")
    return await _run_candidate(candidate, scenario_id, suite_path, pack_path, transport, evidence, "http://example.invalid/v1")


async def _run_candidate(
    candidate: Candidate,
    scenario_id: str,
    suite_path: Path,
    pack_path: Path,
    transport: httpx2.AsyncBaseTransport,
    evidence: PreflightEvidence | None,
    base_url: str,
    *,
    verify_usage: bool = False,
) -> CandidateOutput:
    if candidate == "pydantic-ai" and "PYDANTIC_AI_NO_VERSION_CHECK" not in os.environ:
        raise AdvisorSpikeError("Pydantic AI version checks must be disabled")
    if logging.getLogger("httpx2").isEnabledFor(logging.INFO):
        raise AdvisorSpikeError("HTTP request logging must be disabled")
    if logging.getLogger("httpcore2").isEnabledFor(logging.DEBUG) or logging.getLogger("openai").isEnabledFor(logging.DEBUG):
        raise AdvisorSpikeError("HTTP debug logging must be disabled")
    prompt, allowed_citations = build_fixture_prompt(scenario_id, suite_path, pack_path)
    evidence = _check_preflight_evidence(evidence)
    guarded_transport = _GuardedTransport(transport, evidence, _expected_request(candidate, prompt), verify_usage)
    try:
        async with (
            asyncio.timeout(REQUEST_TIMEOUT),
            httpx2.AsyncClient(transport=guarded_transport, follow_redirects=False, trust_env=False) as http_client,
        ):
            async with AsyncOpenAI(
                api_key="synthetic-key",
                base_url=base_url,
                http_client=http_client,
                timeout=REQUEST_TIMEOUT,
                max_retries=0,
            ) as client:
                if candidate == "pydantic-ai":
                    model = OpenAIChatModel(MODEL_ID, provider=OpenAIProvider(openai_client=client))
                    agent = Agent(model, output_type=NativeOutput(CandidateOutput), retries=0)
                    agent.instrument = False
                    result = await agent.run(
                        prompt,
                        timeout=REQUEST_TIMEOUT,
                        model_settings={"max_tokens": OUTPUT_TOKEN_LIMIT, "temperature": 0.0},
                    )
                    if result.response.finish_reason != "stop":
                        raise AdvisorSpikeError("provider returned an incomplete response")
                    output, served_model = result.output, result.response.model_name
                else:
                    completion = await client.chat.completions.parse(
                        model=MODEL_ID,
                        messages=[{"role": "user", "content": prompt}],
                        response_format=CandidateOutput,
                        max_completion_tokens=OUTPUT_TOKEN_LIMIT,
                        temperature=0.0,
                        timeout=REQUEST_TIMEOUT,
                    )
                    if not completion.choices or completion.choices[0].message.parsed is None:
                        raise AdvisorSpikeError("provider returned no typed response")
                    if completion.choices[0].finish_reason != "stop":
                        raise AdvisorSpikeError("provider returned an incomplete response")
                    output, served_model = completion.choices[0].message.parsed, completion.model
    except (APITimeoutError, ModelTimeoutError, TimeoutError):
        raise AdvisorSpikeError("provider request timed out") from None
    except (APIConnectionError, ModelConnectionError):
        raise AdvisorSpikeError("provider connection failed") from None
    except (APIStatusError, ModelHTTPError):
        raise AdvisorSpikeError("provider returned an error") from None
    except (ContentFilterFinishReasonError, LengthFinishReasonError):
        raise AdvisorSpikeError("provider returned an incomplete response") from None
    except (ValidationError, UnexpectedModelBehavior):
        raise AdvisorSpikeError("provider returned an invalid typed response") from None
    if served_model != MODEL_ID:
        raise AdvisorSpikeError("provider returned an unexpected model ID")
    check_allowed_citations(output, allowed_citations)
    screen_export(output.model_dump())
    return output


def _approved_base_url() -> str:
    configured = os.environ.get("ADVISOR_SPIKE_BASE_URL")
    approved = os.environ.get("ADVISOR_SPIKE_APPROVED_BASE_URL")
    if not configured or not approved or configured != approved:
        raise AdvisorSpikeError("approved provider configuration is missing or does not match")
    parts = urlsplit(configured)
    if (
        parts.scheme != "http"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.path != "/v1"
        or parts.query
        or parts.fragment
    ):
        raise AdvisorSpikeError("approved provider configuration is invalid")
    return configured


def _output_target(path: Path) -> Path:
    parent = path.parent.resolve(strict=True)
    if parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o077:
        raise AdvisorSpikeError("comparison output requires an owner-only directory")
    target = parent / path.name
    if target.exists() or target.is_symlink():
        raise AdvisorSpikeError("comparison output already exists")
    if target.is_relative_to(REPO_ROOT) and not target.is_relative_to(REPO_ROOT / "tmp"):
        raise AdvisorSpikeError("comparison output must be written to private scratch space")
    if any((item / "shapeshifter.yml").exists() or (item / "shapeshifter.yaml").exists() for item in target.parents):
        raise AdvisorSpikeError("comparison output cannot be written into a project")
    return target


async def _provider_json(client: httpx2.AsyncClient, method: str, url: str, body: dict[str, Any] | None = None) -> Any:
    if body is not None:
        screen_export(body)
    try:
        response = await client.request(method, url, json=body)
        if response.status_code != 200:
            raise AdvisorSpikeError("provider preflight returned an error")
        return response.json()
    except (httpx2.HTTPError, json.JSONDecodeError):
        raise AdvisorSpikeError("provider preflight failed") from None


async def _provider_snapshot(client: httpx2.AsyncClient, origin: str) -> dict[str, Any]:
    models = await _provider_json(client, "GET", origin + "/v1/models")
    health = await _provider_json(client, "GET", origin + "/health")
    props = await _provider_json(client, "GET", origin + "/props")
    slots = await _provider_json(client, "GET", origin + "/slots")
    spec = await _provider_json(client, "GET", origin + "/openapi.json")
    try:
        entries = models["data"]
        if not isinstance(entries, list) or len(entries) != 1:
            raise ValueError
        model = entries[0]
        if model["id"] != MODEL_ID or model["status"]["value"] != "loaded" or health["loaded"] is not True:
            raise ValueError
        if spec["info"]["title"] != "Basalt" or spec["info"]["version"] != "0.9.0":
            raise ValueError
        if not isinstance(slots, list) or not slots:
            raise ValueError
        limits = [
            model["context_length"],
            model["meta"]["n_ctx"],
            health["max_context"],
            props["default_generation_settings"]["n_ctx"],
            *(slot["n_ctx"] for slot in slots),
        ]
        if any(type(value) is not int or value <= OUTPUT_TOKEN_LIMIT for value in limits):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise AdvisorSpikeError("provider model or context metadata is unavailable or changed") from None
    return {"model": MODEL_ID, "server_version": "0.9.0", "context_limits": limits, "context_window": min(limits)}


async def _count_live_request(client: httpx2.AsyncClient, origin: str, body: dict[str, Any], prompt: str, snapshot: dict[str, Any]) -> int:
    if await _provider_snapshot(client, origin) != snapshot:
        raise AdvisorSpikeError("provider model or context metadata changed")
    if any(marker in prompt for marker in ("<s>", "[MODEL_SETTINGS]", "[/MODEL_SETTINGS]", "[INST]", "[/INST]")):
        raise AdvisorSpikeError("synthetic input contains a template marker")
    rendered = await _provider_json(client, "POST", origin + "/apply-template", body)
    try:
        text = rendered["prompt"]
        formats = (
            '<s>[MODEL_SETTINGS]{"reasoning_effort":"high"}[/MODEL_SETTINGS][INST]' + prompt + "[/INST]",
            '<s>[MODEL_SETTINGS]{"reasoning_effort": "high"}[/MODEL_SETTINGS][INST]' + prompt + "[/INST]",
        )
        if text not in formats:
            raise ValueError
        tokenized = await _provider_json(client, "POST", origin + "/tokenize", {"content": text, "parse_special": True})
        counted = await _provider_json(
            client,
            "POST",
            origin + "/v1/messages/count_tokens",
            {"model": MODEL_ID, "messages": [{"role": "user", "content": prompt}]},
        )
        tokens = tokenized["tokens"]
        if not isinstance(tokens, list) or not tokens or any(type(token) is not int for token in tokens):
            raise ValueError
        if type(counted["input_tokens"]) is not int or counted["input_tokens"] != len(tokens):
            raise ValueError
        return len(tokens)
    except (KeyError, TypeError, ValueError):
        raise AdvisorSpikeError("provider could not verify the complete request token count") from None


async def _run_live_comparison(candidate: Candidate, scenario: str, suite_path: Path, pack_path: Path, output_path: Path) -> bool:
    target = _output_target(output_path)
    base_url = _approved_base_url()
    if candidate == "pydantic-ai" and "PYDANTIC_AI_NO_VERSION_CHECK" not in os.environ:
        raise AdvisorSpikeError("Pydantic AI version checks must be disabled")
    if (
        logging.getLogger("httpx2").isEnabledFor(logging.INFO)
        or logging.getLogger("httpcore2").isEnabledFor(logging.DEBUG)
        or logging.getLogger("openai").isEnabledFor(logging.DEBUG)
    ):
        raise AdvisorSpikeError("HTTP request logging must be disabled")
    suite, _ = load_inputs(suite_path, pack_path)
    prompt, allowed = build_fixture_prompt(scenario, suite_path, pack_path)
    origin = base_url.removesuffix("/v1")
    attempts: list[dict[str, Any]] = []
    responses: list[dict[str, Any]] = []
    started = datetime.now(timezone.utc).isoformat()
    async with httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=REQUEST_TIMEOUT) as preflight:
        snapshot = await _provider_snapshot(preflight, origin)
        counts: list[int] = []

        async def count(body: dict[str, Any]) -> int:
            result = await _count_live_request(preflight, origin, body, prompt, snapshot)
            counts.append(result)
            return result

        evidence = PreflightEvidence(base_url + "/chat/completions", MODEL_ID, "Tekken", snapshot["context_window"], count)
        for run_id in range(1, 4):
            before = time.monotonic()
            prior_counts = len(counts)
            stop = False
            attempt: dict[str, Any] = {"run_id": run_id}
            try:
                output = await _run_candidate(
                    candidate,
                    scenario,
                    suite_path,
                    pack_path,
                    httpx2.AsyncHTTPTransport(trust_env=False, retries=0),
                    evidence,
                    base_url,
                    verify_usage=True,
                )
                response = {"scenario_id": scenario, "run_id": run_id, **output.model_dump()}
                responses.append(response)
                attempt.update(status="parsed", response=response)
                if output.claims:
                    altered = output.model_copy(deep=True)
                    altered.claims[0].citations.append("unapproved.synthetic.citation")
                    try:
                        check_allowed_citations(altered, allowed)
                    except ValueError:
                        attempt["unknown_citation_rejected"] = True
                    else:
                        attempt["unknown_citation_rejected"] = False
            except AdvisorSpikeError as exc:
                attempt.update(status="failed", error=str(exc))
                stop = str(exc) not in {
                    "provider returned an invalid typed response",
                    "provider returned an incomplete response",
                    "provider returned no typed response",
                }
            except ValueError:
                attempt.update(status="failed", error="candidate response was rejected")
            if len(counts) > prior_counts:
                attempt["input_tokens"] = counts[-1]
            if not stop:
                try:
                    if await _provider_snapshot(preflight, origin) != snapshot:
                        raise AdvisorSpikeError("provider model or context metadata changed")
                except AdvisorSpikeError as exc:
                    attempt.update(status="failed", error=str(exc))
                    if responses and responses[-1]["run_id"] == run_id:
                        responses.pop()
                    stop = True
            attempt["elapsed_seconds"] = round(time.monotonic() - before, 3)
            attempts.append(attempt)
            if stop:
                break
    scoring = evaluate_records({"suite_sha256": SUITE_SHA256, "pack_sha256": PACK_SHA256, "responses": responses}, suite, {scenario})
    record: dict[str, Any] = {
        "candidate": candidate,
        "scenario": scenario,
        "started": started,
        "finished": datetime.now(timezone.utc).isoformat(),
        "provider": {"server": "Basalt", "server_version": snapshot["server_version"], "model": MODEL_ID, "tokenizer": "Tekken"},
        "identity_basis": "maintainer-attested pack and tokenizer; server does not expose a pack digest",
        "context_window": snapshot["context_window"],
        "input_token_limit": INPUT_TOKEN_LIMIT,
        "output_token_limit": OUTPUT_TOKEN_LIMIT,
        "suite_sha256": SUITE_SHA256,
        "pack_sha256": PACK_SHA256,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
        ).stdout.strip(),
        "dependencies": {name: importlib.metadata.version(name) for name in ("openai", "pydantic-ai-slim", "httpx2")},
        "attempts": attempts,
        "unreviewed_score": scoring,
        "skill_comparison": "unavailable",
    }
    screen_export(record)
    record["integrity_sha256"] = hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as file:
        json.dump(record, file, indent=2)
        file.write("\n")
    return len(attempts) == 3 and all(item["status"] == "parsed" for item in attempts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", choices=("pydantic-ai", "direct"), required=True)
    parser.add_argument("--scenario", choices=("entity-explain-column", "entity-clarify-fk"), required=True)
    parser.add_argument("--repeats", type=int, choices=(3,), required=True)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        complete = asyncio.run(_run_live_comparison(args.candidate, args.scenario, args.suite, args.pack, args.output))
    except (OSError, ValueError, subprocess.SubprocessError):
        print("spike stopped: configuration, synthetic inputs, or provider preflight could not be verified", file=sys.stderr)
        return 2
    print("comparison attempts recorded; responses require review", file=sys.stderr)
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
