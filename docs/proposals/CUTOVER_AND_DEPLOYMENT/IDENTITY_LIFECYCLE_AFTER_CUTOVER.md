# Keep SEAD And SIMS Identities In Step After Cutover

## Status

- Proposed change — draft for review
- Scope: rules and software changes for identities created after the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md)
- Goal: every SEAD row added after cutover has a matching SIMS identity, and later deliveries can link to it

Related: the [cutover proposal](SEAD_IDENTITY_CUTOVER.md) and its [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) order this work with the other prerequisites. Builds on two completed `sead_change_control` proposals, both released in its v1.24.0: [Write fixed IDs for tracked tables in all Sqitch changes](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md) and [Realign Bugs site IDs](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/REALIGN_BUGS_SITE_IDS/REALIGN_BUGS_SITE_IDS.md).

## Summary

After the backfill, SIMS is the only issuer of IDs and UUIDs for tracked entities. Generated change requests write both into new rows. SIMS accepts a link to any identity it has issued and not invalidated. Consistency is protected in SEAD, at deployment. SIMS is not told when a generated change request is deployed.

## Problem

- SIMS binds an accepted link (`approved_aggregate_id`) only to a `materialized` identity. No Authority Service code outside its tests sets that state, so a row created by one delivery cannot be linked by ID in a later one.
- Setting the state needs a step that reads SEAD after each deployment. With one [shared identity database](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_SHARED_IDENTITY_DATABASE/SIMS_SHARED_IDENTITY_DATABASE.md), the state could not say whether a row is in staging or in production.
- Shape Shifter generates `submission_uuid` itself and its change request builder (`package_builder.py`) does not use the SIMS `tracked_identity_uuid`. New rows therefore get UUIDs that differ from SIMS.
- Writers that call a SEAD sequence or choose their own IDs can still use IDs that SIMS will also allocate. Change requests up to `@2026.10` no longer do, but writers outside change control can, and databases not rebuilt from v1.24.0 or later keep their ID defaults. Staging was rebuilt on 2026-12-17; production was not checked.

## Scope

- who may issue IDs and UUIDs after the backfill
- UUIDs on new rows in generated change requests
- linking to rows from earlier deliveries
- checking new rows

## Non-Goals

