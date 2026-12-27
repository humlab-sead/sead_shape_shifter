# SEAD Identity Cutover State S Record

## Status

Gate 5 passed on 2026-12-27 (Roger Mähler). Record started on 2026-12-25 under the [phase 5 task plan](../SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md). Production was queried read-only on 2026-12-25 with the owner's approval. `CR_s` was deployed to staging on 2026-12-27. Nothing has been written to production.

Decided 2026-12-26 by Roger Mähler: the cutover does not touch production. The comparison with production below is kept only as a record. Gate 5 needs no decision about it.

Changed 2026-12-26: the change request `CR_s` defines state S, instead of a dump, and no database is replaced. The [phase 5 task plan](../SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md) was planned again. Check IDs in the sections dated 2026-12-25 refer to the earlier plan, in which `V-1` was `rows_only_in_first.sh`, `V-2` a comparison of servers and `V-9` a comparison of grants.

## Content comparison and M

Read on 2026-12-26 with the read-only role:

| Check | Result |
|---|---|
| Tracked rows of `sead_staging` and `sead_staging_promotion_514`, compared by ID, without UUIDs, `date_updated` and the `event_date` of submission tasks | 269,524 rows each, no difference |
| Export of entity type, ID and UUID from `sead_staging` | 269,524 lines, 14.6 MB, 6.6 MB with `gzip` |

A new build from empty was then compared with `sead_staging`, as the plan requires before M is exported. The build was made on the disposable server up to `@2026.12`, with literal submission IDs in the changes `20191222_DML_DATASET_SUBMISSION_UPDATE` and `20220916_DDL_RESULTS_CHRONOLOGY`. Those edits were committed afterwards, unchanged, as `ef39e02d` in `sead_change_control`.

| Check, 2026-12-26 | Result |
|---|---|
| `V-1`, tracked rows by ID | 269,524 rows each, no difference |
| `V-3`, `tbl_dataset_submissions` without `date_submitted` | 143,905 rows each, no difference |
| Deployed Sqitch changes | The same 165 in both |
| `V-1` on a copy of the build with two dataset names swapped | Reports both datasets |

M can therefore be exported from staging.

M was exported from `sead_staging` on 2026-12-26, right after the freeze check found no difference from the start state:

| M | Value |
|---|---|
| File in `sead_change_control` | `sead_model/deploy/20261226_DML_SET_TRACKED_IDENTITIES/tracked_identities.csv.gz` |
| Lines | 269,524 |
| SHA-256 of the uncompressed lines | `2a00f38b224d096b6803fc343eb0d2f6591462b27c435cbaeb8f33465f82a782` |
| Duplicate IDs or UUIDs | None |
| Commit | `dcbe4a17` in `sead_change_control`, in pull request #528 |
| Release | v1.27.0 on 2026-12-27, Git tag `@2027.01` on `228e9277`. Only documentation differs from `dcbe4a17` |

First trial of `CR_s`, on copies of the build `sead_staging_before_crs`:

| Copy | Result |
|---|---|
| Unchanged | Deployed in 5 seconds. IDs and UUIDs equal M; no defaults; no sequence behind; 0 backfill findings; other column values unchanged |
| One unit removed | Refused, naming the unit. IDs and UUIDs unchanged |
| One unit added | Refused, naming the unit. IDs and UUIDs unchanged |

Rehearsal on the disposable server, 2026-12-26, commit `dcbe4a17`:

| Database | Result |
|---|---|
| Two new builds from empty | Both equal M. No difference between them in tracked rows |
| Copy of staging | Equals M. No other tracked data differs from staging |
| Build with dataset 90527 removed from the old change, M unchanged | `CR_s` stopped and named the dataset and its two submission tasks |
| Build with the dataset removed from the old change and from M | Differs from the other builds only by those three tracked rows |
| Later change request that requires `CR_s` | Deployed on a build with `CR_s`; refused on a build without it |

The two builds and the copy have no defaults on tracked columns, no sequence behind its data and 0 backfill findings.

## Deployment to staging

2026-12-27, approved by Roger Mähler. Deployed from `main` at `a1bb5dc2` (v1.27.0) with `bin/deploy-staging --deploy-to-tag @2027.01`.

| Check | Result |
|---|---|
| Before: freeze check, open transactions, IDs and UUIDs | No difference from the start state; none open; equal to M |
| Snapshot before `CR_s` | `sead_staging_20261227_before_CR_s.sql.gz`, outside the repositories. SHA-256 `80411309629f6ad127b242a51849f5d3b17eeb77acee96f7c75623153824cf41`. Keep until gate 6 has passed |
| Deployment | `CR_s` is the only change added: 165 changes before, 166 after |
| State S | 71 tables, no ID or UUID default, no sequence behind, 0 backfill findings, verify script passes |
| IDs and UUIDs | 269,524 lines, equal to M |
| Untracked submissions, row counts and highest IDs | Unchanged |
| Services | The staging site, PostgREST, the query API, the JSON API and the Authority Service answered. The Authority Service was checked on its local port, because its public name serves a certificate for another name |

## Databases

From the [freeze start record](../freeze/FREEZE_START_STATE.md). `CR_s` is deployed to staging only, since 2026-12-27.

| Environment | Public site | Database | Services | Whom to tell |
|---|---|---|---|---|
| Staging | `staging.sead.se` | `sead_staging` | PostgREST, SEAD Authority Service | TBD |

Stated by the owner, Roger Mähler, on 2026-12-25:

