# Nullable Business Keys: Phase 1 Task Plan

Task plan for **Phase 1: Required-Value Check Before SIMS** of the [phase plan](NULLABLE_BUSINESS_KEYS_PHASE_PLAN.md#phase-1-required-value-check-before-sims). Source proposal: [Allow Declared Business Key Columns To Hold NULL](NULLABLE_BUSINESS_KEYS.md), section 6 and `P-AC-11`.

## Phase Summary

- **Goal:** Stop a Change Request run before it calls SIMS when a required target value is already known to be missing from local data.
- **Readiness:** **Validated.** The phase is marked ready, every target below was verified in the repository, and no open decision changes the implementation.
- **Dependencies:** None. Phase 2 uses the narrower set of failures that can still happen after SIMS.
- **Constraints:** The check applies to every project. Diagnostic text stays the same. The check after projection stays. Validation and dispatch share `prepare_change_request`, so both get the check.

Acceptance criteria:

1. [x] `PH1-AC-1` (from `P-AC-11`) A missing required value from row data stops preparation before any SIMS call, with the same diagnostic text the check after projection gives today.
2. [x] `PH1-AC-2` (from `P-AC-11`) A required FK with no Core link stops preparation before any SIMS call, with the same diagnostic text as today.
3. [x] `PH1-AC-3` (from `P-AC-11`) A required value that projection supplies, including through `foreign_key_value_sources: public_id`, is not reported early, and the run gives the same result as today.
4. [x] `PH1-AC-4` (from `P-AC-11`) Runs without an early failure give the same results and diagnostics as before the change, in validation and in dispatch.

## Repository Findings

**Repository basis:** branch `dev` at `3ac8050d`, planned 2026-12-17. The uncommitted changes are the proposal and the phase plan themselves; they were used as inputs. No code was changed.

| Evidence | Finding | Planning implication |
|---|---|---|
| `ingesters/sead_change_request/preparation.py::prepare_change_request` | Order: reconciliation-link check, capability preflight (`get_capabilities`, a SIMS call), `orchestrate_identity_assignments` (database-sequence reservations, then `resolve_batch`), `resolve_planned_tables`, `project_target_ids`, package build, `validate_direct_foreign_keys`, pending-confirmation report. When `planned.errors` is non-empty, preflight and orchestration are skipped. | The early check must run before the preflight, not only before the resolve. It goes after the `planned.errors` branch decision. |
| `ingesters/sead_change_request/identity_resolution.py::_resolve_table` | `ResolvedIdentityTable.frame` is `planned_table.frame.copy()`; only row states and target IDs come from SIMS. | The values that projection checks for required columns and missing required FKs are the planned-table values. The early check reads the same frames and gives the same counts. |
| `ingesters/sead_change_request/target_projection.py::project_target_ids` | Per entity: (1) unresolved PK (needs SIMS); (2) required-column loop, which skips `public_id`, generated, nullable and required-FK columns, and reports a missing column or `N null value(s) in required target column`; (3) FK loop, which skips direct-FK targets (`_direct_fk_targets`) and conditional FKs (`required_when`, which depend on row states), and reports a missing required FK column or `N missing required FK value(s)`. These are counted on the local `system_id` values before mapping. Unresolved FK values need SIMS. | Items (2) and the "missing" part of (3) depend only on local data. Items (1), unresolved FK values and conditional FKs do not, and they stay after projection. |
| `target_projection.py::_direct_fk_targets` | FKs declared `foreign_key_value_sources.<target>: public_id` are skipped in the FK loop. Their column is also excluded from the required-column loop, because a required FK's column is in `required_fk_columns`. Their checks run in `direct_fk_validation.py::validate_direct_foreign_keys`, after the package build. | The early check skips them in the same way, which gives `PH1-AC-3` for direct FKs without extra logic. |
| `ingesters/sead_change_request/result_builders.py::build_validation_result`, `check_ingestion_preconditions` | Validation errors = `planned.errors` + `projection_result.diagnostics` + direct-FK diagnostics (+ preflight, + resolution diagnostics when rows are blocked). Dispatch without `validate_first` returns `PK/FK projection incomplete` with projection diagnostics; with `validate_first` it returns `Validation failed` with the validation errors. | If the early stop puts its diagnostics in `projection_result.diagnostics` and leaves resolution empty, both builders give today's message and text without changes. |
| `backend/app/services/project_ingester_service.py` | Backend validation calls `validate_tables`; backend dispatch calls `ingest_tables(..., validate_first=True)`. | Both paths reach the early stop through `prepare_change_request`. |
| `backend/tests/ingesters/test_sead_change_request_ingester.py::test_ingest_blocks_sample_without_required_fields_or_references` | Expects `PK/FK projection incomplete` with exactly the three column and FK diagnostics. The PK is resolved through `identity_assignments`, so no PK diagnostic is expected. | This existing test must pass unchanged under the early stop. It is a parity check for `PH1-AC-1` and `PH1-AC-2`. |
| `test_sead_change_request_ingester.py::FakeSimsClient`, `CountingSimsClient` | `CountingSimsClient` counts `resolve_batch` only. The fake has no `get_capabilities`, so preflight returns `None`. | The new tests need a fake that records every SIMS method, including `get_capabilities` and `get_binding_set_state`. |
| `ingesters/sead_change_request/README.md` ("Preparation Workflow"), `DIAGRAMS.md` ("Shared Preparation Flow" sequence) | Describe preparation as orchestration, then resolution, then projection. | Update both to show the early stop. |

## Scope

**In scope:**

- A known-value check in `target_projection.py` that shares its diagnostic code with `project_target_ids`.
- An early stop in `prepare_change_request` before capability preflight and orchestration.
- Unit and ingester tests; ingester README and diagram.

**Out of scope:**

- Reject on failure (Phase 2).
- Checks on direct-FK values (they stay in `validate_direct_foreign_keys`).
- Conditional FKs, unresolved PKs and unresolved FK values.
- Any change to diagnostic text, result messages, API models or the frontend.

**Affected:** Change Request ingester (`ingesters/sead_change_request/`), its tests in `backend/tests/ingesters/`. No Core, backend API, contract or schema change.

## Work Breakdown

### Area 1: Shared Known-Value Checks In Target Projection

**Objective:** One function returns the required-value diagnostics that need no SIMS result, built by the same code that `project_target_ids` uses.

**Affected code:** `ingesters/sead_change_request/target_projection.py::project_target_ids`, new helpers in the same module; `backend/tests/ingesters/test_sead_change_request_target_projection.py`.

**Dependencies:** None.

- [x] `T1.1` **Change:** Move the required-column loop and the "missing required FK" part of the FK loop into private helpers, and call them from `project_target_ids`.
  - **Target:** `target_projection.py::project_target_ids`; new `_required_column_diagnostics(entity_name, entity_spec, frame, required_fk_columns) -> list[str]` and `_missing_required_fk_diagnostic(entity_name, foreign_key, fk_column, frame) -> str | None` (**NEW** helpers).
  - **Current → required:** The checks are inline → the same checks in helpers. `project_target_ids` output is unchanged, including diagnostic order: PK, then columns, then for each FK its missing-value diagnostic followed by its unresolved-value diagnostic.
  - **Implementation:** `_required_column_diagnostics` holds lines 61–78 as they are, including the `frame.empty` skip. `_missing_required_fk_diagnostic` returns the "is missing required FK column" text when the column is absent, the FK is required and the frame is not empty. It returns the "missing required FK value(s)" text when the FK is required and the null count is above zero. Otherwise it returns `None`. The FK loop calls it at the same points and keeps the `continue` when the column is absent.
  - **Constraints:** No text, order or count change. Keep the pylint disable on the boolean expression.
  - **Validation:** `V-1`, `V-4`.
- [x] `T1.2` **Change:** Add `known_required_value_diagnostics(planned_tables, target_model, foreign_key_value_sources) -> list[str]`.
  - **Target:** `target_projection.py` (**NEW** public function).
  - **Current → required:** No pre-SIMS check → a function that returns, in planned-table order, the diagnostics from `_required_column_diagnostics` and `_missing_required_fk_diagnostic` for each planned table.
  - **Implementation:** For each `PlannedTable`, take `target_model.entities[entity_name]` and `planned_table.frame`. Build `required_fk_columns` and direct-FK targets as `project_target_ids` does. Loop over FKs: skip direct-FK targets, skip `required_when` FKs, and skip FKs whose remote spec has no `public_id` (projection reports that case with a different, non-value diagnostic). Do not check PKs or unresolved values. Pure function; no I/O.
  - **Constraints:** Docstring states what is checked and what is left to projection (identity assignment, target-ID lookup, direct FKs, conditional FKs).
  - **Validation:** `V-1`.

**Completion evidence:** Existing projection tests pass unchanged. New tests show that `known_required_value_diagnostics` returns exactly the column and missing-FK diagnostics that `project_target_ids` returns for the same frames, and nothing for direct, conditional or present FK values.

### Area 2: Stop Preparation Before SIMS

**Objective:** A run with a known missing required value makes no SIMS call and no sequence reservation, and returns today's message and diagnostic text.

**Affected code:** `ingesters/sead_change_request/preparation.py::prepare_change_request`, `PreparationResult`; `backend/tests/ingesters/test_sead_change_request_ingester.py`; `ingesters/sead_change_request/README.md`, `DIAGRAMS.md`.

**Dependencies:** `T1.2`.

- [x] `T2.1` **Change:** Run `known_required_value_diagnostics` in `prepare_change_request`. When it finds problems, return before capability preflight and orchestration.
  - **Target:** `preparation.py::prepare_change_request`; `PreparationResult` gets `stopped_before_sims: bool = False` (**NEW** field); a private builder `_stopped_before_sims_result(inputs, planned, diagnostics)` (**NEW**).
  - **Current → required:** Required-value diagnostics appear only after SIMS → when `planned.errors` is empty and the early check returns diagnostics, preparation returns at once with:
    - `orchestration_result=IdentityOrchestrationResult()`, `resolution_result=IdentityResolutionResult()`
    - `projection_result=TargetProjectionResult(diagnostics=<early diagnostics>)`
    - `outcome_summary=SubmissionOutcomeSummary()`
    - `change_package=None`, `direct_fk_diagnostics=[]`, `pending_confirmation_report=None`
    - `stopped_before_sims=True`
  - **Implementation:** Insert the check after `planned.errors.extend(link_errors)`. When `planned.errors` is non-empty, keep today's path unchanged: SIMS is already skipped, and projection still reports the same text. `result_builders.py` needs no change: validation returns the diagnostics as errors, and dispatch returns `PK/FK projection incomplete` (without `validate_first`) or `Validation failed` (with it), the messages used today for a projection failure. Log one `logger.info` line naming the number of diagnostics and that SIMS was not called.
  - **Constraints:** No SIMS method (`get_capabilities`, `resolve_batch`, `get_binding_set_state`, `derive_bridge_row`) and no `reserve_database_id` call on an early stop. A run without early diagnostics follows exactly today's code path. Text that the early stop no longer produces is limited to post-SIMS diagnostics: unresolved PK, unresolved FK and conditional-FK diagnostics, resolution notes, and preflight blockers.
  - **Validation:** `V-2`, `V-3`, `V-4`.
- [x] `T2.2` **Change:** Add ingester tests for the early stop and for values that are not checked early.
  - **Target:** `backend/tests/ingesters/test_sead_change_request_ingester.py`: **NEW** class `TestRequiredValuesBeforeSims` and **NEW** fake `CallRecordingSimsClient(FakeSimsClient)`, which appends the method name for `resolve_batch`, `get_capabilities` (returns a capabilities object that allows allocation), `get_binding_set_state` and `derive_bridge_row`.
  - **Implementation:** The cases are listed under `V-2` and `V-3`. Use `minimal_target_model`, `minimal_submission_context`, `validate_bundle`, `ingest_bundle` and `FakeCollisionChecker` from the same file. `FakeCollisionChecker` has no `reserve_database_id`. Add a **NEW** subclass that records `reserve_database_id` calls, and use it with an entity that declares `public_id_generation: database_sequence` (see `TestDatabaseSequenceIdentity` for the entity settings), to show that no ID was reserved.
  - **Validation:** `V-2`, `V-3`.
- [x] `T2.3` **Change:** Document the early stop.
  - **Target:** `ingesters/sead_change_request/README.md` ("Preparation Workflow"); `ingesters/sead_change_request/DIAGRAMS.md` ("Shared Preparation Flow" sequence).
  - **Implementation:** README: one sentence that preparation checks required values known from row data or a Core link before any SIMS call, and stops there with the same diagnostics. Diagram: add a `known_required_value_diagnostics(...)` step before `orchestrate_identity_assignments` with an `alt` branch that returns the `PreparationResult` early.
  - **Validation:** `V-6`.

**Completion evidence:** `V-2` shows an empty SIMS call log for every early-stop case. `V-3` and `V-4` show unchanged results for runs without an early failure.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T1.1`, `T1.2`, `T2.1`, `T2.2` | `V-1`, `V-2`, `V-4` | Null in a required target column: SIMS call log empty, no ID reserved, errors equal today's `null value(s) in required target column` text, in validation and in dispatch (both `validate_first` values) |
| `PH1-AC-2` | `T1.1`, `T1.2`, `T2.1`, `T2.2` | `V-1`, `V-2`, `V-4` | Required FK with a null Core link, and with the FK column absent: SIMS call log empty, today's `missing required FK value(s)` and `missing required FK column` text |
| `PH1-AC-3` | `T1.2`, `T2.1`, `T2.2` | `V-1`, `V-3` | Present Core link, direct `public_id` FK (null or set) and conditional FK: no early stop, SIMS is called, result equals today's |
| `PH1-AC-4` | `T1.1`, `T2.1` | `V-4`, `V-5` | Existing ingester, projection, service and full suites pass without changed expectations |

## Validation And Testing

Run from the repository root. The default `addopts` include `-qq`, so pass `-o addopts="-n auto"` to see the summary line.

| ID | Check and target | Command or method | Covers | Expected result | Baseline (2026-12-17) |
|---|---|---|---|---|---|
| `V-1` | Projection unit tests in `backend/tests/ingesters/test_sead_change_request_target_projection.py`. **NEW** cases: (a) `known_required_value_diagnostics` on the frames of `test_reports_missing_required_sample_foreign_keys` equals the column and missing-FK subset of `project_target_ids` for the same input; (b) null required column gives the `null value(s)` text; (c) absent required FK column gives the `missing required FK column` text; (d) direct FK target (`foreign_key_value_sources={"location": {"location_type": "public_id"}}`) with a null value gives `[]`; (e) `required_when` FK with a null value gives `[]`; (f) present Core link (`system_id` value) gives `[]`; (g) empty frame gives `[]` | `uv run pytest backend/tests/ingesters/test_sead_change_request_target_projection.py -o addopts="-n auto"` | `PH1-AC-1`–`PH1-AC-3` | All pass; existing cases unchanged | Existing file passes (part of the 552 below); new cases not written |
| `V-2` | **NEW** `TestRequiredValuesBeforeSims` early-stop cases, each with `CallRecordingSimsClient(binding_set_state="proposed")` and run through `validate_bundle`, `ingest_bundle(validate_first=False)` and `ingest_bundle(validate_first=True)`: (a) `sample` with required `sample_name` null; (b) required FK `sample_group` with `sample_group_id` null; (c) required FK column absent. Assert: call log `== []`; no ID reserved; validation `errors` equals the exact projection text; dispatch message `PK/FK projection incomplete` (without `validate_first`) or `Validation failed` (with it), `error_details` equals the same text; `pending_confirmation_report is None`; no run-folder content | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py -k RequiredValuesBeforeSims -o addopts="-n auto"` | `PH1-AC-1`, `PH1-AC-2` | All pass | Not run: tests not written |
| `V-3` | **NEW** `TestRequiredValuesBeforeSims` cases that must not stop early: (a) required FK with a present `system_id` to a parent that SIMS allocates, with a confirmed set, succeeds as today; (b) direct FK (`direct_fk_target_model`, `make_direct_fk_ingester`) with a null required value: SIMS is called and the direct-FK diagnostic `is missing direct FK value` is returned as today; (c) conditional FK null on an inserted row: SIMS is called and the conditional diagnostic is returned as today | Same command as `V-2` | `PH1-AC-3` | Call log non-empty; results match today's assertions in the related existing tests | Not run: tests not written |
| `V-4` | Existing Change Request regression: ingester, projection, orchestration, service and SIMS client tests, including `test_ingest_blocks_sample_without_required_fields_or_references`, `test_validate_requires_missing_direct_values_on_selected_inserts` and both pending-confirmation tests | `uv run pytest backend/tests/ingesters backend/tests/test_sims_client.py backend/tests/services/test_project_ingester_service.py -o addopts="-n auto"` | `PH1-AC-4` | No changed expectation in an existing test. If one changes, stop and report it; a changed expectation needs a reason from the proposal | Pass: 552 passed, 21 skipped (opt-in database and SIMS tests) |
| `V-5` | Full suites | `uv run pytest tests -o addopts="-n auto"` and `uv run pytest backend/tests -o addopts="-n auto"` | `PH1-AC-4` | No new failures | Core: 2684 passed, 1 skipped. Backend: 3630 passed, 39 skipped, 1 failed: `backend/tests/services/test_project_service.py::TestProjectService::test_load_configuration_multiple_entities` fails only in the full parallel run; it passes alone and with its file |
| `V-6` | Lint, formatting, layer imports and doc links | `make lint` | All tasks | No new findings | `make check-claude-rules` and `make check-layer-imports` pass; full `make lint` not run during planning because `tidy` rewrites files |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Shared required-value helpers | `ingesters/sead_change_request/target_projection.py::_required_column_diagnostics`, `_missing_required_fk_diagnostic` (**NEW**), `project_target_ids` | `T1.1` | `V-1`, `V-4` pass unchanged |
| Known-value check | `ingesters/sead_change_request/target_projection.py::known_required_value_diagnostics` (**NEW**) | `T1.2` | `V-1` |
| Early stop | `ingesters/sead_change_request/preparation.py::prepare_change_request`, `PreparationResult.stopped_before_sims` (**NEW**), `_stopped_before_sims_result` (**NEW**) | `T2.1` | `V-2`, `V-3` |
| Tests | `backend/tests/ingesters/test_sead_change_request_target_projection.py`; `backend/tests/ingesters/test_sead_change_request_ingester.py::TestRequiredValuesBeforeSims`, `CallRecordingSimsClient` (**NEW**) | `T1.2`, `T2.2` | `V-1`–`V-3` |
| Ingester documentation | `ingesters/sead_change_request/README.md`, `ingesters/sead_change_request/DIAGRAMS.md` | `T2.3` | `V-6` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Shared known-value checks | Done | None | Refactor done with existing projection tests green before the new function was added |
| Area 2: Stop preparation before SIMS | Done | Area 1 | |

## Definition Of Done

- [x] `PH1-AC-1` and `PH1-AC-2`: `V-2` passes for validation and both dispatch modes, with an empty SIMS call log and today's text.
- [x] `PH1-AC-3`: `V-1` cases (d)–(f) and `V-3` pass.
- [x] `PH1-AC-4`: `V-4` and `V-5` pass with no changed expectation in an existing test, apart from the known order-dependent backend failure recorded in the baseline.
- [x] `V-6` passes; README and diagram describe the early stop.
- [x] This plan's checkboxes and Progress Tracker are updated. The phase plan has no status field for Phase 1, so it is unchanged.
- [x] If the repository differs from the findings above, stop and report the difference instead of changing the design.

## Risks And Open Questions

- **Wrong early classification blocks a valid dispatch.** The early check reads the same frames and skips the same FKs as projection, and `V-1` (a) compares it directly with `project_target_ids`. A later change to one without the other would break that comparison test.
- **Fewer diagnostics on an early stop.** A run that stops early no longer shows post-SIMS diagnostics (unresolved PK or FK, conditional FK, preflight blockers) in the same result. They appear on the next run, after the missing values are fixed. This follows from `P-AC-11` ("then calls no SIMS operation").
- **Direct-FK nulls still reach SIMS.** A null in a `public_id` FK column is checked after SIMS, as today (`PH1-AC-3`). Phase 2 rejects the set such a run leaves.
- No open questions.

## Implementation Record

Executed 2026-12-17 on branch `dev` (base `60a79b9e`, changes uncommitted). Repository matched the verified basis; only documentation commits came after `3ac8050d`.

| ID | Command | Result |
|---|---|---|
| `V-1` | `uv run pytest backend/tests/ingesters/test_sead_change_request_target_projection.py -o addopts="-n auto"` | 29 passed (22 existing, 7 new in `TestKnownRequiredValueDiagnostics`) |
| `V-2`, `V-3` | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py -k RequiredValuesBeforeSims -o addopts="-n 0"` | 7 passed. With `preparation.py` reverted, the 4 early-stop tests fail and the 3 not-stopped-early tests pass |
| `V-4` | `uv run pytest backend/tests/ingesters backend/tests/test_sims_client.py backend/tests/services/test_project_ingester_service.py -o addopts="-n auto"` | 566 passed, 21 skipped. No existing expectation changed |
| `V-5` | `uv run pytest tests ...` and `uv run pytest backend/tests ...` | Core: 2684 passed, 1 skipped. Backend: 3645 passed, 39 skipped, 0 failed. The order-dependent baseline failure did not occur |
| `V-6` | `make lint` | Passed after replacing `== []` with `not ...` in new tests (pylint C1803) and Black reformatting one test file |

Deviations: `V-3(a)` (a required FK with a present Core link to a SIMS-allocated parent, confirmed set) is covered by `test_present_values_are_not_stopped_early`, which checks that SIMS is called and no required-value error is returned. It does not assert a full successful dispatch. `V-3(b)` and `V-3(c)` assert SIMS is called and the direct-FK and conditional-FK diagnostics appear. In `V-1`, `PlannedRowAction.ALLOCATE` stands in for the plan's insert action.

Acceptance criteria with implementation and validation evidence: `PH1-AC-1`, `PH1-AC-2` (`V-2`, all three modes), `PH1-AC-3` (`V-1` d–f, `V-3`), `PH1-AC-4` (`V-4`, `V-5`).
