# Create State S With An Identity Snapshot Change Request

## Status

- Approved 2026-12-26 by Roger Mähler, including the rules for editing old changes
- `CR_s` is released in `sead_change_control` v1.27.0 and deployed to staging (2026-12-27). `P-AC-3` is checked with the backfill
- Scope: how state S is defined in SEAD change control
- Goal: a build from an empty database gets the same tracked IDs and UUIDs as SIMS

It amends the documents listed under [Effect On The Cutover](#effect-on-the-cutover), which were updated the same day. The work is planned in the [phase 5 task plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md). "The approved design" below means the design before this proposal, in which a dump defined S.

## Summary

Add one SEAD change request, called `CR_s` here, that holds a snapshot M of every tracked ID and UUID. It checks that the database has exactly the rows in M, then sets their UUIDs from M. SIMS is backfilled with the same values. `CR_s` then represents S in change control, and a dump of S is optional.

## Problem

In the approved design, S existed only as a dump. A build from empty gets new random UUIDs, so it never matches SIMS and is only for tests. `release apply` and `import-db` in `sead-deployment` build from empty, so the databases they create would not match SIMS either.

## Scope

- the content of M and `CR_s`
- the order of `CR_s` and other change requests
- the effect on gates 5 and 6

## Non-Goals

- changing the backfill code, the entity set or the freeze
- production, which the cutover does not touch
- reproducing values other than tracked IDs and UUIDs, such as build dates

## Current Behavior

Read from the code and documents on 2026-12-25, and from staging with the read-only role on 2026-12-26.

- Two separately built databases had the same 269,524 tracked IDs, but different UUIDs wherever a default generated them ([phase 5 findings](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md#repository-findings)). That comparison ignored primary keys. A comparison by ID on 2026-12-26 found no difference between the two in any tracked row.
- **One tracked ID may vary between builds.** The fixed-ID work in v1.24.0 writes tracked IDs in the change files. One known exception remains: `submission_task_id` is copied from `dataset_submission_id` in `tbl_dataset_submissions`, which is not tracked. Two changes take that ID from a sequence: `archaeobotany:20191222_DML_DATASET_SUBMISSION_UPDATE`, which also has no `order by`, and `bugs:20220916_DDL_RESULTS_CHRONOLOGY`. Two builds could give the same task ID to different datasets, and removing a dataset would shift the IDs of later rows. Different IDs have not been observed, also not in the comparison by ID. The exception had no effect until v1.25.0, when the migration began to create submission tasks in a build from empty.
- `bin/deploy-staging` deploys one tag at a time, and within a tag one project at a time in the order of `projects.txt`. It runs Sqitch with `--no-verify`, so verify scripts do not run.
- `sead_model:20261225_DDL_DROP_TRACKED_DEFAULTS`, under `@2027.01`, is not pushed. No other project has a change under that tag.
- The sequence reset is a manual script.

## Proposed Design

### Snapshot M

One compressed CSV file in the change request's folder, with one line per tracked row: entity type, ID and UUID. These are the same values as in SIMS. [tracked_values.sql](starting_point/tracked_values.sql) already exports them.

M holds no row content. `CR_s` trusts that each ID belongs to the right row. The content comparison below checks this before the UUIDs become permanent.

### What `CR_s` does

In one transaction, in the deploy script:

1. Load M.
2. Stop if a tracked row is not in M or a row in M is not in the database. Name the entity type and IDs.
3. Set the UUIDs from M. Earlier values are ignored.
4. Drop the ID and UUID defaults. This replaces the unpushed `20261225` change.
5. Reset the sequences of tables outside the entity set, with the logic of [reset_sequences.sql](starting_point/reset_sequences.sql).
6. Drop `fn_migrate_submission` and its caller. The function ignores the submission UUID it is given, and fails once step 4 has dropped the column default ([sead_change_control#527](https://github.com/humlab-sead/sead_change_control/issues/527)).

The sequence reset was kept out of the Sqitch plan because resetting an empty table to 2 broke a later change request. This script resets an empty table to 1. The rehearsal must confirm that this solves the problem.

### Order

- `CR_s` runs after every change that inserts tracked rows before S. It is the only change in its tag.
- Later changes go in later tags. Those that use tracked rows declare `requires: sead_model:<CR_s>`, so that deploying a single project cannot skip it. No plan uses cross-project dependencies today, so test this.
- Changes before `CR_s` must not copy a tracked UUID to another place, because `CR_s` replaces it. No such copy was found, but the search was not exhaustive.

### Steps

1. Write `dataset_submission_id` as literal values in the `20191222` and `20220916` changes, with the IDs that staging has. `tbl_dataset_submissions` stays untracked. The inserts must skip a dataset that no longer exists, so that it can be removed later.
2. Build from empty up to the change before `CR_s`, and make the content comparison with staging.
3. If an ID belongs to different rows in the two databases, stop. Find the change that still lets the ID vary, correct it and repeat step 2.
4. Export M. If the content matches, export it from staging, which then keeps its UUIDs. If only explained differences remain and staging has to change, export M from the new build and replace staging with a copy of that build.
5. Add `CR_s`. Build twice from empty, compare both builds with M, and make the content comparison between them.
6. Release `CR_s` and deploy it to staging. If staging is a copy of the new build, this changes no values.
7. Run the backfill from staging, unchanged. The coverage check must report nothing, including identities that exist only in SIMS. SIMS then equals M. This holds only at the time of the backfill.

M is therefore exported before the backfill and compared with SIMS after it. Exporting it from SIMS instead would mean that `CR_s` is first tested after the UUIDs have become permanent.

### Content comparison

This is done twice before the backfill, in steps 2 and 5, and is not part of `CR_s`. It compares the full rows of every tracked table by ID, to show that each ID belongs to the same row in both databases. It leaves out the row's own UUID, `date_updated` and values that depend on the build time, such as `event_date` in some submission tasks. Every other difference must be explained before M is exported. A moved ID is never an acceptable difference: it means that builds can still assign the ID differently, and M would make one arbitrary result permanent.

### After the backfill

"Tracked" here means the tables in M, whether or not they were tracked when a change was written. Existing changes stay as they are. The rules below apply to later edits of changes before `CR_s`.

- An ID or UUID in M never changes, is never reused and never moves to another row. `CR_s` cannot detect a moved ID, so reviewers must check this.
- An edit must not add tracked rows. They are added only in new changes after `CR_s`.
- An edit may remove tracked rows, for example when a data provider withdraws a dataset with critical errors:
  1. In the same commit, remove the line in M of every tracked row that disappears. For a dataset, this includes its submission tasks, and any samples, sample groups and sites that only it uses. `CR_s` names the rows that were missed and stops the build.
  2. Correct every later change that uses the removed rows.
  3. Do nothing in SIMS. It is not told which rows SEAD has, and identities that exist only in SIMS are allowed. A later change request that links to a removed row fails at deployment, as described in [identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md#links-to-rows-from-earlier-deliveries).
  4. Rebuild the databases that are already deployed, or delete the rows there with a new change.
- Edits that only affect untracked data are allowed. Rows in `tbl_dataset_submissions` become rows in `tbl_submission_tasks`, so the rules for tracked rows also apply to them.
- A text correction in an old change is allowed and does not affect M. Databases that are already deployed do not get it.

## Alternatives Considered

- **Dump of S only (the design before this proposal):** needs no snapshot, but builds from empty never match SIMS.
- **A content hash per row in M, checked by `CR_s`:** also catches an ID that moves to another row in a later edit. Rejected because every text correction would need a new M, an overlooked build-time value would stop builds, and M would be almost twice as large. With literal IDs, an ID can only move through an edit that breaks the rules in [After the backfill](#after-the-backfill).
- **`order by` instead of literal IDs in `tbl_dataset_submissions`:** a smaller edit, but removing a dataset would still shift the task IDs of later rows.
- **Write UUIDs into the old change requests:** many edits, and the values must still come from a built database.

The backfill proposal rejected "one final change request that sets all UUIDs" because it works only if every build assigns the same IDs. The fixed IDs in v1.24.0 mostly provide that. The literal `dataset_submission_id` values cover the known exception, and the content comparison checks the result.

## Risks And Tradeoffs

- If a later edit moves an ID to another row and review misses it, that row silently gets the wrong UUID.
- M adds a file of 269,524 lines to a public repository: 6.6 MB with gzip, 14.6 MB uncompressed (exported from staging, 2026-12-26). Each new version of M adds about as much to the git history again. Only removals need one.
- `CR_s` must not be deployed to a database from an older build. Some of its IDs can point to other rows, and `CR_s` stops only if the set of IDs differs. Such a database must be rebuilt or replaced with a copy.
- Removing rows from old changes and M takes them out of future builds only. They remain in git history, earlier releases and existing dumps, so it is not enough if a provider withdraws permission to publish.
- Builds from the old default dump, `sead_master_9_public.sql.gz`, are not checked. The same rule applies to them until the content comparison has been made.

## Effect On The Cutover

| Document | Change |
|---|---|
| [Cutover proposal](SEAD_IDENTITY_CUTOVER.md) | Summary, Scope and gate 5: `CR_s` is released and deployed to staging, instead of a dump that replaces it |
| [Backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) | Summary and "Starting state S": S is defined by `CR_s`, not by a dump |
| | Non-goal "replaying the history before S with identical values": removed for tracked IDs and UUIDs, because `CR_s` does this |
| | Rule that the sequence reset is not in the Sqitch plan: replaced by step 5 of `CR_s` |
| | Alternative "one final change request that sets all UUIDs": no longer rejected |
| | Risks about older starting points and separately built databases: a build that includes `CR_s` matches SIMS |
| | `P-AC-9`, the test with two databases built from the dump, the confirmed decision "a dump of S is the new starting point" and the Final Recommendation: builds from empty that include `CR_s` take the place of the dump |
| [Identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) | "Databases built from the S starting point" becomes "databases that include `CR_s`" |
| [Phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) | Phase 5: goal, focus, outputs, `PH5-AC-3`, `PH5-AC-5`, `VM-9`, `VM-10` and handoff. Phase 6: the source is staging, and the coverage check must also report no SIMS-only identities |
| [Phase 5 task plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md) | Planned again around `CR_s`. The comparison with production is no longer needed |
| [Phase 6 task plan](SEAD_IDENTITY_CUTOVER_PHASE_6_TASK_PLAN.md) | The source is staging instead of `sead_staging_s`. The rehearsal uses a build that includes `CR_s` instead of the dump. No SIMS-only identities are allowed at the first run |
| [Summary](SEAD_IDENTITY_CUTOVER_SUMMARY.md) | "How S is used", "Change requests behind S" and "Where S stands" |
| `sead_change_control` | No change to `bin/deploy-staging`: its source type has no default, and the old dump is only the default file for the type `dump`. The documentation gets the rules in [After the backfill](#after-the-backfill) |
| `sead-deployment` | No change expected, because it already builds from empty. Not checked again |

## Testing And Validation

On a disposable server:

- two builds from empty, compared with M, and the content comparison between them
- `CR_s` on a copy of staging
- `CR_s` on databases with an extra row and a missing row. Each must stop and change nothing
- a build from empty after one dataset, its submission tasks and their lines in M are removed. All other tracked IDs and UUIDs must stay the same
- a later change that inserts a tracked row with an explicit ID and UUID, and one that uses a reset sequence
- the backfill and coverage check on a build from empty

## Acceptance Criteria

- `P-AC-1` Every build from empty that includes `CR_s` has exactly the IDs and UUIDs in M when `CR_s` finishes.
- `P-AC-2` `CR_s` changes nothing and names the rows when the database and M do not have the same tracked IDs.
- `P-AC-3` Directly after the backfill, SIMS holds exactly the identities in M.
- `P-AC-4` After `CR_s`, no tracked ID or UUID column has a default, and the backfill preconditions report nothing.
- `P-AC-5` A later change that requires `CR_s` cannot be deployed without it.
- `P-AC-6` Removing a dataset and the tracked rows that only it uses from the old changes and from M does not change the ID or UUID of any other tracked row in a build from empty.
- `P-AC-7` Before M is exported, the content comparison shows that each tracked ID belongs to the same row in staging and in a build from empty.

## Planning Handoff

**Fixed**

- `CR_s` defines S. M holds only entity type, ID and UUID.
- Literal `dataset_submission_id` values are a precondition, because nothing in `CR_s` detects a moved ID.
- The content comparison is done before M is exported and again on two builds with `CR_s`. A moved ID stops the work.
- The cutover does not touch production.

**Preserve**

- the backfill code, the entity set and the freeze
- builds from an empty database
- SIMS is not told which rows SEAD has

**Expected validation:** the tests above on a disposable server, before `CR_s` is released.

## Open Questions

None. Decided 2026-12-26 by Roger Mähler with the approval:

- The rules for editing old changes in [After the backfill](#after-the-backfill) apply.
- A dump of S is optional. It can be made to build faster, but nothing depends on it.

## Final Recommendation

Use `CR_s` to define S, with literal IDs in `tbl_dataset_submissions` and a content comparison before the backfill.
