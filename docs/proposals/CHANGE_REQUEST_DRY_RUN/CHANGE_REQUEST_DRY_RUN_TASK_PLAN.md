# Change Request Dry Run: Task Plan

Task plan for the approved proposal [Add A Dry Run For Change Request Creation](CHANGE_REQUEST_DRY_RUN.md). The feature is delivered in one phase, so there is no separate phase plan.

## Phase Summary

- **Goal:** A **Dry run** button creates a complete Change Request and a log of the SIMS requests in the project folder, without contacting SIMS.
- **Readiness:** **Validated.** Every target below was verified in the repository, and no open decision can change the implementation.
- **Dependencies:** None. [Issue #1029](https://github.com/humlab-sead/sead_shape_shifter/issues/1029) (Validate uses the stand-in) comes after this work and is not part of it.
- **Fixed decisions:** replace only the HTTP transport; placeholder IDs count down from `-1000000001`; one deploy file with an error right after `BEGIN`; a separate route; no changes to SIMS, Validate or Dispatch.
- **Handoff rule:** if the repository differs from a finding below in a way that changes a task, stop and report the difference. Do not invent a replacement design or broaden the scope.

Acceptance criteria are the proposal's own, with the same IDs. The proposal has the full text.

1. [x] `P-AC-1` No network request to SIMS, no writes to SEAD, no `nextval`.
2. [x] `P-AC-2` Recorded paths and bodies equal those of a normal run with the same SIMS answers; no headers in the file; an unknown request stops the run.
3. [x] `P-AC-3` Unique placeholder IDs from one counter; children refer to their parent's placeholder; approved existing IDs are kept.
4. [x] `P-AC-4` `identities.csv` has one row per identity in the resolve request.
5. [x] `P-AC-5` Each dry run has its own folder in the project, without `INGEST_OUTPUT_DIR`; a failed run that recorded a request keeps its request files and returns the path.
6. [x] `P-AC-6` The deploy file fails without changing rows or sequences, for every strategy; the response contains no SQL.
7. [x] `P-AC-7` Works for entity types not enabled in SIMS, including grouped rows.
8. [x] `P-AC-8` The result shows the path, simulated new identities per entity, that SIMS was not contacted, and which SIMS checks were not made.
9. [x] `P-AC-9` Validate and Dispatch behave as before.
10. [x] `P-AC-10` No SEAD lookup contains a placeholder; other lookups still run; skipped ones are reported.

## Repository Findings

**Repository basis:** `dev` at `7eae310e`, planned 2026-12-20. Only this plan, the proposal and its index row were uncommitted.

| Evidence | Finding | Planning implication |
|---|---|---|
| `backend/app/clients/sims_client.py::SimsClient._get_client` | Creates `httpx.AsyncClient(timeout=...)`. `resolve` and `register_scope_contracts` leave out optional fields in different ways. | Add an optional `transport` argument and record the request below this class. |
| `httpx` 0.28.1, `AsyncClient.__init__` | Proxy settings from the environment are ignored when a transport is given. | A custom transport cannot be bypassed by proxy variables. |
| `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter` | Builds every SIMS request. `resolve_batch` catches only `httpx.HTTPStatusError`. | No adapter change. Other errors raised by the stand-in stop the run. |
| `ingester_runtime.py::inject_ingester_runtime_dependencies`, `inject_ingester_database_dependencies` | Build the adapter and the SEAD checker. Service tests replace both functions with three-argument stubs. | Keep both signatures. Add a separate function that swaps the dependencies for a dry run. |
| `ingester_runtime.py::SeadChangeRequestTargetCollisionChecker` | Methods used by the ingester: `target_id_exists`, `target_id_column_type`, `row_exists`, `reserve_database_id` (calls `nextval`). | The wrapper implements these four. |
| `ingesters/sead_change_request/preparation.py::prepare_change_request` | Passes the same `collision_checker` as sequence reserver, lookup and foreign-key checker. | Wrapping this one object covers every SEAD call; the ingester's check code stays unchanged. |
| `ingesters/sead_change_request/capability_preflight.py::preflight_capabilities` | Needs an entry per entity type, and `shared_identity_requests` for grouped rows. | The stand-in gets its entity types from the target model. |
| `ingesters/sead_change_request/orchestration.py::orchestrate_identity_assignments` | Blocks new rows without a tracked identity UUID. Grouped children come after their parents and refer to them by position. | Always return a UUID. Copy the outcome at the given position for shared rows. |
| `ingesters/sead_change_request/sql_builder.py` | All three strategies pass a body that starts with `BEGIN;` to `_build_deploy_artifact_payload`, with the `SubmissionContext`. | Add the error and the manifest flag there, in one place. |
| `ingesters/sead_change_request/artifact_writer.py::write_artifact_bundle` | Writes the SQL files, `manifest.json` and data files. Does not write `statements`. | The single-statement risk is only in the API response. |
| `ingesters/sead_change_request/ingester.py::_ingest_bundle` | Reserves a run folder under `output_folder` and removes only that folder on failure. | Request files one level up survive a failure. |
| `backend/app/services/project_ingester_service.py::ingest_project_tables`, `_create_trusted_config` | One method loads, normalizes, checks expectations and runs the ingester. The config step requires `INGEST_OUTPUT_DIR`. | Extract the shared steps and make the output folder an argument. |
| `backend/app/models/ingester.py::IngestResponse` | Has a `deploy_artifact` field that holds the SQL and `statements`. | Use a separate response model without that field. |
| `frontend/src/stores/ingester.ts::ingestProject` | Calls `resetProjectAttempt()` after success, which ends the current run ID. | A dry run must not do this; the ID is still unused in SIMS. |
| `backend/tests/ingesters/test_sead_change_request_deploy_guards_postgres.py` | Runs generated deploy files with `psql` for all three strategies against a disposable database. | Add the dry-run deploy tests here. |

## Scope

**In scope:** the stand-in, the SEAD checker wrapper, the deploy protection, the service method, route, response model and saved files, the button and result, tests and documentation.

**Out of scope:** everything under Non-Goals in the proposal, and the README statement that Validate never calls `nextval` (handled with #1029).

## Work Breakdown

### Area 1: Stand-in For SIMS

**Objective:** The real client and adapter can run a whole batch against an in-process stand-in that records each request.

**Affected code:** `backend/app/clients/sims_client.py`; `backend/app/services/change_request_dry_run.py` (`NEW`).

**Dependencies:** None.

- [x] `T1.1` **Change:** Let `SimsClient` accept a transport.
  - **Target:** `SimsClient.__init__`, `SimsClient._get_client`.
  - **Current → required:** Always uses the default transport → accepts keyword `transport: httpx.AsyncBaseTransport | None = None` and passes it to `httpx.AsyncClient`.
  - **Constraints:** `None` keeps today's behavior.
  - **Validation:** `V-1`.
- [x] `T1.2` **Change:** Add the placeholder counter.
  - **Target:** `change_request_dry_run.py::PlaceholderIds` (`NEW`).
  - **Implementation:** `next_id()` returns `-1000000001`, then counts down. `is_placeholder(value)` is true only for an integer this object has issued, including NumPy integers; it is false for nulls, booleans and text.
  - **Validation:** `V-1`.
- [x] `T1.3` **Change:** Add the recording transport.
  - **Target:** `change_request_dry_run.py::SimsDryRunTransport` (`NEW`, an `httpx.AsyncBaseTransport`).
  - **Implementation:** Takes the target model's entity names and a `PlaceholderIds`. Reads the request body, picks the answer by method and path, builds it with the models in `backend/app/models/sims.py`, and appends method, path, body and answer to `exchanges`. Answers:
    - `GET /identity/capabilities`: one entry per entity name with `allocate_new`, `bind_existing` and `auto_confirm` true, and `shared_identity_requests` true.
    - `POST /identity/scope-contracts`: the submitted lists with state `created`.
    - `POST /identity/resolve`: one outcome per request, in order, and a `confirmed` Binding Set. An approved ID is returned as outcome `matched`. A shared row copies the outcome at its `shares_identity_with` position. Any other row is `new`; a repeated entity type and business key gets the same ID again.
    - `GET /identity/binding-sets/{uuid}` and `POST .../change-request`: the same `confirmed` Binding Set.
    - Anything else: raise `UnexpectedSimsRequestError` (`NEW`) with the method and path.
  - **Constraints:** Never store headers. One object per dry run.
  - **Validation:** `V-1`.

**Completion evidence:** `SeadChangeRequestSimsAdapter.resolve_batch` runs through the real `SimsClient` and returns placeholders, and `exchanges` holds the exact bodies.

### Area 2: SEAD Checks

**Objective:** Lookups with real values reach SEAD; lookups with placeholders and `nextval` do not.

**Affected code:** `change_request_dry_run.py`; `backend/app/services/ingester_runtime.py`.

**Dependencies:** Area 1.

- [x] `T2.1` **Change:** Add the checker wrapper.
  - **Target:** `change_request_dry_run.py::DryRunTargetChecker` (`NEW`).
  - **Implementation:** Wraps the real checker and shares the `PlaceholderIds`. `target_id_exists` and `row_exists` return `False` and add one to `skipped_checks[table_name]` when the ID or any filter value is a placeholder; otherwise they call the real checker. `target_id_column_type` is passed through. `reserve_database_id` returns `next_id()`.
  - **Validation:** `V-1`.
- [x] `T2.2` **Change:** Add the dependency swap.
  - **Target:** `ingester_runtime.py::use_dry_run_dependencies` (`NEW`) and a shared private function that builds the adapter.
  - **Current → required:** `inject_ingester_runtime_dependencies` builds the adapter inline → both functions use the shared one. The new function returns a copy of `extra` with `sims_client` built on the stand-in transport, `collision_checker` wrapped, and `dry_run` set to true.
  - **Constraints:** Do not change the signatures or results of the two existing inject functions. Do not mutate the input.
  - **Validation:** `V-1`, `V-2`.

**Completion evidence:** A recording checker sees only real values, and its `reserve_database_id` is never called.

### Area 3: Protection Against Deployment

**Objective:** A dry-run deploy file always fails, and its manifest is marked.

**Affected code:** `ingesters/sead_change_request/contracts.py`, `input_resolution.py`, `sql_builder.py`.

**Dependencies:** None.

- [x] `T3.1` **Change:** Carry the dry-run flag to the SQL builder.
  - **Target:** `contracts.py::SubmissionContext` (`dry_run: bool = False`) and `input_resolution.py::resolve_inputs`.
  - **Implementation:** Set the field only from `IngesterConfig.extra["dry_run"]`, not from the submission context data.
  - **Validation:** `V-1`.
- [x] `T3.2` **Change:** Block the deploy file and mark the manifest.
  - **Target:** `sql_builder.py::_build_deploy_artifact_payload`.
  - **Current → required:** The body is rendered as given → for a dry run, a `DO` block with `RAISE EXCEPTION` follows the first `BEGIN;`, saying that this is a dry run with placeholder IDs and must not be deployed. `metadata_artifact` gets `"dry_run": True`.
  - **Constraints:** Raise `ValueError` if a dry-run body does not start with `BEGIN;`. Output of a normal run stays identical, with no `dry_run` key.
  - **Validation:** `V-1`, `V-3`.

**Completion evidence:** `psql` fails with the dry-run message for all three strategies, and row counts and sequence values are unchanged.

### Area 4: Service, Files And Route

**Objective:** One authorized request runs the dry run, saves its files and returns a result without SQL.

**Affected code:** `project_ingester_service.py`, `change_request_dry_run.py`, `backend/app/models/ingester.py`, `backend/app/api/v1/endpoints/ingesters.py`.

**Dependencies:** Areas 1 to 3.

- [x] `T4.1` **Change:** Add the folder and file functions.
  - **Target:** `change_request_dry_run.py::reserve_dry_run_folder`, `write_request_files` (`NEW`).
  - **Implementation:** Create `<project folder>/output/dry-runs/<YYYYMMDDTHHMMSSZ>` with `exist_ok=False`; if it exists, try `-2`, `-3` and so on. Write `sims-requests.json` from `exchanges`, and `identities.csv` with columns `entity`, `business_key`, `id`, `kind` from the resolve requests. `kind` is `shared`, `existing` or `new`.
  - **Validation:** `V-1`.
- [x] `T4.2` **Change:** Add `DryRunResponse`.
  - **Target:** `backend/app/models/ingester.py` (`NEW` class).
  - **Implementation:** Fields: `success`, `message`, `output_path`, `error_details`, `scope_name`, `run_id`, `simulated_new_identities: dict[str, int]`, `skipped_sead_checks: dict[str, int]`, `sims_checks_not_made: list[str]`, `output_expectation_results`. There is no deploy artifact field.
  - **Constraints:** `simulated_new_identities` counts distinct SIMS identities of kind `new`. It leaves out IDs that would come from a SEAD sequence.
  - **Validation:** `V-1`.
- [x] `T4.3` **Change:** Add `ProjectIngesterService.dry_run_project_tables`.
  - **Target:** `project_ingester_service.py`.
  - **Current → required:** `ingest_project_tables` contains every step → move the steps before the ingester call to a private method used by both. `_create_trusted_config` gets an optional `output_folder`; `INGEST_OUTPUT_DIR` is required only without it.
  - **Implementation:**
    1. Find the project folder with `ProjectNameMapper.to_path` and `resolve_contained_path` under `PROJECTS_DIR`, from the authorized project name.
    2. Run the shared steps, then call `use_dry_run_dependencies`.
    3. Reserve the folder just before calling `ingest_tables`, and use it as `output_folder`.
    4. Afterwards, also on failure: write the request files if a request was recorded; otherwise remove the folder if it is empty.
    5. Return `output_path` as the timestamp folder whenever it was kept.
  - **Error behavior:** An unexpected exception from the ingester is logged with `logger.exception` and returned as a failed result with a general message and the path. Do not return the exception text.
  - **Constraints:** Existing `ingest_project_tables` tests pass unchanged.
  - **Validation:** `V-1`, `V-2`.
- [x] `T4.4` **Change:** Add the route.
  - **Target:** `endpoints/ingesters.py`, `POST /sead_change_request/from-project/dry-run`, placed before the `/{key}/...` routes; `docs/AUTHORIZATION_ROUTE_INVENTORY.md`.
  - **Implementation:** Same request model, `project_ingester_project_dependency` and error mapping as the ingest route. Add the row and name the route in the paragraph about the project routes.
  - **Validation:** `V-1`, `V-2`.

**Completion evidence:** A project executor gets a success result through the route, and the files are in the project folder.

### Area 5: Dry Run Button And Result

**Objective:** The user can start a dry run and see the result in the ingester form.

**Affected code:** `frontend/src/types/ingester.ts`, `frontend/src/api/ingester.ts`, `frontend/src/stores/ingester.ts`, `frontend/src/components/ingester/IngesterForm.vue`.

**Dependencies:** `T4.2`, `T4.4`.

- [x] `T5.1` **Change:** Add the type, API call and store action.
  - **Target:** `DryRunResponse`, `ingesterApi.dryRunProject`, store `dryRunResult`, `dryRunProject`, `clearDryRun` (all `NEW`).
  - **Implementation:** Follow `ingestProject`, but do not call `resetProjectAttempt()`.
  - **Validation:** `V-4`.
- [x] `T5.2` **Change:** Add the button and the result.
  - **Target:** `IngesterForm.vue`, between Validate and Dispatch, only when `isSeadChangeRequest`.
  - **Implementation:** Same disabled rule and form check as `handleIngest`. Show "SIMS was not contacted", **Simulated new identities** per entity, the checks not made, skipped SEAD checks per table and the folder path. On failure, show the error and the path when there is one. Dispatch and Reset clear the dry-run result.
  - **Constraints:** Do not show the deploy handoff text.
  - **Validation:** `V-4`.

**Completion evidence:** Component tests show the button, the request and both result states.

### Area 6: Documentation

**Objective:** Users and operators know what a dry run does, what it does not check, and where its files are.

**Dependencies:** Areas 1 to 5.

- [x] `T6.1` **Change:** Add a "Dry Run" section to `ingesters/sead_change_request/README.md`: the stand-in, placeholder IDs, skipped checks, files and the deploy error. **Validation:** `V-5`.
- [x] `T6.2` **Change:** Update Step 6 in `docs/USER_GUIDE.md` (when to use it and its limits) and `docs/OPERATIONS.md` (folder, manual cleanup, `INGEST_OUTPUT_DIR` not needed). **Validation:** `V-5`.
- [x] `T6.3` **Change:** Set the proposal and index status to implemented, with the date, and complete this plan's tracker. **Validation:** `V-5`.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `P-AC-1` | `T1.1`, `T1.3`, `T2.1`, `T2.2` | `V-1` | The default transport and the real `reserve_database_id` fail the test if called |
| `P-AC-2` | `T1.3`, `T4.1` | `V-1` | Equal paths and bodies in both runs; no token or header in the file; unknown request raises |
| `P-AC-3` | `T1.2`, `T1.3`, `T2.1` | `V-1` | Unique IDs across SIMS and sequence rows; child foreign key equals parent ID; approved ID unchanged |
| `P-AC-4` | `T4.1` | `V-1` | CSV rows match the resolve request for all three kinds |
| `P-AC-5` | `T4.1`, `T4.3` | `V-1` | Two folders for the same second; works without `INGEST_OUTPUT_DIR`; request files and path after a failure |
| `P-AC-6` | `T3.1`, `T3.2`, `T4.2` | `V-1`, `V-3` | `psql` fails, rows and sequences unchanged; no SQL in the response |
| `P-AC-7` | `T1.3` | `V-1` | Grouped rows complete without any SIMS configuration |
| `P-AC-8` | `T4.2`, `T4.3`, `T5.2` | `V-1`, `V-4` | All items in the response and on screen |
| `P-AC-9` | `T2.2`, `T3.2`, `T4.3` | `V-2` | Existing tests pass without changes to their expectations |
| `P-AC-10` | `T2.1`, `T4.3` | `V-1` | Recording checker gets only real values; skipped counts are in the response |

## Validation And Testing

Write each test before its code and see it fail for the expected reason. Run `V-1`, `V-2` and `V-4` at the same time; they do not depend on each other.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | New behavior | `uv run pytest backend/tests/services/test_change_request_dry_run.py backend/tests/services/test_project_ingester_service.py backend/tests/api/test_project_ingester_routes.py backend/tests/test_sims_client.py backend/tests/ingesters/test_sead_change_request_sql_builder.py -n 2` | `P-AC-1` to `P-AC-8`, `P-AC-10` | Pass | New tests: not run, they do not exist |
| `V-2` | Ingester, service, route and authorization regressions | `uv run pytest backend/tests/ingesters backend/tests/services/test_project_ingester_service.py backend/tests/api/test_project_ingester_routes.py backend/tests/api/test_ingesters.py backend/tests/test_sims_client.py backend/tests/authorization/test_route_authentication.py -n 4` | `P-AC-9` | Pass | Pass: 915 passed, 44 skipped (need a disposable database or SIMS) |
| `V-3` | Deploy files in PostgreSQL | Start a database: `docker run --rm -d --name dry-run-pg -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55432:5432 postgres:17-alpine`. Set `SEAD_DISPOSABLE_POSTGRES_HOST=127.0.0.1`, `_PORT=55432`, `_DB=postgres`, `_USER=postgres`. Run `uv run pytest backend/tests/ingesters/test_sead_change_request_deploy_guards_postgres.py -v`. Stop it: `docker stop dry-run-pg`. | `P-AC-6` | Pass, none skipped | Not run: the planning account has no Docker access |
| `V-4` | Frontend | In `frontend/`: `pnpm exec vitest run ingester Ingester`, `pnpm exec vue-tsc --noEmit`, `pnpm exec eslint src/components/ingester src/stores/ingester.ts src/api/ingester.ts src/types/ingester.ts` | `P-AC-8` | Pass | Pass: 26 tests; type check and lint clean |
| `V-5` | Full suites, lint and links | `uv run pytest tests backend/tests -n auto`, `pnpm test:run` in `frontend/`, `make lint` | Definition of done | Pass | Not run during planning |

Planned tests:

- `backend/tests/services/test_change_request_dry_run.py` (`NEW`): the counter, including a real `-1`; each stand-in answer; an unknown request; no headers recorded with a token configured; new, existing and shared rows in one batch through the real adapter and client; the wrapper with real and placeholder values; folder names in the same second; both files.
- `test_project_ingester_service.py`: dry run through the real ingester for each deploy strategy; parent and child placeholders; request bodies compared with a normal run that replays the same answers; a test-only `database_sequence` entity; no `INGEST_OUTPUT_DIR`; failure before and after the first request; an unexpected exception; a nested project name (`group:project`).
- `test_project_ingester_routes.py`: add the route to the tests for authorization, mismatched project and rejected fields; assert that the response has no `deploy_artifact` or `statements`.
- `test_sead_change_request_sql_builder.py`: the error block and manifest flag for each strategy; unchanged output for a normal run.
- `test_sead_change_request_deploy_guards_postgres.py`: the dry-run deploy file fails for each strategy with `ON_ERROR_STOP` on and off, with unchanged row counts and sequence values. Use a child table with a `serial` key for inline staging.
- Frontend: `ingester.test.ts` (API and store) and `IngesterForm.test.ts`, including that a dry run keeps the run ID.

Recommended manual check, when a SEAD database is available: run a dry run of `arbodat-taxa` in the browser with `SHAPE_SHIFTER_SIMS_SERVICE_URL` set to an address where nothing answers. Open the saved files.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Stand-in, wrapper and file functions | `backend/app/services/change_request_dry_run.py` (`NEW`) | `T1.2`, `T1.3`, `T2.1`, `T4.1` | `V-1` |
| Transport argument | `backend/app/clients/sims_client.py` | `T1.1` | `V-1` |
| Dependency swap | `backend/app/services/ingester_runtime.py` | `T2.2` | `V-1`, `V-2` |
| Deploy protection | `ingesters/sead_change_request/contracts.py`, `input_resolution.py`, `sql_builder.py` | `T3.1`, `T3.2` | `V-1`, `V-3` |
| Service, model and route | `backend/app/services/project_ingester_service.py`, `backend/app/models/ingester.py`, `backend/app/api/v1/endpoints/ingesters.py` | `T4.2`, `T4.3`, `T4.4` | `V-1`, `V-2` |
| Button and result | `frontend/src/types/ingester.ts`, `api/ingester.ts`, `stores/ingester.ts`, `components/ingester/IngesterForm.vue` | `T5.1`, `T5.2` | `V-4` |
| Documentation | `ingesters/sead_change_request/README.md`, `docs/USER_GUIDE.md`, `docs/OPERATIONS.md`, `docs/AUTHORIZATION_ROUTE_INVENTORY.md`, the proposal, its index row and this plan | `T4.4`, `T6.1`, `T6.2`, `T6.3` | `V-2`, `V-5` |
| Tests | Files listed under Planned tests | All | `V-1` to `V-4` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Stand-in for SIMS | Done 2026-12-20 | None | |
| Area 2: SEAD checks | Done 2026-12-20 | Area 1 | |
| Area 3: Protection against deployment | Done 2026-12-20 | None | |
| Area 4: Service, files and route | Done 2026-12-20 | Areas 1 to 3 | |
| Area 5: Button and result | Done 2026-12-20 | `T4.2`, `T4.4` | |
| Area 6: Documentation | Done 2026-12-20 | Areas 1 to 5 | |

### Validation Results

Run 2026-12-20 on branch `feat/change-request-dry-run`.

| ID | Result |
|---|---|
| `V-1`, `V-2` | Pass: 976 passed, 50 skipped (need a disposable database or SIMS) |
| `V-3` | Pass: 22 passed, none skipped. PostgreSQL 17 in a rootless podman container instead of Docker, with the `psql` 18 client |
| `V-4` | Pass: 33 tests; type check and lint clean |
| `V-5` | Tests pass: 2834 core, 3866 backend, 1537 frontend. `make lint` fails on five pylint `C1803` messages in `tests/validators/test_data_validators.py` and `tests/process/test_business_key_values.py`, which this work does not change. The changed files are clean, and the other lint steps pass when run separately |

The recommended manual check with a SEAD database was not made.

### Differences From The Plan

- `PlaceholderIds.is_placeholder` also recognizes whole floats. pandas stores integers as floats in a row with only numeric columns, so a placeholder could otherwise reach a SEAD lookup (`P-AC-10`).
- `use_dry_run_dependencies` takes the stand-in and the placeholder counter as arguments, so the service can read the recorded requests afterwards.
- An unknown SIMS request is saved in `sims-requests.json` with a null answer, so the file shows what stopped the run.

## Definition Of Done

- [x] Every acceptance criterion has passing validation.
- [ ] `V-1` to `V-5` pass. `V-3` ran against a real PostgreSQL with no skipped tests. *Open: `make lint`, see `V-5` above.*
- [x] Existing Validate and Dispatch tests pass without changed expectations.
- [x] The route inventory, README, guides, proposal status and index match the result.
- [x] Differences from this plan and follow-up work are written down.

## Risks

- **`V-3` needs a disposable PostgreSQL.** The planning account cannot use Docker. Use an account that can, or another loopback database where tests may create and drop schemas. Never use a SEAD database. Without this run, `P-AC-6` is not met.
- **Moving code out of `ingest_project_tables` could change Dispatch.** Do the move first, with no behavior change, and run `V-2` before adding the dry run.
