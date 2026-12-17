# Nullable Business Keys: Phase 2 Task Plan

Task plan for **Phase 2: Reject An Abandoned Binding Set** of the [phase plan](NULLABLE_BUSINESS_KEYS_PHASE_PLAN.md#phase-2-reject-an-abandoned-binding-set). Source proposal: [Allow Declared Business Key Columns To Hold NULL](NULLABLE_BUSINESS_KEYS.md), section 8 and `P-AC-12` to `P-AC-14`. Related: [Phase 1 task plan](NULLABLE_BUSINESS_KEYS_PHASE_1_TASK_PLAN.md).

## Phase Summary

- **Goal:** Make a Change Request run that fails after SIMS reject its `proposed` binding set, unless confirming the set could still make the run succeed.
- **Readiness:** **Validated.** The phase is marked ready, targets are verified, and the classification method is fixed below. `V-6` needs a local Authority Service at release `v2.1.0` or later with a disposable identity database; the method is given.
- **Dependencies:** SIMS release `v2.1.0` (`POST /identity/binding-sets/{binding_set_uuid}/reject`). Independent of Phase 1; can run in parallel.
- **Fixed decisions:** reject only `proposed` sets; never reject a set whose only problem is that it waits for confirmation; when unsure, keep the set; a failed reject never replaces the original failure.
- **Constraints:** validation and dispatch share `prepare_change_request`. Checks against a real SIMS run only against a non-production instance with a disposable identity database; a reject uses up real IDs.

Acceptance criteria:

1. [x] `PH2-AC-1` (from `P-AC-12`) A run with a `proposed` set that fails with an exception after the resolve, a direct-FK diagnostic, or a projection diagnostic for an unblocked row makes exactly one reject call for that set. Its result names the set, says the next run needs a new `run_id`, and has no pending-confirmation report.
2. [x] `PH2-AC-2` (from `P-AC-12`) Validation and dispatch give the same reject behavior for the same failure.
3. [x] `PH2-AC-3` (from `P-AC-13`) A run whose only failure is rows blocked by a `proposed` set makes no reject call and reports pending confirmation as today, including when its projection diagnostics come only from blocked rows.
4. [x] `PH2-AC-4` (from `P-AC-13`) A run with a `confirmed` set never makes a reject call.
5. [x] `PH2-AC-5` (from `P-AC-13`) When the reject call fails or SIMS answers `409`, the run keeps its original failure and adds a diagnostic with the set UUID.
6. [x] `PH2-AC-6` (from `P-AC-14`) Against a non-production SIMS `v2.1.0`, a run that rejected its set is followed by a run with a new `run_id` that resolves the same rows without `IdentityBindingConflict`.

## Repository Findings

**Repository basis:** branch `dev` at `3ac8050d`, planned 2026-12-17. The uncommitted changes are the proposal and the phase plan; they were used as inputs. SIMS endpoint checked in `sead_authority_service` `dev` at `78f97d2` (tag `v2.1.0` present).

| Evidence | Finding | Planning implication |
|---|---|---|
| `sead_authority_service` `src/api/identity_router.py::reject_binding_set` | `POST /identity/binding-sets/{uuid}/reject`, no body. Returns `BindingSetResponse`. A rejected set is returned unchanged; any state other than `proposed` or `rejected` gives `409`; an unknown UUID gives `404`. | Mirror `confirm_binding_set` in the client. A `409` or `404` raises `httpx.HTTPStatusError`. |
| `backend/app/clients/sims_client.py::SimsClient` | Has `confirm_binding_set`, `get_binding_set` and `associate_change_request`; no reject. The module docstring lists the endpoints. | Add `reject_binding_set(uuid) -> BindingSetResponse` and list the endpoint in the docstring. |
| `backend/app/models/sims.py` | The lifecycle enum has `PROPOSED`, `CONFIRMED`, `REJECTED` and `SUPERSEDED`. | No model change. |
| `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter` | Has `confirm_binding_set(uuid: str) -> str` (returns the state); `resolve_batch` turns an HTTP error from resolve into `{"error": ...}` with no binding set. | Add `reject_binding_set(uuid: str) -> str` next to confirm. A failed batch has no set, so there is nothing to reject. |
| `ingesters/sead_change_request/orchestration.py::SimsClientPort` | The protocol has no confirm or reject method. | Add `reject_binding_set`. |
| `orchestration.py::orchestrate_identity_assignments` | After `resolve_batch` returns, it records `binding_set_uuid` and `binding_set_state` from the batch. When the state is not `confirmed`, it overwrites the assignment of every row SIMS assigned with a blocked assignment whose note is `Binding Set '<uuid>' is in state '<state>' and must be confirmed before generation`. The assignments before the overwrite, with target IDs, are discarded. | Keep a copy of the assignments before the overwrite. They are what a rerun after a confirm would use, and they let projection be rerun as if the set were confirmed (see `T2.1`). |
| `ingesters/sead_change_request/target_projection.py::project_target_ids` | Diagnostics are aggregated per entity and column, with counts and no row indices. With a `proposed` set, blocked rows have no target ID, so projection reports unresolved PKs for them and unresolved FKs for rows that point at them. | A diagnostic cannot be tied to rows from its text. The phase plan's fallback (keep the set) would then always apply. Rerunning projection with the copied assignments ties them instead: any diagnostic that remains does not come from a set-blocked row or a row that needs its ID. |
| `ingesters/sead_change_request/direct_fk_validation.py::validate_direct_foreign_keys` | Checks only insert and accepted-update rows of the package. Rows blocked by the set are not inserts. | A direct-FK diagnostic never comes from a set-blocked row, so it is a reject reason without further checks, as the proposal says. |
| `ingesters/sead_change_request/preparation.py::prepare_change_request` | Sets `submission_context.binding_set_uuid` from the orchestration result, then resolves, projects, builds the package, checks direct FKs and builds the pending-confirmation report (`_build_pending_confirmation_report`: only when the state is set, not `confirmed`, and rows are blocked). | The decision and the reject call go at the end of preparation, and exception handling goes around everything after orchestration. |
| `ingesters/sead_change_request/ingester.py::_ingest_resolved`, `result_builders.py` | With `validate_first=True` (backend dispatch), a run with blocked rows returns `Validation failed` from `build_validation_result`, without the pending-confirmation report. With `validate_first=False`, `check_ingestion_preconditions` returns `Binding Set confirmation incomplete` with the report. With blocked rows, collision checks and artifact building do not run. | The phase plan says dispatch reports blocked rows before projection diagnostics; that holds only for `validate_first=False`. Both builders must add the reject diagnostic. Nothing after preparation runs while a set is `proposed`, so preparation is the only place that needs the reject. |
| `backend/app/services/project_ingester_service.py`; `backend/app/api/v1/endpoints/ingesters.py` | Validation returns `errors` and `pending_confirmation_report`; dispatch returns `error_details` and `pending_confirmation_report`. An exception from the ingester is not caught in the service and is mapped by the endpoint error handler. | The reject result reaches the user through diagnostics text; no API model changes. An exception reaches the user only as a server error, so its reject outcome is recorded in an exception note and a log line. |
| `frontend/src/stores/ingester.ts::projectRequestForAttempt` | The frontend reuses one `run_id` for validation and dispatch with the same submission context. It mints a new one only on success, on a form reset, or when the submission name, project, timestamp, data type or identifier changes. | After a reject, the next run from the UI replays the rejected `run_id` and SIMS answers `409`. Out of scope here; see Risks. |
| `backend/tests/ingesters/test_sead_change_request_group_sims_integration.py` | Opt-in test against a local Authority Service and a disposable database, gated by `SEAD_DISPOSABLE_POSTGRES_*` and `SIMS_GROUP_E2E_*`, loopback hosts only, `@pytest.mark.integration`. The phase plan says the integration tests use only a disposable PostgreSQL allocator; this file shows that a local-SIMS pattern exists. | Model `V-6` on this file. |
| `test_sead_change_request_ingester.py::test_validate_returns_pending_confirmation_report_for_proposed_binding_set`, `test_ingest_returns_pending_confirmation_report_for_proposed_binding_set` | One `sample` row allocated with target ID 501 in a `proposed` set; the only failure is the blocked row. | With the copied assignments, projection is clean, so these tests must pass unchanged and make no reject call (`PH2-AC-3`). |

## Scope

**In scope:**

- The SIMS reject call in the client, the adapter and the ingester protocol.
- Keeping the assignments from before the block in orchestration.
- The reject decision, the reject call and the changed failure result in preparation and the result builders.
- Exception handling after the resolve.
- Mocked tests and one opt-in test against a local SIMS.
- Ingester README and diagram.

**Out of scope:**

- Cleaning up `proposed` sets left by earlier runs.
- Rejecting `confirmed` sets.
- SIMS changes.
- API model and frontend changes, including minting a new `run_id` in the UI after a reject (see Risks).
- Including the pending-confirmation report in `validate_first=True` dispatch results.

**Affected:** Change Request ingester, backend SIMS client and adapter, their tests, ingester documentation. No Core, API contract or schema change.

## Work Breakdown

### Area 1: SIMS Reject Call

**Objective:** The ingester can reject a binding set through the same path it uses for other SIMS calls.

**Affected code:** `backend/app/clients/sims_client.py::SimsClient`; `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter`; `ingesters/sead_change_request/orchestration.py::SimsClientPort`; `backend/tests/test_sims_client.py`; `backend/tests/ingesters/test_sead_change_request_runtime.py`.

**Dependencies:** None.

- [x] `T1.1` **Change:** Add `SimsClient.reject_binding_set(binding_set_uuid: UUID) -> BindingSetResponse`.
  - **Target:** `backend/app/clients/sims_client.py::SimsClient` (**NEW** method).
  - **Current → required:** No reject call → `POST binding-sets/{uuid}/reject` with body `{}`, validated as `BindingSetResponse`. It raises `httpx.HTTPStatusError` on `404` and `409`, as `_post` does.
  - **Implementation:** Copy the shape of `confirm_binding_set`. Add the endpoint to the module docstring list.
  - **Validation:** `V-1`.
- [x] `T1.2` **Change:** Add `SeadChangeRequestSimsAdapter.reject_binding_set(binding_set_uuid: str) -> str` and `SimsClientPort.reject_binding_set`.
  - **Target:** `ingester_runtime.py::SeadChangeRequestSimsAdapter` (**NEW** method); `orchestration.py::SimsClientPort` (**NEW** protocol method).
  - **Current → required:** → returns `lifecycle_state.value` (`"rejected"`) and lets HTTP errors propagate, like `confirm_binding_set`.
  - **Validation:** `V-1`.

**Completion evidence:** `V-1` shows the request path, an empty body and the returned state, plus `409` and `404` raising `HTTPStatusError`.

### Area 2: Decide And Reject In Preparation

**Objective:** Preparation rejects a `proposed` set when the run fails for a reason that confirming would not fix, and returns a result that names the set.

**Affected code:**

- `ingesters/sead_change_request/orchestration.py::IdentityOrchestrationResult`, `orchestrate_identity_assignments`
- `ingesters/sead_change_request/preparation.py::prepare_change_request`, `PreparationResult`
- `ingesters/sead_change_request/binding_set_rejection.py` (**NEW**)
- `ingesters/sead_change_request/result_builders.py::build_validation_result`, `check_ingestion_preconditions`

**Dependencies:** `T1.2`.

- [x] `T2.1` **Change:** Keep the assignments a rerun after a confirm would use.
  - **Target:** `orchestration.py::IdentityOrchestrationResult` gets `assignments_if_confirmed: dict[str, dict[object, IdentityAssignment]] | None = None` (**NEW** field). `orchestrate_identity_assignments` fills it.
  - **Current → required:** The pre-block assignments are lost → when the state is not `confirmed`, copy `assignments` (one new dict per entity) immediately before the loop that blocks `sims_assigned_rows`, and return the copy. When the state is `confirmed` or there is no set, it stays `None`.
  - **Implementation:** Build the blocking note with a **NEW** module function `binding_set_confirmation_note(binding_set_uuid, binding_set_state) -> str` that returns today's text exactly, and use it in the loop. `T2.3` uses the same function to find these notes.
  - **Constraints:** `assignments`, `referenced_existing_rows` and all returned values stay as today.
  - **Validation:** `V-2`.
- [x] `T2.2` **Change:** Raise orchestration failures after the resolve with the set attached.
  - **Target:** `orchestration.py`: **NEW** `class BindingSetRunInterrupted(Exception)` with `binding_set_uuid` and `binding_set_state` attributes. Raise it `from` the original exception.
  - **Current → required:** An exception raised after `resolve_batch` returned a set (outcome mapping, `target_row_lookup` outside its own `try`, `_group_child_assignment`, `get_binding_set_state`) loses the set → wrap the code after a successful batch in `try`/`except Exception` and raise `BindingSetRunInterrupted(binding_set_uuid, binding_set_state) from exc`. When `get_binding_set_state` itself fails, the state is the batch state, or `None` when the batch had none.
  - **Constraints:** Exceptions before `resolve_batch` returns, and batch errors (no set), are unchanged.
  - **Validation:** `V-2`, `V-3`.
- [x] `T2.3` **Change:** Add the decision and the reject call.
  - **Target:** `ingesters/sead_change_request/binding_set_rejection.py` (**NEW**). Contents:
    - `confirming_cannot_fix(direct_fk_diagnostics: list[str], projection_if_confirmed: TargetProjectionResult) -> bool`
    - `async def reject_binding_set(sims_client, binding_set_uuid: str) -> str`, which returns the diagnostic to add
    - message constants `BINDING_SET_REJECTED_MESSAGE` and `BINDING_SET_REJECT_FAILED_MESSAGE`
  - **Current → required:** No reject → the rules:
    - **Candidate set:** `sims_client` is set, `orchestration_result.binding_set_uuid` is set, and `binding_set_state == "proposed"`. Every other state, including `None`, keeps the set.
    - **Projection as if confirmed:** with `assignments_if_confirmed`, run `resolve_planned_tables` and `project_target_ids` again with the same arguments as the real run. In staging mode, first add `resolve_staged_children(..., assignments_if_confirmed)` and use `collect_pending_deployment(...)`, as the real run does. Both functions are pure.
    - **Reject when** `confirming_cannot_fix` is true, that is, direct-FK diagnostics exist or the projection as if confirmed has diagnostics. Otherwise keep the set; that is the blocked-rows-only case.
    - **Messages:**
      - Rejected: `Binding Set '<uuid>' was rejected because the run failed for a reason that confirming the set would not fix. Start the next run with a new run_id.`
      - Failed: `Binding Set '<uuid>' could not be rejected (<reason>). Reject it in SIMS by hand before the next run for the same rows.`

      `<reason>` is `HTTP <status>: <response text>` for `httpx.HTTPStatusError`, otherwise `<ExceptionType>: <message>`. Catch `Exception` from the reject call.
  - **Constraints:** At most one reject call per run. Never call reject for a `confirmed` set. Log the outcome with `logger.warning`, naming the set UUID and the reason for the decision.
  - **Validation:** `V-2`, `V-3`.
- [x] `T2.4` **Change:** Use the decision in `prepare_change_request`, including on exceptions.
  - **Target:** `preparation.py::prepare_change_request`; `PreparationResult` gets `binding_set_diagnostics: list[str] = field(default_factory=list)` and `rejected_binding_set_uuid: str | None = None` (**NEW** fields).
  - **Implementation:**
    1. Catch `BindingSetRunInterrupted` around `orchestrate_identity_assignments`. When its state is `proposed`, call `reject_binding_set`. Add the returned message to the original exception (`exc.__cause__`) with `add_note`, then raise that original exception.
    2. Wrap everything after orchestration (staged children through the pending-confirmation report) in `try`/`except Exception`. When the orchestration result has a `proposed` set, reject, add the note and re-raise. Otherwise re-raise unchanged.
    3. After the pending-confirmation report is built, apply `T2.3`. After a successful reject:
       - set `rejected_binding_set_uuid`
       - set `pending_confirmation_report` to `None`
       - remove from `resolution_result.diagnostics` each entry that contains `binding_set_confirmation_note(uuid, "proposed")`, so no remaining text tells the operator to confirm a rejected set
       - add the rejected message to `binding_set_diagnostics`

       After a failed reject, keep everything as it is and add the failed message to `binding_set_diagnostics`.
  - **Constraints:** Python is `>=3.13`, so `BaseException.add_note` is available. When no reject is attempted, the result is identical to today's.
  - **Validation:** `V-2`, `V-3`, `V-4`.
- [x] `T2.5` **Change:** Show the binding-set diagnostics in both results.
  - **Target:** `result_builders.py::build_validation_result`, `check_ingestion_preconditions`.
  - **Implementation:**
    - `build_validation_result` appends `preparation.binding_set_diagnostics` to the errors after all other errors.
    - `check_ingestion_preconditions` appends them, joined with the same `failure_details` rule, to the details of whichever failure it returns.
    - After a reject the report is `None`, so `_identity_resolution_message` gives `Identity resolution incomplete` instead of `Binding Set confirmation incomplete`. Keep that function as it is.
  - **Constraints:** With an empty list, results are byte-identical to today's.
  - **Validation:** `V-3`, `V-4`.

**Completion evidence:** `V-2` and `V-3` pass for each failure type in validation and both dispatch modes. `V-4` shows the existing pending-confirmation tests unchanged.

### Area 3: Tests Against A Local SIMS And Documentation

**Objective:** A real SIMS `v2.1.0` accepts the reject and lets a new run resolve the same rows. The ingester documentation describes the behavior.

**Affected code:**

- `backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py` (**NEW**)
- `ingesters/sead_change_request/README.md`
- `ingesters/sead_change_request/DIAGRAMS.md`

**Dependencies:** Area 2.

- [x] `T3.1` **Change:** Add an opt-in integration test against a local Authority Service.
  - **Target:** `backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py` (**NEW**).
  - **Implementation:** Copy the setup of `test_sead_change_request_group_sims_integration.py`:
    - docstring setup steps
    - `LocalEnvironment` with a `RecordingSimsAdapter` that also records `reject_binding_set` calls
    - loopback-only guard; skip when variables are missing
    - `@pytest.mark.integration` and `@pytest.mark.asyncio`

    Differences:
    - **NEW** variables `SIMS_REJECT_E2E_SERVICE_URL`, `SIMS_REJECT_E2E_CONTRACT_CALLER`, `SIMS_REJECT_E2E_CONTRACT_TOKEN` and `SIMS_REJECT_E2E_SCOPE_PREFIX`, plus `SEAD_DISPOSABLE_POSTGRES_*`.
    - The scratch identity policy sets `feature_type` to `allocate_new: true` and `auto_confirm: false`, so resolve returns a `proposed` set.
    - The Authority Service checkout must be at `v2.1.0` or later.

    Test `test_rejected_run_lets_a_new_run_resolve_the_same_rows`:
    1. Run 1, with run ID A: patch `ingesters.sead_change_request.preparation.validate_direct_foreign_keys` with an `AsyncMock` that returns one diagnostic, so the failure cannot be fixed by confirming.
    2. Assert one reject call for run 1's set and that `get_binding_set_state` returns `rejected`.
    3. Run 2, with a new run ID B and no patch: assert that SIMS resolves the same key without `IdentityBindingConflict` or HTTP `409` in the diagnostics, and returns a different set in state `proposed`.
    4. Clean up by rejecting run 2's set.
  - **Constraints:** Never point it at `authority-service.sead.se` or another shared instance; the guard enforces loopback hosts.
  - **Validation:** `V-6`.
- [x] `T3.2` **Change:** Document the reject.
  - **Target:** `ingesters/sead_change_request/README.md` ("Preparation Workflow"); `DIAGRAMS.md` ("Shared Preparation Flow", "Validate Flow").
  - **Implementation:** State when a `proposed` set is rejected, when it is kept, what the result says, and that the next run needs a new `run_id`. Add an `alt` branch for the reject after the pending-confirmation step.
  - **Validation:** `V-7`.

**Completion evidence:** `V-6` passes against a local Authority Service, and the README describes the behavior that shipped.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` | `T1.1`, `T1.2`, `T2.1`–`T2.5` | `V-1`, `V-2`, `V-3` | Exception after resolve, direct-FK diagnostic, and projection diagnostic for an unblocked row: one reject call; result contains the rejected message with the UUID and `new run_id`; `pending_confirmation_report is None`; no "must be confirmed" text. For an exception: the original exception is raised with the message as a note |
| `PH2-AC-2` | `T2.4`, `T2.5` | `V-3` | Each `V-3` case is parametrized over `validate_tables`, `ingest_tables(validate_first=True)` and `ingest_tables(validate_first=False)` with the same reject calls and message |
| `PH2-AC-3` | `T2.1`, `T2.3` | `V-2`, `V-3`, `V-4` | Blocked rows only, including unresolved PK and FK diagnostics that come only from blocked rows: no reject call, report as today; the existing pending-confirmation tests are unchanged |
| `PH2-AC-4` | `T2.3` | `V-3` | `confirmed` set with a direct-FK or projection failure: no reject call |
| `PH2-AC-5` | `T2.3`, `T2.4`, `T2.5` | `V-3` | Reject raises `HTTPStatusError(409)` or `httpx.ConnectError`: original message, details and pending report kept; the failed message with the UUID added |
| `PH2-AC-6` | `T3.1` | `V-6` | Real reject; run 2 with a new `run_id` resolves without conflict |

## Validation And Testing

Run from the repository root. Use `-o addopts="-n auto"` to see the summary line.

| ID | Check and target | Command or method | Covers | Expected result | Baseline (2026-12-17) |
|---|---|---|---|---|---|
| `V-1` | **NEW** client and adapter tests. In `backend/tests/test_sims_client.py`, with the `_recording_client` helper: `reject_binding_set` posts to `/identity/binding-sets/<uuid>/reject` with body `{}` and returns state `rejected`; `409` and `404` raise `httpx.HTTPStatusError`. In `backend/tests/ingesters/test_sead_change_request_runtime.py::TestSeadChangeRequestSimsAdapter`: extend `FakeBackendSimsClient` with `reject_binding_set`; the adapter returns `"rejected"` | `uv run pytest backend/tests/test_sims_client.py backend/tests/ingesters/test_sead_change_request_runtime.py -o addopts="-n auto"` | `PH2-AC-1` | All pass | Existing files pass (part of the 552 below) |
| `V-2` | **NEW** unit tests. In `backend/tests/ingesters/test_sead_change_request_orchestration.py`: (a) with a `proposed` set, `assignments_if_confirmed` holds the SIMS target IDs while `assignments` holds blocked notes equal to `binding_set_confirmation_note(...)`; (b) a `confirmed` set leaves it `None`; (c) an exception raised after the batch (a `FakeTargetRowLookup` that raises is already caught, so use a fake whose `get_binding_set_state` raises with a batch that has no state) becomes `BindingSetRunInterrupted` with the UUID and the original as `__cause__`. In **NEW** `backend/tests/ingesters/test_sead_change_request_binding_set_rejection.py`: `confirming_cannot_fix` truth table, and both message formats | `uv run pytest backend/tests/ingesters/test_sead_change_request_orchestration.py backend/tests/ingesters/test_sead_change_request_binding_set_rejection.py -o addopts="-n auto"` | `PH2-AC-1`, `PH2-AC-3` | All pass | Orchestration file passes; new file not written |
| `V-3` | **NEW** class `TestRejectAbandonedBindingSet` in `backend/tests/ingesters/test_sead_change_request_ingester.py`. Give `FakeSimsClient` a `reject_binding_set` that records the UUID and can raise a configured exception. Parametrize every case over the three entry points from `PH2-AC-2`. Cases: (1) exception after resolve, by patching `ingesters.sead_change_request.preparation.project_target_ids` with `side_effect=RuntimeError("forced")`: `RuntimeError` raised, one reject call, the note contains the UUID and `new run_id`; (2) direct-FK diagnostic on an unblocked row: a `location` row assigned through `identity_assignments` (not sent to SIMS) with an invalid direct `location_type_id`, plus a SIMS-allocated `sample` row in a `proposed` set: one reject call, rejected message in the errors or details, `pending_confirmation_report is None`, no "must be confirmed" text; (3) projection diagnostic for an unblocked row: `FakeSimsClient(binding_set_state="proposed", target_id=None)`, so the PK stays unresolved as if confirmed: one reject call; (4) blocked rows only, where a child FK points at a SIMS-allocated parent in a `proposed` set, so today's projection reports unresolved PK and FK values: no reject call, pending report as today; (5) a `confirmed` set with the case 2 direct-FK failure: no reject call; (6) case 2 with reject raising `httpx.HTTPStatusError` (status `409`): original failure and pending report kept, failed message with the UUID added; (7) case 2 with reject raising `httpx.ConnectError`: same as (6) | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py -k RejectAbandonedBindingSet -o addopts="-n auto"` | `PH2-AC-1`–`PH2-AC-5` | All pass | Not run: tests not written |
| `V-4` | Existing Change Request regression, including `test_validate_returns_pending_confirmation_report_for_proposed_binding_set`, `test_ingest_returns_pending_confirmation_report_for_proposed_binding_set` and `test_sead_change_request_confirmation.py` | `uv run pytest backend/tests/ingesters backend/tests/test_sims_client.py backend/tests/services/test_project_ingester_service.py -o addopts="-n auto"` | `PH2-AC-3`, existing behavior | No changed expectation. If one changes, stop and report it | Pass: 552 passed, 21 skipped |
| `V-5` | Full suites | `uv run pytest tests -o addopts="-n auto"` and `uv run pytest backend/tests -o addopts="-n auto"` | Existing behavior | No new failures | Core: 2684 passed, 1 skipped. Backend: 3630 passed, 39 skipped, 1 order-dependent failure in `test_project_service.py::TestProjectService::test_load_configuration_multiple_entities`, which passes alone and with its file |
| `V-6` | Real SIMS reject (`T3.1`). Manual setup from the new file's docstring: local Authority Service at `v2.1.0` or later, disposable identity database, `feature_type` with `allocate_new: true` and `auto_confirm: false`; then set `SEAD_DISPOSABLE_POSTGRES_*` and `SIMS_REJECT_E2E_*` | `uv run pytest backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py -o addopts="" -rs` | `PH2-AC-6` | Passes. It skips when the variables are unset, and a skip is not evidence | Not run: file not written; no local Authority Service configured during planning |
| `V-7` | Lint, formatting, layer imports, doc links | `make lint` | All tasks | No new findings | `make check-claude-rules` and `make check-layer-imports` pass; `make lint` not run because `tidy` rewrites files |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Client reject call | `backend/app/clients/sims_client.py::SimsClient.reject_binding_set` (**NEW**) | `T1.1` | `V-1` |
| Adapter and protocol | `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.reject_binding_set` (**NEW**); `ingesters/sead_change_request/orchestration.py::SimsClientPort.reject_binding_set` (**NEW**) | `T1.2` | `V-1` |
| Orchestration data for the decision | `orchestration.py::IdentityOrchestrationResult.assignments_if_confirmed`, `binding_set_confirmation_note`, `BindingSetRunInterrupted` (**NEW**) | `T2.1`, `T2.2` | `V-2` |
| Decision and reject | `ingesters/sead_change_request/binding_set_rejection.py` (**NEW**) | `T2.3` | `V-2`, `V-3` |
| Preparation and results | `preparation.py::prepare_change_request`, `PreparationResult.binding_set_diagnostics`, `PreparationResult.rejected_binding_set_uuid` (**NEW**); `result_builders.py::build_validation_result`, `check_ingestion_preconditions` | `T2.4`, `T2.5` | `V-3`, `V-4` |
| Mocked tests | `backend/tests/test_sims_client.py`; `backend/tests/ingesters/test_sead_change_request_runtime.py`; `test_sead_change_request_orchestration.py`; `test_sead_change_request_binding_set_rejection.py` (**NEW**); `test_sead_change_request_ingester.py::TestRejectAbandonedBindingSet` (**NEW**) | `T1.1`–`T2.5` | `V-1`–`V-3` |
| Local SIMS test | `backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py` (**NEW**) | `T3.1` | `V-6` |
| Ingester documentation | `ingesters/sead_change_request/README.md`, `DIAGRAMS.md` | `T3.2` | `V-7` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: SIMS reject call | Done | None | |
| Area 2: Decide and reject in preparation | Done | Area 1 | |
| Area 3: Local SIMS test and documentation | Done | Area 2 | `V-6` passed against a local Authority Service on 2026-12-17 |

## Definition Of Done

- [x] `PH2-AC-1`, `PH2-AC-2`, `PH2-AC-4`, `PH2-AC-5`: `V-1`–`V-3` pass.
- [x] `PH2-AC-3`: `V-3` case 4 and `V-4` pass, with the existing pending-confirmation tests unchanged.
- [x] `PH2-AC-6`: `V-6` passed against a local Authority Service at `v2.1.0` or later (not skipped), and the run is recorded in this plan with date and Authority Service version.
- [x] `V-5` shows no new failures; `V-7` passes; README and diagram match the shipped behavior.
- [x] This plan's checkboxes and Progress Tracker are updated. The phase plan has no status field for Phase 2, so it is unchanged.
- [x] If the repository differs from the findings above, stop and report the difference instead of changing the design. No difference needed a design change; the deviations are listed in the Implementation Record.

## Risks And Open Questions

- **The UI reuses the rejected `run_id`.** `projectRequestForAttempt` keeps the `run_id` after a failed run. After a reject, the next validation or dispatch from the UI replays the rejected `run_id`, and SIMS answers `409`. The adapter reports this as `SIMS rejected the batch (HTTP 409)` and every row is blocked. The operator gets a new `run_id` by resetting the form or changing the submission context. The result text says a new `run_id` is needed. Recommended follow-up, outside this phase: reset the attempt in the store when a result contains the rejected message, or when a later API field reports it. It does not block this phase, because no set is left `proposed`.
- **Validation can now use up IDs.** Validation calls SIMS resolve, as today. A validation run that fails for a reason confirming would not fix now rejects its set and uses up the IDs it minted. Phase 1 keeps such failures rare.
- **Exceptions reach the user as server errors.** The reject outcome for an exception is in the exception note and a warning log line, not in an API field. This meets `PH2-AC-1` as far as an exception has a result. Changing how the endpoint reports exceptions is out of scope.
- **Classification uses projection as if confirmed.** A diagnostic that remains after projection with `assignments_if_confirmed` would also appear on the rerun after a confirm, so confirming cannot fix it. Rows that are blocked for other reasons and produce no projection diagnostic keep the set; for example, a bridge row without a public ID. That follows "when unsure, keep the set".
- **Pending confirmation can hide collision failures.** With blocked rows, dispatch stops before collision checks. A collision is found on the rerun after the confirm, when the set is `confirmed` and is not rejected. The proposal accepts this.
- No open questions.

## Implementation Record

Executed 2026-12-17 on branch `dev` at `ee08c7ba` (Phase 1 merged), changes uncommitted. The repository matched the verified basis.

| ID | Command | Result |
|---|---|---|
| `V-1` | `uv run pytest backend/tests/test_sims_client.py backend/tests/ingesters/test_sead_change_request_runtime.py -o addopts="-n auto"` | 41 passed, 2 skipped (3 new client tests, 1 new adapter test) |
| `V-2` | `uv run pytest backend/tests/ingesters/test_sead_change_request_orchestration.py backend/tests/ingesters/test_sead_change_request_binding_set_rejection.py -o addopts="-n auto"` | 50 passed |
| `V-3` | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py -k RejectAbandonedBindingSet -o addopts="-n auto"` | 21 passed |
| `V-4` | `uv run pytest backend/tests/ingesters backend/tests/test_sims_client.py backend/tests/services/test_project_ingester_service.py -o addopts="-n auto"` | 606 passed, 22 skipped. No existing expectation changed |
| `V-5` | `uv run pytest tests ...` and `uv run pytest backend/tests ...` | Core: 2684 passed, 1 skipped. Backend: 3685 passed, 40 skipped, 0 failed |
| `V-6` | `uv run pytest backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py -o addopts="" -rs` with `SEAD_DISPOSABLE_POSTGRES_*` and `SIMS_REJECT_E2E_*` set | 1 passed (not skipped), 2026-12-17. Authority Service checkout `78f97d2` (contained in tag `v2.1.0`) on loopback port 8031, disposable PostgreSQL 18 podman container `sead-sims-reject-e2e`. The service log shows two `POST /identity/resolve` and two `POST /identity/binding-sets/{uuid}/reject`, both 200. Afterwards `sead_identity.binding_sets` holds 2 sets, both `rejected`. |
| `V-7` | `make lint` | Passed (pylint 10.00/10) |

Deviations:

- `V-3` case (1) (exception) is parametrized over the three entry points and raises `RuntimeError` with the reject message in `__notes__`, as planned.
- In case (6)/(7) with `validate_first=False`, the result is the direct-FK failure plus the failed-reject message. The "must be confirmed" text and the pending report appear only in validation, because `check_ingestion_preconditions` returns the direct-FK failure before the blocked-rows failure, as it does today. With `validate_first=True`, no pending report is returned, as today.
- Rejected-or-failed detection in `prepare_change_request` compares the returned message prefix, because the plan fixes `reject_binding_set` to return only the message text.

Acceptance criteria with implementation and validation evidence: `PH2-AC-1` to `PH2-AC-6`.

Setup note for `V-6`: the helper `scripts/verify_sims_identity_candidates.sh setup` stopped at the dump restore, because the dump's indexes call `authority.immutable_unaccent` before the Authority schema is installed and the helper restores with `--exit-on-error`. The restore was run without that flag, and the remaining helper steps were run by hand. The default `config/identity_policy.yml` already had `feature_type` with `allocate_new: true` and `auto_confirm: false`.
