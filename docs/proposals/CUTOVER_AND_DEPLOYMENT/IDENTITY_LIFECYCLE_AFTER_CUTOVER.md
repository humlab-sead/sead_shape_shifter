# Keep SEAD And SIMS Identities In Step After Cutover

## Status

- Proposed change — draft for review
- Scope: rules and software changes for identities created after the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md)
- Goal: every SEAD row added after cutover has a matching, `materialized` SIMS identity

Related: the [cutover plan](SEAD_IDENTITY_CUTOVER.md) orders this work with the other prerequisites.

## Summary

After the backfill, SIMS is the only issuer of IDs and UUIDs for tracked entities. Generated packages write both into new rows. After a package is deployed, a reconcile command compares SIMS with SEAD and marks the identities that now have a SEAD row as `materialized`.

## Problem

- SIMS binds an accepted link (`approved_aggregate_id`) only to a `materialized` identity. No Authority Service code outside its tests sets that state, so a row created by one delivery cannot be linked by ID in a later one.
- Shape Shifter generates `submission_uuid` itself and its package builder does not use the SIMS `tracked_identity_uuid`. New rows therefore get UUIDs that differ from SIMS.
- Writers that call a SEAD sequence or choose their own IDs can still use IDs that SIMS will also allocate.

## Scope

- who may issue IDs and UUIDs after the backfill
- UUIDs on new rows in generated packages
- marking identities `materialized` after deployment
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

### Reconcile after deployment

A command run outside the SIMS service, after a package is deployed:

- finds identities in state `allocated`
- marks an identity `materialized` when SEAD has a row with its `aggregate_id` and UUID
- reports a row whose UUID differs, and leaves that identity unchanged
- leaves identities without a SEAD row unchanged; they may belong to a package that is pending or withdrawn
- changes nothing when run again without new deployments

It reuses the table list and database access of the backfill.

With a [shared identity database](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SIMS_SHARED_IDENTITY_DATABASE/SIMS_SHARED_IDENTITY_DATABASE.md), the command reads one SEAD database and writes the identity database, and `materialized` then applies to staging and production alike. Which SEAD database it may read is an open question below.

A row can be linked by ID in a later delivery only after this command has run.

### Coverage check

The backfill's coverage check stays the single check. After a reconcile, it must report no SEAD row without an identity, no UUID mismatch and no identity with a SEAD row in a state other than `materialized`. SIMS-only identities remain allowed.

## Alternatives Considered

- **Deployment calls a SIMS acknowledgement endpoint:** more direct, but needs a hook in the deployment tooling and handling for a lost call. A reconcile command can be rerun.
- **Packages update `sead_identity` in SQL:** atomic with the insert, but couples every package to the SIMS schema.
- **Let SIMS accept approved IDs that are only `allocated`:** SIMS could then bind rows that were never deployed.
- **Keep ID defaults and advance the sequences:** does not protect IDs that are allocated but not yet deployed.

## Risks And Tradeoffs

- Someone must run the reconcile command after each deployment. A forgotten run blocks later links to the new rows, with a clear SIMS error.
- A writer that ignores the rule can take an ID before SIMS-based deployment. The package then fails on the primary key, or the reconcile command reports a UUID mismatch.

## Testing And Validation

On a disposable database: deploy a package, run the reconcile command twice, then run a second delivery that links to a row from the first. Include a withdrawn package, a UUID mismatch and a table whose UUID column was added for S. Repeat the UUID check for every deploy strategy.

## Acceptance Criteria

- `P-AC-1` No change request deployed after the backfill inserts a tracked row with an ID or UUID that SIMS did not issue.
- `P-AC-2` New tracked rows carry the SIMS `tracked_identity_uuid`, in every deploy strategy.
- `P-AC-3` After the reconcile command, every identity with a matching SEAD row is `materialized`, and identities without a row are unchanged.
- `P-AC-4` A UUID mismatch is reported with entity type and ID, and the identity is not marked.
- `P-AC-5` A second delivery links by approved ID to a row created by the first.
- `P-AC-6` A rerun of the reconcile command changes nothing, and the coverage check then passes.

## Planning Handoff

- Confirmed: SIMS issues IDs and UUIDs for tracked entities; every tracked table has a UUID column; SIMS does not read SEAD at runtime; SEAD owns its database integrity.
- To decide on approval: the reconcile command and the choice not to rely on sequences.
- Resolve the open questions before the task plan. The SEAD database question must also be decided before real work starts on staging.

## Open Questions

- Which SEAD database does the reconcile command read, so what does `materialized` mean? Recommended: a database built from the `sead_change_control` plan, after the change request is merged there and deployed on it. This avoids waiting for a production release and ignores local experiments. The answer must also say how production receives an earlier change request before a later one that links to its rows, and what happens to the later one if the earlier one is withdrawn.
- Who runs the reconcile command, and in which repository does it live?
- How does a hand-written SEAD change request get IDs and UUIDs from SIMS? Without defaults it cannot insert tracked rows until this is answered.
- When a source supplies a UUID for a new row, does SIMS adopt it?
- How does the package builder learn about the new UUID columns, for example through the target model? Not checked.

## Final Recommendation

Make SIMS the only issuer, write its IDs and UUIDs into new rows, and mark identities `materialized` with a rerunnable command after deployment.
