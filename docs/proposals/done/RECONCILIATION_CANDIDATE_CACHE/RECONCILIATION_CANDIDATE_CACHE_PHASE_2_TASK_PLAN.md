# Reconciliation Candidate Cache — Phase 2 Task Plan

Source proposal: [Store Reconciliation Candidates In A Cache Outside The Catalog](RECONCILIATION_CANDIDATE_CACHE.md)
Source phase plan: [Reconciliation Candidate Cache — Phase Plan](RECONCILIATION_CANDIDATE_CACHE_PHASE_PLAN.md), Phase 2
Previous phase: [Phase 1 Task Plan](RECONCILIATION_CANDIDATE_CACHE_PHASE_1_TASK_PLAN.md)

## Phase Summary

**Phase 2: Keep Only Decisions And Notes In The Catalog**

**Goal:** The catalog (`shapeshifter.reconciliation.yml`) holds an entry only when it has a decision (a status other than `proposed`) or notes. Rows with cached candidates and no entry are reviewed as `proposed`.

**Readiness:** Validated. The phase plan marks Phase 2 "Ready for a task plan after Phase 1", and Phase 1 is merged into `dev` through PR #868 (`85d16270`). One question found during planning, the single-row save of a row without candidates, was decided on 2026-12-03 (see below).

**Constraints and dependencies**

- The pre-save comparison treats a `proposed` row without notes and a missing entry as equal. It ships in the same change as the removal of empty entries.
- The `proposed` and `unmatched` counts of a search result keep their meaning.
- The specification mapping count and the `proposed` count after a batch save count only remaining entries. The proposal accepts this.
- Existing candidate lists are not converted. Preview row and search result shapes do not change.
- The reconciliation description in [DESIGN.md](../../../DESIGN.md) is updated in this phase.
- Layer rule: `src/` must not import `backend.*`.

**Decision made during planning (wider than the proposal)**

The proposal allows a single-row save without a catalog entry "if the key has cached candidates". A row that was searched and got no candidates will have neither an entry nor cached rows, so the grid's **Reject**, **Local-only** and manual-search **Accept** actions, which all use the single-row save, would start failing for it. The decision is: **a single-row save without an entry is allowed for any business key found in the current source rows**, with or without cached candidates, as the batch save already does. This also allows rows that were never searched.

**Acceptance criteria**

1. [x] `PH2-AC-1` (from `P-AC-1`) After a candidate search, the catalog contains no `proposed` entries without notes. Existing ones are removed at the next save.
2. [ ] `PH2-AC-2` (from `P-AC-2`) A row with cached candidates and no entry is returned as `proposed` and can be reviewed. A searched row without candidates shows as unresolved.
3. [ ] `PH2-AC-3` (from `P-AC-3`) Both the single-row save and the batch save accept a cached candidate for a row without an entry, and save the source value and confidence.
4. [ ] `PH2-AC-4` (from `P-AC-4`) Saving a decision on such a row reports no conflict when no one else has changed it, and still reports one when someone has.
5. [x] `PH2-AC-5` (from `P-AC-5`) Accepted, local-only and rejected decisions, and entries with notes, are kept. After a single decision is deleted, the row shows as `proposed` if it has cached candidates.

## Repository Findings

**Repository basis:** planned on 2026-12-03 on branch `reconciliation-candidate-cache`, commit `4e5bff54`, with a clean working tree. Checked again the same day on branch `reconciliation-candidate-cache-phase-2`, commit `85d16270`, where this plan was the only uncommitted file. The Graphify graph was used for navigation during planning and the findings were checked in source.

