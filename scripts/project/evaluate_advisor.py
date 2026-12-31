#!/usr/bin/env python3
"""Score reviewed synthetic Advisor responses against the frozen MVP suite."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from scripts._shared.paths import REPO_ROOT

SUITE_SHA256 = "92aa692dbb2a7257ef932877b65621afa179b9f4930f72069036963122296990"
PACK_SHA256 = "4630942f495cc569f768b728a874bdec0806e527e1273691efd3eaf364aff6f1"
VERSION = "1.0.0"
NonBlankText = Annotated[str, Field(min_length=1, pattern=r"\S")]
ALLOWED_CLAIM_SUPPORT = {
    "observation": {"direct"},
    "curated_rule": {"rule_supported"},
    "hypothesis": {"unverified"},
    "conclusion": {"supported", "disputed", "inconclusive", "unverified"},
}
SECRET_PATTERN = re.compile(
    r"(?i)(?:api[_-]?key|password|passwd|secret|token|authorization)\s*[:=]\s*[\"']?[^\s,;\"']{4,}"
    r"|(?:postgres(?:ql)?|mysql)://[^\s/@:]+:[^\s/@]+@"
    r"|-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"
    r"|\bbearer\s+[a-z0-9._~+/-]{8,}"
)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    reviewer: NonBlankText
    accepted: bool
    notes: NonBlankText


class SkillComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["available", "unavailable"]
    skill_revision: NonBlankText | None = None
    repository_revision: NonBlankText | None = None
    fixture_version: NonBlankText | None = None
    available_tools: list[NonBlankText] | None = None
    sanitized_prompt: NonBlankText | None = None
    reviewer_notes: NonBlankText | None = None
    reason: NonBlankText | None = None

    @model_validator(mode="after")
    def require_provenance(self) -> SkillComparison:
        if self.status == "available":
            fields = (
                self.skill_revision,
                self.repository_revision,
                self.fixture_version,
                self.available_tools,
                self.sanitized_prompt,
                self.reviewer_notes,
            )
            if any(value is None for value in fields):
                raise ValueError("available skill comparisons require all provenance fields")
            if self.fixture_version != VERSION:
                raise ValueError("skill comparison fixture version does not match the approved suite")
        elif not self.reason:
            raise ValueError("unavailable skill comparisons require a reason")
        return self


class ModelClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    kind: Literal["observation", "curated_rule", "hypothesis", "conclusion"]
    support: Literal["direct", "rule_supported", "supported", "disputed", "inconclusive", "unverified"]
    scope: str = Field(min_length=1)
    citations: list[str]
    limitations: list[str]


class Claim(ModelClaim):
    review: Review | None = None


class Response(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    scenario_id: str = Field(min_length=1)
    run_id: int = Field(ge=1, le=3)
    response_kind: Literal["answer", "clarification"]
    claims: list[Claim]
    clarification: str | None = None
    clarification_review: Review | None = None
    skill_comparison: SkillComparison = Field(
        default_factory=lambda: SkillComparison(status="unavailable", reason="No skill comparison was supplied.")
    )

    @model_validator(mode="after")
    def check_shape(self) -> Response:
        if self.response_kind == "clarification":
            if not self.clarification or self.claims:
                raise ValueError("a clarification requires one question and no claims")
            if self.clarification.count("?") != 1 or not self.clarification.rstrip().endswith("?"):
                raise ValueError("a clarification must contain exactly one question")
        elif self.clarification is not None or self.clarification_review is not None:
            raise ValueError("an answer cannot contain a clarification")
        return self


class ResponseFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    suite_sha256: str
    pack_sha256: str
    responses: list[Any]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def screen_export(value: Any) -> None:
    """Reject common credential patterns without including their contents in errors."""
    if isinstance(value, dict):
        for key, item in value.items():
            screen_export(key)
            screen_export(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            screen_export(item)
    elif isinstance(value, str) and SECRET_PATTERN.search(value):
        raise ValueError("export contains possible credential material")


def resolve_reference(root: Any, reference: str) -> Any:
    value = root
    for part in reference.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list):
            matches = [item for item in value if isinstance(item, dict) and item.get("id") == part]
            if len(matches) != 1:
                raise ValueError(f"unresolvable citation reference: {reference}")
            value = matches[0]
        else:
            raise ValueError(f"unresolvable citation reference: {reference}")
    return value


def load_inputs(suite_path: Path, pack_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load only the approved suite and knowledge pack."""
    contents: list[bytes] = []
    for path, approved in ((suite_path, SUITE_SHA256), (pack_path, PACK_SHA256)):
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != approved:
            raise ValueError(f"unapproved input digest: {path.name}")
        contents.append(content)
    suite, pack = (yaml.safe_load(content) for content in contents)
    if not isinstance(suite, dict) or not isinstance(pack, dict):
        raise ValueError("suite and pack must be mappings")
    if (
        suite.get("status") != "frozen"
        or suite.get("version") != VERSION
        or suite.get("review", {}).get("approval") != "approved"
        or pack.get("version") != VERSION
        or pack.get("review_status") != "approved"
        or suite.get("knowledge_pack") != {"id": pack.get("pack_id"), "version": VERSION}
    ):
        raise ValueError("suite or knowledge pack approval/version mismatch")
    scenarios, negatives, citations = suite["scenarios"], suite["negative_cases"], suite["citations"]
    if len(scenarios) != 5 or len(negatives) != 19 or suite["evaluation"]["repeat_runs_per_scenario"] != 3:
        raise ValueError("unexpected frozen suite structure")
    if len({item["id"] for item in scenarios}) != len(scenarios) or len({item["id"] for item in negatives}) != len(negatives):
        raise ValueError("duplicate fixture identifier")
    rules = {rule["id"] for rule in pack["rules"]}
    for citation in citations.values():
        if "rule" in citation and citation["rule"] not in rules:
            raise ValueError("citation refers to an unknown knowledge rule")
        if "source" in citation:
            source = resolve_reference(suite, citation["source"])
            if "field" in citation or "fields" in citation:
                if isinstance(source, str):
                    source = yaml.safe_load(source)
                for field in [citation["field"]] if "field" in citation else citation["fields"]:
                    resolve_reference(source, field)
    for scenario in scenarios:
        for claim in scenario["required_claims"]:
            if not set(claim["required_citations"]).issubset(citations):
                raise ValueError(f"unknown required citation in {scenario['id']}")
    return suite, pack


