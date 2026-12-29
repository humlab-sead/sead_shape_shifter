# Allow The Change Request To Insert New Classifier Rows

## Status

- Proposed change request — draft for review; waits for a project that needs an approved New classifier row after cutover gate 7
- Scope: the Shape Shifter change request planner rule and the settings that feed it
- Goal: a committed New approval on a classifier row, starting with `feature_type`, can allocate an ID while other classifier rows remain lookup-only
- Follows the SEAD identity cutover: gates 1 to 4 have passed; gates 5 to 7 supply the SIMS identity data and the `allocate_new` policy ([cutover](../done/CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER.md#proposed-design))

## Summary

A committed New approval does not authorize the change request to insert a classifier row. One planner rule stands in the way: an entity can allocate a new ID only when its reconciliation is `reconcile-exact` or `reconcile-fuzzy`, and classifiers default to `lookup-only`. SIMS is not the blocker. The checked-in Authority Service policy already allows `allocate_new` for `feature_type`, and cutover gates 6 and 7 supply the backfilled identities, allocator and policy for the whole entity set.

The alternatives differ in cost and scope. The recommendation is to leave the standard model unchanged until a project needs an approved New classifier row after gate 7, then pick the cheapest option in Alternatives Considered.

[Label grouping](../done/RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING.md) New groups for classifiers depend on this: `PH6-AC-1` and `PH6-AC-2` in its [phase plan](../done/RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md) cannot be met for classifiers without it.

## Problem

The rule is in `plan_table` in [planning.py](../../../ingesters/sead_change_request/planning.py). For a `reconciled` entity, a row without a public ID is planned as `ALLOCATE` only when its business key has a committed New approval and `effective.reconciliation` is `reconcile-exact` or `reconcile-fuzzy`. Every other such row is planned as `BLOCK_RECONCILIATION`, with the reason "Local-only approval cannot allocate in reconciliation mode '<mode>'" when it has an approval.

`resolve_effective_identity` in [effective_identity.py](../../../src/target_model/effective_identity.py) gives an entity with `role: classifier` the defaults `identity_tracking: reconciled` and `reconciliation: lookup-only`. `feature_type` declares neither, so an approved New `feature_type` row is blocked too.

The existing project setting `metadata.identity_overrides` sets `tracked`/`allocate` instead. That bypasses the rule without a per-row New approval, and it cannot be saved or used while committed New approvals or saved groups exist ([CONFIGURATION_GUIDE.md](../../CONFIGURATION_GUIDE.md)).

## Scope

- the planner rule that blocks an approved New classifier row, and the setting or setting change that lets a classifier pass it
- classifiers generally, with `feature_type` as the first target and `sample_type` as the one current committed New approval

## Non-Goals

- SIMS policy, identity data, allocator initialization and binding-set confirmation, which cutover gates 6 to 8 deliver
- other classifiers, until each is added by the same steps
- changing existing SEAD rows
- the `database_sequence` ID strategy, which bypasses SIMS and therefore its same-batch shared identities
- stopping other systems from assigning SEAD IDs
- label grouping itself

## Current Behavior

- SIMS allows it: the checked-in `sead_authority_service/config/identity_policy.yml` sets `bind_existing` and `allocate_new` to `true` for `feature_type`. Phase 7 planning read the running service on 2026-12-19 and found `allocate_new` for `feature_type` among 12 capabilities.
- Cutover gates 5 and 6 are pending. Gate 6 backfills every tracked row into the identity database and initializes one allocator per entity type, `feature_type` included (`PH6-AC-1` to `PH6-AC-3`). Gate 7 turns on the decided operations for the whole entity set (`D15`) and checks them (`PH7-AC-3`).
- `resources/target_models/` holds `sead_standard_model.yml` and `sead_taxa_tree_model.yml`. It has no model generator and no classifier model.
- No project under `data/projects` sets `metadata.identity_overrides`. `Strucke_zenodo_v3_MS` holds one committed New classifier approval, `sample_type` "Dating sample" (`status: local-only`). The gate 7 test change request adds that row by hand, so the project is expected to map its key to the new ID; the planner rule still applies to any other approved New classifier row. `rebecka-arbodat-2` has proposed `feature_type` decisions only.

## Proposed Design

Change the rule so that a classifier whose row has a committed New approval can be planned as `ALLOCATE`, while rows without an approval stay `BLOCK_RECONCILIATION`. Pick the mechanism from Alternatives Considered.

Prefer either the standard-model setting (option 2) or a project override (option 3). Both keep the per-row New approval gate: a classifier row without a committed New approval stays blocked. Use the generated model (option 4) only if neither fits. Choose after gate 7, when the first project needs it.

## Alternatives Considered

1. **Use the existing `metadata.identity_overrides`.** No code change. It sets `tracked`/`allocate` for a project; blank public IDs go to SIMS without a per-row New approval, and it cannot be saved or used alongside committed New approvals or saved groups. It does not give reviewers per-row approval.
2. **Set `reconciliation: reconcile-exact` on `feature_type` in the standard model.** One line, no new files. An approved New `feature_type` row is then planned as `ALLOCATE`; unapproved rows stay blocked in every project. Applies to every project that uses the standard model.
3. **Extend `metadata.identity_overrides` to allow `reconciled`/`reconcile-exact`.** Project-scoped. Small change: accept the pair in `apply_identity_overrides` in [effective_identity.py](../../../src/target_model/effective_identity.py), its validation and its documentation. Keeps the standard model at `lookup-only` for other projects and keeps the per-row approval gate.
4. **Generate a SIMS target model from an identity file and the standard model.** The original design. Needs a generator, a drift check, a generated file of about 4,000 lines, and deployment of that file to each instance. Reaches the same setting as option 2 with more code.

## Risks And Tradeoffs

- Option 2 lets every project using the standard model allocate an approved New `feature_type` row; option 3 limits it to projects that set the override.
- If something else assigns `feature_type_id` after the backfill, a SIMS allocation can reuse that ID. The ingester's collision check blocks an ID that already exists in SEAD, but not one assigned after generation. The cutover decision of 2026-12-19 (`D12`) allows no writer outside change control to write to the SEAD `public` schema and treats deviations as bugs; confirm this for `feature_type_id` before production use.

## Testing And Validation

- Planner tests: with the chosen setting, a `feature_type` row with a committed New approval is planned as `ALLOCATE`; without an approval, or with `lookup-only`, it stays `BLOCK_RECONCILIATION`.
- Option 3 only: override validation accepts `reconciled`/`reconcile-exact` and rejects pairs outside the allowed transition; target model validation passes.
- One change request against a test Authority Service with a committed New `feature_type` row, once the gate 6 identity data exists.
- A one-row test on 2026-12-04, using an in-memory copy of the standard model with `reconcile-exact`, planned the row as `allocate`. No change request that allocates a `feature_type` ID has been run.

## Acceptance Criteria

- `P-AC-1` With the chosen setting, a `feature_type` row with a committed New approval is planned for allocation; without an approval it stays blocked.
- `P-AC-2` Projects that use the unchanged standard model produce the same change request as before.
- `P-AC-3` A change request with a New `feature_type` row gets a confirmed binding set and inserts the row, with an ID above every ID in `tbl_feature_types` at the backfill.
- `P-AC-4` Production allocation stays disabled until an inventory confirms that no other system can assign `feature_type_id` concurrently, or that those assignments are coordinated.

## Open Questions

- Is the first case `sample_type` or `feature_type`? `Strucke_zenodo_v3_MS` holds a committed New `sample_type` approval that the phase 7 test change request satisfies by hand. The mechanism chosen here would apply to it and to any later classifier.
- Does anything else still assign `feature_type_id`? The cutover decision of 2026-12-19 (`D12`) makes this a check; confirm before production use.

## Final Recommendation

Park the work until a project needs an approved New classifier row after cutover gate 7. Then either set `reconciliation: reconcile-exact` on `feature_type` in the standard model or extend `metadata.identity_overrides` to accept `reconciled`/`reconcile-exact`. Keep the generated SIMS model as a fallback only. Keep production allocation disabled until competing ID writers are ruled out or coordinated.
