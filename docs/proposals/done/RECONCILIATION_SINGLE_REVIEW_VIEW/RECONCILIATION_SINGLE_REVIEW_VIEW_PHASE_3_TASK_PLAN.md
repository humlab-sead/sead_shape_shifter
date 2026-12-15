# Reconciliation Single Review View — Phase 3 Task Plan: One Entry Point And Removal Of The Old Views

## Phase Summary

**Goal:** The single view is the only review view. One **Reconcile & Review** action in the specifications list opens it, and the user documentation, in-app help and backlog describe it.

**Readiness:** Validated. Phase 2 is in `dev` (pull request #899, commit `c3f8001c`), the proposal has no open questions, and the targets below were checked in the repository. One condition from the phase plan is still open: a person must confirm the Phase 2 performance check (`VM-7`, `PH2-AC-8`) by watching the screen. `T1.1` records that confirmation. Nothing is removed until both `T1.1` and the parity check (`T1.2`) have passed.

**Sources:** [Proposal](RECONCILIATION_SINGLE_REVIEW_VIEW.md) (`P-AC-1`, `P-AC-2`, `P-AC-5`, `P-AC-9`) and [Phase 3](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md#phase-3-one-entry-point-and-removal-of-the-old-views). This phase builds on the [Phase 2 task plan](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_2_TASK_PLAN.md).

**Constraints:**

- Remove nothing before `V-2` (parity, `VM-8`) and `V-3` (the person's check for `VM-7`) pass.
- No change to the backend, the candidate cache, Search or Browse queries, Export to Mapping, **Clear** or **Add Manual Link**.
- Keep the browser draft storage key `shapeshifter.reconciliation.workspace` and the store functions `loadWorkspaceDraft`, `saveWorkspaceDraft` and `clearWorkspaceDraft`. The new view uses them, and renaming them would drop drafts that reviewers have already staged.
- Keep the `workspace-search-*`, `workspace-browse-*` and `workspace-result-*` test IDs in `RecordSearchPanel.vue` and `RecordBrowsePanel.vue`. Renaming them is not part of this phase.
- Label grouping documents are out of scope. They have uncommitted changes in the working tree.

**Decisions made during planning:**

| Decision | Source |
|---|---|
| The sidebar's workspace help is removed with the workspace: `useReviewWorkspaceHelp.ts`, `reconciliationWorkspaceHelp`, `reconciliationWorkspaceTopic`, the `workspaceActive`/`workspaceMode` help context, and the workspace topic in `ReconciliationHelpDialog`. | Only `ReconciliationWorkspace.vue` activates it. The new view shows its restore and storage notices itself (`ReconciliationReview.vue`), so the sidebar code has no remaining use. |
| The remaining action keeps `data-testid="reconcile-specification-button"`, its `reconcile` event and the `mdi-auto-fix` icon. Its tooltip names **Reconcile & Review**. | Smallest change. The proposal names the action, not its icon or test ID. |
| `PaneDivider.vue` keeps its `side` option and default. | Only the right-side use remains, but removing the option is unrelated cleanup. |
| Backlog: R3, R23 and R34 move to the completed index. R1 and R5 stay open and are marked Partial, each with the remaining scope stated (see `T4.3`). | Compared each item's acceptance criteria with the Phase 2 view. R1's ambiguity marking and R5's saved filter and sort state are not built. |

Acceptance criteria:

1. [x] `PH3-AC-1` (from `P-AC-1`): The Reconcile & Review tab shows one view, and the specifications list has one action that opens it.
2. [x] `PH3-AC-2` (from `P-AC-2`, `P-AC-5`): On the same specifications, every row the workspace listed and every decision it could make is available in the new view.
3. [x] `PH3-AC-3` (from `P-AC-9`): No search path is lost: a type without record selection can still be searched in the new view.

## Repository Findings

**Repository basis:** `dev` at `127af61d` (merge of pull request #899), inspected 2026-12-05. Uncommitted changes in `docs/proposals/done/RECONCILIATION_LABEL_GROUPING/` were not considered. The Graphify graph was built after this commit; findings were checked against source. Paths are under `frontend/src/` unless they start with another top-level folder.

| Evidence | Finding | Planning implication |
|---|---|---|
| `components/reconciliation/ReconciliationView.vue::{reviewMode,reviewWorkspaceVisible,workspaceHelpMode,handleReconcileSpec,handleReviewSpec}` | The tab renders `reconciliation-workspace` when `reviewWorkspaceVisible`, else `reconciliation-review`. `reviewMode` is set by `handleReviewSpec` and cleared by `handleReconcileSpec` and the workspace's `fallback` event. `workspaceHelpMode` passes `useReviewWorkspaceHelpState().reviewWorkspaceHelpMode` to `ReconciliationHelpDialog`. | Remove the workspace branch, `reviewMode`, `reviewWorkspaceVisible`, `workspaceHelpMode`, `handleReviewSpec` and the `@review` listener. Keep `workspaceKey`; the new view is keyed by it. |
| `components/reconciliation/SpecificationsList.vue::{reconcileSpec,reviewSpec,canReview,reviewTooltip,reconcileTooltip}`, `emit('review')` | Two buttons, `reconcile-specification-button` (`mdi-auto-fix`) and `review-specification-button` (`mdi-clipboard-search-outline`). Both are enabled by `canReview`. | Remove the **Review** button, `reviewSpec` and the `review` event. Keep `canReview` and the reasons in `reviewTooltip`, which `reconcileTooltip` uses. |
| `components/reconciliation/ReconciliationWorkspace.vue` (1,028 lines), `ReviewQueueGrid.vue`, `reviewQueue.ts` | Only the workspace imports `ReviewQueueGrid` and `reviewQueue.ts` (`QUEUE_WIDTH`, `readQueueWidth`, `storeQueueWidth`, `ReviewQueueEntry`). | Delete all three with their tests. |
| `components/reconciliation/AlternativeSearchDialog.vue` | No component imports it since Phase 2. Its suggestions search lives on in `ReconciliationDecisionPane.vue` through `stores/reconciliation.ts::suggestEntities`. | Delete it. `api/reconciliation.ts::suggestEntities` stays. |
| `components/reconciliation/ReconciliationGrid.vue` | Phase 2 already removed the candidate dialog, search dialog, New dialog and single-row saves (`persistDecision`, `submitDecision`) from the grid. | The phase plan's "candidate dialog" and "single-row decision saves" items are done. Confirm with `V-11`; no further grid change. |
| `stores/reconciliation.ts::updateMapping` | Still exported, with no caller outside tests after Phase 2. | Not removed. It is a store action, not a view, and removing it is outside the phase's listed removals. |
| `composables/useReviewWorkspaceHelp.ts`; `components/ContextHelp.vue` (workspace status block, `expanded` watch, `resolveHelpTopic` context); `help/helpRegistry.ts::{HelpContext.workspaceActive,HelpContext.workspaceMode,reconciliationWorkspaceTopic,resolveHelpTopic}`; `components/reconciliation/reconciliationHelp.ts::{ReconciliationWorkspaceHelpContent,reconciliationWorkspaceHelp}`; `components/reconciliation/ReconciliationHelpDialog.vue::{workspaceMode,workspaceTopic}` | Sidebar and dialog help for the workspace, activated only by `ReconciliationWorkspace.vue`. | Remove (see Decisions). The reconciliation tab then always shows `reconciliationHelp`. |
| `components/reconciliation/ReconciliationReview.vue` | Shows `restoreNotice` and `storageError` in the view. Does not call `useReviewWorkspaceHelp`. | Removing the sidebar notices loses nothing for the new view. |
| `components/reconciliation/__tests__/ReconciliationWorkspace.test.ts` (43 cases) | Record Search and Browse behavior is tested only here: typeahead debounce and Enter, stale responses, malformed and unknown IDs, local browse filter and sort, hidden selection cleared, too-large browse list, browse column order, results grid before first search and while the query changes, mode explanations. The cross-project draft scope test is also only here. | Port those cases to the pane and draft tests before deleting the file (`T2.1`, `T2.2`). The other cases already have counterparts in `ReconciliationReview.test.ts`, `ReconciliationDecisionPane.test.ts` and `useReviewDrafts.test.ts`. |
| `components/reconciliation/__tests__/{ReconciliationView,SpecificationsList,ReconciliationHelpDialog}.test.ts`, `components/__tests__/ContextHelp.test.ts`, `help/__tests__/helpRegistry.test.ts` | Contain the workspace and **Review** cases listed in `T3.x`. | Remove or rewrite those cases. |
| `components.d.ts` | Lists `AlternativeSearchDialog`, `ReconciliationWorkspace` and `ReviewQueueGrid`. | Regenerated by the Vite build; commit the result. |
| `docs/other/RECONCILIATION_GUIDE.md` (Workflow Overview, section 3.0 with "The review view", "The Review workspace", "Keyboard shortcuts" and "Staged decisions and saving") | Describes both views and both actions, and a two-column shortcut table. `docs/USER_GUIDE.md` links to `#30-interactive-searchbrowse`. | Rewrite for one view. Keep the section 3.0 heading so the anchor works. |
| `docs/USER_GUIDE.md#reconciliation-workflow`; `docs/DIAGRAMS.md` ("Interactive Search/Browse" sequence diagram, participant `Review workspace`) | Mention **Review** and the workspace. | Update. `docs/investigations/` and `docs/archive/` are historical and stay unchanged. |
| `docs/proposals/RECONCILIATION_IMPROVEMENTS_BACKLOG.md` (R1, R3, R5, R23, R34, Summary, Suggested order, `Last updated: 2026-11-22`) | R1 Open, R3 Partial, R5 Partial, R23 Partial, R34 Deferred. Completed items move to the index at the top. | Update per `T4.3`. |

## Scope

- **In scope:** the person's confirmation of `VM-7`; the parity check; porting workspace-only tests; one entry action; deleting the workspace, `ReviewQueueGrid`, `reviewQueue.ts`, `AlternativeSearchDialog` and workspace help; the guides, diagram, in-app help and backlog; phase records.
- **Out of scope:** backend and API changes; renaming the draft storage key, store functions or `workspace-*` test IDs; `stores/reconciliation.ts::updateMapping`; `PaneDivider` options; the layout observation from Phase 2 (short grid on common window sizes); label grouping Phase 5 re-planning, which follows this phase.
- **Affected:** frontend reconciliation components, help modules and tests; `components.d.ts`; three documents and the backlog. No API, stored file or browser storage format changes.

## Work Breakdown

### Area 1: Confirm Phase 2 and check parity before removal

**Objective:** Recorded results show that the new view is responsive and does everything the workspace does on the same specifications.

**Affected code:** None. Records in this file and in the Phase 2 task plan.

**Dependencies:** None.

- [x] `T1.1` **Change:** Record the person's `VM-7` check.
  - **Target:** `RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_2_TASK_PLAN.md` (`PH2-AC-8` checkbox, Validation Evidence, Definition Of Done); the Phase 2 status in the phase plan.
  - **Current → required:** The scripted headless run passed; the maintainer's check of visible pauses is open → the maintainer runs `V-3` and the result is recorded.
  - **Constraints:** If the check fails, stop. Do not start Area 3. Report the slow steps; the fix belongs to Phase 2.
  - **Validation:** `V-3`.
- [x] `T1.2` **Change:** Run the parity check and record it.
  - **Target:** This file, section Validation Evidence (NEW section, added when results exist).
  - **Current → required:** No comparison → `V-2` run on one specification with record selection and one without, results recorded per row of the `V-2` checklist.
  - **Constraints:** Run on the commit before Area 3. If a workspace row or decision has no way through in the new view, stop and report it. Do not add the missing behavior in this phase without the maintainer's decision.
  - **Validation:** `V-2`.

**Completion evidence:** `V-2` and `V-3` are recorded as passed.

### Area 2: Move workspace-only tests to the new view

**Objective:** Every behavior tested only through the workspace is tested through the pane or the draft composable, so deleting the workspace tests loses no coverage.

**Affected code:** `components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`, `composables/__tests__/useReviewDrafts.test.ts`.

**Dependencies:** None. Can run in parallel with Area 1.

- [x] `T2.1` **Change:** Port the record Search and Browse cases to the pane tests.
  - **Target:** `ReconciliationDecisionPane.test.ts`, in a new `describe('record Search and Browse')` block.
  - **Current → required:** Tested only by mounting the workspace → the same scenarios run against `ReconciliationDecisionPane`, with the mocked capabilities, search and browse responses taken from `ReconciliationWorkspace.test.ts`: mode explanation when a mode is unsupported and none when both are; results grid with service columns and score; Alt+Enter from search field and result; composition input and bare letters stage nothing; debounce and Enter without a duplicate request; results grid before the first search, while the query changes, on no match or failure, and when the query is cleared; stale success and stale failure discarded; malformed and unknown IDs; local browse filter and sort with literal characters; selection cleared when the browse filter hides it; too-large browse list; browse column order.
  - **Implementation:** Keep the assertions; change only the mount target and the action that confirms a selection (pane **Accept** and `stageAccepted` instead of workspace staging). Where the pane already covers a scenario, add only the missing assertion.
  - **Constraints:** Do not change `useRecordSelection.ts`, `RecordSearchPanel.vue` or `RecordBrowsePanel.vue` to make a test pass. If a ported case fails, stop and report: it is a parity gap.
  - **Validation:** `V-4`.
- [x] `T2.2` **Change:** Port the cross-project scope case.
  - **Target:** `useReviewDrafts.test.ts`.
  - **Current → required:** `ReconciliationWorkspace cross-project scope (VM-9)` → a case that creates drafts for two projects with the same entity and target field and asserts neither restores the other's drafts or focused key.
  - **Validation:** `V-5`.

**Completion evidence:** `V-4` and `V-5` pass on the commit before Area 3.

### Area 3: One entry action and removal of the old views

**Objective:** The tab renders only `ReconciliationReview`, the specifications list has one action, and the removed files have no references.

**Affected code:** `ReconciliationView.vue`, `SpecificationsList.vue`, `ReconciliationHelpDialog.vue`, `reconciliationHelp.ts`, `help/helpRegistry.ts`, `components/ContextHelp.vue`, `components.d.ts`, their tests; deleted files listed in `T3.3`.

**Dependencies:** Areas 1 and 2.

- [x] `T3.1` **Change:** Leave one action in the specifications list.
  - **Target:** `SpecificationsList.vue` (actions template, `emit` definition, `reviewSpec`, `reconcileTooltip`); `__tests__/SpecificationsList.test.ts`.
  - **Current → required:** **Reconcile** and **Review** → one button, `reconcile-specification-button`, enabled by `canReview`. Tooltip: "Reconcile & Review this specification" when matching is possible, the `canReview` reason when disabled, or the compatibility message with "Candidate search is unavailable." otherwise. Remove the **Review** button, `reviewSpec` and the `review` event.
  - **Validation:** `V-6`: replace "reviews the specification when the review action is used" with a case asserting that no `review-specification-button` exists; keep the enablement cases for the remaining button; assert the tooltip text.
- [x] `T3.2` **Change:** Render only the new view in the tab.
  - **Target:** `ReconciliationView.vue`; `__tests__/ReconciliationView.test.ts`.
  - **Current → required:** Workspace or new view → only `reconciliation-review`. Remove `reviewMode`, `reviewWorkspaceVisible`, `workspaceHelpMode`, `handleReviewSpec`, the `@review` listener, the `ReconciliationWorkspace` import, the `useReviewWorkspaceHelp` import, and the `workspace-mode` prop on `ReconciliationHelpDialog`. `handleReconcileSpec` only sets entity, target and tab.
  - **Constraints:** Keep `workspaceKey`, the staged-draft prompt, manual link, removal and export handling unchanged.
  - **Validation:** `V-6`: remove "opens the review workspace without running Find Candidates", "returns to the single view when the workspace falls back" and "opens the full help dialog with workspace guidance from the workspace", and the workspace stub; add "the reconcile action opens the single view" if no existing case asserts it.
- [x] `T3.3` **Change:** Delete the old components and their tests.
  - **Target:** `components/reconciliation/ReconciliationWorkspace.vue`, `ReviewQueueGrid.vue`, `reviewQueue.ts`, `AlternativeSearchDialog.vue`; `__tests__/ReconciliationWorkspace.test.ts`, `__tests__/ReviewQueueGrid.test.ts`.
  - **Current → required:** Present, unused by the tab → deleted. `components.d.ts` regenerated by `pnpm build` or the dev server without the three entries.
  - **Validation:** `V-8`, `V-9`, `V-11`.
- [x] `T3.4` **Change:** Remove the workspace help.
  - **Target:** `composables/useReviewWorkspaceHelp.ts` (delete); `components/ContextHelp.vue` (workspace status block, `workspaceStatusVisible`, the `expanded` initial value and watch on `reviewWorkspaceHelpActive`, the workspace fields passed to `resolveHelpTopic`, related styles); `help/helpRegistry.ts` (`HelpContext.workspaceActive`, `HelpContext.workspaceMode`, `reconciliationWorkspaceTopic`, the workspace branch in `resolveHelpTopic`, the `reconciliationWorkspaceHelp` import); `reconciliationHelp.ts` (`ReconciliationWorkspaceHelpContent`, `reconciliationWorkspaceHelp`); `ReconciliationHelpDialog.vue` (`workspaceMode` prop, `workspaceTopic`, its template block and `.workspace-help-list` style).
  - **Current → required:** Workspace topic in sidebar and dialog → the reconciliation tab always shows `reconciliationHelp`. Keep the help text in `reconciliationHelp` that describes the new view; move any shortcut or saving tip that it lacks from `reconciliationWorkspaceHelp` into it before deleting.
  - **Validation:** `V-7`: in `ContextHelp.test.ts` remove the six workspace cases (search help, browse help, return after close, expand on open, restore and storage notices, dismiss restore notice) and keep the collapsed-preference case; in `helpRegistry.test.ts` remove the two workspace cases and keep "returns the review table help for the reconciliation tab"; in `ReconciliationHelpDialog.test.ts` remove the two workspace-topic cases.

**Completion evidence:** `V-6` to `V-9` and `V-11` pass.

### Area 4: Documentation, backlog and phase records

**Objective:** The guides, diagram, help and backlog describe one view, and the phase result is recorded.

**Affected code:** `docs/other/RECONCILIATION_GUIDE.md`, `docs/USER_GUIDE.md`, `docs/DIAGRAMS.md`, `docs/proposals/RECONCILIATION_IMPROVEMENTS_BACKLOG.md`, this file, the phase plan.

**Dependencies:** Area 3.

- [x] `T4.1` **Change:** Update the reconciliation guide.
  - **Target:** `RECONCILIATION_GUIDE.md`: Workflow Overview (the "review view, or Review workspace" line), section 2 (button name), section 3.0 (remove "The Review workspace" subsection and the **Review** bullet; rename "The review view" content to the single view; make the shortcut table one column of keys and one of actions; remove workspace-only sentences such as "Opening a new workspace requires a service response"), Workflow Checklist.
  - **Current → required:** Two views and two actions → one view opened by **Reconcile & Review**.
  - **Constraints:** Keep the heading `### 3.0 Interactive Search/Browse` and other headings that are linked.
  - **Validation:** `V-10`, `V-12`.
- [x] `T4.2` **Change:** Update the user guide and diagram.
  - **Target:** `USER_GUIDE.md` (lines naming the **Reconcile** button, and the paragraph that starts "**Review** on a specification row opens the Review workspace"); `DIAGRAMS.md` ("Interactive Search/Browse" diagram: participant `Review workspace` becomes `Review view`).
  - **Validation:** `V-10`, `V-12`.
- [x] `T4.3` **Change:** Update the backlog.
  - **Target:** `RECONCILIATION_IMPROVEMENTS_BACKLOG.md`.
  - **Current → required:**
    - R3, R23 and R34: add rows to "Completed items" with the proposal as scope reference; delete their sections and Summary rows. R3 is met by shortcuts that move through the visible rows, accept, open New and are ignored in fields, listed in help; R23 by **Skip** and restored drafts; R34 by showing saved rows when **Hide reviewed** is off.
    - R1: set Summary status to Partial. Replace its Change and criteria with the remaining scope: show the top candidate's name in the grid, define tie ordering, and mark close alternatives as ambiguous. State that the Score column and explicit **Accept** in the Candidates tab are shipped.
    - R5: keep Partial. Replace its remaining scope with saved filter and sort state between visits. State that score sorting, status and threshold chips and **Hide reviewed** are shipped. Change "Depends on" to R8 only.
    - Remove R3, R23 and R34 from "Suggested order" and "Depends on" lines; replace "R34 remains deferred" and the two paragraphs that speak of "the workspace" with text that names the single view; set `Last updated` to the date of the change.
  - **Constraints:** Before writing each claim, check it in the shipped view. If an item is not met as stated here, keep it open and record the difference.
  - **Validation:** `V-10`, `V-12`.
- [x] `T4.4` **Change:** Record the phase result.
  - **Target:** This file (Validation Evidence, Progress Tracker, Definition Of Done, acceptance-criteria checkboxes); Phase 3 Status in `RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md`.
  - **Current → required:** No results → every `V-*` result and deviation recorded. Add a note to the phase plan's Phase 3 status that the label grouping Phase 5 plan and task plan must now be updated (Cross-Phase Rules); do not edit those documents.
  - **Validation:** `V-1` to `V-12` recorded.

**Completion evidence:** `V-10` and `V-12` pass and results are recorded.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Phase milestone | Expected evidence |
|---|---|---|---|---|
| `PH3-AC-1` | `T3.1`–`T3.4`, `T4.1`, `T4.2` | `V-6`, `V-7`, `V-9`, `V-10`, `V-11`, `V-12` | `VM-9`, `VM-10` | One button opens the single view; no workspace code or references remain; guides and help match |
| `PH3-AC-2` | `T1.1`, `T1.2`, `T2.1`, `T2.2` | `V-2`, `V-3`, `V-4`, `V-5` | `VM-8` | Parity checklist passes on two specifications; ported tests pass |
| `PH3-AC-3` | `T1.2`, `T2.1` | `V-2`, `V-4` | `VM-8` | A type without record selection is searched through suggestions in the new view; pane tests for the fallback pass |

## Validation And Testing

Run `pnpm` commands from `frontend/` and `make` from the repository root. `RC` is `src/components/reconciliation/__tests__`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Reconciliation area regression | `pnpm test:run src/components/reconciliation src/stores/__tests__/reconciliation.test.ts src/help src/components/__tests__/ContextHelp.test.ts src/composables/__tests__/useReviewDrafts.test.ts src/utils/__tests__` | Preserved behavior | Pass | Pass: 29 files, 478 tests |
| `V-2` | Parity check (`VM-8`), method below | Manual | `PH3-AC-2`, `PH3-AC-3` | Every checklist row passes | Not run: needs the running app and two specifications |
| `V-3` | Person's check of Phase 2 performance (`VM-7`) | Manual: steps 1–6 of the Phase 2 `V-13` method, watched by the maintainer in a normal browser | `PH3-AC-2` (dependency) | No visible pause of about half a second | Not run: maintainer's check |
| `V-4` | Pane tests with ported Search and Browse cases | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts` | `PH3-AC-2`, `PH3-AC-3` | Pass | Pass for existing cases (in `V-1`) |
| `V-5` | Draft composable with ported scope case | `pnpm test:run src/composables/__tests__/useReviewDrafts.test.ts` | `PH3-AC-2` | Pass | Pass for existing cases (in `V-1`) |
| `V-6` | Tab and specifications list | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationView.test.ts src/components/reconciliation/__tests__/SpecificationsList.test.ts` | `PH3-AC-1` | Pass | Pass (in `V-1`) |
| `V-7` | Help | `pnpm test:run src/components/reconciliation/__tests__/ReconciliationHelpDialog.test.ts src/help src/components/__tests__/ContextHelp.test.ts` | `PH3-AC-1` | Pass | Pass (in `V-1`) |
| `V-8` | Type check | `pnpm exec vue-tsc --noEmit` | All | No errors | Pass |
| `V-9` | Full frontend suite and lint without rewriting files | `pnpm test:run`; `pnpm exec eslint src/components src/stores src/utils src/composables src/help src/types` | All | Tests pass; 0 errors; no warnings in changed lines | Tests: Pass, 93 files, 1385 tests. ESLint: 0 errors, 15 warnings |
| `V-10` | Documentation links | `make check-doc-links` | `PH3-AC-1` | Pass | Pass |
| `V-11` | No references to removed code | The command below | `PH3-AC-1` | No output | Not run: matches are expected before removal |
| `V-12` | Guides and help match the shipped controls (`VM-10`) | Manual: open the app on one specification; for each control, shortcut and status named in `RECONCILIATION_GUIDE.md` section 3.0, the `USER_GUIDE.md` reconciliation workflow and `reconciliationHelp`, confirm it exists with that name; confirm no text names **Review**, the Review workspace or Needs review as a separate list | `PH3-AC-1` | No mismatch | Not run: documents not yet updated |

`V-11` command, from the repository root:

```bash
grep -rnE "ReconciliationWorkspace\b|ReviewQueueGrid|reviewQueue|AlternativeSearchDialog|useReviewWorkspaceHelp|reconciliationWorkspaceHelp|reconciliationWorkspaceTopic|review-specification-button|persistDecision|submitDecision" \
  frontend/src docs --include='*.ts' --include='*.vue' --include='*.md' | grep -vE "docs/(proposals|archive|investigations)/"
```

`pnpm lint` and `make frontend-lint` run ESLint with `--fix` and rewrite files; use the `V-9` command to check.

**`V-2` method:**

1. On the commit before Area 3, run `make backend-run` and `make frontend-run`.
2. Choose two specifications:

    - A, whose target type publishes a selection descriptor with search or browse;
    - B, whose type does not, or whose service manifest has no selection extension.
    
    If no such project exists, create a temporary one as in the Phase 2 `V-13` method and configure B with a service type that has no selection extension.
    
    Give each specification rows with: no business key, a row error, a saved accepted, a saved rejected, a saved New, an accepted row with an invalid saved reference, and undecided rows.
3. **Pass: project v8-check, feature type** For each specification, open **Review** and write down the keys in Needs review. Then open **Reconcile** with **Hide reviewed** on and confirm the grid lists the same keys. Turn it off and confirm every row is listed.
4. For each decision the workspace offers on specification A (accept from Search, accept from Browse, accept by identifier search, New with curated values, edit New values, Skip, notes, clear a staged decision, restore after reload, Save, conflict warning), make the same decision in the new view and confirm the saved result is the same. Also confirm a Reject staged in the new view is restored and saved.
5. On specification B, confirm the workspace offers its fallback, and that the new view's **Search** returns suggestions for a label of two or more characters with the note on why record search is unavailable, **Browse** is disabled with the reason, and **Candidates**, **New** and **Reject** work.
6. Record each row of steps 3–5 as Pass or Fail with the specification and browser. Delete any temporary project.

## Deliverables

| Deliverable | Target (under `frontend/src/` unless noted) | Task IDs | Completion evidence |
|---|---|---|---|
| Phase 2 confirmation | `docs/proposals/done/RECONCILIATION_SINGLE_REVIEW_VIEW/RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_2_TASK_PLAN.md` | `T1.1` | `V-3` recorded |
| Parity record | This file | `T1.2` | `V-2` recorded |
| Ported tests | `components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`, `composables/__tests__/useReviewDrafts.test.ts` | `T2.1`, `T2.2` | `V-4`, `V-5` |
| One entry action | `components/reconciliation/SpecificationsList.vue` and test | `T3.1` | `V-6` |
| Single view in the tab | `components/reconciliation/ReconciliationView.vue` and test | `T3.2` | `V-6` |
| Deleted views | `ReconciliationWorkspace.vue`, `ReviewQueueGrid.vue`, `reviewQueue.ts`, `AlternativeSearchDialog.vue` and two test files (deleted) | `T3.3` | `V-11` |
| Help without the workspace | `composables/useReviewWorkspaceHelp.ts` (deleted), `components/ContextHelp.vue`, `help/helpRegistry.ts`, `components/reconciliation/reconciliationHelp.ts`, `components/reconciliation/ReconciliationHelpDialog.vue` and tests | `T3.4` | `V-7` |
| Component declarations | `components.d.ts` (generated) | `T3.3` | Three entries removed |
| Guides and diagram | `docs/other/RECONCILIATION_GUIDE.md`, `docs/USER_GUIDE.md`, `docs/DIAGRAMS.md` | `T4.1`, `T4.2` | `V-10`, `V-12` |
| Backlog | `docs/proposals/RECONCILIATION_IMPROVEMENTS_BACKLOG.md` | `T4.3` | `V-10`, `V-12` |
| Phase records | This file; `docs/proposals/done/RECONCILIATION_SINGLE_REVIEW_VIEW/RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_PLAN.md` | `T4.4` | Results and status recorded |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: confirm Phase 2 and check parity | Done | None | `V-2` and `V-3` pass |
| Area 2: move workspace-only tests | Done | None | One pane defect fixed; see Validation Evidence |
| Area 3: one action and removal | Done | Areas 1, 2 | Not committed |
| Area 4: documentation, backlog, records | Done | Area 3 | R5 keeps threshold filtering open; see Validation Evidence |

## Validation Evidence

Recorded 2026-12-05 on `dev` at `127af61d` with uncommitted changes. `V-2` to `V-5` first ran with the changes of Area 2 only. `V-1` and `V-4` to `V-12` ran with all changes.

| ID | Result | Detail |
|---|---|---|
| `V-1` | Pass | 27 files, 427 tests. Before Area 3: 29 files, 496 tests (baseline 478 plus 18 new). Area 3 deleted two test files and the workspace help cases |
| `V-2` | Pass (scripted, headless) | Run before Area 3. See "`V-2` run" below |
| `V-3` | Pass | Maintainer's check, recorded by the maintainer in the Phase 2 task plan on 2026-12-05 |
| `V-4` | Pass | 36 pane tests |
| `V-5` | Pass | 13 tests, including the new cross-project case |
| `V-6` | Pass | 64 tests |
| `V-7` | Pass | 11 tests |
| `V-8` | Pass | No errors |
| `V-9` | Pass | 91 files, 1334 tests. ESLint: 0 errors, 10 warnings (baseline 15) |
| `V-10` | Pass | `make check-doc-links`. It does not check anchors; see "Follow-up" below |
| `V-11` | Pass | No output |
| `V-12` | Pass (scripted, headless, and source) | See "`V-12` run" below |

**`V-12` run.** Headless Chromium against a temporary project and a stand-in Authority Service, after Area 3. The list shows one **Reconcile & Review** action per specification and no **Review** action. The help dialog and sidebar name no Review workspace or Needs review list. The control and status names used by the guides and help were found on screen, except **Row errors** and **Unreviewable**, which were confirmed in `ReconciliationGrid.vue`, and **Preview**, which the help and user guide describe as temporarily unavailable (hidden since commit `afe53efd`). With the stand-in service stopped, the view opened, saved rows showed their saved state, a save of one New and two rejected decisions succeeded, and Export to Mapping wrote two New approvals.

**`V-2` run.** A script drove headless Chromium 143.0.7499.4 against the Vite development server and a backend whose data was kept in a temporary folder, on the commit before Area 3 with the Area 2 changes. A local stand-in replaced the Authority Service, so no real Authority Service was checked. Specification A (`site`) had record selection with search, identifier search and browse; specification B (`location`) had a type the stand-in published no record selection for. Each had 19 rows: saved accepted, rejected and New, an accepted row with an invalid saved reference, one row without a business key, two with a duplicate key and 12 undecided. For step 4, both views started from the same catalog and the saved catalogs were compared without timestamps. The temporary project was deleted.

| Step | Check | Spec | Result |
|---|---|---|---|
| 3 | Needs review and the grid with **Hide reviewed** on list the same 17 rows, in the same order | A | Pass |
| 3 | With **Hide reviewed** off, all 19 rows are listed | A, B | Pass |
| 3 | The grid with **Hide reviewed** on lists the same 17 keys as for A. The workspace shows only its fallback for B, so it has no list to compare | B | Pass |
| 4 | Accept from Search, from Browse and by identifier search | A | Pass: same saved result |
| 4 | **New** with curated values and notes; edit of staged New values; accept with notes | A | Pass: same saved result |
| 4 | **Skip**; clear a staged decision | A | Pass: nothing saved for either row |
| 4 | Restore after reload | A | Pass: all staged decisions return |
| 4 | Conflict warning: cancel saves nothing, confirm saves once | A | Pass: same warning and saved result |
| 4 | Alt+Enter from a focused search result | A | Pass in both views |
| 4 | **Reject** staged in the new view is restored and saved | A | Pass |
| 5 | The workspace offers its fallback | B | Pass |
| 5 | **Search** returns suggestions for two or more characters, with the reason record search is unavailable; one character sends no request; **Browse** is disabled with the reason | B | Pass |
| 5 | Accept from suggestions and from **Candidates**, **New** and **Reject** are staged and saved | B | Pass |
| Extra | A decision staged in the workspace is restored by the new view | A | Pass |

Both views logged the page error `targetModel?.trim is not a function`. It comes from `getTargetModelLocation` in `views/ProjectDetailView.vue`, which expects text; the temporary project defined its target model inline as a mapping. It is outside this phase and was not changed.

**Defect found by `T2.1` and fixed.** When the active row changed while a search was pending, `ReconciliationDecisionPane.vue` sent the search twice: `showTab('search')` restarts it through `selection.onModeChange`, and the row watcher then called `selection.restartPendingSearch()` again. The ported case "restarts a pending search without earlier rows after a row change" failed on this. With the maintainer's approval, the second call was removed. This changes a file that the phase plan did not list as a deliverable.

**Backlog difference (`T4.3`, R5).** The plan states that status and threshold chips are shipped. The status chips filter rows, but the threshold chips only show the configured values. R5 therefore keeps threshold filtering open, in addition to saved filter and sort state. R3, R23 and R34 were moved to the completed index as planned. R3 is met as the plan defines it; the view has no shortcut for **Reject** or for moving the focus to search, which the old R3 text also mentioned.

**Other differences from the task definitions.**

- `T3.1`: `reviewTooltip` was replaced by `reviewBlockedReason`, which returns the two reasons for a disabled button.
- `T3.1`: the list test asserts that no `review` test ID and no tooltip starting with "Review" exist. Naming `review-specification-button` in the test would have made `V-11` print a match.
- `T3.2`: two New-name check tests in `ReconciliationView.test.ts` reached the check through the workspace. They now use the new view.
- `T3.4`: two search tips and one saving tip were added to `reconciliationHelp`.
- `T4.1`: the Workflow Checklist had no workspace text and was not changed. The Search and Browse rules from the workspace table were moved into the review view table.

**Follow-up (outside this plan's deliverables).**

- `docs/proposals/done/RECONCILIATION_SEARCH_AND_BROWSE/RECONCILIATION_SEARCH_AND_BROWSE.md` links twice to the removed R34 section anchor.
- Backlog items R6, R31 and R33 still mention the workspace.

**Setup for `V-3`.** A temporary launcher outside the repository starts a 1,000-row project with five candidates per row from a stand-in service. A headless run against it opened the view, staged 20 decisions and saved them. That run checked the setup only; it is not the maintainer's check.

**Difference from `T2.1` (Alt+Enter from the search field).** In the workspace, Alt+Enter in the search field staged the selected result. The new view ignores shortcuts while the focus is in a field (proposal design; Phase 2 task plan decision for `PH2-AC-2`), and the shortcut is handled by `ReconciliationReview.vue`, not by the pane. The ported case therefore asserts that Alt+Enter in the field sends no second request and stages nothing, and that the pane's `accept`, which the view calls for the shortcut, stages the selected result. Alt+Enter from a focused result row has no ported test; check it in `V-2`.

## Definition Of Done

- [x] `PH3-AC-1` to `PH3-AC-3` have implementation and validation evidence (`V-1` to `V-12`).
- [x] `V-2` and `V-3` passed before any file was deleted.
- [x] All tasks and deliverables are complete; `V-11` prints nothing.
- [x] `V-1`, `V-8` and `V-9` pass, or any failure is shown to exist before this change.
- [x] **Clear**, **Add Manual Link**, the staged-draft prompts and Export result handling still pass their tests (`V-6`).
- [x] Drafts staged before the upgrade are still restored (storage key unchanged; `V-5`).
- [x] The guides, diagram, in-app help and backlog describe one view (`V-12`).
- [x] Deviations are recorded here and in the phase plan, including the note that label grouping Phase 5 must be re-planned.
- [x] No unresolved question affects implementation or validation.

**Implementation handoff:** if the repository differs from the findings above, or a parity row fails, stop and report the difference with evidence. Do not design a replacement or widen the scope. Leave the app working after each area.

## Risks And Open Questions

- **Lost coverage.** Search and Browse behavior is tested only through the workspace today. Deleting `ReconciliationWorkspace.test.ts` before `T2.1` passes would remove that coverage. Area 3 depends on Area 2 for this reason.
- **Flaky test.** "restarts a pending search without earlier rows after a mode change" in `ReconciliationWorkspace.test.ts` failed in some Phase 2 runs. It is deleted with the file. If it is ported, run `V-4` several times and do not treat a single result as proof.
- **Reviewers who use Review.** The workspace and its button disappear. Drafts carry over because the storage key does not change. The guide and help are the only notice.
- **Parity differences in the new view's favor.** The new view allows decisions on keyed rows with row errors (Phase 2 decision); the workspace blocks them. This is not a parity failure.
- No open questions.
