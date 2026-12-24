# Allow The Change Request To Insert New Classifier Rows

## Status

- Proposed change request — draft for review
- Scope: Shape Shifter target model, and Authority Service (SIMS) identity policy and identity data
- Goal: a New decision on a classifier row, starting with `feature_type`, produces an inserted SEAD row

## Summary

A reviewer can mark a `feature_type` row as New, but the SEAD change request cannot insert it. Five system requirements stand in the way. This proposal meets them for `feature_type` with a generated SIMS target model and one identity policy setting. The identity data comes from the [SEAD identity backfill](CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), and binding set confirmation from [Confirm Change Request Identities After Dispatch Checks](done/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION.md).

[Label grouping](done/RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING.md) depends on this for New groups: `PH6-AC-1` and `PH6-AC-2` in its [phase plan](done/RECONCILIATION_LABEL_GROUPING/RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md) cannot be met for classifiers without it.

## Problem

Two settings block a New classifier row:

- **Gate 1, Shape Shifter:** the change request planner allocates an ID for a reconciled row only when the entity's `reconciliation` is `reconcile-exact` or `reconcile-fuzzy` ([planning.py](../../ingesters/sead_change_request/planning.py)). A classifier defaults to `lookup-only`, so the row is planned as `block_reconciliation`.
- **Gate 2, SIMS:** `feature_type` has `allocate_new: false` in the Authority Service identity policy.

Passing both is not enough. SIMS also needs identity data for `feature_type`, and a binding set that gets confirmed.

## Scope

- the five requirements below, for `feature_type`
- a design that adds another classifier by repeating the same settings and data steps

## Non-Goals

- other classifiers, until each is added by the same steps
- changing existing SEAD rows
- the `database_sequence` ID strategy, which bypasses SIMS and therefore its same-batch shared identities
- stopping other systems from assigning SEAD IDs (SEAD cutover)
- label grouping itself

## Current Behavior

| # | Requirement | Current state |
|---|---|---|
| 1 | The project's target model allows allocation for the entity | `lookup-only` |
| 2 | SIMS allows `allocate_new` for the entity type | `false` |
| 3 | SIMS holds identity data for the entity type: an ID allocator, and an identity for each existing SEAD row | The deployed instance's schema is reported empty |
| 4 | The binding set is confirmed before the change request is made available | `auto_confirm: false`, so the set stays `proposed` |
| 5 | The project declares business keys for the entity, and the mapping sidecar holds a committed New approval | Supported today |

Details behind requirements 3 and 4:

- Allocation fails when `sead_identity.internal_id_allocators` has no row for the entity type.
- SIMS binds an accepted link (`approved_aggregate_id`) only to an existing tracked identity, so existing `feature_type` rows cannot be linked through SIMS until they have one.
- The only existing initialization tool is the disposable database helper. It covers `site`, `sample`, `dataset` and `analysis_entity`.
- The change request stops when the binding set is not `confirmed`. Shape Shifter's SIMS client can call the confirm endpoint, but no step in the change request does.

## Proposed Design

### 1. SIMS target model

Add a SIMS identity file that holds only identity overrides, and generate a complete target model from it and the standard model.

```yaml
entities:
  feature_type:
    reconciliation: reconcile-exact
```

- The generated model equals the standard model except for the listed identity settings.
- A repository check fails when the generated file does not match its two sources.
- The generated file is available in each deployment's global target model directory.
- A project uses it by setting `metadata.target_model`. Projects that keep the standard model behave as today.

No ingester code changes.

### 2. SIMS identity policy

Set `operations.allocate_new: true` for `feature_type`.

### 3. SIMS identity data

Provided by [Backfill Existing SEAD Identities Into SIMS](CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), which covers `feature_type` together with the other tracked entities.

### 4. Binding set confirmation

Provided by [Confirm Change Request Identities After Dispatch Checks](done/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION.md): Dispatch confirms the binding set itself, for every entity type in the batch. `auto_confirm` stays `false` for `feature_type`.

### 5. Project preconditions

No change. The project declares business keys for `feature_type`, and the New approval is exported to the mapping sidecar.

## Alternatives Considered

- **Change the standard model:** one file, but every project that uses it could then insert classifier rows.
- **Maintain a full copy of the model by hand:** works today, but duplicates about 4,000 lines that can drift.
- **Load the identity file on top of the standard model:** avoids a generated file, but needs a new project setting, loader support and validation. It can replace generation later.
- **Set `auto_confirm: true` for `feature_type`:** no ingester step, but SIMS confirms before the remaining checks have run, and only when every other type in the batch has the setting too.

## Risks And Tradeoffs

- `identity_policy.yml` applies to every caller of an Authority Service instance. The target model is the only per-project control.
- Until Dispatch confirms binding sets, someone must confirm each set in SIMS by hand and run Dispatch again.
- If something else assigns `feature_type_id` after the backfill, a SIMS allocation can reuse that ID. The ingester's collision check blocks a row whose ID already exists in SEAD, but not an ID assigned after generation.

## Testing And Validation

- Planner tests with the generated model: a `feature_type` row with a New approval is planned as `allocate`; without an approval it is blocked.
- Target model validation passes on the generated model, and the generation check detects an edited output.
- One change request against a test Authority Service with a New `feature_type` row and an accepted link.

A one-row test on 2026-12-04, using an in-memory copy of the standard model with `reconcile-exact`, planned the row as `allocate`. The capability check then reported that `allocate_new` is not supported for `feature_type`. No change request that allocates a `feature_type` ID has been run.

## Acceptance Criteria

- `P-AC-1` With the generated SIMS target model, a `feature_type` row with a committed New approval is planned for allocation. With the standard model, it stays blocked.
- `P-AC-2` The generated model differs from the standard model only in the settings listed in the identity file, and a repository check detects any other difference.
- `P-AC-3` `GET /identity/capabilities` reports `allocate_new: true` for `feature_type`.
- `P-AC-4` After the backfill, every `tbl_feature_types` row has one `materialized` identity, and an accepted link to an existing row binds through SIMS.
- `P-AC-5` A newly allocated `feature_type_id` is above every ID that existed at the backfill.
- `P-AC-6` A change request with a New `feature_type` row gets a confirmed binding set and inserts the row.
- `P-AC-7` Projects that use the standard model produce the same change request as before.

## Planning Handoff

**Confirmed decisions**

- A SIMS-specific target model, generated from the standard model and an identity file.
- `feature_type` is the first entity type.

**Preserve**

- The standard target model and the projects that use it.
- SIMS does not read SEAD tables at runtime.

**Order**

The backfill (requirement 3) must be complete before the policy change (requirement 2) is used on an instance. Requirement 4 is delivered by its own proposal. The target model (requirement 1) has no visible effect until requirements 2 to 4 are met.

## Open Questions

- Does anything else still assign `feature_type_id`? If so, allocation is not safe until it stops. Resolve before production use.
- How does a generated model file reach a deployment's global target model directory? Resolve before the target model task plan.

## Final Recommendation

Meet the five requirements for `feature_type`: generate a SIMS target model, enable `allocate_new` for the type, and depend on the SEAD identity backfill and on Dispatch confirming the binding set. Add further classifiers one at a time with the same steps.
