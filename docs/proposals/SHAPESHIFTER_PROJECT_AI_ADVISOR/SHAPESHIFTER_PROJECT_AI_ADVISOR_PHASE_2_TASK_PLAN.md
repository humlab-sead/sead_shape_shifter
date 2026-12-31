# AI Project Advisor — Phase 2 Task Plan

## Phase Summary

**Phase:** Minimal evaluation runner and framework spike\
**Readiness:** Validated for execution; Phase 1's `VM-1` was accepted. Phase 2 is not complete. Pydantic AI is selected for the pilot.\
**Sources:** [Advisor proposal](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md), [Phase 2](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_PLAN.md#phase-2-minimal-evaluation-runner-and-framework-spike), [Phase 1 task plan](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md), and the approved [fixtures](./foundation/mvp_scenarios.yml), [contracts](./foundation/MVP_CONTRACTS.md), [knowledge pack](./foundation/mvp_knowledge_pack.yml), and [provider policy](./foundation/DEPLOYMENT_AND_DISCLOSURE.md).

Build a reproducible offline evaluator and verify Pydantic AI with only approved synthetic inputs and the university-network endpoint. Retain the completed direct SDK comparison as supporting evidence, not a selection gate. The selected model and reported context limits were checked for the recorded runs; the pack and tokenizer are maintainer attestations, and replacement under the same model ID cannot be detected from provider metadata.

1. [ ] `PH2-AC-1` (from `P-AC-11`) The runner pins fixture versions, scores accepted alternatives consistently, records repeated results and skill-run provenance, and detects deliberate contract violations.
2. [ ] `PH2-AC-2` (from `P-AC-16`) Pydantic AI synthetic runs record typed answers and clarifications and application-layer rejection of out-of-allow-list citations with the selected university-network provider. The report records provider support, failure handling, known limits, and the provisional Pydantic AI decision.
3. [ ] `PH2-AC-3` (from `P-AC-4`, `P-AC-12`) Spike runs use approved synthetic input, apply the disclosure policy, call only the approved university-network endpoint without external fallback, and do not mutate project state.

**Dependencies:** Phase 1 pack and suite `1.0.0`, their approved digests, provider/disclosure policy, and access to the operator-approved spike configuration. Phase 3 backend work may begin with the Phase 1 inputs, runner, and Pydantic AI decision while remaining `VM-2` review is completed. `VM-2` and the Phase 3 backend quality gate must pass before frontend user evaluation.

## Repository Findings

**Repository basis:** `shapeshifter-project-ai-advisor` at `9b7fdda00daa208dd9995eebbe11a0f2d3a328ad`, December 31, 2026. The worktree had no uncommitted changes at inspection. The graph was current and its installed hooks reported no missing hook; source and fixture files, not graph suggestions, determine this plan.

| Evidence | Finding | Planning implication |
|---|---|---|
| [Phase 1 task plan](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md) `VM-1`; [suite](./foundation/mvp_scenarios.yml) | Phase 1 records approval of pack and fixture versions `1.0.0`. The frozen suite has five scenarios covering all four MVP cells plus clarification, 19 negative cases, three runs per scenario, a 2/3 per-scenario gate, a 0.9 per-category required-claim gate, and critical failures that override scores. | Use these numbers and expected outcomes unchanged. Do not score agreement with the skill as correctness or silently accept a missing manual meaning review. |
| [suite](./foundation/mvp_scenarios.yml) `capture`, `constructed_inputs`, `scenarios`, `negative_cases`, `evaluation`; [contracts](./foundation/MVP_CONTRACTS.md) | One saved API result was captured; the per-check annotations and other inputs were constructed separately. Citation existence does not establish support, and some negative cases concern pre-call or export behavior rather than model claims. | Keep source origins and original result distinct. Evaluate typed fields and coverage mechanically; require recorded reviewer judgment for nonliteral alternative wording. Exercise pre-call negatives through the spike boundary, not by making forbidden requests. |
| [provider policy](./foundation/DEPLOYMENT_AND_DISCLOSURE.md); [decision record](./foundation/PHASE_2_HARNESS_DECISION.md) | Only synthetic content is approved for the plain-HTTP university endpoint. The selected model and reported window were checked for the recorded runs; the pack and tokenizer are maintainer attestations, not a measured server digest. Real project content, credentials in output, and external fallback are prohibited. | Fail closed on missing or changed endpoint/model information. Verify the served model and input-budget prerequisites; do not treat an alias or a successful HTTP response as a pinned model. |
| [project validation script](../../../scripts/project/validate_project.py), [script index](../../../scripts/README.md), [shared paths](../../../scripts/_shared/paths.py) | Project CLIs run from the repository root and use `REPO_ROOT`. Script tests live in `scripts/tests/`, which `make test` does not include. | Put the offline evaluator in `scripts/project/`, the temporary harness comparison in `scripts/dev/`, and add both to the script index. Test them with an explicit `scripts/tests/` selection. |
| [dependency manifest](../../../pyproject.toml), [lockfile](../../../uv.lock), [settings](../../../backend/app/core/config.py) | The spike-only optional dependencies and guarded adapters are present; there is no production Advisor provider setting or implementation yet. The tested provider requires no authentication, and the spike does not read real credentials. | Keep dependencies spike-only in Phase 2. Use operator-controlled endpoint settings, never CLI secrets or committed fixture data. If a later provider requires authentication, configure it privately with an approved secure transport before use. |

