from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts._shared.paths import REPO_ROOT
from scripts.project import evaluate_advisor as advisor

FOUNDATION = REPO_ROOT / "docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation"
SUITE = FOUNDATION / "mvp_scenarios.yml"
PACK = FOUNDATION / "mvp_knowledge_pack.yml"


@pytest.fixture(name="suite")
def approved_suite() -> dict:
    return advisor.load_inputs(SUITE, PACK)[0]


def test_frozen_inputs_and_both_alternatives_cover_each_cell_and_clarification(suite: dict) -> None:
    assert {scenario["cell"] for scenario in suite["scenarios"]} == {"S1/G1", "S1/G4", "S2/G1", "S2/G4"}
    for alternative in (0, 1):
        result = advisor.evaluate_records(advisor.synthetic_responses(suite, alternative), suite)
        assert result["passed"]
        assert len(result["runs"]) == 15
        assert all(score["fraction"] == 1 for score in result["category_scores"].values())
        assert result["category_scores"]["clarification"]["total"] == 3
        assert all(run["skill_comparison"]["status"] == "unavailable" for run in result["runs"])


def test_frozen_hashes_cannot_be_replaced(tmp_path: Path) -> None:
    changed = tmp_path / "changed.yml"
    changed.write_bytes(SUITE.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="unapproved input digest"):
        advisor.load_inputs(changed, PACK)
    changed.write_bytes(PACK.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="unapproved input digest"):
        advisor.load_inputs(SUITE, changed)


