# Task Plan: Cutover Phase 2 — SEAD Prerequisites

## Phase Summary

**Phase:** Phase 2: SEAD Prerequisites, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-2-sead-prerequisites).

**Goal:** Make the database that becomes S contain everything the backfill and lifecycle need from SEAD.

**Status:** Done. Released in `sead_change_control` v1.26.1; gate 2 passed on 2026-12-19 (Roger Mähler). The text below describes the state the plan was made from.

**Readiness:** Validated. The phase plan marked phase 2 ready, and its decisions (`D5`, `D6`, `D14`) are recorded. `sead_change_control` v1.26.0 already delivers the schema and data. The placeholder changes are commented out of the Sqitch plans, and the dump route of `bin/deploy-staging` is repaired, both in the open pull request [sead_change_control#519](https://github.com/humlab-sead/sead_change_control/pull/519). The rehearsal passed on 2026-12-19. What remains is the release and the record of gate 2.

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (`BF`), [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) (`LC`), [project checklist](PROJECT_PROVIDER_SCOPE_CUTOVER.md) (`PS`).

**Constraints:**

- All code changes are in `sead_change_control`. Follow its `AGENTS.md`. Paths below are relative to that repository unless they are links.
- Write only to the disposable server in `T3.1`. Port 9033 on the same machine is the shared staging server: never use it with `bin/deploy-staging` in this phase. Read-only queries there are allowed.
- Do not restore a dump made by `--create-snapshot` in v1.26.0 or earlier. It starts with `DROP DATABASE` for the database it was taken from.
- Ask the user before creating the disposable server, merging pull requests, promoting or releasing.
- UUID defaults stay. Phase 5 drops them.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria:**

1. [x] `PH2-AC-1` (from `BF P-AC-8`) In a build of that release, every table in the entity set has a UUID column with no missing or duplicate value across the set.
2. [x] `PH2-AC-2` (from `BF P-AC-8`) The same build has no site in `4235–5531` and no default or sequence on any tracked ID column.
3. [x] `PH2-AC-3` (from `PS P-AC-2`) Each project that phase 1 lists has a provider row whose code matches its registry entry, and #484 and #485 are closed.
4. [x] `PH2-AC-4` (from `CUT P-AC-1`) The `isotope` placeholder changes are not in the Sqitch plan.
5. [x] `PH2-AC-5` (from `CUT P-AC-1`) In a build of that release, the six historical submissions exist and every dataset has a submission.
6. [x] `PH2-AC-6` (from `LC P-AC-7`) In a build of that release, `tbl_submission_tracked_entities` exists with a foreign key to `tbl_submissions` and a unique `entity_uuid`.
7. [x] `PH2-AC-7` (from `LC P-AC-9`) In the same build, `tbl_tracked_entity_types` has one row for each entity in the entity set, naming a table and UUID column that exist.
8. [x] `PH2-AC-8` (from `CUT P-AC-1`) A dump taken partway through the plan restores with `bin/deploy-staging --source-type dump` into the named database without changing the database it was taken from, and a later deploy applies only the changes that the dump does not already record.

"That release" is the `sead_change_control` release that `T4.1` produces.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_change_control`: branch `dev` at `96a5eda`, level with `origin/dev`; latest release v1.26.0. Two unrelated local changes (`src/site_name_normalize.sql`, `src/site_raa_reconciliation.xlsx`) were not considered.
- `sead_shape_shifter`: branch `dev` at `dd575262`, clean.
- `sead_staging` on port 9033 was read with the read-only role. Nothing was written, and no dump was restored.

| Evidence | Finding | Planning implication |
|---|---|---|
| `sead_staging`, table `sqitch.changes` | Built on 2026-12-19 with 165 changes, including `@2026.12`. All 165 script hashes equal the deploy files on `dev`. The phase plan still says that staging was not rebuilt from v1.26.0. | It serves as a baseline for a v1.26.0 build. The final checks still use a new build. `T4.2` corrects the phase plan. |
| `sead_model/deploy/20261219_DML_ADD_UUID_COLUMNS.sql` | Adds the missing UUID columns, renames two, and restores ID sequences on the four child tables in the phase focus, plus `tbl_value_type_items`. | No schema work remains. |
| `V-3` run on `sead_staging` | The database conditions of `PH2-AC-1`, `-2`, `-5`, `-6` and `-7` hold. | Repeat on the build in `T3.2`. |
| `tbl_tracked_entity_types` compared with the [target model](../../../../resources/target_models/sead_standard_model.yml) 2.11.5 | 71 entities in both, with the same tables. | `PH2-AC-7` needs no change. |
| [Provider registry](../../../../deployment/container/resources/data-providers/) compared with `tbl_data_providers` | Every registry code has a row. #484 and #485 are closed. | `PH2-AC-3` needs no change. |
| `isotope/sqitch.plan`, `archaeobotany/sqitch.plan`, `dendrochronology/sqitch.plan` | Seven pending changes after `@2026.12` had empty templates as deploy files: the three Glykou changes and the Strucke pilot, the Arbodat pilot, and the Lund archaeological data and the Gothenburg and Stockholm living trees. None is deployed on `sead_staging`. | Comment them out (`T1.1`), as `utility/sqitch.plan` already does for a pending change. |
| `isotope/{deploy,revert,verify}/` | The radiocarbon files are named `…RADIOCARBON_COMMIT..sql`, with two dots. The plan name ends without a dot. | Sqitch would not find them if the line were restored. Each export is added later as a new change, so the files are left as they are. |
| `bin/deploy-staging::create_snapshot` | Runs `pg_dump -C -c --if-exists`. The same options on `sead_staging` (schema only, to a file) gave `DROP DATABASE IF EXISTS sead_staging`, `CREATE DATABASE` and `\connect sead_staging`. The script exits with 64 even when the snapshot succeeds. | Fault 1: a restore replaces the source database and leaves the target empty. Fixed in `T2.1`. |
| `bin/deploy-staging::setup_target` | For a dump, it drops schema `public` in the new database before the restore. A plain dump from `pg_dump` 18.7 says `-- *not* creating schema, since initdb creates it`, then uses `public`. The default starting point, from `pg_dump` 11.5, does contain `CREATE SCHEMA public;`. | Fault 2: removing `-C -c` alone is not enough, because the restore would stop at the first use of `public`. Both kinds of dump must work. Fixed in `T2.2`. |
| `bin/deploy-staging::deployed_tags` | `echo $output` is not quoted, so the status becomes one line and `grep "^# +@"` never matches. Run on a sample status, the expression returned nothing; with quotes it returned both tags. | Fault 3: the script never skips a deployed tag. Fixed in `T2.3`. |
| Sqitch 1.6.1, `App/Sqitch/Engine.pm` | `deploy --to` a tag before the current change fails with "Cannot deploy to an earlier change". | With fault 3, a deploy on a restored dump stops at the first old tag. `--deploy-from-tag` is refused for `--source-type dump`, so it is no way around this. |
| All `sqitch.plan` files | Between `@2026.10` and `@2026.12` there is exactly one change: `sead_model:20261219_DML_ADD_UUID_COLUMNS`. | A dump at `@2026.10` followed by a deploy to `@2026.12` tests `PH2-AC-8` without a test change. |
| `bin/deploy-staging`, main section | Runs `git pull` under `set -e`, with output hidden. | Run it from a pushed branch with an upstream, or it exits without a message. Record the commit before and after. |
| `docs/proposals/done/REALIGN_BUGS_SITE_IDS/data/PHASE_3_VALIDATION.md` | An earlier test used a disposable Podman container from `docker.io/postgis/postgis:18-3.6`. The image is present locally. | Reuse it. That test did not build through Sqitch, so a full build in a container is new. |
| `sead_change_control` pull request #464 | Open, by another contributor. It renames the radiocarbon files and edits the same parts of `bin/deploy-staging`. `dev` already has its plan fixes and an exit status check. | It will conflict with this work. See Risks. |

## Scope

**In scope:**

- commenting out the seven placeholder changes
- the three faults in the dump route of `bin/deploy-staging`, with tests and documentation
- rehearsal of a build from empty, and of a dump taken partway through the plan
- the release, and recording the result of gate 2 and of `D14`

**Out of scope:**

- creating S, dropping UUID defaults, resetting sequences, and changing staging or production (phase 5)
- deploying the site realignment on an existing database: S is built from empty (`D5`)
- deleting the SQL files of the placeholder changes, or closing their issues
- `public_uuid` in the target model and a refresh of [columns.csv](../../../sead/columns.csv) (phase 3, `D10`)
- unique constraints on the four older UUID columns that lack one; `PH2-AC-1` is about values, and the backfill checks them again
- other cleanup of `bin/deploy-staging`

**Affected behavior:** `bin/deploy-staging` is used for every staging build. Builds from `empty`, from `db` and from the default starting point must keep working.

## Work Breakdown

### Area 1: Comment out the placeholder changes

**Objective:** No Sqitch plan has a placeholder change.

**Affected code:** `isotope/sqitch.plan`, `archaeobotany/sqitch.plan`, `dendrochronology/sqitch.plan`.

**Dependencies:** none.

**Tasks:**

* [x] `T1.1` **Change:** Comment out the seven placeholder changes.
  * **Target:** the lines after `# NOTE! Pending not-ready to be released follows` in the three plans.
  * **Current → required:** seven pending template changes → the same lines, starting with `# `. Sqitch ignores them, and `bin/tag-projects` cannot release them with the next tag. Released changes, tags and their order are unchanged.
  * **Constraints:** Keep the SQL files and leave the issues open. Each export is added after gate 6 as a new change request, as the cutover proposal decides; do not restore these lines for that.
  * **Result:** 2026-12-19: done in the working tree on request of Roger Mähler, who chose commenting out over removal. Committed as `8a99ef6`.
  * **Validation:** `V-1`.

**Completion evidence:** `V-1` passes.

### Area 2: Repair the dump route of `bin/deploy-staging`

**Objective:** A snapshot restores into the named database only, and a deploy on top of it skips what it already records.

**Affected code:** `bin/deploy-staging` (`create_snapshot`, `setup_target`, `deployed_tags` and the snapshot branch at the end); `bin/deploy-staging.md`; `tests/test_deploy_staging.py` `NEW`.

**Dependencies:** none.

**Tasks:**

* [x] `T2.1` **Change:** Make a snapshot independent of the database name.
  * **Target:** `bin/deploy-staging::create_snapshot` and the `g_create_snapshot` branch.
  * **Current → required:** `pg_dump -C -c --if-exists …` and exit status 64 → a plain-format `pg_dump` without `-C`, `-c` and `--if-exists`, and exit status 0 on success.
  * **Implementation:** Change both the dry-run line and the real command. Keep the output name `./starting_point/<database>_<YYYYMMDD>.sql.gz` and the full content: all schemas, including `sqitch`, with owners and grants.
  * **Constraints:** A failed `pg_dump` must still give a nonzero exit status and no `.gz` file.
  * **Validation:** `V-2`, `V-6`.
* [x] `T2.2` **Change:** Restore both old and new dumps safely.
  * **Target:** `bin/deploy-staging::setup_target`, the `dump` branch.
  * **Current → required:** always drops `public` and runs any dump → refuses a dump that names its own database, and drops `public` only when the dump creates it.
  * **Implementation:**
    1. At the start of `setup_target`, before an existing target is renamed or dropped, read the first 100 lines of the dump. If a line starts with `DROP DATABASE`, `CREATE DATABASE` or `\connect`, print an error that tells the user to make a new snapshot, and exit with 64.
    2. Run `drop schema if exists public;` only if the dump has a line equal to `CREATE SCHEMA public;`.
  * **Constraints:** `starting_point/sead_master_9_public.sql.gz` must restore as before. Keep applying `starting_point/role_permissions.sql.gz` after the restore.
  * **Validation:** `V-2`, `V-6`.
* [x] `T2.3` **Change:** Detect deployed tags.
  * **Target:** `bin/deploy-staging::deployed_tags`.
  * **Current → required:** always returns an empty list → returns every tag in the Sqitch status.
  * **Implementation:** Quote the variable: `echo "$output"`. Keep returning the tags on one line separated by spaces, because `deploy_to_tag` reads them that way.
  * **Constraints:** A skipped tag no longer runs its deploy hooks. That is intended: they prepare files for changes that are already deployed.
  * **Validation:** `V-2`, `V-7`.
* [x] `T2.4` **Change:** Test the three fixes without a database.
  * **Target:** `tests/test_deploy_staging.py` `NEW`, in `unittest` style like `tests/test_check_bugs_ledger.py`.
  * **Implementation:** Copy `bin/deploy-staging` and `bin/utility.sh` to a temporary folder with a small `projects.txt`, one `sqitch.plan` tagged `@2026.10` and `@2026.12`, and a small `starting_point/role_permissions.sql.gz`. Set `HOME` to the temporary folder. Put stubs for `git`, `psql`, `pg_dump` and `sqitch` first on `PATH`; each writes its arguments to a file, and the `psql` stub prints what the script's "does the database exist" query expects in that case. The plan's second and third lines must name its folder as project and URI, because `verify_project_names` checks them. Cases:
    1. Snapshot: `pg_dump` is called without `-C`, `-c` or `--if-exists`; exit status 0; the `.gz` file exists.
    2. Snapshot with a failing `pg_dump`: nonzero exit status and no `.gz` file.
    3. Dump with `DROP DATABASE`: exit status 64 and no `psql` call that creates, renames or drops a database.
    4. Dump without `CREATE SCHEMA public;`: no `drop schema` call.
    5. Dump with `CREATE SCHEMA public;`: one `drop schema` call before the restore.
    6. Status that lists only `@2026.10`: no `sqitch deploy --to @2026.10`, and one `sqitch deploy --to @2026.12`.
    7. Status `No changes deployed`: both tags are deployed, in order.
  * **Validation:** `V-2`. Cases 1, 3, 4 and 6 must fail on the script before `T2.1` to `T2.3`.
* [x] `T2.5` **Change:** Document the dump route.
  * **Target:** `bin/deploy-staging.md`.
  * **Implementation:** Add an example that creates a snapshot and one that restores it and deploys to a later tag. State that a snapshot holds the whole database with its Sqitch registry, that roles must already exist on the server, that database-level grants are not included, and that snapshots made before this fix are refused.
  * **Validation:** `V-2` (review against the tested behavior).

**Result:** 2026-12-19: committed as `8a99ef6` and `75b064e` on `fix/deploy-staging-dump-route`. Cases 1, 3, 4 and 6 failed before the fixes and all cases pass after them. The new dump check was also run on schema-only dumps of `sead_staging`: it refuses one made with the old options, and accepts one made with the new options and the default starting point.

Deviation from `T2.2`: the script also refuses a dump file that is missing or damaged, before it changes anything. Before, it renamed an existing target, created an empty database and reported success. `T2.4` has three more cases: this one, the snapshot dry run, and a dump with Windows line endings.

**Completion evidence:** `V-2` passes, and the named cases failed before the fixes.

### Area 3: Rehearse on a disposable server

**Objective:** The release candidate meets the database criteria, and the starting point check passes.

**Affected code:** none. If a fault is found, fix it in Area 1 or 2 and repeat this area.

**Dependencies:** Areas 1 and 2, committed on a pushed branch that has an upstream.

**Tasks:**

* [x] `T3.1` **Change:** Create the disposable server, with the user's approval of its name, port and writes.
  * **Target:** container `sead-cutover-phase2`, `127.0.0.1:55450`.
  * **Implementation:** Run from the `sead_change_control` root. `tmp/` is git-ignored.

    ```bash
    podman run --rm -d --name sead-cutover-phase2 -e POSTGRES_HOST_AUTH_METHOD=trust \
      -p 127.0.0.1:55450:5432 docker.io/postgis/postgis:18-3.6
    mkdir -p tmp
    pg_dumpall -h 127.0.0.1 -p 9033 -U sead_ro -w --roles-only --no-role-passwords > tmp/phase2_roles.sql
    psql -X -h 127.0.0.1 -p 55450 -U postgres -f tmp/phase2_roles.sql
    psql -X -h 127.0.0.1 -p 55450 -U humlab_admin -d postgres -c "create database sead_staging"
    ```

    The only expected error is that role `postgres` already exists. The empty `sead_staging` is needed because `security:20190622_DDL_FACET_USERS` grants access to a database of that name. Database names must start with `sead_staging`, because several `facet` changes refuse any other name.
  * **Constraints:** Keep the port on `127.0.0.1`: the server accepts connections without a password. If the port is in use, choose another free one and use it everywhere below.
  * **Validation:** `V-3` to `V-7` run on this server.
* [x] `T3.2` **Change:** Build the release candidate from empty (`VM-2`).
  * **Target:** database `sead_staging_phase2_build`.
  * **Implementation:** Record `git rev-parse HEAD` before and after.

    ```bash
    ./bin/deploy-staging --host 127.0.0.1 --port 55450 --user humlab_admin --create-database --source-type empty \
      --target-db-name sead_staging_phase2_build --deploy-to-tag @2026.12 --on-conflict drop 2>&1 | tee tmp/phase2_build.log
    ```

  * **Constraints:** If the build fails because of the container and not because of a change in this plan, stop and report. Do not move the rehearsal to port 9033.
  * **Validation:** `V-3`, `V-4`, `V-5`.
* [x] `T3.3` **Change:** Run the starting point check (`VM-18`, `D14`).
  * **Target:** databases `sead_staging_phase2_partway` (source), `sead_staging_phase2_copy` and `sead_staging_phase2_later`.
  * **Implementation:**
    1. Build `sead_staging_phase2_partway` with the `T3.2` command, changing the database name and using `--deploy-to-tag @2026.10`. Expect 164 changes.
    2. Record the source database as in `V-6`.
    3. Create the snapshot:

       ```bash
       ./bin/deploy-staging --host 127.0.0.1 --port 55450 --user humlab_admin --create-snapshot --source sead_staging_phase2_partway
       ```

    4. Restore it without deploying, for the comparison in `V-6`. Replace `<date>` with the date in the file name:

       ```bash
       ./bin/deploy-staging --host 127.0.0.1 --port 55450 --user humlab_admin --create-database --source-type dump \
         --source ./starting_point/sead_staging_phase2_partway_<date>.sql.gz --target-db-name sead_staging_phase2_copy --deploy-starting-point
       ```

    5. Restore it under another name and deploy the later change in one run:

       ```bash
       ./bin/deploy-staging --host 127.0.0.1 --port 55450 --user humlab_admin --create-database --source-type dump \
         --source ./starting_point/sead_staging_phase2_partway_<date>.sql.gz --target-db-name sead_staging_phase2_later \
         --deploy-to-tag @2026.12 2>&1 | tee tmp/phase2_later.log
       ```

  * **Constraints:** `starting_point/*.sql.gz` is not git-ignored. Do not commit the snapshot.
  * **Validation:** `V-6`, `V-7`.
* [x] `T3.4` **Change:** Record the results, then remove the rehearsal.
  * **Target:** the Baseline column of `V-1` to `V-7` in this plan; the container; `starting_point/sead_staging_phase2_partway_<date>.sql.gz`.
  * **Implementation:** Write the date, commit and result of each check. Then, after the user agrees that nothing more is needed, run `podman stop sead-cutover-phase2` (`--rm` deletes it) and delete the snapshot and `tmp/phase2_*`.
  * **Validation:** `V-8`.

**Result:** 2026-12-19, approved by Roger Mähler. All results are on commit `75b064e` of the pushed branch `fix/deploy-staging-dump-route`. Two builds from empty (165 and 164 changes), the snapshot and both restores finished without errors. The container, the snapshot and the temporary files were removed afterwards.

Found during the rehearsal:

- The first build stopped because the container had no `sead_staging` database. The steps above now include it, and the database names have changed to match.
- Restoring the default starting point failed. That file has Windows line endings, which the new check for `CREATE SCHEMA public;` did not match. Fixed in `75b064e` with a test. The repaired script and the v1.26.0 script now give the same schema from that file.
- A restored table can hold its rows in another physical order. `V-6` now compares sorted rows.

**Completion evidence:** `V-3` to `V-7` pass on one recorded commit.

### Area 4: Release and pass gate 2

**Objective:** The release exists and gate 2 is recorded as passed.

**Affected code:** none in `sead_change_control` beyond Areas 1 and 2. In `sead_shape_shifter`: [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md), [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) and this plan.

**Dependencies:** Area 3.

**Tasks:**

* [x] `T4.1` **Change:** Release Areas 1 and 2.
  * **Target:** `sead_change_control`, `dev` → `staging` → `main`.
  * **Implementation:** Open the change pull request with `bin/workflow/create_change_pr.py` and `--no-merge`. After review, merge, then promote as described in `.github/instructions/features/deployment-release.instructions.md`, with the `T3.2` result as the deployment evidence. A push to `main` runs the release workflow. Use commit type `fix` for `bin/deploy-staging`, so that a version is released.
  * **Constraints:** Each merge needs the user's approval. Do not add a Sqitch tag: the plans up to `@2026.12` do not change, so S is built with `--deploy-to-tag @2026.12`.
  * **Validation:** `V-9`.
  * **Result:** 2026-12-19, merges approved by Roger Mähler: [#519](https://github.com/humlab-sead/sead_change_control/pull/519) into `dev`, [#520](https://github.com/humlab-sead/sead_change_control/pull/520) into `staging` and [#521](https://github.com/humlab-sead/sead_change_control/pull/521) into `main`. The release workflow published [v1.26.1](https://github.com/humlab-sead/sead_change_control/releases/tag/v1.26.1).
* [x] `T4.2` **Change:** Record the results in the cutover documents.
  * **Target and implementation:**
    - Cutover proposal: answer the open question on deploy scripts and the Sqitch registry (`D14`) with the result and date, and fill in the gate 2 `Result` cell as "Passed YYYY-MM-DD, <owner>".
    - Phase plan, Current Position: name the release, state that staging was rebuilt with the v1.26.0 changes on 2026-12-19, and correct the statements on the `isotope` placeholders.
    - Phase plan, phase 5: change Readiness to "Ready for a task plan", and name the snapshot and restore commands from `T3.3` in its handoff.
    - This plan: acceptance criteria, Progress Tracker and Definition Of Done.
  * **Constraints:** The owner of gate 2, Roger Mähler, decides that the gate has passed.
  * **Validation:** `V-8`.
  * **Result:** 2026-12-19: Roger Mähler decided that gate 2 has passed. The cutover proposal, the phase plan, the [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (Current Behavior) and this plan are updated.

**Completion evidence:** The release exists, `V-9` shows no difference from the rehearsed commit, and the gate 2 result is recorded.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` | `T3.2`, `T4.1` | `V-3`, `V-9` | 71 UUID columns that are `NOT NULL`; rows, UUIDs and distinct UUIDs are equal in number |
| `PH2-AC-2` | `T3.2`, `T4.1` | `V-3`, `V-9` | 0 sites in the vacated range; 71 ID columns, none with a default or sequence |
| `PH2-AC-3` | `T3.2`, `T4.1` | `V-5`, `V-9` | No registry code without a row; both issues closed |
| `PH2-AC-4` | `T1.1`, `T4.1` | `V-1`, `V-9` | Sqitch lists no placeholder; their lines are comments |
| `PH2-AC-5` | `T3.2`, `T4.1` | `V-3`, `V-9` | 6 submissions; 0 datasets without one |
| `PH2-AC-6` | `T3.2`, `T4.1` | `V-3`, `V-9` | The foreign key and the unique constraint are listed |
| `PH2-AC-7` | `T3.2`, `T4.1` | `V-3`, `V-4`, `V-9` | 71 types, equal to the target model |
| `PH2-AC-8` | `T2.1`–`T2.5`, `T3.1`, `T3.3`, `T3.4`, `T4.1`, `T4.2` | `V-2`, `V-6`, `V-7`, `V-8`, `V-9` | Source unchanged, copy equal to it, one change deployed on top |

## Validation And Testing

Run from the `sead_change_control` root unless stated otherwise. "Staging" in the Baseline column is `sead_staging` on port 9033, read-only, 2026-12-19.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Plans without placeholders (`VM-3`) | `grep -nE '^2[0-9]+_.*(GLYKOU\|STRUCKE\|ARBODAT_PILOT\|LUND_ARCHAELOGICAL\|GBG_STH)' */sqitch.plan`; `sqitch plan -C <project>` for `isotope`, `archaeobotany` and `dendrochronology`; `git diff -- '*/sqitch.plan'` | `PH2-AC-4` | No match; all three plans parse and end with a change tagged `@2026.12`; the diff only adds `# ` to seven lines | Pass on 2026-12-19, commit `75b064e` |
| `V-2` | Tests and script checks | `uvx pytest -q tests`; `shellcheck -S error bin/deploy-staging`; read `bin/deploy-staging.md` against the test cases | `PH2-AC-8`, existing behavior | All pass; no finding | Pass on 2026-12-19, commit `75b064e`: 26 tests, of which 10 are new; no shellcheck error. Before the fixes: 16 tests passed |
| `V-3` | Database conditions (`VM-2`) | The query below on `sead_staging_phase2_build` | `PH2-AC-1`, `-2`, `-5`, `-6`, `-7` | The values in the query comments | Pass on 2026-12-19, commit `75b064e`: 71 and 71; 269,524 rows with as many distinct UUIDs; 71, 0 and 0; 0 sites; 6 and 0; both constraints; 4. Same values on staging |
| `V-4` | Entity set against the target model (`VM-2`) | The script below, from the `sead_shape_shifter` root | `PH2-AC-7` | `entity set equal` | Pass on 2026-12-19, commit `75b064e` |
| `V-5` | Provider rows (`VM-2`) | The comparison below; `gh issue view 484 --json state` and the same for 485 | `PH2-AC-3` | No output from the comparison; both `CLOSED` | Pass on 2026-12-19, commit `75b064e`; both closed |
| `V-6` | Snapshot and restore (`VM-18`) | The comparison below, before the snapshot and after step 5 of `T3.3` | `PH2-AC-8` | The source has the same `oid` and hash before and after; the data of the copy equals the source | Pass on 2026-12-19, commit `75b064e`: source unchanged, row hashes equal |
| `V-7` | Later deploy (`VM-18`) | The query below on `sead_staging_phase2_later`, then `V-3` on the same database | `PH2-AC-8` | One row: `sead_model`, `20261219_DML_ADD_UUID_COLUMNS`. 165 changes in `sqitch.changes`. `V-3` passes. `tmp/phase2_later.log` has no "Cannot deploy" | Pass on 2026-12-19, commit `75b064e`: one change added, 165 in total, `V-3` passes |
| `V-8` | Changed documents | From the `sead_shape_shifter` root: `lychee --offline --no-progress --root-dir . docs/proposals/done/CUTOVER_AND_DEPLOYMENT/*.md`; review that each result is recorded with date and commit | `PH2-AC-8` (`D14` recorded) | 0 errors; results recorded | Links pass on 2026-12-19: 105 OK, 0 errors, 56 excluded. Results not recorded yet |
| `V-9` | The release equals the rehearsed commit | `git diff --stat 75b064e <release tag> -- '*/deploy' '*/sqitch.plan' projects.txt starting_point bin/deploy-staging bin/utility.sh` | All criteria | No output | Pass on 2026-12-19: no output against `v1.26.1` |

**Regression:** `V-3` on a build from `empty` covers the normal route. Test case 5 of `T2.4` covers a dump like the default starting point. `--source-type db` shares only the tag detection, covered by case 6. The Sqitch verify scripts are not used: the one for `20261219_DML_ADD_UUID_COLUMNS` is an empty template.

Set the connection for `V-3` to `V-7`. It uses the disposable server, so a later command without a host cannot reach staging:

```bash
export PGHOST=127.0.0.1 PGPORT=55450 PGUSER=humlab_admin
```

`V-3`: save as `tmp/phase2_checks.sql`, then run `psql -X -v ON_ERROR_STOP=1 -d sead_staging_phase2_build -f tmp/phase2_checks.sql`.

```sql
begin read only;
-- PH2-AC-1, PH2-AC-7: expect 71 | 71
select count(*) as types, count(c.column_name) as uuid_not_null
from tbl_tracked_entity_types t
left join information_schema.columns c
  on c.table_schema = 'public' and c.table_name = t.table_name
 and c.column_name = t.uuid_column_name and c.data_type = 'uuid' and c.is_nullable = 'NO';
-- PH2-AC-1: expect three equal numbers
select format('select count(*) as tracked_rows, count(u) as uuids, count(distinct u) as distinct_uuids from (%s) q',
              string_agg(format('select %I as u from public.%I', uuid_column_name, table_name), ' union all '))
from tbl_tracked_entity_types \gexec
-- PH2-AC-2: expect 71 | 0 | 0
select count(*) as id_columns,
       count(*) filter (where c.column_default is not null or c.is_identity = 'YES') as with_default,
       count(*) filter (where pg_get_serial_sequence('public.' || t.table_name, a.attname) is not null) as with_sequence
from tbl_tracked_entity_types t
join pg_index i on i.indrelid = ('public.' || t.table_name)::regclass and i.indisprimary
join pg_attribute a on a.attrelid = i.indrelid and a.attnum = any (i.indkey)
join information_schema.columns c
  on c.table_schema = 'public' and c.table_name = t.table_name and c.column_name = a.attname;
-- PH2-AC-2: expect 0
select count(*) as sites_at_vacated_ids from tbl_sites where site_id between 4235 and 5531;
-- PH2-AC-5: expect 6 | 0
select (select count(*) from tbl_submissions) as submissions,
       (select count(*) from tbl_datasets where submission_id is null) as datasets_without;
-- PH2-AC-6: expect one foreign key to tbl_submissions and one unique key on entity_uuid
select contype, pg_get_constraintdef(oid) from pg_constraint
where conrelid = 'tbl_submission_tracked_entities'::regclass and contype in ('f', 'u');
-- Focus: expect 4 (child tables whose IDs SEAD assigns)
select count(*) as child_tables_with_id_default from information_schema.columns
where table_schema = 'public' and column_default like 'nextval(%'
  and (table_name, column_name) in (('tbl_analysis_entity_ages', 'analysis_entity_age_id'),
       ('tbl_sample_group_descriptions', 'sample_group_description_id'),
       ('tbl_site_other_records', 'site_other_records_id'), ('tbl_rdb_codes', 'rdb_code_id'));
commit;
```

`V-4`, from the `sead_shape_shifter` root:

```bash
.venv/bin/python - <<'PY' | LC_ALL=C sort | diff - <(psql -X -w -AtF, -d sead_staging_phase2_build -c "select entity_type, table_name from tbl_tracked_entity_types" | LC_ALL=C sort) && echo "entity set equal"
import yaml
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import TargetModel
model = TargetModel.model_validate(yaml.safe_load(open("resources/target_models/sead_standard_model.yml")))
for name, entity in model.entities.items():
    if resolve_effective_identity(entity).identity_tracking in ("tracked", "reconciled") and entity.target_table:
        print(f"{name},{entity.target_table}")
PY
```

`V-5`, from the `sead_shape_shifter` root. It prints registry codes that have no row:

```bash
comm -23 <(sed -n 's/^code: *//p' deployment/container/resources/data-providers/*.yml | sort) \
  <(psql -X -w -At -d sead_staging_phase2_build -c "select data_provider_code from tbl_data_providers" | sort)
```

`V-6`: run the first two commands before step 3 and after step 5 of `T3.3`, and compare. Run the `rows` commands after step 4; the two hashes must be equal. `--restrict-key` makes the output of `pg_dump` repeatable.

```bash
psql -X -At -d postgres -c "select oid from pg_database where datname = 'sead_staging_phase2_partway'"
pg_dump --restrict-key=phase2 -d sead_staging_phase2_partway | sha256sum
rows() {
  pg_dump --restrict-key=phase2 --data-only -d "$1" |
    awk '/^COPY /{t=$2} /^\\\.$/{t=""} !/^--/ && NF {print t"\t"$0}' | LC_ALL=C sort | sha256sum
}
rows sead_staging_phase2_partway
rows sead_staging_phase2_copy
```

`V-7`: changes in `sead_staging_phase2_later` that the source does not record.

```bash
q="select project, change from sqitch.changes"
diff <(psql -X -At -d sead_staging_phase2_partway -c "$q" | sort) <(psql -X -At -d sead_staging_phase2_later -c "$q" | sort)
psql -X -At -d sead_staging_phase2_later -c "select count(*) from sqitch.changes"
```

## Deliverables

| Deliverable | Target (`sead_change_control` unless linked) | Task IDs | Completion evidence |
|---|---|---|---|
| Plans without placeholders | `isotope/sqitch.plan`, `archaeobotany/sqitch.plan`, `dendrochronology/sqitch.plan` | `T1.1` | `V-1` |
| Repaired dump route | `bin/deploy-staging::create_snapshot`, `setup_target`, `deployed_tags` | `T2.1`–`T2.3` | `V-2`, `V-6`, `V-7` |
| Tests | `tests/test_deploy_staging.py` `NEW` | `T2.4` | `V-2` |
| Command reference | `bin/deploy-staging.md` | `T2.5` | `V-2` |
| Rehearsal results | This plan, Baseline column | `T3.1`–`T3.4` | `V-3`–`V-7` with date and commit |
| Change control release | Version set by the release workflow | `T4.1` | `V-9` |
| Gate 2 result and `D14` answer | [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) | `T4.2` | Dated result with owner |
| Updated phase plan | [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) | `T4.2` | Current Position and phase 5 match the result |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Comment out the placeholder changes | Done | None | 2026-12-19, `8a99ef6` |
| Area 2: Repair the dump route | Done | None | 2026-12-19, `8a99ef6` and `75b064e` |
| Area 3: Rehearse on a disposable server | Done | Areas 1 and 2 | Passed 2026-12-19 on `75b064e` |
| Area 4: Release and pass gate 2 | Done | Area 3 | v1.26.1 released and gate 2 passed on 2026-12-19 |

## Definition Of Done

* [x] `PH2-AC-1` to `PH2-AC-8` have the evidence listed in Acceptance-Criteria Coverage.
* [x] `V-1` to `V-9` pass, with date and commit recorded for the rehearsal.
* [x] The new tests failed before the fixes, where `T2.4` says so, and pass after them.
* [x] A build from empty and the default starting point still work.
* [x] No shared database was written, and the disposable server and the snapshot are removed.
* [x] `bin/deploy-staging.md` describes the released behavior.
* [x] The `D14` answer and the gate 2 result are recorded, with owner and date.
* [x] Deviations from this plan are recorded here.

Deviations: the dump check added in `T2.2` is wider than planned (see Area 2), the rehearsal steps changed (see Area 3), and `T4.2` also updated the backfill proposal.

## Risks And Open Questions

No open questions.

**Risks:**

- **Restoring an old snapshot destroys its source database.** Any snapshot made with v1.26.0 or earlier has this fault. The repaired script refuses it, but an older checkout still runs it.
- **Pull request #464 overlapped with Areas 1 and 2.** It is closed (checked 2026-12-19).