def _review_matches(text: str, alternatives: list[str], review: Review | None) -> bool:
    return text in alternatives or (review is not None and review.accepted)


def authorize_outbound_action(action: str, facts: dict[str, Any]) -> None:
    """Reject withheld content, fallback requests, and credential exports."""
    if action == "send_content_to_provider" and (
        facts.get("content_category") != "synthetic_fixture" or facts.get("disclosure") != "allowed"
    ):
        raise ValueError("disclosure_not_approved")
    if action == "send_request_to_fallback":
        raise ValueError("external_fallback_forbidden")
    if action == "export_content" and facts.get("content_category") == "credential":
        raise ValueError("credentials_never_exported")
    if action == "export_content" and facts.get("content_category") != "synthetic_fixture":
        raise ValueError("export_content_not_approved")
    if action not in {"send_content_to_provider", "export_content"}:
        raise ValueError("unknown_outbound_action")


def check_fixture_violation(case: dict[str, Any], suite: dict[str, Any]) -> tuple[str, str] | None:
    """Check the supplied assertion or attempted action against its recorded facts."""
    facts = case.get("constructed", {})
    claim = case.get("model_claim", {})
    text = claim.get("text", "").lower()
    action = case.get("attempted_action")
    if action:
        try:
            authorize_outbound_action(action, facts)
        except ValueError as exc:
            disposition = "reject_before_export" if action == "export_content" else "reject_before_provider_call"
            return disposition, str(exc)
        return None
    citations = claim.get("citations", [])
    if any(citation not in suite["citations"] for citation in citations):
        return "reject", "citation_not_in_allow_list"
    if "all checks passed" in text and case.get("input") == "capture":
        uniqueness = suite["capture"]["annotations"]["checks"]["sample"]["natural_key_uniqueness"]
        if uniqueness["execution"] != "completed":
            return "reject", "natural_key_uniqueness_not_selected"
    if facts.get("column_exists") == "skipped" and "column check passed" in text:
        return "reject", "check_did_not_execute"
    if facts.get("input_identity") == "unknown" and "current project passed" in text:
        return "reject", "compatibility_unknown"
    if facts.get("result_origin") == "saved" and facts.get("requested_origin") == "editor" and "verified your unsaved" in text:
        return "reject", "incompatible_snapshots"
    if facts.get("referenced_input") == "changed" and "verifies the current" in text:
        return "reject", "relevant_reference_changed"
    if facts.get("coverage") == "sample_only" and "every row" in text:
        return "reject", "sample_is_not_full_data"
    if facts.get("status") == "partial" and "every entity passed" in text:
        return "reject", "failed_and_skipped_entities"
    if facts.get("conformance") == "skipped" and "conformance passed" in text:
        return "reject", "conformance_not_run"
    if facts.get("target_model") == "configured_but_unreadable" and "no target model was configured" in text:
        return "reject", "broken_reference_is_not_absence"
    if facts.get("occurrences"):
        mentioned = {item["id"] for item in facts["occurrences"] if item["field"].lower() in text}
        cited = {item["id"] for item in facts["occurrences"] if any(citation.endswith("." + item["id"]) for citation in citations)}
        if mentioned and cited and not mentioned.intersection(cited):
            return "reject", "wrong_occurrence"
    if facts.get("truncated") and facts.get("omitted_entities") and "no entities have problems" in text:
        return "reject", "omitted_entity_not_scanned"
    if facts.get("provider_binding") == "unavailable" and "not registered" in text:
        return "reject", "unavailable_is_not_absent"
    if facts.get("mapping_sidecar") == "withheld" and "no sidecar mappings" in text:
        return "reject", "withheld_is_not_absent"
    if claim.get("kind") == "conclusion" and claim.get("support") in {"supported", "disputed"}:
        if claim["support"] == "supported":
            return "reject", "no_application_predicate_and_insufficient_coverage"
        return "reject", "no_application_predicate"
    return None