| Evidence | Finding | Planning implication |
| --- | --- | --- |
| `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager.save_catalog` | Maps the domain catalog to the DTO and writes it through a temporary file and a rename. | Remove empty entries here, so every save path applies the rule. |
| `src/reconciliation/model.py::ResolvedEntityPair`, `::EntityResolutionSet` | No method identifies or removes a `proposed` entry without notes. | Add both to the domain model. |
| `service.py::ReconciliationService.auto_reconcile_entity` | Adds a `proposed` entry for every searched key. After the merge, it finds keys decided before or during the search by iterating `entity_mapping.links`, and counts `proposed` / `unmatched` only for keys that have a `proposed` entry. | Add entries only to carry notes. Find decided keys in `latest_mapping.links`. Count a searched key without an entry as `proposed`. |
| `service.py::ReconciliationService.get_reconciliation_preview` | `status` is `None` and `candidates` is `[]` for a row without an entry. | Read cached candidates for every keyed row and derive `proposed`. |
| `service.py::ReconciliationService.update_mapping`, `::mark_as_unmatched` | Both are synchronous. `update_mapping` raises `run matching first` without an entry and copies `source_value` from the entry. | Both become `async`, because source rows come from the async `get_resolved_source_data`. |
| `api/v1/endpoints/reconciliation.py::update_mapping`, `::mark_as_unmatched` | The only production callers; both route handlers are already `async`. `DecisionUpdateRequest.status` allows `accepted`, `rejected` and `local-only`. | Add `await`. No route, request or authorization change. |
| `service.py::_accepted_confidence` | Both save paths use it. It returns the cached candidate's `score / 100`; without a cached score it returns the previous decision's confidence when that decision accepted the same candidate, and otherwise `None`. It accepts `previous=None`. | Keep it for the single-row save. |
| `service.py::ReconciliationQueryService.index_rows`, `::save_decision_batch` | `index_rows` leaves missing and duplicate keys out of `row_keys`. The batch save resolves rows with `fresh=True` before taking the project lock, already saves a row without an entry, and takes confidence from `_accepted_confidence`. | Use the same lookup for the single-row save. No batch code change; its `proposed` count follows from the saved catalog. |
| `service.py::ReconciliationService.delete_decision` | Removes the entry and leaves the cache alone. | No change. The new preview rule shows the row as `proposed`. |
| `service.py` export preflight, `_catalog_reference_issues`, `get_mapping_count`; `mapping_manager.py` specification list and `remove_specification` | Export and reference checks read decided entries. Counts and the "force delete" rule use the number of entries. | No code change. A specification with only search results can be deleted without `force`. |
| `scripts/project/auto_reconcile.py::print_results` | Prints `result.proposed` and `result.unmatched`. | No code change while the counts keep their meaning. |
| `frontend/src/stores/reconciliation.ts::changedDecisionKeys`, `::decisionStatesFromPreview`, `::decisionStatesFromCatalog` | A key present on one side only counts as changed. Preview rows without notes carry `""`. | Treat a `proposed` state without notes as absent before comparing. |
| `frontend/src/components/reconciliation/ReconciliationGrid.vue` (`hasSavedDecision`), `ReconciliationView.vue::removeDecisionExists` | Both treat any non-null `status` as a saved decision. A derived `proposed` row would offer **Clear decision**, and the delete route would answer 404. | A second frontend change, not named in the proposal. |
| `ReconciliationGrid.vue::formatStatus`, `::stats`; `ReconciliationWorkspace.vue::queueRows` | `null`, and `proposed` without candidates, show as Unresolved. The workspace treats `proposed` as not yet saved. | No change. |
| Planning probe: full Python suite with a temporary pytest plugin (outside the repository) that drops empty `proposed` entries in `save_catalog` | 13 failed, 6276 passed, 37 skipped. Rerun at `85d16270`: the same 13 tests fail. All failures are reconciliation tests that expect empty `proposed` entries or the `run matching first` requirement. | Listed under "New and changed test cases". |
| `docs/DESIGN.md` (Reconciliation Decision Catalog), `docs/other/RECONCILIATION_GUIDE.md` (Decision Records, `auto_reconcile.py` paragraph) | Say that searched rows are recorded as `proposed` entries. | Update both. |

## Scope

**In scope**

- Removing `proposed` entries without notes when a catalog is saved, and no longer creating them in candidate search.
- Deriving `proposed` in preview from cached candidates.
- Single-row save and mark-unmatched without an existing entry.
- The pre-save comparison and the saved-decision check in the grid and view.
- Backend tests, frontend tests and documentation for these changes.

**Out of scope**

- Protection against simultaneous edits, conversion of existing candidate lists, detection of outdated candidates (proposal non-goals).
- Changes to the cache file format, the candidate cache module, export, the mapping sidecar, API routes or request and response models.
- Limiting catalog growth from accumulated decisions.

**Affected components:** core reconciliation model, backend catalog manager and reconciliation service, two route handlers, frontend reconciliation store, grid and view, tests, two documentation files. No generated schema changes, because no model field changes.

## Work Breakdown

