# Task Plan: Cutover Phase 5 — State S

## Phase Summary

**Phase:** Phase 5: State S, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-5-state-s).

**Goal:** Release the change request `CR_s`, which defines state S, and deploy it to staging.

**Readiness:** Validated. Planned again on 2026-12-26, after the [identity snapshot proposal](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) was approved. It replaces the plan of 2026-12-19, in which a dump defined S; see Deviations.

**Start condition:** Met. Gate 4 passed on 2026-12-21.

**Sources:** [identity snapshot proposal](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) (`IS`), [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#starting-state-s) (`BF`). The [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md) supplies the freeze start state.

**Constraints:**

- `CR_s` trusts IDs. If the content comparison finds an ID that belongs to different rows in two databases, stop and correct the change that lets the ID vary.
- Do not use `--sync-sequences` on a database that includes `CR_s`. It makes the sequence of an empty table return 2.
- The owner of gate 5, Roger Mähler, approves before: creating the disposable server, each write to the staging server, pushing, merging and releasing. This phase does not touch production.
- The repositories are public. Do not write server addresses, ports or user names into them. Keep dumps and exported rows outside them. M and the two `submission_ids.csv` files are the exceptions: they hold only IDs, UUIDs, types and count sheet codes.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria:**

1. [x] `PH5-AC-1` (from `BF P-AC-8`, `IS P-AC-4`) No ID or UUID column of the entity set has a default in S, and the backfill preconditions report nothing.
2. [x] `PH5-AC-2` (from `BF P-AC-10`) Every sequence of a table outside the entity set returns a next value above the table's highest ID, or 1 for an empty table.
3. [x] `PH5-AC-3` (from `BF P-AC-9`, `IS P-AC-1`) Two builds from empty that include `CR_s`, and staging, hold exactly the IDs and UUIDs in M.
4. [x] `PH5-AC-5` (from `CUT P-AC-1`, `IS P-AC-5`) A later change request deploys on a build that includes `CR_s`. One that requires `CR_s` is refused on a database without it.
5. [x] `PH5-AC-6` (from `IS P-AC-2`) `CR_s` changes nothing and names the rows when the database and M do not have the same tracked IDs.
6. [x] `PH5-AC-7` (from `IS P-AC-7`) Before M is exported, each tracked ID belongs to the same row in staging and in a build from empty.
7. [x] `PH5-AC-8` (from `IS P-AC-6`) Removing a dataset and its tracked rows from the old changes and from M changes no other tracked ID or UUID in a build from empty.

`PH5-AC-4` (from `CUT P-AC-5`) was removed on 2026-12-25, and `CUT P-AC-5` on 2026-12-26: the cutover does not touch production.

## Repository Findings

**Repository basis:** planned on 2026-12-26.

- `sead_change_control`: branch `sead-identity-cutover-phase-5` at `df8ea1f5`, one commit ahead of `dev`, not pushed.
- `sead_authority_service`: v2.4.0 for the backfill preconditions.
- `sead_shape_shifter`: branch `sead-identity-cutover-phase-5`, with uncommitted changes to the documents in this folder.
- The staging server was read with the read-only role. Nothing was written.

| Evidence | Finding | Planning implication |
|---|---|---|
| Comparison by ID (`V-1`) of `sead_staging` and `sead_staging_promotion_514`, built separately, 2026-12-26 | No difference in 269,524 tracked rows | M can be exported from staging. The build in `T1.4` confirmed it |
| `archaeobotany/deploy/20191222_DML_DATASET_SUBMISSION_UPDATE.sql` | Takes `dataset_submission_id` from the sequence. It created 15,013 of the rows on staging: 12,046 of type 5 and 2,967 of type 7. Its inserts for types 14 and 15 created none | `T1.2` |
| `bugs/deploy/20220916_DDL_RESULTS_CHRONOLOGY.sql` | Takes the ID from the sequence for two rows per count sheet, types 8 and 3: 2,774 rows. The change already reads `dataset_ids.csv` and `entity_ids.csv` | `T1.3` adds a third file in the same way |
| `tbl_submission_tasks` on staging | All 17,787 rows above have a submission task with the same ID | These IDs become permanent with M |
| M exported from staging, 2026-12-26 | 269,524 lines, 14.6 MB, 6.6 MB with `gzip`. 68 entity types; the other three tables are empty | It fits in Git |
| `adna/deploy/20250108_DML_SUBMISSION_ADNA_PILOT_COMMIT.sql` | Loads compressed files with `\copy … from program 'zcat …'` | `CR_s` loads M the same way |
| `sead_model:20261225_DDL_DROP_TRACKED_DEFAULTS` and the tag `@2027.01` | Committed, not pushed. In the `archaeobotany`, `dendrochronology`, `isotope` and `utility` plans, the tag stands before `@2026.12` | `T2.2` replaces the change, and `T2.3` places the tag again |
| `sead_staging`, check query | 71 UUID defaults, no ID default. 128 sequences are owned by a column, none by a tracked table. 47 sequences of empty tables return 2 next, and four are behind their data | `CR_s` drops the defaults and resets the sequences in all schemas |
| `bin/deploy-staging` | Deploys by release tag. `--source-type` has no default. An existing database needs `--source`, although the value is not used | The commands below. No change to the script |
| `bin/deploy-staging`, `git pull` | Runs `git pull` with its output hidden, and exits with code 1 and no message when the pull fails, as on a branch without an upstream | On a branch that is not pushed, run the function in `T1.4` in the same shell first. This also applies to the builds in Area 3 |
| `sqitch deploy` | Does not deploy again a change that is already recorded | Staging does not get the edited old changes. It does not need them, because the literal IDs are the ones it has |
| `fn_migrate_submission` | Ignores the submission UUID it is given ([sead_change_control#527](https://github.com/humlab-sead/sead_change_control/issues/527)) | `CR_s` drops it, and its caller |
| `general/deploy/20261219_DML_ADD_DATING_SAMPLE_TYPE.sql` | The gate 7 test change request. It inserts a tracked row | It stays outside this release, and requires `CR_s` |

## Scope

**In scope:**

- literal `dataset_submission_id` values in two old changes
- the content comparison between staging and a build from empty
- M, `CR_s` and its release
- deploying `CR_s` to staging, and recording the result of gate 5

**Out of scope:**

- the backfill, ending the freeze and any write to the identity database (phase 6)
- changing `sync_sequences` or other tooling faults
- UUID defaults on tables outside the entity set, which stay
- a dump of S. One can be made at any time to build faster, but nothing depends on it
- production

**Affected:** `sead_change_control` (`sead_model/`, `archaeobotany/`, `bugs/`, all plans, documentation), this folder, and `sead_staging`. The target model and [columns.csv](../../../sead/columns.csv) do not record defaults, so they do not change.

**Must keep working:** builds from `empty`; IDs that SEAD assigns in child tables; the services that use staging.

## Work Breakdown

`$TAG` is `@2027.01`, or the month of the release if that is later. `CR_s` is `<YYYYMMDD>_DML_SET_TRACKED_IDENTITIES`, called `$CR` in commands. Files under `starting_point/` without a repository name are in the folder beside this plan. Connections and checks are under Validation And Testing.

### Area 1: Fix the last varying IDs and compare the content

**Objective:** A build from empty has the same tracked rows under the same IDs as staging.

**Affected code:** `sead_change_control`: `archaeobotany/deploy/20191222_DML_DATASET_SUBMISSION_UPDATE.sql`, `bugs/deploy/20220916_DDL_RESULTS_CHRONOLOGY.sql`, and a `submission_ids.csv` `NEW` for each. This folder: `starting_point/compare_tracked_rows.sh` `NEW`.

**Dependencies:** none.

**Tasks:**

* [x] `T1.1` **Change:** Create the disposable server, with the owner's approval.
  * **Target:** container `sead-cutover-phase5` on `127.0.0.1:55452`.
  * **Implementation:** From the `sead_change_control` root. The only expected error is that role `postgres` exists. The empty `sead_staging` is needed by `security:20190622_DDL_FACET_USERS`.

    ```bash
    podman run --rm -d --name sead-cutover-phase5 -e POSTGRES_HOST_AUTH_METHOD=trust \
      -p 127.0.0.1:55452:5432 docker.io/postgis/postgis:18-3.6
    mkdir -p tmp
    until pg_isready -q -h 127.0.0.1 -p 55452; do sleep 1; done
    pg_dumpall -h <staging host> -p <staging port> -U <read-only role> -w --roles-only --no-role-passwords > tmp/phase5_roles.sql
    psql -X -h 127.0.0.1 -p 55452 -U postgres -f tmp/phase5_roles.sql
    psql -X -h 127.0.0.1 -p 55452 -U humlab_admin -d postgres -c "create database sead_staging"
    ```

  * **Constraints:** Keep the port on `127.0.0.1`: the server accepts connections without a password. If containers fail to start, run `podman system migrate`.
  * **Validation:** `V-1` to `V-7` use this server.
* [x] `T1.2` **Change:** Write literal IDs in the `20191222` change.
  * **Target:** `archaeobotany/deploy/20191222_DML_DATASET_SUBMISSION_UPDATE.sql`, `archaeobotany/deploy/20191222_DML_DATASET_SUBMISSION_UPDATE/submission_ids.csv` `NEW`.
  * **Current → required:** four `insert … select` statements that take the ID from the sequence → one insert that takes it from the file.
  * **Implementation:**
    1. Export the IDs from staging, 15,013 lines and a header:

       ```sql
       \copy (select dataset_submission_id, dataset_id, submission_type_id from tbl_dataset_submissions where (submission_type_id, notes) in ((5, 'Single dataset from another database submission into SEAD'), (7, 'Compilation into SEAD from primary source using Eriks Erikssons software')) order by 1) to 'submission_ids.csv' with (format csv, header)
       ```

    2. After `begin;`, load the file into a temporary table `submission_ids`, with `on commit drop`. The path is relative to the project folder, as in the `bugs` change.
    3. Replace the four inserts:

       ```sql
       insert into tbl_dataset_submissions (dataset_submission_id, dataset_id, submission_type_id, contact_id, date_submitted, notes)
           select i.dataset_submission_id, d.dataset_id, i.submission_type_id, 1, d.date_updated,
                  case i.submission_type_id
                      when 5 then 'Single dataset from another database submission into SEAD'
                      when 7 then 'Compilation into SEAD from primary source using Eriks Erikssons software'
                  end
           from submission_ids i
           join tbl_datasets d using (dataset_id)
           left join tbl_dataset_submissions s using (dataset_id)
           where s.dataset_submission_id is null;
       ```

    4. After the insert, raise an exception if a dataset that the old statements selected still has no submission: `master_set_id` 1, 3, 10 or 11, or 2 with a `method_id`.
  * **Constraints:** The join to `tbl_datasets` skips a dataset that has been removed. Keep both calls of `sync_sequences`. The old dump `sead_master_9_public.sql.gz` already has submissions, so an ID can be taken there. The insert then fails, which is acceptable.
  * **Validation:** `V-1`, `V-3`.
* [x] `T1.3` **Change:** Write literal IDs in the `20220916` change.
  * **Target:** `bugs/deploy/20220916_DDL_RESULTS_CHRONOLOGY.sql`, `bugs/deploy/20220916_DDL_RESULTS_CHRONOLOGY/submission_ids.csv` `NEW`.
  * **Implementation:**
    1. Export `count_sheet_code, submission_type_id, dataset_submission_id` from staging, 2,774 lines and a header. The dataset name is `simpledate_<count sheet code>`:

       ```sql
       \copy (select substr(d.dataset_name, 12) as count_sheet_code, s.submission_type_id, s.dataset_submission_id from tbl_dataset_submissions s join tbl_datasets d using (dataset_id) where s.dataset_submission_id between 201132 and 203905 order by 3) to 'submission_ids.csv' with (format csv, header)
       ```

    2. Load the file beside the two others, and left join it in the insert into `tbl_dataset_submissions` on count sheet and type. A missing line gives a null ID, which stops the change.
    3. Correct the comments that say these IDs come from the sequence. `tbl_dataset_contacts` still takes its IDs from one.
  * **Constraints:** Before committing, check that the count sheet codes in the file are those in `dataset_ids.csv`.
  * **Validation:** `V-1`, `V-3`.
* [x] `T1.4` **Change:** Compare a build from empty with staging.
  * **Target:** database `sead_staging_before_crs` on the disposable server; `starting_point/compare_tracked_rows.sh` `NEW`.
  * **Implementation:** Save the script from Validation And Testing. Build up to the tag before `CR_s`, then run `V-1` against staging. The first line skips the script's `git pull`, which fails on a branch that is not pushed:

    ```bash
    git() { [ "$1" = pull ] || command git "$@"; }; export -f git
    ./bin/deploy-staging --host 127.0.0.1 --port 55452 --user humlab_admin --create-database --source-type empty \
      --target-db-name sead_staging_before_crs --deploy-to-tag @2026.12 2>&1 | tee tmp/phase5_before.log
    ```

  * **Constraints:** What to do with a difference:
    * *An ID belongs to different rows:* stop. Correct the change that causes it, and repeat this task.
    * *Another difference:* explain and record it. If staging has to change, ask the owner. M is then exported from this build, and staging is replaced with a copy of it.
  * **Validation:** `V-1`.

**Completion evidence:** `V-1` reports no difference, or every difference is explained and recorded. Met on 2026-12-26: no difference in `V-1` or `V-3`.

### Area 2: Write M and `CR_s`

**Objective:** One change request turns a build into state S.

**Affected code:** `sead_change_control`: `sead_model/sqitch.plan`, `sead_model/{deploy,revert,verify}/$CR.sql` `NEW`, `sead_model/deploy/$CR/tracked_identities.csv.gz` `NEW`, and a tag line in each plan. The files of `20261225_DDL_DROP_TRACKED_DEFAULTS` are removed.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Export M.
  * **Target:** `sead_model/deploy/$CR/tracked_identities.csv.gz` `NEW`.
  * **Implementation:** From staging, unless `T1.4` says otherwise. `$M` is the target file:

    ```bash
    psql -X -w -qt --csv -v ON_ERROR_STOP=1 "$STAGING" -f <this folder>/starting_point/tracked_values.sql \
      | grep . | LC_ALL=C sort | gzip -9n > "$M"
    zcat "$M" | wc -l; zcat "$M" | sha256sum
    ```

    Record the number of lines and the hash in `STARTING_POINT.md`.
  * **Constraints:** The freeze must hold (`V-8`). Do not edit M by hand.
  * **Validation:** `V-6`.
* [x] `T2.2` **Change:** Write `CR_s`.
  * **Target:** `sead_model`, change `$CR` `NEW`. It replaces the change `20261225_DDL_DROP_TRACKED_DEFAULTS`, which was never pushed.
  * **Implementation:** Remove the old change and its three files. Rename issue [#526](https://github.com/humlab-sead/sead_change_control/issues/526) and update its text, with the owner's approval. Add the change with `bin/add-change-request --issue-id 526`, which also posts a comment on the issue. On 2026-12-26 it was added with `sqitch add` instead, without a comment; the issue was updated afterwards, with the owner's approval. Deploy script, below the standard header, with the real name of the change in the path:

    ```sql
    begin;

    create temporary table tracked_snapshot (
        entity_type text,
        id integer,
        entity_uuid uuid not null,
        primary key (entity_type, id)
    ) on commit drop;

    \copy tracked_snapshot from program 'zcat deploy/<change>/tracked_identities.csv.gz' with (format csv)

    create temporary table tracked_columns on commit drop as
        select t.entity_type, t.table_name, a.attname::text as id_column, t.uuid_column_name
        from public.tbl_tracked_entity_types t
        join pg_index i on i.indrelid = format('public.%I', t.table_name)::regclass and i.indisprimary
        join pg_attribute a on a.attrelid = i.indrelid and a.attnum = i.indkey[0];

    do $$
    declare
        v record;
        v_ids text;
        v_errors text := '';
    begin
        /* Stop if the tracked rows are not exactly the rows in the snapshot */
        select string_agg(distinct entity_type, ', ') into v_ids
        from tracked_snapshot where entity_type not in (select entity_type from tracked_columns);
        if v_ids is not null then
            v_errors := v_errors || format(E'\nentity types without a table: %s', v_ids);
        end if;

        for v in select * from tracked_columns order by entity_type loop
            execute format('select string_agg(%1$I::text, '', '' order by %1$I) from public.%2$I r
                            where not exists (select from tracked_snapshot m where m.entity_type = %3$L and m.id = r.%1$I)',
                           v.id_column, v.table_name, v.entity_type) into v_ids;
            if v_ids is not null then
                v_errors := v_errors || format(E'\n%s, not in the snapshot: %s', v.entity_type, left(v_ids, 1000));
            end if;
            execute format('select string_agg(m.id::text, '', '' order by m.id) from tracked_snapshot m
                            where m.entity_type = %3$L and not exists (select from public.%2$I r where r.%1$I = m.id)',
                           v.id_column, v.table_name, v.entity_type) into v_ids;
            if v_ids is not null then
                v_errors := v_errors || format(E'\n%s, not in the database: %s', v.entity_type, left(v_ids, 1000));
            end if;
        end loop;

        if v_errors <> '' then
            raise exception 'the tracked rows differ from the snapshot:%', v_errors;
        end if;

        /* Drop the defaults, then set the UUIDs */
        for v in select * from tracked_columns loop
            execute format('alter table public.%I alter column %I drop default, alter column %I drop default',
                           v.table_name, v.id_column, v.uuid_column_name);
            execute format('update public.%2$I r set %4$I = m.entity_uuid from tracked_snapshot m
                            where m.entity_type = %3$L and m.id = r.%1$I and r.%4$I <> m.entity_uuid',
                           v.id_column, v.table_name, v.entity_type, v.uuid_column_name);
        end loop;
    end $$;

    /* https://github.com/humlab-sead/sead_change_control/issues/527 */
    drop function if exists public.fn_migrate_submissions();
    drop function if exists public.fn_migrate_submission;

    commit;
    ```

    Before the last `commit;`, add the `do` block of [reset_sequences.sql](starting_point/reset_sequences.sql), without its own `begin` and `commit`. It comes last because PostgreSQL does not roll back a sequence reset.

    The verify script raises an exception if a tracked ID or UUID column has a default, as the verify script of the old change does. The revert script is a short placeholder.
  * **Constraints:** Leave `NOT NULL` and the unique constraints as they are. Do not edit `20261219_DML_ADD_UUID_COLUMNS`.
  * **Validation:** `V-2` to `V-6`.
* [x] `T2.3` **Change:** Tag the plans.
  * **Target:** every plan that `bin/tag-projects` tags.
  * **Implementation:** Remove the `@2027.01` lines that were committed but not pushed. Then:

    ```bash
    bin/tag-projects --tag "$TAG" --note "State S: tracked IDs and UUIDs as in SIMS" --ignore-git
    ```

  * **Constraints:** In every plan, the tag must come after `@2026.12` and before the pending changes. `CR_s` is the only change under it. `bin/tag-projects` keeps only the first word of the note, and places the tag before `@2026.12` in four plans. Correct both by hand.
  * **Validation:** `V-2`.

**Completion evidence:** `V-2` passes. Met on 2026-12-26.

### Area 3: Rehearse

**Objective:** `CR_s` has worked on builds from empty and on a copy of staging, and stops when it should.

**Affected code:** none. If a fault is found, fix it in Area 1 or 2 and repeat this area.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Build twice from empty, and compare.
  * **Target:** databases `sead_staging_s1` and `sead_staging_s2` on the disposable server.
  * **Implementation:** Run this for each. A build took about 5 minutes on the staging server. They can run at the same time in two clones of the branch. Four at once ran out of locks on the server (`max_locks_per_transaction`), so run at most two, or three started some seconds apart.

    ```bash
    ./bin/deploy-staging --host 127.0.0.1 --port 55452 --user humlab_admin --create-database --source-type empty \
      --target-db-name sead_staging_s1 --deploy-to-tag "$TAG" --ignore-git-tags 2>&1 | tee tmp/phase5_s1.log
    ```

  * **Validation:** `V-1` between the two, `V-3`, `V-4`, `V-6`.
* [x] `T3.2` **Change:** Deploy `CR_s` on a copy of staging.
  * **Target:** database `sead_staging_copy` on the disposable server.
  * **Implementation:** Make a snapshot of staging with `--create-snapshot --source sead_staging`, restore it, and deploy as in `T4.2`. The snapshot is written to `starting_point/` in `sead_change_control`. Do not commit it, and delete it afterwards.

    ```bash
    ./bin/deploy-staging --host 127.0.0.1 --port 55452 --user humlab_admin --create-database --source-type dump \
      --source ./starting_point/sead_staging_<YYYYMMDD>.sql.gz --target-db-name sead_staging_copy \
      --deploy-to-tag "$TAG" --ignore-git-tags
    ```

  * **Validation:** `V-1` against staging, `V-4`, `V-6`.
* [x] `T3.3` **Change:** Check that `CR_s` stops when the rows differ.
  * **Target:** copies of `sead_staging_before_crs`.
  * **Implementation and validation:** `V-5`.
* [x] `T3.4` **Change:** Deploy a later change.
  * **Implementation and validation:** `V-7`.
* [x] `T3.5` **Change:** Remove a dataset from the old changes.
  * **Target:** a temporary clone, never a shared branch; database `sead_staging_removed`.
  * **Implementation:** Remove count sheet `COUN000001`, dataset 90527, from `archeological_sites_csvcut.csv`, `dataset_ids.csv` and `submission_ids.csv` of the `20220916` change. Remove the dataset and its two submission tasks from M. Then build from empty to `$TAG`.
  * **Constraints:** First build without changing M. `CR_s` must stop and name the dataset and both tasks.
  * **Validation:** `V-6`: the values equal the original M without the three removed lines.
* [x] `T3.6` **Change:** Record the rehearsal.
  * **Target:** the Baseline column below.
  * **Implementation:** Write date, commit and result.
  * **Validation:** `V-10`.

**Completion evidence:** `V-1` to `V-7` pass on one commit. Met on 2026-12-26, on `dcbe4a17`.

### Area 4: Release, deploy to staging and pass gate 5

**Objective:** Staging is in state S.

**Affected files:** `sead_change_control`: `bin/deploy-staging.md`, `docs/OPERATIONS.md`, `docs/CHANGE-LIFECYCLE.md`. This folder: `starting_point/STARTING_POINT.md`, the cutover, backfill and phase plan documents, and this plan.

**Dependencies:** Area 3.

**Tasks:**

* [x] `T4.1` **Change:** Release `CR_s`.
  * **Target:** `sead_change_control`, `dev` → `staging` → `main`.
  * **Implementation:**
    1. In the three documents above, state the rules from ["After the backfill"](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md#after-the-backfill), that later changes that use tracked rows require `CR_s`, and that `--sync-sequences` must not be used on a database that includes it.
    2. Follow `.github/instructions/features/deployment-release.instructions.md`. Push the branch and open the pull request with `gh pr create`, because `bin/workflow/create_change_pr.py` works only from `dev`, with the rehearsal as the deployment result. After the merge into `dev`, create and push the Git tag `$TAG`. Then promote.
  * **Constraints:** Record in the release notes that two old changes were edited in place, and that this does not change any ID.
  * **Validation:** `V-2`, `V-10`.
  * **Result:** 2026-12-27. Merged into `dev` with `sead_change_control` #528 and #529, tagged `@2027.01` on `228e9277`, promoted with #530 and #531, and released as v1.27.0.
* [x] `T4.2` **Change:** Deploy `CR_s` to staging.
  * **Target:** database `sead_staging`.
  * **Implementation:**
    1. Run `V-8`. On a difference, stop: the owner decides what happens to the rows.
    2. Make a snapshot of staging, and keep it outside the repository until gate 6 has passed.
    3. From a clean `main` checkout of the release, record `git rev-parse HEAD` and deploy:

       ```bash
       ./bin/deploy-staging --host <host> --port <port> --user <user> --source sead_staging \
         --target-db-name sead_staging --deploy-to-tag "$TAG" 2>&1 | tee tmp/phase5_staging.log
       ```

  * **Constraints:** An agent does not run these commands without the owner's approval. `CR_s` locks the tracked tables while it runs, so tell the users of the services first. It does not lock them before it checks them (see Deviations), so nothing may write to staging while it runs. `CR_s` runs in one transaction: if it fails, staging keeps its data, and there is nothing to undo.
  * **Validation:** `V-4`, `V-6`, `V-9`.
  * **Result:** 2026-12-27. Deployed from `main` at `a1bb5dc2` (v1.27.0). The snapshot taken first is outside the repositories. `CR_s` is the only change that was added.
* [x] `T4.3` **Change:** Record the result.
  * **Target and implementation:**
    - `STARTING_POINT.md`: the release, commit, and the number of lines and hash of M.
    - Cutover proposal: the gate 5 `Result` cell, as "Passed YYYY-MM-DD, <owner>", and Current Behavior.
    - Phase plan: Current Position, and in the phase 6 handoff the release and the hash of M.
    - Backfill proposal, Current Behavior: the state of staging.
    - This plan: acceptance criteria, Baseline, Progress Tracker and Definition Of Done.
    - Stop the container and delete `tmp/phase5_*`.
  * **Constraints:** The owner of gate 5 decides that the gate has passed. Ask before committing.
  * **Validation:** `V-10`.
  * **Result:** 2026-12-27. Roger Mähler decided that gate 5 has passed, and the documents above record it.

**Completion evidence:** Staging has the value hash of M, its services work, and the gate 5 result is recorded. Met on 2026-12-27, with the open problem under Deviations.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH5-AC-1` | `T2.2`, `T3.1`, `T3.2`, `T4.2` | `V-4` | 71 tables, 0 ID defaults, 0 UUID defaults, `0 findings` |
| `PH5-AC-2` | `T2.2`, `T3.1`, `T3.2`, `T4.2` | `V-4` | No sequence listed |
| `PH5-AC-3` | `T2.1`, `T2.2`, `T3.1`, `T3.2`, `T4.2` | `V-6` | Both builds, the copy and staging have the value hash of M |
| `PH5-AC-5` | `T2.3`, `T3.4` | `V-7` | One change added; the same change refused without `CR_s` |
| `PH5-AC-6` | `T2.2`, `T3.3` | `V-5` | Both cases stop, name the row and change nothing |
| `PH5-AC-7` | `T1.2`, `T1.3`, `T1.4` | `V-1` | No moved ID |
| `PH5-AC-8` | `T1.2`, `T1.3`, `T3.5` | `V-6` | Only the three removed lines differ |

`V-4` is `VM-8` of the phase plan, `V-6` is `VM-9`, `V-7` is `VM-10`, and `V-1` and `V-5` are `VM-20`. `T1.1` prepares the rehearsal. `T3.6`, `T4.1` and `T4.3` release and record, and are checked by `V-2` and `V-10`.

## Validation And Testing

"Not run" means that the check needs files or a server that do not exist yet.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Content comparison by ID (`VM-20`) | `bash starting_point/compare_tracked_rows.sh "<connection 1>" "<connection 2>" <output file>` | `PH5-AC-7` | The same number of rows, and `No difference` | 2026-12-26, `sead_staging` and `sead_staging_promotion_514`: 269,524 rows each, no difference, 3 seconds. Same result for `sead_staging` and `sead_staging_before_crs` (`T1.4`). Two dataset names swapped in a copy were reported. 2026-12-26, commit `dcbe4a17`: no difference between the two new builds, or between staging and its copy with `CR_s` |
| `V-2` | Change request and release files | `uvx pytest -q tests`; `sqitch plan -C <project>` for `sead_model`, `archaeobotany` and `bugs`; the tag and `CR_s` are placed as `T2.3` says | `PH5-AC-1`, existing behavior | All pass | 2026-12-26: 35 tests passed; `CR_s` is the last change in `sead_model`, and `@2027.01` follows `@2026.12` in all 14 tagged plans. 2026-12-27, commit `228e9277`: 35 tests passed |
| `V-3` | Untracked submissions keep their IDs | The query below on `sead_staging` and on each build, then `diff` | Existing behavior | No difference | 2026-12-26, `sead_staging` and `sead_staging_before_crs`: 143,905 rows each, no difference. 2026-12-26, commit `dcbe4a17`: no difference on both new builds and the copy of staging 2026-12-27, `a1bb5dc2`: no difference on staging before and after `T4.2` |
| `V-4` | State S (`VM-8`) | `check_state.sql` and the precondition script below; on a build also `psql -v ON_ERROR_STOP=1 -f sead_model/verify/$CR.sql` | `PH5-AC-1`, `PH5-AC-2` | 71, 0 and 0; no sequence; `0 findings`; verify passes | 2026-12-26, commit `dcbe4a17`: passed on `sead_staging_s1`, `sead_staging_s2` and `sead_staging_copy`. Staging itself fails as expected until `T4.2`: 71, 0 and 71; 51 sequences; 106 findings 2026-12-27, staging after `T4.2` (`a1bb5dc2`): 71, 0 and 0; no sequence; `0 findings`; verify passes |
| `V-5` | `CR_s` stops (`VM-20`) | The commands below | `PH5-AC-6` | Both deployments fail and name the ID, and the value hash is the same before and after | 2026-12-26, commit `dcbe4a17`: passed. Unit 13 removed and unit 99001 added were both refused and named; hashes unchanged |
| `V-6` | Same IDs and UUIDs as M (`VM-9`) | `values_hash` below, compared with `zcat "$M" \| sha256sum` | `PH5-AC-3`, `PH5-AC-8` | Equal hash and line count | 2026-12-26, commit `dcbe4a17`: both new builds and the copy of staging equal M, 269,524 lines. With the dataset removed from the old change and M, the build equals that M, 269,521 lines 2026-12-27, staging after `T4.2` (`a1bb5dc2`): equals M, 269,524 lines |
| `V-7` | Later change request (`VM-10`) | The commands below | `PH5-AC-5` | On `sead_staging_s2`: exit status 0 and one more row in `sqitch.changes`. On `sead_staging_rstop`, the build of `T3.5` in which `CR_s` stops: Sqitch reports the missing required change. `sead_staging_before_crs` cannot be used, because it has the replaced `@2027.01` tag | 2026-12-26, commit `dcbe4a17`: passed on `sead_staging_s2`. Refused with `Missing required change` on `sead_staging_rstop`, the build in which `CR_s` had stopped |
| `V-8` | The freeze held | Run `V-2` of the [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md#validation-and-testing) on staging into a new file, then its comparison with `start_staging.csv` | `T2.1` and `T4.2` precondition | No output | 2026-12-26, before the export of M: no difference. Repeat right before `T4.2` 2026-12-27, right before `T4.2`: no difference |
| `V-9` | Services after the deployment | Open each service that uses staging and read one site. `GET /identity/capabilities` on the Authority Service answers | Existing behavior | Every service works | 2026-12-27, after `T4.2` (`a1bb5dc2`): the staging site, PostgREST, the query API and the JSON API answered, and PostgREST returned site 1 with the UUID in M. The Authority Service answered `/identity/capabilities` and showed site 1 on its local port. Its public name serves a certificate for another name |
| `V-10` | Release and records | The hash of M in the release tag equals the record; `lychee --offline --no-progress --root-dir . docs/proposals/done/CUTOVER_AND_DEPLOYMENT/*.md docs/proposals/done/CUTOVER_AND_DEPLOYMENT/starting_point/*.md` from the `sead_shape_shifter` root; review the record for addresses, ports, user names and row contents | All criteria | Equal; 0 errors; none found | 2026-12-26: links pass. 2026-12-27: M at the tag `@2027.01` has the recorded hash; links pass; the review of the records found no address, port or row contents of a real server |

Passwords come from `~/.pgpass`. Run the commands from this folder unless stated otherwise. Connections are written as `psql` connection strings:

```bash
export STAGING="host=<host> port=<port> user=<read-only role> dbname=sead_staging"
export S="host=127.0.0.1 port=55452 user=humlab_admin dbname=<database to check>"
```

`V-1`, `compare_tracked_rows.sh`:

```bash
#!/bin/bash
# Compares the rows of every tracked table in two databases by ID. Reads both, writes to neither.
# Leaves out the row's own UUID, date_updated, and event_date of submission tasks, which can be the build time.
# usage: compare_tracked_rows.sh "<connection 1>" "<connection 2>" <output file>
set -euo pipefail
export LC_ALL=C PGOPTIONS="-c default_transaction_read_only=on"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
rows() {
  psql -X -w -qAt -v ON_ERROR_STOP=1 "$1" <<'SQL' | sort > "$work/rows$2"
select format('select %L || chr(9) || %I || chr(9) || (to_jsonb(r) - %L::text[])::text from public.%I r;',
              t.entity_type, a.attname,
              array[t.uuid_column_name, 'date_updated'] || case when t.entity_type = 'submission_task' then array['event_date'] else '{}' end,
              t.table_name)
from tbl_tracked_entity_types t
join pg_index i on i.indrelid = format('public.%I', t.table_name)::regclass and i.indisprimary
join pg_attribute a on a.attrelid = i.indrelid and a.attnum = i.indkey[0] \gexec
SQL
}
rows "$1" 1 & a=$!; rows "$2" 2 & b=$!; wait "$a"; wait "$b"
wc -l < "$work/rows1"; wc -l < "$work/rows2"
diff "$work/rows1" "$work/rows2" > "$3" && echo "No difference" || { echo "Different lines, by entity type:"; grep '^[<>]' "$3" | cut -f1 | sort | uniq -c; }
```

`V-3`. Build times differ, so `date_submitted` is left out:

```sql
select dataset_submission_id, dataset_id, submission_type_id, contact_id, notes from tbl_dataset_submissions order by 1;
```

`V-4`. The second part runs from the `sead_authority_service` root, on a release that contains `src/identity_backfill/`. It uses the same code that would stop the backfill, and needs no identity database. The role must be able to read all sequences in `public`.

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

`V-5`, on the disposable server, from the `sead_change_control` root. Repeat it with `delete from tbl_units …` replaced by `insert into tbl_units (unit_id, unit_name) values (99001, 'extra row')`, which must be reported as not in the snapshot. Choose a unit that no row refers to:

```bash
createdb -h 127.0.0.1 -p 55452 -U humlab_admin -T sead_staging_before_crs sead_staging_differs
psql -X -v ON_ERROR_STOP=1 "$S" -c "delete from tbl_units where unit_id = <unused unit>"
values_hash "$S"
sqitch deploy --target db:pg://humlab_admin@127.0.0.1:55452/sead_staging_differs --mode change --no-verify -C sead_model --to "$TAG"
values_hash "$S"
```

`V-6`. [tracked_values.sql](starting_point/tracked_values.sql) exports entity type, ID and UUID of every tracked row:

```bash
values_hash() { psql -X -w -qt --csv -v ON_ERROR_STOP=1 "$1" -f starting_point/tracked_values.sql | grep . | LC_ALL=C sort | tee >(wc -l >&2) | sha256sum; }
values_hash "$S"; values_hash "$STAGING"
```

The hashes recorded before 2026-12-26 used another output format, so they cannot be compared with these.

`V-7`, from the `sead_change_control` root, in a temporary clone of the rehearsal branch. Never push the clone or its tag, and delete it afterwards. The change writes a tracked row with an explicit ID and UUID, lets SEAD assign an ID in an empty table, and confirms that a tracked row without a UUID is refused.

```bash
git clone -q . tmp/phase5_later && cd tmp/phase5_later
sqitch add 20991201_DML_STATE_S_TEST -C general -r "sead_model:$CR" -n "Test only"
cat > general/deploy/20991201_DML_STATE_S_TEST.sql <<'SQL'
begin;
insert into tbl_units (unit_id, unit_name, unit_uuid) values (99001, 'state S test', '00000000-0000-4000-8000-000000099001');
insert into tbl_tephras (tephra_name) values ('state S test');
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
for db in sead_staging_s2 sead_staging_rstop; do
  sqitch deploy --target "db:pg://humlab_admin@127.0.0.1:55452/$db" --mode change --no-verify -C general
done
```

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Literal submission IDs | `sead_change_control`: the `20191222` and `20220916` changes, each with `submission_ids.csv` `NEW` | `T1.2`, `T1.3` | `V-1`, `V-3` |
| Content comparison | `starting_point/compare_tracked_rows.sh` `NEW` | `T1.4` | `V-1` |
| M and `CR_s` | `sead_change_control`: `sead_model/` `$CR` `NEW`, all tagged plans | `T2.1`–`T2.3`, `T4.1` | `V-2`, `V-4` to `V-7` |
| Rules for later edits | `sead_change_control`: `bin/deploy-staging.md`, `docs/OPERATIONS.md`, `docs/CHANGE-LIFECYCLE.md` | `T4.1` | `V-10` |
| State S | database `sead_staging` | `T4.2` | `V-4`, `V-6`, `V-9` |
| Rehearsal and gate 5 results | this plan, `starting_point/STARTING_POINT.md`, [cutover proposal](SEAD_IDENTITY_CUTOVER.md), [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md), [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) | `T3.6`, `T4.3` | Dated results with owner |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Fix the last varying IDs and compare the content | Completed 2026-12-26 | None | `V-1` and `V-3` passed. The build used the edited changes from the working tree. They were then committed as `ef39e02d` in `sead_change_control` |
| Area 2: Write M and `CR_s` | Completed 2026-12-26 | Area 1 | `$CR` is `20261226_DML_SET_TRACKED_IDENTITIES`, `$TAG` is `@2027.01`. Committed as `dcbe4a17`. Issue #526 is updated |
| Area 3: Rehearse | Completed 2026-12-26 | Area 2 | All checks passed on `dcbe4a17`. The snapshot of staging is deleted, and so is the disposable server |
| Area 4: Release, deploy to staging and pass gate 5 | Completed 2026-12-27 | Area 3 | `T4.1` completed 2026-12-27: released as v1.27.0, Git tag `@2027.01` on `228e9277`. `T4.2` completed 2026-12-27: `CR_s` is deployed to staging, and `V-4`, `V-6` and `V-9` pass. Gate 5 passed on 2026-12-27 |

## Definition Of Done

* [x] All acceptance criteria have the evidence listed in Acceptance-Criteria Coverage.
* [x] `V-1` to `V-10` pass, with date and commit recorded. `V-9` has one open problem, see Deviations.
* [x] `V-1` to `V-7` passed in the rehearsal before anything was written to staging.
* [x] Staging has the value hash of M, and its services work.
* [x] The snapshot of staging from before `CR_s` still exists.
* [x] No address, port, user name, dump or exported row is in a repository, apart from M and the two `submission_ids.csv` files. The commands in this plan name the local address, port and superuser of the disposable server only.
* [x] The gate 5 result is recorded, with owner and date, and the phase 6 handoff is updated.
* [x] Deviations from this plan are recorded here.

### Deviations

- 2026-12-25: the owner decided that this phase does not replace production, because SIMS reads only staging.
- 2026-12-26: the owner decided that the cutover does not touch production at all. `CUT P-AC-5` was removed.
- 2026-12-26: the owner approved `CR_s`. The plan of 2026-12-19 built S as a separate database, dumped it, made the dump the starting point for builds and replaced staging with a copy. This plan replaces it. Kept from the old plan: `check_state.sql`, `tracked_values.sql` and `reset_sequences.sql`. No longer needed: `rows_only_in_first.sh`, `objects.sql` and the change that only dropped the defaults. The [record](starting_point/STARTING_POINT.md) has the results of the old plan.
- 2026-12-27: `9416039e` added table locks to `CR_s` after the rehearsal. The owner had it reverted ([sead_change_control#529](https://github.com/humlab-sead/sead_change_control/pull/529)) instead of repeating the rehearsal. The released `CR_s` is the rehearsed one. It does not lock the tables before it checks them.
- 2026-12-27: the promotion into `staging` ([sead_change_control#530](https://github.com/humlab-sead/sead_change_control/pull/530)) was opened by hand, with the owner's approval. The promotion script refused `47f63c6b`, a `.gitignore` change that reached `dev` without a pull request.
- 2026-12-27: gate 5 was passed with one problem open. `authority-service.sead.se` serves a certificate for another name, so a client that verifies certificates cannot call it. A database change cannot cause this, and the service answered on its local port. `V-9` checked the services with direct requests, not by using the SEAD Browser.
- 2026-12-27: `T4.3` deleted the rehearsal files in `tmp/`, but moved the log of the deployment to staging to the folder of the staging snapshot, outside the repositories.

## Risks And Open Questions

No open question changes the work.

**Risks:**

- **The tag `@2027.01` does not show that a database is in state S.** Where the tag stands on an older change, a deployment to `@2026.12` records it too. Check for the change `CR_s` instead.
- **The sequence reset was kept out of the Sqitch plan before,** because resetting an empty table to 2 made a later change request fail. This reset sets an empty table to 1. `V-7` checks it.
- **`CR_s` cannot detect a moved ID.** `V-1` is the only check, and later edits of old changes depend on review.
- **A database that is built or copied before `CR_s` keeps other UUIDs than SIMS.** The coverage check finds it on a database that it is run on.