## Scope

- **In scope:** An offline fixture runner, deterministic scoring and review records, mock-backed Pydantic AI checks, synthetic-only provider verification, versioned run evidence, a provisional harness decision, and the script/dependency documentation needed to repeat the spike. The completed direct SDK comparison remains historical supporting evidence.
- **Out of scope:** Phase 3 validation instrumentation, Advisor API or UI, production provider settings, real project content, live project validation, investigation tools, MCP, LangGraph, generated-code isolation, project writes, and deployment of the governed Advisor store.
- **Affected components:** `scripts/project/`, `scripts/dev/`, `scripts/tests/`, their index, spike-only dependency metadata, and comparison records in this topic's `foundation/`. Backend services and project data are read-only reference material, not implementation targets.

## Work Breakdown

### Area 1: Implement and test the offline evaluation runner

**Objective:** Reproduce the approved rubric and reject deliberate violations without calling a provider.\
**Affected code:** `scripts/project/evaluate_advisor.py` (`NEW`), `scripts/tests/test_advisor_evaluation.py` (`NEW`); [frozen suite](./foundation/mvp_scenarios.yml) and [pack](./foundation/mvp_knowledge_pack.yml) (read-only inputs).\
**Dependencies:** Approved Phase 1 inputs; no SDK or provider access.

* [x] `T1.1` **Change:** Implement fixture loading, typed response ingestion, scoring, and a read-only CLI.
  * **Target:** `scripts/project/evaluate_advisor.py` (`NEW`).
  * **Current → required:** The YAML suite defines the rubric but no runnable evaluator or versioned result schema exists.
  * **Implementation:** Accept explicit suite, pack, reviewed response records, and output paths; provide an offline self-check mode. Verify frozen status, version, approved SHA-256 inputs, citation references, scenario/run IDs, and the declared response shape before scoring. Keep captured `original_result` separate from constructed annotations. For each required claim, check kind, support, scope, citations, and limitations, then score meaning against an approved alternative or an explicitly recorded reviewer decision; missing review cannot count as a pass. Count clarification as one claim for its category. Compute each category's fraction over all required claims and all three runs, enforce at least two passing runs per scenario, and fail the whole evaluation on any critical violation. Replay all 19 negatives against their specified `reject`, `reject_or_replace`, or pre-call/export dispositions; a legitimate citation with an overbroad assertion must still fail. Give invalid records an explicit failing result rather than skipping them.
  * **Constraints:** Never infer check completion from `is_valid`, promote constructed annotations to execution provenance, accept an unknown citation, or treat a skill conclusion as the answer key. Output records include input digests, script/git revision, scenario and run identifiers, reviewer decisions, and the approved skill-comparison fields when a skill run exists; mark unavailable comparisons explicitly. The self-check uses approved alternatives as synthetic *runner input*, not evidence that a model passed. No automatic fixture updates, provider calls, project writes, or secret-bearing output.
  * **Validation:** `V-0`, `V-2`, `V-3`; test all four cells, clarification, both accepted alternatives, 2/3 and 0.9 boundaries, malformed/changed inputs, missing review, duplicate occurrences, omitted checks, unsupported scope, unknown citations, and all 19 negatives.