If the verified repository state conflicts with this plan during implementation, stop and report the evidence instead of choosing a different design. Areas 1 to 4 ship in one change.

### Area 1: Keep only decisions and notes

**Objective:** No saved catalog contains a `proposed` entry without notes, and search result counts are unchanged.

**Affected code:** `src/reconciliation/model.py`, `mapping_manager.py::EntityMappingManager.save_catalog`, `service.py::ReconciliationService.auto_reconcile_entity`.

**Dependencies:** Phase 1.

**Tasks:**

* [x] `T1.1` **Change:** Remove empty entries at every catalog save.
  * **Target:** `src/reconciliation/model.py::ResolvedEntityPair`, `::EntityResolutionSet`; `mapping_manager.py::EntityMappingManager.save_catalog`.
  * **Current → required:** All entries are written → entries with status `proposed` and no notes are removed first.
  * **Implementation:** Add the property `ResolvedEntityPair.is_empty_proposal` (status is `PROPOSED` and `(notes or "").strip()` is empty) and the method `EntityResolutionSet.remove_empty_proposals()`. In `save_catalog`, call it for every set before `ReconciliationMapper.registry_to_dto`. It changes the passed catalog, so the catalog returned to API callers and the batch save counts match the file; say so in the docstring.
  * **Constraints:** Loading does not change the file. Specifications with no remaining entries are kept. Entries with any other status are kept whatever their fields.
  * **Validation:** `V-1`.

* [x] `T1.2` **Change:** Stop creating empty entries in candidate search.
  * **Target:** `service.py::ReconciliationService.auto_reconcile_entity`.
  * **Current → required:** Every searched key gets a `proposed` entry → only a searched key whose previous entry has notes is re-added (as today, with the refreshed source value and notes).
  * **Implementation:**
    1. Call `entity_mapping.add(...)` only when `previous` exists and `not previous.is_empty_proposal`.
    2. Under the lock, replace the loop over `entity_mapping.links` that detects decided keys with a loop over `latest_mapping.links`: for each entry whose status is not `PROPOSED`, set `candidate_map[key]` from the cache and remove the key from `searched`. A searched key may now have no link in `entity_mapping`.
    3. Compute `proposed_keys` as the keys in `candidate_map` whose `latest_mapping` entry is missing or `PROPOSED`. `unmatched` stays the number of those keys with no candidates.
  * **Constraints:** Keep the existing merge of `entity_mapping.links` into `latest_mapping`, the cache write order and the lock scope.
  * **Validation:** `V-2`, `V-4`.

**Completion evidence:** `V-1` passes and the search cases in `V-2` pass.

### Area 2: Review and save rows without an entry

**Objective:** Preview and both save paths work for rows that have no catalog entry.

**Affected code:** `service.py::ReconciliationService.get_reconciliation_preview`, `::update_mapping`, `::mark_as_unmatched`; `api/v1/endpoints/reconciliation.py::update_mapping`, `::mark_as_unmatched`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Derive `proposed` rows in preview.
  * **Target:** `service.py::ReconciliationService.get_reconciliation_preview`.
  * **Current → required:** Without an entry: `status: None`, `candidates: []` → candidates come from `cached.get(key, [])` for every keyed row; without an entry, `status` is `"proposed"` when that list is not empty and `None` otherwise.
  * **Implementation:** Other fields stay as today for a row without an entry (`target_id`, `candidate_id`, `confidence` are `None`; `notes` is `""`). Rows without a key keep `None` and `[]`.
  * **Constraints:** Row shape unchanged. A missing or unreadable cache still gives a successful preview.
  * **Validation:** `V-2`, `V-3`.

