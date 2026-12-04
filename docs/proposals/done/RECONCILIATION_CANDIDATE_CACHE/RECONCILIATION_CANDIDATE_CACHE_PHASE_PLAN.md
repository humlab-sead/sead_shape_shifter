# Reconciliation Candidate Cache — Phase Plan

Source: [Store Reconciliation Candidates In A Cache Outside The Catalog](RECONCILIATION_CANDIDATE_CACHE.md)

## Summary

Deliver the proposal in two phases. Phase 1 moves candidate lists into cache files. Phase 2 stops keeping catalog entries that hold neither a decision nor notes. The application works after each phase.

## Problem

Candidate search results make up most of the reconciliation catalog, which is parsed after each change and rewritten on each save.

## Scope

In scope: storing and reading candidates, and which entries the catalog keeps.

Out of scope: the proposal's non-goals, including protection against simultaneous edits and conversion of existing candidate lists.

## Current Position

- Candidates are saved inside each catalog entry. Preview, search results and the confidence value of a saved decision are read from there.
- Candidate search creates a `proposed` entry for each searched row.
- The single-row save requires an existing catalog entry.
- Measured on one deployed 3.0 MB catalog: removing candidates but keeping all entries gives about 1.7 MB, parsed in about 0.1 s instead of 0.5 s. Keeping only decisions and notes gives about 2 KB.
- Today, deleting a single decision removes the whole entry, candidates included. The proposal changes this: the cached candidates are kept.

## Phase Plan

### Phase 1: Move Candidates Into Cache Files

**Goal**

Candidates are written to and read from cache files, and the catalog no longer holds them.

**Focus**

- one cache file per entity and target field
- candidate search, preview and decision saving use the cache
- cache removal when a specification is deleted

**Depends On**

- the proposal

**Outputs**

- a cache that Phase 2 can use to tell which rows have candidates
- a catalog that still has one entry per searched row, without candidates

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-1`) After a candidate search, the saved catalog contains no candidates.
- `PH1-AC-2` (from `P-AC-2`) Preview, search results and review show the candidates returned by the search, also after a server restart.
- `PH1-AC-3` (from `P-AC-3`) Accepting a candidate found by search saves its confidence value.
- `PH1-AC-4` (from `P-AC-5`) A new search, and deleting the cache, leave decisions and notes unchanged. With a missing or unreadable cache file, preview still works and rows show as unresolved.
- `PH1-AC-5` (from `P-AC-6`) Deleting a specification, directly or through the YAML editor, removes its cache file and no other.
- `PH1-AC-6` (from `P-AC-7`) A catalog that contains candidates loads without errors and is saved without them.

**Validation Milestones**

- `VM-1` Backend tests pass for search, preview, saving, specification deletion and cache failure cases (`PH1-AC-1` to `PH1-AC-6`).
- `VM-2` In the running application, search and accept a candidate on a large entity, restart the server and review again (`PH1-AC-2`, `PH1-AC-3`).

**Task-Plan Handoff**

- File format, location, columns and write rules are fixed by the proposal's Cache Files and Behavior sections.
- A search replaces cached rows for the keys it searched and keeps the rows for other keys, including decided ones.
- File names must stay inside the cache folder, and two specifications must never share a file.
- Preview rows and search results keep their current shape. The catalog returned by the API loses `candidates`.
- `candidate_id` stays in the catalog.
- No blocking questions.

**Readiness**

Ready for a task plan.

### Phase 2: Keep Only Decisions And Notes In The Catalog

**Goal**

The catalog holds an entry only when it has a decision or notes.

**Focus**

- no empty `proposed` entries from search or from later saves
- rows with cached candidates and no entry behave as `proposed`
- single-row save and pre-save comparison without an entry
- counts based on the remaining entries

**Depends On**

- Phase 1

**Outputs**

- the proposal's end state
- documentation that describes the shipped storage

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-1`) After a candidate search, the catalog contains no `proposed` entries without notes. Existing ones are removed at the next save.
- `PH2-AC-2` (from `P-AC-2`) A row with cached candidates and no entry is returned as `proposed` and can be reviewed. A searched row without candidates shows as unresolved.
- `PH2-AC-3` (from `P-AC-3`) Both the single-row save and the batch save accept a cached candidate for a row without an entry, and save the source value and confidence.
- `PH2-AC-4` (from `P-AC-4`) Saving a decision on such a row reports no conflict when no one else has changed it, and still reports one when someone has.
- `PH2-AC-5` (from `P-AC-5`) Accepted, local-only and rejected decisions, and entries with notes, are kept. After a single decision is deleted, the row shows as `proposed` if it has cached candidates.

**Validation Milestones**

- `VM-3` Backend tests pass for catalog content, preview status, both save paths and decision deletion (`PH2-AC-1` to `PH2-AC-3`, `PH2-AC-5`).
- `VM-4` Frontend tests pass for the pre-save comparison, with and without a change by another user (`PH2-AC-4`).
- `VM-5` In the running application, search, review and save on a large entity without a false conflict (`PH2-AC-2`, `PH2-AC-4`).

**Task-Plan Handoff**

- The pre-save comparison must treat a `proposed` row without notes and a missing entry as equal. It ships in the same change as the removal of empty entries.
- The `proposed` and unmatched counts of a search result must keep their meaning, so they can no longer be derived from catalog entries.
- The specification mapping count and the `proposed` count after a batch save count only remaining entries. This is accepted in the proposal.
- No blocking questions.

**Readiness**

Ready for a task plan after Phase 1.

## Cross-Phase Rules

- Do not convert existing candidate lists. Users run the search again.
- Keep the current preview and search result shapes.
- Update the reconciliation description in [DESIGN.md](../../../DESIGN.md) in the phase that changes the behavior it describes.

## Validation Strategy

Each phase uses focused backend tests, frontend tests where the frontend changes, and one check in the running application. Task plans name the exact tests and commands.

## Final Recommendation

Deliver Phase 1 first. It removes candidates from the catalog without changing how rows are reviewed. Phase 2 then removes the remaining empty entries.
