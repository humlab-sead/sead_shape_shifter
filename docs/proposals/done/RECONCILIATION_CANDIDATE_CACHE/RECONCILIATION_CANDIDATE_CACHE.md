# Store Reconciliation Candidates In A Cache Outside The Catalog

## Status

- **Implemented** (branches `reconciliation-candidate-cache` and `feat/reconciliation-keep-only-decisions`; merged in [PR #868](https://github.com/humlab-sead/sead_shape_shifter/pull/868) and [PR #869](https://github.com/humlab-sead/sead_shape_shifter/pull/869)).
- Scope: where candidate search results are stored
- Goal: keep `shapeshifter.reconciliation.yml` to specifications, decisions and notes
- Validation: recorded in the [Phase 2 task plan](RECONCILIATION_CANDIDATE_CACHE_PHASE_2_TASK_PLAN.md), including the check in the running application (`V-8`).

## Summary

Move candidate lists out of `shapeshifter.reconciliation.yml` into one Feather file per entity and target field. Treat the files as a cache: they can be deleted at any time and are rebuilt by running candidate search again.

## Problem

Candidate search stores an entry for every row it searches, with the returned candidates, in the catalog. These are search results, not something a user configured or decided, but they make up most of the file. The whole file is parsed after each change and rewritten on each save.

In one deployed catalog of 3.0 MB with about 8,500 entries, five entries held a decision. Splitting its content in memory gave:

| Content                                              | Size    | Read time    |
|------------------------------------------------------|---------|--------------|
| Catalog today                                        | 3033 KB | about 520 ms |
| Catalog with only decisions and notes                | 2.3 KB  | under 1 ms   |
| Candidates for the largest specification, as Feather | 510 KB  | about 3 ms   |

Saving a catalog of this size took about 1.6 s in an earlier test, and the server handles no other request during that time.

## Scope

- Storing and reading candidate search results.
- Which entries the catalog keeps.

## Non-Goals

- Protecting users from overwriting each other's decisions. That needs separate version checks.
- Moving decisions to another storage format.
- Detecting outdated candidates. As today, users run the search again after changing a specification or source data.
- Converting existing candidate lists. There is no reconciliation data that must be migrated.

## Proposed Design

### Cache Files

Each specification has one file:

```text
<project>/.cache/candidates/<entity>--<target_field>.feather
```

The file has one row per candidate, in the order the matching service returned them: `local_key_value`, `id`, `name`, `score`, `match`, `description` and `distance_km`. The full `local_key_value` is the key. It needs no hash. File names must be made safe, so that an entity or field name cannot point outside the cache folder.

pandas and pyarrow are already project dependencies.

### Catalog

The catalog entry no longer has `candidates`. It keeps `candidate_id`, which records the reference selected in an accepted decision. It keeps an entry only if the entry has a decision (a status other than `proposed`) or notes. Candidates in existing files are ignored, and those files shrink at their next save.

### Behavior

| Action                     | Behavior                                                                                                                                                                                            |
|----------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Candidate search           | Replaces the cached rows for the keys it searched and keeps the other rows. It no longer creates empty `proposed` entries in the catalog.                                                           |
| Preview                    | Adds cached candidates to each row by `local_key_value`. A row with candidates and no catalog entry is returned as `proposed`.                                                                      |
| Saving a decision          | Takes the confidence value from the cached score. A single-row save no longer requires an existing catalog entry if the key has cached candidates, and takes the source value from the source rows. |
| Deleting a single decision | Keeps the cached candidates. The row is returned as `proposed` again, without a new search.                                                                                                         |
| Deleting a specification   | Deletes its cache file, also when the specification is removed in the YAML editor.                                                                                                                  |
| Missing or unreadable file | Treated as empty. An unreadable file is logged. Rows show as unresolved until the search is run again.                                                                                              |

Cache files are written through a temporary file and a rename, under the existing project lock. Copying or renaming a project needs no special handling, since the cache is part of the project folder.

### API And Frontend

Preview rows and search results keep their current shape. The catalog returned by the API no longer contains candidates.

One frontend change is needed. Before saving, the browser compares the loaded preview rows with the catalog. A `proposed` row without notes now has no catalog entry, so the comparison must treat such a row and a missing entry as equal. Otherwise it reports a false conflict.

## Alternatives Considered

- **Remove only the empty entries.** Reduced the measured catalog by about 35%, which leaves search results as its main content.
- **One cache file for all specifications.** A search of a small specification would rewrite the candidates of a large one.
- **SQLite for decisions and candidates.** It also helps with simultaneous edits, but it is a much larger change. This proposal does not prevent it later.

## Risks And Tradeoffs

- Candidates are no longer readable in the YAML file.
- Losing the cache means repeating the search, which takes a while for large entities.
- Specifications show a lower mapping count, because only decisions and noted rows are counted. The `proposed` count after saving decisions drops in the same way.
- The catalog grows again as decisions accumulate. This change does not limit that.

## Testing And Validation

Add backend tests for each row in the behavior table, and a frontend test for the pre-save comparison. Check candidate search, review and saving in the running application with a large entity.

## Acceptance Criteria

- `P-AC-1`: After a candidate search, the catalog contains no candidates and no `proposed` entries without notes.
- `P-AC-2`: Preview and review show the same candidates as before, including after a server restart.
- `P-AC-3`: A candidate found by search can be accepted, and the saved decision has its confidence value.
- `P-AC-4`: Saving a decision on a searched row reports no conflict when no one else has changed that row.
- `P-AC-5`: Accepted, local-only and rejected decisions, and notes, are unchanged by a new search and by deleting the cache.
- `P-AC-6`: Deleting a specification removes its cache file.
- `P-AC-7`: A catalog that still contains candidates loads without errors.

## Final Recommendation

Store candidates in one Feather file per specification and keep only decisions and notes in the catalog. Handle simultaneous edits as a separate change.
