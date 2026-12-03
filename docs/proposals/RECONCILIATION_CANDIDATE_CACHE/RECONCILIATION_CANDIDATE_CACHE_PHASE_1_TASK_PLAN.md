# Reconciliation Candidate Cache — Phase 1 Task Plan

Source proposal: [Store Reconciliation Candidates In A Cache Outside The Catalog](RECONCILIATION_CANDIDATE_CACHE.md)
Source phase plan: [Reconciliation Candidate Cache — Phase Plan](RECONCILIATION_CANDIDATE_CACHE_PHASE_PLAN.md), Phase 1

## Phase Summary

**Phase 1: Move Candidates Into Cache Files**

**Goal:** Candidate search writes its candidates to one Feather file per specification. Preview, search results and decision saving read candidates from that file. The catalog (`shapeshifter.reconciliation.yml`) no longer holds them.

**Readiness:** Validated. The phase plan marks Phase 1 "Ready for a task plan" and lists no blocking questions. Repository targets below were verified on the planning date.

**Constraints and dependencies**

- File location, columns and write rules come from the proposal's Cache Files and Behavior sections: `<project>/.cache/candidates/<entity>--<target_field>.feather`, one row per candidate in service order, columns `local_key_value`, `id`, `name`, `score`, `match`, `description`, `distance_km`.
- A search replaces cached rows for the keys it searched and keeps rows for all other keys, including keys with a decision.
- File names stay inside the cache folder, and two specifications never share a file.
- Cache files are written through a temporary file and a rename, under the existing project lock (`ProjectService._get_lock`).
- Preview rows (`ReconciliationPreviewRow`) and search results (`AutoReconcileResult`) keep their current shape. The catalog returned by the API loses `candidates`. `candidate_id` stays.
- Phase 1 keeps one catalog entry per searched row. Removing empty `proposed` entries, returning rows without an entry as `proposed`, and the frontend pre-save comparison belong to Phase 2.
- Existing candidate lists are not converted. Users run the search again.
- Layer rule: `src/` must not import `backend.*`. File I/O for the catalog already lives in `backend/app/services/reconciliation/`; the cache goes there too.

**Acceptance criteria**

1. [x] `PH1-AC-1` (from `P-AC-1`) After a candidate search, the saved catalog contains no candidates.
2. [x] `PH1-AC-2` (from `P-AC-2`) Preview, search results and review show the candidates returned by the search, also after a server restart.
3. [x] `PH1-AC-3` (from `P-AC-3`) Accepting a candidate found by search saves its confidence value.
4. [x] `PH1-AC-4` (from `P-AC-5`) A new search, and deleting the cache, leave decisions and notes unchanged. With a missing or unreadable cache file, preview still works and rows show as unresolved.
5. [x] `PH1-AC-5` (from `P-AC-6`) Deleting a specification, directly or through the YAML editor, removes its cache file and no other.
6. [x] `PH1-AC-6` (from `P-AC-7`) A catalog that contains candidates loads without errors and is saved without them.

## Repository Findings

**Repository basis:** branch `dev`, commit `8fe1b394`, planned on 2026-12-03 with a clean working tree. The Graphify graph was 30 seconds older than the latest commit (a documentation-only commit), so it was used for navigation; all findings below were checked in source.