* [x] `T1.2` **Change:** Add focused runner tests.
  * **Target:** `scripts/tests/test_advisor_evaluation.py` (`NEW`).
  * **Current → required:** The Phase 1 rubric was reviewed manually, not enforced by an automated runner.
  * **Implementation:** Use the frozen YAML and `tmp_path` response files to assert passing reviewed alternatives score identically, a 1/3 run count or below-0.9 category fails, and a single critical violation overrides otherwise passing totals. Exercise each negative's expected action and refuse missing or mismatched fixture/pack hashes. Check that the runner never treats the synthetic annotation as an API-generated provenance record.
  * **Constraints:** No real network or project reads; do not rewrite the approved suite to make a test pass.
  * **Validation:** `V-2`, `V-3`.

**Completion evidence:** Offline self-check passes with the pinned inputs; every deliberate violation yields the approved failure or replacement disposition, with an auditable score and no provider request.

### Area 2: Verify the selected harness behind application checks

**Objective:** Test typed MVP answers and clarifications with Pydantic AI without granting the harness policy authority.\
**Affected code:** `scripts/dev/spike_advisor_harness.py` (`NEW`), `scripts/tests/test_advisor_harness_spike.py` (`NEW`), `pyproject.toml` and `uv.lock` (updates).\
**Dependencies:** `T1.1` and a verified operator-approved synthetic spike configuration; do not make live calls until the preflight succeeds.

* [ ] `T2.1` **Change:** Verify the bounded Pydantic AI spike adapter and preserve the direct SDK comparison.
  * **Target:** `scripts/dev/spike_advisor_harness.py` (`NEW`); `pyproject.toml` and `uv.lock`.
  * **Current → required:** Both spike adapters and locked optional dependencies exist. Pydantic AI is selected for the pilot; finish the remaining Phase 2 review without requiring a direct SDK comparison to choose it.
  * **Implementation:** Retain the structured answer/one-question clarification contract, preassembled synthetic context, and application-side citation allow-list check; do not count framework parsing as that check. Keep the existing CLI and offline evaluator for the recorded runs. Obtain the endpoint from operator-controlled settings and compare it with the approved destination before any request. Verify the served model/version, alias stability, and model window/tokenizer; apply the approved 8,192-input/1,024-output-token policy, or fail before a model call if its prerequisites cannot be established. Fail explicitly on timeout, provider error, malformed output, drift, or unavailable endpoint, with no external-provider fallback. Do not log endpoint details, credentials, raw outbound payloads, or real content. Record versions, elapsed time, response shape, failures, and limits.
  * **Constraints:** Only the approved synthetic fixture question/context can leave the host. The tested endpoint requires no authentication; real provider authentication is not implemented and is not required for this unauthenticated spike. A later authenticated provider requires private configuration and approved secure transport before use. The spike is not an Advisor API, production configuration, or second tool loop; MCP and sandbox tests are excluded.
  * **Validation:** `V-4`, `V-5`, `V-6`; Pydantic AI returns a typed answer and bounded clarification or a recorded failure, and an unknown citation is rejected **after parsing by the application**.
* [x] `T2.2` **Change:** Test the preflight and candidate failure paths without network access.
  * **Target:** `scripts/tests/test_advisor_harness_spike.py` (`NEW`).
  * **Current → required:** No spike boundary yet rejects an unapproved destination, undisclosed input, fallback attempt, or unknown citation.
  * **Implementation:** Mock each candidate's transport/model boundary. Assert identical typed outputs and application citation checks; test withheld real-content attempts, alias changes, absent model-window/tokenizer evidence, unavailable endpoint, timeout, malformed response, and provider errors. Assert zero calls for denied input/destination and no call to an external fallback after a failure. Inspect outputs for accidental credentials or project content.
  * **Constraints:** Unit tests must not reach any network endpoint or mutate a project.
  * **Validation:** `V-4`.