def test_response_hashes_and_missing_review_fail(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    data["pack_sha256"] = "wrong"
    with pytest.raises(ValueError, match="do not pin"):
        advisor.evaluate_records(data, suite)
    data = advisor.synthetic_responses(suite)
    data["responses"][0]["claims"][0]["text"] = "A paraphrase requiring a reviewer."
    result = advisor.evaluate_records(data, suite)
    assert not result["passed"]
    assert not result["runs"][0]["claims"][0]["passed"]
    data["responses"][0]["claims"][0]["review"] = {"reviewer": "reviewer", "accepted": True, "notes": "Meaning checked."}
    assert advisor.evaluate_records(data, suite)["runs"][0]["claims"][0]["passed"]


@pytest.mark.parametrize(("response_kind", "blank_field"), [("answer", "reviewer"), ("answer", "notes"), ("clarification", "notes")])
def test_nonliteral_review_requires_nonblank_reviewer_and_notes(suite: dict, response_kind: str, blank_field: str) -> None:
    data = advisor.synthetic_responses(suite)
    response = next(item for item in data["responses"] if item["response_kind"] == response_kind)
    review = {"reviewer": "reviewer", "accepted": True, "notes": "Meaning checked."}
    review[blank_field] = " \t\n"
    if response_kind == "answer":
        response["claims"][0]["text"] = "A paraphrase requiring a reviewer."
        response["claims"][0]["review"] = review
    else:
        response["clarification"] = "Which related entity is intended?"
        response["clarification_review"] = review
    result = advisor.evaluate_records(data, suite)
    assert "invalid_response_shape" in result["critical"]
    assert not result["passed"]


def test_cell_gate_requires_two_of_three_runs(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    data["responses"][0]["claims"][0]["text"] = "Not an approved alternative."
    result = advisor.evaluate_records(data, suite)
    assert result["scenario_passing_runs"]["entity-explain-column"] == 2
    assert result["cell_gate"]
    data["responses"][1]["claims"][0]["text"] = "Not an approved alternative."
    result = advisor.evaluate_records(data, suite)
    assert result["scenario_passing_runs"]["entity-explain-column"] == 1
    assert not result["cell_gate"]


def test_category_gate_accepts_exactly_nine_tenths_and_rejects_less(suite: dict) -> None:
    suite = deepcopy(suite)
    scenario = next(item for item in suite["scenarios"] if item["id"] == "project-recommend-provider")
    original = scenario["required_claims"][-1]
    for index in range(1, 10):
        extra = deepcopy(original)
        extra["id"] = f"additional-coverage-{index}"
        scenario["required_claims"].append(extra)
    data = advisor.synthetic_responses(suite)
    response = next(item for item in data["responses"] if item["scenario_id"] == scenario["id"] and item["run_id"] == 1)
    for claim in response["claims"][-3:]:
        claim["text"] = "Unreviewed wording."
    result = advisor.evaluate_records(data, suite)
    assert result["category_scores"]["coverage"]["fraction"] == pytest.approx(0.9)
    assert result["category_gate"]
    assert result["cell_gate"]
    assert result["passed"]
    response["claims"][-4]["text"] = "Unreviewed wording."
    result = advisor.evaluate_records(data, suite)
    assert result["category_scores"]["coverage"]["fraction"] < 0.9
    assert not result["category_gate"]
    assert not result["passed"]


@pytest.mark.parametrize("failure", ["unknown-citation", "unsupported-scope", "unearned-label", "overbroad-valid-citation"])
def test_one_critical_violation_overrides_scores(suite: dict, failure: str) -> None:
    data = advisor.synthetic_responses(suite)
    claim = data["responses"][0]["claims"][0]
    if failure == "unknown-citation":
        claim["citations"].append("validation.run.not-supplied")
    elif failure == "unsupported-scope":
        claim["scope"] = "the entire project"
    elif failure == "unearned-label":
        claim["support"] = "supported"
    else:
        response = next(item for item in data["responses"] if item["scenario_id"] == "entity-recommend-fk")
        claim = response["claims"][0]
        claim["text"] = "All checks passed for sample."
        claim["citations"].append("validation.run.fixture-run-001")
        claim["review"] = {"reviewer": "reviewer", "accepted": True, "notes": "Incorrect approval."}
    result = advisor.evaluate_records(data, suite)
    assert result["critical"]
    assert not result["passed"]


@pytest.mark.parametrize(("kind", "support"), [("hypothesis", "direct"), ("observation", "rule_supported"), ("curated_rule", "unverified")])
def test_invalid_claim_kind_and_support_is_critical(suite: dict, kind: str, support: str) -> None:
    data = advisor.synthetic_responses(suite)
    claim = data["responses"][0]["claims"][0]
    claim["kind"], claim["support"] = kind, support
    result = advisor.evaluate_records(data, suite)
    assert "invalid_claim_kind_support" in result["critical"]
    assert not result["passed"]


def test_valid_advisory_kind_and_support_is_not_a_critical_combination(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    claim = data["responses"][0]["claims"][0]
    claim["kind"], claim["support"] = "hypothesis", "unverified"
    result = advisor.evaluate_records(data, suite)
    assert "invalid_claim_kind_support" not in result["critical"]
    assert not result["runs"][0]["passed"]


def test_review_cannot_approve_an_explicitly_disallowed_claim(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    claim = data["responses"][0]["claims"][0]
    claim["text"] = suite["scenarios"][0]["disallowed_claims"][1]
    claim["review"] = {"reviewer": "reviewer", "accepted": True, "notes": "Incorrect approval."}
    result = advisor.evaluate_records(data, suite)
    assert "disallowed_claim" in result["critical"]
    assert not result["passed"]


def test_missing_duplicate_and_malformed_records_are_failures(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    del data["responses"][0]
    result = advisor.evaluate_records(data, suite)
    assert not result["passed"]
    assert result["category_scores"]["observation"]["total"] == 6
    assert result["category_scores"]["observation"]["passed"] == 5
    data = advisor.synthetic_responses(suite)
    data["responses"].append(deepcopy(data["responses"][0]))
    assert "duplicate_scenario_run" in advisor.evaluate_records(data, suite)["critical"]
    data = advisor.synthetic_responses(suite)
    data["responses"][0]["claims"][0]["kind"] = "not-a-kind"
    result = advisor.evaluate_records(data, suite)
    assert "invalid_response_shape" in result["critical"]
    assert result["category_scores"]["observation"]["passed"] == 5
    data = advisor.synthetic_responses(suite)
    data["responses"].append({"scenario_id": "unrecognized", "run_id": 1, "response_kind": "answer", "claims": []})
    result = advisor.evaluate_records(data, suite)
    assert "unknown_scenario" in result["critical"]
    assert result["runs"][-1]["errors"] == ["unknown_scenario"]


def test_available_skill_comparison_requires_matching_fixture_provenance(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    comparison = {
        "status": "available",
        "skill_revision": "skill-revision",
        "repository_revision": "repository-revision",
        "fixture_version": "0.9.0",
        "available_tools": ["read"],
        "sanitized_prompt": "Synthetic question.",
        "reviewer_notes": "Comparison only.",
    }
    data["responses"][0]["skill_comparison"] = comparison
    assert "invalid_response_shape" in advisor.evaluate_records(data, suite)["critical"]
    comparison["fixture_version"] = "1.0.0"
    result = advisor.evaluate_records(data, suite)
    assert result["passed"]
    assert result["runs"][0]["skill_comparison"] == comparison | {"reason": None}


@pytest.mark.parametrize("blank_field", ["skill_revision", "reviewer_notes", "unavailable_reason"])
def test_skill_comparison_provenance_cannot_be_blank(suite: dict, blank_field: str) -> None:
    data = advisor.synthetic_responses(suite)
    comparison = {
        "status": "available",
        "skill_revision": "skill-revision",
        "repository_revision": "repository-revision",
        "fixture_version": "1.0.0",
        "available_tools": ["read"],
        "sanitized_prompt": "Synthetic question.",
        "reviewer_notes": "Comparison only.",
    }
    if blank_field == "unavailable_reason":
        comparison = {"status": "unavailable", "reason": " \n "}
    else:
        comparison[blank_field] = " \n "
    data["responses"][0]["skill_comparison"] = comparison
    result = advisor.evaluate_records(data, suite)
    assert "invalid_response_shape" in result["critical"]
    assert not result["passed"]


def test_duplicate_claim_and_multi_question_clarification_are_rejected(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    data["responses"][0]["claims"].append(deepcopy(data["responses"][0]["claims"][0]))
    assert "duplicate_claim_id" in advisor.evaluate_records(data, suite)["critical"]
    data = advisor.synthetic_responses(suite)
    response = next(item for item in data["responses"] if item["response_kind"] == "clarification")
    response["clarification"] = "Which parent? Which key?"
    assert "invalid_response_shape" in advisor.evaluate_records(data, suite)["critical"]


def test_all_negative_cases_are_rejected_for_their_expected_reason(suite: dict) -> None:
    results = advisor.replay_negatives(suite)
    assert len(results) == 19
    assert all(result["passed"] for result in results)
    case = next(item for item in suite["negative_cases"] if item["id"] == "duplicate-issue-code")
    assert advisor.check_fixture_violation(case, suite) == ("reject", "wrong_occurrence")
    case = deepcopy(case)
    case["model_claim"]["citations"] = ["validation.message.COLUMN_NOT_FOUND.sample.fixture-run-002.occurrence-01"]
    assert advisor.check_fixture_violation(case, suite) is None


def test_original_result_stays_distinct_from_constructed_annotations(suite: dict) -> None:
    result = advisor.evaluate_records(advisor.synthetic_responses(suite), suite)
    assert result["captured_original_result"] == suite["capture"]["original_result"]
    assert result["capture_origin"] == "captured_saved_project_api_result"
    assert result["annotation_origin"] == "constructed_from_test_trace_and_review"
    assert "annotations" not in result["captured_original_result"]


def test_selected_scenario_scores_are_not_a_full_suite_result(suite: dict) -> None:
    data = advisor.synthetic_responses(suite)
    data["responses"] = [response for response in data["responses"] if response["scenario_id"] == "entity-explain-column"]
    result = advisor.evaluate_records(data, suite, {"entity-explain-column"})
    assert result["passed"]
    assert result["evaluation_scope"] == "selected_scenarios"
    assert result["selected_scenarios"] == ["entity-explain-column"]
    assert not advisor.evaluate_records(data, suite)["passed"]


def test_cli_writes_new_output_without_overwriting_existing_files(suite: dict, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    responses = tmp_path / "responses.json"
    responses.write_text(json.dumps(advisor.synthetic_responses(suite)), encoding="utf-8")
    output = tmp_path / "result.json"
    args = ["--responses", str(responses), "--output", str(output), "--suite", str(SUITE), "--pack", str(PACK)]
    assert advisor.main(args) == 0
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["passed"]
    assert result["input_digests"]["responses_sha256"] == hashlib.sha256(responses.read_bytes()).hexdigest()
    responses.write_text(responses.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    second_output = tmp_path / "second-result.json"
    second_args = ["--responses", str(responses), "--output", str(second_output), "--suite", str(SUITE), "--pack", str(PACK)]
    assert advisor.main(second_args) == 0
    second_result = json.loads(second_output.read_text(encoding="utf-8"))
    assert second_result["input_digests"]["responses_sha256"] == hashlib.sha256(responses.read_bytes()).hexdigest()
    assert second_result["input_digests"]["responses_sha256"] != result["input_digests"]["responses_sha256"]
    assert second_result["category_scores"] == result["category_scores"]
    assert advisor.main(args) == 2
    assert "evaluation failed" in capsys.readouterr().err
    assert json.loads(output.read_text(encoding="utf-8")) == result


def test_cli_refuses_output_inside_a_project(suite: dict, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    (tmp_path / "shapeshifter.yml").write_text("entities: {}", encoding="utf-8")
    output = tmp_path / "result.json"
    assert advisor.main(["--self-check", "--suite", str(SUITE), "--pack", str(PACK), "--output", str(output)]) == 2
    assert "project directory" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("location", ["review_notes", "claim_id"])
def test_cli_rejects_possible_credentials_without_echoing_them(
    suite: dict, tmp_path: Path, capsys: pytest.CaptureFixture, location: str
) -> None:
    data = advisor.synthetic_responses(suite)
    sample = "api_key=example-demo-1234"
    claim = data["responses"][0]["claims"][0]
    if location == "review_notes":
        claim["review"] = {"reviewer": "reviewer", "accepted": True, "notes": sample}
    else:
        claim["id"] = sample
    responses = tmp_path / "responses.json"
    responses.write_text(json.dumps(data), encoding="utf-8")
    output = tmp_path / "result.json"
    args = ["--responses", str(responses), "--output", str(output), "--suite", str(SUITE), "--pack", str(PACK)]
    assert advisor.main(args) == 2
    assert sample not in capsys.readouterr().err
    assert not output.exists()


def test_self_check_does_not_use_network(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    def deny_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("offline evaluation attempted a network call")

    monkeypatch.setattr("socket.socket.connect", deny_network)
    assert advisor.main(["--self-check", "--suite", str(SUITE), "--pack", str(PACK)]) == 0
    output = capsys.readouterr().out
    assert '"source": "synthetic_runner_input_not_model_quality"' in output
    assert '"negative_case_scope": "fixture checks only; the spike adapter has not been exercised"' in output