| Evidence | Finding | Planning implication |
| --- | --- | --- |
| `src/reconciliation/model.py::ResolvedEntityPair.candidates` | The domain decision holds `candidates: list[ResolutionCandidate]`. `ResolutionCandidate` has `id`, `name`, `score`, `match`, `distance_km`, `description`. | Remove the field. The cache stores `ResolutionCandidate` values keyed by `local_key_value`. |
| `backend/app/models/reconciliation.py::ResolvedEntityPair.candidates` | The DTO has `candidates: list[ReconciliationCandidate]`. No reconciliation model sets `extra="forbid"`, so Pydantic ignores unknown keys. | Removing the field makes old catalogs with `candidates` load and drops them on save (`PH1-AC-6`). |
| `backend/app/mappers/reconciliation_mapper.py::mapping_item_to_domain`, `::mapping_item_to_dto` | Both copy `candidates`. `candidate_to_domain` / `candidate_to_dto` stay in use for search results and preview rows. | Remove only the `candidates=` arguments. |
| `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager` | Catalog path is `config_dir / project_name / "shapeshifter.reconciliation.yml"` (`_get_default_catalog_filename`). `save_catalog` writes with `tempfile.NamedTemporaryFile` and `os.replace`. Parsed catalogs are kept in the module-level `CatalogCache` (`catalog_cache.py`). | Cache folder is `<catalog parent>/.cache/candidates/`. Reuse the same temporary-file-and-rename pattern. `CatalogCache` needs no change. |
| `backend/app/services/reconciliation/service.py::ReconciliationService.auto_reconcile_entity` | Copies existing candidates into `candidate_map` for decided keys, stores new candidates on `proposed` entries, merges into the latest catalog under the project lock and saves. `proposed` / `unmatched` counts are derived from `candidate_map` and catalog entries. | Keep the merge and counts. Replace candidate storage with a cache read and write inside the same locked block. |
| `service.py::ReconciliationService.get_reconciliation_preview` | Row `candidates` come from `mapping.candidates`, or `[]` when the row has no entry. | Read the cache once per request. Keep `[]` for rows without an entry (Phase 2 changes that). |
| `service.py::ReconciliationService.update_mapping` and `::save_decision_batch` | Both look up confidence in `previous.candidates` (`score / 100`) and copy `previous.candidates` into the new decision. `update_mapping` requires an existing entry. | Look up the score in the cache under the project lock. Keep the existing-entry requirement in Phase 1. |
| `service.py::ReconciliationService.delete_decision` | Removes the catalog entry. | No cache change. Cached rows for the key stay. |
| `service.py::ReconciliationService.delete_specification` and `::replace_catalog` | `delete_specification` serves `DELETE .../mapping-registry/{entity}/{field}`. `replace_catalog` serves `PUT .../reconciliation` and `PUT .../reconciliation/raw` (the YAML editor) and computes `removed_owners`. | Delete the cache files for the removed specifications after the catalog save succeeds. |
| `service.py::export_to_mapping`, `api/v1/endpoints/reconciliation.py::suggest_entities` | Do not read stored candidates. | No change. |
| `backend/app/services/project/project_operations.py::copy_project`, `::delete_project`; `project_service.py` (`rglob("shapeshifter.yml")`) | Copy uses `shutil.copytree`; delete archives the whole folder; project discovery looks only for `shapeshifter.yml`. | `.cache/` is copied and archived with the project and is not mistaken for a project. No change. |
| `pyproject.toml` | `pandas>=2.3.3` and `pyarrow>=17.0.0` are dependencies. | No new dependency. |
| `scripts/project/generate_schemas.py` → `frontend/src/schemas/reconciliationSchema.json` | Generated from `EntityResolutionCatalog` and `EntityResolutionSet`. `make check-schemas` fails at baseline: the committed file still lists the candidate `type` property removed in PR #865. | Regenerate the file after the DTO change; this also clears the existing drift. |
| `frontend/src/types/reconciliation.ts::ResolvedEntityPair.candidates` | Required in the catalog entry type. No component reads candidates from catalog entries; grid and dialogs read `ReconciliationPreviewRow.candidates`. | Remove the field from `ResolvedEntityPair` only. |
| Tests that seed candidates in the catalog: `backend/tests/api/v1/test_reconciliation_decisions.py::_write_catalog`, `test_reconciliation_decisions_batch.py::test_batch_preserves_existing_decision_metadata`, `backend/tests/services/test_reconciliation_service.py` (`test_auto_reconcile_entity_proposes_high_scores`, `test_rerun_retains_operator_decisions`, `test_decision_saved_during_matching_is_not_overwritten`), `test_reconciliation_catalog_loading.py::test_candidate_type_in_an_existing_catalog_is_ignored_and_not_saved_again`, `frontend/src/stores/__tests__/reconciliation.test.ts` (catalog fixture with `candidates: []`) | They write or assert `candidates` inside catalog entries. | Rewrite them to seed and assert the cache file. |
| `docs/DESIGN.md` (reconciliation catalog paragraph), `docs/other/RECONCILIATION_GUIDE.md` (Decision Records example), `docs/USER_GUIDE.md` (mapping sidecar paragraph) | Describe candidates as stored in the catalog. | Update in this phase, per the phase plan's cross-phase rule. |

## Scope

**In scope**

- A new candidate cache module that reads, merges, writes and deletes one Feather file per specification.
- Removing `candidates` from the catalog domain model, DTO, mapper, generated JSON schema and frontend catalog type.
- Candidate search, preview, single-row save and batch save reading and writing candidates through the cache.
- Deleting the cache file when a specification is removed through the delete route or the whole-catalog / YAML editor save.
- Backend tests for each behavior above, updates to existing tests and fixtures, and documentation of the shipped storage.

**Out of scope**

- Removing `proposed` entries without notes, returning rows without an entry as `proposed`, single-row save without an entry, and the frontend pre-save comparison (Phase 2).
- Protection against simultaneous edits, conversion of existing candidate lists, and detection of outdated candidates (proposal non-goals).
- Changes to preview row and search result shapes, export, the mapping sidecar, or the specification mapping count.

