# Task Plan: Cutover Phase 4 — Freeze

## Phase Summary

**Phase:** Phase 4: Freeze, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-4-freeze).

**Goal:** Stop all inserts into tracked tables in staging and production.

**Readiness:** Validated. The phase plan marks phase 4 ready, and `D13` decides how the freeze is enforced and what its start state records.

**Start condition:** Area 1 can be done now. Areas 2 and 3 start only when gates 2 and 3 are recorded as passed in the [cutover proposal](SEAD_IDENTITY_CUTOVER.md#proposed-design). On 2026-12-19 neither was.

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), "Staging and production" (`D13`).

**Constraints:**

- The hold on data entry enforces the freeze (`D13`). Do not add triggers, revoke privileges or add other technical blocks.
- Nothing in this phase writes to a database. Use the read-only role, and run the queries only in the read-only transactions given here.
- Ask the owner of gate 4 before the first query on production, and before commenting on or changing a pull request.
- This repository is public. Do not write server addresses, ports or user names into the record.
- The freeze lasts until gate 6 passes.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria:**

1. [x] `PH4-AC-1` (from `CUT P-AC-2`) At the start of the freeze, no change request that inserts tracked rows is pending, and the start state is recorded.

In this plan, a change request is **pending** when it is on an active line of a `sqitch.plan` in `sead_change_control` and is not deployed on staging. Production is not compared with the plans: it gets changes as a copy of staging, in phase 5, and not one at a time. An open pull request, an unmerged branch or an open Clearinghouse submission is not pending yet, but would be once it is merged or committed. `T2.2` therefore checks those too.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_shape_shifter`: branch `dev` at `dd575262`. The phase 2 task plan, not yet committed at the time, was considered.
- `sead_change_control`: `origin/dev` at `96a5eda`, and the unmerged phase 2 branch `fix/deploy-staging-dump-route` at `75b064e`.
- `sead_staging` on the staging server was read with the read-only role. Production was not queried.

| Source | Finding | Planning implication |
|---|---|---|
| Sqitch plans on `origin/dev`, compared with `sqitch.changes` on staging | Seven changes are pending: the placeholders that phase 2 comments out. On the phase 2 branch, none is. | `V-3` must give no output once gate 2 has passed. |
| `sead_change_control` pull request [#429](https://github.com/humlab-sead/sead_change_control/pull/429) (`general:20260407_DML_ADD_PH_UNIT`), open since April 2026, by another contributor | Inserts a row into `tbl_units`, which is tracked, without a `unit_id`. On staging the column is `NOT NULL` and has no default, and there is no `pH` unit. | It must not be merged during the freeze, and by reading would fail as written. Handled in `T1.3`. |
| Other unmerged branches that change deploy files | `feature/abundance-classification-title-fix` and `feature/domain-filter-cleanup` write only to the `facet` schema. Pull request [#464](https://github.com/humlab-sead/sead_change_control/pull/464) changes an empty placeholder and is a risk in the phase 2 plan. | They insert no tracked rows and may stay open. |
| `clearing_house.tbl_clearinghouse_submissions` on staging | Two submissions. `20250108_DML_SUBMISSION_ADNA_PILOT_COMMIT` has status `Pending`, but the change of that name is deployed. | The status alone does not show what is open. `V-5` also looks for the deployed change. |
| `public.tbl_tracked_entity_types` on staging | Names 71 tables, the same as the [target model](../../../../resources/target_models/sead_standard_model.yml) 2.11.5. A database built before v1.26.0 does not have this table. | Take the table list from staging and use the same list for production. |
| The query in `T1.1`, run on `sead_staging` | All 71 tables have a single-column primary key. The query took under a second. Two runs gave the same result apart from the time. | It is cheap enough to repeat in phases 5 and 6. |
| The same query on two older builds on the staging server | `sead_staging_promotion_514`, built separately, has the same 71 counts and highest IDs as `sead_staging`. `sead_staging_phase5` lacks five tables and has lower counts in others. | Counts can be compared across separate builds of the same release. The query must report a missing table and continue, because production may be older. |
| [Phase 0 plan of the site realignment](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/REALIGN_BUGS_SITE_IDS/REALIGN_BUGS_SITE_IDS_PHASE_0_TASK_PLAN.md) | Two servers each had a database called `sead_staging`. | The name alone does not identify staging. `T1.2` records which databases the freeze covers. |
| `.gitignore` | Ignores every folder called `data`. | The record goes in a folder called `freeze`. |

## Scope

**In scope:**

- the query and table list for the start state
- checking and, where needed, holding change requests that insert tracked rows
- recording the start state of staging and production, and the result of gate 4

**Out of scope:**

- creating S, replacing production, and dropping defaults (phase 5)
- checking that the freeze held, and ending it (phase 6)
- comparing production with staging to find data that only production holds (before phase 5; see Risks)
- change requests that insert no tracked rows; they may still be merged and deployed, unless they change the release that phase 2 rehearsed
- scratch databases on the staging server

**Affected components:** documentation in this folder, and pull requests in `sead_change_control`. No code, contract or database changes.

## Work Breakdown

### Area 1: Prepare the record and the hold

**Objective:** The start state can be recorded with one command per database, and nobody can insert tracked rows by merging an old pull request.

**Affected files:** `freeze/freeze_state.sql` `NEW`, `freeze/tracked_tables.txt` `NEW`, `freeze/FREEZE_START_STATE.md` `NEW`, all in this folder.

**Dependencies:** none.

**Tasks:**

* [x] `T1.1` **Change:** Add the start state query and the table list.
  * **Target:** `freeze/freeze_state.sql` `NEW`, `freeze/tracked_tables.txt` `NEW`.
  * **Current → required:** no query → one read-only query that writes, as CSV: the time and database name, the row count and highest ID of each tracked table, and the last deployed change of each Sqitch project.
  * **Implementation:** Save the query below as `freeze_state.sql`. Create the list from staging, one table per line, with the connection set as under Validation And Testing:

    ```bash
    psql -X -w -At -c "select table_name from tbl_tracked_entity_types order by 1" > freeze/tracked_tables.txt
    ```

    ```sql
    -- Reads the row count and highest ID of each tracked table, and the last deployed change of each Sqitch project.
    -- Writes nothing: it runs in one read-only transaction, so all counts are from the same moment.
    \set QUIET on
    \pset format csv
    begin isolation level repeatable read read only;
    select now() as taken_at, current_database() as database_name, current_setting('server_version') as server_version;
    select string_agg(format('select %L as table_name, %s from %s', t.name,
             case when k.attname is null then '''TABLE OR ID MISSING'' as id_column, null::bigint as row_count, null::bigint as highest_id'
                  else format('%L as id_column, count(*) as row_count, max(%I)::bigint as highest_id', k.attname, k.attname) end,
             case when k.attname is null then '(select 1) as nothing' else format('public.%I', t.name) end),
           ' union all ') || ' order by 1'
    from unnest(string_to_array(:'tables', ',')) as t(name)
    left join pg_index i on i.indrelid = to_regclass(format('public.%I', t.name)) and i.indisprimary and i.indnatts = 1
    left join pg_attribute k on k.attrelid = i.indrelid and k.attnum = i.indkey[0] \gexec
    select project, change as last_deployed_change, committed_at, number_of_changes
    from (select project, change, committed_at, count(*) over (partition by project) as number_of_changes,
                 row_number() over (partition by project order by committed_at desc) as position
          from sqitch.changes) as deployed
    where position = 1 order by committed_at desc;
    commit;
    ```

  * **Constraints:** An empty table has row count 0 and no highest ID. A table that does not exist has the text `TABLE OR ID MISSING`. Keep the two distinguishable.
  * **Validation:** `V-1`.
* [x] `T1.2` **Change:** Record which databases the freeze covers, and try the query on production.
  * **Target:** `freeze/FREEZE_START_STATE.md` `NEW`.
  * **Implementation:**
    1. Ask the owner which database is staging and which is production, and for approval to read production. Recommended answer: the database that phase 2 checks as staging, and the one that serves `browser.sead.se` as production.
    2. Record each by public site name and database name.
    3. Run `V-2` on production. If the read-only role cannot read the tables or the `sqitch` schema, ask the owner which role to use. Keep the same read-only transaction.
    4. If the production database has no `sqitch.changes`, record that and ask the owner for the release that production was copied from. The start state then names that release.
  * **Constraints:** This is a trial. Do not keep its output as the start state.
  * **Validation:** `V-2`.
* [x] `T1.3` **Change:** Put pull request #429 on hold, with the owner's approval.
  * **Target:** `sead_change_control` pull request #429.
  * **Current → required:** open and mergeable by any reviewer → a draft with a comment. The comment says that tracked rows may not be inserted until gate 6 has passed, that the change then needs a `unit_id` and `unit_uuid` issued by SIMS, and links to the cutover proposal.
  * **Implementation:** Show the owner the comment text first. Then use `gh pr comment 429` and `gh pr ready 429 --undo`, both with `-R humlab-sead/sead_change_control`.
  * **Constraints:** Do not close the pull request or push to its branch. If the author needs the unit before the cutover, the alternative is to give it a fixed ID and release it before the freeze. That changes the release that phase 2 rehearsed, so phase 2 must then repeat its rehearsal. The owner decides.
  * **Validation:** `V-4`.

**Completion evidence:** `V-1` and `V-2` pass, and #429 is a draft or has been released before the freeze.

### Area 2: Start the freeze

**Objective:** Nothing that inserts tracked rows is pending, and the state at that moment is recorded.

**Affected files:** `freeze/start_staging.csv` `NEW`, `freeze/start_production.csv` `NEW`, `freeze/FREEZE_START_STATE.md`.

**Dependencies:** Area 1. Gates 2 and 3 recorded as passed.

**Tasks:** Do all three on the same day.

* [x] `T2.1` **Change:** Declare the start of the freeze.
  * **Target:** `freeze/FREEZE_START_STATE.md`.
  * **Implementation:** The owner confirms that the hold on data entry is in effect for both databases. Record the owner, date and time, and the `sead_change_control` commit of `origin/dev`.
  * **Validation:** `V-6`.
* [x] `T2.2` **Change:** Check for change requests that insert tracked rows (`VM-7`).
  * **Target:** `freeze/FREEZE_START_STATE.md`.
  * **Implementation:**
    1. Create `tracked_tables.txt` again from staging. If it differs from the committed file, phase 3 or a release changed the entity set: commit the new list and note it.
    2. Run `V-3`, `V-4` and `V-5`.
    3. Record each pending change, each branch that inserts tracked rows and each open submission, with what was done about it. If there are none, record that.
  * **Constraints:** For a pending change that inserts tracked rows there are two choices: take it out of the plan, or deploy it to staging before the freeze starts. The owner chooses. After either, run `T2.2` again. If the release changes, phase 2 must be rechecked first.
  * **Validation:** `V-3`, `V-4`, `V-5`.
* [x] `T2.3` **Change:** Record the start state of both databases.
  * **Target:** `freeze/start_staging.csv` `NEW`, `freeze/start_production.csv` `NEW`.
  * **Implementation:** Run the command of `V-2` once for each database, right after `T2.2`. In `FREEZE_START_STATE.md`, link both files and name the last deployed change of each database, which is the first row of the last CSV section. List any table that production lacks.
  * **Constraints:** Do not edit the CSV files. If production and staging differ, record it, but do not correct it here: production is replaced in phase 5.
  * **Validation:** `V-2`, `V-6`.

**Completion evidence:** `V-3` and `V-5` give no output, every match in `V-4` is on hold, and both CSV files pass `V-2`.

### Area 3: Pass gate 4

**Objective:** Gate 4 is recorded as passed, and phases 5 and 6 know how to use the start state.

**Affected files:** [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md), [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) and this plan.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Record the result.
  * **Target and implementation:**
    - Cutover proposal: fill in the gate 4 `Result` cell as "Passed YYYY-MM-DD, <owner>", and link the record from "Staging and production".
    - Phase plan, Current Position: state when the freeze started and link the record.
    - Phase plan, phase 5 handoff: add that production is compared with its start state right before it is replaced, with the comparison below.
    - Phase plan, phase 6 handoff: add that staging is compared with its start state after the backfill, and production with `S`, with the same comparison.
    - This plan: acceptance criterion, Progress Tracker and Definition Of Done.
  * **Constraints:** The owner of gate 4, Roger Mähler, decides that the gate has passed. Ask before committing or opening a pull request.
  * **Validation:** `V-6`.

**Completion evidence:** `V-6` passes and the gate 4 result is recorded.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH4-AC-1` | `T1.1`–`T1.3`, `T2.1`–`T2.3`, `T3.1` | `V-1`–`V-6` | No pending change inserts tracked rows; one CSV file per database with 71 tables and the last deployed changes; a dated record |

## Validation And Testing

There is no code to test automatically. The checks are read-only queries and reviews.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | The query and table list | Run `V-2` twice on staging and compare, leaving out the first two lines. Run it once with `,tbl_not_there` added to the list. Compare the list with the target model using `V-4` of the [phase 2 plan](SEAD_IDENTITY_CUTOVER_PHASE_2_TASK_PLAN.md#validation-and-testing) | `PH4-AC-1` | The two runs are equal. The extra table gives one line with `TABLE OR ID MISSING`, and exit status 0. The list equals the model | Pass on 2026-12-21: repeated runs matched; missing-table marker returned; 71-table list matched the target model |
| `V-2` | The state of one database | The command below | `PH4-AC-1` | Exit status 0; 71 lines that start with `tbl_`. On staging, no missing table. On production, missing tables are listed in the record | Pass on 2026-12-21: both start-state queries returned 71 tracked-table rows; staging had no missing tables; production lacked the six tables listed in the start-state record |
| `V-3` | Pending changes (`VM-7`) | The command below | `PH4-AC-1` | No output | Pass on 2026-12-21: no pending changes; `origin/dev`, `origin/staging` and `origin/main` plan/deploy files match |
| `V-4` | Unmerged branches and open pull requests (`VM-7`) | The command below. Then read the deploy files of each listed branch: the search does not see `.sql.gz` files, tables named in variables or functions that insert rows. Run `gh pr list -R humlab-sead/sead_change_control --state open` to find pull requests from forks | `PH4-AC-1` | Every branch that inserts tracked rows is on hold | Pass on 2026-12-21: #429 (`tbl_units`) and #523 (`tbl_sample_types`) are drafts; other reviewed branches do not insert tracked rows |
| `V-5` | Open Clearinghouse submissions (`VM-7`) | The query below, on staging. On production too, if it has the `clearing_house` schema | `PH4-AC-1` | No output, or only submissions on hold | Pass on 2026-12-21: no matching submissions on staging or production |
| `V-6` | Changed documents | From the repository root: `lychee --offline --no-progress --root-dir . docs/proposals/done/CUTOVER_AND_DEPLOYMENT/*.md docs/proposals/done/CUTOVER_AND_DEPLOYMENT/freeze/*.md`. Review that the record has owner, date, time, databases, commit, check results and both CSV links, and no address, port or user name | `PH4-AC-1` | 0 errors; the record is complete | Pass on 2026-12-21: 317 links checked, 0 errors; the freeze record has the required details and no server address, port or user name |

Set the connection before each query. Passwords come from `~/.pgpass`. Run `V-2` and `V-5` from this folder:

```bash
export PGHOST=<host> PGPORT=<port> PGUSER=<read-only role> PGDATABASE=<database>
```

`V-2`, for staging. Use `start_production.csv` for production. During Area 1, write to `/tmp` instead:

```bash
psql -X -w -v ON_ERROR_STOP=1 -v tables="$(paste -sd, freeze/tracked_tables.txt)" -f freeze/freeze_state.sql > freeze/start_staging.csv
echo "exit status $?"; grep -c '^tbl_' freeze/start_staging.csv; grep MISSING freeze/start_staging.csv
```

`V-3`, from the `sead_change_control` root, with the connection set to staging. It prints changes that are in a plan on `origin/dev` but not deployed. `staging` and `main` have the same plans as `dev` on 2026-12-19; the last command must confirm that by printing nothing.

```bash
git fetch origin
comm -23 \
  <(for f in $(git ls-tree -r --name-only origin/dev | grep '^[a-z_]*/sqitch.plan$'); do
      git show "origin/dev:$f" | awk -v p="${f%%/*}" '/^[0-9A-Za-z]/ {print p "|" $1}'
    done | LC_ALL=C sort -u) \
  <(psql -X -w -At -c "select project, change from sqitch.changes" | LC_ALL=C sort -u)
for b in staging main; do git diff --stat origin/dev "origin/$b" -- '*/sqitch.plan' '*/deploy'; done
```

`V-4`, from the `sead_change_control` root. It lists the deploy files of each unmerged branch, and below them each line that inserts into a tracked table. Set `list` to the full path of `tracked_tables.txt`.

```bash
tables=$(paste -sd'|' "$list")
for b in $(git for-each-ref --no-merged origin/dev --format='%(refname:short)' refs/remotes/origin); do
  files=$(git diff --name-only "origin/dev...$b" -- '*/deploy/*' 2>/dev/null); [ -z "$files" ] && continue
  echo "$b"; echo "$files" | sed 's/^/  /'
  git diff "origin/dev...$b" -- '*/deploy/*' | grep -inE "^\+.*(insert into|copy|merge into) +(public\.)?($tables)\b" | sed 's/^/    /'
done
```

`V-5`. It prints submissions that are neither accepted nor rejected and have no deployed change of the same name:

```bash
psql -X -w -At -c "select s.submission_name, s.status_text from clearing_house.tbl_clearinghouse_submissions s
  where s.submission_state_id not in (4, 5) and not exists (select from sqitch.changes c where c.change = s.submission_name)"
```

**Comparison for phases 5 and 6.** Not run in this phase. Run `V-2` again into `now.csv`, then compare the tables. No output means that no count or highest ID has changed:

```bash
diff <(grep '^tbl_' freeze/start_staging.csv) <(grep '^tbl_' now.csv)
```

## Deliverables

| Deliverable | Target (in this folder unless stated) | Task IDs | Completion evidence |
|---|---|---|---|
| Start state query and table list | `freeze/freeze_state.sql` `NEW`, `freeze/tracked_tables.txt` `NEW` | `T1.1` | `V-1` |
| Start state files | `freeze/start_staging.csv` `NEW`, `freeze/start_production.csv` `NEW` | `T2.3` | `V-2` |
| Freeze record | `freeze/FREEZE_START_STATE.md` `NEW` | `T1.2`, `T2.1`–`T2.3` | `V-6` |
| Pull request on hold | `sead_change_control` #429 | `T1.3` | `V-4` |
| Gate 4 result | [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) | `T3.1` | Dated result with owner |
| Updated phase plan | [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) | `T3.1` | Current Position and the handoffs of phases 5 and 6 |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Prepare the record and the hold | Done | None | Completed 2026-12-21: `V-1`, `V-2` and `V-4` passed; #429 and #523 are drafts; preparation record added |
| Area 2: Start the freeze | Done | Area 1; gates 2 and 3 | `T2.1`–`T2.3` complete. `V-2`–`V-6` pass |
| Area 3: Pass gate 4 | Done | Area 2 | Gate 4 passed; the proposal, phase plan, freeze record and task plan agree. `V-6` passes |

## Definition Of Done

* [x] `PH4-AC-1` has the evidence listed in Acceptance-Criteria Coverage.
* [x] `V-1` to `V-6` pass, with their dates recorded.
* [x] Gates 2 and 3 were recorded as passed before `T2.1`.
* [x] The start state of staging and production was taken on the same day as the check for pending changes.
* [x] No database was written, and the record has no server address, port or user name.
* [x] The gate 4 result is recorded, with owner and date, and the handoffs of phases 5 and 6 are updated.
* [x] Deviations from this plan are recorded here.

## Risks And Open Questions

No open question changes the work. The owner's answers in `T1.2` and `T1.3` decide which databases are read and how #429 is held.

**Risks:**

- **The start state of production is of no use once production is replaced.** Phase 5 replaces it with a copy of S, and phase 6 compares only afterwards. Rows inserted into production during the freeze would then be lost without a trace. `T3.1` therefore adds a comparison right before the replacement to phase 5.
- **Production may hold rows that staging lacks.** The two CSV files can show a difference in counts or highest IDs, but not which rows differ. They do not replace the check that the cutover proposal requires before gate 5.
- **The comparison misses some changes.** It does not show updates, or an insert that is matched by a deletion and uses an ID below the highest. `D13` chose counts and highest IDs, so this is accepted.
- **A pull request opened during the freeze is not caught here.** The hold on data entry covers it, and the comparison in phase 6 would show the inserted rows.