- backfill of existing rows
- tools for allocating and administering identities by hand; see [sead_change_control#509](https://github.com/humlab-sead/sead_change_control/issues/509)
- automatic reruns, resubmission and guards against stale generated change requests; see [ingester idempotency and resubmission](../CHANGE_REQUEST_INGESTER_POST_MVP/INGESTER_IDEMPOTENCY_AND_RESUBMISSION/INGESTER_IDEMPOTENCY_AND_RESUBMISSION.md)
- when a Binding Set is associated with a change request
- dropping ID and UUID defaults, which is part of the [starting state S](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#starting-state-s)
- removing SEAD sequence objects
- identities for untracked rows; SEAD keeps assigning their IDs
- cross-schema foreign keys, or SIMS reading SEAD tables at runtime

## Proposed Design

### SIMS issues the IDs and UUIDs

This applies to the [backfill entity set](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#entity-set-and-names). After the backfill, no change request may insert a tracked row with an ID or UUID that SIMS did not issue. S has no defaults for these columns, so a change request supplies both as explicit values. Change requests up to `@2026.10` already write tracked IDs as literal values. Change requests that generate UUIDs for these tables, or rely on UUID defaults, must still be changed.

Databases built from the S starting point therefore stay identical in these columns when the same change requests are deployed.

Sequences are not relied on for protection. Generated change requests no longer advance the `dataset` and `submission` sequences after inserting SIMS IDs. The step raised an error when the table had no sequence, which is the case in a build from empty at v1.24.0 or later. It was removed, together with the target-model flag `synchronize_sequence_after_insert`, on 2026-12-17.

### UUIDs on new rows

A generated change request writes the SIMS `tracked_identity_uuid` into each new tracked row, including `submission_uuid`.

### Links to rows from earlier deliveries

SIMS accepts an `approved_aggregate_id` when it has a tracked identity of that entity type that is not `invalidated`. It no longer requires `materialized`, so no step marks identities after deployment. The [reconciliation contract](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/RECONCILIATION_IDENTITY_CONTRACT/RECONCILIATION_IDENTITY_CONTRACT.md) defines the SIMS rule.

A deployment may fail. What must not happen is a deployment that succeeds and leaves the database inconsistent. This relies on:

1. SEAD database constraints. A generated change request runs in one transaction, so a failed constraint leaves nothing behind.
2. Guards, added by whoever implements a change, that reject it when a precondition is not met. For generated change requests this is Shape Shifter.
3. Whoever adds and schedules changes considering the dependencies between them, for example with a Sqitch dependency (`-r project:change`).

Constraints do not cover these cases, so generated change requests need guards for them:

- an `UPDATE` that matches no row, which today succeeds and changes nothing
- a reference in a column without a foreign key. The [schema reference](../../sead/columns.csv) shows `tbl_chronologies.relative_age_type_id`, `tbl_contacts.location_id`, `tbl_dating_labs.country_id`, `tbl_dendro_dates.season_id`, `tbl_site_preservation_status.assessment_author_contact_id` and `tbl_species_associations.associated_taxon_id`

### Coverage check

The backfill's coverage check stays the single check. It must report no SEAD row without an identity and no UUID mismatch. It does not check the lifecycle state. SIMS-only identities remain allowed; they may belong to a generated change request that is pending or withdrawn.

## Alternatives Considered

- **Keep `materialized` and mark it with a command after each deployment:** someone must run it, a forgotten run blocks later links, and one state cannot describe both staging and production.
- **Deployment calls a SIMS acknowledgement endpoint:** needs a hook in the deployment tooling and handling for a lost call, and has the same limit of one state.
- **Generated change requests update `sead_identity` in SQL:** not possible when the identity database is separate, and couples every generated change request to the SIMS schema.
- **Keep ID defaults and advance the sequences:** does not protect IDs that are allocated but not yet deployed.

## Risks And Tradeoffs

- SIMS accepts an ID whose row was never deployed. A generated change request that links to it fails at deployment, not during preparation.
- A reference to an ID succeeds against whatever row has it. This is correct only while SIMS is the only issuer.
- Two change requests prepared separately can each add the same real-world thing as new. Both deploy unless a unique constraint covers it.
- A manual link to the wrong existing row deploys. Only review can catch it.
- A writer that ignores the issuing rule can take an ID before SIMS-based deployment. The generated change request then fails on the primary key, or the coverage check reports a UUID mismatch.

## Testing And Validation

On a disposable database: deploy a generated change request, then run a second delivery that links to a row from the first. Include a link to an invalidated identity, an update of a missing row, a missing reference in a column without a foreign key, a UUID mismatch and a table whose UUID column was added for S. Repeat the UUID and guard checks for every deploy strategy.

## Acceptance Criteria

- `P-AC-1` No change request deployed after the backfill inserts a tracked row with an ID or UUID that SIMS did not issue.
- `P-AC-2` New tracked rows carry the SIMS `tracked_identity_uuid`, in every deploy strategy.
- `P-AC-3` A generated change request fails to deploy when a row it updates or refers to is missing, in every deploy strategy.
- `P-AC-4` The coverage check reports a UUID mismatch with entity type and ID.
- `P-AC-5` A second delivery links by approved ID to a row created by the first, with no step in between.
- `P-AC-6` A generated change request that inserts datasets and submissions deploys on a database built from empty at v1.24.0 or later of `sead_change_control`.

## Planning Handoff

- Confirmed: generated change requests do not touch the sequences of tracked tables (decided and implemented 2026-12-17); SIMS issues IDs and UUIDs for tracked entities; every tracked table has a UUID column; SIMS does not read SEAD at runtime; SEAD owns its database integrity; the `materialized` requirement is dropped; dependencies between change requests are the responsibility of whoever schedules them.
- To decide on approval: the guards in generated change requests and the choice not to rely on sequences.
- Resolve the open questions before the task plan.

## Open Questions

- Decided 2026-12-18 by Roger Mähler: tools for getting IDs and UUIDs by hand are not part of the cutover. They are followed up in [sead_change_control#509](https://github.com/humlab-sead/sead_change_control/issues/509) and `docs/proposals/SIMS_MANUAL_ALLOCATION_TOOLS.md` in `sead_change_control`. Until such a tool exists, the author of a hand-written SEAD change request has to call `POST /identity/resolve`, which allocates only the entity types that the identity policy enables. A change request cannot insert tracked rows without IDs from SIMS.
- Decided 2026-12-18 by Roger Mähler: SIMS should adopt a UUID that a source supplies for a new row, but not as part of the cutover. It is followed up in [sead_authority_service#156](https://github.com/humlab-sead/sead_authority_service/issues/156) and `docs/proposals/future/SIMS_ADOPT_PROVIDER_UUIDS.md` in `sead_authority_service`. Until then SIMS generates its own UUID. Change requests write the UUID that SIMS returns, so adoption can be added later without changing them, and an adopted UUID counts as issued by SIMS.
- Decided 2026-12-18 by Roger Mähler: from the target model. Each entity in the backfill entity set declares its UUID column in a `public_uuid` property next to `public_id`, such as `public_uuid: site_uuid`. The declared column is checked against the SEAD schema reference, and building a change request fails when a tracked entity has none. Entries for the columns that gate 2 adds follow that release, or are agreed with it.

## Final Recommendation

Make SIMS the only issuer, write its IDs and UUIDs into new rows, and rely on SEAD constraints and guards instead of tracking deployment in SIMS.