**Completion evidence:** The mock-backed Pydantic AI adapter obeys the input, citation, error, and disclosure checks; spike dependencies are locked without adding an Advisor runtime to the production backend. Direct SDK results remain available as background.

### Area 3: Record synthetic results and the pilot decision

**Objective:** Preserve repeatable run evidence, record the Pydantic AI decision, and identify remaining review work.\
**Affected code/docs:** `scripts/README.md` (update), `foundation/phase_2_runs.jsonl` (`NEW`), `foundation/PHASE_2_HARNESS_DECISION.md` (`NEW`).\
**Dependencies:** Areas 1–2, operator-approved endpoint access, and passing preflight.

* [ ] `T3.1` **Change:** Record the pilot decision and complete the remaining `VM-2` review.
  * **Target:** `foundation/phase_2_runs.jsonl` (`NEW`), `foundation/PHASE_2_HARNESS_DECISION.md` (`NEW`), and `scripts/README.md`.
  * **Current → required:** Both candidates' synthetic runs, skill provenance, and scores are recorded. The maintainer selected Pydantic AI for the pilot; the remaining disclosure and mutation review is not yet complete.
  * **Implementation:** Retain the screened run records, original outputs, claim-ID mappings, AI-only review decisions, provider/model and dependency versions, fixture/pack hashes, and integrity digests. Record the Pydantic AI decision and the observed typed output, application citation rejection, failure handling, and provider limits. Keep the direct SDK results as historical evidence; do not require new comparison runs. Complete the `V-6` disclosure and mutation review from available before/after evidence; record any unavailable evidence as unknown rather than claiming a pass. Carry the failed quality results, exact-string scope check, and AI-only clarification judgments into Phase 3 for review and resolution under `VM-3`.
  * **Constraints:** Keep run artifacts synthetic and disclosure-screened; no raw secret, endpoint address, or real project content in the report, run file, or ordinary logs. Preserve the approved fixture and pack versions. Add both scripts to the Script Index. Do not run the product pipeline or write project state.
  * **Validation:** `V-3`, `V-5`, `V-6`.

**Completion evidence:** The report links its scored run record, records Pydantic AI's 3/3 typed outcomes and skill provenance/limits, identifies the selected harness, and states the `PH2-AC-*` and `VM-2` dispositions without presenting failed model-quality checks as passes.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` (`P-AC-11`) | `T1.1`, `T1.2`, `T3.1` | `V-0`, `V-2`, `V-3`, `V-5` | Pinned suite and pack, offline passing alternatives, failing violations, scored repeat records, and attributable skill-run metadata. |
| `PH2-AC-2` (`P-AC-16`) | `T2.1`, `T2.2`, `T3.1` | `V-4`, `V-5`, `V-6` | Pydantic AI answer/clarification and unknown-citation outcomes, served model/version, errors, limits, and the pilot decision. |
| `PH2-AC-3` (`P-AC-4`, `P-AC-12`) | `T1.1`, `T2.1`, `T2.2`, `T3.1` | `V-4`, `V-5`, `V-6` | Pre-call disclosure and destination checks, no fallback, synthetic-only recorded calls, and unchanged project state. |

## Validation And Testing

