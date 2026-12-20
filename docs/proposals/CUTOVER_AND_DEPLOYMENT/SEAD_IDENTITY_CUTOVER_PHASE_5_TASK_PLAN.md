# Task Plan: Cutover Phase 5 — Starting Point

## Phase Summary

**Phase:** Phase 5: Starting Point, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-5-starting-point).

**Goal:** Create state S, make its dump the new starting point, and give production its values.

**Readiness:** Validated. The phase plan marks phase 5 ready, and `D5`, `D13` and `D14` are recorded.

**Start condition:** Areas 1 to 3 can be done now. Do Area 1 before phase 4 starts: data that only production holds must get into change requests before the freeze. Areas 4 and 5 start only when gate 4 is recorded as passed in the [cutover proposal](SEAD_IDENTITY_CUTOVER.md#proposed-design).

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#starting-state-s) (`BF`). The [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md) supplies the freeze start state.

**Constraints:**

- The UUID defaults are dropped by a Sqitch change. The sequence reset is not in the Sqitch plan; it runs on the finished database.
- Do not generate, change or replace any ID or UUID in S after it is dumped.
- Make and restore dumps with `bin/deploy-staging` from v1.26.1 or later. Older versions can destroy the source database.
- Do not use `--sync-sequences` on S or its copies. It makes the sequence of an empty table return 2.
- The owner of gate 5, Roger Mähler, approves before: the first query on production, creating the disposable server, each write to the staging server, merging, releasing, and each replacement. The owner, or someone they name, runs every command that writes to production. An agent only prepares those commands.
- The repositories are public. Do not write server addresses, ports or user names into them. Keep exported rows outside them: production rows can contain personal data.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria:**

1. [ ] `PH5-AC-1` (from `BF P-AC-8`) No ID or UUID column of the entity set has a default in S.
2. [ ] `PH5-AC-2` (from `BF P-AC-10`) Every sequence of a table outside the entity set returns a next value above the table's highest ID, or 1 for an empty table.
3. [ ] `PH5-AC-3` (from `BF P-AC-9`) Two databases built from the S dump hold the same value in every ID and UUID column of the entity set.
4. [ ] `PH5-AC-4` (from `CUT P-AC-5`) Production holds the same value as S in every ID and UUID column of the entity set.
5. [ ] `PH5-AC-5` (from `CUT P-AC-1`) A later change request deploys on a build from the S dump.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_change_control`: v1.26.1 (`a05f229`). The local checkout was on an older branch with the same deploy script, plans and change requests.
- `sead_authority_service`: `origin/dev` at `d5c7a2f`. The backfill is merged there but not released.
- `sead_shape_shifter`: `dev` at `3d284022`, with uncommitted edits to the phase plan, the backfill proposal and a phase 3 plan. They do not change the phase 5 text.
- The staging server was read with the read-only role. Nothing was written. Production was not queried.

| Evidence | Finding | Planning implication |
|---|---|---|
| `sead_staging`, check query in `T2.3` | All 71 tracked UUID columns have a default. No tracked ID column has one. | `T2.1` drops 71 defaults. |
| Same query, sequences | 128 sequences are owned by a column, none by a tracked table. 47 sequences of empty tables return 2 next: 35 in `public`, 12 in `clearing_house`. Four are behind their data: three in `facet`, one in `clearing_house`. | `PH5-AC-2` covers every table outside the set, so the reset covers all schemas. The backfill checks only `public`. |
| `sead_utility.sync_sequences` | Sets the sequence of an empty table to return 2. | It cannot do the reset. `T2.2` adds a script. |
| `sead_authority_service`: `tests/identity/sql/make_state_s.sql` | Drops the defaults and resets the `public` sequences. A copy of staging prepared with it passed the backfill. | `T2.1` and `T2.2` reuse its logic. The file itself is for test databases. |
| Cutover proposal, Summary; backfill proposal, "Starting state S" | SEAD changes go through Sqitch. Only the sequence reset is exempt. | The defaults are dropped by a change request. S is then built from the phase 2 release plus this change. |
| `bin/deploy-staging` | Deploys by release tag, and needs a Git tag of the same name unless `--ignore-git-tags` is given. No plan has an active change after `@2026.12`. | The change request needs a new release tag. |
| `sead_staging` and `sead_staging_promotion_514`, built separately | Same tables, views, functions, triggers, owners and grants. Same 269,524 tracked IDs, but every UUID that a default generated differs. | A new build loses no objects that staging has. Databases that are not copies of S cannot match SIMS. |
| `pg_dump` of `sead_staging` through `gzip` | 45 MB. The dump took 4 seconds. | It fits in Git, where GitHub refuses files over 100 MB. |
| Contents of such a dump | A dump of a build from empty has only data that the deploy files already contain. A dump of production could have more, including personal data. | Commit only a dump of a build from empty. Never commit one of production. |
| `bin/deploy-staging::DEFAULT_SOURCE_DUMP_FILE` | Names `sead_master_9_public.sql.gz`. | `T4.3` changes it. |
| `bin/deploy-staging`, main section | `--deploy-starting-point` ends before the check that refuses the name `sead_production`. | Always restore under a new name, then swap names. |
| `bin/copy-database` | Its `--allow-production` option sets a variable that is never read, so production is always refused. | Do not use it here. |
| `sead_staging` database grants | `querysead_worker` and `querysead_owner` have `CONNECT`. A dump does not include grants on the database. | `T5.2` and `T5.3` copy them. |
| `subsystem:20261209_DDL_ADD_AUTHORITY_SCHEMA` | The build installs the `authority` schema. | Do not run `authority.sql` on the copies. |
| `rows_only_in_first.sh` (`T1.2`), run between builds | Two equal builds differ only in three tables that store the build time or a log. An older build also differs in child rows whose parent IDs changed. Under 10 seconds. | Usable on production. The known differences are listed in `V-1`. |

## Scope

**In scope:**

- finding data and objects that only production holds
- the change request that drops the defaults, the sequence reset and the checks
- S, its dump, and the dump as the default starting point
- replacing staging, production and every other database that must match SIMS
- recording the result of gate 5

**Out of scope:**

- the backfill, ending the freeze and any write to the identity database (phase 6)
- changing `sync_sequences`, `bin/copy-database` or other tooling faults
- deleting the replaced databases, or the old default starting point
- UUID defaults on tables outside the entity set, which stay

**Affected:** `sead_change_control` (`sead_model/`, `starting_point/`, `bin/deploy-staging`, documentation), this folder, the databases listed in `T1.1` and the services that use them. The target model and [columns.csv](../../sead/columns.csv) do not record defaults, so they do not change.

**Must keep working:** builds from `empty` and from an explicitly named dump; IDs that SEAD assigns in child tables.

## Work Breakdown

Files under `starting_point/` without a repository name are in a new folder beside this plan. Connections, scripts and checks are under Validation And Testing.

### Area 1: Find what only production holds

**Objective:** Nothing of value is lost when production is replaced.

**Affected files:** `starting_point/STARTING_POINT.md` `NEW`, `starting_point/rows_only_in_first.sh` `NEW`, `starting_point/objects.sql` `NEW`.

**Dependencies:** none. Finish before phase 4 starts.

**Tasks:**

* [ ] `T1.1` **Change:** List the databases to replace.
  * **Target:** `starting_point/STARTING_POINT.md` `NEW`.
  * **Implementation:**
    1. Ask the owner which databases must match SIMS, and which services use each one. Start from the staging and production databases recorded in phase 4. Ask specifically about the SEAD database that the Authority Service uses, and the one that Shape Shifter uses.
    2. Record each by public site name and database name, with its services and who can stop them.
    3. For each server, compare with the staging server: the PostgreSQL major version (18 on staging), the available extensions and the roles. Use `V-2`.
  * **Constraints:** A server with an older major version may not accept the dump. Report it to the owner before going on. Create missing roles with the owner's approval.
  * **Validation:** `V-2`.
* [ ] `T1.2` **Change:** Compare production with staging.
  * **Target:** `starting_point/rows_only_in_first.sh` `NEW`, `starting_point/objects.sql` `NEW`, `starting_point/STARTING_POINT.md`.
  * **Implementation:** Save the two files from Validation And Testing and run `V-1`, with production as the first database. Record the counts by table, the extra objects and the extra Sqitch changes. Do the same for every other database in `T1.1` that may hold its own data.
  * **Constraints:** Write the row file outside the repositories, and delete it when `T1.3` is done.
  * **Validation:** `V-1`.
* [ ] `T1.3` **Change:** Decide what to do with each difference.
  * **Target:** `starting_point/STARTING_POINT.md`.
  * **Implementation:** The owner marks each difference as one of:
    - **expected:** staging has the same data in another form, for example after the site realignment. `site_id_map.tsv` in `sead_change_control` maps the old site IDs.
    - **not needed:** it may be lost
    - **keep:** it becomes a change request
  * **Constraints:** Release every "keep" change request before the freeze starts. Tracked rows need fixed IDs and UUIDs in the change request. Afterwards repeat the phase 2 checks, because the release that phase 2 checked has changed. If such data is found after the freeze has started, stop: the owner decides whether to lift it.
  * **Validation:** `V-1`.

**Completion evidence:** Every difference has a decision, and every "keep" item is released.

### Area 2: Prepare the change request and scripts

**Objective:** A build can be turned into state S with one release tag and one script, and checked.

**Affected code:** `sead_change_control`: `sead_model/sqitch.plan`, `sead_model/{deploy,revert,verify}/<date>_DDL_DROP_TRACKED_DEFAULTS.sql` `NEW`, and a tag line in each plan. This folder: `starting_point/reset_sequences.sql`, `starting_point/check_state.sql` and `starting_point/tracked_values.sql`, all `NEW`.

**Dependencies:** none.

**Tasks:**

* [ ] `T2.1` **Change:** Add a change request that drops the defaults.
  * **Target:** `sead_change_control`, project `sead_model`, change `<YYYYMMDD>_DDL_DROP_TRACKED_DEFAULTS` `NEW`.
  * **Current → required:** 71 UUID columns with a default → no ID or UUID column of the entity set has one.
  * **Implementation:** Create an issue, then add the change with `bin/add-change-request --issue-id`. Deploy script, below the standard header:

    ```sql
    begin;

    do $$
    declare
        v_table text;
        v_id text;
        v_uuid text;
    begin
        for v_table, v_id, v_uuid in
            select t.table_name, a.attname, t.uuid_column_name
            from tbl_tracked_entity_types t
            join pg_index i on i.indrelid = format('public.%I', t.table_name)::regclass and i.indisprimary
            join pg_attribute a on a.attrelid = i.indrelid and a.attnum = any (i.indkey)
        loop
            execute format('alter table public.%I alter column %I drop default, alter column %I drop default', v_table, v_id, v_uuid);
        end loop;
    end $$;

    commit;
    ```

    The verify script raises an exception if the first query in `check_state.sql` would count a default. The revert script is a short placeholder.
  * **Constraints:** Do not edit `20261219_DML_ADD_UUID_COLUMNS`. Leave `NOT NULL` and the unique constraints as they are. Check that no other active change after `@2026.12` relies on an ID or UUID default.
  * **Validation:** `V-3`, `V-4`.
* [ ] `T2.2` **Change:** Add the sequence reset.
  * **Target:** `starting_point/reset_sequences.sql` `NEW`.
  * **Implementation:** Save this script. It sets each sequence to return the highest ID plus 1, or 1 for an empty table, in all schemas:

    ```sql
    -- Resets every sequence that is owned by a column of a table outside the entity set.
    -- Run it once, on the finished database, before the dump. It is not part of the Sqitch plan.
    begin;
    do $$
    declare
        v record;
        v_highest bigint;
    begin
        for v in
            select s.oid::regclass as sequence_name, t.oid::regclass as table_name, a.attname as column_name
            from pg_class s
            join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid
                and d.refclassid = 'pg_class'::regclass and d.deptype in ('a', 'i')
            join pg_class t on t.oid = d.refobjid
            join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
            where s.relkind = 'S' and not exists (
                select from public.tbl_tracked_entity_types e where t.oid = format('public.%I', e.table_name)::regclass)
        loop
            execute format('select max(%I) from %s', v.column_name, v.table_name) into v_highest;
            perform setval(v.sequence_name, greatest(coalesce(v_highest, 1), 1), coalesce(v_highest, 0) >= 1);
        end loop;
    end $$;
    commit;
    ```

  * **Validation:** `V-4`.
* [ ] `T2.3` **Change:** Add the check and the value export.
  * **Target:** `starting_point/check_state.sql` `NEW`, `starting_point/tracked_values.sql` `NEW`.
  * **Implementation:** Save the two files from Validation And Testing.
  * **Validation:** `V-4`, `V-6`. On staging today, the check reports 71 UUID defaults and 51 sequences.
* [ ] `T2.4` **Change:** Tag the plans.
  * **Target:** every plan that `bin/tag-projects` tags.
  * **Implementation:** Use the month of the release, but no earlier than `@2027.01`, because `@2026.12` exists. Called `$TAG` below.

    ```bash
    bin/tag-projects --tag "$TAG" --note "Starting point for SIMS-issued identities" --ignore-git
    ```

  * **Validation:** `V-3`.

**Completion evidence:** `V-3` passes on a pushed branch that has an upstream.

### Area 3: Rehearse and release

**Objective:** The whole procedure has worked on a disposable server, and the change request is released.

**Affected code:** none. If a fault is found, fix it in Area 2 and repeat the rehearsal.

**Dependencies:** Area 2.

**Tasks:**

* [ ] `T3.1` **Change:** Create the disposable server, with the owner's approval.
  * **Target:** container `sead-cutover-phase5` on `127.0.0.1:55452`.
  * **Implementation:** From the `sead_change_control` root, as in phase 2. The only expected error is that role `postgres` exists. The empty `sead_staging` is needed by `security:20190622_DDL_FACET_USERS`.

    ```bash
    podman run --rm -d --name sead-cutover-phase5 -e POSTGRES_HOST_AUTH_METHOD=trust \
      -p 127.0.0.1:55452:5432 docker.io/postgis/postgis:18-3.6
    mkdir -p tmp
    until pg_isready -q -h 127.0.0.1 -p 55452; do sleep 1; done
    pg_dumpall -h <staging host> -p <staging port> -U <read-only role> -w --roles-only --no-role-passwords > tmp/phase5_roles.sql
    psql -X -h 127.0.0.1 -p 55452 -U postgres -f tmp/phase5_roles.sql
    psql -X -h 127.0.0.1 -p 55452 -U humlab_admin -d postgres -c "create database sead_staging"
    ```

  * **Constraints:** Keep the port on `127.0.0.1`: the server accepts connections without a password.
  * **Validation:** `V-4` to `V-7` run on this server.
* [ ] `T3.2` **Change:** Rehearse Areas 4 and 5.
  * **Target:** the databases named in `T4.1` to `T5.3`, all on the disposable server.
  * **Implementation:** On the branch:
    1. Do `T4.1` with `--ignore-git-tags`, because the Git tag does not exist yet. A build took about 5 minutes on the staging server.
    2. Do `T4.2`. Do not commit this dump.
    3. Run `V-6` and `V-7` at the same time.
    4. Do `T5.2` on the empty `sead_staging`, including undoing the swap and repeating it.
  * **Constraints:** Use other database names only if these are taken. Names must start with `sead_staging`, because some `facet` changes refuse any other.
  * **Validation:** `V-4`, `V-5`, `V-6`, `V-7`.
* [ ] `T3.3` **Change:** Release the change request.
  * **Target:** `sead_change_control`, `dev` → `staging` → `main`.
  * **Implementation:** Follow `.github/instructions/features/deployment-release.instructions.md`. Open the pull request with `bin/workflow/create_change_pr.py --no-merge`, and use the rehearsal as the deployment result. After the merge into `dev`, create and push the Git tag `$TAG`. Then promote.
  * **Constraints:** If this is released before phase 4 starts, `V-3` of the phase 4 plan lists the change as pending. It inserts no tracked rows, so it may stay.
  * **Validation:** `V-3`, `V-10`.
* [ ] `T3.4` **Change:** Record the rehearsal.
  * **Target:** the Baseline column below.
  * **Implementation:** Write date, commit and result. Keep the container for `T4.2`, but drop its databases and delete the rehearsal dump.
  * **Validation:** `V-10`.

**Completion evidence:** `V-4` to `V-7` pass on one commit, and the release contains it.

### Area 4: Create S and its dump

**Objective:** S exists, is checked, and its dump is the default starting point.

**Affected code:** `sead_change_control`: `starting_point/sead_staging_s_<YYYYMMDD>.sql.gz` `NEW`, `bin/deploy-staging`, `bin/deploy-staging.md`, `docs/OPERATIONS.md`, `README.md`.

**Dependencies:** Areas 1 to 3. Gate 4 recorded as passed.

**Tasks:**

* [ ] `T4.1` **Change:** Build S and reset its sequences.
  * **Target:** database `sead_staging_s` `NEW`, on the staging server.
  * **Implementation:** From a clean `main` checkout of the release. Record `git rev-parse HEAD` before and after.

    ```bash
    ./bin/deploy-staging --host <host> --port <port> --user <user> --create-database --source-type empty \
      --target-db-name sead_staging_s --deploy-to-tag "$TAG" 2>&1 | tee tmp/phase5_build.log
    psql -X -w -h <host> -p <port> -U <user> -d sead_staging_s -v ON_ERROR_STOP=1 -f <this folder>/starting_point/reset_sequences.sql
    ```

  * **Constraints:** Do not write to `sead_staging_s` after `V-4` and `V-5` pass. If it must change, drop it and start again.
  * **Validation:** `V-4`, `V-5`.
* [ ] `T4.2` **Change:** Dump S and prove the dump.
  * **Target:** `sead_change_control`: `starting_point/sead_staging_s_<YYYYMMDD>.sql.gz` `NEW`.
  * **Implementation:**
    1. Create it: `./bin/deploy-staging --host <host> --port <port> --user <user> --create-snapshot --source sead_staging_s`.
    2. Record its SHA-256, the value hash of S (`V-6`) and the commit in `STARTING_POINT.md`.
    3. On the disposable server, do the restore for `V-6` and the later change for `V-7` at the same time.
  * **Constraints:** Never make a second dump to replace a lost one without repeating `V-6` against the recorded hash.
  * **Validation:** `V-6`, `V-7`.
* [ ] `T4.3` **Change:** Make the dump the default starting point, and release it.
  * **Target:** `sead_change_control`: `bin/deploy-staging` (`DEFAULT_SOURCE_DUMP_FILE` and the two places in the usage text that name the old file), `bin/deploy-staging.md`, `docs/OPERATIONS.md`, `README.md`.
  * **Implementation:**
    1. Point the default at the new file. Keep the old file, which `mal/README.md` names.
    2. Change the standard examples from `--source-type empty` to `--source-type dump`.
    3. State in both documents that a build from `empty` or from an older dump gets other UUIDs than SIMS and is only for tests, and that `--sync-sequences` must not be used for a database that will be backfilled.
    4. Release as in `T3.3`, without a new Sqitch tag.
  * **Constraints:** The dump stays in the history of a public repository. Show the owner its size and the finding on its contents before the commit.
  * **Validation:** `V-3`, `V-10`.

**Completion evidence:** `V-4` to `V-7` pass on S and its dump, and the release contains the dump with the recorded SHA-256.

### Area 5: Replace the databases and pass gate 5

**Objective:** Staging, production and every other listed database hold the values of S.

**Affected files:** `starting_point/STARTING_POINT.md`, [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md), [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md), [BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) and this plan.

**Dependencies:** Area 4.

**Tasks:**

* [ ] `T5.1` **Change:** Check that the freeze held.
  * **Target:** staging and production.
  * **Implementation:** Run `V-8` on each database right before it is replaced. After the replacement this can no longer be checked.
  * **Constraints:** On any difference, stop. The owner decides what happens to the rows.
  * **Validation:** `V-8`.
* [ ] `T5.2` **Change:** Replace staging.
  * **Target:** database `sead_staging`.
  * **Implementation:**
    1. Save the grants and settings of the old database: run the query in `V-9` and keep its output.
    2. Restore the dump under a new name, and compare it with S (`V-6`):

       ```bash
       ./bin/deploy-staging --host <host> --port <port> --user <user> --create-database --source-type dump \
         --source ./starting_point/sead_staging_s_<YYYYMMDD>.sql.gz --target-db-name sead_staging_new --deploy-starting-point
       ```

    3. Stop the services, then swap the names. Connect to database `postgres` as an administrator, with `ON_ERROR_STOP=1`:

       ```sql
       alter database sead_staging with allow_connections false;
       select pg_terminate_backend(pid) from pg_stat_activity where datname in ('sead_staging', 'sead_staging_new');
       alter database sead_staging rename to sead_staging_before_s;
       alter database sead_staging_new rename to sead_staging;
       ```

    4. Run the saved grants and settings, then start the services.
  * **Constraints:** To undo, rename both back and set `allow_connections true` on the old one. Keep `sead_staging_before_s` and `sead_staging_s` until gate 6 has passed.
  * **Validation:** `V-6`, `V-9`.
* [ ] `T5.3` **Change:** Replace production, then every other database in `T1.1`.
  * **Target:** the production database, called `sead_production` here. Use the name recorded in `T1.1`.
  * **Implementation:**
    1. Run `bin/backup-database backup sead_production` and keep the backup outside the repositories.
    2. Repeat the steps of `T5.2` with `sead_production_new` and `sead_production_before_s`. Compare with S before the swap.
    3. Do the same for the other databases. They can be restored at the same time when they are on different servers.
  * **Constraints:** Start only after `V-9` has passed on staging. Never give `sead_production` as `--target-db-name`. An agent does not run these commands.
  * **Validation:** `V-6`, `V-9`.
* [ ] `T5.4` **Change:** Record the result.
  * **Target and implementation:**
    - Cutover proposal: the gate 5 `Result` cell, as "Passed YYYY-MM-DD, <owner>"; Current Behavior; and the answer to the open question on data that only production holds.
    - Phase plan: Current Position, and in the phase 6 handoff the release, the dump with its SHA-256, the value hash, and the rule that staging and production may not be rebuilt from `empty`.
    - Backfill proposal, Current Behavior: the state of staging and production.
    - This plan: acceptance criteria, Baseline, Progress Tracker and Definition Of Done.
    - Remove the container and `tmp/phase5_*`.
  * **Constraints:** The owner of gate 5 decides that the gate has passed. Ask before committing.
  * **Validation:** `V-10`.

**Completion evidence:** Every database in `T1.1` has the value hash of S, its services work, and the gate 5 result is recorded.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH5-AC-1` | `T2.1`, `T2.4`, `T3.2`, `T3.3`, `T4.1` | `V-3`, `V-4` | 71 tables, 0 ID defaults, 0 UUID defaults |
| `PH5-AC-2` | `T2.2`, `T2.3`, `T3.2`, `T4.1` | `V-4` | No sequence listed; the backfill preconditions report nothing |
| `PH5-AC-3` | `T2.3`, `T3.1`, `T3.2`, `T4.2`, `T5.2` | `V-6` | The copy on the disposable server and the new staging have the value hash of S |
| `PH5-AC-4` | `T1.1`–`T1.3`, `T5.1`, `T5.3` | `V-1`, `V-2`, `V-6`, `V-8`, `V-9` | Production has the value hash of S |
| `PH5-AC-5` | `T3.2`, `T4.2`, `T4.3` | `V-7` | One change added on top of the dump |

`V-4` is `VM-8` of the phase plan, `V-6` is `VM-9` and `V-7` is `VM-10`. `V-5` and `V-10` support all criteria. `T3.4` and `T5.4` record results.

## Validation And Testing

The "Baseline" column was run on 2026-12-19 on the staging server with the read-only role, unless stated otherwise.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Data and objects that only one database holds | The commands below | `PH5-AC-4` | Every difference has a decision. Always present: `bugs_import.results_chronology_import`, `clearing_house.tbl_clearinghouse_sead_create_view_log`, and rows in `tbl_dataset_submissions` whose `date_submitted` is the build time | Pass between two equal builds: only those three tables, 7 seconds. Production: not run, needs approval |
| `V-2` | Servers | The queries below on each server, compared with the staging server | `PH5-AC-4` | Same major version; no extension or role missing | Staging: PostgreSQL 18.6, 7 extensions. Others: not run, needs approval |
| `V-3` | Change request and release files | `uvx pytest -q tests`; `shellcheck -S error bin/deploy-staging`; `sqitch plan -C sead_model`; on the build, `psql -v ON_ERROR_STOP=1 -f sead_model/verify/<change>.sql`. The script must fail on `sead_staging` | `PH5-AC-1`, existing behavior | All pass; the plan ends with the change and `$TAG` | Tests: 26 passed. `bin/tag-projects` with a new tag works on the v1.26.1 plans, in a temporary copy. The change: not run, new |
| `V-4` | State S (`VM-8`) | `check_state.sql` and the precondition script below | `PH5-AC-1`, `PH5-AC-2` | 71, 0 and 0; no sequence; `0 findings` | Fails as expected on `sead_staging`: 71, 0 and 71; 51 sequences; 106 findings, which are 71 defaults and 35 sequences |
| `V-5` | S has the content of staging | `V-3` and `V-4` of the [phase 2 plan](SEAD_IDENTITY_CUTOVER_PHASE_2_TASK_PLAN.md#validation-and-testing) on S; `rows_only_in_first.sh` in both directions between S and `sead_staging` | All criteria | Phase 2 values; only the three tables in `V-1` and the rows of change requests released since `@2026.12` differ | Not run: S is new |
| `V-6` | Same IDs and UUIDs (`VM-9`) | `values_hash` below, on S and on each copy | `PH5-AC-3`, `PH5-AC-4` | Equal hash and line count | The query is repeatable: two runs on `sead_staging` gave the same hash for 269,524 rows. A separate build gave another hash, as expected |
| `V-7` | Later change request (`VM-10`) | The commands below | `PH5-AC-5` | Exit status 0; exactly one more row in `sqitch.changes` than S has; the log has no `not ok` | Not run: needs a writable server. Phase 2 passed the same route with a dump at `@2026.10` |
| `V-8` | The freeze held | Run `V-2` of the [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md#validation-and-testing) into a new file, then its comparison with `start_staging.csv` or `start_production.csv` | `PH5-AC-4` | No output | Not run: the start state does not exist yet |
| `V-9` | Grants, settings and services after a swap | The queries below give the same lines as before the swap. Open each service in `T1.1` and read one site. `GET /identity/capabilities` on the Authority Service answers | `PH5-AC-4`, existing behavior | Same lines; every service works | The query gives 7 grants and no settings on `sead_staging` |
| `V-10` | Release and records | `sha256sum` of the dump in the release tag equals the record; `lychee --offline --no-progress --root-dir . docs/proposals/CUTOVER_AND_DEPLOYMENT/*.md docs/proposals/CUTOVER_AND_DEPLOYMENT/starting_point/*.md` from the `sead_shape_shifter` root; review the record for addresses, ports, user names and row contents | All criteria | Equal; 0 errors; none found | Links pass before this plan was added: 131 OK, 0 errors |

Passwords come from `~/.pgpass`. Run the commands from this folder unless stated otherwise. Connections are written as `psql` connection strings:

```bash
export STAGING="host=<host> port=<port> user=<read-only role> dbname=sead_staging"
export PRODUCTION="host=<host> port=<port> user=<read-only role> dbname=<production database>"
```

`V-1`. The last command lists changes that production has and staging lacks:

```bash
mkdir -p ~/phase5 && chmod 700 ~/phase5
bash starting_point/rows_only_in_first.sh "$PRODUCTION" "$STAGING" ~/phase5/rows.txt
diff <(psql -X -w "$PRODUCTION" -f starting_point/objects.sql) <(psql -X -w "$STAGING" -f starting_point/objects.sql) | grep '^<'
q="select project, change from sqitch.changes"
comm -23 <(psql -X -w -At "$PRODUCTION" -c "$q" | LC_ALL=C sort) <(psql -X -w -At "$STAGING" -c "$q" | LC_ALL=C sort)
```

The script ignores primary keys, so a row that has the same content under another ID is not listed. Rows that refer to a parent by a changed ID are listed, for example sites before the realignment.

`rows_only_in_first.sh`:

```bash
#!/bin/bash
# Lists rows that the first database has and the second lacks. Reads both, writes to neither.
# Compares the columns that both have, without UUIDs, date_updated and single-column primary keys.
# usage: rows_only_in_first.sh "<connection 1>" "<connection 2>" <output file>
set -euo pipefail
export LC_ALL=C PGOPTIONS="-c default_transaction_read_only=on"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
q() { psql -X -w -qAt -v ON_ERROR_STOP=1 "$@"; }
both() { local a b; "$1" "$first" 1 & a=$!; "$1" "$second" 2 & b=$!; wait "$a"; wait "$b"; }
columns() { q "$1" <<'SQL' | sort > "$work/columns$2"; }
select n.nspname || '.' || c.relname || '|' || a.attname
from pg_class c join pg_namespace n on n.oid = c.relnamespace join pg_attribute a on a.attrelid = c.oid
where c.relkind = 'r' and n.nspname !~ '^pg_' and n.nspname not in ('information_schema', 'sqitch')
  and a.attnum > 0 and not a.attisdropped and a.atttypid <> 'uuid'::regtype and a.attname <> 'date_updated'
  and not exists (select from pg_index i where i.indrelid = c.oid and i.indisprimary and i.indnatts = 1 and i.indkey[0] = a.attnum)
SQL
rows() { q "$1" -f "$work/rows.sql" | sort > "$work/rows$2"; }
first=$1 second=$2
both columns
echo "Tables only in the first database:"
comm -23 <(cut -d'|' -f1 "$work/columns1" | sort -u) <(cut -d'|' -f1 "$work/columns2" | sort -u)
echo "Columns only in the first database:"; comm -23 "$work/columns1" "$work/columns2"
comm -12 "$work/columns1" "$work/columns2" | awk -F'|' '
  {list[$1] = list[$1] (list[$1] ? ", " : "") "\"" $2 "\""}
  END {for (t in list) {split(t, p, "."); printf "select '\''%s'\'' || chr(9) || row_to_json(r) from (select %s from \"%s\".\"%s\") r;\n", t, list[t], p[1], p[2]}}' > "$work/rows.sql"
both rows
comm -23 "$work/rows1" "$work/rows2" > "$3"
echo "Rows only in the first database, by table:"; cut -f1 "$3" | uniq -c
```

`objects.sql`:

```sql
\pset format unaligned
\pset tuples_only on
select 'rel', n.nspname, c.relkind, c.relname, pg_get_userbyid(c.relowner), (select string_agg(a::text, ',' order by a::text) from unnest(c.relacl) a) from pg_class c join pg_namespace n on n.oid=relnamespace where nspname !~ '^pg_' and nspname<>'information_schema' and relkind in ('r','v','m','S','p') order by 2,3,4;
select 'schema', nspname, pg_get_userbyid(nspowner), (select string_agg(a::text, ',' order by a::text) from unnest(nspacl) a) from pg_namespace where nspname !~ '^pg_' order by 2;
select 'fn', n.nspname, p.proname, pg_get_function_identity_arguments(p.oid) from pg_proc p join pg_namespace n on n.oid=pronamespace where nspname !~ '^pg_' and nspname<>'information_schema' order by 2,3,4;
select 'def', table_name, column_name, column_default from information_schema.columns where table_schema='public' and column_default is not null order by 2,3;
select 'trg', tgrelid::regclass, tgname from pg_trigger where not tgisinternal order by 2,3;
```

`V-2`:

```bash
server() {
  psql -X -w -At "$1" -c "select 'major version ' || current_setting('server_version_num')::int / 10000" \
    -c "select 'extension ' || name from pg_available_extensions where name in ('plpgsql', 'uuid-ossp', 'postgis', 'tablefunc', 'pgcrypto', 'unaccent', 'pg_trgm') order by 1" \
    -c "select 'role ' || rolname from pg_roles where rolname !~ '^pg_' order by 1"
}
diff <(server "$STAGING") <(server "$PRODUCTION")
```

`V-4`, with `$S` as the connection string of the database to check. The second part runs from the `sead_authority_service` root, on the release that contains `src/identity_backfill/`. It uses the same code that would stop the backfill, and needs no identity database. Take the role from the same database; it must be able to read all sequences in `public`.

```bash
psql -X -w -v ON_ERROR_STOP=1 "$S" -f starting_point/check_state.sql
```

```bash
PYTHONPATH=. uv run python - <<'PY'
import asyncio, os
import psycopg
from src.identity_backfill.checks import check_preconditions
from src.identity_backfill.entity_set import load_entity_set
from src.identity_backfill.sead_state import read_sead_state

async def main() -> None:
    async with await psycopg.AsyncConnection.connect(os.environ["S"]) as conn:
        await conn.set_read_only(True)
        findings = check_preconditions(await read_sead_state(conn, load_entity_set(), with_sequences=True))
    for finding in findings:
        print(finding.describe())
    print(len(findings), "findings")

asyncio.run(main())
PY
```

`check_state.sql`:

```sql
begin isolation level repeatable read read only;
\echo defaults on ID and UUID columns of the entity set: expect 71 | 0 | 0
select count(*) as tables, count(*) filter (where i.column_default is not null or i.is_identity = 'YES') as id_defaults,
       count(*) filter (where u.column_default is not null) as uuid_defaults
from tbl_tracked_entity_types t
join pg_index x on x.indrelid = format('public.%I', t.table_name)::regclass and x.indisprimary
join pg_attribute a on a.attrelid = x.indrelid and a.attnum = x.indkey[0]
join information_schema.columns i on i.table_schema = 'public' and i.table_name = t.table_name and i.column_name = a.attname
join information_schema.columns u on u.table_schema = 'public' and u.table_name = t.table_name and u.column_name = t.uuid_column_name;
\echo sequences that do not return highest ID + 1, or 1 for an empty table: expect no rows
select string_agg(format('select %L as sequence, (select case when is_called then last_value + %s else last_value end from %s) as next_value, (select max(%I)::bigint from %s) as highest_id',
         s.oid::regclass, q.seqincrement, s.oid::regclass, a.attname, t.oid::regclass), ' union all ') as queries
from pg_class s join pg_sequence q on q.seqrelid = s.oid
join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid and d.refclassid = 'pg_class'::regclass and d.deptype in ('a', 'i')
join pg_class t on t.oid = d.refobjid join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
where s.relkind = 'S' and not exists (select from tbl_tracked_entity_types e where t.oid = format('public.%I', e.table_name)::regclass) \gset
select * from (:queries) as state where case when highest_id is null then next_value <> 1 else next_value <= highest_id end order by 1;
commit;
```

`V-6`. `tracked_values.sql` exports entity type, ID and UUID of every tracked row:

```sql
begin isolation level repeatable read read only;
select string_agg(format('select %L, %I::text, %I::text from public.%I', t.entity_type, a.attname, t.uuid_column_name, t.table_name), ' union all ')
from tbl_tracked_entity_types t
join pg_index i on i.indrelid = format('public.%I', t.table_name)::regclass and i.indisprimary
join pg_attribute a on a.attrelid = i.indrelid and a.attnum = i.indkey[0] \gexec
commit;
```

```bash
values_hash() { psql -X -w -qAt -v ON_ERROR_STOP=1 "$1" -f starting_point/tracked_values.sql | LC_ALL=C sort | tee >(wc -l >&2) | sha256sum; }
values_hash "$S"; values_hash "<copy>"
```

For the copy on the disposable server, run from the `sead_change_control` root, with `$DUMP` as the full path of the dump:

```bash
./bin/deploy-staging --host 127.0.0.1 --port 55452 --user humlab_admin --create-database --source-type dump \
  --source "$DUMP" --target-db-name sead_staging_s_copy --deploy-starting-point
```

`V-7`, from the `sead_change_control` root. It adds a test change and tag in a temporary clone, never in a shared branch. `<branch>` is the rehearsal branch, later `main`. The change writes a tracked row with an explicit ID and UUID, lets SEAD assign an ID in an empty table, and confirms that a tracked row without a UUID is refused.

```bash
git clone -q -b <branch> https://github.com/humlab-sead/sead_change_control.git tmp/phase5_later && cd tmp/phase5_later
sqitch add 20991201_DML_STARTING_POINT_TEST -C general -n "Test only"
cat > general/deploy/20991201_DML_STARTING_POINT_TEST.sql <<'SQL'
begin;
insert into tbl_units (unit_id, unit_name, unit_uuid) values (99001, 'starting point test', '00000000-0000-4000-8000-000000099001');
insert into tbl_tephras (tephra_name) values ('starting point test');
do $$
begin
    if (select min(tephra_id) from tbl_tephras) <> 1 then
        raise exception 'the sequence of an empty table did not start at 1';
    end if;
    begin
        insert into tbl_units (unit_id, unit_name) values (99002, 'no uuid');
        raise exception 'a tracked row without a UUID was accepted';
    exception when not_null_violation then null;
    end;
end $$;
commit;
SQL
bin/tag-projects --tag @2099.12 --note "Test only" --ignore-git
git add -A && git commit -qm "Test only" && git tag @2099.12
./bin/deploy-staging --host 127.0.0.1 --port 55452 --user humlab_admin --create-database --source-type dump \
  --source "$DUMP" --target-db-name sead_staging_s_later --deploy-to-tag @2099.12 2>&1 | tee ../phase5_later.log
psql -X -At -h 127.0.0.1 -p 55452 -U humlab_admin -d sead_staging_s_later -c "select count(*) from sqitch.changes"
```

Do not push the clone or its tag. Delete `tmp/phase5_later` afterwards.

`V-9`. Run it on database `postgres`, before the swap and after the saved lines have been applied. The output is the SQL to apply:

```sql
select format('grant %s on database %I to %s%s;', a.privilege_type, d.datname,
         case when a.grantee = 0 then 'public' else quote_ident(pg_get_userbyid(a.grantee)) end,
         case when a.is_grantable then ' with grant option' else '' end)
from pg_database d, aclexplode(d.datacl) a where d.datname = 'sead_staging' and a.grantee <> d.datdba;
select case when s.setrole = 0 then format('database %I', d.datname) else format('role %I in database %I', pg_get_userbyid(s.setrole), d.datname) end as applies_to, c as setting
from pg_db_role_setting s join pg_database d on d.oid = s.setdatabase, unnest(s.setconfig) c where d.datname = 'sead_staging';
```

Apply each setting with `alter <applies_to> set <name> = <value>`. If the old database has no `CONNECT` for `public`, also run `revoke all on database <name> from public` first, because a new database grants it.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Comparison of production | `starting_point/rows_only_in_first.sh` `NEW`, `starting_point/objects.sql` `NEW` | `T1.2` | `V-1` |
| Record | `starting_point/STARTING_POINT.md` `NEW`: databases, differences and decisions, commit, dump SHA-256, value hashes, dates | `T1.1`–`T1.3`, `T4.2`, `T5.1`–`T5.3` | `V-10` |
| Change request and tag | `sead_change_control`: `sead_model/` `<date>_DDL_DROP_TRACKED_DEFAULTS` `NEW`, all tagged plans | `T2.1`, `T2.4`, `T3.3` | `V-3`, `V-4` |
| Sequence reset, check and value export | `starting_point/reset_sequences.sql`, `check_state.sql` and `tracked_values.sql`, all `NEW` | `T2.2`, `T2.3` | `V-4`, `V-6` |
| State S | database `sead_staging_s` | `T4.1` | `V-4`, `V-5` |
| Starting point | `sead_change_control`: `starting_point/sead_staging_s_<YYYYMMDD>.sql.gz` `NEW`, `bin/deploy-staging`, `bin/deploy-staging.md`, `docs/OPERATIONS.md`, `README.md` | `T4.2`, `T4.3` | `V-6`, `V-7`, `V-10` |
| Replaced databases | staging, production and the others in `T1.1` | `T5.2`, `T5.3` | `V-6`, `V-9` |
| Rehearsal and gate 5 results | this plan, [cutover proposal](SEAD_IDENTITY_CUTOVER.md), [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md), [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) | `T3.1`, `T3.2`, `T3.4`, `T5.4` | Dated results with owner |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Find what only production holds | Not started | None | Finish before phase 4 starts. Needs approval to read production |
| Area 2: Prepare the change request and scripts | Not started | None | |
| Area 3: Rehearse and release | Not started | Area 2 | Needs approval for the disposable server and the release |
| Area 4: Create S and its dump | Blocked | Areas 1–3; gate 4 | Gate 4 had not passed on 2026-12-19 |
| Area 5: Replace the databases and pass gate 5 | Not started | Area 4 | |

## Definition Of Done

* [ ] `PH5-AC-1` to `PH5-AC-5` have the evidence listed in Acceptance-Criteria Coverage.
* [ ] `V-1` to `V-10` pass, with date and commit recorded.
* [ ] `V-4` to `V-7` passed in the rehearsal before anything was written to the staging server.
* [ ] Gate 4 was recorded as passed before `T4.1`.
* [ ] Every difference found in production has a decision by the owner, and nothing marked "keep" is missing from S.
* [ ] Every database in `T1.1` has the value hash of S, and its services work.
* [ ] The released documents say which starting point to use.
* [ ] The replaced databases and `sead_staging_s` still exist.
* [ ] No address, port, user name or exported row is in a repository.
* [ ] The gate 5 result is recorded, with owner and date, and the phase 6 handoff is updated.
* [ ] Deviations from this plan are recorded here.

## Risks And Open Questions

No open question changes the work. Two points follow from the sources but were not decided one by one, so the owner should know them:

- **S comes from a release after v1.26.1.** `D5` names the release that phase 2 produces. Dropping the defaults through Sqitch needs one more change and tag. `V-5` therefore repeats the phase 2 checks on S.
- **The dump is committed to Git,** like the current starting point. If the owner prefers a GitHub release asset, only `T4.3` changes: the default path stays, and the documents say where to download the file.

**Risks:**

- **Data found late in production stops the cutover.** After the freeze starts, tracked rows can no longer be added. Area 1 is therefore first.
- **Production may run an older PostgreSQL version.** The dump comes from version 18 and may not restore on an older server. `V-2` shows this early.
- **The row comparison needs judgement.** Against an older build, about 49,000 child rows were listed only because their parent IDs had changed. Production may give similar noise.
- **A listed database is missed.** It keeps other UUIDs than SIMS, and nothing reports it until the coverage check runs on it. `T1.1` depends on the owner's list.
- **A later build from `empty` looks correct but has other UUIDs.** Only the documentation and the default path guard against it. The coverage check in phase 6 and later finds it.
- **The sequence reset was not run during planning.** It needs a writable server. Its logic, for `public` only, passed in phase 3 on a copy of staging, and `V-4` checks the result.
