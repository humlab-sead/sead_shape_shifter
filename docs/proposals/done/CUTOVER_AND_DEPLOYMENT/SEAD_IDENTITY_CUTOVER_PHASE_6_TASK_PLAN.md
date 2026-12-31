# Task Plan: Cutover Phase 6 — Backfill

## Phase Summary

**Phase:** Phase 6: Backfill, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-6-backfill).

**Goal:** Copy every identity in S into the identity database in one run, and initialize the allocators.

**Readiness:** Validated. The phase plan marks phase 6 ready, and the approved backfill proposal has no open questions. The commands below were tried on disposable databases on 2026-12-19. Amended 2026-12-25 and 2026-12-26: the cutover does not touch production, and the change request `CR_s` defines S instead of a dump. Amended 2026-12-27 after the first checks of Area 1: the release, the difference rule of `T1.1`, the work folder and the build for the rehearsal.

**Start condition:** Area 1 needs the Authority Service release of phase 3 and the release of `CR_s` in phase 5 (`T4.1` of the [phase 5 plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md)). Areas 2 and 3 start only when gate 5 is recorded as passed in the [cutover proposal](SEAD_IDENTITY_CUTOVER.md#proposed-design). Gates 3 and 4 passed on 2026-12-21, and gate 5 on 2026-12-27.

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (`BF`), [identity snapshot proposal](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) (`IS`). The [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md) supplies the start state of the freeze, and the [phase 5 plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md) supplies `CR_s`, its snapshot M and the hash of M.

**Constraints:**

- This is the first write to the real identity database, and the IDs and UUIDs it registers are permanent. Run `backfill_identities --execute` on it only after the owner of gate 6 has approved the trial run in `T2.2`.
- The backfill writes nothing to SEAD. Do not change S to make the backfill pass: a finding about S goes back to phase 5.
- Do not edit identities or allocators by hand, and do not change code in this phase.
- Until `T1.3` has passed, use the real databases only for reading.
- Ask the owner before creating the container, and before changing or commenting on a pull request.
- This repository is public. Do not write server addresses, ports, user names or backup settings into this plan or the CSV files. Keep dumps and command output outside the repositories.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria:**

1. [x] `PH6-AC-1` (from `BF P-AC-1`, `BF P-AC-2`) Every row of every entity in the set has exactly one `materialized` identity with its primary key as `aggregate_id` and its UUID as `tracked_identity_uuid`.
2. [x] `PH6-AC-2` (from `BF P-AC-3`) Every entity type in the set has an allocator whose next ID is above its table IDs, sequence value and SIMS IDs.
3. [x] `PH6-AC-3` (from `BF P-AC-6`, `IS P-AC-3`) The coverage check is clean, and SIMS has no identity that is not in M.
4. [x] `PH6-AC-4` (from `CUT P-AC-2`) No tracked row was inserted in staging between the start of the freeze and the end of the backfill.
5. [x] `PH6-AC-5` (from `BF P-AC-1`) Before the run, the committed entity set matches one regenerated from the current target model and schema reference.

In this plan, **S** is staging, the database `sead_staging`, after phase 5 has deployed `CR_s` to it. **`$TAG`** is the Sqitch tag of `CR_s`, `@2027.01`. **Release** is Authority Service v2.4.0. Phase 3 recorded v2.2.0, the first release with `src/identity_backfill/`. Between the two, the backfill code, its commands, the identity code and the identity schema differ only in the target model version in the entity set.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_shape_shifter`: `dev` at `3d284022`. Uncommitted changes to the phase plan, the backfill proposal and the phase 3 Authority Service plan were considered.
- `sead_authority_service`: `origin/dev` at `d5c7a2f`. The uncommitted backfill section in its `docs/SIMS/OPERATIONS.md` was considered.
- `sead_change_control`: v1.26.1.
- `sead_staging` was read with the read-only role. The real identity database, the policy file on the host and production were not read.
- The phase 5 plan was written on the same day and was not committed. Files that it or the phase 4 plan creates do not exist yet.

| Source | Finding | Planning implication |
|---|---|---|
| `src/scripts/backfill_identities.py`, `src/identity_backfill/backfill.py` | Without `--execute`, the command does all the work, runs the coverage check and rolls back. With it, it commits only if there is no finding. Exit status: 0 clean, 1 findings, 2 could not run. It prints both connections first. | Run it on the real databases without `--execute` first, and compare the two outputs. |
| `src/identity_backfill/checks.py::check_coverage` | Does not look at the lifecycle state, and does not read sequences. | `V-6` checks both with SQL. |
| `lock_sead_tables` in `src/identity_backfill/sead_state.py`, and role privileges on `sead_staging` | The backfill must lock 73 tables. On staging only superuser roles can. `sead_authority` cannot read four of the tables, and the read-only role can read all of them. | Use an administrator role on SEAD for the backfill and the read-only role for the coverage check. The service role `sead_authority` is enough on the identity database. |
| Full rehearsal in a disposable container, on a dump of `sead_staging` restored with `bin/deploy-staging` from v1.26.1 and prepared with `tests/identity/sql/make_state_s.sql` | 269,524 identities for 68 types and 71 allocators in 6 seconds. Three tables are empty. A rerun adds nothing, and coverage is clean. Before the preparation, the backfill refused: 71 column defaults and 35 sequences of empty tables. Phase 3 got the same numbers. | The procedure works at full size. Counts on S may differ, so compare with the CSV file of S, not with these numbers. |
| `schema/sql/identity/` and `schema/build_identity_sql.sh` | Unchanged from `b6b0008`, from which the identity database was installed, to `d5c7a2f`. A new install of the v2.1.0 release file and a restored copy have the same structure. | Expect no difference in `V-2`. A difference means a later change or a manual edit. |
| [Implementation record of the identity database](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/done/SIMS_SHARED_IDENTITY_DATABASE/SIMS_SHARED_IDENTITY_DATABASE_PHASE_3_TASK_PLAN.md#implementation-record) | On 2026-12-09 it held three scopes, 14 rows in `schema_migrations`, and no submission, identity or binding. | Expect the same in `T1.2`. Anything else must be explained before the run. |
| `src/identity/repository.py::TrackedIdentityRepository.mint`, `config/identity_policy.yml` in v2.1.0 | Allocation fails for a type without an allocator. The policy already allows allocation for `site`, `feature_type`, `sample_group`, `sample`, `dataset` and `submission`. | Once the backfill has added the allocators, the running service can issue real IDs for these types, before gate 7. See `T3.2` and Risks. |
| `src/scripts/generate_identity_entity_set.py --check` | Compares the whole file, including the target model version. A new model version with the same entities is reported as a difference. | `T1.1` says how to treat a difference in the version line only. |
| `docs/sead/columns.sql` run on `sead_staging` | Gives exactly the committed `docs/sead/columns.csv`. | The schema reference can be compared with S without changing a file. |
| [Phase 4 task plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md) | Adds `freeze/freeze_state.sql`, `freeze/tracked_tables.txt` and the start state files, and gives the comparison command. The query takes under a second. | Reuse them for `PH6-AC-4`. |
| [Phase 5 task plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md) | Records the hash of M, every tracked ID and UUID in S, and gives `values_hash` to compute it from a database. | Run the backfill on staging. Compare its hash with the recorded one before the run. Compare staging with its start state for `PH6-AC-4`. |
| `sead_change_control` pull request [#429](https://github.com/humlab-sead/sead_change_control/pull/429) | Inserts a tracked row without an ID. Phase 4 puts it on hold until gate 6. | `T3.2` updates it. |

## Scope

**In scope:**

- checking the entity set, the identity database and the freeze before the run
- a rehearsal on a build from empty that includes `CR_s`, and a copy of the identity database
- the backfill of the real identity database
- checking the result against staging, ending the freeze and recording gate 6

**Out of scope:**

- changes to S (phase 5)
- production
- changes to the identity policy, and upgrading the running Authority Service (phase 7)
- code changes to the backfill or the coverage check; a fault goes back to phase 3
- removing identities that earlier trials left in the real identity database, unless the owner decides it in `T1.2`

**Affected:** the real identity database, and documentation in this folder. No code, contract or SEAD data changes.

## Work Breakdown

### Area 1: Check the inputs and rehearse

**Objective:** The release, a build that includes `CR_s` and a copy of the real identity database give a clean backfill in a disposable container.

**Affected files:** none in the repositories, except the results in this plan.

**Dependencies:** the Authority Service release (phase 3) and the release of `CR_s` (phase 5). `T1.2` can be tried earlier, but must be repeated for the rehearsal.

**Tasks:**

* [x] `T1.1` **Change:** Check the entity set (`VM-17`).
  * **Target:** `src/identity_backfill/entity_set.yml` in the release.
  * **Implementation:**
    1. Check out the release in a new folder, as under [Setup](#setup).
    2. Run `V-1`. It exports the columns of S and compares the committed file with one generated from that export and the target model on `main` of `sead_shape_shifter`.
  * **Constraints:** Change no file. What to do with a difference:
    * *Only the target model version or the `untracked` list differs:* the `entities` list, which is what the backfill registers, is the same, so the criterion is met. The backfill and the coverage check do not read `untracked`. Record both versions and the names that differ.
    * *The `entities` or `without_table` list differs:* stop. The file needs a new Authority Service release through phase 3. An added entity also needs a table and UUID column in S, so ask the owner whether phase 5 must be repeated.
    * *S differs from `docs/sead/columns.csv` only in untracked tables:* continue, and report that the schema reference is out of date.
  * **Validation:** `V-1`.
* [x] `T1.2` **Change:** Record what the real identity database contains and what the policy allows.
  * **Target:** [Results of Area 1](#results-of-area-1).
  * **Implementation:**
    1. Run the query of `V-2` on the real identity database, read-only.
    2. Save the answer of `GET /identity/capabilities` from the running service, and list the types with `bind_existing` or `allocate_new` on.
    3. Record the totals, the number of allocators and the enabled operations, with the date.
  * **Constraints:** If there is any tracked identity or allocator, do not delete it. Find out which submission or trial it belongs to and whether a generated change request uses it, and show the owner. One that overlaps a SEAD row stops the backfill, which the rehearsal shows. One whose ID is not in SEAD does not stop it, but `PH6-AC-3` does not allow it at this first run. The owner decides before `T2.2`.
  * **Validation:** `V-2`.
* [x] `T1.3` **Change:** Rehearse on copies, with the owner's approval of the container.
  * **Target:** container `sead-cutover-phase6` on `127.0.0.1:55453`, with databases `sead_staging_phase6` and `sead_identity_phase6`.
  * **Implementation:**
    1. Create the container and the two copies with the commands under `V-3`. The SEAD database is a build from empty, not a copy of staging. Compare its hash (`V-4`) with the one in `STARTING_POINT.md`.
    2. Compare the structure of the identity copy with a new install of the release (`V-2`).
    3. Point both connections at the container. Run the backfill without `--execute`, with `--execute` and again without, then the coverage check and `V-6`.
    4. Record the totals and the run time.
    5. When Area 2 is done and the owner agrees, run `podman stop sead-cutover-phase6` and delete the dump file and the role files. `--rm` removes the databases.
  * **Constraints:** Do not run `make_state_s.sql` on the copy. If the backfill reports a default or a sequence, phase 5 is not complete: stop. Check that both printed targets are `127.0.0.1` before `--execute`.
  * **Validation:** `V-2`, `V-3`, `V-6`.

#### Results of Area 1

| Task | Date | Result |
|---|---|---|
| `T1.1` | 2026-12-27 | Passed with v2.4.0 (`398a93e`) and target model 2.12.2 on `main` of `sead_shape_shifter` (`6265bd69`). The columns of S equal `docs/sead/columns.csv`, and `Entity set is current`. S has 166 deployed changes, among them `CR_s` |
| `T1.2` | 2026-12-27 | The identity database has 14 applied scripts, 3 scopes, and 0 submissions, source identities, binding sets, bindings, allocators and tracked identities. Nothing needs a decision by the owner |
| `T1.3` | 2026-12-27 | Passed with v2.4.0, a build from empty at `@2027.01` (166 changes) and a copy of the identity database. Step 5 was done the same day, with the owner's agreement: the container, the dump and the role files are removed |

Enabled in the policy of the running service, read on 2026-12-27 on its local port on the server. The service did not report its version.

| Operation | Entity types |
|---|---|
| `bind_existing` (10) | `data_type`, `feature_type`, `method`, `site`, `taxa`, `taxa_tree_author`, `taxa_tree_family`, `taxa_tree_genus`, `taxa_tree_order`, `unit` |
| `allocate_new` (11) | `dataset`, `feature_type`, `sample`, `sample_group`, `site`, `submission`, `taxa`, `taxa_tree_author`, `taxa_tree_family`, `taxa_tree_genus`, `taxa_tree_order` |
| `accept_uuid` (5) | `data_type`, `feature_type`, `method`, `taxa`, `unit` |
| `auto_confirm` (0) | none |

The `V-2` query and the dump of the identity database used an administrator role in a session set to read only, because the read-only role has no access to the identity schema.

| Rehearsal check | Result |
|---|---|
| Tracked values of the build | 269,524 lines, with the hash in `STARTING_POINT.md` |
| Structure of the identity copy | No difference from a new install of v2.4.0 |
| Trial run | Exit status 0, `No findings`, 269,524 rows added, rolled back, 5.1 s |
| Run with `--execute` | Exit status 0, `No findings`, 269,524 rows added, `Committed.`, 6.0 s. 68 entity types have rows; `chronology`, `colour` and `dating_material` are empty |
| Second trial | 0 rows added, 269,524 skipped |
| Coverage check | Exit status 0, `No findings` |
| `V-6` | 269,524 identities `materialized` by `sead-backfill`; 71 allocators, 0 not above the highest ID; 0 sequences |

The build took 3.4 minutes.

**Completion evidence:** `V-1`, `V-2` and `V-3` pass, and the owner has decided about any identity found in `T1.2`.

### Area 2: Run the backfill

**Objective:** The real identity database has one identity for each tracked row in S, and an allocator for each type.

**Affected files:** none in the repositories, except the results in this plan. The target is the real identity database.

**Dependencies:** Area 1. Gate 5 recorded as passed.

**Tasks:** Do all three on the same day, in this order.

* [x] `T2.1` **Change:** Check that nothing has changed, and back up.
  * **Target:** S and the real identity database, both read-only.
  * **Implementation:**
    1. Check that gate 5 is recorded as passed, and that the owner confirms that the freeze still holds.
    2. Run `V-4`: the start state comparison and the hash of S.
    3. Run the `V-2` query again. The result must equal that of `T1.2`.
    4. Dump the real identity database with `scripts/backup_identity_schema.sh`. Store a copy on another machine. Record the date and that it was done, not where.
  * **Constraints:** On a difference in `V-4`, stop and show the owner which tables differ. A tracked row added after M was exported would not be in M.
  * **Validation:** `V-2`, `V-4`.
* [x] `T2.2` **Change:** Run the backfill on S and the real identity database.
  * **Target:** the real identity database.
  * **Current → required:** no identities → one `materialized` identity for each row of the 71 tables, and 71 allocators.
  * **Implementation:**
    1. Set the connections as under [Setup](#setup): an administrator role on S, and `sead_authority` on the real identity database.
    2. Run `V-5`, trial run. Check the printed host, port, database and user of both connections. Compare the total with the sum from `V-4`.
    3. Show the owner the output and ask for approval.
    4. Run `V-5` with `--execute`, at once. Save the output.
  * **Constraints:**
    * *Exit status 1:* nothing was written. Stop. The codes are explained in the backfill section of `docs/SIMS/OPERATIONS.md` in the release.
    * *Exit status 2:* run the trial again before anything else. If it adds 0 rows, the identities were committed. If it adds all rows, nothing was written. A lock timeout means that another session holds a lock: find that session, then repeat from step 2.
    * *Exit status 0 with a warning about the SEAD connection:* the identities are committed. Continue with Area 3.
  * **Validation:** `V-5`.
* [x] `T2.3` **Change:** Run the trial again after the commit.
  * **Implementation:** Run `V-5` without `--execute`.
  * **Validation:** `V-5`: 0 rows added, and all rows skipped.

#### Results of Area 2

| Task | Date | Result |
|---|---|---|
| `T2.1` | 2026-12-27 | The owner confirmed that the freeze holds. S equals its start state (71 tables, 269,524 rows) and has the hash in `STARTING_POINT.md`. The identity database is as in `T1.2`. It was dumped with the service role, and the dump was restored in the rehearsal container. The owner confirmed on 2026-12-27 that it is copied to another machine |
| `T2.2` | 2026-12-27 | Trial run with v2.4.0: exit status 0, `No findings`, 269,524 rows added with the same number per type as the rehearsal, rolled back, 6.0 s. The identity database had no identity or allocator afterwards. The owner approved the run with `--execute` |
| `T2.2` run | 2026-12-27 18:55 | After a new check that the identity database and the hash of S were unchanged: exit status 0, `No findings`, 269,524 rows added, `Committed.`, 6.2 s |
| `T2.3` | 2026-12-27 | Exit status 0, `No findings`, 0 rows added and 269,524 skipped |

**Completion evidence:** the output says `Committed.`, and the trial afterwards adds nothing.

### Area 3: Check the result and pass gate 6

**Objective:** SEAD and SIMS agree, the freeze has ended, and gate 6 is recorded.

**Affected files:** `freeze/end_staging.csv` `NEW`, [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md), [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md), [BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), the [proposals index](../../README.md) and this plan.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Check the result (`VM-11`).
  * **Target:** S and the real identity database, both read-only.
  * **Implementation:**
    1. Run the coverage check on S (`V-7`).
    2. Run `V-6`.
    3. Run `V-4` for staging. Keep the CSV file.
  * **Constraints:** On a finding, do not end the freeze and do not repair by hand. If the registered values are wrong, the owner can have the dump from `T2.1` restored with `scripts/restore_identity_schema.sh --replace`. That is safe only while nothing else has been written to the identity database since the dump. Otherwise follow "Restoring an older backup" in `docs/SIMS/OPERATIONS.md`.
  * **Validation:** `V-4`, `V-6`, `V-7`.
* [x] `T3.2` **Change:** End the freeze.
  * **Target:** people who write change requests, and `sead_change_control` pull request #429.
  * **Implementation:** With the owner's approval of the text:
    1. Announce that the freeze has ended, with date and time. From now on, only change requests that use SIMS-issued IDs and UUIDs may insert tracked rows.
    2. Say that the real service can now issue IDs for the types that its policy already allows, as recorded in `T1.2`. Until gate 7, use a copy of the identity database for trials, and deliver nothing.
    3. Comment on #429 that gate 6 has passed and that the change needs a `unit_id` and `unit_uuid` from SIMS. Leave it a draft, because SIMS does not allocate units until gate 7.
  * **Validation:** `V-8`.
* [x] `T3.3` **Change:** Record the result.
  * **Target and implementation:**
    * Cutover proposal: fill in the gate 6 `Result` cell as "Passed YYYY-MM-DD, <owner>", and update the gate list in Status.
    * Phase plan: Current Position, the Readiness of phase 6 and Final Recommendation.
    * Backfill proposal: Status, and the statements in Current Behavior that the run has changed.
    * Proposals index: the status in the rows of these two proposals.
    * This plan: the results, acceptance criteria, Progress Tracker and Definition Of Done.
    * Tell the owner that the snapshot of staging from before `CR_s` is no longer needed for the cutover. The owner decides when to delete it.
  * **Constraints:** The owner of gate 6, Roger Mähler, decides that the gate has passed. Ask before committing or opening a pull request.
  * **Validation:** `V-8`.

#### Results of Area 3

| Task | Date | Result |
|---|---|---|
| `T3.1` | 2026-12-27 | Coverage check with the read-only role: exit status 0, `No findings`, no `sims_only` line. 269,524 identities `materialized` by `sead-backfill`, with as many distinct UUIDs; 71 allocators, 0 not above the highest ID; 0 sequences on tracked tables. [`end_staging.csv`](freeze/end_staging.csv) equals the start state (71 tables, 269,524 rows), and S has the hash in `STARTING_POINT.md` |
| `T3.2` | 2026-12-27 | Roger Mähler sent the announcement that the freeze has ended. A [comment on #429](https://github.com/humlab-sead/sead_change_control/pull/429#issuecomment-8131900650) says that gate 6 has passed and that the change still needs a `unit_id` and `unit_uuid` from SIMS. The pull request stays a draft |
| `T3.3` | 2026-12-27 | Gate 6 passed, decided by Roger Mähler. Recorded in the cutover, phase plan, backfill and summary documents and the proposals index |

**Completion evidence:** `V-4`, `V-6` and `V-7` pass, and the gate 6 result is recorded.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH6-AC-1` | `T1.3`, `T2.2`, `T2.3`, `T3.1` | `V-3`, `V-5`, `V-6`, `V-7` | Coverage finds no missing identity or UUID mismatch; all identities from the backfill are `materialized`, and their number equals the rows in the CSV file |
| `PH6-AC-2` | `T1.3`, `T2.2`, `T3.1` | `V-3`, `V-6`, `V-7` | 71 allocators, none at or below the highest ID; no tracked table owns a sequence |
| `PH6-AC-3` | `T3.1` | `V-7` | Exit status 0, and no `sims_only` line |
| `PH6-AC-4` | `T2.1`, `T3.1` | `V-4` | Staging equals its start state before and after the run |
| `PH6-AC-5` | `T1.1` | `V-1` | The entity set is current |

`V-4`, `V-6` and `V-7` cover `VM-11`, and `V-1` covers `VM-17`. `T1.2`, `T3.2` and `T3.3` cover no criterion by themselves; `V-2` and `V-8` check them.

## Validation And Testing

No code changes, so there are no new automated tests. The backfill's own tests belong to phase 3.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | The entity set (`VM-17`) | The commands below | `PH6-AC-5` | `cmp` prints nothing, and `Entity set is current`. `T1.1` says what to do with a difference | Pass on 2026-12-27 with S, v2.4.0 and model 2.12.2 on `main` |
| `V-2` | Contents and structure of the identity database | The query and the comparison below | Precondition | 14 scripts, 3 scopes and 0 in the other columns, or an explanation that the owner accepts. No difference in structure | Pass on 2026-12-27, contents and structure |
| `V-3` | Rehearsal on copies | The commands below | `PH6-AC-1`, `PH6-AC-2` | Trial and real run: exit status 0, `No findings`, the same totals. Second trial: 0 rows added. Coverage: exit status 0 | Pass on 2026-12-27 with a build that includes `CR_s`, a copy of the identity database and v2.4.0 |
| `V-4` | The freeze (`VM-11`) | The commands below | `PH6-AC-4` | No output from `diff`. The hash equals the recorded one | Pass on 2026-12-27, before and after the run |
| `V-5` | The real run | `uv run python -m src.scripts.backfill_identities`, first without and then with `--execute`; `echo $?` after each | `PH6-AC-1`, `PH6-AC-2` | Exit status 0 and `No findings`. The trial ends with `rolled back`, the real run with `Committed.` The total equals the sum from `V-4` | Pass on 2026-12-27: 269,524 rows, `Committed.` |
| `V-6` | States, allocators and sequences (`VM-11`) | The queries below | `PH6-AC-1`, `PH6-AC-2` | One row `materialized,sead-backfill` with the number of rows in S; 71 allocators, 0 not above; 0 sequences | Pass on 2026-12-27 on the real databases |
| `V-7` | Coverage check (`VM-11`) | `uv run python -m src.scripts.check_identity_coverage`; `echo $?`. With SEAD set to S, and the read-only role | `PH6-AC-1`, `PH6-AC-2`, `PH6-AC-3` | `No findings`, exit status 0 and no `info sims_only` line | Pass on 2026-12-27 on the real databases |
| `V-8` | Records | From the repository root: `lychee --offline --no-progress --root-dir . docs/proposals/README.md docs/proposals/done/CUTOVER_AND_DEPLOYMENT/*.md`. Review that the results have dates and an owner, and no address, port or user name of a real server | Phase output | 0 errors; the record is complete | Pass on 2026-12-27 |

### Setup

Work in a new folder, so that no local `.env` file supplies another database. Do not put it in `/tmp`, which has little free space on the server. Passwords come from `~/.pgpass`, which needs an entry for each role used, also for `sead_authority` on the identity database.

```bash
work=$(mktemp -d "$HOME/phase6.XXXXXX"); chmod 700 "$work"
git clone -q --branch v2.4.0 https://github.com/humlab-sead/sead_authority_service.git "$work/authority"
cd "$work/authority" && uv sync -q && ls src/identity_backfill/entity_set.yml
```

Connections for the backfill and the coverage check. Set all of them, in the same shell as the command:

```bash
export CONFIG_FILE=config/config.yml ENV_FILE=/dev/null
export SEAD_AUTHORITY_OPTIONS_DATABASE_HOST=<host> SEAD_AUTHORITY_OPTIONS_DATABASE_PORT=<port>
export SEAD_AUTHORITY_OPTIONS_DATABASE_DBNAME=<SEAD database> SEAD_AUTHORITY_OPTIONS_DATABASE_USER=<role>
export SEAD_AUTHORITY_OPTIONS_DATABASE_PASSWORD=
export SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_HOST=<host> SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PORT=<port>
export SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_DBNAME=<identity database> SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER=sead_authority
export SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PASSWORD=
```

For `psql` and `pg_dump`, set `PGHOST`, `PGPORT`, `PGUSER` and `PGDATABASE` to the database named in each check.

**`V-1`,** from the `sead_shape_shifter` root, with `PG*` set to S and the read-only role:

```bash
git fetch -q origin
git show origin/main:resources/target_models/sead_standard_model.yml > "$work/model.yml"
git show origin/main:docs/sead/columns.csv > "$work/columns.csv"
psql -X -w -q --csv -P null=NULL -v ON_ERROR_STOP=1 -f docs/sead/columns.sql -o "$work/columns_s.csv"
cmp "$work/columns.csv" "$work/columns_s.csv"
make -C "$work/authority" check-identity-entity-set TARGET_MODEL="$work/model.yml" SEAD_COLUMNS="$work/columns_s.csv"
```

**`V-2`,** contents, with `PG*` set to the identity database. It only reads:

```bash
PGOPTIONS='-c default_transaction_read_only=on' psql -X -w --csv -v ON_ERROR_STOP=1 <<'SQL'
select name from sead_identity.schema_migrations order by 1;
select (select count(*) from sead_identity.source_scopes) as scopes,
       (select count(*) from sead_identity.submissions) as submissions,
       (select count(*) from sead_identity.source_identities) as source_identities,
       (select count(*) from sead_identity.binding_sets) as binding_sets,
       (select count(*) from sead_identity.bindings) as bindings,
       (select count(*) from sead_identity.internal_id_allocators) as allocators,
       (select count(*) from sead_identity.tracked_identities) as identities;
select entity_type, lifecycle_state, created_by, count(*) as identities, min(aggregate_id) as lowest_id, max(aggregate_id) as highest_id
from sead_identity.tracked_identities group by 1, 2, 3 order by 1, 2, 3;
SQL
```

**`V-3`,** the copies. The roles come from the servers that hold S and the identity database. The empty `sead_staging` is needed by a change in the build. If that is one server, dump them once. The only expected errors are roles that already exist.

```bash
podman run --rm -d --name sead-cutover-phase6 -e POSTGRES_HOST_AUTH_METHOD=trust \
  -p 127.0.0.1:55453:5432 docker.io/postgis/postgis:18-3.6
pg_dumpall -h <host> -p <port> -U <read-only role> -w --roles-only --no-role-passwords > "$work/roles.sql"
psql -X -h 127.0.0.1 -p 55453 -U postgres -f "$work/roles.sql"

# A build that includes CR_s, from a new clone of sead_change_control main, which holds its release.
# A checkout of the release tag does not work: deploy-staging runs git pull and stops without a message.
git clone -q --branch main https://github.com/humlab-sead/sead_change_control.git "$work/change_control"
cd "$work/change_control"
psql -X -h 127.0.0.1 -p 55453 -U humlab_admin -d postgres -c "create database sead_staging"
./bin/deploy-staging --host 127.0.0.1 --port 55453 --user humlab_admin --create-database --source-type empty \
  --target-db-name sead_staging_phase6 --deploy-to-tag "$TAG"

# The identity database, from $work/authority
cd "$work/authority"
scripts/backup_identity_schema.sh --host <host> --port <port> --user <role> --database <identity database> \
  --output "$work/identity_rehearsal.dump"
createdb -h 127.0.0.1 -p 55453 -U humlab_admin sead_identity_phase6
scripts/restore_identity_schema.sh --file "$work/identity_rehearsal.dump" \
  --host 127.0.0.1 --port 55453 --user humlab_admin --database sead_identity_phase6
```

Then, for the structure in `V-2`, compare the copy with a new install of the release. No output from `diff` means no difference:

```bash
export PGHOST=127.0.0.1 PGPORT=55453 PGUSER=humlab_admin
createdb sead_identity_release && schema/build_identity_sql.sh | psql -X -q -d sead_identity_release
structure() { pg_dump -s -n sead_identity --no-owner --no-acl -d "$1" | grep -vE '^\\(un)?restrict'; }
diff <(structure sead_identity_phase6) <(structure sead_identity_release)
```

Run the backfill and the coverage check with both connections set to `127.0.0.1:55453`, user `humlab_admin` for SEAD and `sead_authority` for the identity copy.

**`V-4`,** from this folder, with `PG*` set to staging and the read-only role. In `T2.1`, write to `$work` instead of `freeze/`.

```bash
psql -X -w -v ON_ERROR_STOP=1 -v tables="$(paste -sd, freeze/tracked_tables.txt)" -f freeze/freeze_state.sql > freeze/end_staging.csv
diff <(grep '^tbl_' freeze/start_staging.csv) <(grep '^tbl_' freeze/end_staging.csv)
grep '^tbl_' freeze/end_staging.csv | awk -F, '{n += $3} END {print NR " tables, " n " rows"}'
```

The hash of the tracked values, in `T2.1`. Run `values_hash`, given under `V-6` of the [phase 5 plan](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md#validation-and-testing), on S, and on the build in the rehearsal. Compare each result with the hash in `STARTING_POINT.md`.

**`V-6`,** on the identity database:

```sql
select lifecycle_state, created_by, count(*) as identities from sead_identity.tracked_identities group by 1, 2;
select count(*) as allocators,
       count(*) filter (where next_internal_id <= (select coalesce(max(aggregate_id), 0) from sead_identity.tracked_identities t
                                                   where t.entity_type = a.entity_type)) as not_above
from sead_identity.internal_id_allocators a;
```

and on S. The result 0 means that no tracked table owns a sequence, so there is no sequence value that an allocator must be above:

```sql
select count(*) as sequences
from pg_class s join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid and d.deptype in ('a', 'i')
where s.relkind = 'S' and d.refobjid in (select to_regclass('public.' || table_name) from public.tbl_tracked_entity_types);
```

## Deliverables

| Deliverable | Target (in this folder unless stated) | Task IDs | Completion evidence |
|---|---|---|---|
| Backfilled identity database | The real identity database | `T2.2` | `V-5`, `V-6`, `V-7` |
| Dump from before the run | Outside the repositories | `T2.1` | Recorded date |
| State at the end of the freeze | `freeze/end_staging.csv` `NEW` | `T3.1` | `V-4` |
| Recorded inputs and results | This plan | `T1.1`, `T1.2`, `T1.3`, `T3.3` | `V-8` |
| Announcement that the freeze has ended | Outside the repositories, and `sead_change_control` #429 | `T3.2` | `V-8` |
| Gate 6 result | [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) | `T3.3` | Dated result with owner |
| Updated plan and proposal | [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md), [BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), [proposals index](../../README.md) | `T3.3` | `V-8` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Check the inputs and rehearse | Done | Release of `CR_s` (phase 5) | Completed 2026-12-27. The container, dump and role files are removed (`T1.3` step 5). Repeat `V-1` if the target model on `main` changes before the run |
| Area 2: Run the backfill | Done | Area 1; gate 5 | Backfill committed on 2026-12-27. The copy of the dump on another machine was confirmed the same day (`T2.1`) |
| Area 3: Check the result and pass gate 6 | Done | Area 2 | Gate 6 passed on 2026-12-27 (`T3.1`, `T3.3`). The end of the freeze was announced the same day (`T3.2`) |

## Definition Of Done

* [x] `PH6-AC-1` to `PH6-AC-5` have the evidence listed in Acceptance-Criteria Coverage.
* [x] `V-1` to `V-8` pass, with their dates recorded in this plan.
* [x] Gate 5 was recorded as passed before `T2.1`, and the owner approved the real run.
* [x] The rehearsal used the same release, a build that includes `CR_s` and a copy of the real identity database.
* [x] SEAD was not changed, and the rehearsal container, the copies and the role files are removed.
* [x] No address, port, user name or backup setting of a real server is in the repository.
* [x] The gate 6 result is recorded with owner and date, and the freeze has been announced as ended.
* [x] Deviations from this plan are recorded here.

### Deviations

- 2026-12-27: the `V-2` query and the dump for the rehearsal used an administrator role in a session set to read only, because the read-only role has no access to the identity schema.
- 2026-12-27: the copy of the dump from before the run on another machine (`T2.1`) was confirmed after the run, not before it.
- 2026-12-27: gate 6 was recorded before the end of the freeze was announced (`T3.2`).

## Risks And Open Questions

No open question changes the work. What `T1.2` finds in the identity database may need a decision by the owner before `T2.2`.

**Risks:**

- **The service can issue real IDs before gate 7.** The policy allows allocation for eleven types, and the allocators that make it work exist after `T2.2`. IDs issued this way are valid, and at worst leave gaps. No block is added; `T3.2` tells people. Before `T2.2`, such a request fails. It was six types when this was planned; the five taxonomy types were added on the host on 2026-12-21.
- **The start state shows only row counts and highest IDs (`D13`).** An update, or an insert with a lower ID that is matched by a deletion, does not change them. The hash in `V-4` and the coverage check in `V-7` find such a difference in an ID or UUID once `CR_s` is deployed. Before that, `CR_s` finds a changed set of IDs.
- **Another database that should match SIMS is not checked.** The owner said on 2026-12-25 that only staging has to match. A database that does not include `CR_s` keeps other UUIDs until it is built again.
- **A wrong but consistent S is not found here.** The backfill checks S against its preconditions, not whether its content is right. Phase 5 is the last chance to correct an ID or UUID.
- **The run is one-time.** It can be repeated safely until IDs that SIMS has allocated are deployed in SEAD. After that it refuses, and only the coverage check can be used.
