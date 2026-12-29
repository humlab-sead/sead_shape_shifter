# Backfill Existing SEAD Identities Into SIMS

## Status

- Approved 2026-12-04 by Roger Mähler; released in Authority Service v2.2.0; run on the real identity database on 2026-12-27 with v2.4.0 (cutover gate 6)
- Amended 2026-12-26 by Roger Mähler: the change request `CR_s` defines state S, instead of a dump
- Scope: one all-or-nothing backfill of existing SEAD identities into `sead_identity`, the SEAD state it reads from, allocator initialization, and coverage checks
- Goal: every existing SEAD row of a SIMS-tracked entity can be linked through SIMS, and no new allocation reuses an existing ID

Related: the [identity snapshot proposal](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) defines `CR_s` and its snapshot M of all tracked IDs and UUIDs. The [cutover proposal](SEAD_IDENTITY_CUTOVER.md) and its [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) order this work, and [identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) covers rows added later. [Allow new classifier rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md) depends on this backfill. Builds on two completed `sead_change_control` proposals, both released in its v1.24.0: [Write fixed IDs for tracked tables in all Sqitch changes](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md) and [Realign Bugs site IDs](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/REALIGN_BUGS_SITE_IDS/REALIGN_BUGS_SITE_IDS.md).

## Summary

Prepare SEAD in a fixed state, called S, where every tracked row has an explicit integer ID and UUID. The change request `CR_s` creates S, on staging and in every build from empty. One generic procedure, driven by a list of `(entity type, table, ID column, UUID column)`, then copies those IDs and UUIDs into SIMS in one transaction on the identity database. It changes nothing in SEAD. Any conflict rolls back the whole backfill.

