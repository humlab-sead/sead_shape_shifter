# SIMS-SEAD Trust-Contract Adoption

## Status

- Proposed change
- Scope: writer changes, cutover and deployment for SIMS-issued identities in SEAD
- Goal: keep cutover and deployment separate from the SIMS identity-allocation development work

Related documents: [completed SIMS identity-allocation phase plan](../done/CHANGE_REQUEST_INGESTER/done/SIMS_IDENTITY_ALLOCATION/SIMS_IDENTITY_ALLOCATION_PHASE_PLAN.md) and [backfill of existing identities](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md).

## Summary

Handle SEAD writer changes, cutover and deployment as an operational workstream for CHANGE_REQUEST_INGESTER. The development CR remains focused on SIMS and Shape Shifter behavior. SEAD schema and writer changes continue through Sqitch change requests.

The backfill of existing identities and its coverage checks moved to [Backfill Existing SEAD Identities Into SIMS](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) on 2026-12-04. Cutover depends on it.

## Problem

The development plan covers the SIMS identity contract and Shape Shifter integration, but adoption also requires SEAD writer changes and coordinated deployment. Mixing these operational changes into the development CR would combine different owners and validation requirements.

## Scope

- Validate SEAD persistence and artifact behavior against the agreed target-system contract.
- Coordinate SEAD writer changes, cutover, package supersession, and deployment through the appropriate Change Control work.

## Non-Goals

- Further SIMS or Shape Shifter development covered by the development CR.
- Cross-schema foreign keys or a SIMS responsibility for SEAD database integrity.
- Mapping SIMS identities to SEAD table or column names inside SIMS.
- Treating a SIMS-only identity as an orphan or validation failure.

## Current Behavior

SIMS has an identity store and allocation path, but SEAD still mints identities through its own sequences, and the cutover and deployment gates are not defined. In `sead_change_control`, `sead_model/deploy/SEAD_DATABASE_MODEL/tables.sql` declares `serial` primary keys, and `sead_model/deploy/SEAD_DATABASE_MODEL/archive/sequences.sql` lists the `public.tbl_*_seq` sequences.

## Proposed Design

### Separate operational work

Keep SEAD schema and writer changes, cutover, and deployment outside the development CR. Record SEAD database changes through Sqitch and group the related operational proposals and follow-up plans under this directory.

### Backfill and coverage

See [Backfill Existing SEAD Identities Into SIMS](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md).

### Stop SEAD sequences issuing new IDs

This applies to the sequence of every table in the [backfill entity set](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#entity-set-and-names).

- Review the change requests that call `nextval`, or rely on a sequence default, for these tables, and change them to use SIMS-issued IDs.
- The immediate goal is that SEAD issues no new IDs. Removing sequence defaults from existing tables is a separate schema change request.

The review is SEAD Change Control work, delivered as one or more change requests.

### Validate SEAD persistence and artifacts

SEAD-owned validation must confirm that the target system persists the generated artifact as intended. This checks SEAD's persistence and artifact contract; it does not assign database-integrity enforcement to SIMS.

### Coordinate cutover and deployment

Use SEAD Change Control for writer and schema changes. Include any Sqitch change request that can write tracked entities before backfill is complete; do not apply a new tracked-entity writer CR after backfill completion. Initialize SIMS allocators above the existing SEAD IDs before enabling new allocations. At cutover, new tracked identities come from SIMS and SEAD consumes those identities rather than minting them through its sequences.

Confirm that the submission schema, required legacy migration, and any required compatibility behavior are deployed before generated packages become eligible. The upstream release and compatibility-view owner remain to be confirmed.

The [PostgreSQL contract validation handoff](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md) records passing inline INSERT and copy-CSV checks on separate disposable clones, including sequence advancement after SIMS-assigned submission and dataset IDs. These checks used a SIMS test double; they do not verify live Authority Service allocation or complete the broader production cutover gates.

Define deployment and package-supersession gates in the operational delivery plan. A regenerated package must not become eligible until its earlier package for the same logical submission has been withdrawn or superseded. SIMS Binding Set state remains audit state and does not revoke generated SQL.

### Deferred development follow-up

Manual SIMS Binding Set confirmation, automatic expiry or supersession of pending sets, and insertion paths for unsupported child or derived rows remain separate development follow-up. This operational proposal records them as dependencies to track; it does not implement or validate them.

## Risks And Tradeoffs

- Deployment ordering must respect the rule that no tracked-entity writer CR is applied after backfill completion.
- Explicit IDs in generated artifacts can leave SEAD sequences behind and cause later default-generated IDs to collide; both current test strategies fail the recorded sequence check.

## Testing And Validation

- Verify the writer-CR and deployment gates, including package withdrawal or supersession before a regenerated package becomes eligible.
- Confirm SEAD persistence and artifact checks meet the target-system contract without relying on SIMS to enforce SEAD integrity.
- Apply each artifact strategy to its own disposable clone and verify that subsequent default-generated IDs cannot collide with explicitly inserted IDs.

## Acceptance Criteria

- `P-AC-1` to `P-AC-3`: moved to the [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md).
- `P-AC-4`: No tracked-entity writer Sqitch CR is applied after backfill completion, and new tracked identities are issued by SIMS after cutover.
- `P-AC-5`: Deployment validation includes package withdrawal or supersession before a regenerated package becomes eligible.
- `P-AC-6`: The operational work remains separate from the development CR, and no cross-schema foreign key is introduced for this trust contract.
- `P-AC-7`: SEAD-owned validation confirms the target system's persistence and artifact contract; it does not rely on SIMS to enforce SEAD database integrity.
- `P-AC-8`: Both generated artifact strategies pass post-package sequence-safety checks on disposable databases before deployment; packages that leave sequences behind explicit IDs are not eligible.

## Planning Handoff

After this proposal is approved, create a separate operational delivery plan under `docs/proposals/CUTOVER_AND_DEPLOYMENT`. It should define the Change Control CR ordering, deployment gates, and owners without adding those tasks to the development CR.

Preserve these decisions: the [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) completes before cutover; no tracked-entity writer CR is applied after backfill completion; and SEAD remains responsible for its database integrity.

Resolve upstream schema release and compatibility ownership, artifact sequence safety, and package-supersession gates before finalizing executable work.

## Open Questions

- Which Change Control CRs and deployment gates implement the writer transition and package-supersession requirement?
- Which upstream release provides the submission schema, and which component owns legacy compatibility views and their removal schedule?

## Final Recommendation

Approve a separate operational workstream for CHANGE_REQUEST_INGESTER cutover and deployment. Keep the development CR focused on the implemented SIMS and Shape Shifter contract; complete the backfill and the writer transition before declaring operational adoption.
