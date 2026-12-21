# SEAD Identity Cutover Freeze Record

## Status

Freeze declared on 2026-12-21 at 16:20:41 +01:00. It remains in effect until gate 6 passes. Both start-state CSVs are recorded below.

## Databases in scope

- Staging: public site `staging.sead.se`; database `sead_staging`.
- Production: public site `browser.sead.se`; database `sead_staging`.

The database names are the same, so the environment name distinguishes the two.

## Freeze declaration

- Owner: Roger Mähler (by proxy)
- Data-entry hold: confirmed in effect for staging and production
- `sead_change_control` `origin/dev` at freeze start: `1ff1428f7b86fd1db8f20ba44483e624e74bde28`

## Start-state snapshots

- Staging: [`start_staging.csv`](start_staging.csv). The most recently deployed change is `sead_model:20261219_DML_ADD_UUID_COLUMNS`.
- Production: [`start_production.csv`](start_production.csv). The most recently deployed change is `facet:20261002_DML_ANALYSIS_ENTITY_AGES_PLAIN_BP`.
- Both snapshots contain a row for each of the 71 tracked tables. Production lacks the six tables listed under Preparation checks.

## Pending-change review

- `V-3`: no change in an `origin/dev` Sqitch plan is pending on staging. The `staging` and `main` plan/deploy files match `dev`.
- `V-4`: the tracked-row changes in #429 (`tbl_units`) and #523 (`tbl_sample_types`) are both in draft pull requests. The #429 hold comment is posted. The other unmerged branches reviewed either change facet tables or contain an empty placeholder; they do not insert tracked rows.
- `V-5`: no open Clearinghouse submission without a deployed change was found on staging or production.
- The `sead_change_control` working tree still has an untracked copy of the #523 deploy file. It was not changed or staged.

## Preparation checks

Checked on 2026-12-21:

- The tracked-table list in [`tracked_tables.txt`](tracked_tables.txt) contains 71 tables from staging.
- `V-1` passed: two staging query runs matched apart from the first two lines; an extra missing table was reported as `TABLE OR ID MISSING`; the table list matches the target model.
- `V-2` passed on staging: the read-only query returned 71 tracked tables and no missing tables.
- The owner confirmed that production is read-only and changes only through promotion of staging. With the owner's approval, the read-only production trial returned 71 tracked-table rows; six tables are absent: `tbl_data_providers`, `tbl_property_type_groups`, `tbl_submissions`, `tbl_submission_states`, `tbl_submission_tasks`, and `tbl_submission_task_types`. The `sqitch.changes` registry was readable and returned the last deployed change for each project. The trial output was not retained as a start-state file.
- `V-4` found two open pull requests that insert tracked rows: [sead_change_control#429](https://github.com/humlab-sead/sead_change_control/pull/429) and [sead_change_control#523](https://github.com/humlab-sead/sead_change_control/pull/523). Both are drafts. #429 has a comment explaining the freeze hold and SIMS-issued ID requirements; #523's deploy script still has null SIMS-issued values and refuses to deploy until they are supplied.

Gate 4 passed on 2026-12-21 (Roger Mähler).
