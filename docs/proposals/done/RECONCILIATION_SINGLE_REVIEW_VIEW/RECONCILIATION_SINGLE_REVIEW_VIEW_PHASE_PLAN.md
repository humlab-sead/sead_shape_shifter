# Reconciliation Single Review View — Phase Plan

Source: [Review Reconciliation Rows In One View With Candidates, Search And Browse Beside The Grid](RECONCILIATION_SINGLE_REVIEW_VIEW.md)

## Summary

Deliver the proposal in three phases. Phase 1 changes the batch save so it can carry every review decision and no longer blocks on source rows outside the batch. Phase 2 builds the single view in place of the reconciliation grid, while the review workspace stays available as a fallback. Phase 3 confirms that the new view covers what the workspace does, removes the workspace and the replaced dialogs, and leaves one entry action.

The application works after each phase. Label grouping Phase 5 starts after Phase 3, once its Area 4 has been re-planned against this view.

## Problem

The Reconcile & Review tab has two views of the same rows, with different save behavior and no way to switch between them. Find Candidates results are not visible in the workspace, and the grid opens a dialog for every search. Grouping needs one view to build on.

## Scope

In scope: the proposal's design, meaning the batch save changes, the single view with **Hide reviewed**, the decision pane with Candidates, Search and Browse, the suggestions search when record selection is unavailable, staged saves, keyboard movement, the toolbar prompts, one entry action, removal of the old views and dialogs, and user documentation.

Out of scope: label grouping and its re-planning, the proposal's non-goals (manual-link target search, undo, preset reasons, candidate cache changes), and changes to candidate matching, Search or Browse queries, or Export to Mapping.

## Current Position

Verified on `dev` at `65863d0e`:

- `ReconciliationView.vue` shows `ReconciliationWorkspace` when it was opened through **Review**, otherwise `ReconciliationGrid`. The specifications list has two actions, **Reconcile** and **Review**.
- The grid saves each decision at once and uses dialogs for candidate review, search (`AlternativeSearchDialog`, through the suggestions endpoint) and New.
- The workspace stages `accepted` and `local-only` drafts, saves them with the batch save, and restores them from browser storage. Its Search and Browse use the record-selection capabilities.
- The batch save rejects a batch when any current source row has a missing or duplicate key or a source error. It has no `rejected` draft.
- Every preview row carries its cached candidates; the workspace does not show them.

Assumption: the workspace stays reachable during Phase 2 so reviewers have a working path while the new view is checked. This is a sequencing choice, not a proposal decision.

Deviation from the proposal's delivery order: the proposal's first step includes staged saves in the existing grid. Here staged saves are built once, in the new view in Phase 2, because Phase 2 replaces the existing grid.

## Phase Plan

### Phase 1: Batch Save For Every Review Decision

**Goal**

The batch save accepts Reject and checks only the source rows of the keys it saves.

**Focus**

- a `rejected` draft with the same rules as the current single-write reject
- the batch source check limited to submitted keys, matching the single-row save
- the workspace keeps working unchanged on top of the changed batch

**Depends On**

- Nothing. The proposal has no open questions.

**Outputs**

