# Review Of The Cutover And Deployment Proposals

## Status

- Review dated 2026-12-09, at Shape Shifter commit `d854e8d7` on `dev`. It is advice, not approval.
- Replaces the review of 2026-12-04. That review's critical findings (`materialized`, the "no writer change request" rule, the missing backfill step in the scope cutover) are resolved in the current documents.
- Reviewed: [cutover plan](../SEAD_IDENTITY_CUTOVER.md), [backfill](../BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), [identity lifecycle](../IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) and [provider-schema scopes](../PROJECT_PROVIDER_SCOPE_CUTOVER.md).
- Taken into account:
  - the completed `REALIGN_BUGS_SITE_IDS` change request in `sead_change_control` (validated on a staging build, port 9033)
  - the completed `SIMS_SHARED_IDENTITY_DATABASE` proposal in `sead_authority_service` (done, release `v2.0.2`)
  - the pending `SIMS_EXISTING_SITE_ADOPTION.md` proposal in `sead_authority_service`
- No database or running service was queried and no tests were run.

## Overall Assessment

**Strengths**

- The design now follows the rule that SEAD constraints and guards protect consistency, and SIMS does not track deployment.
- The realignment results support the backfill's choice to take UUIDs from a dump of S. Two full builds from the same plan gave identical IDs and ledger fingerprints, but different `site_uuid`, `site_other_records_uuid` and `sample_group_uuid` values.

**Principal concerns**

- Two completed changes are only partly reflected in the documents. The shared identity database invalidates an assumption in the backfill. The realignment makes several current-state claims stale.
- The cutover plan does not say what one shared identity database means for staging and production.
- Several risks before gates 3 and 5 are still unchecked.

**Confidence limits**

- Production's state, whether the realignment is in a tagged release, and what the running Authority Service allows today were not verified.

## Findings

### High

#### H1. The backfill still assumes one database

- **Location:** [Backfill](../BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), "All-or-nothing execution" and the Planning Handoff.
- **Issue:**
  - The backfill says "One transaction is possible because `sead_identity` and the SEAD tables are in the same database", and lists "share a database" as a confirmed decision.
  - The done shared identity database proposal says the opposite. The backfill reads SEAD on one connection and holds the table locks, then writes identities in a second transaction on the identity database. The coverage check needs both connections.
  - The last edit of the backfill (2026-12-08) only fixed a link.
- **Impact:** The atomicity claim, `P-AC-4` and the lock wording are described wrongly.
- **Recommendation:** Rewrite those three places. Atomicity applies only to the identity writes. The SEAD side is a read under locks held until the identity transaction commits. Remove "share a database" from the confirmed decisions.
- **Confidence:** High.

#### H2. A first cutover on staging only cannot work with one real identity database

- **Location:** [Cutover plan](../SEAD_IDENTITY_CUTOVER.md): the open question on S and staging, gate 5, "Testing And Validation" and gate 7.
- **Issue:**
  - Staging and production share one identity store. The backfill writes the IDs and UUIDs of S into it permanently, so production must match S as well and must be replaced or migrated to S.
  - Production has not been realigned. The realignment record says production is identical to staging, which is a statement, not a query result. Renumbering was tested only in a scratch container. The Phase 5 staging build started from empty, where the correcting change moves no IDs.
  - The shared identity database proposal requires experiments to use a copy of the identity database. The cutover rehearsal only mentions "a disposable copy of the target database".
  - The gate 7 test change request allocates real IDs. Nothing says whether it is released, or whether staging is replaced afterwards.
- **Impact:** A staging-only first step would leave production inconsistent with SIMS.
- **Recommendation:**
  - State that the cutover covers staging and production together.
  - Add the production path to gate 5.
  - Require the rehearsal of gates 2 to 7 to use a copy of the identity database.
  - State what happens to the gate 7 test change request.
- **Confidence:** High on the logic. Medium on production's state, which is unchecked.

#### H3. The realignment is done, but the documents still describe it as pending

- **Location:** Cutover plan "Current Behavior" and gate 2. Backfill "Pending site ID correction", the realignment precondition, and the risk "The backfill waits for the site realignment".
- **Issue:**
  - The realignment is merged to `dev`. It has a validated staging build from empty (`sead_staging_phase5`, port 9033) with `sqitch verify` passed. The documents still say "not delivered" and "the snapshot is not realigned", which were true on 2026-12-04.
  - Production is not realigned.
  - The backfill precondition names `site_id_map.tsv` in the `docs/proposals/` folder of `sead_change_control`. A document path can move when the proposal is archived.
  - The correcting change resynchronizes all `public` sequences. Phase 5 showed that `sync_sequences` sets empty tables to next ID 2, which broke a later fixed-ID change.
