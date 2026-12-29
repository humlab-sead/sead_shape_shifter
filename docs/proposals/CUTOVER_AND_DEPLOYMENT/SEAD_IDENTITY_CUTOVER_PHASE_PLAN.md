# Phase Plan: Cut Over SEAD To SIMS-Issued Identities

## Summary

This plan orders the delivery of the [cutover proposal](SEAD_IDENTITY_CUTOVER.md) and the four design proposals it sequences: the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), the [identity snapshot change request](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md), the [identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) and the [project checklist](PROJECT_PROVIDER_SCOPE_CUTOVER.md). Phase N is gate N of the cutover proposal. The proposal records the decisions about the order, the freeze and regenerated change requests; this plan holds what each gate delivers and when it passes. Phase 8 also includes the staging verification (`V-5`) for the deployed [atomic Change Request identity-confirmation feature](../done/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION.md).

Acceptance criteria name their source proposal with a prefix: `CUT` for the cutover proposal, `BF` for the backfill, `IS` for the identity snapshot, `LC` for the identity lifecycle, `PS` for the project checklist and `ACR` for the atomic Change Request identity-confirmation proposal. For example, `BF P-AC-1` is `P-AC-1` of the backfill proposal.

The cutover proposal and the four design proposals are approved. Phases that depend on their open questions are marked as requiring a decision.

## Problem

The work spans Shape Shifter, the Authority Service, SEAD change control and operations on staging and the identity database. Each proposal has its own acceptance criteria, but they only hold if the work happens in one order: SEAD and the software are ready before the freeze, staging is in state S before the backfill, and allocation is enabled only after a clean backfill. Done out of order, SIMS allocates IDs that SEAD already uses, or registers identities that SEAD no longer matches.

## Scope

This plan covers the eight gates, from recorded decisions to enabling projects one at a time.

It does not cover:

