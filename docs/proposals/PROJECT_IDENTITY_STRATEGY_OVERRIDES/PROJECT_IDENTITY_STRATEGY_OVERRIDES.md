# Project-Level Identity Strategy Overrides

## Status

- Proposed change request — draft for review
- Scope: project metadata, target-model validation, and project configuration editing
- Goal: let a project choose a different identity strategy for selected target-model entities without copying the shared target model

## Summary

Allow project metadata to override the identity strategy of selected target-model entities. The shared target model remains the default, while a project can configure an entity as `tracked`/`allocate` when it already supplies SEAD IDs for existing rows and wants new rows to receive identities automatically.

The override belongs in the project configuration because identity handling is a project delivery policy. It should be represented as a paired strategy rather than as an isolated `reconciliation` value.

## Problem

The shared target model may classify an entity as `reconciled` because that is the general SEAD behavior. A project may already contain manually supplied public IDs for its existing rows and may not need candidate-based reconciliation for that entity.

Today, a missing public ID for a reconciled entity is blocked unless the project has a verified reconciliation specification and the row has an explicit `New` (`local-only`) decision. Requiring users to create specifications and mark each new row is cumbersome for projects that mainly contain fixed entities with manually assigned SEAD IDs.

The current alternative is to copy or specialize the target model only to change identity behavior for one project.

## Scope

- Add project-level identity strategy overrides under `metadata`.
- Support the first-release transition from `reconciled` to `tracked`/`allocate` for selected target-model entities.
- Validate the paired `identity_tracking` and `reconciliation` values against the existing target-model rules.
- Apply the effective project strategy before target-model validation and Change Request row planning.
- Expose the setting in the project metadata editor with schema guidance and validation errors.
- Preserve the current behavior for rows that already contain a public ID.
- Require valid, unique source business keys before any identity operation.

## Non-Goals

- Changing SIMS identity policy or capability rules.
- Changing reconciliation matching, candidate ranking, or decision storage.
- Removing the shared target model or changing its defaults.
- Automatically converting existing reconciliation specifications or mapping sidecars.
- Adding a new row-level identity decision type.

## Current Behavior

- `identity_tracking` and `reconciliation` are target-model entity properties: [models.py](../../../src/target_model/models.py).
- A missing public ID is planned as `ALLOCATE` for tracked entities and as `BLOCK_RECONCILIATION` for reconciled entities: [planning.py](../../../ingesters/sead_change_request/planning.py).
- A nonblank public ID is planned as `REFERENCE_EXISTING` regardless of whether the entity is tracked or reconciled.
- A tracked entity must resolve to `reconciliation: allocate`; a reconciled entity must resolve to a lookup or reconcile strategy: [spec_validator.py](../../../src/target_model/spec_validator.py).
- SIMS separately controls whether `allocate_new` is permitted for an entity type.
- The project service exports and verifies committed `New` approvals and grouped aliases. These records can contain curated values or define shared identity behavior.

## Proposed Design

Add an optional project metadata block:

```yaml
metadata:
  target_model: "@load: resources/target_models/sead_standard_model.yml"

  identity_overrides:
    site:
      identity_tracking: tracked
      reconciliation: allocate
    method:
      identity_tracking: tracked
      reconciliation: allocate
```

The override is applied to the loaded target model as project-effective metadata. The shared target-model file is not modified.

For the first release, the supported override is only `reconciled` to `tracked`/`allocate`. Removing an override restores the strategy from the shared target model.

For an entity overridden to `tracked`/`allocate`:

- rows with a nonblank public ID continue to reference that ID;
- rows without a public ID are sent to SIMS for new identity allocation;
- no reconciliation specification or per-row `New` decision is required;
- the normal SIMS allocation operation is used.
- every transformed row, including rows with an existing public ID, must have a valid, nonblank, unique business key in the entity's declared key columns.

The override must be rejected for an entity that has committed `New` approvals or pending grouped aliases. The error must identify the entity and require the user to resolve or remove those reconciliation records before enabling the override. Accepted reconciliation links and their existing public IDs remain valid and are not rewritten by the override.

The editor should offer entity names and valid strategy values from the loaded target model. Invalid entity names, invalid combinations, and overrides that conflict with aggregate-parent rules must fail during project validation with an error identifying the affected entity.

The effective project configuration should be used consistently by target-model conformance checks, generated target-model documentation where applicable, capability preflight, and Change Request planning. Validation and dispatch must use the same validated project-effective strategy. A nonempty override block must be rejected if the target model is missing or cannot be loaded.

## Alternatives Considered

