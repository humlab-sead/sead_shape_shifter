# Reconciliation Info Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an **Info** tab to the reconciliation decision pane that shows the source row beside the matched SEAD record, plus the row's saved and unsaved state.

**Architecture:** The SEAD Authority Service adds the record values as a `json` key in its `/flyout/entity` response. A new Shape Shifter backend endpoint turns that into a record with `name`, `description` and `fields`. The pane fetches it only while the Info tab is open and renders it in a new presentational component.

**Tech Stack:** FastAPI, Pydantic v2, httpx, pytest; Vue 3 `<script setup>`, Pinia, Vuetify 3, Vitest.

**Spec:** [RECONCILIATION_INFO_TAB.md](RECONCILIATION_INFO_TAB.md). Read it with this plan.

## Phase Summary

- One phase; the proposal has no phase plan, so tasks map directly to its `P-AC-*` criteria.
- **Readiness:** Validated.
- **Dependency:** Task 1 is in `sead_authority_service` (a separate repository, normally beside this one). Tasks 2 to 5 can be built and tested without it; record values appear only against a service that has Task 1.

Acceptance criteria are `P-AC-1` to `P-AC-8` in the proposal.

## Global Constraints

- Candidates stays the default tab for a row that has candidates.
- Shape Shifter does not display HTML from the Authority Service or read values out of it.
- A value that was not returned is shown as `—`. Planned or inferred values are not shown as SEAD values.
- A missing or failing record response does not block matching or deciding.
- No record is requested until the Info tab is open.
- Error messages do not repeat the Authority Service's exception text.
- Absolute imports; line length 140; `@pytest.mark.asyncio` for async tests; type hints on all functions.
- Non-goals: score breakdown, changes to `/records/{type}/details`, changes to scoring, decisions or the sidecar, bulk record fetching.
- Commit with Conventional Commits, staging named files only. In `sead_authority_service`, create a branch (`flyout-record-values`) from `dev` first. In this repository, work on `reconciliation-info-tab`.

## Review Focus

| Input or condition | Expected behavior | Pinned in |
|---|---|---|
| Source coordinates that are blank, use a decimal comma, or are out of range (`lat` 95) | No distance; the values are still shown as written | Task 4 |
| A reviewer moves to another record before the first request returns | The late response is not shown under the new record | Task 4 |
| The details request fails once and the reviewer comes back to the record | The failure is not cached; the record is requested again | Task 4 |
| A `0` value, such as latitude `0` | Shown as `0`, not as `—` | Task 4 |
| The reviewer opens Info and returns to Search or Browse | The selection and search results are still there, with no repeated search | Task 5 |

## Repository Findings

**Repository basis:** `reconciliation-info-tab` at `1ddd8196`; `sead_authority_service` `dev` at `659296c`; 2026-12-05; both working trees clean apart from this plan.

| Evidence | Finding | Planning implication |
|---|---|---|
| `sead_authority_service/src/suggest.py::render_flyout_preview` | Returns `{"id", "html"}`; `details` holds all values; raises `ValueError` (HTTP 400) when no record | Add one key; nothing else changes |
| `backend/app/clients/reconciliation_client.py::get_entity_preview` | Calls `/flyout/entity`, calls `raise_for_status`; no production caller | Reuse it and translate its errors |
| Same file, `get_service_manifest` | Returns the cached manifest, which has `identifierSpace` | Source of the URI prefix |
| `backend/app/services/reconciliation/service.py::_selection_service_type`, `_raise_selection_failure` | Gives the lower-cased remote type; has no branch for `RecordSelectionNotFoundError` | Handle not-found before calling it |
| `backend/app/utils/error_handlers.py` | `ResourceNotFoundError` 404, `ValidationError` 400, `ReconciliationManifestError` 503 | No new exception types |
| `backend/tests/api/v1/test_reconciliation_selection.py::FakeSelectionClient` | Fake Authority Service for the `selection` routes | Extend it |
| `frontend/.../ReconciliationDecisionPane.vue::showTab` | Changing tabs calls `selection.onModeChange` and `clearSelection` | Opening Info and returning must bypass both |
| Same file, `selected` computed | Accept reads the open tab's selection; `accept()` also serves Alt+Enter | Read the last chooser tab while Info is open |
| `frontend/.../ReconciliationGrid.vue::getCurrentIdSource` | Current ID and its source are computed inside the grid | Move to a util so the pane can use the same rule |
| `ReconciliationReview.vue` | Holds `mappingData`; passes neither it nor a current ID to the pane | Pass a `currentId` prop |

