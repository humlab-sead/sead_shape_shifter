# Keep SEAD And SIMS Identities In Step After Cutover

## Status

- Proposed change — draft for review
- Scope: rules and software changes for identities created after the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md)
- Goal: every SEAD row added after cutover has a matching SIMS identity, and later deliveries can link to it

Related: the [cutover plan](SEAD_IDENTITY_CUTOVER.md) orders this work with the other prerequisites. Depends on [Write fixed IDs for tracked tables in all Sqitch changes](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/FIXED_IDS_FOR_TRACKED_TABLES/FIXED_IDS_FOR_TRACKED_TABLES.md) in `sead_change_control`.

## Summary

After the backfill, SIMS is the only issuer of IDs and UUIDs for tracked entities. Generated packages write both into new rows. SIMS accepts a link to any identity it has issued and not invalidated. Consistency is protected in SEAD, at deployment. SIMS is not told when a package is deployed.

## Problem

- SIMS binds an accepted link (`approved_aggregate_id`) only to a `materialized` identity. No Authority Service code outside its tests sets that state, so a row created by one delivery cannot be linked by ID in a later one.
- Setting the state needs a step that reads SEAD after each deployment. With one [shared identity database](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_SHARED_IDENTITY_DATABASE/SIMS_SHARED_IDENTITY_DATABASE.md), the state could not say whether a row is in staging or in production.
- Shape Shifter generates `submission_uuid` itself and its package builder does not use the SIMS `tracked_identity_uuid`. New rows therefore get UUIDs that differ from SIMS.
- Writers that call a SEAD sequence or choose their own IDs can still use IDs that SIMS will also allocate.

## Scope

- who may issue IDs and UUIDs after the backfill
- UUIDs on new rows in generated packages
- linking to rows from earlier deliveries
- checking new rows

## Non-Goals

- backfill of existing rows
- automatic reruns, resubmission and stale-package guards; see [ingester idempotency and resubmission](../CHANGE_REQUEST_INGESTER_POST_MVP/INGESTER_IDEMPOTENCY_AND_RESUBMISSION/INGESTER_IDEMPOTENCY_AND_RESUBMISSION.md)
- when a Binding Set is associated with a change request
- dropping ID and UUID defaults, which is part of the [starting state S](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#starting-state-s)
- removing SEAD sequence objects
- identities for untracked rows; SEAD keeps assigning their IDs
- cross-schema foreign keys, or SIMS reading SEAD tables at runtime

## Proposed Design

### SIMS issues the IDs and UUIDs

This applies to the [backfill entity set](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#entity-set-and-names). After the backfill, no change request may insert a tracked row with an ID or UUID that SIMS did not issue. S has no defaults for these columns, so a change request supplies both as explicit values. Change requests that call `nextval` or generate UUIDs for these tables must be changed.

Databases built from the S starting point therefore stay identical in these columns when the same change requests are deployed.

Sequences are not relied on for protection. Generated packages advance the `dataset` and `submission` sequences; with the defaults dropped this has no effect on inserts, and no further tables need it.

### UUIDs on new rows

A generated package writes the SIMS `tracked_identity_uuid` into each new tracked row, including `submission_uuid`.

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

The backfill's coverage check stays the single check. It must report no SEAD row without an identity and no UUID mismatch. It does not check the lifecycle state. SIMS-only identities remain allowed; they may belong to a package that is pending or withdrawn.

## Alternatives Considered

- **Keep `materialized` and mark it with a command after each deployment:** someone must run it, a forgotten run blocks later links, and one state cannot describe both staging and production.
- **Deployment calls a SIMS acknowledgement endpoint:** needs a hook in the deployment tooling and handling for a lost call, and has the same limit of one state.
- **Packages update `sead_identity` in SQL:** not possible when the identity database is separate, and couples every package to the SIMS schema.
- **Keep ID defaults and advance the sequences:** does not protect IDs that are allocated but not yet deployed.

## Risks And Tradeoffs

- SIMS accepts an ID whose row was never deployed. A package that links to it fails at deployment, not during preparation.
- A reference to an ID succeeds against whatever row has it. This is correct only while SIMS is the only issuer.
- Two change requests prepared separately can each add the same real-world thing as new. Both deploy unless a unique constraint covers it.
- A manual link to the wrong existing row deploys. Only review can catch it.
- A writer that ignores the issuing rule can take an ID before SIMS-based deployment. The package then fails on the primary key, or the coverage check reports a UUID mismatch.

## Testing And Validation

On a disposable database: deploy a package, then run a second delivery that links to a row from the first. Include a link to an invalidated identity, an update of a missing row, a missing reference in a column without a foreign key, a UUID mismatch and a table whose UUID column was added for S. Repeat the UUID and guard checks for every deploy strategy.

## Acceptance Criteria

- `P-AC-1` No change request deployed after the backfill inserts a tracked row with an ID or UUID that SIMS did not issue.
- `P-AC-2` New tracked rows carry the SIMS `tracked_identity_uuid`, in every deploy strategy.
- `P-AC-3` A generated change request fails to deploy when a row it updates or refers to is missing, in every deploy strategy.
- `P-AC-4` The coverage check reports a UUID mismatch with entity type and ID.
- `P-AC-5` A second delivery links by approved ID to a row created by the first, with no step in between.

## Planning Handoff

- Confirmed: SIMS issues IDs and UUIDs for tracked entities; every tracked table has a UUID column; SIMS does not read SEAD at runtime; SEAD owns its database integrity; the `materialized` requirement is dropped; dependencies between change requests are the responsibility of whoever schedules them.
- To decide on approval: the guards in generated change requests and the choice not to rely on sequences.
- Resolve the open questions before the task plan.

## Open Questions

- How does a hand-written SEAD change request get IDs and UUIDs from SIMS? Without defaults it cannot insert tracked rows until this is answered.
- When a source supplies a UUID for a new row, does SIMS adopt it?
- How does the package builder learn about the new UUID columns, for example through the target model? Not checked.

## Final Recommendation

Make SIMS the only issuer, write its IDs and UUIDs into new rows, and rely on SEAD constraints and guards instead of tracking deployment in SIMS.