- a batch save that Phase 2 uses for every review decision

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-6`) A batch with `rejected` drafts saves them with the same result as the single-write reject; a batch with any invalid draft saves nothing and names the key.
- `PH1-AC-2` (from `P-AC-7`) A batch whose submitted keys are valid saves when other source rows have missing or duplicate keys or source errors. A submitted key that is missing, repeated or has a source error rejects the batch and is named. A source that cannot be resolved rejects the batch.

**Validation Milestones**

- `VM-1` Backend service and endpoint tests cover the `rejected` draft, an all-or-nothing batch with one invalid draft, and each source-error case for submitted and other keys (`PH1-AC-1`, `PH1-AC-2`).
- `VM-2` Existing workspace and batch tests pass unchanged (`PH1-AC-1`).

**Task-Plan Handoff**

- Source criteria: `P-AC-6`, `P-AC-7`.
- Keep the batch's other checks: displayed values, curated-value confirmation, protected links and the all-or-nothing write.
- Add the frontend request and result types for `rejected`; no UI uses them yet.

**Readiness**

Ready for a task plan.

**Status**

Implemented on 2026-12-05 and merged into `dev` through pull request #897 (commit `e442cfaf`). `VM-1` and `VM-2` pass; see the [task plan](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_1_TASK_PLAN.md#validation-evidence). One deviation from `VM-2`: an existing batch test's expected `counts` gained `"rejected": 0`. `make lint` and two project mapper tests fail on code this phase did not change.

### Phase 2: The Single View

**Goal**

The **Reconcile** action opens the new view: the grid with **Hide reviewed** and an active row, and the decision pane with Candidates, Search and Browse, saving every decision in one batch.

**Focus**

- the grid built from `ReconciliationGrid`, with **Hide reviewed**, the active row from `ReviewQueueGrid`, the Score column on the top cached candidate, and the actions column reduced to **Clear**
- the decision pane as its own component: Candidates with one empty state, Search with the suggestions fallback, Browse, Accept, New, Reject, Skip and notes
- staged drafts for accept, New and Reject, with the unsaved count, **Save**, **Discard** and browser restore
- the prompts before Export to Mapping and Find Candidates when drafts are staged
- the workspace shortcuts moving through the grid's visible rows
- the collapsible pane and the resizable divider

**Depends On**

- Phase 1 batch save

**Outputs**

- the new view, reached through **Reconcile**; the workspace still reached through **Review**

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-2`) With **Hide reviewed** on, the grid lists the rows Needs review lists for the same data, including rows that cannot be reviewed and an accepted row with an invalid saved reference; with it off, every row; it combines with the status and text filters.
- `PH2-AC-2` (from `P-AC-3`) Clicking a row or using the shortcuts sets the active row, which the pane shows; movement follows the grid's sort and filter order, and shortcuts are ignored while typing.
- `PH2-AC-3` (from `P-AC-4`) The Candidates tab lists the active row's cached candidates with scores, or one empty state that offers Find Candidates and a search for the label.
- `PH2-AC-4` (from `P-AC-5`) A reviewer can accept from Candidates, Search or Browse, mark New, reject and skip without a dialog other than the New curation form.
- `PH2-AC-5` (from `P-AC-6`) Accept, New and Reject are staged and saved in one batch; a failed batch keeps the drafts and shows the issue per key.
- `PH2-AC-6` (from `P-AC-8`) Export to Mapping and Find Candidates do not run while drafts are staged until the reviewer saves or discards them.
- `PH2-AC-7` (from `P-AC-9`) When record selection is unavailable, Search uses the suggestions endpoint and says why record search is unavailable; Browse is disabled with the reason; Candidates, New and Reject work.
- `PH2-AC-8` (from `P-AC-10`) The grid keeps sorting, filters and the **Property mappings** group, and stays responsive with about 1,000 rows and the pane open.
- `PH2-AC-9` (from `P-AC-11`) Staged drafts are restored after a reload.

**Validation Milestones**

- `VM-3` Frontend component tests for the grid cover **Hide reviewed**, its precedence rule and filters, the active row, and a decided row staying visible until save (`PH2-AC-1`, `PH2-AC-2`).
- `VM-4` Frontend component tests for the pane cover the default tab, the Candidates list and empty state, each decision action, and the suggestions fallback with Browse disabled (`PH2-AC-3`, `PH2-AC-4`, `PH2-AC-7`).
- `VM-5` Frontend store and component tests cover staging, **Save**, **Discard**, a failed batch, the prompts before Export and Find Candidates, and draft restore (`PH2-AC-5`, `PH2-AC-6`, `PH2-AC-9`).
- `VM-6` Keyboard tests cover movement in sort and filter order and shortcuts ignored in fields (`PH2-AC-2`).
- `VM-7` A manual check with about 1,000 rows confirms scrolling, sorting, filtering and row movement stay responsive with the pane open (`PH2-AC-8`).

**Task-Plan Handoff**