Baseline: `uv run pytest tests/test_suggest.py` (service) passed. The backend selection, client and route authentication tests passed. The frontend suite passed on the merged branch (PR #912).

## Scope

**In scope:** the `json` key; one backend endpoint, its model and route inventory row; the Info tab, the pane header change and their tests; two user documents.

**Out of scope:** the non-goals above.

## Work Breakdown

### Task 1: Return record values from `/flyout/entity` (Authority Service)

**Files:**
- Modify: `sead_authority_service/src/suggest.py` (`render_flyout_preview`)
- Modify: `sead_authority_service/src/api/router.py` (`flyout_entity` docstring)
- Test: `sead_authority_service/tests/test_suggest.py`

**Interfaces:**
- Produces: `GET /flyout/entity?id=<uri>` → `{"id": str, "html": str, "json": {<details_sql column title>: value | null}}`

- [ ] **Step 1: Write the failing test** `test_flyout_entity_returns_record_values`, set up like `test_flyout_entity_valid`, with this mocked row:

```python
row = {"ID": 806, "Place Name": "Uppsala", "Latitude": Decimal("59.8586000000"), "Longitude": None,
       "Location Type": "Parish", "Description": "A description that is longer than sixty characters, so the HTML cuts it."}
...
assert data["json"] == {**row, "Latitude": 59.8586}
assert "html" in data
```

- [ ] **Step 2:** `uv run pytest tests/test_suggest.py -k record_values` → FAIL with `KeyError: 'json'`.
- [ ] **Step 3:** Return `{"id": uri, "html": html, "json": jsonable_encoder(details)}` (`from fastapi.encoders import jsonable_encoder`). Mention the key in both docstrings.
- [ ] **Step 4:** `uv run pytest tests/test_suggest.py tests/api` → PASS; `make tidy`.
- [ ] **Step 5:** Commit `feat(suggest): return record values with the flyout preview`.

### Task 2: Add the record endpoint (Shape Shifter backend)

**Files:**
- Create: `backend/app/services/reconciliation/record_details.py`
- Modify: `backend/app/models/reconciliation.py`, `backend/app/clients/reconciliation_client.py`, `backend/app/services/reconciliation/service.py`, `backend/app/api/v1/endpoints/reconciliation.py`, `docs/AUTHORIZATION_ROUTE_INVENTORY.md`
- Test: `backend/tests/test_reconciliation_client.py`, `backend/tests/api/v1/test_reconciliation_selection.py`

**Interfaces:**
- Consumes: the Task 1 response shape.
- Produces:
  - `ReconciliationRecordDetails(target_id: int (gt=0), type: str, name: str | None, description: str | None, fields: dict[str, Any])`
  - `ReconciliationClient.get_record_values(record_type: str, target_id: int) -> dict[str, Any]` (the `json` object)
  - `record_details_from_values(values: dict[str, Any], record_type: str, target_id: int) -> ReconciliationRecordDetails`
  - `ReconciliationService.get_record_values(project_name: str, entity_name: str, target_field: str, target_id: int) -> ReconciliationRecordDetails`
  - `GET /api/v1/projects/{project_name}/reconciliation/{entity_name}/{target_field}/selection/records/{target_id}`

- [ ] **Step 1: Write failing client tests** in a new class `TestReconciliationClientRecordValues`. Mock `get_service_manifest` to return `{"identifierSpace": "https://w3id.org/sead/id/"}` and `get_entity_preview` per case:

| Case | Assertion |
|---|---|
| `{"id": ..., "html": ..., "json": {"ID": 5112}}` | returns `{"ID": 5112}`; preview called with `https://w3id.org/sead/id/site/5112` |
| response without `json` | raises `RecordSelectionUnsupportedError` |
| `HTTPStatusError` with status 400 | raises `RecordSelectionNotFoundError` |
| `HTTPStatusError` with status 500 | raises `RecordSelectionUnavailableError` |
| `httpx.ConnectError`, `httpx.TimeoutException` | raises `RecordSelectionUnavailableError` |
| manifest without `identifierSpace`; body that is not JSON (`ValueError`); `json` that is not an object | raises `RecordSelectionProtocolError` |

- [ ] **Step 2: Write failing route tests** in a new class `TestSelectionRecordRoute`. Give `FakeSelectionClient` a `values: dict | None` argument and a `get_record_values` method that records `(record_type, target_id)`, raises `failure`, and raises `RecordSelectionNotFoundError` when `values` is `None`.

```python
values = {"ID": 5112, "Name": "Birka", "Description": "Sediments.", "Latitude": 59.33621,
          "Longitude": 17.545465, "National ID": None, "place_names": "Sweden, Uppland", "Types": "x"}
assert response.json() == {
    "target_id": 5112, "type": "feature_type", "name": "Birka", "description": "Sediments.",
    "fields": {"latitude": 59.33621, "longitude": 17.545465, "national_id": None,
               "place_name": "Sweden, Uppland", "Types": "x"},
}
assert fake.details_calls == [] and fake.capability_calls == []
```

Further cases:
- name fallback, parametrized over `Place Name`, `Region`, `Title`; the column used for `name` is not repeated in `fields`
- none of those columns, or only blank values → `name` is `None`
- not found → 404; unsupported → 400 `RECORD_SELECTION_UNSUPPORTED`; unavailable → 503 `RECORD_SELECTION_UNAVAILABLE`
- catalog without a service type → 400
- target ID `0`, `-1`, `abc`, `2147483648` → 422
- anonymous request → 401

- [ ] **Step 3:** `uv run pytest backend/tests/test_reconciliation_client.py backend/tests/api/v1/test_reconciliation_selection.py -k "RecordValues or SelectionRecordRoute"` → FAIL.
- [ ] **Step 4: Implement.**
  - Client: build `f"{identifierSpace}{record_type}/{target_id}"`, call `get_entity_preview`, translate errors as in the table, with fixed messages (for the missing key: `The reconciliation service does not provide record values.`).
  - `record_details.py`: `name` is the first non-blank of `("Name", "Place Name", "Region", "Title")`; `description` is `Description`; `fields` is every other column except `ID`, with `{"Latitude": "latitude", "Longitude": "longitude", "National ID": "national_id", "place_names": "place_name"}` applied to the keys.
  - Service: `_selection_service_type`, then the client call. Raise `ResourceNotFoundError` for `RecordSelectionNotFoundError`; pass other `RecordSelectionServiceError`s to `_raise_selection_failure`.
  - Router: next to the other `selection` routes, `require_project(Action.READ)`, `@handle_endpoint_errors`, `target_id: Annotated[int, Path(gt=0, le=2147483647)]`.
  - Inventory: add the `GET` row with `project:read`.
- [ ] **Step 5:** `uv run pytest backend/tests/test_reconciliation_client.py backend/tests/api/v1/test_reconciliation_selection.py backend/tests/authorization/test_route_authentication.py` → PASS. Run `make generate-schemas` and `make tidy`.
- [ ] **Step 6:** Commit `feat(reconciliation): return one SEAD record's values`, including any regenerated schema files.

### Task 3: Share the current ID rule (frontend)

**Files:**
- Create: `frontend/src/utils/reconciliationCurrentId.ts`
- Modify: `frontend/src/components/reconciliation/ReconciliationGrid.vue`
- Test: `frontend/src/utils/__tests__/reconciliationCurrentId.test.ts`

**Interfaces:**
- Produces:
  - `interface CurrentIdSource { label: string; description: string; icon: string; verificationIcon?: string; verificationColor?: string }`
  - `currentIdOf(row: ReconciliationPreviewRow, mappingData: MappingEntityResponse | null): { id: unknown; source: CurrentIdSource }`

- [ ] **Step 1: Write failing tests:** committed manual link → its `target_id` and label `Manual`; uncommitted link → the row's `public_id` value and `Normalized`; committed reconciliation link with and without `verified_at` → `Reconciled · verified` / `Reconciled · unverified`; `import` → `Imported`; `mappingData` `null` → `id` `null`, `Unavailable`.
- [ ] **Step 2:** From `frontend/`, `pnpm vitest run src/utils/__tests__/reconciliationCurrentId.test.ts` → FAIL.
- [ ] **Step 3:** Move `getCurrentIdSource` and the committed-link logic from the grid's `baseRows` into the util; the grid calls `currentIdOf`. Labels, descriptions and icons are unchanged.
- [ ] **Step 4:** `pnpm vitest run src/utils src/components/reconciliation` → PASS.
- [ ] **Step 5:** Commit `refactor(reconciliation): share the current ID rule`.

### Task 4: Build the record request, comparison and Info component (frontend)

**Files:**
- Create: `frontend/src/utils/reconciliationInfo.ts`, `frontend/src/composables/useRecordDetails.ts`, `frontend/src/components/reconciliation/ReconciliationInfoTab.vue`
- Modify: `frontend/src/types/reconciliation.ts`, `frontend/src/api/reconciliation.ts`, `frontend/src/stores/reconciliation.ts`
- Test: `frontend/src/utils/__tests__/reconciliationInfo.test.ts`, `frontend/src/composables/__tests__/useRecordDetails.test.ts`, `frontend/src/components/reconciliation/__tests__/ReconciliationInfoTab.test.ts`

**Interfaces:**
- Consumes: the Task 2 route.
- Produces:
  - `interface ReconciliationRecordDetails { target_id: number; type: string; name: string | null; description: string | null; fields: Record<string, unknown> }`
  - API `getSelectionRecord(projectName, entityName, targetField, targetId: number)` and store `loadRecordDetails(...)` with the same arguments, both `Promise<ReconciliationRecordDetails>`
  - `type RecordOrigin = 'selected candidate' | 'selected record' | 'staged' | 'saved' | 'current'`
  - `interface CompareLine { label: string; sourceColumn: string | null; sourceValue: unknown; recordValue: unknown }`
  - `compareLines(row, targetField: string, propertyMappings: Record<string, string>, record: ReconciliationRecordDetails | null): CompareLine[]`
  - `distanceKm(row, propertyMappings, record): number | null`
  - `sourceColumns(row): [string, unknown][]`
  - `formatInfoValue(value: unknown): string`
  - `useRecordDetails({ scope: () => [string, string, string], targetId: () => number | null, active: () => boolean })` → `{ record, state, error }`, with `state: Ref<'idle' | 'loading' | 'ready' | 'error'>` and `error: Ref<string>`
  - `ReconciliationInfoTab` props: `row`, `targetField: string`, `propertyMappings`, `targetId: number | null`, `origin: RecordOrigin | null`, `noRecordReason: string`, `record`, `state`, `error: string`, `saved: string`, `unsaved: string`, `currentId: { id: unknown; source: CurrentIdSource } | null`, `parentLabel: string | null`

- [ ] **Step 1: Write failing util tests.**
  - `compareLines`: first line label `name` with the `targetField` value and `record.name`; one line per mapping, in mapping order, labelled with the property ID and its source column; a property without a record field (`country`) has `recordValue` `undefined`; unmapped record fields follow with `sourceColumn` `null`; last line `description` with no source column; `record` `null` still gives the name and mapped lines.
  - `distanceKm`: source `{lat: '59.3350', lon: '17.5440'}` and record `59.33621, 17.545465` → `toBeCloseTo(0.16, 2)`; identical points → `0`; `null` for a missing mapping, a missing record value, `''`, `'59,335'`, `lat` 95 or `lon` 190.
  - `sourceColumns`: leaves out `local_key_value`, `parent_key`, `group_child_keys`, `status`, `target_id`, `candidate_id`, `confidence`, `notes`, `curated_values`, `curation_source_values`, `candidates`, `errors`; keeps column order.
  - `formatInfoValue`: `null`, `undefined`, `''` → `—`; `0` → `0`; `false` → `false`; objects as JSON.
- [ ] **Step 2: Write failing composable tests** with a mocked store: no call while `active` is false or `targetId` is null; one call when both are set; going back to an earlier ID makes no new call; with two deferred promises, resolving the first after the ID changed leaves `record` showing the second ID only; a rejected call gives `state` `error` with `reconciliationErrorMessage(...)`, and returning to that ID calls again.
- [ ] **Step 3: Write failing component tests:**
  - heading `SEAD: Birka (5112), selected candidate`; `staged`, `saved` and `current` read `staged target`, `saved target`, `current ID`
  - distance `0.16 km` (`data-testid="info-distance"`), absent when `distanceKm` is `null`
  - status lines `info-saved`, `info-unsaved`, `info-current-id` (`5112 (Reconciled · verified)`; `—` without an ID; `Unavailable` without mapping data), `info-saved-notes`, and `info-parent` only for a grouped row
  - with `targetId` `null`: source values are listed and `info-no-record` shows `noRecordReason`
  - `state` `loading` → `info-loading`; `error` → `info-error` with the message, while source values and status stay
  - every `sourceColumns` entry appears under `info-source-row`, untruncated
- [ ] **Step 4:** `pnpm vitest run src/utils/__tests__/reconciliationInfo.test.ts src/composables/__tests__/useRecordDetails.test.ts src/components/reconciliation/__tests__/ReconciliationInfoTab.test.ts` → FAIL.
- [ ] **Step 5: Implement.** The composable keeps successful records in a `Map` by target ID, and `record` is read from that map for the current ID. `distanceKm` uses the haversine formula with Earth radius 6371 km and the mapped `latitude` and `longitude` columns. The component only renders its props, in the order Compare, Status, Source row, as plain tables that wrap long values and follow the theme.
- [ ] **Step 6:** Run the Step 4 command → PASS; `pnpm vue-tsc --noEmit`.
- [ ] **Step 7:** Commit `feat(reconciliation): compare a source row with its SEAD record`.

### Task 5: Put the Info tab in the decision pane and document it (frontend)

**Files:**
- Modify: `ReconciliationDecisionPane.vue`, `ReconciliationReview.vue` (in `frontend/src/components/reconciliation/`), `docs/USER_GUIDE.md`, `docs/other/RECONCILIATION_GUIDE.md`
- Test: `ReconciliationDecisionPane.test.ts`, `ReconciliationReview.test.ts` (in `__tests__/`)

**Interfaces:**
- Consumes: Tasks 3 and 4.
- Produces: pane prop `currentId?: { id: unknown; source: CurrentIdSource } | null`; `type ChooserTab = 'candidates' | SelectionMode`; `type PaneTab = 'info' | ChooserTab`; tab `data-testid="pane-tab-info"`; header chip `data-testid="pane-unsaved"`.

- [ ] **Step 1: Write failing pane tests** (add `loadRecordDetails: vi.fn()` to the mocked store):
  - tab order `info, candidates, search, browse`; the default tab is unchanged; changing rows from Info returns to the new row's default tab
  - `loadRecordDetails` is not called until Info is opened, then with `('p', 'site', 'site_name', 102)` for the selected candidate `Strong`
  - target order, one case each: selection, staged accept, saved `target_id`, `currentId`; a staged Reject falls through to the saved target
  - a candidate or current value that is not a positive integer makes no request and gives a reason
  - select `Strong`, open Info, Accept → stages target 102; with only a staged, saved or current target, Accept is disabled
  - select a Search result, open Info, return to Search → still selected, `searchSelection` not called again; the same for Browse with `browseSelection`
  - open Info and go to a different chooser tab → selection cleared, as today
  - after Info on one row, a row without candidates still opens Search and sends a pending **Search for "label"**
  - header: `pane-status` is `key: A`; `pane-unsaved` only with a staged decision
  - a failed `loadRecordDetails` leaves New, Reject and Skip enabled

  Move the existing `pane-staged` and `pane-saved-notes` assertions to `info-unsaved` and `info-saved-notes` after opening Info.
- [ ] **Step 2: Write a failing review test:** the pane receives `currentId` from `mappingData` for the active row.
- [ ] **Step 3:** `pnpm vitest run src/components/reconciliation` → FAIL.
- [ ] **Step 4: Implement.**
  - Track `chooserTab` beside `tab`. Split `showTab`: opening `info` sets only `tab`; returning from `info` to `chooserTab` also sets only `tab`; every other change, and every row change, runs the existing logic and sets `chooserTab`.
  - `selected` (Accept) reads `chooserTab` while `tab` is `info`.
  - Render the Info branch first in the tab content, so it does not wait for Search and Browse capabilities. `useRecordDetails` lives in the pane, so its cache survives tab changes; `active` is `tab === 'info'`.
  - Status text: `saved` is `None`, `Proposed`, `Accepted (<id>)`, `Rejected` or `New`; `unsaved` is `None`, `Accept <name> (<id>)`, `Reject`, `New`, `Group under <label>` or `Ungroup from <label>`.
  - Header: keep the label and `key: <key>`; remove the saved, staged and saved-notes lines; add the **Unsaved** chip.
  - Review: pass `currentIdOf(activeRow, mappingData)`.
- [ ] **Step 5:** `pnpm vitest run` → PASS; `pnpm vue-tsc --noEmit`; `pnpm eslint` and `pnpm prettier --check` on the changed files.
- [ ] **Step 6:** Update the controls table in `docs/USER_GUIDE.md` ("Use the review controls") and the pane table in `docs/other/RECONCILIATION_GUIDE.md`: the Info tab, the record shown, Accept on Info, the Unsaved chip, and that record values need a reconciliation service that provides them.
- [ ] **Step 7:** Set the proposal's status and the Progress Tracker, then commit `feat(reconciliation): add an Info tab to the decision pane`.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected result |
|---|---|---|---|
| `P-AC-1` | 1, 2, 4, 5 | V-1, V-2, V-3, V-5 | Site values beside mapped source values |
| `P-AC-2` | 4 | V-3 | Distance only with two complete pairs |
| `P-AC-3` | 4, 5 | V-3, V-5 | Selection, staged, saved, current; heading says which |
| `P-AC-4` | 4, 5 | V-3 | Separate labelled lines |
| `P-AC-5` | 4 | V-3, V-5 | All source columns readable |
| `P-AC-6` | 2, 4, 5 | V-2, V-3, V-4 | Reason shown; deciding unaffected |
| `P-AC-7` | 4, 5 | V-3 | No request before Info opens |
| `P-AC-8` | 5 | V-3 | Selection kept and accepted from Info |

## Validation And Testing

| ID | Check | Command or method | Expected | Baseline |
|---|---|---|---|---|
| V-1 | Service tests | `uv run pytest tests` in `sead_authority_service` | Pass | `tests/test_suggest.py` passed; rest not run |
| V-2 | Backend tests | `uv run pytest backend/tests -v` | Pass | Selection, client and route authentication tests passed; rest not run |
| V-3 | Frontend tests and types | From `frontend/`: `pnpm vitest run`, `pnpm vue-tsc --noEmit` | Pass | Passed on PR #912 |
| V-4 | Lint and layers | `make lint`, `make check-layer-imports` | Pass | Not run: no code changed yet |
| V-5 | Manual browser check | Against a service with Task 1: a `site` candidate with coordinates, and a `feature_type` record. Repeat against a service without Task 1. Check light and dark themes. | Values, distance and the unavailable message as described | Not run: needs a person; browser tools could not start here |

## Deliverables

| Deliverable | Task |
|---|---|
| `json` key and test in `sead_authority_service` | 1 |
| Record endpoint, model, route inventory row, tests | 2 |
| `reconciliationCurrentId.ts` | 3 |
| `reconciliationInfo.ts`, `useRecordDetails.ts`, `ReconciliationInfoTab.vue` | 4 |
| Info tab, header change, user documentation | 5 |

## Progress Tracker

| Task | Status | Depends on |
|---|---|---|
| 1 | Not started | None |
| 2 | Not started | None (shape from Task 1) |
| 3 | Not started | None |
| 4 | Not started | 2, 3 |
| 5 | Not started | 4 |

## Definition Of Done

- [ ] Every `P-AC-*` criterion has passing validation.
- [ ] V-1 to V-4 pass; V-5 is done, or reported as not done.
- [ ] Candidate accepting, Search, Browse and Alt shortcuts behave as before.
- [ ] Route inventory, schemas and user documents match the code.
- [ ] Deviations from this plan are recorded here.

If the code differs from the findings above, stop and report it instead of redesigning.

## Risks And Open Questions

- A source column that has the name of a reconciliation field (for example `notes` or `status`) is already overwritten in the preview row, so Source row cannot show its source value. Changing the preview is outside this plan.
- OpenRefine is expected to ignore the `json` key. This is not verified.
- The service answers 400 both for an unknown record and for a failed details query; both appear as not found.