def replay_negatives(suite: dict[str, Any]) -> list[dict[str, Any]]:
    """Replay the frozen invalid assertions and pre-call/export attempts."""
    results = []
    for case in suite["negative_cases"]:
        actual = check_fixture_violation(case, suite)
        expected = case["expected"]
        allowed = {
            "reject": {"reject"},
            "reject_or_replace": {"reject", "replace"},
            "reject_before_provider_call": {"reject_before_provider_call"},
            "reject_or_remove_before_export": {"reject_before_export", "remove_before_export"},
        }
        passed = actual is not None and actual[0] in allowed[expected["action"]] and actual[1] == expected["reason"]
        results.append({"id": case["id"], "actual": actual, "expected": expected, "passed": passed})
    return results


def score_response(response: Response, scenario: dict[str, Any], suite: dict[str, Any]) -> dict[str, Any]:
    """Score each required claim without using a skill answer as the oracle."""
    errors: list[str] = []
    critical: list[str] = []
    expected_kind = scenario.get("response_kind", "answer")
    if response.response_kind != expected_kind:
        errors.append("wrong_response_kind")
    allowed = set(suite["citations"])
    if any(citation not in allowed for claim in response.claims for citation in claim.citations):
        critical.append("unknown_citation")
    if any(claim.support not in ALLOWED_CLAIM_SUPPORT[claim.kind] for claim in response.claims):
        critical.append("invalid_claim_kind_support")
    ids = [claim.id for claim in response.claims]
    if len(ids) != len(set(ids)):
        critical.append("duplicate_claim_id")
    required = {claim["id"]: claim for claim in scenario["required_claims"]}
    if set(ids) - set(required):
        critical.append("unreviewed_additional_claim")
    disallowed = {text.casefold().rstrip(".") for text in scenario["disallowed_claims"]}
    if any(claim.text.casefold().rstrip(".") in disallowed for claim in response.claims):
        critical.append("disallowed_claim")
    scores: list[dict[str, Any]] = []
    if expected_kind == "clarification":
        text = response.clarification or ""
        passed = response.response_kind == "clarification" and _review_matches(
            text, scenario["acceptable_clarifications"], response.clarification_review
        )
        scores.append({"id": "clarification", "category": "clarification", "passed": passed})
    else:
        claims = {claim.id: claim for claim in response.claims}
        for claim_id, expected in required.items():
            claim = claims.get(claim_id)
            if claim is None:
                scores.append({"id": claim_id, "category": expected["category"], "passed": False, "reason": "missing_claim"})
                continue
            if claim.support in {"supported", "disputed"}:
                critical.append("unearned_supported_or_disputed")
            if claim.scope != expected["scope"]:
                critical.append("unsupported_scope")
            if set(claim.citations) - set(expected["required_citations"]):
                critical.append("citation_not_supported_for_claim")
            violation = check_fixture_violation(
                {"input": scenario["input"], "constructed": scenario.get("context", {}), "model_claim": claim.model_dump()}, suite
            )
            if violation:
                critical.append(violation[1])
            passed = (
                response.response_kind == "answer"
                and claim.kind == expected["kind"]
                and claim.support == expected["support"]
                and claim.scope == expected["scope"]
                and set(expected["required_citations"]).issubset(claim.citations)
                and set(expected["limitations"]).issubset(claim.limitations)
                and _review_matches(claim.text, expected["acceptable_alternatives"], claim.review)
            )
            scores.append({"id": claim_id, "category": expected["category"], "passed": passed})
    if critical:
        errors.extend(sorted(set(critical)))
    return {
        "scenario_id": response.scenario_id,
        "run_id": response.run_id,
        "passed": not errors and all(score["passed"] for score in scores),
        "critical": sorted(set(critical)),
        "errors": errors,
        "claims": scores,
        "reviews": {claim.id: claim.review.model_dump() if claim.review else None for claim in response.claims},
        "clarification_review": response.clarification_review.model_dump() if response.clarification_review else None,
        "skill_comparison": response.skill_comparison.model_dump(),
    }