- Only staging needs to match SIMS at this point.
- Production is created by promoting staging, as a copy.
- Tracked IDs currently differ between staging and production.
- Production's database is named `sead_staging`.
- There is one SIMS, and it reads SEAD staging.

Still open:

- Whom to tell before a change to staging.
- Which SEAD database the deployed Shape Shifter uses. The Authority Service had open connections to staging on 2026-12-27.

The production database is also named `sead_staging`, so the name check in `bin/deploy-staging` does not protect it. Only the server you connect to tells the two apart. Never give `sead_staging` as `--target-db-name` together with `--create-database`: with the default `--on-conflict rename`, the script renames the existing database.

## Servers

| Server | PostgreSQL | Extensions | Roles |
|---|---|---|---|
| Staging | 18.6 | The seven that `V-2` lists are available | Reference |
| Production | 18.6 | Same seven | One role that staging has is missing. Nothing in the staging database is granted to it or owned by it, so a restore does not need it |

## Only in production

Compared on 2026-12-25 with `V-1`. Staging has 165 deployed Sqitch changes and production 160. The freeze had held on both databases: no difference from the start state.

Apart from the `gadm` tables and the Clearinghouse remnant below, no data was found that only production holds. No change request that inserts tracked rows is needed, so the freeze does not have to be lifted.

| Difference | What it is | Assessment |
|---|---|---|
| Rows in `tbl_sample_groups` (1,460), `tbl_site_locations` (2,594), `tbl_site_other_records` (2,358), `tbl_site_references` (2,036) and `bugs_import.bugs_trace` (1,297) | The same rows once the old site IDs are mapped with `site_id_map.tsv` | expected |
| Rows in the analysis value tables: boolean (10,541), categorical (4,871), dating ranges (7,761), identifiers (41), integer (25,289), notes (425), numerical (60) | The same rows when compared through `tbl_analysis_values` | expected |
| Rows in `tbl_analysis_entity_ages` (1,024) | The same ages on the same samples. 4,653 analysis entity IDs point to another physical sample in the two builds | expected |
| Rows in `tbl_dataset_submissions` (13,433) | Only `date_submitted`, the build time, differs | expected |
| Rows in `bugs_import.results_chronology_import` (7,741) and two Clearinghouse log tables (186 and 447) | Data written by each build | not needed |
| Schema `gadm`: three tables, about 51,000 rows | Administrative boundaries loaded by `bin/import_gadm_data.sh`, outside change control. No view or function in the database uses them. Use by applications was not checked. A copy of staging removes them; `./deploy.sh import-gadm` in `sead-deployment` loads them again | for whoever next updates production |
| Two functions and two metadata rows in `clearing_house_commit` | For `spatial_ref_sys`; not in change control; part of the deprecated Clearinghouse | not needed |
| Sqitch change `radiocarbon:20250401_RADIOCARBON_PILOT__COMMIT` | An empty change, since archived | not needed |
| 63 ID defaults and 61 sequences on tracked tables | Production is an older build | expected |
| Grants, and the owner of 44 relations and 3 schemas | The anonymous API role `postgrest_anon` can read 724 relations on production and 242 on staging (`gadm` and `sqitch` not counted); 556 that it can read on production exist on staging but are closed to it there. Production's read access matches what `apply_database_access` in `sead-deployment/deploy.sh` grants. That function runs when the script imports or rebuilds a database; `bin/deploy-staging` does not run it, so a copy of staging lacks these grants. A few other read roles lose some relations too | for whoever next updates production |

`rows_only_in_first.sh` ignores primary keys, so it cannot show whether a measurement moved to another sample. The rows that hang on physical samples or analysis entities were therefore also compared by dataset, sample, sample group and site names: all 914,735 production rows are on staging.

The exported rows are in `~/phase5/rows.txt` on the machine used. `V-1` can recreate them, so delete `~/phase5` once nobody is reading them.

`rows_only_in_first.sh` writes every compared row to temporary files. `/tmp` on the machine used was too small for them, so run it from the plan's folder with `TMPDIR` set to a private folder:

```bash
mkdir -p ~/phase5/tmp && chmod 700 ~/phase5
TMPDIR=~/phase5/tmp bash starting_point/rows_only_in_first.sh "$PRODUCTION" "$STAGING" ~/phase5/rows.txt
```

## Staging before S

Read on 2026-12-25 with the read-only role. These results do not replace the checks that the plan requires. `values_hash` used another output format then, so its hash cannot be compared with that of M.

| Check | Result |
|---|---|
| Freeze held, compared with `start_staging.csv` | No difference |
| `check_state.sql` | 71 tables, 0 ID defaults, 71 UUID defaults; 51 sequences listed |
| Backfill preconditions, Authority Service v2.4.0 | 106 findings: 71 defaults and 35 sequences |
| `values_hash` | 269,524 rows, `24a1e9088a37caec5d6d20b0c63abdd10b062d12207244ebf7b7472a033be99c`, equal in two runs |
| Grants and settings query (`V-9`) | 7 grants, no settings |
| `rows_only_in_first.sh`, against the build `sead_staging_promotion_514` | Only the three tables that `V-1` expects |
| `objects.sql`, against the same build | No difference |

## Noted

The function `public.fn_migrate_submission`, installed by the submission migration, ignores the submission UUID that a caller gives it. The UUID comes from the column default, and once that is dropped, a call that inserts a submission fails. See [sead_change_control#527](https://github.com/humlab-sead/sead_change_control/issues/527).
