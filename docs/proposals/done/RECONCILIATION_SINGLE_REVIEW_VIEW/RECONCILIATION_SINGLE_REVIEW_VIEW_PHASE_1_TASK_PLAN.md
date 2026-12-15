# Reconciliation Single Review View — Phase 1 Task Plan: Batch Save For Every Review Decision

## Phase Summary

**Goal:** The batch save accepts Reject and checks only the source rows of the keys it saves.

**Readiness:** Validated. The phase depends on nothing, the proposal has no open questions, and every target below was checked in the repository.

**Sources:** [Proposal](RECONCILIATION_SINGLE_REVIEW_VIEW.md) (`P-AC-6`, `P-AC-7`) and [Phase 1](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md#phase-1-batch-save-for-every-review-decision).

**Constraints:** Keep the batch's other checks: displayed values, accepted references, curated values and their confirmation, protected links, and the all-or-nothing write under the project lock. The review workspace must keep working unchanged. No UI uses `rejected` drafts in this phase.

1. [x] `PH1-AC-1` (`P-AC-6`): A batch with `rejected` drafts saves them with the same result as the single-write reject; a batch with any invalid draft saves nothing and names the key.
2. [x] `PH1-AC-2` (`P-AC-7`): A batch whose submitted keys are valid saves when other source rows have missing or duplicate keys or source errors. A submitted key that is missing, repeated or has a source error rejects the batch and is named. A source that cannot be resolved rejects the batch.

## Repository Findings

**Repository basis:** `dev` at `65863d0e`, inspected 2026-12-05. Uncommitted changes in the worktree are proposal documents only and were not considered. Graphify results were checked against source.

| Evidence | Finding | Planning implication |
|---|---|---|
| `backend/app/models/reconciliation.py::DecisionDraft.status` | `Literal["accepted", "local-only"]`. No model validator; the service reports malformed fields as row issues. | Add `"rejected"`. Keep field checks in the service so issues stay per key. |
| `backend/app/models/reconciliation.py::{SavedDecision.status,DecisionBatchCounts}` | `SavedDecision.status` allows the same two values. `DecisionBatchCounts` has `saved`, `accepted`, `local_only` and `specification`; `SpecificationDecisionCounts` already has `rejected`. | Add `"rejected"` to `SavedDecision.status` and a `rejected` count to `DecisionBatchCounts`. |
| `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch` (steps 1–2) | After resolving fresh source rows, it raises `ValidationError` with code `source_resolution_failed` when `index_rows` key errors or `source_data.errors` are non-empty, for any row. | Remove the batch-wide raise. Check key and source errors only for submitted keys. Keep the raise when `get_resolved_source_data` itself fails. |
| `backend/app/services/reconciliation/service.py::ReconciliationService.index_rows` | Rows with a missing key component get an error without a key. Every row of a repeated key is removed from the index and gets an error with `local_key_value` set to the key. | A submitted repeated key is absent from `key_to_index` and would be reported as `row_not_found`. Build the set of repeated keys from the key errors so the issue says why. Rows without a key cannot be submitted. |
| `backend/app/services/reconciliation/service.py::ReconciliationService._source_value_for_key` | The single-row save rejects a key that is absent or repeated, or whose row has a source error, and ignores errors in other rows. | The batch rule matches this per submitted key. |
| `backend/app/services/reconciliation/service.py::ReconciliationService.update_mapping` | A single-write reject: no target or candidate; curated values are rejected for non-New decisions; replacing a decision with curated values needs `expected_curated_values` matching the saved map; notes fall back to the previous notes; `confidence` is `None`; no protected-link check. It reads source rows only when the key has no catalog entry. | A `rejected` draft follows these rules. The batch still requires a current source row for every key, as it does for accepted and New drafts today. |
| `save_decision_batch` steps 5–8 | Step 5 treats every non-accepted draft as local-only. The confirmation check already treats any status other than `local-only` as discarding curated values. The protected-link check runs only for `local-only` drafts. Status is mapped with a two-way conditional. | Add a `rejected` branch in step 5, a three-way status mapping, and the rejected count. The confirmation and protected-link logic need no change. |
| `backend/app/api/v1/endpoints/reconciliation.py::save_decision_batch` | Route `POST .../decisions`, `project:edit`. Docstring names first-time accepted and local-only decisions. | No new route. Update the docstring. |
| `docs/AUTHORIZATION_ROUTE_INVENTORY.md` (route note for `POST .../decisions`) | Describes the route as saving "first-time accepted and local-only review decisions". | Update the wording; the authorization requirement does not change. |
| `docs/other/RECONCILIATION_GUIDE.md` (batch save paragraph) | Says a changed, missing or repeated row rejects the whole batch; names Accepted and New drafts. | Update to the new rule and add Reject. |
| `frontend/src/types/reconciliation.ts::{DecisionDraftRequest,SavedDecision,DecisionBatchCounts}` | The same two statuses; no `rejected` count. | Add `'rejected'` and the count so Phase 2 can use them. `StagedDecision` is not changed in this phase. |
| `frontend/src/schemas/reconciliationSchema.json` | Does not contain the batch models. | No schema regeneration is needed. |
| `backend/tests/api/v1/test_reconciliation_decisions_batch.py::TestDecisionBatchRoutes`; `backend/tests/services/test_reconciliation_service.py::TestDecisionBatchService` | Route tests use a fixed `site` entity with keys `A` and `B`. Service tests patch `get_resolved_source_data` with a `ResolvedSourceRows`. No test asserts the batch-wide source-error rejection. | Add route tests for `rejected`, and service tests with `ResolvedSourceRows.errors` and repeated keys. |

## Scope

- **In scope:** the `rejected` draft, the per-key source check, the `rejected` batch count, the frontend request and result types, docstrings, the route inventory note and the reconciliation guide paragraph.
- **Out of scope:** any UI change, the single-write endpoints, Export to Mapping, the candidate cache, and requiring a source row for keys that already have a decision.
- **Affected:** backend reconciliation models and service, the batch endpoint docstring, frontend types, two documents, and backend tests.

## Work Breakdown

### Area 1: Accept `rejected` drafts in the batch save

**Objective:** A batch can stage and save Reject with the same rules as the single-write reject.

**Affected code:** `backend/app/models/reconciliation.py`, `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch`, `frontend/src/types/reconciliation.ts`, `backend/tests/api/v1/test_reconciliation_decisions_batch.py`.

**Dependencies:** None.

- [x] `T1.1` **Change:** Add `rejected` to the batch request and result models.
  - **Target:** `backend/app/models/reconciliation.py::{DecisionDraft.status,SavedDecision.status,DecisionBatchCounts}`.
  - **Current → required:** Two statuses and no rejected count → `Literal["accepted", "local-only", "rejected"]` on both models, and `rejected: int = Field(..., ge=0)` on `DecisionBatchCounts`. Update the `DecisionDraft` docstring ("first-time or replacement decision") only if it names the statuses.
  - **Constraints:** Field validation stays in the service, so a malformed draft is reported as a row issue, not a 422.
  - **Validation:** `V-1`, `V-3`.

- [x] `T1.2` **Change:** Validate and save `rejected` drafts.
  - **Target:** `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch` (steps 5 and 8, counts, docstring).
  - **Current → required:** Step 5 treats every non-accepted draft as local-only, and step 8 maps status with a two-way conditional. Required:
    - Step 5: for `rejected`, report `invalid_draft` when `target_id` or `candidate_id` is set (field named, message "A rejected decision must not include a target ID or candidate URI.") and when `curated_values` is set ("Only New decisions may include curated values."). The local-only message stays as it is.
    - Steps 6–7: unchanged. Rejecting a decision with curated values already needs matching `expected_curated_values`, and the protected-link check stays limited to `local-only`.
    - Step 8: map `rejected` to `core.DecisionStatus.REJECTED`, store `target_id=None`, `candidate_id=None`, `confidence=None`, `curated_values=None`, keep notes, `created_at` and `created_by` as the other statuses do, echo `status="rejected"` in `SavedDecision`, and count it in `rejected`.
    - Docstring: "Saves accepted, local-only and rejected decisions in one catalog write."
  - **Constraints:** One draft per key and all-or-nothing, as today. Do not change accepted or local-only behavior.
  - **Validation:** `V-1`: a batch of `rejected`, `accepted` and `local-only` drafts saves all three with `counts.rejected == 1`; a rejected draft over an accepted entry clears its target; a rejected draft with a target, a candidate or curated values is rejected with the key named and the catalog bytes unchanged; rejecting a curated New decision without confirmation returns `confirmation_required`, and with the matching map it saves and clears the curated values; notes fall back to the previous notes.

- [x] `T1.3` **Change:** Add `rejected` to the frontend batch types.
  - **Target:** `frontend/src/types/reconciliation.ts::{DecisionDraftRequest.status,SavedDecision.status,DecisionBatchCounts}`.
  - **Current → required:** `'accepted' | 'local-only'` → add `'rejected'`; add `rejected: number` to `DecisionBatchCounts`.
  - **Constraints:** Do not change `StagedDecision`, the store or the workspace; Phase 2 uses the new types.
  - **Validation:** `V-3`.

**Completion evidence:** `V-1` and `V-3` pass, and a batch with a `rejected` draft saves it.

### Area 2: Check source rows only for submitted keys

**Objective:** Bad rows outside the batch no longer block it, and bad submitted rows are named.

**Affected code:** `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch`, `backend/app/api/v1/endpoints/reconciliation.py::save_decision_batch`, `docs/AUTHORIZATION_ROUTE_INVENTORY.md`, `docs/other/RECONCILIATION_GUIDE.md`, `backend/tests/services/test_reconciliation_service.py`.

**Dependencies:** None; can be done with Area 1.

- [x] `T2.1` **Change:** Replace the batch-wide source-error rejection with per-key issues.
  - **Target:** `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch` (steps 1–3 and docstring).
  - **Current → required:** The batch raises `source_resolution_failed` when any row has a key error or source error. Required:
    1. Keep the `ValidationError` raised when `get_resolved_source_data` fails ("The source rows could not be resolved; no decisions were saved.").
    2. Remove the raise on `key_errors` and `source_data.errors`.
    3. Build `repeated_keys` from `key_errors` entries with a `local_key_value`, and `row_errors_by_index` from `source_data.errors` by `row_index`.
    4. In step 3, for a submitted key in `repeated_keys`, report `duplicate_source_key` ("The business key identifies more than one current source row."). For a key not in `key_to_index`, keep `row_not_found`. For a key whose row index has source errors, report `source_row_error` with the row index and the joined error messages. A draft with any of these issues is not added to `valid`.
    5. Docstring: say that only submitted keys are checked against the source rows.
  - **Constraints:** The batch still saves nothing when any draft has an issue. Use the same `ReconciliationIssue` shape. The fresh source read stays at one call.
  - **Validation:** `V-2`: with an extra row that has a missing key, a repeated key `C`, and a source error on row `D`, a batch for `A` and `B` saves both; a batch that includes `C` returns `duplicate_source_key` for `C`; one that includes `D` returns `source_row_error` for `D`; in both, nothing is saved. A failing `get_resolved_source_data` still rejects the batch.

- [x] `T2.2` **Change:** Update the user and route documentation.
  - **Target:** `backend/app/api/v1/endpoints/reconciliation.py::save_decision_batch` docstring; `docs/AUTHORIZATION_ROUTE_INVENTORY.md` note for `POST .../decisions`; `docs/other/RECONCILIATION_GUIDE.md` batch save paragraph.
  - **Current → required:** The text names accepted and local-only decisions and says any changed, missing or repeated row rejects the batch → name accepted, New and rejected decisions, and say a batch is rejected when one of its own rows is changed, missing, repeated or has a source error, while problems in other rows do not block it.
  - **Constraints:** The route's `project:edit` requirement and the inventory table row do not change.
  - **Validation:** `V-4`, `V-5`.

**Completion evidence:** `V-2` passes, and the guide describes the new rule.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T1.1`, `T1.2`, `T1.3` | `V-1`, `V-3`, `V-6` | Rejected drafts save like the single-write reject; invalid rejected drafts are named and nothing is saved; frontend types compile |
| `PH1-AC-2` | `T2.1`, `T2.2` | `V-2`, `V-4`, `V-5`, `V-6` | Valid keys save despite bad other rows; bad submitted keys are named; unresolvable source still rejects |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | New route tests for `rejected` drafts in `backend/tests/api/v1/test_reconciliation_decisions_batch.py::TestDecisionBatchRoutes` | `uv run pytest backend/tests/api/v1/test_reconciliation_decisions_batch.py -v` | `PH1-AC-1` | New and existing tests pass | Pass (existing batch tests; new tests not yet written) |
| `V-2` | New service tests in `backend/tests/services/test_reconciliation_service.py::TestDecisionBatchService` with `ResolvedSourceRows.errors` and repeated keys | `uv run pytest backend/tests/services/test_reconciliation_service.py -k "batch or Batch" -v` | `PH1-AC-2` | New and existing tests pass | Pass: `-k "batch or Batch"` over both files, 17 passed |
| `V-3` | Frontend type check and existing store and workspace tests | `cd frontend && npx vue-tsc --noEmit && npx vitest run src/stores/__tests__/reconciliation.test.ts src/components/reconciliation/__tests__/ReconciliationWorkspace.test.ts` | `PH1-AC-1` | No type errors; tests pass unchanged | Pass: no type errors; 58 tests passed |
| `V-4` | Route authorization and inventory | `uv run pytest backend/tests/authorization/test_route_authentication.py` | `PH1-AC-2` (docs only) | Pass | Pass (in the `V-6` run) |
| `V-5` | Lint, formatting and documentation links | `make lint` | `PH1-AC-2` (docs), all | Pass | Not run: run before implementation to record unrelated failures |
| `V-6` | Reconciliation regression | `uv run pytest backend/tests/api/v1/test_reconciliation_decisions_batch.py backend/tests/services/test_reconciliation_service.py backend/tests/integration/test_feature_type_reconciliation_workflow.py backend/tests/integration/test_location_reconciliation_workflow.py backend/tests/authorization/test_route_authentication.py` | `PH1-AC-1`, `PH1-AC-2` | No regressions | Pass: 266 passed |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Batch models with `rejected` | `backend/app/models/reconciliation.py::{DecisionDraft,SavedDecision,DecisionBatchCounts}` | `T1.1` | `V-1` passes |
| Rejected drafts in the batch save | `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch` | `T1.2` | `V-1` passes |
| Per-key source check | `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch` | `T2.1` | `V-2` passes |
| Frontend batch types | `frontend/src/types/reconciliation.ts::{DecisionDraftRequest,SavedDecision,DecisionBatchCounts}` | `T1.3` | `V-3` passes |
| Route tests for rejected drafts | `backend/tests/api/v1/test_reconciliation_decisions_batch.py::TestDecisionBatchRoutes` | `T1.2` | `V-1` passes |
| Service tests for the per-key source check | `backend/tests/services/test_reconciliation_service.py::TestDecisionBatchService` | `T2.1` | `V-2` passes |
| Endpoint docstring, route note, guide paragraph | `backend/app/api/v1/endpoints/reconciliation.py::save_decision_batch`; `docs/AUTHORIZATION_ROUTE_INVENTORY.md`; `docs/other/RECONCILIATION_GUIDE.md` | `T2.2` | `V-4`, `V-5` pass; wording matches the shipped rule |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: `rejected` drafts | Done | None | `V-1`, `V-3` pass |
| Area 2: per-key source check | Done | None | `V-2`, `V-4` pass; `V-5` fails only on findings outside this change |

## Validation Evidence

Run on 2026-12-05 against `65863d0e` plus the uncommitted Phase 1 changes.

| ID | Result | Detail |
|---|---|---|
| `V-1` | Pass | 17 tests, 0 failures |
| `V-2` | Pass | 11 tests, 0 failures (the command selects the service file only) |
| `V-3` | Pass | `vue-tsc --noEmit` reported no errors; 58 tests passed |
| `V-4` | Pass | 144 tests, 0 failures |
| `V-5` | Fail, outside this change | `make lint` stops at ruff `E501` in `backend/tests/ingesters/test_sead_change_request_sql_builder.py:1402`, which also failed before implementation. The later targets (target-model reference, SEAD schema, Claude rules, documentation links, instruction references, layer imports) pass when run directly. `make pylint` reports messages in unchanged code, including the existing `backend/app/models/reconciliation.py:21`. |
| `V-6` | Pass | 277 tests, 0 failures |

The full backend suite (`uv run pytest backend/tests`) ran 3506 tests: 36 skipped and 2 failed. Both failures are in `backend/tests/mappers/test_project_mapper_file_path_integration.py` and also occur on a clean checkout of `65863d0e`.

**Deviation:** the existing test `test_batch_saves_first_time_accepted_and_local_only_decisions` compares the whole `counts` object, so its expected value gained `"rejected": 0`.

## Definition Of Done

- [x] `PH1-AC-1` and `PH1-AC-2` have implementation and validation evidence (`V-1` to `V-6`).
- [x] All tasks and deliverables are complete.
- [x] `V-5` passes, or any failure is shown to exist before this change.
- [x] The workspace saves accepted and New drafts as before (`V-3`, `V-6`).
- [x] The endpoint docstring, route note and reconciliation guide describe the new rule.
- [x] The Phase 1 status in the [phase plan](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md) records the result and any deviation.
- [x] No unresolved question affects implementation or validation.

**Implementation handoff:** if the repository differs from the findings above, stop and report the difference with evidence. Do not design a replacement or widen the scope.

## Risks And Open Questions

- **Batch stricter than single reject.** A single-write reject of a key with a catalog entry does not read source rows; a batch reject requires the key's current source row. This matches the batch's existing rule for accepted and New drafts and is intended; Phase 2 sends only rows shown in the grid.
- **Clients that relied on the batch-wide rejection.** Only the workspace calls the batch save, and it shows per-key issues, so the new issue codes `duplicate_source_key` and `source_row_error` appear there without code changes.
- No open questions.