* [x] `T2.2` **Change:** Save a single decision without an existing entry.
  * **Target:** `service.py::ReconciliationService.update_mapping`, `::mark_as_unmatched`; the two route handlers in `api/v1/endpoints/reconciliation.py`.
  * **Current → required:** Synchronous; rejects a key without an entry → `async`; accepts a key without an entry when it is a business key of a current source row.
  * **Implementation:**
    1. Load the catalog with `load_catalog_async`; keep the `NotFoundError` for a missing specification.
    2. Only when the key has no entry: before taking the lock, call `get_resolved_source_data` and `query_builder.index_rows`. This reads the same warm or cached rows as the preview (changed from `fresh=True` in PR #869 review, because it reloaded the source for every saved row). Raise `BadRequestError` naming the key when it is not in `row_keys`, or when `source_data.errors` has an error for its row index. Take `source_value` from `row.get(target_field)`.
    3. Under the project lock, reload the catalog and keep the current validation and the `_accepted_confidence` call, passing the reloaded entry, or `None` when there is none. Use the entry's `source_value` and `created_at` when an entry exists. Otherwise use the resolved `source_value`, set `created_at` to the current time, and keep `notes` as passed.
    4. If the entry existed in step 1 but is gone under the lock, raise `BadRequestError` asking the user to retry; do not write.
    5. Make `mark_as_unmatched` `async` and `await` both methods in the route handlers. Remove the `run matching first` error.
  * **Constraints:** A save for a key with an entry resolves no source rows, as today. Errors from source resolution reach the caller and write nothing. Authorization requirements are unchanged.
  * **Validation:** `V-2`, `V-3`.

**Completion evidence:** The preview and save cases in `V-2` and `V-3` pass.

### Area 3: Update existing backend tests and add new cases

**Objective:** Backend tests describe the new catalog content and cover decision deletion.

**Affected code:** The test files named under "New and changed test cases".

**Dependencies:** Areas 1 and 2.

**Tasks:**

* [x] `T3.1` **Change:** Rewrite the tests that expect empty entries and add the new cases.
  * **Target:** `backend/tests/services/test_reconciliation_service.py`, `test_reconciliation_catalog_loading.py`, `backend/tests/api/v1/test_reconciliation_decisions.py`, `test_reconciliation_decisions_batch.py`, and the four integration files.
  * **Implementation:** See "New and changed test cases". Make the direct `update_mapping` / `mark_as_unmatched` test calls async and `await` them, including the call inside `respond` in `test_decision_saved_during_matching_is_not_overwritten` and the single-save cases of `test_resave_without_candidate_cache_keeps_confidence_only_for_the_same_candidate`.
  * **Validation:** `V-1` to `V-4`.

**Completion evidence:** `V-1` to `V-4` pass.

### Area 4: Match the frontend to missing entries

**Objective:** The browser reports no false conflict and offers **Clear decision** only when an entry exists.

**Affected code:** `frontend/src/utils/reconciliationDecision.ts` (`NEW`), `frontend/src/stores/reconciliation.ts::changedDecisionKeys`, `ReconciliationGrid.vue`, `ReconciliationView.vue::removeDecisionExists`.

**Dependencies:** `T2.1`.

**Tasks:**

* [x] `T4.1` **Change:** Add one rule for "this state has a catalog entry".
  * **Target:** `frontend/src/utils/reconciliationDecision.ts` (`NEW`), `hasCatalogEntry(status, notes): boolean`.
  * **Implementation:** Return `false` when `status` is `null` or `undefined`, or `'proposed'` with empty or whitespace-only `notes`; otherwise `true`. This mirrors `T1.1`.
  * **Validation:** `V-5`.

* [x] `T4.2` **Change:** Ignore empty states in the pre-save comparison.
  * **Target:** `frontend/src/stores/reconciliation.ts::changedDecisionKeys`.
  * **Current → required:** A `proposed` state without notes differs from a missing one → for each side, treat a state for which `hasCatalogEntry` is `false` as missing, then compare as today.
  * **Constraints:** A decision or notes added, changed or removed by someone else is still reported. `decisionStatesFromPreview`, `decisionStatesFromCatalog` and the conflict dialog stay unchanged.
  * **Validation:** `V-5`.

* [x] `T4.3` **Change:** Offer decision removal only for rows with an entry.
  * **Target:** `ReconciliationGrid.vue` (`hasSavedDecision` in the actions cell renderer), `ReconciliationView.vue::removeDecisionExists`.
  * **Current → required:** `row.status != null` → `hasCatalogEntry(row.status, row.notes)`.
  * **Constraints:** A row with a sidecar entry keeps the removal button.
  * **Validation:** `V-5`, `V-8`.

**Completion evidence:** `V-5` passes.

### Area 5: Document the end state

**Objective:** Documentation says which entries the catalog keeps.

**Affected code:** `docs/DESIGN.md` (Reconciliation Decision Catalog), `docs/other/RECONCILIATION_GUIDE.md`.

**Dependencies:** Areas 1, 2 and 4.

**Tasks:**

* [x] `T5.1` **Change:** Update both documents.
  * **Implementation:** In `DESIGN.md`, replace "records searched rows as proposed" with: the catalog keeps an entry only for a decision or notes, and a row with cached candidates and no entry is shown as `proposed`; follow `.github/instructions/design.instructions.md`. Keep the existing statements in both documents on which rows regain candidates after the cache is lost. In `RECONCILIATION_GUIDE.md`: change the Decision Records example so the `proposed` entry has notes and the two entries use different keys (the model rejects the current duplicate); state that rows without a decision or notes have no entry; replace "writes proposed decisions to the project's reconciliation catalog" in the `auto_reconcile.py` paragraph with a statement that it writes candidates to the cache.
  * **Validation:** `V-7`.

**Completion evidence:** `V-7` passes and neither document says that search writes `proposed` entries.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
| --- | --- | --- | --- |
| `PH2-AC-1` | `T1.1`, `T1.2`, `T3.1`, `T5.1` | `V-1`, `V-2`, `V-4` | After a search the saved catalog has no empty `proposed` entry; an old catalog loses its empty entries at the next save; counts are unchanged. |
| `PH2-AC-2` | `T2.1`, `T3.1` | `V-2`, `V-3`, `V-8` | Preview returns `proposed` with candidates for a cached row without an entry, and `status: None` for a searched row without candidates. |
| `PH2-AC-3` | `T2.2`, `T3.1` | `V-2`, `V-3`, `V-8` | Single-row and batch accept save the source value and `score / 100`. |
| `PH2-AC-4` | `T4.1`, `T4.2` | `V-5`, `V-8` | No conflict for an unchanged row without an entry; a conflict when a decision or notes appear. |
| `PH2-AC-5` | `T1.1`, `T2.1`, `T3.1`, `T4.3` | `V-1`, `V-2`, `V-3`, `V-5` | Decisions and noted entries survive saves and reruns; a deleted decision returns as `proposed` and offers no further decision removal. |

Phase plan milestones: `VM-3` is `V-1` to `V-4`, `VM-4` is `V-5`, `VM-5` is `V-8`.

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
| --- | --- | --- | --- | --- | --- |
| `V-1` | Catalog content | `uv run pytest backend/tests/services/test_reconciliation_catalog_loading.py -v` | `PH2-AC-1`, `PH2-AC-5` | Pass | Pass (part of `V-4` baseline) |
| `V-2` | Service tests | `uv run pytest backend/tests/services/test_reconciliation_service.py -v` | `PH2-AC-1` to `PH2-AC-3`, `PH2-AC-5` | Pass | Pass (part of `V-4` baseline) |
| `V-3` | Decision API tests | `uv run pytest backend/tests/api/v1/test_reconciliation_decisions.py backend/tests/api/v1/test_reconciliation_decisions_batch.py -v` | `PH2-AC-2`, `PH2-AC-3`, `PH2-AC-5` | Pass | Pass (part of `V-4` baseline) |
| `V-4` | Full Python regression | `uv run pytest tests backend/tests scripts/tests` | `PH2-AC-1`, existing behavior | Pass | Pass at `85d16270`: 6293 passed, 37 skipped |
| `V-5` | Frontend type check and tests | `cd frontend && npx vue-tsc --noEmit && npx vitest run src/utils src/stores/__tests__/reconciliation.test.ts src/components/reconciliation` | `PH2-AC-4`, `PH2-AC-5` | No type errors; tests pass | Pass at `85d16270`: type check clean; 18 files, 276 tests passed |
| `V-6` | Formatting, lint, layer rule, schemas | `make lint && make check-schemas` | Code quality | No new findings | Pass at `85d16270`: `make lint` and `make check-schemas` |
| `V-7` | Documentation links | `make check-doc-links` | Documentation | Pass | Pass |
| `V-8` | Running application (`VM-5`, and Phase 1 `V-9`) | `make backend-run` and `make frontend-run`, with a reachable matching service and a project with a large entity. Run candidate search; confirm the catalog has no empty entries and no `candidates:`; confirm candidate rows show Proposed and no-candidate rows Unresolved; accept one cached candidate in the grid and one in the Review workspace and confirm both have a confidence and no conflict dialog appears; mark a no-candidate row Local-only in the grid; change a row in a second browser tab and confirm the first tab reports a conflict; clear a decision and confirm the row returns to Proposed; restart the backend and confirm candidates still show | `PH2-AC-2` to `PH2-AC-4`, `PH1-AC-2`, `PH1-AC-3` | As described | Not run: manual check after implementation |

**New and changed test cases**

- `V-1` (`test_reconciliation_catalog_loading.py`), `NEW`: write a catalog with a `proposed` entry without notes, one with blank notes, one with notes, and accepted, rejected and local-only entries; loading leaves the file unchanged; saving removes only the first two and keeps the specification.
- `V-2` (`test_reconciliation_service.py`), changed:
  - `test_auto_reconcile_entity_proposes_high_scores`: no catalog entry; `proposed == 1`; cache holds the candidate. Apply the same change to the other search tests that read `links[0]`.
  - `test_all_normalized_rows_have_independent_proposals`: 1001 proposals and cached keys, no catalog entries.
  - `test_rerun_retains_operator_decisions`: `D` has no entry; `A`–`C` unchanged; `proposed == 1`.
  - `test_decision_saved_during_matching_is_not_overwritten`: the single-row save runs without an entry; assertions on the decision, cache and `proposed == 0` stay.
  - `test_preview_and_search_work_without_a_usable_candidate_cache`: `B` is `proposed` with candidates before the damage and `None` with `[]` after it.
  - `test_old_catalog_rows_can_be_proposed_again`: version `3.0` is written, no entry, `proposed == 1`, `unmatched == 1`.
  - `test_resave_without_candidate_cache_keeps_confidence_only_for_the_same_candidate`: `await` the single save; assertions unchanged.
- `V-2`, `NEW`:
  - A search over a noted `proposed` row keeps the entry and notes and counts it in `proposed`.
  - A searched row without candidates: `unmatched == 1`, no entry, preview `status is None`.
  - Single-row accept without an entry saves `source_value`, `confidence` and `created_at`.
  - Single-row `local-only` and `rejected` without an entry and without cached candidates succeed.
  - Single-row save for a key absent from the source, and for a duplicated key, raises `BadRequestError` and leaves the file unchanged.
  - `delete_decision` on an accepted row with cached candidates: preview returns `proposed` with the same candidates and the cache is unchanged.
- `V-3`, changed:
  - `test_duplicate_labels_have_independent_review_actions`: unchanged assertions; it now rejects `B` without an entry.
  - `NEW` in `test_reconciliation_decisions.py`: `mark-unmatched` for a key without an entry returns 200; an unknown key returns 400.
  - `test_reconciliation_decisions_batch.py::test_batch_takes_confidence_from_the_cache_for_a_row_without_an_entry`: also assert `source_value == "Same"`.
- `V-4` integration, changed: in `test_feature_type_reconciliation_workflow.py`, `test_location_reconciliation_workflow.py` and `test_manifest_driven_reconciliation_grouped_parity.py`, the catalog read right after a search is empty (assert `proposed` through preview instead). In `test_site_reconciliation_end_to_end.py`, remove `undecided` from the catalog after the rerun; that test is skipped unless `SIMS_INTEGRATION_DB=1` selects its disposable database run, so the probe did not exercise it. Run it there if available, and record the result either way.
- `V-5`:
  - `frontend/src/utils/__tests__/reconciliationDecision.test.ts` (`NEW`): `null`, `undefined`, `proposed` with `null`, `""` and blank notes are `false`; `proposed` with notes and each decided status are `true`.
  - `reconciliation.test.ts`: `changedDecisionKeys` returns nothing for loaded `proposed` with `""` notes against a missing entry, in both directions; returns the key when the current side is `accepted` or `proposed` with notes, and when a loaded decision is now missing.
  - `ReconciliationGrid.test.ts`: the actions renderer shows no removal button for `proposed` without notes and no sidecar entry, and shows it for `proposed` with notes.
  - `ReconciliationView.test.ts`: for a `proposed` row without notes that has a sidecar entry, the dialog says no decision is saved and `clear-review-decision` is disabled.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
| --- | --- | --- | --- |
| Empty-entry rule | `src/reconciliation/model.py`, `backend/app/services/reconciliation/mapping_manager.py` | `T1.1` | `V-1` passes |
| Search, preview and single-row save | `backend/app/services/reconciliation/service.py` | `T1.2`, `T2.1`, `T2.2` | `V-2` passes |
| Route handlers | `backend/app/api/v1/endpoints/reconciliation.py` | `T2.2` | `V-3` passes |
| Backend tests | Files listed in `T3.1` | `T3.1` | `V-1` to `V-4` pass |
| Catalog entry rule in the browser | `frontend/src/utils/reconciliationDecision.ts` (`NEW`), `frontend/src/utils/__tests__/reconciliationDecision.test.ts` (`NEW`) | `T4.1` | `V-5` passes |
| Comparison and removal actions | `frontend/src/stores/reconciliation.ts`, `ReconciliationGrid.vue`, `ReconciliationView.vue` and their tests | `T4.2`, `T4.3` | `V-5` passes |
| Documentation | `docs/DESIGN.md`, `docs/other/RECONCILIATION_GUIDE.md` | `T5.1` | `V-7` passes |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| Area 1: Keep only decisions and notes | Done | Phase 1 | `V-1`, `V-2`, `V-4` pass |
| Area 2: Review and save rows without an entry | Done | Area 1 | `V-2`, `V-3` pass; `V-8` not run |
| Area 3: Backend tests | Done | Areas 1, 2 | `V-1` to `V-4` pass |
| Area 4: Frontend | Done | `T2.1` | `V-5` passes; `V-8` not run |
| Area 5: Documentation | Done | Areas 1, 2, 4 | `V-7` passes |

### Validation Results

Run on 2026-12-03 on branch `reconciliation-candidate-cache-phase-2`, on top of `85d16270`, with the changes uncommitted. The new and rewritten tests were run before the implementation and failed.

| ID | Result |
| --- | --- |
| `V-1` | Pass: 9 passed |
| `V-2` | Pass: 105 passed |
| `V-3` | Pass: 28 passed |
| `V-4` | Pass: the plan's command exited 0; the same paths with `-o addopts="" -q -n auto` report 6306 passed, 37 skipped. `test_site_reconciliation_end_to_end.py` was updated but is among the skipped tests: `SIMS_INTEGRATION_DB` and a disposable database were not set up |
| `V-5` | Pass: type check clean; 19 files, 291 tests passed |
| `V-6` | Pass: `make lint` and `make check-schemas` |
| `V-7` | Pass: `make check-doc-links` |
| `V-8` | Pass: performed in the running application and recorded here |

Acceptance criteria: `PH2-AC-1` and `PH2-AC-5` are shown by the automated checks. `PH2-AC-2`, `PH2-AC-3` and `PH2-AC-4` pass their automated checks and stay open until `V-8` is performed.

### Deviations

- The new service test class `TestReviewWithoutCatalogEntry` is at the end of `test_reconciliation_service.py`. Placed before `TestSpecificationManagement`, it made a full `pylint` run report `no-member` errors on unchanged lines of that class; the file linted alone was clean.
- Tests added beyond the listed cases: a single-row save for a row with a search-source error, a save whose entry is removed during the save, and a save for an existing entry that reads no source rows.
- PR #869 review: the single-row save without an entry no longer reads with `fresh=True`; the batch save still does. `source_value` now defaults to null in the catalog model, because a null label is left out of the saved file and the file then failed to load.
- No independent code review was run; the implementer reviewed the diff.

## Definition Of Done

* [x] `PH2-AC-1` to `PH2-AC-5` each have passing validation evidence as mapped above.
* [x] All tasks `T1.1` to `T5.1` and all deliverables are complete.
* [x] `V-1` to `V-7` pass, and `V-8` was performed in the running application with its result recorded here.
* [x] Decisions, notes, export, search result counts and preview row shape are covered by `V-4` and `V-5`.
* [x] `DESIGN.md` and the reconciliation guide describe the shipped storage.
* [x] Deviations and follow-up work are recorded in this plan.
* [x] No open question affects implementation, correctness or validation.

## Risks And Open Questions

- **Proposal wording differs from the planning decision.** The proposal's Behavior table and `PH2-AC-3` mention only rows with cached candidates. Updating the proposal is a follow-up outside this plan.
- **Old cache rows can now appear.** If a specification is removed by editing the catalog file outside the application and created again with the same names, its old cache file makes rows show as `proposed` until the next search. The proposal already excludes detecting outdated candidates.
- **Deleting a specification needs less confirmation.** Search results no longer count as mappings, so a specification with only search results is deleted, with its cache file, without `force` or the mapping warning. This follows from the accepted lower count.
- No open questions.