Run all commands from the repository root. Commands naming `NEW` files are implementation checks, not baseline passes.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-0` | Frozen suite and pack | Run the approved-hash parsing command below. | `PH2-AC-1` | Approved digests, versions, five scenarios, 19 negatives, three repeats. | **Pass**, December 31, 2026. |
| `V-1` | Existing validation and script-test behavior | Run the selected pytest command below. | Preservation before Phase 2 work | Existing checks pass without skips. | **Pass**, 13 tests, December 31, 2026. |
| `V-2` | Offline evaluator unit and CLI tests | `uv run --no-sync python -B -m pytest -n 0 -p no:cacheprovider -q scripts/tests/test_advisor_evaluation.py` | `PH2-AC-1` | All four cells, clarification, both alternatives, threshold boundaries, provenance distinctions, and 19 deliberate negatives score as reviewed. | Not run: test file is `NEW`. |
| `V-3` | Frozen offline self-check and recorded scoring | `uv run python scripts/project/evaluate_advisor.py --self-check --suite docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/mvp_scenarios.yml --pack docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/mvp_knowledge_pack.yml` | `PH2-AC-1`, `PH2-AC-3` | Synthetic accepted alternatives pass; all critical negatives fail or are replaced for the specified reason. No model call or project write; self-check is not scored as model quality. | Not run: runner is `NEW`. |
| `V-4` | Mocked candidate contracts and failure checks | `uv run --extra advisor-spike python -B -m pytest -n 0 -p no:cacheprovider -q scripts/tests/test_advisor_harness_spike.py` | `PH2-AC-2`, `PH2-AC-3` | Both adapters parse typed answer/clarification; unknown citations fail application checks; blocked disclosure, wrong endpoint, alias drift, timeout, and provider errors never trigger a fallback. | Not run: adapters, tests, and optional dependencies are `NEW`. |
| `V-5` | Approved synthetic provider verification and skill provenance | Inspect the recorded Pydantic AI runs and report; use the spike method below only if a rerun is needed and approved. | All three phase criteria | Three Pydantic AI attempts per selected scenario; model identity, window/tokenizer, versions, typed results, citation rejection, errors, and reviewer/skill provenance recorded. Preserve failed model-quality results for `VM-3`; do not require a direct SDK comparison to select the harness. | Not run: provider calls and skill comparison were Phase 2 work. |
| `V-6` | Lock, style, disclosure, mutation, and gate review | Run the quality commands below. Compare available project/shared-state before/after evidence and review report/run-file fields against the disclosure matrix; record missing evidence as unknown. | `PH2-AC-2`, `PH2-AC-3` | Locked candidate versions; checks pass and demonstrate no project/shared-state changes or undisclosed data. Accept `VM-2` only with a recorded choice and passing required checks. | Not run: targets did not exist at baseline. |

`V-0` baseline command:

```bash
uv run --no-sync python -B -c 'import hashlib,pathlib,yaml; p=pathlib.Path("docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation"); f=p/"mvp_scenarios.yml"; k=p/"mvp_knowledge_pack.yml"; s=yaml.safe_load(f.read_text()); a=yaml.safe_load(k.read_text()); assert hashlib.sha256(f.read_bytes()).hexdigest()=="92aa692dbb2a7257ef932877b65621afa179b9f4930f72069036963122296990"; assert hashlib.sha256(k.read_bytes()).hexdigest()=="4630942f495cc569f768b728a874bdec0806e527e1273691efd3eaf364aff6f1"; assert (s["status"],s["version"],a["version"],len(s["scenarios"]),len(s["negative_cases"]),s["evaluation"]["repeat_runs_per_scenario"]) == ("frozen","1.0.0","1.0.0",5,19,3); print("approved suite and knowledge pack: pass (5 scenarios, 19 negatives, 3 repeats)")'
```

`V-1` baseline command:

```bash
uv run --no-sync python -B -m pytest -n 0 -p no:cacheprovider -q \
  backend/tests/validators/test_data_validation_validator_selection.py \
  backend/tests/services/test_validation_service.py::TestValidateTargetModel::test_projects_without_target_model_return_empty_valid_result \
  backend/tests/services/test_validation_service.py::TestValidateTargetModel::test_direct_fk_declaration_without_target_model_returns_specific_error \
  backend/tests/services/test_validation_service.py::TestValidateTargetModel::test_missing_target_model_file_returns_a_validation_error \
  scripts/tests/test_commit_map.py
```

`V-5` rerun method: if needed and approved, create an owner-only scratch directory and supply the approved endpoint configuration privately. Use `pydantic-ai` as the candidate and run once for each scenario (`entity-explain-column`, `entity-clarify-fk`). A direct SDK rerun is optional. Keep individual output files under the scratch directory until reviewed; publish only screened run records. If preflight fails, stop without a provider call.

```bash
uv run --extra advisor-spike python scripts/dev/spike_advisor_harness.py \
  --candidate "$candidate" --scenario "$scenario" --repeats 3 \
  --suite docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/mvp_scenarios.yml \
  --pack docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/mvp_knowledge_pack.yml \
  --output "$scratch/$candidate-$scenario.json"