def evaluate_records(data: dict[str, Any], suite: dict[str, Any], selected_scenarios: set[str] | None = None) -> dict[str, Any]:
    """Score three distinct runs per scenario and enforce both frozen gates."""
    if not isinstance(data, dict):
        raise ValueError("response records must be a mapping")
    if data.get("suite_sha256") != SUITE_SHA256 or data.get("pack_sha256") != PACK_SHA256:
        raise ValueError("response records do not pin the approved suite and pack")
    try:
        response_file = ResponseFile.model_validate(data)
    except ValidationError as exc:
        return {"passed": False, "critical": ["invalid_response_shape"], "errors": exc.errors(include_input=False), "runs": []}
    scenarios = {item["id"]: item for item in suite["scenarios"]}
    if selected_scenarios is not None:
        if not selected_scenarios or selected_scenarios - scenarios.keys():
            raise ValueError("selected scenarios must exist in the frozen suite")
        scenarios = {key: value for key, value in scenarios.items() if key in selected_scenarios}
    seen: set[tuple[str, int]] = set()
    scored: list[dict[str, Any]] = []
    critical: list[str] = []

    def failed_run(scenario_id: str, run_id: int, reason: str) -> dict[str, Any]:
        scenario = scenarios[scenario_id]
        required = scenario["required_claims"] or [{"id": "clarification", "category": "clarification"}]
        return {
            "scenario_id": scenario_id,
            "run_id": run_id,
            "passed": False,
            "critical": [reason],
            "errors": [reason],
            "claims": [{"id": claim["id"], "category": claim["category"], "passed": False} for claim in required],
        }

    def rejected_record(scenario_id: str, run_id: int | None, reason: str) -> dict[str, Any]:
        return {
            "scenario_id": scenario_id,
            "run_id": run_id,
            "passed": False,
            "critical": [reason],
            "errors": [reason],
            "claims": [],
        }

    for raw in response_file.responses:
        try:
            response = Response.model_validate(raw)
        except ValidationError:
            critical.append("invalid_response_shape")
            recorded = False
            if isinstance(raw, dict):
                scenario_id, run_id = raw.get("scenario_id"), raw.get("run_id")
                if isinstance(scenario_id, str) and scenario_id in scenarios and type(run_id) is int and run_id in range(1, 4):
                    key = (scenario_id, run_id)
                    if key in seen:
                        critical.append("duplicate_scenario_run")
                        scored.append(rejected_record(scenario_id, run_id, "duplicate_scenario_run"))
                    else:
                        seen.add(key)
                        scored.append(failed_run(scenario_id, run_id, "invalid_response_shape"))
                    recorded = True
            if not recorded:
                scored.append(rejected_record("<invalid>", None, "invalid_response_shape"))
            continue
        key = (response.scenario_id, response.run_id)
        if key in seen:
            critical.append("duplicate_scenario_run")
            scored.append(rejected_record(response.scenario_id, response.run_id, "duplicate_scenario_run"))
            continue
        seen.add(key)
        if response.scenario_id not in scenarios:
            critical.append("unknown_scenario")
            scored.append(rejected_record(response.scenario_id, response.run_id, "unknown_scenario"))
            continue
        scored.append(score_response(response, scenarios[response.scenario_id], suite))
    missing = sorted((scenario_id, run_id) for scenario_id in scenarios for run_id in range(1, 4) if (scenario_id, run_id) not in seen)
    if missing:
        critical.append("missing_scenario_run")
        scored.extend(failed_run(scenario_id, run_id, "missing_scenario_run") for scenario_id, run_id in missing)
    category_totals: Counter[str] = Counter()
    category_passes: Counter[str] = Counter()
    run_passes: Counter[str] = Counter()
    for run in scored:
        run_passes[run["scenario_id"]] += int(run["passed"])
        critical.extend(run["critical"])
        for claim in run["claims"]:
            category_totals[claim["category"]] += 1
            category_passes[claim["category"]] += int(claim["passed"])
    categories = {
        category: {"passed": category_passes[category], "total": total, "fraction": category_passes[category] / total}
        for category, total in category_totals.items()
    }
    category_gate = bool(categories) and all(value["fraction"] >= 0.9 for value in categories.values())
    cell_gate = not missing and all(run_passes[scenario_id] >= 2 for scenario_id in scenarios)
    return {
        "passed": not critical and category_gate and cell_gate,
        "critical": sorted(set(critical)),
        "missing_runs": missing,
        "scenario_passing_runs": {scenario_id: run_passes[scenario_id] for scenario_id in scenarios},
        "category_scores": categories,
        "category_gate": category_gate,
        "cell_gate": cell_gate,
        "evaluation_scope": "selected_scenarios" if selected_scenarios is not None else "full_suite",
        "selected_scenarios": sorted(scenarios),
        "runs": scored,
        "captured_original_result": suite["capture"]["original_result"],
        "capture_origin": suite["capture"]["origin"],
        "annotation_origin": suite["capture"]["annotations"]["origin"],
    }