**Affected components:** backend reconciliation service and catalog manager, reconciliation DTOs and mapper, core reconciliation model, generated reconciliation JSON schema, frontend reconciliation types, backend and frontend tests, three documentation files. No API route is added or changed.

## Work Breakdown

If the verified repository state conflicts with this plan during implementation, stop and report the evidence instead of choosing a different design.

### Area 1: Add the candidate cache

**Objective:** A tested module stores candidates for one specification in one Feather file inside the project folder.

**Affected code:** `backend/app/services/reconciliation/candidate_cache.py` (`NEW`), `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager`, `backend/tests/services/test_reconciliation_candidate_cache.py` (`NEW`).

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Implement `CandidateCache`.
  * **Target:** `backend/app/services/reconciliation/candidate_cache.py` (`NEW`), class `CandidateCache`.
  * **Current → required:** No cache exists → a class constructed with a cache folder (`Path`) that provides:
    * `path(entity_name, target_field) -> Path`: returns `<folder>/<entity>--<target_field>.feather`. Each name is encoded so that every character outside `[A-Za-z0-9_.]` (including `-`, `/`, `\`) becomes `%XX` of its UTF-8 bytes. The separator `--` therefore cannot occur inside an encoded name, so two specifications never map to one file. Raise `ValueError` for an empty name. Check that the resolved path's parent is the resolved folder.
    * `read(entity_name, target_field) -> dict[str, list[core.ResolutionCandidate]]`: returns candidates grouped by `local_key_value`, in file row order. A missing file returns `{}`. A file that cannot be read or lacks a required column returns `{}` and logs a warning with `loguru.logger` (catch `OSError`, `pyarrow.ArrowException`, `KeyError`, `ValueError`).
    * `replace(entity_name, target_field, searched: dict[str, list[core.ResolutionCandidate]]) -> None`: reads the current rows, drops every row whose key is in `searched`, appends the new rows for those keys in the given order, and writes the file. A key with an empty list only removes its rows. Creates the folder when missing.
    * `delete(entity_name, target_field) -> bool`: removes the file; returns whether it existed.
  * **Implementation:** Write with `pyarrow.feather.write_feather` to a `tempfile.NamedTemporaryFile(dir=folder, prefix=".", suffix=".tmp", delete=False)`, then `os.replace`; unlink the temporary file on failure, as in `EntityMappingManager.save_catalog`. Use one explicit `pyarrow.schema`: `local_key_value`, `id`, `name` as `string`; `score`, `distance_km` as `float64`; `match` as `bool`; `description` as `string`; all except `local_key_value`, `id`, `name` nullable. Read with `pyarrow.feather.read_table(...).to_pylist()`. The class does not lock; callers hold the project lock for `replace` and `delete`.
  * **Constraints:** No reference to `backend.*` from `src/`. Type hints on every method. Docstrings state behavior directly.
  * **Validation:** `V-1`.

* [x] `T1.2` **Change:** Give the catalog manager access to the cache for a project.
  * **Target:** `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager.candidate_cache` (new method).
  * **Current → required:** None → `candidate_cache(project_name) -> CandidateCache` returns a cache for `self._get_default_catalog_filename(project_name).parent / ".cache" / "candidates"`.
  * **Implementation:** Add the constant `CANDIDATE_CACHE_DIR = Path(".cache") / "candidates"` on the class and build the path from it.
  * **Validation:** `V-1` (path under the project folder), `V-2`.

* [x] `T1.3` **Change:** Test the cache module.
  * **Target:** `backend/tests/services/test_reconciliation_candidate_cache.py` (`NEW`).
  * **Implementation:** Use `tmp_path` and `core.ResolutionCandidate` values. Cases are listed under `V-1`.
  * **Validation:** `V-1`.

**Completion evidence:** `V-1` passes.

### Area 2: Store and read candidates through the cache

**Objective:** Search, preview and both save paths use the cache; catalog entries have no `candidates`.

**Affected code:** `src/reconciliation/model.py::ResolvedEntityPair`, `backend/app/models/reconciliation.py::ResolvedEntityPair`, `backend/app/mappers/reconciliation_mapper.py::mapping_item_to_domain` / `::mapping_item_to_dto`, `backend/app/services/reconciliation/service.py::auto_reconcile_entity` / `::get_reconciliation_preview` / `::update_mapping` / `::save_decision_batch`, and the tests listed under `V-2` to `V-4`.

**Dependencies:** Area 1. Tasks `T2.1` to `T2.5` ship together; removing the field alone breaks the service.

**Tasks:**

* [x] `T2.1` **Change:** Remove `candidates` from catalog entries.
  * **Target:** `src/reconciliation/model.py::ResolvedEntityPair.candidates`, `backend/app/models/reconciliation.py::ResolvedEntityPair.candidates`, `backend/app/mappers/reconciliation_mapper.py::mapping_item_to_domain`, `::mapping_item_to_dto`.
  * **Current → required:** Entries carry candidates → entries carry none. A catalog file that still has `candidates` keys loads (Pydantic ignores the unknown key) and the next save writes no `candidates` key.
  * **Constraints:** Keep `ReconciliationCandidate`, `ReconciliationPreviewRow.candidates`, `AutoReconcileResult.candidates` and `candidate_id` unchanged.
  * **Validation:** `V-3`, `V-5`.

* [x] `T2.2` **Change:** Write search results to the cache.
  * **Target:** `service.py::ReconciliationService.auto_reconcile_entity`.
  * **Current → required:** Candidates are stored on `proposed` entries and copied from decided entries → candidates go to the cache; entries are still created as `proposed`, without candidates, and keep their notes.
  * **Implementation:**
    1. In the loop over `query_data.row_keys`, skip decided keys without setting `candidate_map`. For searched keys, set `candidate_map[key]` to the service result and add the candidates (as `core.ResolutionCandidate` via `ReconciliationMapper.candidate_to_domain`) to a local `searched` dict. Add the `proposed` entry without `candidates`.
    2. Inside the existing `with self.project_service._get_lock(project_name):` block, get `cache = self.catalog_manager.candidate_cache(project_name)` and `cached = cache.read(entity_name, target_field)`. For every key whose latest entry is not `proposed` (decided before the search, or decided during it), set `candidate_map[key]` from `cached.get(key, [])` converted with `candidate_to_dto`, and remove the key from `searched`.
    3. Call `cache.replace(entity_name, target_field, searched)` before `save_catalog`. Keep the current `proposed` / `unmatched` calculation.
  * **Constraints:** Keys skipped because of row errors or omitted query results keep their cached rows. A failed catalog save after the cache write leaves extra cached candidates, which is harmless.
  * **Validation:** `V-2`, `V-4`.

* [x] `T2.3` **Change:** Read preview candidates from the cache.
  * **Target:** `service.py::ReconciliationService.get_reconciliation_preview`.
  * **Current → required:** `mapping.candidates` → `cached.get(key, [])` when the row has a catalog entry, `[]` otherwise.
  * **Implementation:** Read once per request with `await asyncio.to_thread(cache.read, entity_name, target_field)` so the event loop is not blocked. No lock; the rename keeps reads whole.
  * **Constraints:** Row shape unchanged. A missing or unreadable file gives rows with no candidates; a `proposed` row without candidates is shown as unresolved by the existing frontend rule in `ReconciliationGrid.vue`.
  * **Validation:** `V-2`, `V-4`.

* [x] `T2.4` **Change:** Take single-row confidence from the cache.
  * **Target:** `service.py::ReconciliationService.update_mapping` (also used by `mark_as_unmatched`).
  * **Current → required:** Score from `previous.candidates` → score from `cache.read(...)[local_key_value]`, read under the project lock; no `candidates=` argument on the new decision. A missing score or unknown `candidate_id` still gives `confidence=None`.
  * **Constraints:** The existing-entry check (`"run matching first"`) stays.
  * **Validation:** `V-4`.

* [x] `T2.5` **Change:** Take batch confidence from the cache.
  * **Target:** `service.py::ReconciliationService.save_decision_batch`.
  * **Current → required:** Score from `previous.candidates`, only when `previous` exists → score from the cache read once under the project lock, for every accepted draft; no `candidates=` argument.
  * **Validation:** `V-4`.

* [x] `T2.6` **Change:** Update tests that store candidates in catalog entries.
  * **Target:** `backend/tests/services/test_reconciliation_service.py` (`test_auto_reconcile_entity_proposes_high_scores`, `test_rerun_retains_operator_decisions`, `test_decision_saved_during_matching_is_not_overwritten`); `backend/tests/api/v1/test_reconciliation_decisions.py::_write_catalog`; `backend/tests/api/v1/test_reconciliation_decisions_batch.py::test_batch_preserves_existing_decision_metadata`.
  * **Implementation:** Seed candidates with `CandidateCache(...).replace(...)` at `<project dir>/.cache/candidates`, and assert cached rows instead of `decision.candidates`. Add the new cases listed under `V-2` and `V-4`.
  * **Validation:** `V-2`, `V-4`.

**Completion evidence:** `V-2`, `V-3` and `V-4` pass, and a catalog written by a search contains no `candidates` key.

### Area 3: Remove the cache file with its specification

**Objective:** Removing a specification removes only its cache file.

**Affected code:** `service.py::ReconciliationService.delete_specification`, `::replace_catalog`, `backend/tests/api/v1/test_reconciliation_specifications.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T3.1` **Change:** Delete the cache file in `delete_specification`.
  * **Target:** `service.py::ReconciliationService.delete_specification`.
  * **Current → required:** Removes the entry and owned sidecar links → also calls `candidate_cache(project_name).delete(entity_name, target_field)` after `save_catalog` returns, still under the lock.
  * **Constraints:** On a failed catalog save the file stays, together with the specification.
  * **Validation:** `V-4`.

* [x] `T3.2` **Change:** Delete cache files for specifications removed by a whole-catalog save.
  * **Target:** `service.py::ReconciliationService.replace_catalog`.
  * **Current → required:** Computes `removed_owners` and cleans sidecar links → also deletes the cache file of each `(entity_name, target_field)` in `removed_owners` after `save_catalog` returns.
  * **Constraints:** Covers `PUT /projects/{project_name}/reconciliation` and `PUT /projects/{project_name}/reconciliation/raw` (YAML editor). Files of kept specifications are untouched.
  * **Validation:** `V-4`.

**Completion evidence:** The `V-4` deletion cases pass.

### Area 4: Align the generated schema and frontend type

**Objective:** The YAML editor schema and frontend catalog type no longer describe `candidates` on catalog entries.

**Affected code:** `frontend/src/schemas/reconciliationSchema.json` (generated), `frontend/src/types/reconciliation.ts::ResolvedEntityPair`, `frontend/src/stores/__tests__/reconciliation.test.ts`.

**Dependencies:** `T2.1`.

**Tasks:**

* [x] `T4.1` **Change:** Regenerate the reconciliation schema.
  * **Target:** `frontend/src/schemas/reconciliationSchema.json`.
  * **Implementation:** Run `make generate-schemas`. The diff must only remove the entry `candidates` property and the stale candidate `type` property; if other schemas change, stop and report.
  * **Validation:** `V-6`.

* [x] `T4.2` **Change:** Remove `candidates` from the frontend catalog entry type.
  * **Target:** `frontend/src/types/reconciliation.ts::ResolvedEntityPair`; the catalog fixture in `frontend/src/stores/__tests__/reconciliation.test.ts` (`candidates: []` inside `mapping`).
  * **Constraints:** Keep `ReconciliationPreviewRow.candidates` and `AutoReconcileResult.candidates`.
  * **Validation:** `V-7`.

**Completion evidence:** `V-6` and `V-7` pass.

### Area 5: Document the shipped storage

**Objective:** Documentation says where candidates are stored and that the cache can be deleted.

**Affected code:** `docs/DESIGN.md` (reconciliation catalog paragraph), `docs/other/RECONCILIATION_GUIDE.md` (Decision Records), `docs/USER_GUIDE.md` (mapping sidecar paragraph).

**Dependencies:** Areas 2 and 3.

**Tasks:**

* [x] `T5.1` **Change:** Update the three documents.
  * **Implementation:** In `DESIGN.md`, state that candidates are stored per specification in `<project>/.cache/candidates/` as Feather files, that the catalog holds specifications, decisions and notes, and that a missing cache means running the search again; follow `.github/instructions/design.instructions.md`. In `RECONCILIATION_GUIDE.md`, remove `candidates` from the Decision Records example and add one sentence on the cache. In `USER_GUIDE.md`, change "Reconciliation candidates and review choices are held separately in `shapeshifter.reconciliation.yml`" to name both files.
  * **Constraints:** Do not describe Phase 2 behavior (catalog still has one entry per searched row).
  * **Validation:** `V-10`.

**Completion evidence:** `V-10` passes and the three documents describe Phase 1 storage.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
| --- | --- | --- | --- |
| `PH1-AC-1` | `T2.1`, `T2.2`, `T2.6` | `V-2`, `V-4` | After a search, the catalog YAML has no `candidates` key and the cache file holds the returned candidates. |
| `PH1-AC-2` | `T1.1`, `T1.2`, `T2.2`, `T2.3`, `T2.6` | `V-1`, `V-2`, `V-4`, `V-9` | Search result and preview return the searched candidates; after services are recreated, preview returns the same candidates. |
| `PH1-AC-3` | `T2.4`, `T2.5`, `T2.6` | `V-4`, `V-9` | Single-row and batch accept of a cached candidate save `score / 100` as confidence. |
| `PH1-AC-4` | `T1.1`, `T2.2`, `T2.3`, `T2.6` | `V-1`, `V-2`, `V-4` | A rerun and a deleted or corrupt cache file leave accepted, rejected, local-only decisions and notes unchanged; preview succeeds with empty candidates. |
| `PH1-AC-5` | `T1.1`, `T3.1`, `T3.2` | `V-1`, `V-4` | Delete route and whole-catalog save remove only the removed specification's file; similar names do not share files. |
| `PH1-AC-6` | `T2.1`, `T4.1` | `V-3`, `V-6` | A catalog with `candidates` loads and is saved without them; the generated schema has no entry `candidates`. |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
| --- | --- | --- | --- | --- | --- |
| `V-1` | Cache unit tests, `backend/tests/services/test_reconciliation_candidate_cache.py` (`NEW`) | `uv run pytest backend/tests/services/test_reconciliation_candidate_cache.py -v` | `PH1-AC-2`, `PH1-AC-4`, `PH1-AC-5` | Pass | Not run: file does not exist |
| `V-2` | Service tests, `backend/tests/services/test_reconciliation_service.py` | `uv run pytest backend/tests/services/test_reconciliation_service.py -v` | `PH1-AC-1`, `PH1-AC-2`, `PH1-AC-4` | Pass | Pass (part of `V-5` baseline) |
| `V-3` | Catalog loading, `backend/tests/services/test_reconciliation_catalog_loading.py` | `uv run pytest backend/tests/services/test_reconciliation_catalog_loading.py -v` | `PH1-AC-6` | Pass | Pass (part of `V-5` baseline) |
| `V-4` | API tests: `backend/tests/api/v1/test_reconciliation_decisions.py`, `test_reconciliation_decisions_batch.py`, `test_reconciliation_specifications.py` | `uv run pytest backend/tests/api/v1/test_reconciliation_decisions.py backend/tests/api/v1/test_reconciliation_decisions_batch.py backend/tests/api/v1/test_reconciliation_specifications.py -v` | `PH1-AC-1` to `PH1-AC-5` | Pass | Pass (part of `V-5` baseline) |
| `V-5` | Reconciliation regression set | `uv run pytest backend/tests/services/test_reconciliation_service.py backend/tests/services/test_reconciliation_catalog_loading.py backend/tests/api/v1/test_reconciliation_decisions.py backend/tests/api/v1/test_reconciliation_decisions_batch.py backend/tests/api/v1/test_reconciliation_specifications.py backend/tests/api/v1/test_reconciliation_selection.py backend/tests/api/v1/test_reconciliation_export.py backend/tests/mappers tests/scripts/test_generate_schemas.py backend/tests/integration/test_feature_type_reconciliation_workflow.py backend/tests/integration/test_location_reconciliation_workflow.py backend/tests/integration/test_manifest_driven_reconciliation_grouped_parity.py backend/tests/integration/test_site_reconciliation_end_to_end.py -q` | Existing behavior | Pass, plus the new tests | Pass: 366 passed, 4 skipped |
| `V-6` | Generated schema in sync | `make check-schemas` | `PH1-AC-6` | All schemas in sync | Fail: `reconciliationSchema.json` out of sync (stale candidate `type` property from PR #865); fixed by `T4.1` |
| `V-7` | Frontend type check and reconciliation tests | `cd frontend && npx vue-tsc --noEmit && npx vitest run src/stores/__tests__/reconciliation.test.ts src/components/reconciliation` | Existing behavior | No type errors; tests pass | Pass: type check clean; 8 files, 124 tests passed |
| `V-8` | Formatting, lint, layer rule | `make lint` | Code quality | Pass | Not run: whole-repository lint is slow; run after implementation |
| `V-9` | Running application (`VM-2`) | `make backend-run` and `make frontend-run`. In a project with a large entity: run candidate search; open review and confirm candidates show; accept one candidate; confirm the saved decision shows a confidence; confirm `shapeshifter.reconciliation.yml` has no `candidates:` and `.cache/candidates/<entity>--<field>.feather` exists; restart the backend; open review again and confirm the same candidates show | `PH1-AC-2`, `PH1-AC-3` | As described | Not run: manual check after implementation |
| `V-10` | Documentation links | `make check-doc-links` | Documentation | Pass | Not run: no documentation change yet |

**New and changed test cases**

- `V-1` (`test_reconciliation_candidate_cache.py`, `NEW`):
  - `read` of a missing file returns `{}`.
  - Round trip keeps candidate order and `None` values for `score`, `match`, `description`, `distance_km`.
  - `replace` for key `A` keeps rows for key `B`; an empty list for `A` removes `A`'s rows.
  - A file with random bytes, and a Feather file without the `id` column, return `{}` and log a warning (use `caplog` or a `loguru` sink).
  - `path("a-", "b")` differs from `path("a", "-b")`; `path("../x", "y/z")` resolves inside the folder; an empty name raises `ValueError`.
  - A failed write (patch `os.replace` to raise `OSError`) leaves the old file unchanged and no `*.tmp` file in the folder.
  - `delete` removes only the named file and returns `False` when it is absent.
  - `EntityMappingManager(project_service=MagicMock(), config_dir=tmp_path).candidate_cache("p").path("e", "f")` is under `tmp_path / "p" / ".cache" / "candidates"`.
- `V-2` (`test_reconciliation_service.py`):
  - `test_auto_reconcile_entity_proposes_high_scores`: assert the catalog entry is `proposed`, the YAML file has no `candidates` key, and the cache holds `https://w3id.org/sead/id/site/123` for `SITE001`.
  - `test_rerun_retains_operator_decisions`: seed cache rows `old` for `A`–`D`; after the reruns, `A`–`C` keep their status, target and notes, the cache still holds `old` for `A`–`C`, `new` for `D`, and `result.candidates["A"][0].id == "old"`.
  - `test_decision_saved_during_matching_is_not_overwritten`: seed cache `old` for `A`; after the search the cache still holds `old` for `A` and `result.candidates["A"][0].id == "old"`.
  - `NEW` case: delete the cache file between search and preview; preview returns rows with `candidates == []` and decisions unchanged.
  - `NEW` case: write random bytes to the cache file; preview succeeds with empty candidates and a new search replaces the file.
- `V-3` (`test_reconciliation_catalog_loading.py`): rename `test_candidate_type_in_an_existing_catalog_is_ignored_and_not_saved_again` to `test_candidates_in_an_existing_catalog_are_ignored_and_not_saved_again`; assert the loaded catalog loads and the saved entry has no `candidates` key.
- `V-4`:
  - `test_reconciliation_decisions.py::_write_catalog`: write entries without `candidates` and seed the four candidates for `A` into the cache. Existing assertions on confidence `0.82`, `None` for a score-less candidate, and preview `candidates[0]["score"] == 82` stay. Replace `len(decision["candidates"]) == 4` with a check that the response entry has no `candidates` key and the cache still has four rows for `A`.
  - `NEW` case in the same file: after seeding the cache, call `_reset_services()` and request the preview again; candidates are unchanged (restart).
  - `test_reconciliation_decisions_batch.py::test_batch_preserves_existing_decision_metadata`: seed the candidate in the cache; keep the confidence `0.9` assertion; assert the saved entry has no `candidates` key.
  - `test_reconciliation_specifications.py`, `NEW` cases: deleting specification `site.site_name` through `DELETE .../mapping-registry/site/site_name` removes its cache file and keeps a second specification's file; a `PUT .../reconciliation` that omits one of two specifications removes only that file; a catalog write failure (as in `test_catalog_write_failure_reports_partial_cleanup`) keeps the file.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
| --- | --- | --- | --- |
| Candidate cache module | `backend/app/services/reconciliation/candidate_cache.py` (`NEW`) | `T1.1` | `V-1` passes |
| Cache path accessor | `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager.candidate_cache` | `T1.2` | `V-1` passes |
| Cache tests | `backend/tests/services/test_reconciliation_candidate_cache.py` (`NEW`) | `T1.3` | `V-1` passes |
| Catalog entry without candidates | `src/reconciliation/model.py`, `backend/app/models/reconciliation.py`, `backend/app/mappers/reconciliation_mapper.py` | `T2.1` | `V-3` passes |
| Service using the cache | `backend/app/services/reconciliation/service.py` (`auto_reconcile_entity`, `get_reconciliation_preview`, `update_mapping`, `save_decision_batch`, `delete_specification`, `replace_catalog`) | `T2.2`–`T2.5`, `T3.1`, `T3.2` | `V-2`, `V-4` pass |
| Updated backend tests | `backend/tests/services/test_reconciliation_service.py`, `test_reconciliation_catalog_loading.py`, `backend/tests/api/v1/test_reconciliation_decisions.py`, `test_reconciliation_decisions_batch.py`, `test_reconciliation_specifications.py` | `T2.6`, `T3.1`, `T3.2` | `V-2`–`V-5` pass |
| Regenerated schema | `frontend/src/schemas/reconciliationSchema.json` | `T4.1` | `V-6` passes |
| Frontend catalog type | `frontend/src/types/reconciliation.ts`, `frontend/src/stores/__tests__/reconciliation.test.ts` | `T4.2` | `V-7` passes |
| Documentation | `docs/DESIGN.md`, `docs/other/RECONCILIATION_GUIDE.md`, `docs/USER_GUIDE.md` | `T5.1` | `V-10` passes |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| Area 1: Add the candidate cache | Done | None | `V-1` passes |
| Area 2: Store and read candidates through the cache | Done | Area 1 | `V-2` to `V-4` pass |
| Area 3: Remove the cache file with its specification | Done | Area 1 | `V-4` deletion cases pass |
| Area 4: Align the generated schema and frontend type | Done | `T2.1` | `V-6` and `V-7` pass; existing schema drift cleared |
| Area 5: Document the shipped storage | Done | Areas 2, 3 | `V-10` passes |

## Validation Results

Run on 2026-12-03 on branch `reconciliation-candidate-cache`, commit `8fe1b394` plus the uncommitted Phase 1 changes.

| ID | Result |
| --- | --- |
| `V-1` | Pass: 15 passed |
| `V-2` | Pass: 90 passed |
| `V-3` | Pass: 8 passed |
| `V-4` | Pass: 61 passed |
| `V-5` | Pass: 386 passed, 4 skipped |
| `V-6` | Pass: all schemas in sync |
| `V-7` | Pass: type check clean; 8 files, 124 tests passed |
| `V-8` | Pass: `make lint`, after silencing an existing `pylint` `invalid-name` warning for `_YAML_LOADER` in `mapping_manager.py` |
| `V-9` | Pass: run on commit `4e5bff54`; details below |
| `V-10` | Pass: documentation links are valid |

Also run: `uv run pytest tests backend/tests scripts/tests`: 6289 passed, 37 skipped.

**`V-9` in the running application**

Setup: a copy of the `Riia_copy_Brunos-Strucke` project with a new `site.site_name` specification (7,511 rows), a backend and Vite dev server on separate ports, `sead_authority_service` run locally against SEAD staging with the read-only user, and the interface driven in headless Chromium.

- Candidate search took 21 s and reported 7,511 proposed rows, 4,087 without candidates and no row errors.
- `shapeshifter.reconciliation.yml` had 7,511 entries and no `candidates:` key. `.cache/candidates/site--site_name.feather` (298 KB) held 6,083 candidates for 3,424 rows.
- Review showed the candidates. Accepting site 4184 saved `confidence: 0.3182` for the cached score 31.82.
- After a backend restart, review showed the same candidates for the accepted row and for a proposed row. The catalog and cache file were unchanged.

**Acceptance criteria:** `PH1-AC-1` to `PH1-AC-6` are covered by passing tests. `V-9` also covers `PH1-AC-1` to `PH1-AC-3`.

**Deviations**

- `T4.1`: the schema diff removes the whole `ReconciliationCandidate` definition, which held the stale `type` property. Only the removed entry property referred to it. No other schema changed.
- One test beyond the listed cases: a batch save takes the confidence value from the cache for a row without a catalog entry (`T2.5`).

Phase 2 of the phase plan applies unchanged.

**Follow-up (not changed here)**

- The Decision Records example in `docs/other/RECONCILIATION_GUIDE.md` has two entries with the same `local_key_value`, which the catalog model rejects.
- If removing a cache file fails after the catalog is saved, the request reports an error although the specification is already removed.

## Definition Of Done

* [x] `PH1-AC-1` to `PH1-AC-6` each have passing validation evidence as mapped above.
* [x] All tasks `T1.1`–`T5.1` and all deliverables are complete.
* [x] `V-1` to `V-8` and `V-10` pass; `V-9` was performed in the running application and its result recorded here.
* [x] Existing behavior is covered by `V-5` and `V-7`: decisions survive reruns, preview and search result shapes are unchanged, export is unaffected.
* [x] The generated schema, frontend type and three documents match the shipped storage.
* [x] Deviations and follow-up work are recorded in this plan; the phase plan's Phase 2 still applies unchanged or its changes are noted.
* [x] No open question affects implementation, correctness or validation.

## Risks And Open Questions

- **Search and save hold the lock longer.** Reading and writing the cache adds a few milliseconds for the measured largest specification (about 3 ms read, 510 KB file). No action needed unless `V-9` shows a visible delay.
- **Stale cache for a recreated specification.** If a specification is removed by editing the catalog file outside the application and later created again with the same names, its old cache file remains. In Phase 1 preview shows candidates only for rows with a catalog entry, and a new search replaces the rows for every searched key, so stale rows do not reach review. No change planned.
- **Project archives grow.** `delete_project` archives the whole folder, including `.cache/`. Accepted; the cache is part of the project folder by design.
- No open questions.
