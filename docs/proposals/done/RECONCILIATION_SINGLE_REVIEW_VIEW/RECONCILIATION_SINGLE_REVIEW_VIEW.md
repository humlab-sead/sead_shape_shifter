# Review Reconciliation Rows In One View With Candidates, Search And Browse Beside The Grid

## Status

- **Implemented** (merged into `dev` in [PR #897](https://github.com/humlab-sead/sead_shape_shifter/pull/897), [PR #899](https://github.com/humlab-sead/sead_shape_shifter/pull/899) and [PR #900](https://github.com/humlab-sead/sead_shape_shifter/pull/900)).
- Scope: the Reconcile & Review tab in the frontend, the batch decision save, and the entry points in the specifications list
- Goal: one view where a reviewer sees every row, filters to the rows that still need review, and decides each row from candidates, search or browse without dialogs
- Validation: each phase's results are in its task plan; the last is the [Phase 3 task plan](RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_3_TASK_PLAN.md#validation-evidence). Parity with the removed views was checked in a scripted headless browser run against a stand-in Authority Service.
- Remaining follow-up: threshold filtering stays open as R5 in the [reconciliation improvement backlog](../../RECONCILIATION_IMPROVEMENTS_BACKLOG.md).

Related: [Group Variant Labels And Curate New Entities During Reconciliation](../../RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING.md). This proposal should be delivered before its [Phase 5](../../RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-5-groups-in-reconciliation-and-export), which adds grouping controls to the reconciliation UI.

## Summary

Replace the two views in the Reconcile & Review tab, the reconciliation grid and the review workspace, with one view. The grid is on the left and shows every row, with a **Hide reviewed** toggle that gives the current Needs review list. A pane on the right has three tabs for the active row: **Candidates** (the results of Find Candidates), **Search** and **Browse**. All decisions are staged and saved in one batch, as the workspace does today.

Do this before grouping is built. Otherwise grouping must be added to both views, or placed in a view that reviewers do not use for most of their work.

## Problem

The Reconcile & Review tab has two views of the same rows, and each is missing what the other does well:

- **Moving between them.** A reviewer chooses a view from the specifications list on the Configuration tab: **Reconcile** opens the grid and **Review** opens the workspace. The Reconcile & Review tab has no control to switch, so the reviewer goes back to Configuration.
- **Find Candidates looks like it applies to both.** The button is shown above both views, but its results are visible only in the grid. The workspace treats a proposed row as undecided and does not show its candidates or score.
- **The grid is slow for searching.** Accepting a candidate, searching for another target and marking a row New each open a dialog. There is no way to browse the full list of target rows.
- **The workspace hides context.** Its Needs review list has one column, no sorting and no property columns. Accepted and rejected rows are not listed, so a reviewer cannot see or change them there.
- **Two ways of saving.** The grid saves each decision at once; the workspace stages decisions and saves them in one batch. A reviewer must remember which view does which.

Grouping (Phase 5 of label grouping) needs the full row list, many-row selection, sorting and the property columns, which only the grid has. Most review happens in the workspace. Building grouping on the current views would put it in the grid, away from where reviewers work, or require it twice.

## Scope

- One view in the Reconcile & Review tab, replacing the grid and the workspace.
- The **Hide reviewed** toggle and its interaction with the existing status and text filters.
- The right pane with **Candidates**, **Search** and **Browse** tabs, and the decision actions for the active row.
- Staged decisions with one batch save for every decision type, including Reject, and a batch source check limited to the submitted keys.
- Keeping the suggestions search for types where record selection is unavailable.
- One entry action in the specifications list.
- Placement of **Find Candidates**, **Add Manual Link** and **Export to Mapping**.
- Keyboard movement and the existing workspace shortcuts in the new view.

## Non-Goals

- Grouping, **Group under…**, and the two-level row display. These stay in label grouping Phase 5, which will build on this view.
- Changing candidate matching, Search or Browse queries, the candidate cache or Export to Mapping.
- Choosing a manual-link target by search (backlog R6). The manual link dialog stays as it is.
- Undo, preset reasons and other open backlog items, except where this view covers them (see [Backlog items](#backlog-items)).
- Replacing AG Grid.

## Current Behavior

Verified on `dev` at `65863d0e`:

- `ReconciliationView.vue` shows either `ReconciliationWorkspace` (when `reviewMode` is true) or `ReconciliationGrid`. The specifications list sets `reviewMode` through two actions: **Reconcile** (`mdi-auto-fix`) and **Review** (`mdi-clipboard-search-outline`). The only switch inside the tab is the workspace's fallback button, "Use the review grid instead", shown when record review is unavailable.
- **Find Candidates**, **Add Manual Link** and **Export to Mapping** sit above both views.
- `ReconciliationGrid` is AG Grid Community 32.3. It has a status filter (chips), a text filter, sortable columns, a **Property mappings** column group that shows the first mapped property when closed and the rest when opened, and an actions column built as HTML strings: search, reject, New, manual link, clear, and **Review (n)** for candidates. Each decision is saved at once through `updateMapping`. Search, candidate review and New open dialogs (`AlternativeSearchDialog`, the candidate dialog and `NewDecisionCurationDialog`). `AlternativeSearchDialog` searches through the suggestions endpoint (`GET .../reconciliation/{entity}/{target}/suggest`), which does not depend on the record-selection capabilities.
- `ReconciliationWorkspace` lists rows in `ReviewQueueGrid`, a one-column AG Grid with single-row selection and sorting off, so the order matches Previous and Next. The list first keeps every row that cannot be reviewed (no business key or row errors), whatever its saved status. Of the other rows it keeps those without a saved decision, New rows and rows with a staged draft; accepted and rejected rows drop out. Row errors include an accepted decision whose saved reference is invalid, so such a row stays listed. The right side has **Search** and **Browse** tabs, enabled by the type's `search_supported` and `browse_supported` capabilities. Drafts are staged, saved with `saveDecisionBatch`, and restored from browser storage after a reload. Shortcuts are Alt+Right (next), Alt+Left (previous), Alt+Down (skip), Alt+Enter (stage the selected target) and Alt+Backspace (stage New).
- The batch save accepts only `accepted` and `local-only` drafts. Reject exists only as a single write.
- The batch save rejects the whole batch when **any** current source row has a missing or duplicate business key or a source error, even if no draft names that row. The single-row save checks only the row it saves, so it still works for valid rows of a partly invalid source.
- Find Candidates writes candidates to a per-project cache file, one Feather file per entity and target field, with one record per candidate. A key whose search found nothing loses its records, so the preview returns `candidates: []` both for "no matches" and for "never searched". Every preview row carries its cached `candidates`, also after a reload. The cache stores no time of the run. The workspace drops `candidates` from the row values it shows.

## Proposed Design

### Layout

One view replaces both. The grid is on the left, the decision pane on the right, with the existing resizable divider between them. The pane can be collapsed to give the grid the full width, for example to read many property columns.

```text
┌ Reconcile & Review: feature_type → feature_type_name ───────────────────────────────────────────────┐
│ [Find Candidates] [Add Manual Link]                         3 unsaved  [Save] [Discard]   [Export] │
│ [☑ Hide reviewed]  All · Proposed · Accepted · Rejected · New · Unresolved · Errors [Search rows… ] │
├──────────────────────────────────────────────────────────────┬┬──────────────────────────────────────┤
│ St │ Business key │ Search label     │ ▸ Property mappings │ Score │ Target ││ ▸ "Pit, refuse"  Proposed  [◂][▸]  │
│ ●  │ k-0012       │ Pit              │ …                   │  92%  │        ││ [Candidates 3] [Search] [Browse]     │
│ ▶● │ k-0013       │ Pit, refuse      │ …                   │  88%  │        ││ ┌──────────────────────────────────┐ │
│ ○  │ k-0014       │ Posthole         │ …                   │   –   │        ││ │ ◉ Refuse pit      88%  id 1042  │ │
│ ◆  │ k-0015       │ Hearth (new)     │ …                   │   –   │ New    ││ │ ○ Pit             71%  id  317  │ │
│ ⚠  │ –            │ (no key)         │ …                   │   –   │        ││ │ ○ Rubbish pit     64%  id 2210  │ │
│ …                                                                         ││ └──────────────────────────────────┘ │
│                                                                           ││ Notes [                            ] │
│                                                                           ││ [Accept] [New…] [Reject] [Skip]      │
│ Showing 412 of 958 rows                                                   ││ Alt+Enter accept · Alt+→ next        │
└──────────────────────────────────────────────────────────────┴┴──────────────────────────────────────┘
  ▶ = active row      ● proposed   ○ undecided   ◆ New   ⚠ cannot be reviewed      ┊ = resizable divider
```

### The grid

- The grid starts from today's `ReconciliationGrid`: the same columns, status filter, text filter, sorting, pinned columns and **Property mappings** group.
- **Hide reviewed** applies today's Needs review rule in the same order. Rows that cannot be reviewed (no business key or row errors) always stay visible. Of the other rows, it hides those whose saved decision is accepted or rejected and that have no staged draft. An accepted row with an invalid saved reference therefore stays visible, because the reference error is a row error. The toggle is on when the view opens, and it combines with the status and text filters.
- A row decided while **Hide reviewed** is on stays visible until the batch is saved, so the active row does not disappear under the reviewer.
- Clicking a row makes it the active row and shows it in the pane. The active row is highlighted and kept in view, as in Needs review today.
- The actions column is removed. Its actions move to the pane, except **Clear** for a saved decision or sidecar mapping, which stays as a row action with its existing confirmation dialog because it changes saved data directly.
- The **Score** column shows the top cached candidate's score, so a reviewer can sort by it and work through strong matches first.
- Row selection for many rows is not added here. Phase 5 adds a checkbox column for **Group under…**, separate from the active row.

### The decision pane

The pane header shows the active row's label, its saved status, and Previous and Next buttons. Below it are three tabs:

```text
┌ Candidates 3 ───────────────┐  ┌ Candidates 0 ───────────────────┐
│ ◉ Refuse pit   88%  id 1042 │  │ No cached candidates.           │
│ ○ Pit          71%  id  317 │  │ Run Find Candidates or search   │
│ ○ Rubbish pit  64%  id 2210 │  │ manually.                       │
│                             │  │ [Search for "Posthole"]         │
└─────────────────────────────┘  └─────────────────────────────────┘
 row has cached candidates        row has none
```

- **Candidates** lists the active row's cached candidates with score and ID. Selecting one and choosing **Accept** stages an accepted decision.
- A row without cached candidates shows one empty state, because the preview cannot tell a search that found nothing from a search that never ran. **Search for "<label>"** opens the Search tab with the label as the query.
- **Search** and **Browse** are the workspace's existing tabs. The pane opens on **Candidates** when the active row has candidates, otherwise on **Search**.
- **New…** opens the existing curation form (`NewDecisionCurationDialog`) and stages a New decision. **Reject** stages a rejected decision. **Skip** moves to the next row without a decision. Notes are entered in the pane.

### When record selection is unavailable

The workspace's Search and Browse use the record-selection capabilities; the grid's search dialog uses the suggestions endpoint instead. The pane keeps both paths, so removing the dialog loses no search:

| Record selection | Search tab | Browse tab |
|---|---|---|
| Available, type supports search or browse | Record search, as in the workspace | Enabled when the type supports browse |
| Unavailable (no selection descriptor, capability load failed), or type supports neither | Suggestions search, as in today's dialog, with a note saying record search is unavailable and why | Disabled, with the reason |

Candidates, New and Reject work in both cases. The workspace's fallback to the grid is removed because the grid is always shown.

### Saving

- Every decision is staged: accept, New and Reject. Staged rows show their draft status in the grid with an unsaved marker. **Save** sends one batch; **Discard** drops all drafts after confirmation. Drafts are restored from browser storage after a reload, as today.
- The batch save gains a `rejected` draft. Its rules match the current single-write reject, including the checks on parents of groups that Phase 5 will add.
- The batch save checks source rows the way the single-row save does. It rejects the batch when a **submitted** key is missing, repeated or has a source error, and names the key; a batch with any invalid draft still saves nothing. Missing or duplicate keys and source errors in rows that no draft names no longer block the batch. Without this change, removing single-row saves would stop all review of a specification with one bad source row. If the source rows cannot be resolved at all, the batch is still rejected.
- Immediate single-row saves from the grid are removed. **Clear** and **Add Manual Link** keep their current direct writes and confirmations, because they are not review decisions.
- **Export to Mapping** and **Find Candidates** ask the reviewer to save or discard staged drafts first, because both read saved decisions.

### Entry point and toolbar

- The specifications list has one action, **Reconcile & Review**, which opens this view. The separate **Reconcile** and **Review** actions are removed.
- **Find Candidates**, **Add Manual Link** and **Export to Mapping** stay in the toolbar above the view. Find Candidates now fills the Candidates tab, so its effect is visible where the reviewer works.

### Keyboard

- The workspace shortcuts work in the whole view: Alt+Right and Alt+Left move the active row through the grid's visible rows in their current sort and filter order, Alt+Down skips, Alt+Enter accepts the selected candidate or result, Alt+Backspace opens New.
- Shortcuts are ignored while the reviewer types in a field, as today.

### Backlog items

This view covers these items in the [reconciliation improvement backlog](../../RECONCILIATION_IMPROVEMENTS_BACKLOG.md), which should be updated when it ships:

- **R1** (top candidate in the grid, accepted explicitly): covered by the Score column and the Candidates tab.
- **R3** (keyboard shortcuts in the candidate grid): covered by the workspace shortcuts in the merged view.
- **R5** (Needs review filters and sorting): covered by the grid's filters and sorting with **Hide reviewed**.
- **R23** (skip and resume in candidate-grid review): covered by Skip and the restored drafts.
- **R34** (inspect saved decisions in the workspace): covered, because saved rows are shown when **Hide reviewed** is off.

## Alternatives Considered

- **Keep two views and add a switch in the tab.** Fixes navigation and is the smallest change. Reviewers still choose between fast search and the full list, and grouping still has to be built twice.
- **Grid on top, decision pane below.** Keeps the grid's full width but leaves too little height for the candidate list, browse results and notes at once.
- **Build the merged view on `ReviewQueueGrid`.** It has the active-row behavior but none of the grid's columns, filters or column groups. Starting from `ReconciliationGrid` and moving the active-row behavior into it is less work.
- **Another table component, such as Vuetify `v-data-table`.** Would mean rebuilding column groups, sorting and rendering of only the visible rows that AG Grid already provides.
- **Keep immediate saves for Reject.** Leaves two ways of saving in one view. A staged Reject is one more draft type in an existing batch.

## Risks And Tradeoffs

- **Screen width.** The grid and the pane share the width. Pinned columns, the closed property group, the divider and the collapsible pane reduce this; narrow screens still get a cramped grid.
- **Reviewers lose immediate saves.** A reviewer used to the grid must now press **Save**. The unsaved count, the reload restore and the prompt before Export reduce the risk of lost work.
- **Large component.** The workspace is about 1,600 lines and the grid about 1,050. The merge should move the pane into its own component instead of growing one file.
- **Less detail about candidates.** The cache has no time of the run and no record of searches that found nothing, so the Candidates tab does not say how old its results are or whether a row was searched. Neither is needed; showing whether a row was searched would also change the cache format.
- **The batch accepts more.** A specification with some bad source rows can now be reviewed through the batch. Each submitted key is still checked, so no decision is saved for a bad row.
- **Phase 5 must be re-planned.** Its Area 4 targets the current grid and workspace and must be updated before implementation starts.

## Testing And Validation

- Component tests for the grid: **Hide reviewed** with each status, an accepted row with an invalid saved reference staying visible, rows without a key staying visible, its combination with the status and text filters, a row decided while hidden stays until save, active row highlight and scroll.
- Component tests for the pane: default tab choice, the Candidates list and its empty state, accept from each tab, New, Reject, Skip, the suggestions search when record selection is unavailable, and disabled Browse with its reason.
- Backend tests for the batch: the `rejected` draft; a batch for valid keys saves when other source rows have missing or duplicate keys or source errors; a batch with one submitted key that is missing, repeated or has a source error saves nothing and names the key; a source that cannot be resolved rejects the batch.
- Tests that Export to Mapping and Find Candidates ask to save or discard staged drafts.
- Keyboard tests: movement follows sort and filter order; shortcuts are ignored in fields.
- Draft restore after reload, including drafts for rows that no longer exist.
- Manual check with about 1,000 rows: scrolling, sorting, filtering and moving through rows stay responsive with the pane open.

## Acceptance Criteria

- `P-AC-1` The Reconcile & Review tab shows one view with the grid and the decision pane. The specifications list has one action that opens it.
- `P-AC-2` With **Hide reviewed** on, the grid lists the same rows as Needs review does today: rows that cannot be reviewed stay visible whatever their saved status, including an accepted row with an invalid saved reference, and accepted or rejected rows without a draft are hidden. With it off, the grid lists every row. It combines with the status and text filters.
- `P-AC-3` Clicking a row or moving with the keyboard sets the active row, which the pane shows; movement follows the grid's current sort and filter order.
- `P-AC-4` The **Candidates** tab lists the active row's cached candidates with their scores. A row without cached candidates shows one empty state that offers Find Candidates and a search for the row's label.
- `P-AC-5` A reviewer can accept from Candidates, Search or Browse, mark New, reject and skip without opening a dialog, except the existing New curation form.
- `P-AC-6` Accept, New and Reject are staged and saved in one batch; a batch with an invalid draft saves nothing and names the key.
- `P-AC-7` A batch whose submitted keys are valid saves, even when other source rows have missing or duplicate keys or source errors.
- `P-AC-8` Export to Mapping and Find Candidates do not run while drafts are staged until the reviewer saves or discards them.
- `P-AC-9` When record selection is unavailable, the Search tab searches through the suggestions endpoint and says why record search is unavailable; Browse is disabled with the reason; Candidates, New and Reject still work.
- `P-AC-10` The grid keeps its sorting, filters and **Property mappings** column group, and stays responsive with about 1,000 rows and the pane open.
- `P-AC-11` Staged drafts are restored after a reload, as in the workspace today.

## Planning Handoff

Confirmed decisions:

- One view; the grid starts from `ReconciliationGrid` and takes the active-row behavior from `ReviewQueueGrid`, which is then removed.
- The decision pane has **Candidates**, **Search** and **Browse** tabs. Candidates reads the cached candidates already on each preview row, with one empty state; the cache format does not change.
- Search falls back to the suggestions endpoint when record selection is unavailable; Browse is then disabled.
- **Hide reviewed** reproduces today's Needs review rule, with rows that cannot be reviewed taking precedence over saved status, and is on by default.
- All review decisions are staged and saved in one batch; the batch gains `rejected`, and its source check covers only the submitted keys.
- **Clear** and **Add Manual Link** keep their direct writes and dialogs.
- AG Grid Community stays.

Preserve: the batch save's all-or-nothing behavior for submitted drafts and its other checks, the Phase 2 curation form and its discard confirmation, browser draft restore, Search and Browse capability checks, the protected-link checks, and Export to Mapping's ownership and version checks.

Expected validation: the tests above, and the manual check with about 1,000 rows.

No open questions block a phase plan.

Phase 5 of label grouping depends on this work. Its Area 4 should target this view: the checkbox column and **Group under…** in the grid, staged group changes in the same batch as decisions, and children shown in the grid instead of being kept out of a separate queue.

## Recommended Delivery Order

1. The batch changes: the `rejected` draft and the source check limited to submitted keys. Then staged saves for every decision in the grid.
2. The merged view: grid with **Hide reviewed** and the active row, the decision pane with Candidates, Search (including the suggestions fallback) and Browse, the toolbar prompts, keyboard movement, and the single entry action.
3. Remove the old views, the dialogs the pane replaces, and the second entry action; update the reconciliation guide, in-app help and backlog.

## Final Recommendation

Replace the grid and the review workspace with one view: the grid on the left with **Hide reviewed**, and a pane on the right with Candidates, Search and Browse for the active row. Stage every decision and save it in one batch. Deliver it before label grouping Phase 5, so grouping is built once, in the view reviewers use.
