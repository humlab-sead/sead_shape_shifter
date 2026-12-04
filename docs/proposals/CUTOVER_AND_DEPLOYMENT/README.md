# Cutover And Deployment

This folder collects the operational decisions and validation gates for adopting SIMS-issued identities in SEAD. It does not yet contain an approved, executable delivery plan; SEAD schema and writer changes must be scheduled through Change Control.

## Active Documents

- [Backfill existing SEAD identities into SIMS](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) — entity set, all-or-nothing backfill, UUIDs, allocators, and coverage checks.
- [SIMS-SEAD trust-contract adoption proposal](./SIMS_SEAD_TRUST_CONTRACT_ADOPTION_PROPOSAL.md) — writer changes, SEAD sequences, cutover rules, deployment gates, and acceptance criteria.
- [PostgreSQL contract validation handoff](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md) — disposable-database procedure and passing checks for both generated-artifact strategies.
- [Completed submission metadata proposal](../done/CHANGE_REQUEST_INGESTER/done/REFACTOR_SEAD_SUBMISSION_METADATA/REFACTOR_SEAD_SUBMISSION_METADATA.md) — implemented package contract; upstream schema deployment and compatibility remain release dependencies.

## Gates To Resolve

1. Confirm the entity set and SIMS entity-type mapping proposed in the [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (`tbl_physical_samples` maps to `sample`).
2. Decide whether `tbl_physical_samples` gets a UUID column.
3. Apply pending ID corrections, currently the [BugsCEP site realignment](https://github.com/humlab-sead/sead_change_control/issues/460), then run the all-or-nothing backfill, deploy the UUID write-back change request, and require a clean coverage check. SIMS-only identities are allowed.
4. Order writer changes so no tracked-entity writer change is applied after backfill completes. Initialize SIMS allocators above existing SEAD IDs before new allocations are enabled.
5. Confirm the submission schema, required legacy migration, and any required compatibility behavior are deployed before generated packages are eligible. The upstream release and compatibility-view owner remain to be confirmed.
6. Prevent a regenerated package from becoming eligible until the earlier package for the same logical submission has been withdrawn or superseded. SIMS Binding Set status does not revoke generated SQL.
7. Run SEAD-to-SIMS coverage, UUID parity, allocator, sequence-safety, and SEAD persistence checks before adoption. Submission and dataset sequence advancement passed package-level checks on disposable clones; broader cutover checks remain. Do not use SIMS as the enforcement mechanism for SEAD database integrity.

Closed artifact-format and renderer work remains documented under [done/CHANGE_REQUEST_INGESTER_MVP](../done/CHANGE_REQUEST_INGESTER/done/CHANGE_REQUEST_INGESTER_MVP); it describes implementation history, not cutover approval.
