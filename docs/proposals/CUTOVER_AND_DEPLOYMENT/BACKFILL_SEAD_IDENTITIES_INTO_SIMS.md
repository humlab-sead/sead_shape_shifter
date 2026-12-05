# Backfill Existing SEAD Identities Into SIMS

## Status

- Approved 2026-12-04 by Roger Mähler; not implemented
- Scope: one all-or-nothing backfill of existing SEAD identities into `sead_identity`, the SEAD state it reads from, allocator initialization, and coverage checks
- Goal: every existing SEAD row of a SIMS-tracked entity can be linked through SIMS, and no new allocation reuses an existing ID

Related: the [cutover plan](SEAD_IDENTITY_CUTOVER.md) orders this work, and [identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) covers rows added later. [Allow new classifier rows](../ALLOW_NEW_CLASSIFIER_ROWS.md) depends on this backfill.

## Summary

Prepare SEAD in a fixed state, called S, where every tracked row has an explicit integer ID and UUID. A dump of S becomes the new starting point for SEAD builds. One generic procedure, driven by a list of `(entity type, table, ID column, UUID column)`, then copies those IDs and UUIDs into SIMS in one transaction. It changes nothing in SEAD. Any conflict rolls back the whole backfill.

The backfill makes the IDs and UUIDs in S permanent. Pending ID corrections, currently the [BugsCEP site realignment](https://github.com/humlab-sead/sead_change_control/issues/460), must therefore be part of S.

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

- cutover order and deployment; see the [cutover plan](SEAD_IDENTITY_CUTOVER.md)
- SEAD writer changes and rows added after cutover; see [identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md)
- writing the SEAD change requests that produce S
- replaying the history before S with identical values
- enabling SIMS operations in `identity_policy.yml`
- creating source identities, submissions or binding sets for existing rows
- SIMS reading SEAD tables at runtime
- cross-schema foreign keys

## Current Behavior

Checked on 2026-12-04 against the standard target model, [docs/sead/columns.csv](../../sead/columns.csv) and a SEAD snapshot dumped on 2026-11-19 into the disposable database:

- 75 entities with effective `identity_tracking` of `tracked` or `reconciled` map to a table. Each has its own table and a single integer primary key equal to its `public_id`. `abundance_element_group` has no table.
- Those 75 tables hold roughly 182,000 rows.
- 18 of the tables have a required UUID column, and 57 have none, among them `tbl_physical_samples`. All 82,017 existing values are unique, also across tables.
- SEAD builds can start from a database dump; `bin/deploy-staging` in `sead_change_control` uses `starting_point/sead_master_9_public.sql.gz` by default.
- Five tables contain ID `0`: `project`, `project_stage`, `project_type`, `record_type` and `value_type`. The resolve request requires `approved_aggregate_id > 0`.
- Some change control payloads supply UUID values, for example for value types, value classes and the datasets of the Lund living trees submission. No other UUIDs have been published from SEAD.
- Six tables are empty: `chronology`, `colour`, `data_provider`, `dating_material`, `submission` and `submission_task`.
- Sequences do not reliably follow the data. Of 68 tables with a sequence, 23 sequences are behind the highest ID, and 3 are past it (all on empty tables). Sequences of tables outside the entity set were not checked.
- The identity policy lists 9 of the 75 entities, and names the taxon entity `taxa_tree_master` where the target model says `taxa`.
- Backfilled identities have no content hash. SIMS answers the first change detection for such an identity with `insert` and stores the hash. The Shape Shifter ingester was not seen to call change detection.

### Pending site ID correction

From the [site identity mismatch investigation](https://github.com/humlab-sead/sead_change_control/tree/site-identity-mismatch-realignment/docs/investigations/site-identity-mismatch) in `sead_change_control`:

- The 2023 BugsCEP full import ran with an empty `bugs_import.bugs_trace`, so it inserted every site again with a new `site_id`.
- 1,297 sites are to move from IDs in `4235–5531` back to their 2019 IDs in `2101–3402`. 113 newer sites keep IDs in `5532–5644`.
- The 2019 rows no longer exist, so this is a renumbering, not a merge of duplicates.
- The correction is not delivered. On 2026-12-04 issue [#460](https://github.com/humlab-sead/sead_change_control/issues/460) was open, the corrected import payload was committed on a branch with no pull request, and the corrective change request for existing databases was uncommitted in the local checkout.
- The snapshot used above is not realigned: 1,297 sites are in `4235–5531` and none in `2101–3402`.
- The 2023 payload inserts no `site_uuid`. The column defaults to `uuid_generate_v4()`, so a database rebuilt from the change control plan gets different site UUIDs. The corrective change request renumbers rows in place.

## Proposed Design

### Entity set and names

The set is every `tracked` or `reconciled` entity in the standard target model that has a table. The SIMS entity type is the target model entity name. This settles two mappings: `tbl_physical_samples` is `sample`, and `tbl_taxa_tree_master` is `taxa`. The policy entry `taxa_tree_master` is renamed.

The list is generated from the target model and the schema reference, so an added entity does not need new backfill code.

Other `child` entities and `derived` entities are not tracked. They get no SIMS identity, UUID or allocator, and keep their serial IDs in SEAD.

### Starting state S

S is one SEAD database state, produced through change control, in which:

- all pending ID corrections are applied
- every table in the entity set has a UUID column that is `NOT NULL`, with values that are unique across all these tables
- new UUID columns are named `<name>_uuid`, as `site_uuid` is for `site_id`; existing column names are kept
- the ID and UUID columns of these tables have no default; sequence objects are kept
- every sequence of a table outside the entity set is reset so that its next value is above the table's highest ID

Defaults, including random ones, may fill values while S is being built. They are dropped before S is dumped.

A dump of S becomes the new starting point for SEAD builds, and later change requests are deployed on top of it. Existing databases that must match SIMS are replaced by copies of S. The history before S is not replayed to reproduce its values.

### Preconditions

Before writing anything, the backfill aborts when:

- a known ID correction is not applied. For sites, `tbl_sites` still uses one of the 1,297 IDs that the crosswalk (`site_id_map.tsv`) moves away from. The 113 sites that keep their IDs do not count.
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

Each entity type gets an allocator. Its next ID is above the highest of the table's IDs, the table sequence's last issued value and the highest SIMS `aggregate_id` for the type. For an empty table with no issued value it starts at 1. An existing allocator is raised if needed and never lowered.

### All-or-nothing execution

- The backfill runs outside the SIMS service, as one transaction covering every entity type, with the source tables locked against writes.
- A rerun skips rows that already have an identity and adds only new rows.
- The run rolls back completely when a SIMS identity disagrees with its SEAD row on the ID or UUID, when an ID has more than one identity, when a SIMS reservation overlaps a SEAD row, or when a matching identity is invalidated.
- A SIMS identity without a SEAD row is allowed and reported.

One transaction is possible because `sead_identity` and the SEAD tables are in the same database on each target instance.

### Coverage check

A read-only check, runnable on its own, reports: tables in the entity set without a UUID column, SEAD rows without exactly one identity, UUID mismatches, identities that have a SEAD row but are not `materialized`, allocators not above the highest ID, and SIMS identities without a SEAD row. Only the last is informational. No cross-schema foreign keys are added; drift is detected by this check.

A tracked entity added later must therefore come with a UUID column.

### SIMS change for ID `0`

Accept `approved_aggregate_id = 0` in the resolve request. Allocation still never issues `0`. Shape Shifter's SIMS client model must accept the same value.

## Alternatives Considered

- **Mint UUIDs in SIMS and write them back to SEAD:** needs a write-back change request, a rule for which existing values to keep, and a period where SEAD and SIMS disagree.
- **Rewrite the change control history with explicit values:** much work, the values must still be copied from a built database, and deployed databases do not rerun edited scripts.
- **One final change request that sets all UUIDs:** keeps the history in use, but works only if every build assigns the same IDs.
- **UUIDs only for the 18 tables that have a column:** the other identities would exist only in SIMS and be lost in a SIMS reset.
- **Backfill first, renumber afterwards:** SIMS would hold the old IDs. It has no operation that renumbers an identity.
- **One entity type at a time:** smaller runs, but leaves partial states and repeats the verification for each type.
- **Backfill only the policy-listed entities:** enabling another type later would need a new backfill.
- **Adopt on first use:** requires SIMS to read SEAD at request time, and leaves allocators uninitialized.
- **Skip rows with ID `0`:** avoids a SIMS change, but five tables could not be fully linked.
- **Cross-schema foreign keys:** couples SEAD writes to SIMS rows.

## Risks And Tradeoffs

- One conflicting row blocks every entity type. This is intended; the report must name the entity type and ID.
- Locking all source tables blocks SEAD writes for the duration. Run time on a target instance is not measured.
- The UUIDs in S become permanent, including those that came from random defaults.
- Builds from older starting points no longer give databases that match SIMS.
- A database built separately from S has its own UUIDs and must be replaced.
- Anything that relies on the dropped defaults fails until it supplies values.
- A sequence outside the entity set can fall behind again if a later change request inserts explicit IDs.
- Dropping defaults does not stop a writer that calls `nextval` or chooses its own IDs.
- The effect of the new UUID columns on SEAD views, Clearinghouse functions and other consumers has not been checked.
- Verification detects later drift but does not prevent it.
- Backfilled identities are normal SIMS records. Removing them means deleting or invalidating them and resetting allocators.
- The backfill waits for the site realignment.
- IDs stored outside SEAD before the realignment, such as target IDs in Shape Shifter mapping files, become stale for the moved sites.
- The findings come from one snapshot. Counts and conflicts can differ on a target instance.

## Testing And Validation

On a disposable database in state S:

- first run, unchanged rerun, and rerun after adding a row
- each precondition and conflict case, confirming that nothing is written
- a database before the site realignment, which must be rejected
- a table with ID `0` and an empty one
- a table outside the entity set with a sequence behind its data, which must be rejected, then reset and used for an insert
- two databases built from the S dump, compared on all tracked ID and UUID columns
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
- `P-AC-9` Databases built from the S dump hold the same value in every ID and UUID column of the entity set.
- `P-AC-10` In state S, every sequence of a table outside the entity set returns a next value above the table's highest ID, and the backfill writes nothing otherwise.

## Planning Handoff

**Confirmed decisions**

- Every tracked entity has a UUID column.
- `child` and `derived` entities without tracking get no SIMS identity; SEAD assigns their serial IDs.
- SIMS adopts the IDs and UUIDs found in S. The backfill changes nothing in SEAD.
- A dump of S is the new starting point. Older states are not rebuilt to match SIMS.
- ID and UUID defaults are dropped in S, and sequences of tables outside the entity set are reset.
- One all-or-nothing backfill of the full entity set.
- `sead_identity` and the SEAD tables share a database on each target instance.
- SIMS-only identities are allowed; no cross-schema foreign keys.
- Pending ID corrections are part of S. Sites are the only entity whose IDs need correction.

**Preserve**

- SIMS does not read SEAD tables at runtime.
- UUIDs that change control payloads supplied are not replaced.

## Final Recommendation

Build S with the site realignment, a UUID on every tracked entity, no ID or UUID defaults on tracked tables and correct sequences on the others, make its dump the new starting point, backfill the full entity set from it in one transaction, and require a clean coverage check. It replaces entity-by-entity initialization, including the Authority Service proposal [Adopt Existing `site` Rows into SIMS](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_EXISTING_SITE_ADOPTION.md).
