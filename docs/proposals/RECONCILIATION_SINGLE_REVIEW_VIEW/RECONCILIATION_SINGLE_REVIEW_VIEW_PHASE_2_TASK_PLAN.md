# Reconciliation Single Review View — Phase 2 Task Plan: The Single View

## Phase Summary

**Goal:** The **Reconcile** action opens one view: the reconciliation grid with **Hide reviewed** and an active row, and a decision pane with **Candidates**, **Search** and **Browse**. Every review decision is staged and saved in one batch.

**Readiness:** Validated. Phase 1 is in `dev`, the proposal has no open questions, the one behavior question found during planning was answered, and the targets below were checked in the repository.

**Sources:** [Proposal](RECONCILIATION_SINGLE_REVIEW_VIEW.md) (`P-AC-2` to `P-AC-6`, `P-AC-8` to `P-AC-11`) and [Phase 2](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md#phase-2-the-single-view). The phase builds on the [Phase 1 batch save](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_1_TASK_PLAN.md).

**Constraints:**

- The review workspace and the **Review** action keep working. `ReconciliationWorkspace`, `ReviewQueueGrid` and `AlternativeSearchDialog` are not deleted; removal is Phase 3.
- **Clear** and **Add Manual Link** keep their direct writes and dialogs.
- No change to the backend, the candidate cache, Search or Browse queries, or Export to Mapping.
- AG Grid Community 32.3 stays.
- Keep the Phase 2 label-grouping curation form and its discard confirmation, browser draft restore, and the Search and Browse capability checks.

**Decisions made during planning:**

| Decision | Source |
|---|---|
| Accept, **New** and **Reject** work on every row that has a business key, including a row with row errors. The pane shows the errors. The batch save refuses a row with a source error and names it. This keeps today's direct re-accept of a saved reference that is invalid. The workspace keeps blocking such rows. | Confirmed by the maintainer on 2026-12-05. It narrows the proposal's "cannot be reviewed" wording to visibility under **Hide reviewed** and, for rows without a key, to decisions. |
| `ReconciliationGrid` is changed in place. Its candidate dialog, search dialog, New dialog, row action buttons and single-row saves leave the grid in this phase. The `AlternativeSearchDialog.vue` file stays, unused, until Phase 3. | Phase plan: the new view is built "in place of the reconciliation grid". "Nothing is removed in Phase 2" is read as applying to the workspace fallback and component files. |
| **Reconcile** is enabled by the same rule as **Review** (business keys and a remote service type), not by candidate-search compatibility. **Find Candidates** inside the view keeps its compatibility check. | Needed for `PH2-AC-7`: without it the view cannot be opened when record selection is unavailable because the service manifest did not load. |
| Status filter chips and their counts use the saved status, not the staged one, so a staged decision does not remove the row from the filtered list. | `PH2-AC-1` and the proposal's "stays visible until the batch is saved". |
| No candidate is preselected. Accept needs an explicit selection. | Backlog R1 (accept explicitly) and today's candidate dialog. |
| Alt shortcuts do nothing while the focus is in a text field or text area. The workspace does not do this today. | `PH2-AC-2`. |

Acceptance criteria:

1. [x] `PH2-AC-1` (from `P-AC-2`): With **Hide reviewed** on, the grid lists the rows Needs review lists for the same data, including rows that cannot be reviewed and an accepted row with an invalid saved reference; with it off, every row; it combines with the status and text filters.
2. [x] `PH2-AC-2` (from `P-AC-3`): Clicking a row or using the shortcuts sets the active row, which the pane shows; movement follows the grid's sort and filter order, and shortcuts are ignored while typing.
3. [x] `PH2-AC-3` (from `P-AC-4`): The **Candidates** tab lists the active row's cached candidates with scores, or one empty state that offers **Find Candidates** and a search for the label.
4. [x] `PH2-AC-4` (from `P-AC-5`): A reviewer can accept from **Candidates**, **Search** or **Browse**, mark New, reject and skip without a dialog other than the New curation form. The existing confirmation before curated New values are removed is kept.
5. [x] `PH2-AC-5` (from `P-AC-6`): Accept, New and Reject are staged and saved in one batch; a failed batch keeps the drafts and shows the issue per key.
6. [x] `PH2-AC-6` (from `P-AC-8`): **Export to Mapping** and **Find Candidates** do not run while drafts are staged until the reviewer saves or discards them.
7. [x] `PH2-AC-7` (from `P-AC-9`): When record selection is unavailable, **Search** uses the suggestions endpoint and says why record search is unavailable; **Browse** is disabled with the reason; **Candidates**, **New** and **Reject** work.
8. [ ] `PH2-AC-8` (from `P-AC-10`): The grid keeps sorting, filters and the **Property mappings** group, and stays responsive with about 1,000 rows and the pane open.
9. [x] `PH2-AC-9` (from `P-AC-11`): Staged drafts are restored after a reload.

## Repository Findings

**Repository basis:** `dev` at `9fb67a12`, inspected 2026-12-05. The uncommitted label-grouping plan documents were not considered. The Graphify graph was newer than the commit; findings were checked against source. Paths below are under `frontend/src/` unless they start with another top-level folder.

The phase plan's Phase 1 status says "not yet committed or in `dev`". That is out of date: commit `e442cfaf` is in `dev` through pull request #897, so the Phase 2 dependency is met.

| Evidence | Finding | Planning implication |
|---|---|---|
| `components/reconciliation/ReconciliationView.vue::{reviewMode,handleReconcileSpec,handleReviewSpec}` | The tab renders `ReconciliationWorkspace` (keyed by `workspaceKey`) when `reviewMode` is true, otherwise `ReconciliationGrid`. The workspace's `fallback` event sets `reviewMode` to false. | Replace the grid branch with the new view. The workspace fallback then lands on the new view without further change. |
| `ReconciliationView.vue::{handleAutoReconcile,handleExportToMapping,removeSavedEntry,handleUpdateMapping,checkCurationName}` | **Find Candidates** and **Export** run at once. Removing a saved decision reloads the preview. `handleUpdateMapping` exists only for the grid's `submitDecision` prop. | Add the staged-draft prompt before both actions, tell the new view when a saved decision was cleared, and remove `handleUpdateMapping`. |
| `components/reconciliation/ReconciliationGrid.vue` | AG Grid with status chips, a debounced quick filter, **Property mappings** group, pinned columns, HTML-string action buttons, three dialogs plus a discard dialog, and `persistDecision` single-row saves. No `getRowId`; row selection is suppressed. | Make the grid show rows and report selection and order; move decisions to the pane. Add `getRowId` so staging a decision updates one row and keeps scroll and selection. |
| `ReconciliationGrid.vue::formatStatus` and `backend/app/services/reconciliation/service.py::ReconciliationService.get_reconciliation_preview` | An accepted row with an invalid saved reference gets a row error, so the grid labels it **Needs attention**. Row errors also include source errors; the preview does not say which is which. | The pane cannot filter decisions by error type. It allows them for keyed rows and relies on the batch's `source_row_error` issue. |
| `backend/app/services/reconciliation/service.py::ReconciliationService.save_decision_batch` | Accepts `accepted`, `local-only` and `rejected` drafts; refuses submitted keys with source errors; validates an accepted draft's reference, not the saved one; replacing curated New values needs `expected_curated_values`. | No backend change. A re-accept of an invalid saved reference saves. |
| `components/reconciliation/ReconciliationWorkspace.vue::{queueRows,displayedValuesFor,stageSelectedNow,saveCuratedNew,buildDrafts,otherNewNames,curationValuesToDiscard,restoreDraft,saveDecisions,applySavedResult}` | The Needs review rule, draft staging, restore, batch building and conflict comparison all live in the component. `buildDrafts` treats every non-accepted draft as `local-only`. `applySavedResult` leaves `curated_values` out of the new baseline. `loadedStates` is read from the preview only on mount or scope change. | Move the rules into shared modules. In the new view, keep curated values in the baseline and refresh the baseline when preview rows are reloaded. |
| `ReconciliationWorkspace.vue::{runSearch,loadBrowse,filteredBrowseItems,onModeChange,loadCapabilities}` and its Search and Browse template | Search and Browse state, request sequencing and markup are inside the component, covered by `ReconciliationWorkspace.test.ts`. | Extract them so the pane and the workspace use the same code, and keep the `workspace-*` test IDs so the workspace tests keep passing. |
| `ReconciliationWorkspace.vue::handleKeydown` | Ignores composition only; Alt shortcuts also act while the focus is in a field. | The new view checks the event target. |
| `stores/reconciliation.ts::{loadWorkspaceDraft,saveWorkspaceDraft,isStagedDecision,isValidWorkspaceDraft}` | Drafts are stored per project, entity and target field. A draft whose `mode` is not `search` or `browse`, or with an unknown decision status, is cleared as invalid. | The new view and the workspace share the same stored drafts. Add `rejected` to the validator, teach the workspace to save it (otherwise it would save a staged Reject as New), and never store a `candidates` mode. |
| `types/reconciliation.ts::{StagedDecision,DecisionDraftRequest,ReconciliationCandidate,ReconciliationPreviewRow}` | `StagedDecision` has no `rejected` variant; the request types do. Candidates are `{id, name, score?, description?}` with a 0–100 score; the target ID is the number at the end of `id`. Preview rows carry `candidates`. | Add the variant. Convert candidates to `SelectionRecord` shape for staging. |
| `components/reconciliation/AlternativeSearchDialog.vue`, `stores/reconciliation.ts::suggestEntities`, `backend/app/api/v1/endpoints/reconciliation.py::suggest_entities` | Suggestions search needs at least two characters, returns at most 10 candidates, and needs a configured service type and reconciliation eligibility. | The pane fallback calls `suggestEntities` and shows its errors. |
| `components/reconciliation/SpecificationsList.vue::{reconcileSpec,canReview,reviewTooltip}` | **Reconcile** is disabled when `getReconciliationCompatibility(...).canMatch` is false, which includes a manifest that did not load. | Change its enablement (see Decisions). |
| `components/reconciliation/PaneDivider.vue` | `modelValue` is the width of the pane to the left. | The new view stores the width of the right pane, so the divider needs a `side` option. |
| `composables/useReviewWorkspaceHelp.ts`, `components/ContextHelp.vue`, `help/helpRegistry.ts` | The sidebar switches to the workspace topic while a workspace is active, and shows restore and storage notices only then. Otherwise it shows `reconciliationHelp`, including `rowActions` that have an icon. | The new view does not activate workspace help. It shows restore and storage notices in the view, and `reconciliationHelp` is rewritten for it. |
| `components/reconciliation/__tests__/` | `ReconciliationGrid.test.ts` stubs AG Grid and tests row buttons and dialogs; `ReviewQueueGrid.test.ts` uses the real AG Grid. `ReconciliationHelpDialog.test.ts` expects `Review (n)`. `SpecificationsList.test.ts` expects **Reconcile** to be disabled for unsupported and unknown specifications. | Update those tests with the behavior. Use the real AG Grid for sort and filter order tests. |
| `docs/other/RECONCILIATION_GUIDE.md` (Workflow Overview, sections 2, 3, 3.0–3.3, Handling Unmatched Rows); `docs/USER_GUIDE.md#reconciliation-workflow` | Describe the candidate grid with row buttons and immediate saves. The user guide still says the batch writes accepted and New drafts. Section 3.3 names an `Accepted · re-accept candidate` label that the error label overrides. | Update both in this phase. |

## Scope

- **In scope:** the new view and its pane; shared review, draft and record-selection code used by the view and the workspace; staged `rejected` drafts; the suggestions fallback; save, discard, restore and conflict handling; prompts before Export and Find Candidates; keyboard movement; the collapsible, resizable pane; **Reconcile** enablement; reconciliation guide, user guide and in-app help.
- **Out of scope:** deleting the workspace, `ReviewQueueGrid` or `AlternativeSearchDialog`; one entry action; backlog updates (Phase 3); label grouping; many-row selection; backend, cache and export changes; the manual link dialog; `PreviewMatchedDataDialog`.
- **Affected:** frontend reconciliation components, composables, utilities, store draft validation, types, help content, tests, and two documents. No API contract or stored file format changes. The browser draft format gains a `rejected` decision and stays at version 1.

## Work Breakdown

### Area 1: Share the review rules and draft handling

**Objective:** The Needs review rule, staging, batch building and restore exist once, and both the workspace and the new view can stage a Reject safely.

**Affected code:** `utils/reconciliationReview.ts` (NEW), `utils/reconciliationDrafts.ts` (NEW), `composables/useReviewDrafts.ts` (NEW), `types/reconciliation.ts`, `stores/reconciliation.ts`, `ReconciliationWorkspace.vue`.

**Dependencies:** None.

- [x] `T1.1` **Change:** Move the row rules into pure functions.
  - **Target:** `utils/reconciliationReview.ts` (NEW); `ReconciliationWorkspace.vue::{queueRows,rowErrors}`.
  - **Current → required:** The rules are inline in the workspace → export `rowErrors(row)`, `rowKey(row)`, `isUnreviewable(row)` (no key or row errors), `isHiddenWhenReviewed(row, staged)` (reviewable, saved status `accepted` or `rejected`, nothing staged), `targetIdFromCandidateId(id)` and `topCandidateScore(row)` (highest numeric score, or null).
  - **Implementation:** `queueRows` keeps its shape and filters with `isHiddenWhenReviewed`. A `proposed` or missing status is never hidden.
  - **Constraints:** The workspace's list must not change.
  - **Validation:** `V-1`: a table over status (`null`, `proposed`, `accepted`, `rejected`, `local-only`) × staged × key present × errors; target ID from a URI with and without a numeric tail; top score with an empty list, `null` scores and score `0`. `V-6`.
- [x] `T1.2` **Change:** Add the staged Reject.
  - **Target:** `types/reconciliation.ts::StagedDecision`; `stores/reconciliation.ts::isStagedDecision`.
  - **Current → required:** `accepted` and `local-only` → add `{ status: 'rejected'; expected_curated_values?: CuratedValues }`; the validator accepts it.
  - **Constraints:** Existing stored drafts stay valid; do not bump `WORKSPACE_DRAFT_VERSION`.
  - **Validation:** `V-2`: a stored draft with a rejected decision is restored; an unknown status is still cleared as invalid.
- [x] `T1.3` **Change:** Move batch building and curation helpers into pure functions and use them in the workspace.
  - **Target:** `utils/reconciliationDrafts.ts` (NEW); `ReconciliationWorkspace.vue::{displayedValuesFor,buildDrafts,stageSelectedNow,saveCuratedNew,curationValuesToDiscard,otherNewNames,applySavedResult}` and the selection caption in its template.
  - **Current → required:** Two decision statuses → `buildDecisionDrafts(rows)` returns a `rejected` request with `target_id: null`, `candidate_id: null`, trimmed notes or `null`, `displayed_values`, no `curated_values`, and `expected_curated_values` when staged. `expectedCuratedValuesFor(draft, row)` carries the value from any staged decision, else the saved New values. The workspace shows "Staged Reject" for a rejected draft and includes the rejected count in its save summary.
  - **Constraints:** `displayed_values` is built from raw preview rows, never from grid rows that add display columns; the excluded status fields stay as in `STATUS_FIELDS`. The workspace gets no Reject button.
  - **Validation:** `V-1`: request shape per status, displayed-value filtering, expected values for a staged and a saved New row. `V-6`: a restored rejected draft in the workspace is shown as Reject and submitted with `status: 'rejected'`.
- [x] `T1.4` **Change:** Add the draft state for the new view.
  - **Target:** `composables/useReviewDrafts.ts` (NEW).
  - **Current → required:** No shared owner → the composable takes the project, entity, target field and a getter for the preview rows, and provides: row drafts; a `decisions` map by key; `unsavedCount`; the focused key and last Search/Browse state; `stageAccepted(key, record)`, `stageNew(key, values, notes)`, `stageRejected(key)`, `setNotes`, `clearStaged(key)`, `discardAll()`; `valuesToDiscard(key)`; `save()`, `confirmConflict()`, `cancelConflict()`; `saveError`, `saveIssues`, `saveSummary`, `conflict`; `restoreNotice`, `storageError`; and `decisionCleared(key)`.
  - **Implementation:** Restore on creation as `restoreDraft` does, dropping drafts for keys that are no longer in the rows. `save()` runs the advisory comparison (`fetchSavedDecisionStates`, `changedDecisionKeys`) before `saveDecisionBatch` and resolves to `true` only when the batch was saved. A failed comparison or batch keeps every draft and records the message and `getDecisionBatchIssues`. After success, clear the saved decisions and update the baseline including `curated_values`. When the preview rows change, take the new saved state as baseline for keys without a staged decision and keep the old one for staged keys. `decisionCleared(key)` refreshes that key's baseline and removes `expected_curated_values` from its staged decision, which is kept. `decisions` must keep the same object when only notes or search text change.
  - **Constraints:** Persist through `saveWorkspaceDraft`; `mode` is only `search` or `browse`. Do not call the API directly.
  - **Validation:** `V-3` (NEW `composables/__tests__/useReviewDrafts.test.ts`, real store, mocked `@/api/reconciliation`): staging each status; one batch with three statuses; failed batch keeps drafts and issues; conflict then confirm; failed comparison saves nothing; discard; restore, including a draft for a missing row and an invalid stored draft; storage that throws sets `storageError`; baseline after preview reload; a saved curated New decision edited again raises no false conflict; `decisionCleared`.

**Completion evidence:** `V-1`, `V-2`, `V-3` and `V-6` pass, and existing workspace tests pass.

### Area 2: Share Search and Browse

**Objective:** Record Search and Browse are usable by both the workspace and the pane, with unchanged behavior in the workspace.

**Affected code:** `composables/useRecordSelection.ts` (NEW), `components/reconciliation/RecordSearchPanel.vue` (NEW), `components/reconciliation/RecordBrowsePanel.vue` (NEW), `ReconciliationWorkspace.vue`.

**Dependencies:** None.

- [x] `T2.1` **Change:** Extract record selection from the workspace.
  - **Target:** The three NEW files; `ReconciliationWorkspace.vue` (the Search and Browse parts of its script, template and styles).
  - **Current → required:** Inline state and markup → the composable owns capabilities, capability load state and message, mode, search and browse state, request sequencing, debounce, selected record, `invalidateSelection` and `restartPendingSearch`; the panels render it. The workspace uses them.
  - **Implementation:** Move code without changing it. The composable takes the scope, the active key and an `onChange` callback for draft persistence. Clear the debounce timer on unmount.
  - **Constraints:** Keep the `workspace-search-*`, `workspace-browse-*` and `workspace-result-*` test IDs and messages. Do not change queries, limits or error-code handling.
  - **Validation:** `V-6`, with no change to existing assertions; `V-7`.

**Completion evidence:** `ReconciliationWorkspace.test.ts` passes with only the additions from `T1.3`.

### Area 3: Turn the grid into the row list

**Objective:** The grid shows every row, hides reviewed ones on request, shows staged decisions, and reports the active row and visible order.

**Affected code:** `ReconciliationGrid.vue`, `components/reconciliation/__tests__/ReconciliationGrid.test.ts`.

**Dependencies:** `T1.1`, `T1.2`.

- [x] `T3.1` **Change:** Remove decision handling from the grid and keep only **Clear** as a row action.
  - **Target:** `ReconciliationGrid.vue`.
  - **Current → required:** Action buttons, candidate, search, New and discard dialogs, `submitDecision` and `persistDecision*` → removed. The pinned-right column contains only the clear button (`data-action="remove-saved-entry"`), shown by the current rule (catalog entry or sidecar entry) and disabled while loading; it emits `remove-saved-entry`. Remove the unused props, styles and imports.
  - **Constraints:** Keep columns, **Property mappings**, pinning, sorting, status chips, text filter, threshold chips, Current ID badges and row virtualization. Do not delete `AlternativeSearchDialog.vue`.
  - **Validation:** `V-4`: keep the column, mapping group, status, Current ID and virtualization tests; replace the decision tests with "no search, reject, New or review buttons" and "Clear only for rows with saved data". Move the decision cases to `V-8`.
- [x] `T3.2` **Change:** Add **Hide reviewed**, staged status and the top-candidate score.
  - **Target:** `ReconciliationGrid.vue::{gridData,gridRows,columnDefs}`; new prop `stagedDecisions`.
  - **Current → required:** Status filter only → a **Hide reviewed** switch (`data-testid="hide-reviewed"`), on at mount, applied with `isHiddenWhenReviewed` before the status filter; the quick filter applies on top. A staged row shows the staged status (**Accepted**, **New**, **Rejected**) with an unsaved icon and "unsaved" in its accessible name, and the staged target ID for a staged accept. **Score** shows `topCandidateScore`, sortable, blank without candidates.
  - **Constraints:** Chips and counts use saved values. The text filter matches the saved status label.
  - **Validation:** `V-4`: **Hide reviewed** on and off over every status; a keyless row, a row with errors and an accepted row with an invalid reference stay visible; combined with the **Accepted** chip and with the quick filter; a row with a staged decision stays visible; staged marker; score cases.
- [x] `T3.3` **Change:** Add the active row and visible order.
  - **Target:** `ReconciliationGrid.vue`; new prop `activeIndex`, event `select(index)`, event `order-changed(indexes)`.
  - **Current → required:** No selection → each grid row carries its preview-row index; `getRowId` uses the key, or the index for a keyless row; a click or Enter/Space on a cell emits `select`; the active row is highlighted and scrolled into view; after each model update the grid emits the indexes in displayed order (`forEachNodeAfterFilterAndSort`).
  - **Implementation:** Follow `ReviewQueueGrid` for `rowSelection`, `showActiveRow` and `suppressKeyboardEvent` for Alt keys. Rows are identified by index so a keyless row can be shown in the pane.
  - **Validation:** `V-5` (real AG Grid, NEW `ReconciliationReview.test.ts`).

**Completion evidence:** `V-4` passes.

### Area 4: Build the decision pane

**Objective:** One component shows the active row and lets the reviewer decide it from candidates, search or browse.

**Affected code:** `components/reconciliation/ReconciliationDecisionPane.vue` (NEW), `components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts` (NEW).

**Dependencies:** Areas 1 and 2.

- [x] `T4.1` **Change:** Add the pane with its header and **Candidates** tab.
  - **Target:** `ReconciliationDecisionPane.vue` (NEW).
  - **Current → required:** Candidate dialog → the header shows the label, key, saved status, staged decision, saved notes, and **Previous** and **Next**. Tabs: **Candidates (n)**, **Search**, **Browse**. On each row change the pane opens **Candidates** when the row has candidates, otherwise **Search**. **Candidates** lists name, description, score (colored by the specification's thresholds) and ID; selecting one enables **Accept**. Without candidates it shows "No cached candidates.", a **Find Candidates** button (disabled with the compatibility message when matching is blocked) and **Search for "<label>"**, which opens **Search** with the label as query and runs it.
  - **Implementation:** Without an active row, show a prompt to choose one. Clear the selection on row or tab change. A candidate whose ID has no numeric tail shows an error and stages nothing.
  - **Validation:** `V-8`: default tab with and without candidates, list contents, empty state and both buttons, blocked-matching message, non-numeric candidate ID.
- [x] `T4.2` **Change:** Add **Search** and **Browse**, with the suggestions fallback.
  - **Target:** `ReconciliationDecisionPane.vue`, using `useRecordSelection` and the two panels.
  - **Current → required:** Suggestions search only in a dialog → record search and browse when capabilities load and the type supports search, identifier search or browse, with tabs enabled per capability as in the workspace. When there is no selection descriptor, capability loading fails, or the type supports none of them: **Search** calls `suggestEntities` (at least two characters, debounced, stale responses ignored), lists the results with `SelectionBrowseGrid`, and shows a note naming the reason; **Browse** is disabled and shows the same reason.
  - **Implementation:** Convert a candidate to a `SelectionRecord` with the target ID from its ID. While capabilities load, **Search** and **Browse** show a loading state; **Candidates**, **New** and **Reject** already work.
  - **Validation:** `V-8`: record search and browse accept; each of the three unavailable reasons; suggestion accept staging the exact candidate URI; one-character query sends nothing; failed suggestions request shows the error; browse-only type enables **Browse** and disables **Search**.
- [x] `T4.3` **Change:** Add the decision actions.
  - **Target:** `ReconciliationDecisionPane.vue`; exposed methods `accept()` and `openNew()`.
  - **Current → required:** Immediate saves → **Accept** (selected candidate or record), **New…** or **Edit New values** (`NewDecisionCurationDialog` with the workspace's props and `otherNewNames`), **Reject**, **Skip**, **Clear staged**, **Manual link**, and a notes field. Accept, New and Reject stage a decision and ask for the next row; **Skip** only moves. Replacing or clearing curated New values opens the discard confirmation, and Cancel keeps them. Saved or staged New values are listed as in the workspace.
  - **Constraints:** Accept, New, Reject and notes are disabled for a row without a key, with the reason. A keyed row with errors keeps them enabled and lists the errors with a note that the save refuses rows with source errors. **Manual link** is enabled for every keyed row and emits `manual-link`.
  - **Validation:** `V-8`: each action; discard confirmation for a staged and a saved curated New decision, confirm and cancel; keyless row; accepted row with an invalid saved reference can be re-accepted; no other dialog opens.

**Completion evidence:** `V-8` passes.

### Area 5: Assemble the view and connect it to the tab

**Objective:** **Reconcile** opens the new view with save, discard, prompts, keyboard movement and a resizable, collapsible pane.

**Affected code:** `components/reconciliation/ReconciliationReview.vue` (NEW), `PaneDivider.vue`, `ReconciliationView.vue`, `SpecificationsList.vue`, and their tests.

**Dependencies:** Areas 1 to 4.

- [x] `T5.1` **Change:** Let the divider size a pane on its right.
  - **Target:** `PaneDivider.vue`; new prop `side?: 'left' | 'right'`, default `left`.
  - **Current → required:** Dragging right always widens → with `side: 'right'`, drag and arrow-key directions are reversed, and the drag starts from the next sibling's width.
  - **Constraints:** The workspace divider is unchanged.
  - **Validation:** `V-9`: existing cases plus the right-side cases.
- [x] `T5.2` **Change:** Add the view component.
  - **Target:** `ReconciliationReview.vue` (NEW).
  - **Current → required:** No combined view → it creates `useReviewDrafts` and lays out a save row ("n unsaved", **Save**, **Discard** with confirmation), save error, issues per key, summary, restore and storage notices, the grid, the divider, the pane and the conflict dialog.
  - **Implementation:** Store the pane width under `shapeshifter.reconciliation.paneWidth` (default 480, 360–900 pixels) and fill the window height with `useFillViewportHeight`. A collapse button hides the pane with `v-show` and gives the grid the full width. In a narrow window (960 pixels or less) stack grid and pane without a divider. **Previous**, **Next** and the move after a decision follow the grid's last reported order, skipping keyless rows; compute the next row before staging, so a re-sort does not change it. When the active row is not displayed, **Next** goes to the first displayed row. After a save, if the active row is hidden, make the first displayed row active. Restore the focused key from the draft. Shortcuts on the root element (capture): Alt+Right, Alt+Left, Alt+Down, Alt+Enter, Alt+Backspace; ignore them during composition, with other modifiers, when the target is an `input`, `textarea` or editable element, and ignore Alt+Enter and Alt+Backspace while the pane is collapsed.
  - **Constraints:** Expose `unsavedCount`, `save()`, `discardAll()` and `decisionCleared(key)`. Do not activate the workspace sidebar help.
  - **Validation:** `V-5`: click selects; movement after sorting a column and after filtering; keyless rows skipped; shortcuts ignored in the search and notes fields; a decided row stays with **Hide reviewed** on and leaves after save; **Save**, **Discard** and cancel; failed batch shows issues per key and keeps drafts; restore after remount; collapse.
- [x] `T5.3` **Change:** Render the view in the tab and guard Export and Find Candidates.
  - **Target:** `ReconciliationView.vue`; `components/reconciliation/__tests__/ReconciliationView.test.ts`.
  - **Current → required:** Grid rendered; actions run at once → render `ReconciliationReview` in the grid's place, keyed like `workspaceKey`, with preview rows, mapping data, specification, curation options, `checkCurationName`, the selection descriptor and `matchEligibility`. Wire `manual-link`, `remove-saved-entry` and `find-candidates`. When the view has staged decisions, **Export to Mapping** and either **Find Candidates** button first open a dialog: **Save and continue** (continues only when `save()` returns true), **Discard and continue**, **Cancel**. After a saved decision is removed, call `decisionCleared(key)`. Remove `handleUpdateMapping`.
  - **Constraints:** The workspace branch, manual link dialog, removal dialog and export result handling are unchanged. Notes without a staged decision do not trigger the prompt.
  - **Validation:** `V-10`: **Reconcile** renders the new view and the workspace fallback lands on it; for both actions: no drafts runs at once, cancel runs nothing and keeps drafts, save-and-continue, failed save runs nothing, discard-and-continue; removal calls `decisionCleared`.
- [x] `T5.4` **Change:** Enable **Reconcile** whenever the specification can be reviewed.
  - **Target:** `SpecificationsList.vue` (reconcile button and tooltip); `components/reconciliation/__tests__/SpecificationsList.test.ts`.
  - **Current → required:** Disabled unless `canMatch` → disabled unless `canReview(item)`; the tooltip gives the reason, or the compatibility message with a note that candidate search is unavailable.
  - **Constraints:** **Review** is unchanged.
  - **Validation:** `V-10`: replace the "disables candidate search" cases with enabled for unsupported and unknown specifications, disabled without business keys or service type.

**Completion evidence:** `V-5`, `V-9` and `V-10` pass.

### Area 6: Document, check performance and record the result

**Objective:** Help and guides describe the new view, and the phase's checks are recorded.

**Affected code:** `components/reconciliation/reconciliationHelp.ts`, `ReconciliationHelpDialog.vue`, `help/helpRegistry.ts`, their tests, `docs/other/RECONCILIATION_GUIDE.md`, `docs/USER_GUIDE.md`, `components.d.ts`, the phase plan.

**Dependencies:** Area 5.

- [x] `T6.1` **Change:** Update in-app help.
  - **Target:** `reconciliationHelp.ts::reconciliationHelp`; the panel title in `ReconciliationHelpDialog.vue`; `helpRegistry.ts` entry `project-detail-reconciliation`; `ReconciliationHelpDialog.test.ts`; `help/__tests__/helpRegistry.test.ts`.
  - **Current → required:** Row buttons and immediate saves → **Hide reviewed**, the pane tabs, staged save and discard, shortcuts, **Clear** as the only row action (with `mdi-delete-outline`, so the sidebar list is not empty), and the Score meaning.
  - **Constraints:** Leave `reconciliationWorkspaceHelp` unchanged.
  - **Validation:** `V-11`.
- [x] `T6.2` **Change:** Update the guides.
  - **Target:** `docs/other/RECONCILIATION_GUIDE.md` (Workflow Overview, sections 2, 3, 3.2, 3.3, 3.5 if it names grid controls, Handling Unmatched Rows, Workflow Checklist); `docs/USER_GUIDE.md#reconciliation-workflow`.
  - **Current → required:** Candidate grid with immediate saves → the single view opened by **Reconcile**, with the workspace still opened by **Review**; the suggestions fallback; the save or discard prompt; shortcuts; the re-accept steps for an invalid saved reference; batch saves that include Reject.
  - **Constraints:** Keep section headings and anchors that other documents link to.
  - **Validation:** `V-12`, `V-14`.
- [x] `T6.3` **Change:** Run the performance check and record the results.
  - **Target:** This task plan; the Phase 2 status in `RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md`; correct the out-of-date Phase 1 status there.
  - **Current → required:** No recorded result → run `V-13`, record every validation result and deviation here, and set the phase status.
  - **Constraints:** Commit the regenerated `components.d.ts` entries for the new components.
  - **Validation:** `V-6`, `V-7`, `V-12`, `V-13`, `V-14`.

**Completion evidence:** `V-11` to `V-14` have recorded results.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Phase milestone | Expected evidence |
|---|---|---|---|---|
| `PH2-AC-1` | `T1.1`, `T3.2` | `V-1`, `V-4`, `V-5` | `VM-3` | The grid hides exactly what Needs review hides, and combines with the filters |
| `PH2-AC-2` | `T3.3`, `T5.2` | `V-5` | `VM-3`, `VM-6` | Click and shortcuts set the active row in displayed order; fields ignore shortcuts |
| `PH2-AC-3` | `T4.1`, `T5.3` | `V-8`, `V-10` | `VM-4` | Candidates with scores, or the empty state with both offers |
| `PH2-AC-4` | `T3.1`, `T4.1`–`T4.3` | `V-4`, `V-8` | `VM-4` | Every decision is made in the pane |
| `PH2-AC-5` | `T1.2`–`T1.4`, `T5.2` | `V-1`, `V-3`, `V-5`, `V-6` | `VM-5` | One batch; failures keep drafts and name keys |
| `PH2-AC-6` | `T5.3` | `V-10` | `VM-5` | Neither action runs without save or discard |
| `PH2-AC-7` | `T2.1`, `T4.2`, `T5.4` | `V-8`, `V-10` | `VM-4` | Suggestions search with reason; Browse disabled; view reachable |
| `PH2-AC-8` | `T1.4`, `T3.1`–`T3.3`, `T5.2` | `V-4`, `V-13` | `VM-7` | Existing grid features present; manual check passes |
| `PH2-AC-9` | `T1.2`, `T1.4`, `T5.2` | `V-2`, `V-3`, `V-5` | `VM-5` | Drafts of all three kinds return after reload |

## Validation And Testing

Run `pnpm` commands from `frontend/`. Test paths below are under `src/`; `RC` is `src/components/reconciliation/__tests__`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Pure rules (NEW `utils/__tests__/reconciliationReview.test.ts`, NEW `utils/__tests__/reconciliationDrafts.test.ts`) | `pnpm test:run src/utils/__tests__/reconciliationReview.test.ts src/utils/__tests__/reconciliationDrafts.test.ts` | `PH2-AC-1`, `PH2-AC-5` | Pass | Not run: files are new |
| `V-2` | Stored drafts in `stores/__tests__/reconciliation.test.ts` | `pnpm test:run src/stores/__tests__/reconciliation.test.ts` | `PH2-AC-9` | Pass | Pass (in the `V-6` baseline) |
| `V-3` | NEW `composables/__tests__/useReviewDrafts.test.ts` | `pnpm test:run src/composables/__tests__/useReviewDrafts.test.ts` | `PH2-AC-5`, `PH2-AC-9` | Pass | Not run: file is new |
| `V-4` | Grid tests | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationGrid.test.ts` | `PH2-AC-1`, `PH2-AC-4`, `PH2-AC-8` | Pass | Pass for existing cases (in the `V-6` baseline) |
| `V-5` | View and keyboard tests (NEW `RC/ReconciliationReview.test.ts`), with the real AG Grid mounted as in `ReviewQueueGrid.test.ts` | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationReview.test.ts` | `PH2-AC-1`, `PH2-AC-2`, `PH2-AC-5`, `PH2-AC-9` | Pass | Not run: file is new |
| `V-6` | Reconciliation, store and help regression | `pnpm test:run src/components/reconciliation src/stores/__tests__/reconciliation.test.ts src/help` | Preserved behavior | No regressions | Pass: 12 files, 182 tests |
| `V-7` | Type check | `pnpm exec vue-tsc --noEmit` | All | No errors | Pass |
| `V-8` | NEW `RC/ReconciliationDecisionPane.test.ts`, with preview rows with and without candidates, errors, keys and curated values, and mocked store actions | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts` | `PH2-AC-3`, `PH2-AC-4`, `PH2-AC-7` | Pass | Not run: file is new |
| `V-9` | Divider tests | `pnpm test:run src/components/reconciliation/__tests__/PaneDivider.test.ts` | `PH2-AC-8` support | Pass | Pass for existing cases (in the `V-6` baseline) |
| `V-10` | Tab and specifications list tests | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationView.test.ts src/components/reconciliation/__tests__/SpecificationsList.test.ts` | `PH2-AC-3`, `PH2-AC-6`, `PH2-AC-7` | Pass | Pass for existing cases (in the `V-6` baseline) |
| `V-11` | Help tests | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationHelpDialog.test.ts src/help` | Documentation of the view | Pass | Pass (in the `V-6` baseline) |
| `V-12` | Full frontend suite and lint without rewriting files | `pnpm test:run`; `pnpm exec eslint src/components/reconciliation src/stores src/utils src/composables src/help src/types` | All | Tests pass; no lint errors and no new warnings in changed lines | Tests: 1261 pass, but 2 of 5 runs had one failure (see Risks). Lint: 0 errors, 32 formatting warnings |
| `V-13` | Manual performance and walkthrough check (method below) | Manual | `PH2-AC-8`, `PH2-AC-2`, `PH2-AC-9` | Passes as described | Not run: the view does not exist yet |
| `V-14` | Documentation links, from the repository root | `make check-doc-links` | Documentation | Pass | Pass (`scripts/ci/check_doc_links.sh`) |

`pnpm lint` and `make frontend-lint` run ESLint with `--fix` and rewrite files; use the `V-12` command to check.

**`V-13` method:**

1. Write, in a scratch directory outside the repository, a CSV file with 1,000 rows, a unique key column, a label column and six other columns.
2. Run `make backend-run` and `make frontend-run`. Create a temporary project with one entity that loads the file and uses the key column in `keys`. On the **Reconciliation** tab, add a specification for the label column with at least five property mappings and a service type.
3. Open **Reconcile**. If an Authority Service that is safe to query is configured, run **Find Candidates** so rows have candidates; otherwise note that candidates were not checked.
4. With the pane open and **Hide reviewed** on and off: scroll to the end, sort by two columns, open **Property mappings**, type in the text filter, hold Alt+Right across at least 50 rows, and stage 20 decisions.
5. Pass when no step shows a visible pause of about half a second or more, the active row stays in view, and sorting and scroll position survive staging. Reload and confirm the staged decisions return. Record the row count, browser and anything that was slow.
6. Delete the temporary project.

## Deliverables

| Deliverable | Target (under `frontend/src/` unless noted) | Task IDs | Completion evidence |
|---|---|---|---|
| Review rules and draft helpers | `utils/reconciliationReview.ts` NEW, `utils/reconciliationDrafts.ts` NEW, with tests | `T1.1`, `T1.3` | `V-1` |
| Staged Reject | `types/reconciliation.ts`, `stores/reconciliation.ts` | `T1.2` | `V-2` |
| Draft composable | `composables/useReviewDrafts.ts` NEW, with test | `T1.4` | `V-3` |
| Shared record selection | `composables/useRecordSelection.ts` NEW, `components/reconciliation/RecordSearchPanel.vue` NEW, `RecordBrowsePanel.vue` NEW | `T2.1` | `V-6` |
| Workspace using shared code | `components/reconciliation/ReconciliationWorkspace.vue` and its test | `T1.1`, `T1.3`, `T2.1` | `V-6` |
| Row list grid | `components/reconciliation/ReconciliationGrid.vue` and its test | `T3.1`–`T3.3` | `V-4` |
| Decision pane | `components/reconciliation/ReconciliationDecisionPane.vue` NEW, with test | `T4.1`–`T4.3` | `V-8` |
| Combined view | `components/reconciliation/ReconciliationReview.vue` NEW, with test | `T5.2` | `V-5` |
| Divider option | `components/reconciliation/PaneDivider.vue` and its test | `T5.1` | `V-9` |
| Tab and entry action | `components/reconciliation/ReconciliationView.vue`, `SpecificationsList.vue` and their tests | `T5.3`, `T5.4` | `V-10` |
| In-app help | `components/reconciliation/reconciliationHelp.ts`, `ReconciliationHelpDialog.vue`, `help/helpRegistry.ts` and tests | `T6.1` | `V-11` |
| Guides | `docs/other/RECONCILIATION_GUIDE.md`, `docs/USER_GUIDE.md` | `T6.2` | `V-14` |
| Component declarations | `components.d.ts` (generated by the Vite build) | `T6.3` | New components listed |
| Phase records | This file; `docs/proposals/RECONCILIATION_SINGLE_REVIEW_VIEW/RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md` | `T6.3` | Results and status recorded |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: shared rules and drafts | Done | None | `V-1` to `V-3` pass |
| Area 2: shared Search and Browse | Done | None | `V-6` and repeated workspace test runs |
| Area 3: row list grid | Done | `T1.1`, `T1.2` | `V-4` passes |
| Area 4: decision pane | Done | Areas 1, 2 | `V-8` passes |
| Area 5: view and tab | Done | Areas 1–4 | `V-5`, `V-9` and `V-10` pass |
| Area 6: documentation and checks | Done | Area 5 | `V-13` run as a scripted headless walkthrough; a person's check of visible pauses is still open for `PH2-AC-8` |

## Validation Evidence

Run on 2026-12-05 against `9fb67a12` plus the uncommitted Phase 2 changes. Nothing was committed.

| ID | Result | Detail |
|---|---|---|
| `V-1` | Pass | 55 tests, and 57 after the two tests added for the save defect found in `V-13` |
| `V-2` | Pass | 16 tests |
| `V-3` | Pass | 12 tests |
| `V-4` | Pass | 29 tests |
| `V-5` | Pass | 12 tests, with the real AG Grid |
| `V-6` | Pass | 14 files, 237 tests (baseline: 12 files, 182 tests). `ReconciliationWorkspace.test.ts` run alone had no failure in 10 runs before the changes, 10 after `T2.1` and 10 at the end |
| `V-7` | Pass | `vue-tsc --noEmit` reported no errors |
| `V-8` | Pass | 19 tests |
| `V-9` | Pass | 7 tests |
| `V-10` | Pass | 67 tests |
| `V-11` | Pass | 12 tests |
| `V-12` | Pass | Last full run, after the save fix: 93 files, 1385 tests. Of five earlier full runs, four passed and one failed on the known flaky test "restarts a pending search without earlier rows after a mode change". ESLint: 0 errors, 14 formatting warnings, none in new or changed lines (baseline: 32 warnings) |
| `V-13` | Pass (scripted, headless) | The method's steps, driven by a script in headless Chromium 143; see below |
| `V-14` | Pass | `make check-doc-links` |

An earlier set of five full runs failed in `components/__tests__/ContextHelp.test.ts`, which expected the removed row actions in the sidebar help. The test was updated and the runs were repeated.

**`V-13` run.** A script drove headless Chromium 143.0.7499.4 against the Vite development server and a backend whose data was kept in a temporary folder. The project had one CSV entity with 1,000 rows, a key, a label and six other columns, and a specification with six property mappings. No Authority Service was used: a local stand-in service supplied five candidates per row, so candidates from a real Authority Service were not checked. The steps ran at 1600×1000 and at 1920×1600 (24 grid rows on screen), first before any row was reviewed with **Hide reviewed** on, then with it off after saving 20 decisions.

| Step | Result at both sizes |
|---|---|
| Open the view; **Find Candidates** for 1,000 rows | Opened in about 2 s or less; candidates in about 1.5 s |
| Scroll to the end, sort by two columns, open **Property mappings**, type in the text filter | Longest frame gap 17 ms |
| Hold Alt+Right for 60 repeats | 60 rows moved, active row in view, longest frame gap 33 ms |
| Stage 20 decisions (14 Accept, 5 Reject, 1 New), twice | Longest frame gap 67 ms; active row stayed in view; sorting kept; scroll moved at most one row per decision |
| Save, and switch **Hide reviewed** | Longest frame gap 83 ms; 19 saved accepted and rejected rows hidden |
| Reload and reopen | All 20 staged decisions of the three kinds restored; longest frame gap 167 ms while loading |
| Alt+Right while typing in the filter; click and move under the sort | Ignored in the field; moved to the next displayed row |

No step had a pause near half a second, measured as the gap between animation frames. Headless rendering is not a substitute for a person watching the screen, so `PH2-AC-8` stays unchecked until the maintainer has confirmed it. The temporary project was deleted.

**Defect found by `V-13` and fixed.** Every batch save was refused with "Column 'curated_values' is not present in the current source row". Since commit `307e27f4` the preview returns `curated_values` and `curation_source_values` on each row, and the browser sent `curated_values` as a displayed source column. The review workspace at `9fb67a12` has the same code, and that commit is in `dev` and `staging`, not in `main`. The test rows did not include the fields. `utils/reconciliationDrafts.ts` now leaves both out of the displayed values, also for drafts already stored in the browser, and two tests cover it. The second walkthrough saved 20 decisions.

**Layout observation, not changed.** The grid is short on common window sizes: about 9 rows are on screen at 1920×1080 and about 4 at 1600×1000 and 1366×768, where the grid body is 127 px. The save row and the filter controls, which wrap beside the open pane, take height above the grid.

**Environment.** Playwright 1.57 does not support Ubuntu 26.04. Its Ubuntu 24.04 build of Chromium was unpacked by hand because the installer hung, and missing libraries and fonts were unpacked into a temporary folder. Nothing in the repository changed for this.

`PH2-AC-1` to `PH2-AC-7` and `PH2-AC-9` are supported by the checks above.

**Deviations and implementation notes:**

- `components/__tests__/ContextHelp.test.ts` was changed although it is not a listed deliverable. `helpRegistry.ts` and its test needed no edit.
- An accepted row with an invalid saved reference is labelled **Needs attention**, because row errors override the `Accepted · re-accept candidate` label. It is re-accepted by selecting the row, choosing the target, **Accept** and **Save**. The guides describe these steps.
- After a saved decision is removed with **Clear**, the draft state forgets the loaded decision for that key, so the next save does not report it as changed.
- Empty saved notes are compared as no notes. A decision staged while a batch is being saved stays staged.
- A target type that supports Browse but no search opens on **Browse** when the row has no cached candidates.
- The unused `RECONCILIATION_ACTION_ICONS` constant was removed.
- The guides also correct two earlier statements: **Find Candidates** is in the view, not on the specification row, and batch saves are no longer described as only for rows without a catalog entry. The heading of guide section 3.0 is unchanged so that its anchor keeps working.
- The regenerated `components.d.ts` entries are committed with the phase.

## Definition Of Done

- [ ] `PH2-AC-1` to `PH2-AC-9` have implementation and validation evidence (`V-1` to `V-14`).
- [x] All tasks and deliverables are complete.
- [x] `V-12` passes, or any failure is shown to exist before this change.
- [x] The workspace and **Review** work as before, apart from saving a restored Reject correctly (`V-6`).
- [x] **Clear**, **Add Manual Link** and Export result handling are regression-tested (`V-10`).
- [x] The reconciliation guide, user guide and in-app help describe the new view.
- [x] Deviations are recorded here and in the phase plan, including the re-accept decision.
- [x] No unresolved question affects implementation or validation.

**Implementation handoff:** if the repository differs from the findings above, stop and report the difference with evidence. Do not design a replacement or widen the scope. Leave the app working after each area.

## Risks And Open Questions

- **Flaky existing test.** `ReconciliationWorkspace.test.ts`, "restarts a pending search without earlier rows after a mode change", failed in one of five full runs before any change. One other run also had a single failure that was not captured by name. `T2.1` moves the code this test covers: run it repeatedly (`pnpm test:run src/components/reconciliation/__tests__/ReconciliationWorkspace.test.ts`) before and after, and do not read a single failure or pass as proof.
- **A draft the batch refuses.** A keyed row with a source error accepts a staged decision, and the whole batch is refused until the reviewer clears that draft. The issue names the key and the pane's **Clear staged** removes it.
- **Shared drafts.** The workspace and the new view read the same stored drafts. A Reject staged in the new view appears in the workspace, which cannot create one but can save or clear it.
- **Grid updates while sorted.** Staging changes a row's status and score cells; with a sort on one of them the row can move. Computing the next row before staging keeps movement predictable.
- **Performance check scope.** Without a usable Authority Service, `V-13` cannot show candidate lists at scale. Record that if it happens.
- No open questions.