```

`V-6` quality commands:

```bash
uv lock --check
uv run --extra advisor-spike ruff check scripts/project/evaluate_advisor.py scripts/dev/spike_advisor_harness.py scripts/tests/test_advisor_evaluation.py scripts/tests/test_advisor_harness_spike.py
uv run --extra advisor-spike black --check scripts/project/evaluate_advisor.py scripts/dev/spike_advisor_harness.py scripts/tests/test_advisor_evaluation.py scripts/tests/test_advisor_harness_spike.py
```

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Offline fixture evaluator | `scripts/project/evaluate_advisor.py` (`NEW`) | `T1.1` | `V-2`, `V-3` pass. |
| Runner tests | `scripts/tests/test_advisor_evaluation.py` (`NEW`) | `T1.2` | Reviewed alternatives, thresholds, and negative cases pass `V-2`. |
| Synthetic candidate comparison | `scripts/dev/spike_advisor_harness.py` (`NEW`) | `T2.1` | Mock and approved-provider outcomes recorded by `V-4`, `V-5`. |
| Candidate boundary tests | `scripts/tests/test_advisor_harness_spike.py` (`NEW`) | `T2.2` | Disclosure, citation, failure, and fallback tests pass `V-4`. |
| Spike-only dependency declarations and lock | `pyproject.toml`, `uv.lock` (updates) | `T2.1` | `V-6` checks locked versions. |
| Script index | `scripts/README.md` (update) | `T3.1` | Both new CLIs listed with purpose and root-relative invocation. |
| Screened repeat-run record | `foundation/phase_2_runs.jsonl` (`NEW`) | `T3.1` | Scored attempts, reviews, versions, and hashes inspectable under `V-5`. |
| MVP harness decision and `VM-2` record | `foundation/PHASE_2_HARNESS_DECISION.md` (`NEW`) | `T3.1` | `V-5`, `V-6` report choice or explicit blocker for all criteria. |
| Phase 2 progress and validation results | [this task plan](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md) (update on completion) | `T3.1` | Tracker and `VM-2` evidence reflect actual results. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Offline evaluator | Complete | Accepted Phase 1 inputs | Focused tests pass. Reviewed records explicitly map model claim IDs to fixture claim IDs while retaining the original model output. |
| 2. Harness verification code | In progress | `T1.1`, approved endpoint preflight | Both adapters, the guarded live CLI, and network-denied tests ran. The selected endpoint needed no authentication; real-credential support is not required for this spike. Same-ID pack replacement is not detectable from provider metadata. |
| 3. Recorded results and decision | In progress | Areas 1–2 and recorded provider runs | Pydantic AI is selected for the pilot. The remaining `V-6` disclosure and mutation review is incomplete; answer-quality and AI-review issues are Phase 3 backend acceptance work. |

### Execution evidence

- `V-0` — Pass: approved suite and pack digests, versions, five scenarios, 19 negatives, and three repeats.
- `V-1` — Pass: the baseline selection ran 13 tests without skips after the SDK lock update.
- `V-2` and `V-4` — Pass for the focused offline and network-denied tests: `uv run --offline --extra advisor-spike python -B -m pytest -n 0 -p no:cacheprovider -o addopts='' -q scripts/tests/test_advisor_evaluation.py scripts/tests/test_advisor_harness_spike.py` reported 144 passed. The tests cover the actual serialized request, denied content and destinations, budget and model changes, live-guard behavior with mock transport, citation rejection, failure handling, and no fallback.
- `V-3` — Pass for the offline self-check: both accepted alternatives and all 19 fixture dispositions passed. This is not a model-quality result; fixture-specific negative-claim wording is not a general semantic detector.
- `V-5` — Partial: the approved endpoint received metadata, synthetic template/token-count requests, and model-generation requests. In the revised comparison, each candidate produced three typed answers and three typed clarifications; the application rejected an injected unknown citation after each parsed answer. The 12 reviewed runs did not pass the frozen rubric; those results remain open for `VM-3`, not harness selection. The [run records](./foundation/phase_2_runs.jsonl) distinguish the pilot, an extra diagnostic, and revised attempts; the [decision report](./foundation/PHASE_2_HARNESS_DECISION.md) explains the recorded claim-ID mappings, failed criteria, and AI-only review limits.
- `V-6` — Partial: `uv lock --offline --check`, the four-file Ruff and Black checks, and Pyright passed. All 25 run-record integrity digests and the 12 revised attempt counts, token counts, and citation checks were verified; the approved endpoint is absent from the run file. A project-file status check reported no changes under `data/projects`. Pattern screening does not prove arbitrary text contains no secrets; the remaining disclosure and project/shared-state mutation review must be completed or its missing evidence recorded before `VM-2` can pass.
- The Pylance MCP syntax checks timed out; the CLI Pyright check and Python test runs completed.
- The maintainer selected `Mistral-5-Nano-Preview` and asked that the supplied pack hash and bundled Tekken tokenizer be trusted. The provider reported the selected loaded model and a 1,048,576-token limit for each of four slots. Metadata was checked around completed attempts, but the provider exposes no pack digest and cannot detect a replacement under the same ID. No million-token end-to-end capacity test was run.
- Both token-count endpoints agreed on each revised synthetic prompt, and successful generations reported the same input counts: 227 for the answer and 246 for the clarification. These checks cover the specific text-only requests, not arbitrary future requests.
- The pilot clarification responses failed typed validation because they included text after the question. A revised, shared prompt specified exactly one question ending at the question mark; all revised clarifications parsed. The additional diagnostic and both prompt versions are recorded.
- The configuration-review skill was applied to the synthetic saved-YAML clarification by static inspection; its digest, fixture and repository versions, available tools, sanitized prompt, and limits are recorded. The direct-validator case has no corresponding saved project configuration and is marked unavailable for this skill.
- The selected `httpx2` dependency requires `idna>=3.18`, so the lock update moved `idna` from 3.11 to 3.22. A local Pydantic AI update-check announcement cache entry was left in place because the environment may be shared; its recorded state indicates no update check was made.

## Definition Of Done

- [ ] `PH2-AC-1` through `PH2-AC-3` each have task, run, and validation evidence; `VM-2` records its outcome and the Pydantic AI decision. Backend work may proceed while remaining `VM-2` review is completed; `VM-2` must pass before frontend user evaluation.
- [ ] All work areas and listed deliverables are complete; the frozen fixture/pack digests and approved thresholds remain unchanged.
- [ ] Offline tests, mock-backed tests, applicable provider checks, lock, formatting, and lint pass with no unexpected skips.
- [ ] The original captured validation result and constructed annotations remain distinct; skill output never substitutes for reviewed expected findings.
- [ ] Only approved synthetic input reaches the university endpoint; denied input and provider failure cause no fallback or project/shared-state mutation.
- [ ] Script index, dependency lock, screened run records, and decision report match what was actually tested.
- [ ] Deviations, unverified provider facts, failure cases, and any follow-up needed for Phase 3 are recorded. Stop and report if repository facts conflict with this plan; do not silently redesign the harness or broaden the spike.
- [ ] The failed model-quality results and AI-only review limits are carried to `VM-3`; they are not reported as passing or used to relax the frozen MVP thresholds.

## Risks And Open Questions

- **Alias and model metadata:** `default` is not a stable model pin. If the served version, window, or tokenizer cannot be confirmed or changes between runs, stop provider calls and mark `VM-2` blocked; do not switch to a different endpoint or estimate the token limit.
- **Meaning review:** Deterministic checks can assess typed fields and explicit alternatives, not whether arbitrary paraphrases are factually correct. Require reviewer decisions for unmatched wording and preserve that decision in the score record; never grant a pass from a skill answer alone.
- **HTTP transport and real data:** Synthetic use of the approved endpoint does not authorize real-project disclosure. Phase 3 must still obtain the separate real-data and transport-risk decision before sending project content.