- Source criteria: `P-AC-2` to `P-AC-6`, `P-AC-8` to `P-AC-11`.
- Start from `ReconciliationGrid`; reuse the workspace's Search and Browse, draft staging and restore, and the curation form with its discard confirmation; put the pane in its own component.
- **Clear** and **Add Manual Link** keep their direct writes and dialogs.
- The cache format does not change.
- Leave the workspace and **Review** working; removal is Phase 3.

**Readiness**

Ready for a task plan once Phase 1 is in `dev`.

**Status**

Implemented on 2026-12-05. `VM-3` to `VM-6` pass, and the `VM-7` steps passed in a scripted headless run with 1,000 rows; see the [task plan](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_2_TASK_PLAN.md#validation-evidence). The maintainer's own check of visible pauses passed on 2026-12-05, which confirms `PH2-AC-8`. That run found that every batch save was refused since commit `307e27f4`; this phase fixes it. Accept, **New** and **Reject** also work on a row that has a business key and row errors; the batch save refuses a row with a source error and names it. This keeps the direct re-accept of an invalid saved reference.

### Phase 3: One Entry Point And Removal Of The Old Views

**Goal**

The single view is the only review view, opened by one action, and the user documentation describes it.

**Focus**

- a parity check of the new view against the workspace on the same specifications
- one **Reconcile & Review** action in the specifications list
- removal of the workspace (`ReconciliationWorkspace` and `ReviewQueueGrid`, after the pane has taken over the parts it reuses), the candidate dialog, `AlternativeSearchDialog` and the grid's single-row decision saves
- the reconciliation guide, in-app help, and the backlog entries the proposal names (R1, R3, R5, R23, R34)

**Depends On**

- Phase 2 view in `dev`, with `VM-7` passed

**Outputs**

- one review view, which label grouping Phase 5 builds on

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-1`) The Reconcile & Review tab shows one view, and the specifications list has one action that opens it.
- `PH3-AC-2` (from `P-AC-2`, `P-AC-5`) On the same specifications, every row the workspace listed and every decision it could make is available in the new view.
- `PH3-AC-3` (from `P-AC-9`) No search path is lost: a type without record selection can still be searched in the new view.

**Validation Milestones**

- `VM-8` A manual parity check on at least one specification with record selection and one without compares the workspace and the new view before removal (`PH3-AC-2`, `PH3-AC-3`).
- `VM-9` Frontend tests for the specifications list and the tab cover the single action and the single view; tests for removed components are removed or moved to the new view (`PH3-AC-1`).
- `VM-10` The documentation link check passes and the guide and help match the shipped controls (`PH3-AC-1`).

**Task-Plan Handoff**

- Source criteria: `P-AC-1`, `P-AC-2`, `P-AC-5`, `P-AC-9`.
- Remove nothing before `VM-8` passes.
- Record in the backlog which items this view covers, per the proposal.

**Readiness**

Ready for a task plan once Phase 2 is in `dev`.

**Status**

Implemented on 2026-12-05. See the [Phase 3 task plan](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_3_TASK_PLAN.md) for results and differences from the plan. `VM-8` passed as a scripted headless run before removal; `VM-9` and `VM-10` passed afterwards. The backlog keeps threshold filtering open under R5. The label grouping Phase 5 plan and task plan were updated on 2026-12-05 to target this view (Cross-Phase Rules).

## Cross-Phase Rules

- Keep each phase shippable: the workspace keeps working after Phases 1 and 2.
- Parity with the workspace is the measure for removing it; nothing is removed in Phase 2.
- Do not change the candidate cache, Search or Browse queries, or Export to Mapping.
- Update the reconciliation guide and in-app help in the phase that changes what reviewers see (Phases 2 and 3).
- After Phase 3, update the label grouping Phase 5 plan and task plan so Area 4 targets this view, before Phase 5 starts.

## Validation Strategy

- Backend service and endpoint tests for the batch changes in Phase 1.
- Frontend component, store and keyboard tests for the view and pane in Phase 2.
- Manual checks: responsiveness with about 1,000 rows (Phase 2) and parity with the workspace before removal (Phase 3).
- Each phase passes the existing backend and frontend test suites for the areas it changes.
