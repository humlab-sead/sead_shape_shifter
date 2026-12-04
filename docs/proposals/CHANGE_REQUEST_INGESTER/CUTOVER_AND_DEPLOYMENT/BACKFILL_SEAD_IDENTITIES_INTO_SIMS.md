# Backfill Existing SEAD Identities Into SIMS

## Status

- Proposed change — draft for review
- Scope: one all-or-nothing backfill of existing SEAD identities into `sead_identity`, allocator initialization, a UUID write-back to SEAD, and coverage checks
- Goal: every existing SEAD row of a SIMS-tracked entity can be linked through SIMS, and no new allocation reuses an existing ID

Related: [SIMS-SEAD trust-contract adoption](SIMS_SEAD_TRUST_CONTRACT_ADOPTION_PROPOSAL.md) covers writer changes, cutover and deployment. [Allow new classifier rows](../../ALLOW_NEW_CLASSIFIER_ROWS.md) depends on this backfill.

## Summary

Backfill the integer IDs of all tracked SEAD entities into SIMS in one transaction, using one generic procedure driven by a list of `(entity type, table, ID column, UUID column)`. SIMS keeps the UUIDs that change control payloads supply and mints new ones for the rest. A SEAD change request then writes the minted UUIDs back to SEAD. Any conflict rolls back the whole backfill.