- **Recommendation:**
  - Update the current state and name which databases are realigned.
  - Replace the crosswalk-file precondition with a stated invariant, for example "no `tbl_sites` row has an ID in the vacated set 4235–5531". Embed the vacated list or point to a stable path.
  - In `P-AC-10`, say what "above the highest ID" means for an empty table.
  - Run the sequence reset on the final S database, not inside the plan.
- **Confidence:** High on the repository facts. Medium on whether the realignment is in a tagged release (the latest tag found is `v1.23.0`).

### Medium

#### M1. The provider facts are partly stale

- **Location:** Cutover plan "Current Behavior".
- **Issue:** The migration wrapper was renamed `fn_migrate_submission_datasets` and is now called by a `DO` block at the end of the file (commit `58fb6c4`, 2026-12-07). The provider copy still does not set `data_provider_code`, which is a nullable unique column. The 2026-11-19 snapshot predates this change.
- **Recommendation:** Narrow the claim: providers are created by the migration, their codes are not. The open question becomes "which change request sets the codes".
- **Confidence:** High.

#### M2. `SIMS_EXISTING_SITE_ADOPTION.md` is superseded but still marked proposed

- **Location:** `sead_authority_service/docs/proposals/SIMS_EXISTING_SITE_ADOPTION.md`.
- **Issue:**
  - It covers `site` only. It requires a `materialized` state, runs as a SEAD change request when the databases share one database, and requires that every identity has a SEAD row. These contradict the backfill and the shared identity database proposal.
  - The shared identity database proposal still lists it as an open question.
  - It is the only document that says who owns the backfill procedure (the Authority Service, for identity rules and the report). The backfill says it runs "outside the SIMS service" but names no repository or owner.
- **Recommendation:** Mark it superseded or move it. Keep its ownership question in the cutover plan.
- **Confidence:** High.

#### M3. The starting point mechanism is unverified and decides the design of S

- **Location:** Cutover plan open question on a starting point taken partway through the plan.
- **Issue:**
  - `bin/deploy-staging` supports `--source-type dump`, `--deploy-from-tag` and `--deploy-starting-point`, so the mechanism may exist. It was not checked whether Sqitch's record of deployed changes travels in the dump.
  - The plan resolves this before gate 5. The answer decides whether the dump approach works at all.
- **Recommendation:** Resolve it before gate 3, starting with a read-only look at `--deploy-starting-point`.
- **Confidence:** Medium.

#### M4. Dropping defaults may break writers that are not inventoried

- **Location:** Cutover plan open question on writers and consumers. Lifecycle open question on hand-written change requests.
- **Issue:**
  - The Clearinghouse commit scripts (`subsystem/deploy/clearinghouse-data/*/copy_in.sql`) write tracked tables. They were not inspected.
  - A hand-written change request has no way to get IDs from SIMS.
  - The next full Bugs import is already blocked (`sead_bugs_import#67`).
- **Impact:** These questions can invalidate the decision to drop defaults, so they are more than gate 3 details.
- **Recommendation:** Do a short inventory of writers before approval, and settle how a hand-written change request gets IDs at the same time.
- **Confidence:** Medium.

### Low

- **Running instance state.** The real identity database is already used by the running service. An earlier session note says the host `identity_policy.yml` differs from the repository and has `feature_type` allocation on. This is unverified. The backfill rolls back on reservation overlaps, so anything already issued would abort it. Record the identity database contents and the enabled operations before gate 6.
- **A rejected alternative is weaker now.** "One final change request that sets all UUIDs" was rejected because it only works if every build assigns the same IDs. Phase 5 showed identical IDs across two full builds. This does not argue against the dump approach, but it is the fallback if M3 fails.
- **Gate 3 code state.** The Authority Service still requires `materialized` (`src/identity/service.py:592`) and `approved_aggregate_id` is still `gt=0` (`src/identity/models.py:169`, and `backend/app/models/sims.py:85` in Shape Shifter). This is consistent with gate 3 being future work.

## Planning Readiness

| Document | Verdict | Reason |
|---|---|---|
| Cutover plan | Decision required | H2 (scope across staging and production), H3 and M3 |
| Backfill | Revision required | H1 and H3 are stale facts that change what the document says |
| Identity lifecycle | Ready with minor revisions | H1 and H3 do not affect its design. Resolve the hand-written change request question (M4) before the task plan |
| Provider-schema scopes | Ready with minor revisions | Update the provider facts (M1). Whether BugsCEP is included is still open |

## Limits Of This Review

- No database or Authority Service was queried and no tests were run.
- Production's state and the contents of the identity database were not checked.
- The Clearinghouse scripts and the sequence behavior of the dump-based starting point were not inspected.