- **Copy a specialized target model per project:** rejected because it duplicates shared schema metadata and increases maintenance work.
- **Override only `reconciliation`:** rejected because `identity_tracking` and `reconciliation` are validated as a coupled strategy. `reconciliation: allocate` is invalid for an entity whose effective identity tracking remains `reconciled`.
- **Support every target-model identity strategy in the first release:** deferred. The first release addresses only the `reconciled` to `tracked`/`allocate` transition; derived and aggregate-child behavior needs separate decisions.
- **Require a reconciliation specification and bulk-create `New` decisions:** possible as an operational workaround, but it preserves unnecessary per-row review for projects that already provide trusted public IDs.
- **Change the shared target model defaults:** rejected because the same entity may need different identity handling in different projects.

## Risks And Tradeoffs

- A project can bypass reconciliation for an entity that is generally configured as reconciled. This must be an explicit project-level choice and should be visible in validation and documentation.
- Existing project mappings and public IDs must remain unchanged. The override affects unresolved rows and future processing, not the meaning of an existing public ID.
- Projects that use an override may need to add or repair declared business keys, including for rows that already have public IDs.
- Blocking an override when committed `New` approvals or grouped aliases exist is conservative and may require a one-time cleanup before adoption.
- If an entity is used by other entities through aggregate or foreign-key rules, the override must be checked against those relationships before dispatch.
- SIMS capability configuration and rollout are operational cutover concerns and are outside this proposal.

## Testing And Validation

- Validate accepted tracked/allocate and reconciled/lookup strategy overrides.
- Limit the first-release transition to reconciled entities overridden to tracked/allocate, and verify that removing the override restores the shared default.
- Reject unknown entities and invalid strategy combinations.
- Confirm that a configured public ID remains `REFERENCE_EXISTING` under both default and overridden strategies.
- Confirm that a mixed delivery with one supplied public ID and one blank public ID is allocated correctly after valid unique business keys pass.
- Confirm that missing or duplicate business keys fail before any identity operation is submitted.
- Confirm that a missing public ID is allocated for an overridden tracked entity without a reconciliation approval.
- Confirm that a missing public ID remains blocked for an entity with the default reconciled strategy and no `New` approval.
- Confirm that committed `New` approvals and grouped aliases block the override, while accepted links and existing public IDs remain usable.
- Confirm that target-model validation and dispatch use the same project-effective strategy.
- Confirm that a missing or unreadable target model blocks a nonempty override block.
- Validate metadata editor schema, completion, and user-facing errors for the paired fields.

## Acceptance Criteria

- `P-AC-1` A project can override the identity strategy for a selected target-model entity in its metadata without copying the target model.
- `P-AC-2` The first release supports only `reconciled` to `tracked`/`allocate`, rejects unknown entities or invalid combinations before ingestion, and restores the shared strategy when the override is removed.
- `P-AC-3` A nonblank public ID is treated as an existing reference regardless of the entity's default or overridden strategy.
- `P-AC-4` An overridden entity requires valid, nonblank, unique declared business keys across all transformed rows, including rows with existing public IDs, before any identity operation.
- `P-AC-5` A mixed delivery with an existing public ID and a missing public ID allocates only the missing row without requiring a reconciliation specification or `New` decision.
- `P-AC-6` An override is rejected when the entity has committed `New` approvals or grouped aliases; accepted links and existing public IDs remain usable.
- `P-AC-7` An entity that remains `reconciled` retains the current approval-based allocation behavior: `New` approvals can allocate only in `reconcile-exact` or `reconcile-fuzzy`, while lookup modes do not allocate.
- `P-AC-8` Target-model validation, capability preflight, and dispatch use the same validated project-effective strategy, and a missing or unreadable target model rejects a nonempty override block.
- `P-AC-9` The project metadata editor exposes `identity_tracking` and `reconciliation` as paired fields and reports invalid values clearly.

## Planning Handoff

- Preserve the existing shared target-model defaults.
- Limit the first release to the `reconciled` to `tracked`/`allocate` transition.
- Treat `identity_tracking` and `reconciliation` as one validated strategy.
- Apply project overrides before conformance validation, capability checks, and Change Request planning.
- Keep existing public-ID reference behavior unchanged.
- Require business-key validation for every transformed row before identity work.
- Block overrides with committed `New` approvals or grouped aliases; preserve accepted links and existing public IDs.
- Keep SIMS policy authoritative for whether allocation is permitted.
- Treat SIMS capability configuration and rollout as an operational cutover concern, not as part of this proposal.
- A later phase plan should decide whether the effective override is represented by a copied in-memory target model or by a separate project-effective identity policy object, while ensuring validation and dispatch share it.

## Final Recommendation

Add a small, explicit `metadata.identity_overrides` block for the first-release `reconciled` to `tracked`/`allocate` transition. Require business keys, block unsafe transitions from existing `New` approvals or grouped aliases, use one validated effective strategy for validation and dispatch, and preserve pre-existing public IDs as references.