The backfill makes existing IDs permanent. Pending ID corrections, currently the [BugsCEP site realignment](https://github.com/humlab-sead/sead_change_control/issues/460), must be applied to a database before it is backfilled.

This proposal takes over the backfill and coverage decisions from the trust-contract proposal and an earlier operational plan, and widens them from six tables to the full entity set.

## Problem

- SIMS binds an accepted link only to an existing tracked identity. Rows created before SIMS have none.
- Allocation fails for an entity type without an allocator row.
- The only initialization tool is the Authority Service disposable database helper. It covers `site`, `sample`, `dataset` and `analysis_entity`, and generates random UUIDs, also for tables that have their own.
- Many existing UUIDs are random database defaults, so each build of SEAD from change control gives them different values.
- Some existing IDs are due to be corrected. Registering them first would give SIMS identities that SEAD no longer matches.
- A partial backfill leaves a store where some entity types work and others fail only when a change request reaches them.

## Scope

- the entity set and its entity-type names
- backfill of identities and UUIDs, and allocator initialization
- a SEAD change request that writes minted UUIDs back to SEAD
- a precondition that rejects a database with a pending ID correction
- coverage checks
- removal of `analysis_entity` from the identity policy
- the SIMS change needed to link rows with ID `0`

## Non-Goals

- SEAD writer changes, sequence retirement, cutover and deployment
- performing ID corrections in SEAD
- enabling SIMS operations in `identity_policy.yml`
- creating source identities, submissions or binding sets for existing rows
- SIMS reading SEAD tables at runtime
- cross-schema foreign keys
- SIMS identities or UUIDs for analysis entities

## Current Behavior

Checked on 2026-12-04 against the standard target model, [docs/sead/columns.csv](../../../sead/columns.csv) and a SEAD snapshot dumped on 2026-11-19 into the disposable database:

- 75 entities with effective `identity_tracking` of `tracked` or `reconciled` map to a table. Each has its own table and a single integer primary key equal to its `public_id`. `abundance_element_group` has no table.
- Those 75 tables hold roughly 182,000 rows.
- `analysis_entity` is a `child` of `dataset` in the target model. The change request asks SIMS for no ID for it: the `inline_staging` strategy leaves the ID to deployment. The identity policy still allows `allocate_new` for it.
- 18 of the tables have a required UUID column. All 82,017 values are unique, also across tables. `tbl_physical_samples` has none.
- Five tables contain ID `0`: `project`, `project_stage`, `project_type`, `record_type` and `value_type`. The resolve request requires `approved_aggregate_id > 0`.
- Some change control payloads supply UUID values, for example for value types, value classes and the datasets of the Lund living trees submission. No other UUIDs have been published from SEAD.
- Six tables are empty: `chronology`, `colour`, `data_provider`, `dating_material`, `submission` and `submission_task`.
- Sequences do not reliably follow the data. Of 68 tables with a sequence, 23 sequences are behind the highest ID, and 3 are past it (all on empty tables).
- The identity policy lists 9 of the 75 entities, and names the taxon entity `taxa_tree_master` where the target model says `taxa`.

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

`analysis_entity` is not tracked. It gets no identity, UUID or allocator, and its identity policy entry is removed. SEAD assigns its IDs.

### Precondition: no pending ID corrections

Before writing anything, the backfill checks each known correction and aborts if it is not applied. For sites, it aborts when `tbl_sites` still uses any of the 1,297 IDs that the crosswalk (`site_id_map.tsv`) moves away from. The 113 sites that keep their IDs do not count. A database built from the corrected payload passes the same check.

Vacated IDs in `4235–5531` get no identity. Allocators start above the highest ID, so SIMS never issues them again.

### Identities

For each row:

- `aggregate_id` is the existing primary key, including `0`
- `tracked_identity_uuid` is the row's UUID if a change control payload supplies it, and otherwise a new UUID minted by SIMS
- `lifecycle_state` is `materialized`

IDs are not reconciled, remapped or replaced.

### Supplied UUIDs

A UUID is supplied when two independent builds of SEAD from the change control plan give the row the same value. Database defaults differ between the builds. The backfill takes this list of `(table, ID, UUID)` as input. A listed row with a different UUID in the database is a conflict.

### Allocators

Each entity type gets an allocator. Its next ID is above the highest of the table's IDs, the table sequence's last issued value and the highest SIMS `aggregate_id` for the type. For an empty table with no issued value it starts at 1. An existing allocator is raised if needed and never lowered.

### All-or-nothing execution

- The backfill runs outside the SIMS service, as one transaction covering every entity type, with the source tables locked against writes.
- A rerun skips rows that already have an identity and adds only new rows.
- The run rolls back completely when a SIMS identity disagrees with its SEAD row on the ID or on a supplied UUID, when an ID has more than one identity, when a SIMS reservation overlaps a SEAD row, or when a matching identity is invalidated.
- A SIMS identity without a SEAD row is allowed and reported.

One transaction requires `sead_identity` and the SEAD tables in the same database. This must be confirmed on each target instance.

### UUID write-back

A SEAD change request, generated from SIMS and deployed through change control, sets each minted UUID on its SEAD row.

- It covers every minted UUID whose table has a UUID column.
- It runs as one transaction, matches rows by integer ID, and aborts unless every exported row matches exactly one SEAD row.
- It is ordered after the site realignment.
- Only one SIMS instance mints these UUIDs. Another instance is backfilled after the change request is deployed to its SEAD database, and then keeps the UUIDs it finds there, because they are now supplied.
- The minting instance must keep its identities until the change request is deployed.

### Coverage check

A read-only check, runnable on its own, reports: SEAD rows without exactly one identity, UUID mismatches, identities not `materialized`, allocators not above the highest ID, and SIMS identities without a SEAD row. Only the last is informational. UUID mismatches are expected between the backfill and the write-back, and are failures afterwards. No cross-schema foreign keys are added; drift is detected by this check.

### SIMS change for ID `0`

Accept `approved_aggregate_id = 0` in the resolve request. Allocation still never issues `0`. Shape Shifter's SIMS client model must accept the same value.

## Alternatives Considered

- **Backfill first, renumber afterwards:** SIMS would hold the old IDs. It has no operation that renumbers an identity, so the coverage check would fail and existing bindings would point at vacated IDs.
- **One entity type at a time:** smaller runs, but leaves partial states and repeats the verification for each type.
- **Backfill only the policy-listed entities:** enabling another type later would need a new backfill.
- **Adopt on first use:** requires SIMS to read SEAD at request time, and leaves allocators uninitialized.
- **Keep every existing UUID:** needs one chosen database whose random defaults become permanent, and still a SEAD change request to make rebuilds reproduce them.
- **Mint new UUIDs for all rows:** replaces supplied UUIDs that source systems may hold.
- **Skip rows with ID `0`:** avoids a SIMS change, but five tables could not be fully linked.
- **Cross-schema foreign keys:** couples SEAD writes to SIMS rows.

## Risks And Tradeoffs

- One conflicting row blocks every entity type. This is intended; the report must name the entity type and ID.
- Locking all source tables blocks SEAD writes for the duration. Run time on a target instance is not measured.
- SEAD and SIMS disagree on minted UUIDs until the write-back is deployed.
- Rows inserted later by payloads that omit the UUID get new random defaults, until SEAD writers take UUIDs from SIMS. Each needs a rerun and another write-back.
- UUIDs of entities whose table has no UUID column exist only in SIMS. A SIMS reset replaces them.
- Verification detects later drift but does not prevent it. Until SEAD stops issuing IDs, a SIMS allocation can collide with a newer SEAD row.
- Backfilled identities are normal SIMS records. Removing them means deleting or invalidating them and resetting allocators.
- The backfill now waits for the site realignment.
- IDs stored outside SEAD before the realignment, such as target IDs in Shape Shifter mapping files, become stale for the moved sites.
- The findings come from one snapshot. Counts and conflicts can differ on a target instance.

## Testing And Validation

On a disposable database restored from SEAD:

- first run, unchanged rerun, and rerun after adding a row
- each conflict case, confirming that nothing is written
- a database before the site realignment, which must be rejected, and the same database after it
- a table with a UUID column, one without, one with ID `0`, and an empty one
- supplied and default UUIDs in the same table
- the write-back change request, and two builds that include it giving identical UUIDs
- allocators below, equal to and above the highest ID
- after the run, one accepted link resolves through SIMS, including one with ID `0`, and one allocation returns an ID above every existing one

## Acceptance Criteria

- `P-AC-1` Every row of every entity in the set has exactly one `materialized` identity with its existing primary key as `aggregate_id`.
- `P-AC-2` `tracked_identity_uuid` equals the SEAD UUID for every supplied value before the write-back, and for every row of a table with a UUID column after it.
- `P-AC-3` Every entity type in the set has an allocator whose next ID is above its table IDs, sequence value and SIMS IDs.
- `P-AC-4` Any conflict leaves SIMS unchanged and names the entity type and ID.
- `P-AC-5` A rerun without new SEAD rows changes nothing, and with new rows adds only those.
- `P-AC-6` The coverage check reports no missing identity after a successful backfill, no mismatch after the write-back, and does not fail on SIMS-only identities.
- `P-AC-7` An accepted link to an existing row with ID `0` binds through SIMS.
- `P-AC-8` The backfill writes nothing on a database where the site realignment is pending, and says so.
- `P-AC-9` Two builds of SEAD that include the write-back change request have identical values in every covered UUID column.
- `P-AC-10` The backfill creates no identity or allocator for `analysis_entity`, and SIMS does not offer to allocate it.

## Planning Handoff

**Confirmed decisions**

- One all-or-nothing backfill of the full entity set.
- Existing IDs are kept. UUIDs supplied by change control payloads are kept; others are minted by SIMS and written back to SEAD.
- No UUIDs have been published from SEAD beyond those supplied in payloads.
- `analysis_entity` is not tracked and gets no UUID.
- SIMS-only identities are allowed; no cross-schema foreign keys.
- Pending ID corrections are applied before the backfill.
- Sites are the only entity whose IDs need correction.

**Preserve**

- SIMS does not read SEAD tables at runtime.

**Open questions** must be resolved before the first run on a target instance.

## Open Questions

- Should the write-back change request also add and fill a UUID column on `tbl_physical_samples`? Recommended: yes, so that sample UUIDs survive a SIMS reset.
- Are `sead_identity` and the SEAD tables in the same database on each target instance?
- Which SIMS instance mints the UUIDs?
- Do the other `child` entities and the `derived` entities need no identities? This proposal assumes so.
- Backfilled identities have no content hash. What does change detection do with them?

## Final Recommendation

Apply the pending site realignment, backfill the integer IDs of the full entity set in one transaction, keep supplied UUIDs and mint the rest, write the minted UUIDs back to SEAD, and require a clean coverage check. It replaces entity-by-entity initialization, including the Authority Service proposal [Adopt Existing `site` Rows into SIMS](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_EXISTING_SITE_ADOPTION.md).
