# Review Of The Cutover And Deployment Proposals

## Status

- Review dated 2026-12-04, at Shape Shifter commit `e345096a` on `dev`. It is advice, not approval.
- Reviewed: [README](README.md), [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), trust contract (since removed) and [scope cutover](PROJECT_PROVIDER_SCOPE_CUTOVER.md).
- The documents were restructured after this review: [cutover plan](SEAD_IDENTITY_CUTOVER.md) replaces the trust contract. Findings describe the earlier versions.
- Focus: errors, inconsistencies, stale assumptions, overlap, order of execution, and keeping the solution simple.

## Overall Assessment

The backfill proposal is the strongest document, and the current-state claims that were rechecked hold. The scope cutover and trust contract documents are stale in places. No document covers the whole order, and two problems (C1, C2) would break adoption after the backfill.

## Findings

### Critical

#### C1. Nothing marks a new identity `materialized`

- **Issue:** No code in the Authority Service `src/` was found to set this state; only tests do. SIMS rejects binding by approved ID unless the identity is `materialized` ([service.py](https://github.com/humlab-sead/sead_authority_service/blob/dev/src/identity/service.py#L592)). A site allocated and deployed after cutover therefore cannot later be linked by its ID. It would also fail the backfill coverage check, which reports identities that are not `materialized`.
- **UUIDs have the same gap:** Shape Shifter generates `submission_uuid` itself ([submission_tables.py](../../../ingesters/sead_change_request/submission_tables.py#L57)) instead of using the SIMS UUID. No code was found that writes SIMS UUIDs for other entities. A backfill rerun skips rows that already have an identity, so these mismatches would persist.
- **Recommendation:** Decide who marks identities `materialized` after deployment, and how SIMS UUIDs reach new SEAD rows. The simplest option may be a post-deployment reconcile step, safe to rerun, that reuses the backfill procedure. Add an acceptance criterion for a second delivery that links a row created by the first.
- **Confidence:** High for materialization and `submission_uuid`; Medium for other entities.

#### C2. "No writer change request after backfill" contradicts the design

- **Issue:** `P-AC-4` of the trust contract (also its cutover section and README gate 4) forbids any tracked-entity writer change request after backfill. The UUID write-back is one. So is every package Shape Shifter generates. The backfill proposal also expects later payloads, followed by reruns.
- **Recommendation:** State the actual rule: after backfill, no change request may insert a tracked row with an ID that SIMS did not issue. List the write-back as allowed.
- **Confidence:** High.

#### C3. The scope cutover ignores the backfill

- **Issue:** It requires a live delivery per project (`P-AC-5`), which allocates SIMS IDs. It never mentions backfill, allocator initialization or stopping SEAD from issuing IDs. Allocation fails without allocators. With partly initialized allocators, IDs can collide.
- **Recommendation:** Make backfill and the writer transition prerequisites for the first live delivery that is deployed to SEAD. Inventory, assignment and key review can start now.
- **Confidence:** High.

### High

#### H1. The scope cutover's current state and fixed decisions are out of date

The document's current state was verified on 2026-10-18.

| The document says | What the checkout shows |
|---|---|
| The registry has one provider, `mal`, with the `arbodat-pilot` and `strucke-pilot` schemas | There are separate `arbodat-pilot`, `mal` and `strucke` providers; the container registry also has `afl` and `bugscep` |
| BugsCEP is absent and stays out (Non-Goals, `P-AC-3`) | [BugsCEP.yml](../../../deployment/container/resources/data-providers/BugsCEP.yml) registers it |
| No project has a pair | Several local projects under `data/projects` have one; `bugs` and `strucke_v5` are gone |
| Key review is the only control on key meaning | Since 2026-11-05 (commit `e1a71851`) SIMS also registers and enforces each scope's key contract |
| Phase 4 is remaining work | Phase 4 is complete |

- **Impact:** `P-AC-7` and the Final Recommendation still send work to Phase 4. Contract registration also needs a configured token, and it adds another step that is hard to undo.
- **Recommendation:** Rewrite Current Behavior against the deployed instance, remove the Phase 4 text and decide the status of BugsCEP. `data/` is local, git-ignored data and may not match deployment.
- **Confidence:** High for the repository facts.

#### H2. Provider rows are a missing prerequisite

- **Issue:** Each project needs an existing `tbl_data_providers` row with a matching code. The SEAD snapshot used for the backfill proposal has none. The [submission migration](https://github.com/humlab-sead/sead_change_control/blob/main/sead_model/deploy/20260830_DML_SUBMISSION_MODEL_MIGRATE.sql) defines the provider copy in a wrapper function that was not seen to be invoked, and the copy does not fill `data_provider_code`. The local `arbodat` and `strucke` projects both enter provider ID 1, which the [validation handoff](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md) maps to BugsCEP.
- **Recommendation:** Add "submission schema deployed, provider rows and codes populated" as an explicit step before backfill. `data_provider` is in the backfill entity set.
- **Confidence:** High that the step is missing; Medium on the state of target databases.

#### H3. The sequence status is wrong, and `P-AC-8` is broader than what was tested

- **Issue:** The Risks section of the trust contract says both artifact strategies fail the sequence check. The [validation handoff](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md) records both passing on 2026-10-12. That test covered only `submission` and `dataset`, the only entities with `synchronize_sequence_after_insert`. Explicit `site`, `sample` or `sample_group` IDs would not advance their sequences in the same way.
- **Recommendation:** Remove the stale risk. Then choose one protection: synchronize every table that receives SIMS-allocated IDs, or rely on stopping SEAD sequence use and drop `P-AC-8` for the other tables.
- **Confidence:** High.

### Medium

#### M1. The documents overlap, and the indexes are incomplete

- **Issue:**
  - The [README](README.md) omits the scope cutover and repeats gates from the other two documents.
  - The [proposals index](../README.md) omits the trust contract.
  - The trust contract has little decision content left. It still refers to an active "development CR", and its `P-AC-6` describes how documents are organized.
  - The backfill proposal says it replaces [Adopt Existing `site` Rows into SIMS](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_EXISTING_SITE_ADOPTION.md), which is still marked as proposed.
- **Recommendation:** Keep the backfill proposal. Merge the trust contract and README gates into one short cutover document with the order below. Shrink the scope cutover to a per-project checklist. Mark the site adoption proposal as superseded.
- **Confidence:** High.

#### M2. The scope migration branch is probably unnecessary

- **Issue:** "Migrate" has no defined mechanism, and SIMS has no merge or rename. As of 2026-12-04, the main Authority Service is not in production and its authority schema is reported empty.
- **Recommendation:** Check `GET /identity/scopes` and the `sead_identity` tables. If there is nothing to keep, record "abandon" once and remove the migration path and most of `P-AC-1` and `P-AC-2`.
- **Confidence:** Medium; no instance was queried.

#### M3. The UUID rules could be simpler

- **Issue:** Finding "supplied" UUIDs needs two independent builds of SEAD and an input list.
- **Recommendation:** Consider copying all UUIDs from one reference database built from change control, then writing them back. Supplied values are kept without a list or a conflict rule. The cost is that the random defaults in that database become permanent. The write-back is no larger. The proposal rejects this option without weighing what it removes.
- **Confidence:** Medium.

#### M4. Package supersession has no mechanism or testable outcome

- **Issue:** `P-AC-5` of the trust contract only says that deployment validation "includes" it.
- **Recommendation:** A manual rule is enough for now: withdraw the earlier change request before the regenerated one is added to the plan, and record who checks.
- **Confidence:** High.

### Low

- The backfill open question on change detection can be narrowed. With no content hash, the first `detect-change` call returns `insert` and stores the hash. The Shape Shifter ingester does not appear to call it.
- The scope cutover uses `V-1` without defining it.

## Recommended Order

1. Resolve C1 and C2. Confirm that `sead_identity` and the SEAD tables share a database, and choose the SIMS instance that mints UUIDs.
2. Release the SEAD prerequisites: the submission schema, provider rows and codes, and the site realignment ([#460](https://github.com/humlab-sead/sead_change_control/issues/460) was open, with no pull request).
3. Stop other SEAD writers from issuing IDs for tracked entities. This comes before the backfill so that no new ID can appear between the backfill and the freeze.
4. Ship the SIMS changes: ID `0`, the materialization path and the identity policy cleanup.
5. Run the backfill and allocator setup, deploy the UUID write-back, then run the coverage check.
6. Enable projects one at a time, including a second delivery that links to rows from the first.
7. [Allow new classifier rows](../ALLOW_NEW_CLASSIFIER_ROWS.md).

## Planning Readiness

| Document | Readiness | Reason |
|---|---|---|
| Backfill | Decision required | C1, the sample UUID column, the database layout and the minting instance |
| Trust contract | Revision required | C2 and H3; preferably merge it (M1) |
| Scope cutover | Revision required | C3, H1 and H2 |

## Limits Of This Review

- No tests were run, and no database or Authority Service was queried.
- 75 tracked or reconciled entities were confirmed to map to tables. The snapshot's row, UUID and sequence counts were not rechecked.