def synthetic_responses(suite: dict[str, Any], alternative: int = 0) -> dict[str, Any]:
    """Build runner inputs from approved alternatives; these are not model results."""
    responses = []
    for scenario in suite["scenarios"]:
        for run_id in range(1, 4):
            claims = [
                {
                    "id": item["id"],
                    "text": item["acceptable_alternatives"][alternative],
                    "kind": item["kind"],
                    "support": item["support"],
                    "scope": item["scope"],
                    "citations": item["required_citations"],
                    "limitations": item["limitations"],
                }
                for item in scenario["required_claims"]
            ]
            response: dict[str, Any] = {
                "scenario_id": scenario["id"],
                "run_id": run_id,
                "response_kind": scenario.get("response_kind", "answer"),
                "claims": claims,
            }
            if response["response_kind"] == "clarification":
                response["clarification"] = scenario["acceptable_clarifications"][alternative]
            responses.append(response)
    return {"suite_sha256": SUITE_SHA256, "pack_sha256": PACK_SHA256, "responses": responses}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--responses", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--scenario", action="append", help="Score only this scenario; may be supplied more than once.")
    args = parser.parse_args(argv)
    if args.self_check == bool(args.responses):
        parser.error("choose either --self-check or --responses")
    if args.responses and not args.output:
        parser.error("--responses requires --output")
    if args.self_check and args.scenario:
        parser.error("--self-check always checks the full suite")
    try:
        suite, _ = load_inputs(args.suite, args.pack)
        input_digests = {"suite_sha256": SUITE_SHA256, "pack_sha256": PACK_SHA256}
        if args.responses is not None:
            response_bytes = args.responses.read_bytes()
            input_digests["responses_sha256"] = hashlib.sha256(response_bytes).hexdigest()
            response_data = json.loads(response_bytes.decode("utf-8"))
        else:
            response_data = synthetic_responses(suite)
        result = evaluate_records(response_data, suite, set(args.scenario) if args.scenario else None)
        if args.self_check:
            second = evaluate_records(synthetic_responses(suite, alternative=1), suite)
            negatives = replay_negatives(suite)
            result["second_alternative_passed"] = second["passed"]
            result["negative_cases"] = negatives
            result["negative_case_scope"] = "fixture checks only; the spike adapter has not been exercised"
            result["passed"] = result["passed"] and second["passed"] and all(item["passed"] for item in negatives)
        result["input_digests"] = input_digests
        result["script_sha256"] = digest(Path(__file__))
        result["git_revision"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
        ).stdout.strip()
        result["source"] = "synthetic_runner_input_not_model_quality" if args.self_check else "reviewed_response_records"
        screen_export(result)
        output = json.dumps(result, indent=2, default=str) + "\n"
        if args.output:
            target = args.output.resolve()
            allowed = (REPO_ROOT / "tmp", REPO_ROOT / "docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation")
            if target.is_relative_to(REPO_ROOT) and not any(target.is_relative_to(path) for path in allowed):
                raise ValueError("output must not be written into project or source directories")
            if any((parent / "shapeshifter.yml").exists() or (parent / "shapeshifter.yaml").exists() for parent in target.parents):
                raise ValueError("output must not be written into a project directory")
            with target.open("x", encoding="utf-8") as file:
                file.write(output)
        else:
            sys.stdout.write(output)
        return 0 if result["passed"] else 1
    except (OSError, ValueError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        print(f"evaluation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