- work after the last project is enabled, including [Allow new classifier rows](../future/ALLOW_NEW_CLASSIFIER_ROWS.md), which follows gate 7 as its own work
- automatic reruns and resubmission (see the lifecycle proposal's Non-Goals)
- production, including how and when it is updated (cutover proposal, "Staging and production")
- owners, dates and release scheduling, which phase 1 records but this plan does not set
- compatibility views for the old dataset submission tables, and removal of those tables ([sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500))

## Current Position

Checked on 2026-12-17 unless stated otherwise:

- Fixed IDs for tracked tables, the Bugs site realignment and the submission schema are released in `sead_change_control` v1.24.0.
- Gate 1 passed on 2026-12-19 (Roger Mähler).
- Gate 2 passed on 2026-12-19 (Roger Mähler). Its release is `sead_change_control` v1.26.1: the database changes of v1.26.0, a repaired dump route in `bin/deploy-staging`, and seven empty pending changes commented out of the Sqitch plans, among them the four `isotope` placeholders.
- `sead_staging` was rebuilt on 2026-12-19 with the changes of v1.26.0 (read the same day). It has 165 changes, a UUID column on each of the 71 tracked tables, no site in `4235–5531`, no default or sequence on any tracked ID column, and every dataset has a submission. The UUID columns still had defaults then.
- `sead_change_control` v1.26.0, with the Sqitch tag `@2026.12`, was released on 2026-12-19. A build from empty has a `NOT NULL` UUID column for each of the 71 tracked entity types, no shared UUID, and the `tbl_tracked_entity_types` and `tbl_submission_tracked_entities` tables; [#511](https://github.com/humlab-sead/sead_change_control/issues/511) is closed. It also restores the ID sequences of the four child tables in phase 2. The Sqitch verify scripts were not run.
- AFL uses provider code `afl_sth`, row 11, in both the Shape Shifter registry and the migration (decided 2026-12-17). v1.25.0 releases it, with row 17 for `strucke` and row 18 for `skea`. [#484](https://github.com/humlab-sead/sead_change_control/issues/484) and [#485](https://github.com/humlab-sead/sead_change_control/issues/485) were closed on 2026-12-18.
- In v1.24.0 the submission migration migrates no historical submissions ([sead_change_control#502](https://github.com/humlab-sead/sead_change_control/issues/502)). The fix, [sead_change_control#503](https://github.com/humlab-sead/sead_change_control/pull/503), is released in v1.25.0.
- Authority Service v2.2.0, released on 2026-12-20, accepts `approved_aggregate_id` `0` and binds an approved ID to an identity in any state but `invalidated`. `authority-service.sead.se` has run v2.3.0 since 2026-12-21, which adds only a changed policy file and a new version number in the entity set.
- Shape Shifter no longer advances the `dataset` and `submission` sequences in generated change requests. The change is released in v2.13.0 (checked 2026-12-18). Its two disposable-database tests had not run.
- [Shape Shifter v2.14.0](https://github.com/humlab-sead/sead_shape_shifter/releases/tag/v2.14.0), released on 2026-12-20, writes the SIMS `tracked_identity_uuid` into new tracked rows, records each in `tbl_submission_tracked_entities`, fails a deployment when a row it updates or refers to is missing, and accepts ID `0`. Its change requests need `sead_change_control` v1.26.0 in the target database. `shape-shifter.sead.se` runs it, with the released target models (deployed and checked 2026-12-20).
- The backfill, the coverage check and the identity policy check are released in `sead_authority_service` v2.2.0 (`D11`, 2026-12-20). On a local copy of `sead_staging` prepared as the starting point, the backfill registered 269,524 rows and the coverage check reported nothing.
- Gate 3 passed on 2026-12-21 after both the [Authority Service task plan](SEAD_IDENTITY_CUTOVER_PHASE_3_AUTHORITY_SERVICE_TASK_PLAN.md) and [Shape Shifter task plan](SEAD_IDENTITY_CUTOVER_PHASE_3_TASK_PLAN.md) recorded their areas complete and their release and validation evidence.
- Gate 4 passed on 2026-12-21 (Roger Mähler). The freeze started at 16:20:41 +01:00; see the [freeze start record](freeze/FREEZE_START_STATE.md).
- Decided 2026-12-25 and 2026-12-26 (Roger Mähler): the cutover does not touch production, because SIMS reads only staging.
- Decided 2026-12-26 (Roger Mähler): the change request `CR_s` defines state S, instead of a dump. Phase 5 is planned again.
- Staging and a separately built database have the same content under the same ID in all 269,524 tracked rows (read 2026-12-26).
- Gate 5 passed on 2026-12-27 (Roger Mähler). `CR_s` is released in `sead_change_control` v1.27.0, with the tag `@2027.01`, and deployed to staging, which is in state S. The [record](starting_point/STARTING_POINT.md) has the checks.
- Gate 6 passed on 2026-12-27 (Roger Mähler). The backfill registered the 269,524 rows of S and 71 allocators in the identity database with Authority Service v2.4.0, and the coverage check reported nothing. The [task plan](SEAD_IDENTITY_CUTOVER_PHASE_6_TASK_PLAN.md) has the checks. The end of the freeze was announced the same day.
- Gate 7 passed on 2026-12-29 (Roger Mähler). `authority-service.sead.se` runs v2.5.0 and `shape-shifter.sead.se` runs v2.19.0. The service allows `bind_existing` and `allocate_new` for every tracked type, except `sample_group`, `sample`, `dataset` and `submission`, which allow only `allocate_new`. The test change request, `general:20261219_DML_ADD_DATING_SAMPLE_TYPE`, added sample type 23 on staging with an ID and UUID from SIMS, and the coverage check reported nothing. The [task plan](SEAD_IDENTITY_CUTOVER_PHASE_7_TASK_PLAN.md) has the checks.
- Stated by the user, not independently verified: the atomic Change Request identity-confirmation feature is deployed and its SIMS policy is applied. Its staging Validate→Dispatch verification (`V-5`) remains to be recorded in phase 8.
- Stated by the user, not rechecked here: one Authority Service instance runs, and it already uses the shared identity database. The identity schema was installed from a `dev` checkout; `schema/sql/identity/` in v2.2.0 does not differ from that commit (checked 2026-12-20). The host `identity_policy.yml` had no local changes against v2.1.0 and was replaced by the v2.2.0 file on 2026-12-20 and by the v2.3.0 file on 2026-12-21. Both operations are therefore on for the five taxonomy types before gate 7, which Roger Mähler decided to keep.

## Phase Plan

### Phase 1: Decisions

**Goal**

Record the decisions that later phases need, with an owner for each gate.

**Focus**

- approval of the cutover, lifecycle and project checklist proposals
- the owner of each gate
- which database is built as S
- which provider row and code each project uses
- how a hand-written SEAD change request gets IDs and UUIDs from SIMS, whether SIMS adopts a UUID supplied by a source, and how the change request builder learns about new UUID columns
- which repository holds the backfill procedure and coverage check
- which writers outside change control, and which consumers, rely on the dropped defaults or are affected by new UUID columns
- how the freeze is enforced, and what its start state records
- whether a starting point taken partway through the plan works with the deploy scripts and the Sqitch registry
- which entity types and operations the identity policy enables

**Depends On**

- nothing

**Outputs**

- a recorded answer, owner and date for each item, available to phases 2 to 8

**Acceptance Criteria**

- `PH1-AC-1` (from `CUT P-AC-1`) Every gate has a named owner, recorded with the date.
- `PH1-AC-2` (from `CUT P-AC-1`) Each Focus item has a recorded answer, or a recorded phase by which it will be answered that is no later than the phase that needs it.

**Validation Milestones**

- `VM-1` Review of the decision record against the Focus list. Covers `PH1-AC-1`, `PH1-AC-2`.

**Task-Plan Handoff**

- No code. The task plan, if one is made, is the list of decisions with who decides each.
- The project questions in the project checklist (later projects, pair approval) may wait until phase 8.

**Readiness**

Done. Gate 1 passed on 2026-12-19.

### Phase 2: SEAD Prerequisites

**Goal**

Make the database that becomes S contain everything the backfill and lifecycle need from SEAD.

**Focus**

- a UUID column, `NOT NULL` and unique across the entity set, on each of the 54 tracked tables without one; new columns named `<name>_uuid`
- give `tbl_analysis_entity_ages`, `tbl_sample_group_descriptions`, `tbl_site_other_records` and `tbl_rdb_codes` ID defaults again: their entities are children (decided 2026-12-18), so SEAD assigns their IDs
- provider rows whose codes match the provider registry
- the historical submissions migrated (fixed in v1.25.0, #502)
- the `tbl_submission_tracked_entities` and `tbl_tracked_entity_types` tables ([sead_change_control#511](https://github.com/humlab-sead/sead_change_control/issues/511))
- remove the four `isotope` placeholder changes (three Glykou, one Strucke) from the Sqitch plan
- check that a starting point taken partway through the plan works with `bin/deploy-staging` and the Sqitch registry (`D14`)
- if S is not a build from empty at v1.24.0 or later, deploy the realignment change request and drop the tracked ID defaults on it

**Depends On**

- phase 1: which database is built as S, the provider codes

**Outputs**

- a change control release from which the S database can be built

**Acceptance Criteria**

- `PH2-AC-1` (from `BF P-AC-8`) In a build of that release, every table in the entity set has a UUID column with no missing or duplicate value across the set.
- `PH2-AC-2` (from `BF P-AC-8`) The same build has no site in `4235–5531` and no default or sequence on any tracked ID column.
- `PH2-AC-3` (from `PS P-AC-2`) Each project that phase 1 lists has a provider row whose code matches its registry entry, and #484 and #485 are closed.
- `PH2-AC-4` (from `CUT P-AC-1`) The `isotope` placeholder changes are not in the Sqitch plan.
- `PH2-AC-5` (from `CUT P-AC-1`) In a build of that release, the six historical submissions exist and every dataset has a submission.
- `PH2-AC-6` (from `LC P-AC-7`) In a build of that release, `tbl_submission_tracked_entities` exists with a foreign key to `tbl_submissions` and a unique `entity_uuid`.
- `PH2-AC-7` (from `LC P-AC-9`) In the same build, `tbl_tracked_entity_types` has one row for each entity in the entity set, naming a table and UUID column that exist.
- `PH2-AC-8` (from `CUT P-AC-1`) A dump taken partway through the plan restores with `bin/deploy-staging --source-type dump` into the named database without changing the database it was taken from, and a later deploy applies only the changes that the dump does not already record.

**Validation Milestones**

- `VM-2` A build from empty, rehearsed on a disposable database, checked for UUID columns and values, site IDs, tracked ID defaults, provider codes and historical submissions. Covers `PH2-AC-1`, `PH2-AC-2`, `PH2-AC-3`, `PH2-AC-5`, `PH2-AC-6`, `PH2-AC-7`.
- `VM-3` Review of the Sqitch plan. Covers `PH2-AC-4`.
- `VM-18` On a disposable database server: dump a rehearsal build partway through the plan, restore it under another name and deploy one later change. Covers `PH2-AC-8`.

**Task-Plan Handoff**

- Work is in `sead_change_control`. Old changes may be patched in place, because databases are built from scratch.
- Values from random defaults are allowed while S is being built; phase 5 drops the defaults.
- The starting point check ran on a disposable server on 2026-12-19 and passed (`D14`), after three faults in the dump route of `bin/deploy-staging` were fixed.
- S is a build from empty of the release that this phase produces (`D5`). The provider codes are decided (`D6`).
- Delivered by v1.26.1. See the [phase 2 task plan](SEAD_IDENTITY_CUTOVER_PHASE_2_TASK_PLAN.md) for the commands and results.

**Readiness**

Done. Gate 2 passed on 2026-12-19.

### Phase 3: Software

**Goal**

Release every software change that the backfill and the lifecycle need, checked on a disposable database.

**Focus**

- backfill: the entity set generated from the target model and schema reference, the preconditions, the all-or-nothing run, allocator initialization and the read-only coverage check; all in `sead_authority_service`, with the entity set as a committed file that names the target model version
- Authority Service: accept `approved_aggregate_id = 0`; accept an approved ID whose identity is not `invalidated`, without requiring `materialized`; rename the policy entry `taxa_tree_master` to `taxa`
- Shape Shifter: accept ID `0` in the SIMS client model; write the SIMS `tracked_identity_uuid` into new tracked rows, including `submission_uuid`; add guards for an `UPDATE` that matches no row and for references in columns without a foreign key; write a `tbl_submission_tracked_entities` row for each added tracked row; read each UUID column from a `public_uuid` property in the target model (`D10`)
- Authority Service: add an identity policy entry for every entity type in the [SIMS entity set](SIMS_ENTITY_SET.md) that has none, with both operations off until phase 7; new shared types keep manual confirmation (`auto_confirm: false`)
- an identity policy check against the target model, using the generated entity set: every policy name is a model entity, every tracked type has an entry and child types have both operations off; it reads the policy file or `GET /identity/capabilities`
- change any change request that relies on ID or UUID defaults; writers outside change control are not allowed (`D12`)

**Depends On**

- phase 1: the backfill repository
- phase 2 is not required to start; the backfill tests need UUID columns, which a disposable database can add

**Outputs**

- released versions of the backfill procedure, the coverage check, the identity policy check, the Authority Service and Shape Shifter

**Acceptance Criteria**

- `PH3-AC-1` (from `BF P-AC-4`, `BF P-AC-8`, `BF P-AC-10`) On a disposable database, each precondition and conflict case leaves SIMS unchanged and names the entity type and ID.
- `PH3-AC-2` (from `BF P-AC-5`, `BF P-AC-6`, `LC P-AC-4`) A rerun without new rows changes nothing, a rerun with new rows adds only those, and the coverage check reports missing identities and UUID mismatches with entity type and ID, without failing on SIMS-only identities.
- `PH3-AC-3` (from `BF P-AC-7`) An accepted link to a row with ID `0` binds through SIMS and Shape Shifter.
- `PH3-AC-4` (from `LC P-AC-2`) New tracked rows carry the SIMS `tracked_identity_uuid` in every deploy strategy.
- `PH3-AC-5` (from `LC P-AC-3`) A generated change request fails to deploy when a row it updates or refers to is missing, in every deploy strategy.
- `PH3-AC-6` (from `LC P-AC-6`) A generated change request that inserts datasets and submissions deploys on a database built from empty at v1.24.0 or later.
- `PH3-AC-7` (from `LC P-AC-5`) A second delivery links by approved ID to a row created by the first, with no step in between.
- `PH3-AC-8` (from `LC P-AC-7`) A deployed generated change request leaves one `tbl_submission_tracked_entities` row for each tracked row it added, with the same UUID, in every deploy strategy.
- `PH3-AC-9` (from `LC P-AC-8`) The coverage check reports a recorded UUID that is missing from the table its entity type names.
- `PH3-AC-10` (from `LC P-AC-9`) The coverage check reports any difference between `tbl_tracked_entity_types` and the entity set.
- `PH3-AC-11` (from `CUT P-AC-6`) The identity policy check reports a name that is not a target model entity, a tracked type without an entry and a child type with an operation on, and passes on the released repository file.

**Validation Milestones**

- `VM-4` Backfill and coverage check runs on a disposable SEAD database and a disposable identity database. Covers `PH3-AC-1`, `PH3-AC-2`, `PH3-AC-3`, `PH3-AC-9`, `PH3-AC-10`.
- `VM-5` Generated change requests deployed on a disposable database built from empty at v1.24.0 or later, in every deploy strategy, including the two disposable-database tests from the sequence-step removal. Covers `PH3-AC-4`, `PH3-AC-5`, `PH3-AC-6`, `PH3-AC-8`.
- `VM-6` Two deliveries against a disposable SIMS and SEAD database. Covers `PH3-AC-7`.
- `VM-15` The identity policy check run on deliberately wrong policy files and on the released repository file. Covers `PH3-AC-11`.

**Task-Plan Handoff**

- Make one task plan per repository. The backfill part comes from the approved proposal and is planned for `sead_authority_service`.
- Preserve: SIMS does not read SEAD at runtime; no cross-schema foreign keys; allocation never issues ID `0`.
- The SIMS rule for approved IDs is also defined in the Authority Service [reconciliation contract](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/RECONCILIATION_IDENTITY_CONTRACT/RECONCILIATION_IDENTITY_CONTRACT.md); keep the two aligned.
- The target model decides entity names. Where a policy or project name differs, change the policy or the project, not the model.
- Preliminary findings, checked 2026-12-19 against the repository policy file, the target model and the two deployed project files. The running service was not checked.
  - `taxa_tree_master` is the only policy name that is not a target model entity. The other 11 are, and the child entries, `abundance` and `sample_dimension`, have both operations off.
  - 62 of the 71 tracked types have no policy entry.
  - The [SIMS entity set](SIMS_ENTITY_SET.md) matches the model.
  - Shape Shifter sends the project's entity name as the SIMS entity type, so a project name that differs from the model is refused. `arbodat-taxa` uses `taxa_tree_master` for `taxa`.
  - `rebecka-arbodat-2` has 25 entity names that are not in the model, and `arbodat-taxa` has `arbodat_taxa_auth` besides `taxa_tree_master`. Which of these reach a change request, or should use a model name, was not checked.
- No open decision blocks a task plan.

**Readiness**

Done. Gate 3 passed on 2026-12-21.

### Phase 4: Freeze

**Goal**

Stop all inserts into tracked tables in staging and production.

**Focus**

- no pending change request inserts tracked rows
- a record of the state at the start of the freeze, for staging and production, with the date: the row count and highest ID of each tracked table and the last change request deployed according to the Sqitch registry, so phase 6 can check that the freeze held

**Depends On**

- phases 2 and 3 passed

**Outputs**

- a frozen staging and production, and the recorded start state

**Acceptance Criteria**

- `PH4-AC-1` (from `CUT P-AC-2`) At the start of the freeze, no change request that inserts tracked rows is pending, and the start state is recorded.

**Validation Milestones**

- `VM-7` Review of pending change requests in staging and production, and the recorded start state. Covers `PH4-AC-1`.

**Task-Plan Handoff**

- The freeze lasts until phase 6 passes. From then on, only change requests that use SIMS-issued IDs and UUIDs may insert tracked rows.
- The freeze is enforced by the hold on data entry, decided in the cutover proposal under "Staging and production" (`D13`).
- The start state is decided in the same place (`D13`).

**Readiness**

Done. Gate 4 passed on 2026-12-21.

### Phase 5: State S

**Goal**

Release the change request `CR_s`, which defines state S, and deploy it to staging.

**Focus**

- write the last IDs that a sequence still assigns, in `tbl_dataset_submissions`, as literal values
- compare the content of staging and a build from empty by ID, and then export the snapshot M of all tracked IDs and UUIDs
- `CR_s`: check that the tracked rows are those in M, set their UUIDs, drop the ID and UUID defaults, and reset the sequences of the other tables
- release `CR_s` and deploy it to staging

**Depends On**

- phase 4 in effect

**Outputs**

- a released `CR_s`, and staging in state S

**Acceptance Criteria**

- `PH5-AC-1` (from `BF P-AC-8`, `IS P-AC-4`) No ID or UUID column of the entity set has a default in S, and the backfill preconditions report nothing.
- `PH5-AC-2` (from `BF P-AC-10`) Every sequence of a table outside the entity set returns a next value above the table's highest ID, or 1 for an empty table.
- `PH5-AC-3` (from `BF P-AC-9`, `IS P-AC-1`) Two builds from empty that include `CR_s`, and staging, hold exactly the IDs and UUIDs in M.
- `PH5-AC-5` (from `CUT P-AC-1`, `IS P-AC-5`) A later change request deploys on a build that includes `CR_s`. One that requires `CR_s` is refused on a database without it.
- `PH5-AC-6` (from `IS P-AC-2`) `CR_s` changes nothing and names the rows when the database and M do not have the same tracked IDs.
- `PH5-AC-7` (from `IS P-AC-7`) Before M is exported, each tracked ID belongs to the same row in staging and in a build from empty.
- `PH5-AC-8` (from `IS P-AC-6`) Removing a dataset and its tracked rows from the old changes and from M changes no other tracked ID or UUID in a build from empty.

`PH5-AC-4` (from `CUT P-AC-5`) was removed on 2026-12-25, and `CUT P-AC-5` on 2026-12-26.

**Validation Milestones**

- `VM-8` Checks on S for defaults and sequences. Covers `PH5-AC-1`, `PH5-AC-2`.
- `VM-9` Compare two builds from empty and staging with M, and a build with a removed dataset with the reduced M. Covers `PH5-AC-3`, `PH5-AC-8`.
- `VM-10` Deploy one later change request on a build that includes `CR_s`, and on one without it. Covers `PH5-AC-5`.
- `VM-20` Compare content by ID, and deploy `CR_s` on databases with an extra and a missing row. Covers `PH5-AC-6`, `PH5-AC-7`.

**Task-Plan Handoff**

- An ID that belongs to different rows in two databases stops the work until its cause is corrected.
- `CR_s` replaces the unpushed change `20261225_DDL_DROP_TRACKED_DEFAULTS`. It is the only change under its tag.
- Immediately before M is exported and before `CR_s` is deployed to staging, run the count/highest-ID comparison described in the [phase 4 task plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md), comparing the current staging query with `freeze/start_staging.csv`.
- Some `facet` changes refuse a database whose name does not start with `sead_staging`.
- A dump of S is optional.

**Readiness**

Done. Gate 5 passed on 2026-12-27. See the [task plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md).

### Phase 6: Backfill

**Goal**

Copy every identity in S into the identity database in one run, and initialize the allocators.

**Focus**

- before the run: record the identity database contents and the enabled identity policy operations; compare the installed identity schema with the release
- before the run: regenerate the entity set from the current target model and schema reference, and compare it with the committed file
- run the backfill on staging, which is in state S, and the real identity database
- end the freeze

**Depends On**

- phase 5 passed
- the backfill procedure and coverage check released in phase 3

**Outputs**

- a backfilled identity database with initialized allocators

**Acceptance Criteria**

- `PH6-AC-1` (from `BF P-AC-1`, `BF P-AC-2`) Every row of every entity in the set has exactly one `materialized` identity with its primary key as `aggregate_id` and its UUID as `tracked_identity_uuid`.
- `PH6-AC-2` (from `BF P-AC-3`) Every entity type in the set has an allocator whose next ID is above its table IDs, sequence value and SIMS IDs.
- `PH6-AC-3` (from `BF P-AC-6`, `IS P-AC-3`) The coverage check is clean, and SIMS has no identity that is not in M.
- `PH6-AC-4` (from `CUT P-AC-2`) No tracked row was inserted in staging between the start of the freeze and the end of the backfill.
- `PH6-AC-5` (from `BF P-AC-1`) Before the run, the committed entity set matches one regenerated from the current target model and schema reference.

**Validation Milestones**

- `VM-11` Coverage check after the run on staging, and comparison of the freeze start state with staging. Covers `PH6-AC-1` to `PH6-AC-4`.
- `VM-17` Comparison of the regenerated entity set with the committed file. Covers `PH6-AC-5`.

**Task-Plan Handoff**

- Phase 5 released `CR_s` in `sead_change_control` v1.27.0, with the tag `@2027.01`, and deployed it to staging on 2026-12-27. M has 269,524 lines, and the SHA-256 of its uncompressed lines is `2a00f38b224d096b6803fc343eb0d2f6591462b27c435cbaeb8f33465f82a782`.
- Rehearse on a build from empty that includes `CR_s` and a copy of the identity database first. A failed run writes nothing.
- Anything SIMS already issued that overlaps a SEAD row aborts the run, so the pre-run record matters.
- After the backfill, compare staging with `freeze/start_staging.csv` using the same count/highest-ID comparison described in the [phase 4 task plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md).
- Fixed by the approved backfill and identity snapshot proposals; no open questions.

**Readiness**

Done. Gate 6 passed on 2026-12-27. See the [task plan](SEAD_IDENTITY_CUTOVER_PHASE_6_TASK_PLAN.md).

### Phase 7: Enable Allocation

**Goal**

Let SIMS allocate tracked IDs for real change requests.

**Focus**

- turn on the operations decided in `D15` in the Authority Service identity policy, including the file on the host: both operations for every tracked type, except `sample_group`, `sample`, `dataset` and `submission`, which allow only `allocate_new`
- run the identity policy check against the running service before the test change request, including the decided operations
- deploy one test change request that uses live SIMS allocation and can be released, since it stays in staging

**Depends On**

- phase 6 passed
- phase 3 software running on the Authority Service and Shape Shifter instances

**Outputs**

- live allocation in SIMS for the entity types that are enabled

**Acceptance Criteria**

- `PH7-AC-1` (from `CUT P-AC-3`) A test change request that used live SIMS allocation is deployed, and the coverage check is clean afterwards.
- `PH7-AC-2` (from `LC P-AC-1`) The test change request inserts no tracked row with an ID or UUID that SIMS did not issue.
- `PH7-AC-3` (from `CUT P-AC-6`) Before the test change request is deployed, the identity policy check against `GET /identity/capabilities` on the running service reports no difference from the target model or `D15`.

**Validation Milestones**

- `VM-12` Deployment of the test change request followed by the coverage check. Covers `PH7-AC-1`, `PH7-AC-2`.
- `VM-16` The identity policy check against the running service. Covers `PH7-AC-3`.

**Task-Plan Handoff**

- `LC P-AC-1` holds for every change request from here on, not only the test.
- The entity types and operations are decided in the cutover proposal's open questions (`D15`).

**Readiness**

Ready for a task plan.

### Phase 8: Projects

**Goal**

Enable projects one at a time with the [project checklist](PROJECT_PROVIDER_SCOPE_CUTOVER.md).

**Focus**

- the one-time check of old `sead-change-request:*` scopes
- the staging verification (`V-5`) for the deployed atomic Change Request identity-confirmation feature and applied SIMS policy
- the checklist for each project, starting with `arbodat-taxa` and then `rebecka-arbodat-2`
- the earlier `isotope` exports, added as new change requests that use SIMS-issued IDs and UUIDs

**Depends On**

- phase 7 passed for checklist steps 6 and 7; steps 1 to 5 may start earlier
- the atomic identity-confirmation feature is deployed and the policy is applied; confirm other-client compatibility before the staging run
- the open questions of the project checklist
- before `arbodat-taxa` delivers, the [taxa changes](PROJECT_PROVIDER_SCOPE_CUTOVER.md#taxa-changes-prerequisite) ([#977](https://github.com/humlab-sead/sead_shape_shifter/issues/977))
- before checklist step 6 for a project on the standard target model, a fix or decision for [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830)
- before checklist step 6 for a delivery that adds child rows, `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA` set on the server, so that `inline_staging` can be selected ([#980](https://github.com/humlab-sead/sead_shape_shifter/issues/980))

**Outputs**

- enabled projects, each with a completed checklist
- a staging record that Validate rejects its proposed set and Dispatch confirms only after the package is ready

**Acceptance Criteria**

- `PH8-AC-1` (from `PS P-AC-1`) Old `sead-change-request:*` scopes and the decision about them are recorded before the first project is enabled.
- `PH8-AC-2` (from `PS P-AC-2`, `PS P-AC-3`) Each enabled project has an approved pair, reviewed keys, one verified provider row and a recorded delivery whose `scope_name` and `run_id` match between response and manifest, deployed and reconciled.
- `PH8-AC-3` (from `PS P-AC-4`, `LC P-AC-5`) After the first project's delivery is deployed, a later delivery, from that project or another, links by approved ID to a row it created.
- `PH8-AC-4` (from `CUT P-AC-4`) No regenerated change request enters the Sqitch plan while an earlier generated change request for the same submission is pending.
- `PH8-AC-5` (from `ACR P-AC-2`, `ACR P-AC-5`) In the approved staging Validate→Dispatch run, the effective policy has `auto_confirm: false` for all five affected types; Validate rejects its proposed set, and Dispatch confirms only after checks pass and package files are written, then publishes the final package without manual confirmation.

**Validation Milestones**

- `VM-13` The completed checklist for each project. Covers `PH8-AC-1`, `PH8-AC-2`, `PH8-AC-3`.
- `VM-14` Review of the Sqitch plan for each regenerated change request. Covers `PH8-AC-4`.
- `VM-19` Verify the deployed Shape Shifter version precedes the policy application, confirm other SIMS clients are compatible, inspect the effective policy, and run approved staging Validate and Dispatch actions. Validate rejects the proposed set without publishing a package; Dispatch confirms after checks and package writing, then publishes the final bundle. Covers `PH8-AC-5` and carries forward `V-5` from the [atomic identity-confirmation task plan](../done/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION_PHASE_1_TASK_PLAN.md#validation-and-testing).

**Task-Plan Handoff**

- One checklist per project; no automated suite is added.
- Run `V-5` before the first project delivery that exercises the deployed feature. Record the deployed version, effective five-type policy, other-client compatibility and observed Binding Set states.
- To stop a project, remove or invalidate its saved pair. Do not rename the scope or schema code.
- Before the first delivery, check whether new datasets get a `master_set_id` (cutover open question on the old tables).
- Blocking: how step 6 applies to a taxa-only delivery; the projects after the first two (`D16`).

**Readiness**

Requires a named decision: the step 6 rule for a taxa-only delivery.

## Cross-Phase Rules

- Work on phases 1 to 3 may overlap. Phase 4 starts only when phases 1 to 3 have passed, and each later phase only when the previous one has passed, with the result, owner and date recorded (`CUT P-AC-1`).
- Rehearse phases 2 to 7 on disposable copies of the SEAD database and the identity database before running them on the real ones.
- If a phase fails, stop there. Before phase 6, nothing in SIMS needs to be undone. After phase 7, stop a project as its checklist describes.
- The rule for regenerated change requests in the cutover proposal applies throughout.
- From phase 5 on, edits of changes before `CR_s` follow the rules in the identity snapshot proposal, [After the backfill](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md#after-the-backfill).
- Keep the proposals' Current Behavior sections in step with what each phase delivers.

## Validation Strategy

- Phases 2 and 3 are checked on disposable databases: builds from empty, backfill runs, and generated change requests deployed in every deploy strategy.
- Phases 5 to 7 are checked on the real databases after a rehearsal, mainly with the coverage check and comparisons of staging and builds from empty with M.
- Phase 8 is checked by the completed project checklists and the staging Validate→Dispatch verification of the deployed atomic identity-confirmation feature.
- Exact commands, scripts and test names belong in the phase task plans.

## Final Recommendation

Phases 1 to 7 have passed, the last on 2026-12-29. The freeze ended on 2026-12-27. Phase 8 follows.
