# Cut Over SEAD To SIMS-Issued Identities

## Status

- **Complete:** all seven gates have passed, the last on 2026-12-29. Approved 2026-12-19 by Roger Mähler
- Amended 2026-12-29 by Roger Mähler: the cutover ends at gate 7. Gate 8, enabling projects, is now the [Arbodat proposal](../../ENABLE_ARBODAT_PROJECTS/ENABLE_ARBODAT_PROJECTS.md) and the [project delivery checklist](../../../PROJECT_DELIVERY_CHECKLIST.md)
- Amended 2026-12-25 and 2026-12-26 by Roger Mähler: the cutover does not touch production (see [Staging and production](#staging-and-production))
- Amended 2026-12-26 by Roger Mähler: the change request `CR_s` defines state S, instead of a dump ([identity snapshot proposal](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md))
- Scope: the order and gates for switching SEAD to SIMS-issued identities
- Goal: one ordered list of prerequisites that several owners can follow

Delivery: [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md).

Replaces the SIMS-SEAD trust-contract adoption proposal. The designs are in the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), [identity snapshot](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md), [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) and [project scope](PROJECT_PROVIDER_SCOPE_CUTOVER.md) documents. Builds on two completed `sead_change_control` proposals, both released in its v1.24.0: [Write fixed IDs for tracked tables in all Sqitch changes](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md) and [Realign Bugs site IDs](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/REALIGN_BUGS_SITE_IDS/REALIGN_BUGS_SITE_IDS.md).

## Summary

Cut over in a fixed order: prepare SEAD and the software, stop other ID issuers, bring SEAD into state S, backfill, then enable allocation in SIMS. SEAD changes go through Sqitch change requests in `sead_change_control`.

## Problem

The work spans Shape Shifter, the Authority Service and SEAD change control. Done out of order it allocates IDs that SEAD already uses, or creates identities that cannot be linked.

## Scope

- order and gates
- SEAD release prerequisites and state S
- the manual rule for regenerated change requests

## Non-Goals

- design of the backfill, identity lifecycle or project assignments
- SEAD database integrity, which stays SEAD's responsibility
- automated deployment
- production, including how and when it is updated
- compatibility views for the old dataset submission tables, and removal of those tables ([sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500))

## Current Behavior

- SEAD still issues IDs from its own sequences for untracked tables, and for tracked tables in databases not rebuilt from v1.24.0 or later.
- The submission model change requests (`20260830_*`) are in the `sead_model` plan under `@2026.10`, released in `sead_change_control` v1.24.0.
- Since v1.25.0 the submission migration inserts a fixed list of twelve provider rows, each with a `data_provider_code`, and the column is `NOT NULL` (checked 2026-12-18). Issue [sead_change_control#484](https://github.com/humlab-sead/sead_change_control/issues/484) was closed on 2026-12-18. [#485](https://github.com/humlab-sead/sead_change_control/issues/485) was closed on 2026-12-18, when v1.25.0 released the correction to the column comment. On 2026-12-17 the AFL code was settled as `afl_sth`. The Shape Shifter registry now uses it. The migration, changed the same day and released in v1.25.0, gives `afl_sth` row 11, the ID of dataset master 11; it drops the code `sth_kfl` and the duplicate row 16, and adds `swedigarch` as row 4. v1.25.0 also has row 17 for `strucke` and row 18 for `skea`. The SEAD snapshot of 2026-11-19 has no provider rows.
- In v1.24.0 the submission migration adds the provider rows but migrates no historical submissions, so a build from empty has no rows in `tbl_submissions` or `tbl_submission_tasks` and no dataset has a `submission_id` ([sead_change_control#502](https://github.com/humlab-sead/sead_change_control/issues/502)). The fix, [sead_change_control#503](https://github.com/humlab-sead/sead_change_control/pull/503), is released in v1.25.0. It was tested on a local build from empty to `@2026.10`: 6 submissions, 103,375 submission tasks and no dataset without a submission. With the fix, `tbl_datasets.submission_id` is `NOT NULL`. Staging, rebuilt on 2026-12-18, has the history.
- The [BugsCEP site realignment](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/REALIGN_BUGS_SITE_IDS/REALIGN_BUGS_SITE_IDS.md) is complete. Its change request is under `@2026.10` in the `bugs` plan, released in v1.24.0, and issue [#460](https://github.com/humlab-sead/sead_change_control/issues/460) was closed on 2026-12-09. A build from empty is realigned. Renumbering an existing database was tested only in a scratch container.
- [Fixed IDs for tracked tables](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md) are complete (checked 2026-12-17). Every change up to `@2026.10` writes tracked IDs as literal values, and in a build from empty the ID columns of the 75 tracked tables have no default and no sequence. UUID defaults are unchanged. Databases not rebuilt from v1.24.0 or later keep their ID defaults. Writers outside change control must supply tracked IDs.
- Staging (`sead_staging`) was rebuilt on 2026-12-19 with the changes of v1.26.0. Read the same day: it has the 165 changes of `@2026.12`, a UUID column on each of the 71 tracked tables, no missing or shared UUID, no site in `4235–5531`, no default or sequence on any tracked ID column, 6 submissions and no dataset without one. The UUID columns still had defaults then.
- Staging is in state S since 2026-12-27. `CR_s` is released in `sead_change_control` v1.27.0, with the tag `@2027.01`, and deployed to staging: no ID or UUID column of a tracked table has a default, and the 269,524 tracked rows have the IDs and UUIDs in M (read 2026-12-27).
- The identity database was backfilled from S on 2026-12-27 (gate 6). It holds the IDs and UUIDs of the 269,524 tracked rows, and an allocator for each of the 71 tracked entity types. The end of the freeze was announced the same day.
- Up to Shape Shifter 2.12.0, a generated change request that inserts datasets or submissions ends with a step that advances the table's sequence, and raises an error when the table has no sequence. On a build from empty at v1.24.0 or later, which includes staging since 2026-12-17, such a generated change request fails. Found by reading the code; not run. The step and its target-model flag `synchronize_sequence_after_insert` were removed on 2026-12-17 and the removal is released in Shape Shifter 2.13.0 (checked 2026-12-18).
- Both artifact strategies passed the [PostgreSQL contract validation](../CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md) for submissions and datasets, with a SIMS test double. Live Authority Service allocation has not been verified by that run.

## Proposed Design

Work on gates 1 to 3 may overlap (decided 2026-12-19 by Roger Mähler). Gates 1 to 3 must all pass before gate 4 starts, and from there each gate must pass before the next starts. Record who passed each gate and when. What each gate delivers, and when it passes, is in the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md).

| Gate | Work | Owner | Owner recorded | Result |
|---|---|---|---|---|
| 1. Decisions | Record the decisions later gates need, with an owner for each gate | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-19, Roger Mähler |
| 2. SEAD prerequisites | Make the database that becomes S contain everything the backfill and lifecycle need from SEAD | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-19, Roger Mähler |
| 3. Software | Release the backfill procedure, the coverage check and the SIMS and Shape Shifter changes of the backfill and lifecycle proposals | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-21, Roger Mähler |
| 4. Freeze | Stop all inserts into tracked tables | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-21, Roger Mähler |
| 5. State S | Release the change request `CR_s`, which defines [state S](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#starting-state-s), and deploy it to staging | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-27, Roger Mähler |
| 6. Backfill | Backfill and initialize allocators | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-27, Roger Mähler |
| 7. Enable allocation | Enable the required operations in the Authority Service identity policy | Roger Mähler (by proxy) | 2026-12-18 | Passed 2026-12-29, Roger Mähler |

### Staging and production

There is one SIMS with one identity database, and it reads SEAD staging. Nothing in SIMS reads production.

The cutover does not touch production (decided by Roger Mähler: not replaced, 2026-12-25; no work or criteria for it, 2026-12-26). Its IDs and UUIDs differ from SIMS until it is next replaced by a promoted copy of staging. That promotion is not part of the cutover.

The backfill makes the IDs and UUIDs of S permanent. The real identity database is first written at gate 6; rehearsals use a copy of it. The gate 7 test change request uses real IDs and stays in staging, so it must be one that can be released.

The freeze lasts until gate 6 passes. From then on, only change requests that use SIMS-issued IDs and UUIDs may insert tracked rows. Provider rows belong to the backfill entity set, so they must be part of S. [Allow new classifier rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md) follows after gate 7.

Decided 2026-12-19 by Roger Mähler: no new data is entered into SEAD. Data entry is on hold until Shape Shifter delivers change requests, and this hold is how the freeze is enforced. At the start of the freeze, [recorded for both staging and production](freeze/FREEZE_START_STATE.md) the row count and highest ID of each tracked table and the last change request deployed according to the Sqitch registry.

### Regenerated change requests

Before a regenerated change request is added to the Sqitch plan, withdraw the earlier generated change request for the same submission, and record who checked this. A SIMS Binding Set status does not revoke generated SQL. A generated change request that is already deployed is not withdrawn; correct it with a new change request.

Placeholder changes for exports that Shape Shifter has not generated yet, which are the three Glykou changes and the Strucke pilot change in the `isotope` plan, are removed from the Sqitch plan before S is built. In v1.26.1 these four are commented out, as are three other empty pending changes in the `archaeobotany` and `dendrochronology` plans. Each export is added after gate 6 as a new change request that uses SIMS-issued IDs and UUIDs.

### If a gate fails

Stop there. Before gate 6, nothing in SIMS needs to be undone. A failed backfill writes nothing. After gate 7, stop a project as described in the [checklist](../../../PROJECT_DELIVERY_CHECKLIST.md#stop-a-project).

## Alternatives Considered

- **Backfill without a freeze:** other writers could add rows or take IDs between the backfill and allocation.
- **Switch all projects at once:** a wrong provider row or key contract would affect every project.
- **Define S by a dump:** the approved design until 2026-12-26. A build from empty would never have matched SIMS.
- **Replace production in gate 5, or set rules for its next update:** part of the approved design until 2026-12-25 and 2026-12-26. Not needed, because SIMS does not read production.

## Risks And Tradeoffs

- The freeze blocks SEAD data deliveries for as long as gates 4 to 7 take. Inserts resume only through SIMS. Its length is not measured.
- Gates depend on owners in three repositories. Unassigned owners will stall the sequence.
- Production differs from SIMS until a copy of staging is promoted. This is accepted.

## Testing And Validation

Rehearse gates 2 to 7 on a disposable copy of the target database and a copy of the identity database before running them on the real ones.

## Acceptance Criteria

- `P-AC-1` Every gate has a recorded result, owner and date. Gate 4 did not start before gates 1 to 3 had passed, and no later gate started before the previous one passed.
- `P-AC-2` No tracked row is inserted in staging between the start of the freeze and the end of gate 6.
- `P-AC-3` Gate 7 includes a deployed change request that used live SIMS allocation.
- `P-AC-4` No regenerated change request enters the Sqitch plan while an earlier generated change request for the same submission is still pending. Since 2026-12-29 this is step 8 of the [checklist](../../../PROJECT_DELIVERY_CHECKLIST.md#deliver).
- `P-AC-5` Removed 2026-12-26. It set a rule for production updates, which are not part of the cutover.
- `P-AC-6` Before the gate 7 test change request, the running identity policy names only target model entities, has an entry for every tracked type, and allows the decided operations, with child types off.

## Open Questions

- Decided 2026-12-18 by Roger Mähler: compatibility views and removal of the old tables `tbl_dataset_masters`, `tbl_dataset_submissions` and `tbl_dataset_submission_types` are out of scope for the cutover. SEAD change control decides them in [sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500). Until then the old tables stay, and whatever reads them does not see new submissions. Before the first delivery after the cutover, check whether new datasets get a `master_set_id`, which some readers of `tbl_dataset_masters` join on.
- Decided 2026-12-18 by Roger Mähler: which provider row and code each project uses. The registry codes use these rows in `tbl_data_providers`: `bugscep` 1, `mal` 2, `swedigarch` 4, `dendro_lund` 10, `afl_sth` 11, `dendro_sth` 13, `dendro_guld` 14, `strucke` 17 and `skea` 18. AFL's code is `afl_sth` (decided 2026-12-17). `strucke` and `skea` have no data in SEAD before the cutover, so there are no historical submissions to migrate for them. The Arbodat pilot uses `swedigarch` with the schema `archeobotany/arbodat-pilot`; the `arbodat-pilot` registry record and row 15 remain, unused by the pilot. On 2026-12-18 the running Authority Service listed only the internal scopes `sead://admin`, `sead://migration` and `sead://reconciliation`, so no identities were allocated under the earlier `afl` or `arbodat-pilot` codes. One deployed project has no saved provider-schema pair and needs one before it can be ingested.
- Decided 2026-12-18 by Roger Mähler: S is built from empty, from the change control release that gate 2 produces. Changed 2026-12-26: `CR_s` defines S, and staging gets it by deploying `CR_s`. No database is replaced. Production was included until 2026-12-25; the cutover no longer touches it.
- Decided 2026-12-19 by Roger Mähler: check in phase 2, before the freeze, that the deploy scripts and Sqitch's record of deployed changes work with a starting point taken partway through the plan. This no longer matters for the cutover, because S is not a dump. Result, recorded 2026-12-19 by Roger Mähler: they work from v1.26.1. A snapshot of a database built to `@2026.10` was restored under another name without changing its source, and a deploy to `@2026.12` added only the one missing change (commit `75b064e`, disposable server). With `bin/deploy-staging` from v1.26.0 or earlier, restoring a snapshot can drop and recreate its source database, and deployed tags are not skipped.
- Decided 2026-12-19 by Roger Mähler: no writer outside change control is allowed to write to the SEAD `public` schema, and no consumer is affected by the new UUID columns. Deviations are handled as bugs.
- Decided 2026-12-19 by Roger Mähler: at gate 7 the Authority Service identity policy allows `bind_existing` and `allocate_new` for every entity type in the [SIMS entity set](SIMS_ENTITY_SET.md), except `sample_group`, `sample`, `dataset` and `submission`, which allow only `allocate_new`. Child entities stay off. The taxon type is named `taxa` after the phase 3 rename. The repository file `config/identity_policy.yml` was compared; the file on the host was not read then. Since 2026-12-29 it equals the file of Authority Service v2.5.0, which has these operations.
- Decided 2026-12-21 by Roger Mähler: the operations for `taxa`, `taxa_tree_order`, `taxa_tree_family`, `taxa_tree_genus` and `taxa_tree_author` stay on in the running service before gate 7. The policy file of Authority Service v2.3.0 was already on the host. The gate order is otherwise unchanged: the other types are turned on at gate 7, and projects deliver at gate 8.
- Decided 2026-12-19 by Roger Mähler: where entity names differ, the target model is the source of truth.

## Final Recommendation

Follow the seven gates in order and rehearse them on a disposable database. All have passed. Projects are enabled separately, one at a time.