The backfill makes the IDs and UUIDs in S permanent. ID corrections, currently the [BugsCEP site realignment](https://github.com/humlab-sead/sead_change_control/issues/460), must therefore be part of S. The realignment is complete and released in `sead_change_control` v1.24.0. Staging was rebuilt with it on 2026-12-17.

## Problem

- SIMS binds an accepted link only to an existing tracked identity. Rows created before SIMS have none.
- Allocation fails for an entity type without an allocator row.
- The only initialization tool is the Authority Service disposable database helper. It covers only `site`, `sample` and `dataset`, and generates random UUIDs, also for tables that have their own.
- Most tracked tables have no UUID column, so their rows have no identifier that is unique across systems.
- Many existing UUIDs are random database defaults, so each build of SEAD from change control gives them different values. SIMS cannot agree with a database that is rebuilt that way.
- Some existing IDs are due to be corrected. Registering them first would give SIMS identities that SEAD no longer matches.
- A partial backfill leaves a store where some entity types work and others fail only when a change request reaches them.

## Scope

- the entity set and its entity-type names
- what the SEAD state S must contain
- backfill of identities and UUIDs, and allocator initialization
- preconditions that reject a database that is not in state S
- coverage checks
- the SIMS change needed to link rows with ID `0`

## Non-Goals

- cutover order and deployment; see the [cutover proposal](SEAD_IDENTITY_CUTOVER.md)
- SEAD writer changes and rows added after cutover; see [identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md)
- writing the SEAD change requests that produce S
- reproducing other values than tracked IDs and UUIDs in a new build
- enabling SIMS operations in `identity_policy.yml`
- creating source identities, submissions or binding sets for existing rows
- SIMS reading SEAD tables at runtime
- cross-schema foreign keys

## Current Behavior

Checked on 2026-12-04 against the standard target model, [docs/sead/columns.csv](../../../sead/columns.csv) and a SEAD snapshot dumped on 2026-11-19 into the disposable database:

- 71 entities with effective `identity_tracking` of `tracked` or `reconciled` map to a table. Each has its own table and a single integer primary key equal to its `public_id`. `abundance_element_group` has no table.
- Those 71 tables hold roughly 165,000 rows. The rebuilt `sead_staging` has 269,524 (checked 2026-12-19).
- 17 of the tables have a required UUID column, and 54 have none, among them `tbl_physical_samples`. All 79,626 existing values are unique, also across tables. Since v1.26.0 of `sead_change_control`, all 71 tables have a required UUID column; a build from empty and the rebuilt staging have no missing or shared value (checked 2026-12-19).
- SEAD builds can start from a database dump. When a dump is chosen, `bin/deploy-staging` in `sead_change_control` uses `starting_point/sead_master_9_public.sql.gz` unless another file is given.
- Five tables contain ID `0`: `project`, `project_stage`, `project_type`, `record_type` and `value_type`. The resolve request accepts `0` from Authority Service v2.2.0; v2.1.0 requires `approved_aggregate_id > 0`.
- Some change control payloads supply UUID values, for example for value types, value classes and the datasets of the Lund living trees submission. No other UUIDs have been published from SEAD.
- In that snapshot, six tables are empty: `chronology`, `colour`, `data_provider`, `dating_material`, `submission` and `submission_task`. The rebuilt staging has rows in the last two and in `data_provider`; three tables are empty (rehearsal of 2026-12-19).
- Sequences do not reliably follow the data. Of 68 tables with a sequence, 23 sequences are behind the highest ID, and 3 are past it (all on empty tables). Sequences of tables outside the entity set were not checked.
- Since v1.24.0 of `sead_change_control` ([fixed IDs](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md), checked 2026-12-17), a build from empty to `@2026.10` gives the ID column of every table in the set no default and no sequence, and every change writes tracked IDs as literal values. UUID defaults are unchanged. Existing databases, including the snapshot, keep their ID defaults and sequences until they are rebuilt. Staging, rebuilt on 2026-12-17, has none on any of the 75 tables (checked 2026-12-17).
- The identity policy in Authority Service v2.2.0 lists all 71 entities and uses the target model name `taxa`. A deployment keeps its own copy of the file (2026-12-20).
- The backfill and coverage check are released in Authority Service v2.2.0. On a local copy of `sead_staging` prepared as state S, the backfill registered 269,524 rows and the coverage check reported nothing (2026-12-19).
- Staging is in state S since 2026-12-27, when `CR_s` (`sead_change_control` v1.27.0) was deployed to it: no ID or UUID column of a tracked table has a default, no sequence of another table is behind its data, and the backfill preconditions report nothing. Its 269,524 tracked rows have the IDs and UUIDs in M.
- The backfill ran on the real identity database on 2026-12-27 with Authority Service v2.4.0. It registered those 269,524 rows and 71 allocators, and the coverage check reported nothing.
- Backfilled identities have no content hash. SIMS answers the first change detection for such an identity with `insert` and stores the hash. The Shape Shifter ingester was not seen to call change detection.

### Site ID correction

From the [site identity mismatch investigation](https://github.com/humlab-sead/sead_change_control/tree/dev/docs/investigations/site-identity-mismatch) in `sead_change_control`:

- The 2023 BugsCEP full import ran with an empty `bugs_import.bugs_trace`, so it inserted every site again with a new `site_id`.
- 1,297 sites are to move from IDs in `4235–5531` back to their 2019 IDs in `2101–3402`. 113 newer sites keep IDs in `5532–5644`.
- The 2019 rows no longer exist, so this is a renumbering, not a merge of duplicates.
- The correction is complete ([proposal](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/REALIGN_BUGS_SITE_IDS/REALIGN_BUGS_SITE_IDS.md), checked 2026-12-17). The released 2023 payload now carries the 2019 IDs, so a fresh build is realigned. The change request `bugs:20261030_DML_REALIGN_BUGS_SITE_IDS`, in the plan under `@2026.10` and released in v1.24.0, renumbers databases that applied the original payload. Two builds from empty to `@2026.10` agreed with the crosswalk for all 1,410 site links.
- Renumbering existing rows was tested only in a scratch container. Staging was rebuilt from empty at v1.24.0 on 2026-12-17, where the change request moves no IDs. Checked the same day: none of its sites is in `4235–5531` and 1,297 are in `2101–3402`.
- Issue [#460](https://github.com/humlab-sead/sead_change_control/issues/460) was closed on 2026-12-09.
- The snapshot used above is not realigned: 1,297 sites are in `4235–5531` and none in `2101–3402`.
- The 2023 payload inserts no `site_uuid`. The column defaults to `uuid_generate_v4()`. Two full builds from the same plan had the same site IDs and different `site_uuid` values, so a rebuilt database gets different site UUIDs.

## Proposed Design

### Entity set and names

The set is every `tracked` or `reconciled` entity in the standard target model that has a table. The SIMS entity type is the target model entity name. This settles two mappings: `tbl_physical_samples` is `sample`, and `tbl_taxa_tree_master` is `taxa`. The policy entry `taxa_tree_master` is renamed.

The list is generated from the target model and the schema reference, so an added entity does not need new backfill code. The current set is listed in [SIMS entity set](SIMS_ENTITY_SET.md).

Other `child` entities and `derived` entities are not tracked. They get no SIMS identity, UUID or allocator, and keep their serial IDs in SEAD.

### Starting state S

S is one SEAD database state, produced through change control, in which:

- all ID corrections are applied
- every table in the entity set has a UUID column that is `NOT NULL`, with values that are unique across all these tables
- each of these UUID columns has the name of the ID column with `_id` replaced by `_uuid`, as `site_uuid` is for `site_id`. Two existing columns are renamed to follow this: `tbl_property_types.uuid` to `property_type_uuid`, and `tbl_value_qualifier_symbols.qualifier_uuid` to `qualifier_symbol_uuid`
- the tracked rows have exactly the IDs and UUIDs in M
- the ID and UUID columns of these tables have no default. A build from empty at v1.24.0 or later already has no ID default or sequence on these tables; sequence objects that exist are kept
- every sequence of a table outside the entity set is reset so that its next value is above the table's highest ID, or is 1 for an empty table. The reset is the last step of `CR_s`. An earlier reset, which set an empty table to 2, made a later change request with a fixed ID fail in a build from an empty database. This one sets it to 1.

Defaults, including random ones, may fill UUIDs before `CR_s`. `CR_s` replaces those UUIDs with the ones in M and drops the defaults.

`CR_s` runs after the last change that inserts tracked rows before S. Later change requests are deployed on top of it. Every database that includes `CR_s` has the same tracked IDs and UUIDs, whether it was built from empty or is an existing database such as staging. A dump of S is optional.

### Preconditions

Before writing anything, the backfill aborts when:

- a known ID correction is not applied. For sites, `tbl_sites` has a row with an ID in `4235–5531`, the 1,297 IDs that the realignment vacated. The 113 sites that keep their IDs in `5532–5644` do not count. A row found there that was added after the realignment must be resolved before M is exported.
- a table in the entity set lacks a UUID column, has a missing UUID, or shares a UUID with another row
- an ID or UUID column of these tables still has a default
- a sequence of a table outside the entity set would return an ID that is already used or lower than the highest one

Vacated IDs in `4235–5531` get no identity. Allocators start above the highest ID, so SIMS never issues them again.

### Identities

For each row:

- `aggregate_id` is the existing primary key, including `0`
- `tracked_identity_uuid` is the row's UUID
- `lifecycle_state` is `materialized`

IDs and UUIDs are not reconciled, remapped, replaced or generated.

### Allocators

Each entity type gets an allocator. Its next ID is above the highest of the table's IDs, the last value issued by the table's sequence when it has one, and the highest SIMS `aggregate_id` for the type. For an empty table with no issued value it starts at 1. An existing allocator is raised if needed and never lowered.

### All-or-nothing execution

- The backfill runs outside the SIMS service. It reads SEAD on one connection, with the source tables locked against writes until the identity transaction ends, and writes every entity type to the identity database in one transaction on a second connection.
- A rerun skips rows that already have an identity and adds only new rows.
- The run rolls back completely when a SIMS identity disagrees with its SEAD row on the ID or UUID, when an ID has more than one identity, when a SIMS reservation overlaps a SEAD row, or when a matching identity is invalidated.
- A SIMS identity without a SEAD row is allowed and reported.

`sead_identity` is in its own identity database, shared by staging and production (see [Store `sead_identity` in its own database](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/done/SIMS_SHARED_IDENTITY_DATABASE/SIMS_SHARED_IDENTITY_DATABASE.md)). Only the identity writes are atomic. The backfill writes nothing to SEAD, so a failed run leaves both databases unchanged. The SEAD locks are released when the run ends.

### Coverage check

A read-only check, runnable on its own, uses both connections and reports: tables in the entity set without a UUID column, SEAD rows without exactly one identity, UUID mismatches, allocators not above the highest ID, and SIMS identities without a SEAD row. Only the last is informational. No cross-schema foreign keys are added; drift is detected by this check.

A tracked entity added later must therefore come with a UUID column.

### SIMS change for ID `0`

Accept `approved_aggregate_id = 0` in the resolve request. Allocation still never issues `0`. Shape Shifter's SIMS client model must accept the same value.

## Alternatives Considered

- **Mint UUIDs in SIMS and write them back to SEAD:** needs a write-back change request, a rule for which existing values to keep, and a period where SEAD and SIMS disagree.
- **Rewrite the change control history with explicit values:** much work, the values must still be copied from a built database, and deployed databases do not rerun edited scripts.
- **Define S by a dump and deploy later changes on top:** the approved design until 2026-12-26. Replaced by one change request that sets all UUIDs, which was first rejected because it works only if every build assigns the same IDs. The fixed IDs of v1.24.0, literal submission IDs and a content comparison now ensure that.
- **UUIDs only for the 18 tables that have a column:** the other identities would exist only in SIMS and be lost in a SIMS reset.
- **Backfill first, renumber afterwards:** SIMS would hold the old IDs. It has no operation that renumbers an identity.
- **One entity type at a time:** smaller runs, but leaves partial states and repeats the verification for each type.
- **Backfill only the policy-listed entities:** enabling another type later would need a new backfill.
- **Adopt on first use:** requires SIMS to read SEAD at request time, and leaves allocators uninitialized.
- **Skip rows with ID `0`:** avoids a SIMS change, but five tables could not be fully linked.
- **Cross-schema foreign keys:** couples SEAD writes to SIMS rows.

## Risks And Tradeoffs

- One conflicting row blocks every entity type. This is intended; the report must name the entity type and ID.
- Locking all source tables blocks SEAD writes until the identity transaction ends. Run time on a target instance is not measured.
- The UUIDs in S become permanent, including those that came from random defaults.
- A database that does not include `CR_s` has other UUIDs than SIMS. `CR_s` must not be deployed to one from an older build, in which an ID can point to another row; build it again or replace it with a copy.
- Anything that relies on the dropped defaults fails until it supplies values.
- A sequence outside the entity set can fall behind again if a later change request inserts explicit IDs.
- Dropping defaults does not stop a writer that calls `nextval` or chooses its own IDs.
- Decided 2026-12-19 by Roger Mähler: no consumer is affected by the new UUID columns. A deviation is handled as a bug.
- Verification detects later drift but does not prevent it.
- Backfilled identities are normal SIMS records. Removing them means deleting or invalidating them and resetting allocators.
- The backfill needs a realigned database. A build from empty, such as staging since 2026-12-17, is realigned.
- IDs stored outside SEAD before the realignment, such as target IDs in Shape Shifter mapping files, become stale for the moved sites.
- The findings come from one snapshot. Counts and conflicts can differ on a target instance.

## Testing And Validation

On a disposable database in state S:

- first run, unchanged rerun, and rerun after adding a row
- each precondition and conflict case, confirming that nothing is written
- a database before the site realignment, which must be rejected
- a table with ID `0` and an empty one
- a table outside the entity set with a sequence behind its data, which must be rejected, then reset and used for an insert
- two databases built from empty that include `CR_s`, compared with M
- allocators below, equal to and above the highest ID
- after the run, one accepted link resolves through SIMS, including one with ID `0`, and one allocation returns an ID above every existing one

## Acceptance Criteria

- `P-AC-1` Every row of every entity in the set has exactly one `materialized` identity with its existing primary key as `aggregate_id`.
- `P-AC-2` For every such row, `tracked_identity_uuid` equals the SEAD UUID.
- `P-AC-3` Every entity type in the set has an allocator whose next ID is above its table IDs, sequence value and SIMS IDs.
- `P-AC-4` Any conflict leaves SIMS unchanged and names the entity type and ID.
- `P-AC-5` A rerun without new SEAD rows changes nothing, and with new rows adds only those.
- `P-AC-6` The coverage check passes after a successful backfill, and does not fail on SIMS-only identities.
- `P-AC-7` An accepted link to an existing row with ID `0` binds through SIMS.
- `P-AC-8` The backfill writes nothing on a database where the site realignment is pending, a UUID is missing or duplicated, or an ID or UUID default remains, and says why.
- `P-AC-9` Databases that include `CR_s` hold the values in M in every ID and UUID column of the entity set.
- `P-AC-10` In state S, every sequence of a table outside the entity set returns a next value above the table's highest ID, or 1 for an empty table, and the backfill writes nothing otherwise.

## Planning Handoff

**Confirmed decisions**

- Every tracked entity has a UUID column.
- `child` and `derived` entities without tracking get no SIMS identity; SEAD assigns their serial IDs.
- SIMS adopts the IDs and UUIDs found in S. The backfill changes nothing in SEAD.
- `CR_s` defines S, and an empty database stays a valid starting point for builds (2026-12-26). Databases that do not include it do not match SIMS.
- ID and UUID defaults are dropped in S, and sequences of tables outside the entity set are reset.
- One all-or-nothing backfill of the full entity set.
- `sead_identity` is in its own identity database, shared by staging and production. The backfill reads SEAD and writes the identity database over two connections; only the identity writes are one transaction.
- SIMS-only identities are allowed; no cross-schema foreign keys.
- ID corrections are part of S. Sites are the only entity whose IDs need correction. The site correction and the fixed tracked IDs are released in `sead_change_control` v1.24.0.
- Decided 2026-12-19 by Roger Mähler: the backfill procedure and coverage check are in `sead_authority_service`.

**Preserve**

- SIMS does not read SEAD tables at runtime.
- UUIDs that change control payloads supplied are not replaced.

## Final Recommendation

Build S with the site realignment, a UUID on every tracked entity, no ID or UUID defaults on tracked tables and correct sequences on the others, by means of `CR_s`, backfill the full entity set from staging in one transaction, and require a clean coverage check. It replaces entity-by-entity initialization, including the Authority Service proposal [Adopt Existing `site` Rows into SIMS](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_EXISTING_SITE_ADOPTION.md).
