# Cut Over SEAD To SIMS-Issued Identities

## Status

- Proposed cutover — draft for review
- Scope: the order and gates for switching SEAD to SIMS-issued identities
- Goal: one ordered list of prerequisites that several owners can follow

Replaces the SIMS-SEAD trust-contract adoption proposal. The designs are in the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) and [project scope](PROJECT_PROVIDER_SCOPE_CUTOVER.md) documents. Depends on [Write fixed IDs for tracked tables in all Sqitch changes](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md) in `sead_change_control`.

## Summary

Cut over in a fixed order: prepare SEAD and the software, stop other ID issuers, create the new SEAD starting point, backfill, then enable projects one at a time. SEAD changes go through Sqitch change requests in `sead_change_control`.

## Problem

The work spans Shape Shifter, the Authority Service and SEAD change control. Done out of order it allocates IDs that SEAD already uses, or creates identities that cannot be linked.

## Scope

- order and gates
- SEAD release prerequisites and the new starting point
- the manual rule for regenerated packages

## Non-Goals

- design of the backfill, identity lifecycle or project assignments
- SEAD database integrity, which stays SEAD's responsibility
- automated deployment

## Current Behavior

- SEAD still issues IDs from its own sequences.
- The submission model change requests (`20260830_*`) are in the `sead_model` plan after its latest tag.
- The submission migration copies `tbl_dataset_masters` into `tbl_data_providers` and, since 2026-12-07, calls its wrapper function `fn_migrate_submission_datasets`. The copy does not set `data_provider_code`, which is a bug tracked in [sead_change_control#484](https://github.com/humlab-sead/sead_change_control/issues/484). The column is nullable in the table definition, which is a bug tracked in [#485](https://github.com/humlab-sead/sead_change_control/issues/485). The SEAD snapshot of 2026-11-19 has no provider rows.
- The [BugsCEP site realignment](https://github.com/humlab-sead/sead_change_control/issues/460) is delivered in `sead_change_control` and passed a staging build from empty (checked 2026-12-09). Renumbering of existing databases was tested only in a scratch container. Production is not realigned, which was not checked. Whether the change is in a tagged release was not checked.
- Both artifact strategies passed the [PostgreSQL contract validation](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md) for submissions and datasets, with a SIMS test double. Live Authority Service allocation has not been verified by that run.

## Proposed Design

Each gate must pass before the next starts. Record who passed it and when.

| Gate | Work | Passes when |
|---|---|---|
| 1. Decisions | Resolve the open questions of the identity lifecycle proposal | Each has a recorded answer |
| 2. SEAD prerequisites | Deploy the [fixed IDs for tracked tables](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md), the submission schema, any required legacy migration and compatibility behavior, provider rows with codes (issues [#484](https://github.com/humlab-sead/sead_change_control/issues/484) and [#485](https://github.com/humlab-sead/sead_change_control/issues/485) closed), the site realignment and a UUID column on every tracked table | Present in the database that becomes S |
| 3. Software | Release the backfill procedure, coverage check, the [guards in generated change requests](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md#links-to-rows-from-earlier-deliveries), the SIMS rule for approved IDs, SIMS support for ID `0`, identity policy changes and SIMS UUIDs in packages; change the writers and change requests that issue tracked IDs or rely on ID or UUID defaults | Acceptance checks pass on a disposable database |
| 4. Freeze | Stop all inserts into tracked tables, in staging and production | No pending change request inserts tracked rows |
| 5. Starting point | Drop the ID and UUID defaults, dump the database, make the dump the new starting point, and replace production and every other database that must match SIMS with a copy | [State S](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#starting-state-s) is met, and a later change request deploys on a build from the dump |
| 6. Backfill | Backfill and initialize allocators | Coverage check is clean |
| 7. Enable allocation | Enable the required operations in the Authority Service identity policy | A test change request with live SIMS allocation deploys and the coverage check is clean |
| 8. Projects | Enable one project at a time, using the [project checklist](PROJECT_PROVIDER_SCOPE_CUTOVER.md) | Each project's checklist is complete |

### Staging and production

Staging and production share one identity database, so the cutover covers both. The backfill makes the IDs and UUIDs of S permanent for both, so production must hold the values of S before gate 6. It gets them the usual way, as a copy of staging, in gate 5. The real identity database is first written at gate 6; rehearsals use a copy of it. The gate 7 test change request uses real IDs and reaches production with the next copy of staging, so it must be one that can be released.

The freeze lasts until gate 6 passes. From then on, only change requests that use SIMS-issued IDs and UUIDs may insert tracked rows. Provider rows belong to the backfill entity set, so they must be part of S. [Allow new classifier rows](../ALLOW_NEW_CLASSIFIER_ROWS.md) follows after gate 7.

### Regenerated packages

Before a regenerated package is added to the Sqitch plan, withdraw the earlier package for the same submission, and record who checked this. A SIMS Binding Set status does not revoke generated SQL. A package that is already deployed is not withdrawn; correct it with a new change request.

Placeholder changes for exports that Shape Shifter has not generated yet, which are the three Glykou changes and the Strucke pilot change in the `isotope` plan, are removed from the Sqitch plan before S is built. Each export is added after gate 6 as a new change request that uses SIMS-issued IDs and UUIDs.

### If a gate fails

Stop there. Before gate 6, nothing in SIMS needs to be undone. A failed backfill writes nothing. After gate 7, stop a project as described in its checklist.

## Alternatives Considered

- **Backfill without a freeze:** other writers could add rows or take IDs between the backfill and allocation.
- **Switch all projects at once:** a wrong provider row or key contract would affect every project.

## Risks And Tradeoffs

- The freeze blocks SEAD data deliveries for as long as gates 4 to 7 take. Inserts resume only through SIMS. Its length is not measured.
- Gates depend on owners in three repositories. Unassigned owners will stall the sequence.

## Testing And Validation

Rehearse gates 2 to 7 on a disposable copy of the target database and a copy of the identity database before running them on the real ones.

## Acceptance Criteria

- `P-AC-1` Every gate has a recorded result, owner and date, and no gate started before the previous one passed.
- `P-AC-2` No tracked row is inserted in staging or production between the start of the freeze and the end of gate 6.
- `P-AC-3` Gate 7 includes a deployed change request that used live SIMS allocation.
- `P-AC-4` No regenerated package enters the Sqitch plan while an earlier package for the same submission is still pending.
- `P-AC-5` Before gate 6, production holds the same value as S in every ID and UUID column of the backfill entity set.

## Open Questions

- Who owns each gate? `TBD`. Resolve at gate 1.
- Which release provides the submission schema, and who owns the legacy compatibility views and their removal? Resolve before gate 2.
- Which code does each migrated provider get? Decided in [#484](https://github.com/humlab-sead/sead_change_control/issues/484), which must be resolved, together with [#485](https://github.com/humlab-sead/sead_change_control/issues/485), before gate 2.
- Which database is built as S? Resolve at gate 1.
- Do the deploy scripts and Sqitch's record of deployed changes work with a starting point taken partway through the plan? Not checked. Resolve before gate 5.
- Which writers and consumers rely on the dropped defaults or are affected by the new UUID columns? Resolve before gate 3.

## Final Recommendation

Follow the eight gates in order, rehearse them on a disposable database, and enable projects one at a time.
