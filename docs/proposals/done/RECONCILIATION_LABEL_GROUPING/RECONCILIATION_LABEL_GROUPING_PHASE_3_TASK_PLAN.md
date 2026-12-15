# Reconciliation Label Grouping — Phase 3 Task Plan: Submission After An Earlier Attempt

## Phase Summary

**Goal:** The change request decides from the SIMS outcome and the target database whether a SIMS-managed New row is inserted or references an existing SEAD row.

**Readiness:** Validated.

**Sources:** [proposal](RECONCILIATION_LABEL_GROUPING.md#submission-after-an-earlier-attempt), [phase plan, Phase 3](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-3-submission-after-an-earlier-attempt). Source criteria: `P-AC-9`, `P-AC-11`.

**Constraints and dependencies:**

- No implementation dependency. Phase 2 (curated values) is not implemented on `dev`. The rule that a referenced row gets no curated values holds without it, because a referenced row is left out of the change package. Per the phase plan, whichever of Phase 2 or Phase 3 lands second adds the test for it (`T3.2`).
- The new decision applies to SIMS-managed rows planned as `ALLOCATE`, including tracked entities and reconciled entities with a committed local-only approval. Database-sequence rows keep their existing behavior.
- Changes to an existing SEAD row stay out of scope.
- `src/` must not import from `backend/`. All changes are in `ingesters/sead_change_request/` and `backend/app/services/ingester_runtime.py`.
- If verified repository state conflicts with this plan, stop and report the evidence instead of changing the design.

**Acceptance criteria:**

1. `PH3-AC-1` (from `P-AC-9`) A submission repeated before the earlier one was deployed inserts the row once and mints no additional ID.
2. `PH3-AC-2` (from `P-AC-9`) A submission after the earlier one was deployed references the existing row, inserts nothing, does not apply curated values, and reports this in the result.
3. `PH3-AC-3` (from `P-AC-11`) A freshly minted ID that already exists in SEAD still blocks the submission.

The required result for each combination, from the proposal:

| SIMS outcome | Row with that ID in SEAD | Result |
|---|---|---|
| `new` (minted now) | No | Insert the row (unchanged) |
| `new` (minted now) | Yes | Block in the collision check (unchanged) |
| `matched` (earlier binding) | No | Insert the row; the earlier attempt was not deployed |
| `matched` (earlier binding) | Yes | Reference the existing row; insert nothing; report it |

## Repository Findings

**Repository basis:** branch `dev` at `643933db`, planned 2026-12-04, clean working tree. The Authority Service was read at its current checkout in `/data/roger/source/sead_authority_service`.

| Evidence | Finding | Planning implication |
|---|---|---|
| `backend/app/models/sims.py::ResolutionOutcome.outcome` | SIMS returns `outcome` as `'matched'` or `'new'` for each request. | The value needed for the decision already reaches Shape Shifter. |
| `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch` | Builds each outcome dict with only `target_id` and `tracked_identity_uuid`; `outcome` is dropped. | Forward `outcome` in the dict (`T1.1`). |
| `ingesters/sead_change_request/orchestration.py::orchestrate_identity_assignments` | For an item without `approved_aggregate_id` and with a `target_id`, it always assigns `ChangeRowState.NEWLY_ALLOCATED_ENTITY` with note `Allocated <entity>`. Every such row is appended to `sims_assigned_rows`, which the later Binding Set check blocks when the set is not `confirmed`. | Add the decision here, after the outcome is read and before the Binding Set check (`T2.1`). |
| `orchestration.py::orchestrate_identity_assignments` parameter `database_sequence_reserver` | `preparation.py::prepare_change_request` passes the `collision_checker` object as this argument. | The same object can serve the row lookup; pass it as a separate, explicitly typed argument (`T2.2`). |
| `ingesters/sead_change_request/collision_checks.py::TargetCollisionChecker.target_id_exists(table_name, public_id_column, target_id)`; `check_projected_collisions` uses `entity_spec.target_table or entity_name` | Read-only lookup of a target ID. The collision check runs only for rows in `NEWLY_ALLOCATED_ENTITY` and `DERIVED_BRIDGE_ROW` (`GENERATION_TIME_ROW_STATES`), or the staged set. | Use the same lookup and table name rule. A row moved to `EXISTING_ENTITY` is not collision-checked, and a `new` + existing row still fails here (`PH3-AC-3`). |
| `ingesters/sead_change_request/package_builder.py::INSERTABLE_ROW_STATES`, `STAGING_INSERT_ROW_STATES`, `REFERENCE_ROW_STATES` | `EXISTING_ENTITY` is a reference state: not inserted, but its target ID is available to children, including in the staging package (`_known_id_mappings`). | Assign `ChangeRowState.EXISTING_ENTITY` with the matched target ID. No new row state is needed. |
| `ingesters/sead_change_request/identity_resolution.py::_resolve_table` | For `ALLOCATE` rows it copies `assignment.state` and `assignment.target_id`, and adds `assignment.note` to the diagnostics. | No change. The note becomes a validation warning when no row is blocked (`result_builders.py::build_validation_result`). |
| `ingesters/sead_change_request/target_projection.py::_build_remote_id_mapping` | Maps `system_id` to the resolved target ID for every row with one, whatever its state. | Children of a referenced row get the existing ID as their foreign key without a projection change. |
| `ingesters/sead_change_request/staging_eligibility.py::KNOWN_ROOT_STATES` | Includes `EXISTING_ENTITY`, so a reconciled root that is referenced can still own staged children. | No staging change. |
| `ingesters/sead_change_request/planning.py::plan_table`, `_missing_action_for` | `ALLOCATE` is planned for every missing ID of a `tracked` entity, and for a `reconciled` entity only when its key has a committed local-only approval. | Apply the insert-or-reference decision to SIMS outcomes for both identity types. |
| `ingesters/sead_change_request/ingester.py::_ingest_resolved` | `IngestionResult` has no warnings list. The ingester already adds `deploy_artifact.metadata["change_request_associated"]` after rendering. | Report referenced rows in `deploy_artifact.metadata` on ingest, and through the assignment note on validation (`T3.1`). |
| Authority Service `src/identity/service.py::IdentityService._reuse_confirmed_bindings` | A fresh resolve of a source identity with a confirmed binding returns `outcome="matched"` and the bound aggregate ID; no identity is minted. A source identity with a `proposed` binding rejects the batch. | Under a new run ID, a repeated submission arrives as `matched`. `PH3-AC-1`'s "mints no additional ID" is SIMS behavior; Shape Shifter's part is to insert the row once with the returned ID. |
| Authority Service `IdentityService.resolve_batch` (replay branch) | A batch with an already used `(scope, run_id)` and the same payload returns the stored result, including the original `outcome="new"`. | See Risks: a replay after deployment is blocked by the collision check, as today. |
| `ingesters/sead_change_request/input_resolution.py::_resolve_run_id`, `ingester.py::_ingest_bundle` | A missing run ID gets a new UUID; a reused run ID fails with `RunFolderCollisionError` when its run folder exists (folders of failed runs are removed). | A replayed run ID only reaches SIMS after a failed run, which produced no artifact to deploy. |
| `backend/tests/ingesters/test_sead_change_request_orchestration.py::FakeSimsClient`, `test_sead_change_request_ingester.py::FakeSimsClient`, `FakeCollisionChecker`, `trusted_context_with_local_only_approval`, `test_sead_change_request_runtime.py::FakeResolveResponse` | Existing stubs return outcomes without an `outcome` key. `FakeCollisionChecker` supports `target_ids` and `exists_error`. | Treat a missing `outcome` as `new`, so existing tests keep passing. Extend the stubs with an optional outcome value. |
| `ingesters/sead_change_request/README.md`, "Target Database Access" | States that reconciled rows are allocated only with a committed local-only approval; says nothing about earlier bindings. | Add one paragraph (`T4.1`). |

## Scope

**In scope:**

- Forwarding the SIMS `outcome` from the backend SIMS adapter to orchestration.
- Choosing insert or reference for SIMS-managed New rows with a `matched` outcome, using a read-only target-ID lookup.
- Reporting referenced rows in validation warnings and the returned ingest result.
- Tests for the four combinations, and a README paragraph.

**Out of scope:**

- Database-sequence entities; they keep today's behavior.
- Updating an existing SEAD row, or comparing its values with the source or curated values.
- Curated values themselves (Phase 2) and groups (Phases 5 and 6).
- Changing SIMS replay behavior, or how run IDs are chosen.
- Frontend changes. The validation warning reaches the user through the existing validation result.

**Affected components:** the change request ingester (`contracts.py`, `orchestration.py`, `collision_checks.py`, `preparation.py`, `ingester.py`), the backend SIMS adapter (`backend/app/services/ingester_runtime.py`), their tests, and the ingester README. No API contract, target model, or file format changes.

## Work Breakdown

### Area 1: Forward The SIMS Outcome

**Objective:** Each outcome dict returned by `SeadChangeRequestSimsAdapter.resolve_batch` carries the SIMS `outcome` value.

**Affected code:** `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch`, `backend/tests/ingesters/test_sead_change_request_runtime.py`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Add `"outcome": outcome.outcome` to each outcome dict.
  * **Target:** `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch`.
  * **Current → required:** Outcome dicts hold `target_id` and `tracked_identity_uuid` → they also hold `outcome` (`"matched"` or `"new"`).
  * **Constraints:** Do not change the request, the error dicts, or `allocate_entity` / `bind_existing_entity`.
  * **Validation:** `V-1`.
* [x] `T1.2` **Change:** Test the forwarded value.
  * **Target:** `backend/tests/ingesters/test_sead_change_request_runtime.py`. Add an `outcome: str = "new"` keyword to `FakeResolveResponse` and set it on each `SimpleNamespace` outcome. New test `test_resolve_batch_returns_sims_outcome`: with `outcome="matched"`, `result["outcomes"][0]["outcome"] == "matched"`; with the default, `"new"`.
  * **Validation:** `V-1`.

**Completion evidence:** `V-1` passes.

### Area 2: Choose Insert Or Reference In Orchestration

**Objective:** A SIMS-managed New row that SIMS matched to an earlier binding is assigned `EXISTING_ENTITY` when its ID exists in SEAD, and `NEWLY_ALLOCATED_ENTITY` otherwise. `new` outcomes are unchanged.

**Affected code:** `ingesters/sead_change_request/orchestration.py`, `ingesters/sead_change_request/preparation.py::prepare_change_request`, `backend/tests/ingesters/test_sead_change_request_orchestration.py`.

**Dependencies:** None for the code; Area 1 for runtime behavior with a real SIMS.

**Tasks:**

* [x] `T2.1` **Change:** Add the decision to `orchestrate_identity_assignments`.
  * **Target:** `ingesters/sead_change_request/orchestration.py`: new Protocol `TargetRowLookup` with `async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool`; new keyword parameter `target_row_lookup: TargetRowLookup | None = None`; new fields `IdentityOrchestrationResult.referenced_existing_rows` and `target_id_existence_results` (both default empty).
  * **Current → required:** The `else` branch after `target_id is None` always assigns `NEWLY_ALLOCATED_ENTITY` → it applies the rules below first.
  * **Implementation:** For an item without `approved_aggregate_id` and with a non-null `target_id`:
    1. Read `outcome.get("outcome")`. Treat a missing or `None` value as `"new"`.
    2. If the value is not `"matched"`, or `target_row_lookup` is `None`, or the entity spec from `target_model_entities` is missing or has no `public_id`: assign `NEWLY_ALLOCATED_ENTITY` with note `Allocated <entity>`, as today.
    3. Otherwise call `target_row_lookup.target_id_exists(entity_spec.target_table or entity_name, entity_spec.public_id, int(target_id))` for tracked and reconciled entities alike.
       * `False`: assign `NEWLY_ALLOCATED_ENTITY` with note `Allocated <entity>; SIMS matched an earlier binding to target ID <id> that is not yet in SEAD, so the row is inserted`.
       * `True`: assign `EXISTING_ENTITY` with `target_id` and note `SIMS matched an earlier binding to target ID <id>, which exists in '<table>.<public_id>'; the row is referenced and not inserted`. Record `referenced_existing_rows[entity][row_index] = target_id`.
       * Record each successful lookup result so the later collision check can reuse it instead of opening a second target-database connection.
       * Exception: assign `BLOCKED_UNRESOLVED` with note `Could not check whether target ID <id> exists in '<table>.<public_id>': <error>`.
    4. Append the row to `sims_assigned_rows` in every case, so the existing Binding Set check still blocks it when the set is not `confirmed`. When the Binding Set check replaces an assignment with `BLOCKED_UNRESOLVED`, also remove the row from `referenced_existing_rows`.
  * **Constraints:** Do not change the `approved_aggregate_id` branch, the `target_id is None` branch, database-sequence reservation, or bridge handling. Import `resolve_effective_identity` from `src.target_model.effective_identity`.
  * **Validation:** `V-2`.
* [x] `T2.2` **Change:** Pass the lookup from preparation.
  * **Target:** `ingesters/sead_change_request/preparation.py::prepare_change_request`.
  * **Current → required:** `orchestrate_identity_assignments(...)` gets `database_sequence_reserver=collision_checker` → also `target_row_lookup=collision_checker`.
  * **Constraints:** Without a `collision_checker`, behavior is today's: the row is `NEWLY_ALLOCATED_ENTITY`, and the ingest path skips collision checks as before.
  * **Validation:** `V-3`.
* [x] `T2.3` **Change:** Add orchestration tests.
  * **Target:** `backend/tests/ingesters/test_sead_change_request_orchestration.py`. Add an `outcome: str | None = None` keyword to `FakeSimsClient`; when set, add `"outcome": outcome` to each allocation outcome dict. Add `FakeTargetRowLookup(existing: set[tuple[str, str, int]], error: Exception | None = None)` that records calls. Fixture: the entity spec and planned table of `test_approved_reconciled_row_uses_new_allocation_without_candidate_binding`, plus `target_table="tbl_sites"`, with `target_model_entities={"site": entity_spec}`. New tests:
    * `test_new_outcome_without_existing_row_is_allocated`: `outcome="new"`, lookup empty → `NEWLY_ALLOCATED_ENTITY`, ID 501, and the lookup is not called.
    * `test_new_outcome_with_existing_row_stays_allocated`: `outcome="new"`, lookup contains `("tbl_sites", "site_id", 501)` → `NEWLY_ALLOCATED_ENTITY` (the collision check blocks it later; see `T3.2`).
    * `test_matched_outcome_without_existing_row_is_inserted`: `outcome="matched"`, lookup empty → `NEWLY_ALLOCATED_ENTITY`, ID 501, note mentions the earlier binding, `referenced_existing_rows == {}`.
    * `test_matched_outcome_with_existing_row_is_referenced`: `outcome="matched"`, lookup contains the ID → `EXISTING_ENTITY`, ID 501, `referenced_existing_rows == {"site": {0: 501}}`, note names `tbl_sites.site_id`.
    * `test_matched_outcome_for_tracked_entity_references_existing_row`: a `sample` entity with `identity_tracking="tracked"`, `outcome="matched"`, lookup contains the ID → `EXISTING_ENTITY` with the matched target ID.
    * `test_matched_outcome_lookup_error_blocks_row`: lookup raises `RuntimeError("db down")` → `BLOCKED_UNRESOLVED`, note contains `db down`.
    * `test_matched_reference_is_blocked_when_binding_set_is_proposed`: `binding_set_state="proposed"` → `BLOCKED_UNRESOLVED`, `referenced_existing_rows == {}`.
  * **Validation:** `V-2`.

**Completion evidence:** `V-2` and `V-3` pass; existing orchestration tests pass unchanged.

### Area 3: Report And Prove The Outcome Through The Ingester

**Objective:** Validation, the outcome summary, and ingest results show which rows were referenced, and the four combinations produce the expected package or failure.

**Affected code:** `ingesters/sead_change_request/ingester.py::SeadChangeRequestIngester._ingest_resolved`, `backend/tests/ingesters/test_sead_change_request_ingester.py`.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Report referenced rows in the ingest result.
  * **Target:** `ingesters/sead_change_request/ingester.py::SeadChangeRequestIngester._ingest_resolved`.
  * **Current → required:** No record of referenced rows → after `build_deploy_artifact`, when `preparation.orchestration_result.referenced_existing_rows` is not empty, set `deploy_artifact.metadata["referenced_existing_rows"]` to a list of `{"entity": <name>, "row": <row index as str>, "target_id": <int>}`, sorted by entity and row.
  * **Implementation:** The validation result already carries the `T2.1` note as a warning through `identity_resolution.py` and `result_builders.py::build_validation_result`. No change there.
  * **Constraints:** Do not add the key when no row is referenced, so existing artifact metadata is unchanged.
  * **Validation:** `V-4`.
* [x] `T3.2` **Change:** Add ingester tests for the four combinations.
  * **Target:** `backend/tests/ingesters/test_sead_change_request_ingester.py`, new class `TestSubmissionAfterEarlierAttempt`. Add an `outcome: str | None = None` keyword to this file's `FakeSimsClient`, used as in `T2.3`. Fixture: a `taxon` classifier with `public_id="taxon_id"`, `target_table="tbl_taxa"`, `reconciliation="reconcile-exact"`; tables `{"taxon": pd.DataFrame({"system_id": [1], "taxon_id": [None], "taxon_name": ["Approved taxon"]})}`; `trusted_context_with_local_only_approval("taxon", ("taxon_name",), ("Approved taxon",), owner_target_field="taxon_name")`; `FakeSimsClient(target_id=501, outcome=...)`; `FakeCollisionChecker(target_ids=...)`; `output_folder=str(tmp_path)`. Follow `test_ingest_blocks_artifact_when_approved_allocation_conflicts_with_sims` for the config shape. If the fixture needs more columns or a different key layout to pass validation, adjust it and keep the asserted behavior. Tests:
    * `test_new_outcome_without_existing_row_inserts_row`: `outcome="new"`, no existing ID → success, `records_inserted == 1`, metadata has no `referenced_existing_rows`.
    * `test_new_outcome_with_existing_row_blocks_submission` (`PH3-AC-3`): `outcome="new"`, `target_ids={("tbl_taxa", "taxon_id", 501)}` → `success is False`, `message == "Target collision checks failed"`, details contain `collides with existing target ID 501`.
    * `test_matched_outcome_without_existing_row_inserts_row_once` (`PH3-AC-1`): `outcome="matched"`, no existing ID → success, `records_inserted == 1`, the package's taxon row has `taxon_id == 501`, and SIMS received one resolve batch with one item.
    * `test_matched_outcome_with_existing_row_references_it` (`PH3-AC-2`): `outcome="matched"`, ID exists → success, `records_inserted == 0`, the deploy SQL contains no insert into `tbl_taxa`, `metadata["referenced_existing_rows"] == [{"entity": "taxon", "row": "0", "target_id": 501}]`.
    * `test_matched_outcome_with_existing_row_is_reported_on_validation` (`PH3-AC-2`): same inputs through `validate_tables` → `is_valid is True`, and one warning contains `referenced and not inserted`.
    * The matched-without-existing-row test also asserts that the collision checker receives one target-ID lookup, not a second lookup after orchestration.
  * **Constraints:** When Phase 2 is merged before this phase, add curated values to the approval in `test_matched_outcome_with_existing_row_references_it` and assert that none of them appear in the deploy SQL. If Phase 2 is merged later, its task plan adds that assertion.
  * **Validation:** `V-4`.
* [x] `T3.3` **Change:** Report matched references in the outcome classification summary.
  * **Target:** `ingesters/sead_change_request/contracts.py::classify_submission_outcomes`, `backend/tests/ingesters/test_sead_change_request_planning.py`.
  * **Current → required:** A matched `ALLOCATE` row in `EXISTING_ENTITY` is omitted from both `new_data` and reference reporting → add an explicit summary line and do not report that no existing-row references were detected.
  * **Validation:** `V-9`.

**Completion evidence:** `V-4` passes.

### Area 4: Document The Rule

**Objective:** The ingester README states how a New row with an earlier SIMS binding is handled.

**Affected code:** `ingesters/sead_change_request/README.md`, "Target Database Access" section.

**Dependencies:** Areas 2 and 3.

**Tasks:**

* [x] `T4.1` **Change:** After the paragraph that starts "Reconciled rows are allocated only when…", explain that when SIMS returns `matched` for a New row, the ingester checks whether that target ID exists in SEAD. If it exists, the row references it, is not inserted, and is listed in the validation warnings and `deploy_artifact.metadata["referenced_existing_rows"]` of the returned ingest result. If it does not exist, the row is inserted with the matched ID. A newly minted ID that already exists still fails the collision check.
  * **Target:** `ingesters/sead_change_request/README.md`.
  * **Validation:** `V-5`.

**Completion evidence:** The paragraph is present and `V-5` passes.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH3-AC-1` | `T1.1`, `T2.1`, `T2.2`, `T2.3`, `T3.2` | `V-1`, `V-2`, `V-4` | A `matched` outcome with no SEAD row gives one inserted row with the matched ID, from one SIMS batch |
| `PH3-AC-2` | `T2.1`, `T2.3`, `T3.1`, `T3.2`, `T3.3`, `T4.1` | `V-2`, `V-4`, `V-5`, `V-9` | A `matched` outcome with an existing SEAD row gives `EXISTING_ENTITY`, no insert row, a validation warning and summary entry, and `referenced_existing_rows` metadata |
| `PH3-AC-3` | `T2.1`, `T2.3`, `T3.2` | `V-2`, `V-4`, `V-6` | A `new` outcome with an existing SEAD row still fails with "Target collision checks failed"; existing collision tests pass |

## Validation And Testing

The repository's pytest `addopts` hide the summary line; add `-o addopts=""` to see pass counts.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | SIMS adapter tests | `uv run pytest backend/tests/ingesters/test_sead_change_request_runtime.py` | `PH3-AC-1` | All pass, including the new test | Pass: 28 passed, 2 skipped |
| `V-2` | Orchestration tests | `uv run pytest backend/tests/ingesters/test_sead_change_request_orchestration.py` | `PH3-AC-1` to `PH3-AC-3` | All pass, including 7 new tests | Pass: 19 passed |
| `V-3` | Identity resolution and preparation regression | `uv run pytest backend/tests/ingesters/test_sead_change_request_identity_resolution.py backend/tests/ingesters/test_sead_change_request_package_builder.py backend/tests/ingesters/test_sead_change_request_inline_staging.py` | Existing behavior | All pass | Pass: identity resolution 14 passed, package builder 7 passed; inline staging 13 skipped (needs a disposable PostgreSQL) |
| `V-4` | Ingester tests | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py` | `PH3-AC-1` to `PH3-AC-3` | All pass, including 5 new tests | Pass: 107 passed |
| `V-5` | Documentation link check | `make check-doc-links` | Documentation | Documentation links are valid | Pass: "Documentation links are valid." (includes this plan) |
| `V-6` | Ingester regression, including collision checks | `uv run pytest backend/tests/ingesters` | `PH3-AC-3`, existing behavior | No regressions | Pass: 423 passed, 18 skipped after review fixes |
| `V-7` | Lint, formatting and layer imports | Targeted Black, isort and pylint checks; `make check-layer-imports`; `make check-doc-links` | All areas | No new findings | Pass: all seven changed Python files passed Black and isort; pylint rated them 10.00/10; layer-import and documentation-link checks passed. `make lint-changed` could not run because Black was unavailable in the new worktree environment. |
| `V-8` | Broader regression | `uv run pytest backend/tests/services backend/tests/api tests/reconciliation --ignore=backend/tests/api/v1/test_link_troubleshooter.py` | Existing behavior | No regressions | Pass: 1,790 passed, 3 skipped, 1 existing `datetime.utcnow()` deprecation warning. The known baseline-failing `test_link_troubleshooter.py` was excluded. |
| `V-9` | Matched-reference summary | `uv run pytest backend/tests/ingesters/test_sead_change_request_planning.py::TestSubmissionOutcomeClassification::test_classification_reports_matched_allocate_rows_referenced_in_sead` | `PH3-AC-2` | The summary reports the referenced row and does not claim that no existing-row references were detected | Pass in the review follow-up |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Forwarded SIMS outcome | `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch` | `T1.1` | `V-1` passes |
| Insert-or-reference decision | `ingesters/sead_change_request/orchestration.py::orchestrate_identity_assignments`, `TargetRowLookup` `NEW`, `IdentityOrchestrationResult.referenced_existing_rows` and `target_id_existence_results` `NEW` | `T2.1` | `V-2` passes |
| Lookup wiring | `ingesters/sead_change_request/preparation.py::prepare_change_request` | `T2.2` | `V-3`, `V-4` pass |
| Ingest report and outcome summary | `ingesters/sead_change_request/ingester.py::SeadChangeRequestIngester._ingest_resolved`, `ingesters/sead_change_request/contracts.py::classify_submission_outcomes` | `T3.1`, `T3.3` | `V-4`, `V-9` pass |
| Tests | `backend/tests/ingesters/test_sead_change_request_runtime.py`, `test_sead_change_request_orchestration.py`, `test_sead_change_request_planning.py`, `test_sead_change_request_ingester.py` | `T1.2`, `T2.3`, `T3.2`, `T3.3` | `V-1`, `V-2`, `V-4`, `V-9` pass |
| README paragraph | `ingesters/sead_change_request/README.md` | `T4.1` | `V-5` passes |
| Phase status | `docs/proposals/done/RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md`, Phase 3 **Status** | All | Status names the implementation date and links to this plan |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | `V-1` passed. |
| Area 2 | Done | None | `V-2` and `V-3` passed. |
| Area 3 | Done | Area 2 | `V-4` passed, including the curated-value exclusion for referenced rows; `V-9` confirms the summary. |
| Area 4 | Done | Areas 2, 3 | README updated; `V-5` passed. |

## Definition Of Done

* [x] `PH3-AC-1`, `PH3-AC-2` and `PH3-AC-3` have passing evidence from `V-1`, `V-2` and `V-4`.
* [x] All tasks and deliverables are complete.
* [x] `V-6` to `V-8` pass with no implementation-caused findings. Targeted non-mutating checks cover changed Python files; see the execution record.
* [x] `new` outcomes and runs without a collision checker preserve their existing behavior; matched outcomes reference existing rows for tracked and reconciled entities (`T2.3`, `V-6`).
* [x] Matched references appear in the outcome summary, and runtime metadata is not described as part of the emitted bundle manifest (`T3.3`, `T4.1`).
* [x] The ingester README describes the rule.
* [x] The phase plan's Phase 3 status is updated. Phase 2 curation changes are present in the worktree, and the referenced-row test confirms those values are not applied.
* [x] If repository state conflicts with this plan, stop and report the evidence instead of changing the design.

## Risks And Open Questions

- **Replayed run ID after deployment:** SIMS replays a stored batch result for a reused `(scope, run_id)`, including its original `new` outcome. If an operator reruns a deployed submission with the same run ID after removing its run folder, the row is reported as `new` and blocked by the collision check, as today. This is the safe result. Normal resubmissions use a new run ID and receive `matched`.
- **Proposed bindings from the earlier attempt:** if the earlier Binding Set is still `proposed`, SIMS rejects the new batch ("unresolved proposed binding") before any decision here. This is existing behavior and outside this phase.
- **Database-sequence entities:** these rows do not use SIMS allocation outcomes and retain their existing sequence-reservation behavior.

## Execution Record

Implemented on 2026-12-04 in the current worktree. Existing Phase 2 and other uncommitted changes were preserved; nothing was staged or committed.

| ID | Result |
|---|---|
| `V-1` | Pass: 29 passed, 2 skipped. |
| `V-2` | Pass: 27 passed, including a multi-entity regression confirming that each SIMS outcome uses its own entity spec. |
| `V-3` | Pass: 22 passed, 13 skipped because the inline-staging tests require a disposable PostgreSQL database. |
| `V-4` | Pass: 113 passed. |
| `V-5` | Pass: documentation links are valid. |
| `V-6` | Pass: 423 passed, 18 skipped after review fixes. |
| `V-7` | Pass: Black and isort checks passed for all seven changed Python files; pylint rated them 10.00/10; layer-import and documentation-link checks passed. Pyright reports no errors in orchestration, collision checks or contracts; including `ingester.py` reports the existing `frame.loc[row_index]` type issue at line 247. `make lint-changed` could not run because Black was unavailable in the new worktree environment. |
| `V-8` | Pass: 1,790 passed, 3 skipped, 1 existing `datetime.utcnow()` deprecation warning. The documented baseline-failing `backend/tests/api/v1/test_link_troubleshooter.py` was excluded. |

`PH3-AC-1` is supported by `V-1`, `V-2`, `V-4`, `V-6`, and `V-8`. `PH3-AC-2` is supported by `V-2`, `V-4`, `V-5`, `V-6`, and `V-8`; the ingester test also confirms curated values are absent when the existing row is referenced. `PH3-AC-3` is supported by `V-2`, `V-4`, and `V-6`.

Review follow-up on 2026-12-04: tracked SIMS-managed New rows now use the same insert-or-reference rule; matched-reference rows appear in the outcome summary; successful target-ID lookups are reused by the collision check; and README wording identifies the returned ingest result as the source of runtime metadata. The complete ingester suite passed (423 passed, 18 skipped), and broader backend/reconciliation tests passed (1,790 passed, 3 skipped) with the documented baseline-failing test file excluded.
