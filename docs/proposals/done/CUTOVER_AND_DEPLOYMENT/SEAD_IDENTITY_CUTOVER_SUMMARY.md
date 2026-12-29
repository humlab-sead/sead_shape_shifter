# SEAD Identity Cutover: Summary

This page summarizes the [cutover proposal](SEAD_IDENTITY_CUTOVER.md), the [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), the [identity snapshot proposal](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) and the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md). Where they differ from this page, they apply. Status is as of 2026-12-29.

## Purpose

After the cutover, SIMS issues all tracked IDs and UUIDs in SEAD. Before SIMS can issue new ones, it must know the ones already in use. Copying them into SIMS is called the backfill.

## The seven gates

Gates 1 to 3 could overlap. From gate 4 on, each gate must pass before the next one starts.

| Gate | Work | Status |
|---|---|---|
| 1. Decisions | Record decisions and owners | Passed 2026-12-19 |
| 2. SEAD prerequisites | Make SEAD ready to become state S | Passed 2026-12-19 |
| 3. Software | Release the backfill, the coverage check and the related SIMS and Shape Shifter changes | Passed 2026-12-21 |
| 4. Freeze | Stop all inserts into tracked tables until gate 6 passes | Passed 2026-12-21 |
| 5. State S | Release the change request `CR_s` and deploy it to staging | Passed 2026-12-27 |
| 6. Backfill | Register the IDs and UUIDs of S in SIMS | Passed 2026-12-27 |
| 7. Enable allocation | Turn on operations in the Authority Service identity policy | Passed 2026-12-29 |

Gates 2 to 7 are rehearsed on disposable copies before they are run on the real databases.

The cutover is complete. Enabling projects was gate 8 until 2026-12-29. It continues in the [Arbodat proposal](../../ENABLE_ARBODAT_PROJECTS/ENABLE_ARBODAT_PROJECTS.md).

## State S

S is one state of the SEAD database, built through change control, in which:

- all ID corrections are applied (the BugsCEP site IDs)
- all 71 tracked tables have a required UUID column, with values that are unique across these tables
- the tracked rows have exactly the IDs and UUIDs in a snapshot, called M
- no tracked ID or UUID column has a default
- every sequence on the other tables is set above the table's highest ID, or to 1 for an empty table

### How S is made

M is a file with the entity type, ID and UUID of every tracked row, 269,524 in all. It is part of one change request, `CR_s`, which:

1. stops if the tracked rows in the database are not exactly the rows in M
2. sets their UUIDs from M
3. drops the ID and UUID defaults, and resets the sequences of the other tables

An empty database stays a valid starting point: every build that includes `CR_s` gets the same tracked IDs and UUIDs as SIMS. A dump of S is optional.

The steps:

1. Write the last IDs that a sequence still assigns as literal values. They are in `tbl_dataset_submissions` and are copied to submission tasks.
2. Compare staging with a build from empty, row by row and by ID. If an ID belongs to different rows, stop and correct the cause.
3. Export M from staging, and release `CR_s`.
4. Deploy `CR_s` to staging, which then is in state S.
5. Run the backfill from staging. This makes the IDs and UUIDs permanent.

`CR_s` trusts that each ID belongs to the right row. Step 2 checks this, and the rules below keep it so.

### Editing old change requests after the backfill

- An edit must not add tracked rows, and must not change or reuse an ID or UUID.
- An edit may remove tracked rows, if their lines are removed from M in the same commit. Nothing has to be done in SIMS.
- New tracked rows are added only by new change requests after `CR_s`, with IDs and UUIDs from SIMS.

The cutover does not touch production.

## Change requests behind S

These are change requests in `sead_change_control`, with the version that released each.

**Added**

- `bugs: 20261030_DML_REALIGN_BUGS_SITE_IDS` (1.24.0): moves 1,297 sites back to their 2019 IDs. A build from empty already has these IDs.
- `subsystem: 20261209_DDL_ADD_AUTHORITY_SCHEMA` (1.24.0): creates the `authority` schema for the Authority Service.
- `sead_model: 20261219_DML_ADD_UUID_COLUMNS` (1.26.0): adds UUID columns to the tracked tables, renames two, and adds ID sequences to five child tables.
- `CR_s`, `sead_model: 20261226_DML_SET_TRACKED_IDENTITIES` (1.27.0): described above. It replaces the unpushed change `20261225_DDL_DROP_TRACKED_DEFAULTS`.

**Changed**

- Inserts into tracked tables (1.24.0): write fixed IDs, and the ID columns have no default. This includes the 2023 Bugs import, which now has the realigned site IDs.
- `sead_model: 20260830_DDL_SUBMISSION_MODEL_REFACTOR` (1.26.0): adds the tables for tracked entity types and for the tracked entities of each submission.
- `sead_model: 20260830_DML_SUBMISSION_MODEL_MIGRATE` (1.25.0 and 1.26.0): adds the provider rows with their codes, migrates historical submissions in a build from empty, and fills the tracked entity types.

**Changed for `CR_s`**

- `archaeobotany: 20191222_DML_DATASET_SUBMISSION_UPDATE` and `bugs: 20220916_DDL_RESULTS_CHRONOLOGY` (1.27.0): write literal submission IDs, the same ones as before.

**Taken out of the plans**

- Seven pending submissions are commented out: three Glykou and the Strucke pilot (`isotope`), the Arbodat pilot (`archaeobotany`), and two in `dendrochronology`.

## Backfill (gate 6)

1. Check that the list of tracked entities matches the target model and schema. Rehearse on copies.
2. Confirm that the freeze held and that S is unchanged. Back up the identity database.
3. Do a trial run, which rolls back. Get approval, then run with `--execute`:
   - Each row keeps its primary key as `aggregate_id` and its UUID as `tracked_identity_uuid`.
   - Each entity type gets an allocator that starts above every ID already used.
   - The writes are one transaction: any conflict rolls back everything. Nothing is written to SEAD.
4. Repeat the trial run, which should add nothing. Run the coverage check and end the freeze.

Once the allocators exist, the running Authority Service can issue real IDs for the types that its identity policy already allows, such as `site`, `sample` and `dataset`. This was already so before gate 7. Since gate 7 passed on 2026-12-29, it can issue IDs for every tracked type. Use a copy of the identity database for trials, and deliver from a project only as its [checklist](../../../PROJECT_DELIVERY_CHECKLIST.md) describes.

## Where S stands

Staging is in state S since 2026-12-27, when `CR_s` was deployed to it. The backfill ran the same day, and gates 5 and 6 have passed. The end of the freeze was announced the same day. See the [phase 5 task plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md) and the [phase 6 task plan](SEAD_IDENTITY_CUTOVER_PHASE_6_TASK_PLAN.md) for the checks.
