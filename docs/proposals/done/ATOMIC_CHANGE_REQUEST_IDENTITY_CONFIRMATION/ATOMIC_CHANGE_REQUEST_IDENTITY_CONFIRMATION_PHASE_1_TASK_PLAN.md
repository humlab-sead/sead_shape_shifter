# Phase 1 Task Plan: Confirm Change Request Identities After Dispatch Checks

## Phase Summary

**Readiness:** Validated for implementation. Applying the SIMS policy has a separate rollout gate.

Implement [Phase 1 of the delivery plan](./ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION_PHASE_PLAN.md#phase-1-move-confirmation-to-dispatch-and-switch-the-sims-policy) for the [approved proposal](./ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION.md). Dispatch confirms a proposed Binding Set after writing the complete package under a temporary name. Validate checks the same proposed IDs, then rejects the set. Reconciliation remains the only review.

Shape Shifter must be deployed before SIMS stops auto-confirming the five affected types. Check other clients before applying the policy: any client that relies on auto-confirmation must be able to confirm its own sets.

1. [ ] `PH1-AC-1` (`P-AC-1`): Dispatch packages an approved batch, including a shared type such as `method`, in one run without manual confirmation.
2. [ ] `PH1-AC-2` (`P-AC-2`): Dispatch passes its checks and writes all package files before confirming. It records the Change Request name if supplied and only then publishes the final package. It does not reconfirm a set that SIMS returned as confirmed.
3. [ ] `PH1-AC-3` (`P-AC-3`): A failure before confirmation attempts rejection and removes the run folder. The original error is retained; a failed rejection names the set. A fresh UI run for rows with a leftover proposed set stops and names it for manual rejection.
4. [ ] `PH1-AC-4` (`P-AC-4`): Failure after confirmation, including a lost confirm response, publishes no package and leaves confirmed IDs intact. Dispatch retries with the same source keys reuse those IDs and insert rows not yet in SEAD.
5. [ ] `PH1-AC-5` (`P-AC-5`): Validate rejects the proposed set after checks pass or fail. It confirms nothing and publishes no package. If rejection fails, the validation fails and names the set.
6. [ ] `PH1-AC-6` (`P-AC-2`, `P-AC-5`): All five types have `auto_confirm: false` after the Shape Shifter update is deployed. A fresh batch containing only affected types returns a proposed set.

## Repository Findings

**Repository basis:** 2026-12-22. Shape Shifter `dev` at `dec8105f`; Authority Service `create-change-pr-update` at `e8835b5`. Used the working-copy proposal marked **Approved** and the untracked phase plan. The phase plan's reference to an **Implemented** proposal is stale; it does not imply the behavior has shipped. Source determined the baseline.

| Evidence | Finding | Planning implication |
| --- | --- | --- |
| [orchestration.py](../../../../ingesters/sead_change_request/orchestration.py#L313), [preparation.py](../../../../ingesters/sead_change_request/preparation.py#L199) | Orchestration blocks SIMS assignments for all non-confirmed sets. Preparation runs a second projection from `assignments_if_confirmed` to decide whether certain failures warrant rejection. | Use proposed assignments directly without pretending the set is confirmed. Remove the second projection and normal manual-confirmation branch; keep the actual state and genuine row blockers. |
| [ingester.py](../../../../ingesters/sead_change_request/ingester.py#L292), [result_builders.py](../../../../ingesters/sead_change_request/result_builders.py#L12) | Both entry points share preparation. Only Dispatch checks target collisions and renders SQL today. Validation treats all `binding_set_diagnostics` as errors. | Share the package checks, including checks done during rendering, without making Validate a writer or treating successful rejection as a validation error. |
| [ingester.py](../../../../ingesters/sead_change_request/ingester.py#L387), [artifact_writer.py](../../../../ingesters/sead_change_request/artifact_writer.py#L30), [sql_builder.py](../../../../ingesters/sead_change_request/sql_builder.py#L400) | Dispatch reserves an exclusive run folder, associates the CR name before writing, and writes directly under the final name. `change_request_associated` is response metadata, not a manifest field. | Write a temporary sibling of the final bundle directory. Keep canonical names inside it and publish once. Preserve the result and manifest formats. |
| [ingester_runtime.py](../../../../backend/app/services/ingester_runtime.py#L345), [sims_client.py](../../../../backend/app/clients/sims_client.py#L146); Authority Service `src/identity/service.py::confirm_binding_set` | The adapter already confirms and rejects, returning lifecycle states. SIMS confirmation checks the set state, not the entity subtype. Association requires a confirmed set. | No new SIMS API or backend model. Check the returned state and use the UUID reported by SIMS for the run. |
| Authority Service `src/identity/service.py::resolve_batch`, `_reuse_confirmed_bindings`; [ingester.ts](../../../../frontend/src/stores/ingester.ts#L80) | An explicit identical run ID replays its set with the current state. A fresh run ID hits the unresolved-proposal conflict, which includes the set UUID. For confirmed bindings, a fresh run matches the same IDs. The UI currently keeps its attempt ID after failures. | Confirmed decision: give each new real UI action a fresh ID after the previous one used its ID. Keep explicit API replay unchanged. Do not retry a conflict on a fresh UI ID. |
| [project_ingester_service.py](../../../../backend/app/services/project_ingester_service.py#L122), [ingesters.py](../../../../backend/app/api/v1/endpoints/ingesters.py#L52), [change_request_dry_run.py](../../../../backend/app/services/change_request_dry_run.py#L142) | Saved-project endpoints return structured results. An uncaught exception becomes a generic HTTP error; an exception note alone is not shown to the user. Dry run uses an in-process transport and returns simulated confirmed sets. | Put actionable failures in existing result fields. Preserve route authorization and simulated request and package output; dry run must not call confirm or reject. |
| Authority Service `config/identity_policy.yml`; `docs/SIMS/OPERATIONS.md` | Only `sample_group`, `sample`, `dataset`, `submission`, and `site` currently auto-confirm. A deployment can use a mounted or overridden policy independent of the image. | Change only those five settings in the tracked file, then verify the effective policy in the cutover environment. |

## Scope

- **In:** Shape Shifter Change Request checks and lifecycle calls, package publication and cleanup, UI run IDs and directly related help, the five Authority Service policy settings, and focused and disposable-service tests.
- **Out:** SIMS code or schema changes, reconciliation or resubmission rules, endpoint authorization, new API fields, dry-run changes, persistent recovery, and deployment of generated Change Requests.

## Work Breakdown

### Area 1: Use proposed IDs for checks and close the set in the right action

**Objective:** Validate and Dispatch check the same IDs; only Dispatch can confirm.

**Affected code:** `ingesters/sead_change_request/{orchestration,preparation,binding_set_rejection,result_builders,ingester}.py`.

**Dependencies:** Existing SIMS lifecycle endpoints and approved reconciliation inputs.

- [x] `T1.1` **Change:** Pass usable proposed IDs through the ordinary preparation path.
  - **Target:** `orchestration.py::orchestrate_identity_assignments`, `IdentityOrchestrationResult`; `preparation.py::prepare_change_request`, `_project_as_if_confirmed`; `binding_set_rejection.py::confirming_cannot_fix`.
  - **Current → required:** Replace blanket blocking and speculative reprojection with one projection using the returned proposed assignments, including matched references and grouped rows. Keep the real SIMS UUID and lifecycle state separate from row assignments.
  - **Implementation:** Remove the `assignments_if_confirmed` copy and its now-unused second projection. Pass only usable assignments from a proposed or confirmed set. Missing IDs/UUIDs required for tracked rows, an approved ID mismatch, an unknown or rejected set, and existing input/FK diagnostics must still block.
  - **Constraints:** Preserve the confirmed matched-row lookup: reference the row if present in SEAD, insert it with its existing SIMS ID and tracked UUID otherwise. Never confirm in preparation.
  - **Validation:** `V-1`: replace proposed-set blocking tests in `test_sead_change_request_orchestration.py`; cover valid group/reference assignments, malformed outcomes, unavailable state, and unchanged confirmed behavior.
- [x] `T1.2` **Change:** Make Validate use the same package checks and reject its proposed set once.
  - **Target:** `ingester.py::_validate_bundle`, `_ingest_resolved`, `_build_change_package`; `preparation.py::prepare_change_request`, `_reject_after_exception`; `binding_set_rejection.py::reject_binding_set`; `result_builders.py::build_validation_result`, `check_ingestion_preconditions`.
  - **Current → required:** Share check and in-memory render logic from Dispatch so Validate can find target collisions and render-time data errors. Standalone Validate must not reserve a run folder, write a package, confirm, or associate a name. Dispatch's `validate_first=True` must use checks only, not the standalone Validate finalizer.
  - **Implementation:** Let preparation clean up exceptions before it can return a set (including `BindingSetRunInterrupted`); the entry point owns cleanup after preparation returns. Reject exactly once on each applicable path. Check that a successful rejection actually returns `rejected`. Report a successful Validate cleanup as information, not an error. A failed rejection must make the result invalid and include the UUID and reason, while preserving any original diagnostics. Return actionable errors via the existing `ValidationResult.errors` and `IngestionResult.error_details`; do not rely on exception notes alone. Log unexpected exceptions with their cause.
  - **Constraints:** Reject only a known proposed set. Leave confirmed/no-set requests and dry-run transport behavior intact. Preserve other blocking diagnostics and the `run_id_conflict` field. Do not remove the public optional pending-confirmation fields as part of this work; no ordinary proposed run should set them.
  - **Validation:** `V-1`, `V-3`: adapt `TestRejectAbandonedBindingSet`, the proposed Validate case, and the tracked-UUID case that currently expects pending confirmation in `test_sead_change_request_ingester.py`. Cover passing checks, projection/FK/collision/render failures, failure during preparation, and failed rejection after both passing and failing checks. In `test_sead_change_request_binding_set_rejection.py`, adapt `RecordingClient` to check successful, exceptional, and unexpected-state reject responses; remove the retired `confirming_cannot_fix` cases.

**Completion evidence:** A proposed parent/child batch is checked once. Passing Validate returns valid after one rejection, and a real check failure remains visible regardless of cleanup outcome.

### Area 2: Publish only after confirmation succeeds

**Objective:** Final package files and a success response are available only after SIMS and file operations complete.

**Affected code:** `ingesters/sead_change_request/{ingester,artifact_writer,binding_set_rejection}.py`.

**Dependencies:** `T1.1`, `T1.2`.

- [x] `T2.1` **Change:** Write the complete bundle to a temporary directory and publish it by renaming it.
  - **Target:** `artifact_writer.py::reserve_run_folder`, `write_artifact_bundle`; `ingester.py::_ingest_bundle`, `_ingest_resolved`.
  - **Current → required:** Keep exclusive run-folder reservation before SIMS calls, but stage proposed-set output under a temporary name inside that folder. Use the same resolved bundle name for SQL filenames, sidecar paths, and manifest content.
  - **Implementation:** Rename within the reserved folder after confirmation and optional name association. Do not overwrite a pre-existing final path. Return the final `output_path` and preserve metadata, including `change_request_associated` in successful responses when applicable. On failure, remove only the folder this invocation reserved; report/log a cleanup error instead of ignoring it.
  - **Constraints:** Preserve path containment, collision protection, all three deploy strategies, and output for already-confirmed and simulated dry-run sets.
  - **Validation:** `V-1`: extend `test_sead_change_request_artifact_writer.py` with temporary sibling, canonical internal paths, and destination collision cases using `tmp_path`; retain the path-containment and existing-folder tests. Check `copy_csv` sidecars as well as SQL and manifest.
- [x] `T2.2` **Change:** Confirm after staging, and preserve the correct state on failure.
  - **Target:** `ingester.py::_ingest_resolved`, `_ingest_bundle`; reuse `binding_set_rejection.py::reject_binding_set` and `SeadChangeRequestSimsAdapter.confirm_binding_set` / `associate_change_request`.
  - **Current → required:** A successful proposed run passes checks, writes the temporary bundle, requires a `confirmed` response, optionally associates the CR name, and publishes. Skip the confirm call when SIMS returns confirmed from resolve. Do not attach the CR name to a different or unconfirmed set.
  - **Implementation:** For a failure before successful confirmation, including a confirm call that raises or fails to confirm, attempt one reject against the known proposal. Preserve the original failure and include any rejection diagnostic. If the confirm response was lost after SIMS committed, rejection is refused; report the failed Dispatch, retain the UUID and do not publish. Use the returned reason when rejection is refused; do not instruct the operator to reject a set SIMS reports as confirmed. After known confirmation, never try to reject on an association or rename error. Reuse confirmed IDs on a new Dispatch; don't add recovery storage.
  - **Constraints:** Use existing result fields; failure has no final output path or success result. Do not reinterpret the success of a later state lookup as success of the failed run.
  - **Validation:** `V-1`, `V-3`: extend `FakeSimsClient` and the `TestSeadChangeRequestIngesterIngest` / `TestSubmissionAfterEarlierAttempt` cases in `test_sead_change_request_ingester.py`. Assert ordering and file presence at confirm time, then inject check/render/write/confirm/associate/rename errors. Include a lost confirm response followed by reject refusal and retry, and a separate failed reject that leaves a proposal.

**Completion evidence:** Tests observe `checks → complete temporary bundle → confirm → optional association → final bundle`, with no final bundle on any injected failure.

### Area 3: Start new UI attempts and describe recovery

**Objective:** A new operator action cannot accidentally replay a leftover proposal.

**Affected code:** `frontend/src/stores/ingester.ts`, `frontend/src/components/ingester/IngesterForm.vue`, `ingesters/sead_change_request/README.md`, `docs/USER_GUIDE.md`.

**Dependencies:** `T1.2`, `T2.2` for final result and recovery behavior; store changes can use mocked results.

- [x] `T3.1` **Change:** Consume the UI's attempt ID when a real Validate or Dispatch is sent.
  - **Target:** `ingester.ts::projectRequestForAttempt`, `sendProjectAttempt`, `validateProject`, `ingestProject`, `dryRunProject`.
  - **Current → required:** A later real UI action uses a fresh ID after success, a structured failure, or a lost request/response. A successful Validate also consumes its ID because its set may now be rejected.
  - **Implementation:** Take the ID for one real request and retire it when sent. Keep the source keys and submission details unchanged. Do not automatically resend a fresh ID on HTTP 409; show the original conflict, including the leftover set UUID. Drop the UI's prior-send retry branch if it no longer has a caller. Dry run does not consume the next real ID. Leave `ProjectSubmissionOptions.run_id` and explicit API replay unchanged.
  - **Validation:** `V-2`, `V-3`: in `src/stores/__tests__/ingester.test.ts`, update `requestWithRunId` assertions for Validate→Dispatch, structured failures, network errors, fresh-ID conflicts, and dry run→Dispatch. Use the existing mocked API and deterministic UUIDs.
- [x] `T3.2` **Change:** Replace instructions to confirm manually with the two recovery paths.
  - **Target:** `IngesterForm.vue` Dispatch Timestamp help, `ingesters/sead_change_request/README.md` Preparation Workflow and Artifact Output, `docs/USER_GUIDE.md` Dispatch Tab.
  - **Implementation:** Describe automatic Dispatch confirmation and Validate rejection after cutover. Tell users to retry Dispatch for confirmed identities and to reject a named leftover proposal in SIMS before retrying. Keep timestamp guidance about rerunning the same submission, not manual confirmation. Leave optional compatibility fields and panels intact; normal results and proposed-set conflicts use the existing error/notice fields.
  - **Validation:** `V-2`, `V-6`: extend `src/components/ingester/__tests__/IngesterForm.test.ts` to show the set UUID from a structured failure without a prompt to confirm it. Verify guide and technical README descriptions against the final flow.

**Completion evidence:** After a failed or interrupted action, the next UI request contains a fresh run ID and displays the server's named conflict without trying to confirm the old set.

### Area 4: Verify real SIMS transitions and apply the policy in order

**Objective:** Prove ID reuse and the new policy with real SIMS, then apply the policy only after Shape Shifter is ready.

**Affected targets:** Authority Service `config/identity_policy.yml`; Shape Shifter `backend/tests/ingesters/test_sead_change_request_{reject,two_deliveries}_sims_integration.py`.

**Dependencies:** Areas 1–3 for the combined check. `V-1`–`V-4` and other-client compatibility for policy application.

- [x] `T4.1` **Change:** Turn off `auto_confirm` for exactly the five named types in the Authority Service checkout.
  - **Target:** `config/identity_policy.yml::entities`, in `sead_authority_service`.
  - **Implementation:** Set `sample_group`, `sample`, `dataset`, `submission`, and `site` to `false`. Keep binding, allocation, and UUID settings unchanged. Use the candidate policy in the disposable service; editing it in source does not authorize syncing it to a running deployment.
  - **Validation:** `V-4`: verify a five-entry diff and a clean repository policy check. `V-3`: a fresh batch containing only affected provider-owned types returns `proposed`, then Dispatch confirms it.
- [x] `T4.2` **Change:** Verify the real lifecycle and retries using existing loopback fixtures.
  - **Target:** `test_sead_change_request_two_deliveries_sims_integration.py::LocalEnvironment`, `RecordingSimsAdapter`; `test_sead_change_request_reject_sims_integration.py::test_rejected_run_lets_a_new_run_resolve_the_same_rows`.
  - **Implementation:** Extend the two-delivery fixture with a stable test scope/submission, explicit run IDs, and recording of set state and outcomes. Use an approved new site plus the derived submission for the main sequence. Use the fixture's provider-owned sample group/submission inputs, with required dependencies supplied as existing SEAD lookups, for the provider-only case; assert the actual SIMS request types. Inject a check failure before confirmation and a publication failure after confirmation in Shape Shifter, not in the live SIMS service. Leave the confirmed package unapplied when checking ID reuse. Use a separate source key for the interrupted/proposed case: leave a set with the real adapter, verify explicit same-ID resolve still replays it, then verify a fresh Dispatch stops and names it. Reject that leftover proposal during test cleanup.
  - **Constraints:** Update the older reject fixture's second-run assumption: if it initially gets `proposed`, a successful Dispatch now confirms it. Do not leave a manual reject at the end for a confirmed set. Keep loopback guards and skip-on-missing-config; a skip is not a validation pass.
  - **Validation:** `V-3`: assert the exact state, package absence/presence, UUID and aggregate-ID reuse, and whether the retry emits the expected insert.
- [ ] `T4.3` **Change:** Verify the applied policy and combined workflow after rollout.
  - **Target:** Effective policy for the approved SIMS cutover environment; follow Authority Service `docs/OPERATIONS.md` and `docs/SIMS/OPERATIONS.md`.
  - **Implementation:** The policy has been applied (per user report). Record the Shape Shifter version deployed before the policy change and confirm the affected SIMS instance's other clients are compatible or do not depend on auto-confirmation. Verify the effective policy and exercise the combined workflow in the approved staging environment. Do not roll Shape Shifter back to the old workflow while the five switches are off; restore the prior policy first if that rollback is necessary.
  - **Validation:** `V-5`: record the deployment order and observed settings, and check staging Validate and Dispatch using approved test data. No shared production imports are part of this task.
  - **Status:** Remains open until deployment order, other-client compatibility, effective settings, and staging results are recorded.

**Completion evidence:** The disposable run proves actual set transitions and ID reuse, and the cutover record shows Shape Shifter was updated before the five settings took effect.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
| --- | --- | --- | --- |
| `PH1-AC-1` | `T1.1`, `T2.1`, `T2.2`, `T4.2` | `V-1`, `V-3` | One Dispatch with approved shared metadata returns a final package. |
| `PH1-AC-2` | `T1.2`, `T2.1`, `T2.2` | `V-1`, `V-3` | All files exist under the temporary name at confirm time; optional association succeeds before rename; confirmed sets are not reconfirmed. |
| `PH1-AC-3` | `T1.2`, `T2.1`, `T2.2`, `T3.1`, `T3.2`, `T4.2` | `V-1`, `V-2`, `V-3` | Rejected set and no output after failure, or named leftover set on failed rejection/interruption. |
| `PH1-AC-4` | `T1.1`, `T2.2`, `T3.1`, `T4.2` | `V-1`, `V-2`, `V-3` | Confirmed state survives; new run emits the same IDs for rows not yet in SEAD. |
| `PH1-AC-5` | `T1.2`, `T3.1`, `T4.1`, `T4.2` | `V-1`, `V-2`, `V-3`, `V-5` | Validate confirms nothing, writes no package, and rejects or names the set. |
| `PH1-AC-6` | `T4.1`, `T4.2`, `T4.3` | `V-3`, `V-4`, `V-5` | Provider-only resolve returns proposed; rollout record and effective capabilities show the five switches off in order. |

## Validation and Testing

Run Shape Shifter commands from its root except where stated. Baseline results are for the existing behavior, not evidence that the new criteria pass.

| ID | Check | Command or method | Expected result after implementation | Baseline |
| --- | --- | --- | --- | --- |
| `V-1` | Backend lifecycle and regressions (`VM-1`) | `PYTHONDONTWRITEBYTECODE=1 uv run --no-sync pytest -o addopts='' -q -p no:cacheprovider -m 'not integration' backend/tests/ingesters/test_sead_change_request_*.py backend/tests/api/test_project_ingester_routes.py backend/tests/services/test_{project_ingester_service,change_request_dry_run}.py` | Cases in Areas 1–2 pass; route authorization, dry run, target-ID and artifact behavior remain compatible. | Pass: 821 tests, 51 deselected. |
| `V-2` | UI retry and messaging (`VM-1`) | From `frontend/`: `pnpm test:run --cache=false src/stores/__tests__/ingester.test.ts src/components/ingester/__tests__/IngesterForm.test.ts`; `pnpm exec vue-tsc --noEmit --incremental false` | Fresh real-action IDs, no automatic replay, diagnostics visible, and types check. | Pass: 35 tests and type check. |
| `V-3` | Disposable SIMS and SEAD (`VM-2`) | `uv run pytest -n 0 -m integration backend/tests/ingesters/test_sead_change_request_{two_deliveries,reject}_sims_integration.py`. Use the loopback fixtures' setup and environment variables as described below. | The state/file/ID assertions in `T4.2` pass with no skips; provider-only batch is proposed and Dispatch confirms it. | Not run: needs a disposable database, local service, and candidate policy. |
| `V-4` | Authority Service candidate policy (`VM-2`) | From `sead_authority_service`: `uv run --no-sync python -m src.scripts.check_identity_policy`. Review `git diff -- config/identity_policy.yml` against the pre-change version (or compare revisions if already committed). | No checker findings; only the five booleans change. | Pass: checker reported no findings against the existing policy. All five switches were `true`. |
| `V-5` | Cutover verification (`VM-2`) | Verify deployed Shape Shifter version first. On the designated Authority Service, inspect `GET /identity/capabilities`: require each of the five `entity_type` entries to report `auto_confirm: false`. Use the Dispatch tab in staging for an approved Validate→Dispatch run and compare the two Binding Set states. | Capability output and version record confirm the order. Validate rejects; Dispatch confirms and returns a final bundle without a manual confirmation step. | Not run: policy application is reported, but deployment order, client compatibility, effective settings, and staging behavior are not recorded. |
| `V-6` | Quality and docs | `make check-doc-links check-layer-imports`; run `uv run ruff check` on changed Python files, and `pnpm exec eslint` on changed frontend files from `frontend/` (without `--fix`). | Links/import boundaries and changed-file lint pass. | Link and layer checks passed. Changed-file lint not run during planning. |

For `V-3`, follow the setup in [the two-delivery fixture](../../../../backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py#L1): restore a disposable SEAD database built from `sead_change_control` v1.26.0 or later, seed the SIMS database and allocators with the documented state/backfill steps, and start a loopback Authority Service with a scratch `IDENTITY_POLICY_FILE`. Keep the fixture's `record_type` override and apply the five candidate settings. If running the reject fixture on the same instance, also follow [its setup](../../../../backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py#L1) for the `feature_type` allocator and caller scopes; choose non-overlapping test scope prefixes. Set `SEAD_DISPOSABLE_POSTGRES_*`, `SIMS_DELIVERY_E2E_*`, and `SIMS_REJECT_E2E_*` as required by the fixtures. Verify `GET /identity/capabilities` before running. These tests allocate permanent IDs and can leave rows; never point them at a shared database or service.

## Deliverables

All targets exist. Paths are relative to the Shape Shifter root unless named otherwise.

| Target | Tasks | Completion evidence |
| --- | --- | --- |
| `ingesters/sead_change_request/orchestration.py`, `preparation.py`, `binding_set_rejection.py`, `result_builders.py`, `ingester.py` (all in `ingesters/sead_change_request/`) | `T1.1`, `T1.2`, `T2.2` | Shared checks and structured lifecycle outcomes. |
| `ingesters/sead_change_request/artifact_writer.py` | `T2.1` | Temporary complete bundle, unchanged final layout. |
| `backend/tests/ingesters/test_sead_change_request_ingester.py`, `test_sead_change_request_orchestration.py`, `test_sead_change_request_binding_set_rejection.py`, `test_sead_change_request_artifact_writer.py` (all in `backend/tests/ingesters/`) | `T1.1`, `T1.2`, `T2.1`, `T2.2` | Focused lifecycle, ordering, recovery, and writer assertions. |
| `frontend/src/stores/ingester.ts`, `frontend/src/stores/__tests__/ingester.test.ts`, `frontend/src/components/ingester/IngesterForm.vue`, `frontend/src/components/ingester/__tests__/IngesterForm.test.ts` | `T3.1`, `T3.2` | New request IDs and correct task instructions and diagnostics. |
| `ingesters/sead_change_request/README.md`, `docs/USER_GUIDE.md` | `T3.2` | The documented workflow matches checks, confirmation, and retry behavior. |
| Authority Service `config/identity_policy.yml`; `backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py`, `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py` | `T4.1`, `T4.2` | Only five policy changes; passing disposable integration run. |
| This task plan | `T4.3` and all areas | Progress and exact validation results, including the version and effective policy at rollout. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| 1. Proposed IDs and shared checks | Done | Existing SIMS operations | T1.1 and T1.2 implemented; `V-1` passes. |
| 2. Package confirmation and publication | Done | Area 1 | T2.1 and T2.2 implemented; ordering and failure tests pass in `V-1`. |
| 3. Retry and help | Done | Area 2 result semantics for final validation | T3.1 and T3.2 implemented; `V-2` and `V-6` pass. |
| 4. SIMS verification and policy | In progress | Areas 1–3 for integration; compatibility and deployment gates for policy application | T4.1 policy change passes `V-4`; T4.2 passes `V-3` against a disposable Podman container and loopback Authority Service (7 passed, no skips); policy application is reported, but T4.3 cutover verification remains open. |

## Execution Record (2026-12-22)

- **Completed tasks:** `T1.1`, `T1.2`, `T2.1`, `T2.2`, `T3.1`, `T3.2`, `T4.1`, `T4.2`.
- **Incomplete tasks:** `T4.3` (policy application is reported; rollout order and cutover verification require deployment evidence and the approved staging environment).
- **Acceptance criteria supported by validation evidence:** `PH1-AC-1` through `PH1-AC-5` by `V-1`, `V-2`, and `V-3`; `PH1-AC-6` provider-only batch behavior by `V-3` and policy file state by `V-4`. Policy application is reported, but `V-5` cutover verification is not demonstrated.

### Validation Results

| ID | Result | Evidence |
| --- | --- | --- |
| `V-1` | Pass | `PYTHONDONTWRITEBYTECODE=1 uv run --no-sync pytest -o addopts='' -q -p no:cacheprovider -m 'not integration' backend/tests/ingesters/test_sead_change_request_*.py backend/tests/api/test_project_ingester_routes.py backend/tests/services/test_project_ingester_service.py backend/tests/services/test_change_request_dry_run.py` -> 837 passed, 54 deselected. Includes new ordering, lost-confirm, failed-reject, Validate collision/render, and dry-run cases. |
| `V-2` | Pass | From `frontend/`: `pnpm test:run --cache=false src/stores/__tests__/ingester.test.ts src/components/ingester/__tests__/IngesterForm.test.ts` -> 36 passed; `pnpm exec vue-tsc --noEmit --incremental false` -> no errors. |
| `V-3` | Pass | Disposable Podman container `sead-sims-atomic-e2e` (`postgis/postgis:18-3.6`, `127.0.0.1:55436`): SEAD schema built from `sead_change_control` `@2026.12` with `bin/deploy-staging --create-database --source-type empty --deploy-to-tag @2026.12`, Authority and SIMS schemas installed, `tests/identity/sql/make_state_s.sql` applied, and `python -m src.scripts.backfill_identities --execute` committed 269,524 identities, 0 findings. Loopback Authority Service `127.0.0.1:8018` used scratch policy with the five candidate `auto_confirm: false` settings plus the fixture `record_type` override; `/identity/capabilities` confirmed the settings. Command: `.venv/bin/python -m pytest -o addopts='' -q -n 0 -m integration backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py backend/tests/ingesters/test_sead_change_request_reject_sims_integration.py` -> 7 passed in 2.40s, no skips. Fixtures updated to record raw batches and use valid identifiers; the reject fixture target model now includes derived submission metadata. |
| `V-4` | Pass | From `sead_authority_service`: `uv run --no-sync python -m src.scripts.check_identity_policy` -> "No findings"; `git diff -- config/identity_policy.yml` shows only five `auto_confirm: true` to `false` changes for `sample_group`, `sample`, `dataset`, `submission`, and `site`. |
| `V-5` | Not run | No deployment or staging cutover was performed; effective deployed policy and version order are unverified. |
| `V-6` | Pass | `make check-doc-links check-layer-imports` -> links valid and no `src/` backend imports; `uv run --no-sync ruff check` on changed Python files -> all checks passed; `pnpm exec eslint` on changed frontend files -> no issues. |

### Deferred Work

- Complete `T4.3` and `V-5` cutover verification: record the deployed Shape Shifter version and other-client compatibility, verify the effective policy, and test Validate and Dispatch in staging.
- `Definition Of Done` items that depend on the cutover remain incomplete.

## Definition of Done

- [ ] The Phase 1 implementation and disposable-service checks have validation evidence. The staging cutover check `V-5` is carried by Phase 8 (`PH8-AC-5`/`VM-19`) in the [SEAD identity cutover phase plan](../../CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) and remains pending there.
- [ ] Dispatch returns only the final path on success; failed runs preserve the original diagnostic and report any SIMS or filesystem cleanup failure.
- [ ] Validate and dry run preserve their distinct contracts; already-confirmed sets, explicit API replay and the existing SEAD reference path still work.
- [ ] The docs, UI help and progress tracker match the delivered behavior. Record the deployed Shape Shifter version, effective five-type policy and staging Validate/Dispatch result under Phase 8 `VM-19`, not in this task plan.
- [ ] Record justified deviations and any deferred deployment as incomplete. If repository state conflicts with this plan, stop and report the difference rather than changing the design or scope.

## Risks and Open Questions

- Between deploying Shape Shifter and switching the policy, SIMS may still auto-confirm an all-enabled batch. Do not claim that Validate leaves no confirmed IDs in this interval.
- The filesystem rename and SIMS confirmation are separate operations. A failure between them can leave confirmed IDs without a package; a new Dispatch is the recovery. An interrupted run or a failed rejection can leave a proposal that requires manual rejection. Successful rejection can leave gaps in allocated IDs.
- The tracked policy contains other settings, including taxonomy operations whose deployment has prerequisites. Do not use a bulk config sync to ship these five changes if it would apply unrelated settings or bypass the backfill requirement in Authority Service operations guidance.
