# Investigation findings: #867 reconciliation candidate cache

**Brief:** [Issue #867](https://github.com/humlab-sead/sead_shape_shifter/issues/867)  
**Status:** Partially conclusive  
**Environment / baseline:** Branch `dec-23rd-house-cleaning`, commit `bcc3b519`, checked 2026-12-23

## Executive summary

The requested implementation is present in the current code. PRs [#868](https://github.com/humlab-sead/sead_shape_shifter/pull/868) and [#869](https://github.com/humlab-sead/sead_shape_shifter/pull/869) merged the two planned phases: candidates are stored in per-specification Feather cache files, and the catalog drops empty `proposed` entries while retaining decisions and notes. The frontend comparison also treats an empty `proposed` row as equivalent to no catalog entry.

The issue remains **open** on GitHub. Focused backend and frontend tests passed locally. The final manual application check for phase 2 is not established: PR #869 says it was not run, while the checked-in task plan contains both “not run” and “pass” records for that check. The implementation therefore appears complete, but the end-to-end validation record needs reconciliation before calling the issue conclusively verified.

## Verified observations and reproduction

The original catalog-size report was not reproduced because no deployed catalog snapshot was available. Instead, the merged changes, current source, focused tests, issue state, and PR validation records were checked.

| ID | Observation or test | Source | Result | Assessment |
| --- | --- | --- | --- | --- |
| E1 | Issue state | [Issue #867](https://github.com/humlab-sead/sead_shape_shifter/issues/867) | Open, with no issue comments at the time checked. | Verified |
| E2 | Phase 1 moved candidate storage out of the catalog | [PR #868](https://github.com/humlab-sead/sead_shape_shifter/pull/868), merged 2026-12-03; [candidate cache](../../../backend/app/services/reconciliation/candidate_cache.py#L37); [mapping manager](../../../backend/app/services/reconciliation/mapping_manager.py#L130) | Cache files are Feather files under the project cache directory, one per entity and target field. PR validation reports a running-app check with about 7,500 rows, including review after a backend restart. | Verified in code; manual result is PR-reported |
| E3 | Phase 2 keeps only decisions and notes in the catalog | [PR #869](https://github.com/humlab-sead/sead_shape_shifter/pull/869), merged 2026-12-03; [model](../../../src/reconciliation/model.py#L93); [mapping manager](../../../backend/app/services/reconciliation/mapping_manager.py#L204) | `save_catalog` removes empty `proposed` entries before writing. Candidate search stores results in the cache, and preview derives `proposed` status for rows with cached candidates but no catalog entry ([service](../../../backend/app/services/reconciliation/service.py#L435), [search](../../../backend/app/services/reconciliation/service.py#L1774)). | Verified |
| E4 | Cached candidates can be reviewed and accepted without an empty catalog entry | [service](../../../backend/app/services/reconciliation/service.py#L1950); [decision tests](../../../backend/tests/services/test_reconciliation_service.py#L2353); [API tests](../../../backend/tests/api/v1/test_reconciliation_decisions.py#L174) | The service reads confidence from the candidate cache; tests cover accepting a cached candidate without an entry and candidate persistence across a restart. | Verified in code and tests |
| E5 | Specification deletion removes its cache file | [service](../../../backend/app/services/reconciliation/service.py#L1493); [cache](../../../backend/app/services/reconciliation/candidate_cache.py#L109) | Both direct deletion paths remove the cache for the deleted specification. | Verified |
| E6 | The frontend avoids the false conflict | [store](../../../frontend/src/stores/reconciliation.ts#L706); [decision rule](../../../frontend/src/utils/reconciliationDecision.ts#L9); [test](../../../frontend/src/stores/__tests__/reconciliation.test.ts#L296) | Empty `proposed` state without notes is normalized to a missing catalog entry before comparing. | Verified in code and tests |
| E7 | Legacy catalog entries and cache behavior have focused coverage | [catalog tests](../../../backend/tests/services/test_reconciliation_catalog_loading.py#L140); [cache tests](../../../backend/tests/services/test_reconciliation_candidate_cache.py#L37) | Tests cover dropping legacy `candidates` on save, removing empty proposals, cache replacement, missing or unreadable cache files, and cache deletion. | Verified in tests |
| E8 | Phase 2 manual-check record conflicts | [PR #869](https://github.com/humlab-sead/sead_shape_shifter/pull/869); [phase 2 task plan](../../proposals/done/RECONCILIATION_CANDIDATE_CACHE/RECONCILIATION_CANDIDATE_CACHE_PHASE_2_TASK_PLAN.md#L226) | PR #869 says the running-app check was not run. The task-plan table also says “Not run” at line 226, but later records V-8 as passed and marks it done at lines 292–307. The phase-2 acceptance checkboxes for AC-2 through AC-4 remain unchecked at lines 31–33. | Unresolved |

## Timeline or causal chain

- 2026-12-03: PR #868 merged phase 1, moving candidate results to cache files.
- 2026-12-03: PR #869 merged phase 2, removing empty `proposed` entries and adding frontend comparison handling.
- 2026-12-23: Issue #867 is still open. The current branch contains both implementation phases.

## Root-cause assessment

**Confirmed mechanism:** The issue's storage and save-conflict changes were implemented in two merged pull requests. The current code and tests support the required catalog, cache, preview, decision-save, and frontend behaviors. The remaining uncertainty is validation evidence, not an identified code gap.

| Hypothesis | Supporting evidence | Contrary evidence / checks | Status |
| --- | --- | --- | --- |
| Candidate results are still stored in the catalog | None found in the current persistence path. | Current service reads/writes `CandidateCache`; catalog serialization removes the candidate field from legacy entries and removes empty proposals. | Ruled out |
| Empty `proposed` rows still cause false save conflicts | None found in the current comparison path. | The store treats such a row as missing, and a frontend test covers both comparison directions. | Ruled out |
| The whole requested behavior has been manually verified after phase 2 | The task plan's later validation section says V-8 passed. | PR #869 and the task-plan V-8 table say the manual check was not run. No current live application check was run during this investigation. | Unverified |

## Impact and extent

**Confirmed affected cases:** The current implementation stores candidate search results outside `shapeshifter.reconciliation.yml`, keeps decisions and notes in the catalog, and preserves the preview's candidate data. The focused tests exercised the relevant current code paths.

**Potential wider impact:** Existing catalogs containing candidate lists are not migrated. The merged PR describes those fields as loadable and dropped on the next save; users may need to run candidate search again to rebuild the cache. The issue explicitly excludes simultaneous multi-user edits.

## Remediation options

| Option | Benefits | Risks / compatibility | Prerequisites / validation |
| --- | --- | --- | --- |
| Accept the implementation as fixed and close #867 | Aligns the issue tracker with the merged implementation. | Could overstate validation if phase-2 manual behavior was never checked. | Reconcile the V-8 record or run that check before closure. |
| Keep #867 open until phase-2 V-8 is confirmed | Makes the validation gap visible. | Leaves an apparently implemented issue open longer. | Run the documented workflow in a safe project and update the task plan with a single consistent result. |

**Recommended next step:** Confirm whether phase-2 V-8 was performed. If it was, correct the conflicting task-plan entries; otherwise run it, then close #867 if it passes.

**Prevention / regression detection:** Keep the focused tests for catalog pruning, cache persistence, candidate review, decision confidence, and the frontend no-entry comparison. Record manual checks in one authoritative validation result rather than contradictory table and summary entries.

## Unresolved questions and blockers

- Was the phase-2 V-8 running-application check actually completed? The checked-in task plan and PR description disagree.
- No matching live reconciliation service and project dataset were used during this investigation, so V-8 was not independently repeated.

## Verification record

- `gh issue view 867 --json number,title,state,body,comments,labels,closedAt,url`: issue reported open.
- `gh pr view 868 --json number,title,state,mergedAt,body,files,commits,url`: phase 1 reported merged; PR body records its validation.
- `gh pr view 869 --json number,title,state,mergedAt,body,files,commits,url`: phase 2 reported merged; PR body says its manual application check was not run.
- `rtk uv run pytest backend/tests/services/test_reconciliation_candidate_cache.py backend/tests/services/test_reconciliation_catalog_loading.py backend/tests/services/test_reconciliation_service.py backend/tests/api/v1/test_reconciliation_decisions.py backend/tests/api/v1/test_reconciliation_decisions_batch.py -q`: passed (exit code 0).
- `cd frontend && rtk vitest src/utils/__tests__/reconciliationDecision.test.ts src/stores/__tests__/reconciliation.test.ts`: passed (29 tests).
- Not run: the live application V-8 workflow and database-backed integration test.

## References

- [Issue #867](https://github.com/humlab-sead/sead_shape_shifter/issues/867)
- [PR #868](https://github.com/humlab-sead/sead_shape_shifter/pull/868)
- [PR #869](https://github.com/humlab-sead/sead_shape_shifter/pull/869)
- [Candidate cache proposal](../../proposals/done/RECONCILIATION_CANDIDATE_CACHE/RECONCILIATION_CANDIDATE_CACHE.md)
- [Phase 2 task plan](../../proposals/done/RECONCILIATION_CANDIDATE_CACHE/RECONCILIATION_CANDIDATE_CACHE_PHASE_2_TASK_PLAN.md)
