# Enable The Two Arbodat Projects

## Status

- Approved 2026-12-29 by Roger Mähler; not implemented
- Scope: the first SEAD deliveries from `arbodat-taxa` and `rebecka-arbodat-2`
- Goal: both projects delivered to SEAD staging with SIMS-issued identities

Related: the [project delivery checklist](../../PROJECT_DELIVERY_CHECKLIST.md), which holds the steps for each project, and the [`arbodat-taxa` review](ARBODAT_TAXA_REVIEW.md), which holds the detailed findings and actions. This work was phase 8 of the [SEAD identity cutover](../done/CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER.md), which ended when gate 7 passed on 2026-12-29. It replaces [Move Existing Projects To Provider-Schema Scopes](../done/CUTOVER_AND_DEPLOYMENT/PROJECT_PROVIDER_SCOPE_CUTOVER.md).

## Summary

Take `arbodat-taxa` and then `rebecka-arbodat-2` through the project delivery checklist. The software and SIMS are ready. What remains is a specialist's answers about the taxa, approval of new rows, corrections to `rebecka-arbodat-2`, and the first real deliveries.

## Problem

No project has delivered to SEAD through SIMS yet. `rebecka-arbodat-2` refers to taxa that SEAD lacks, so the taxa must be delivered first.

The first Dispatch of a project cannot be undone in SIMS. It fixes the scope name and business keys and issues permanent IDs. Unanswered data questions must therefore be settled before it.

## Scope

- the remaining preparation of both projects
- the staging check of automatic identity confirmation (`V-5`)
- one deployed delivery from each project
- proof that a later delivery can link to a row that an earlier one created

## Non-Goals

- other projects, which use the [checklist](../../PROJECT_DELIVERY_CHECKLIST.md#projects) on their own
- the Glykou and Strucke exports, tracked in `sead_change_control` issues [#442](https://github.com/humlab-sead/sead_change_control/issues/442), [#443](https://github.com/humlab-sead/sead_change_control/issues/443), [#444](https://github.com/humlab-sead/sead_change_control/issues/444) and [#446](https://github.com/humlab-sead/sead_change_control/issues/446)
- correcting wrong families for existing genera in SEAD (review, G4)
- application changes; report any that turn out to be needed as separate work
- production, which gets the data when a copy of staging is promoted

## Current Behavior

Delivered since the cutover proposals were written:

- SIMS can issue IDs for every tracked type (gate 7, 2026-12-29).
- The taxa model has `submission`, `submission_state` and `data_provider` entities, so a taxa-only delivery gets a submission row like any other. The checklist needs no exception for it.
- The ingester accepts a project's `data_provider` table when it holds only the registered provider row. This was the conflict in [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830), fixed in [#1007](https://github.com/humlab-sead/sead_shape_shifter/pull/1007) and closed on 2026-12-29.
- `inline_staging` can be selected for a saved project ([#980](https://github.com/humlab-sead/sead_shape_shifter/issues/980)). Its target schema is set on the server (checked 2026-12-21).
- On 2026-12-18 SIMS had no `sead-change-request:*` scopes, so there are none to keep or migrate.

### `arbodat-taxa`

From the review, last updated 2026-12-21:

- The project file and target model are ready. Validation fails with one error: two new genera are both called `indet.`.
- 127 rows have no SEAD ID and no approval.
- The specialist's questions (section C) are open. Only the one about `indet.` stops validation. The others would be written to SEAD as they are.
- With made-up answers, a dry run produced a complete change request. No real one has been generated.

### `rebecka-arbodat-2`

From a local copy of the project file dated 2026-12-18. The live file has not been checked:

- The `data_provider` row has ID 1. `swedigarch` is row 4.
- The project has `submission` and `submission_state` entities. The ingester builds these tables itself and rejects a project that supplies them.
- Its species are not yet mapped to the new taxa (review, G1).

## Proposed Design

### Order

1. **Check the setup.** Record the deployed Shape Shifter version, that `auto_confirm` is `false` for `sample_group`, `sample`, `dataset`, `submission` and `site`, and that other SIMS clients work with that policy.
2. **Settle the `arbodat-taxa` data.** The specialist answers section C of the review. Then link or approve the 127 rows, validate, and do a dry run and a rehearsal.
3. **Deliver `arbodat-taxa`** through the checklist.
4. **Prepare `rebecka-arbodat-2`.** Set the provider row to ID 4, remove the two submission entities, and map its species to SEAD, including at least one taxon that `arbodat-taxa` added. Check whether its new datasets get a `master_set_id`, because some readers of `tbl_dataset_masters` join on it.
5. **Deliver `rebecka-arbodat-2`** through the checklist, with `inline_staging` if it adds child rows.

| Order | Project | Saved pair |
|---|---|---|
| 1 | `arbodat-taxa` | `swedigarch`, `archeobotany/arbodat-taxa` |
| 2 | `rebecka-arbodat-2` | `swedigarch`, `archeobotany/arbodat-pilot` |

The order was decided on 2026-12-18 by Roger Mähler. Roger Mähler also approves each pair and the business keys, as checklist steps 1 and 2.

### The `V-5` check

`V-5` comes from the [identity confirmation task plan](../done/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION_PHASE_1_TASK_PLAN.md#validation-and-testing). It needs a real Validate and a real Dispatch on staging: Validate must reject its proposed identities, and Dispatch must confirm its own.

Decided 2026-12-29 by Roger Mähler: the check is part of the `arbodat-taxa` delivery. A separate test Dispatch would issue permanent IDs only for the test. This replaces the order in the cutover plan, which asked for the check before the first project delivery. If the check fails, do not deploy the change request.

## Alternatives Considered

- **Keep this as phase 8 of the cutover:** the migration would stay open for work that depends on project data.
- **Cover all projects in one proposal:** most have no agreed pair or order, so the proposal could not be finished.
- **Deliver `rebecka-arbodat-2` first:** the taxa it refers to would not exist in SEAD.
- **Deliver the taxa before the specialist answers:** possible duplicates and misspelled names would get permanent IDs.

## Risks And Tradeoffs

- The specialist's answers decide when the first delivery can happen. No date is set.
- If `V-5` fails during the first delivery, the IDs may already be confirmed. They stay unused in SIMS or are reused in a rerun for the same rows.
- Changing a business key after the first delivery needs a new provider schema.
- `genus_name` is the key for genera, but SEAD has genera with the same name in different families. A later delivery that needs two of them cannot use this key alone.

## Testing And Validation

The completed checklist for each project is the record. Before the first real Dispatch of each project, a dry run and a rehearsal must succeed. The rehearsal runs Dispatch against a disposable Authority Service and identity database, and deploys the result to a disposable SEAD copy. A dry run cannot replace it, because its SQL cannot be deployed. No automated suite is added.

## Acceptance Criteria

- `P-AC-1` The setup in step 1 is recorded before the first Dispatch.
- `P-AC-2` Every question in section C of the review has a recorded answer before any `arbodat-taxa` row is approved as new.
- `P-AC-3` In the `arbodat-taxa` delivery, Validate rejects its proposed identities and publishes no package. Dispatch confirms its identities only after the checks pass and the files are written, then publishes the package with no manual confirmation.
- `P-AC-4` Each project has a completed checklist, with its change request deployed to staging and no findings in the coverage check.
- `P-AC-5` The `rebecka-arbodat-2` delivery links by approved ID to at least one taxon that `arbodat-taxa` created.

These carry over the open criteria of cutover phase 8. The [phase plan](../done/CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-8-projects) shows where each one went.

## Open Questions

- What are the answers to section C of the review? Needed before step 2 can finish. A specialist answers; who and when is `TBD`.
- Does the live `rebecka-arbodat-2` file have the same problems as the local copy? Check at the start of step 4.

## Final Recommendation

Deliver `arbodat-taxa` first, then `rebecka-arbodat-2`. Start with the specialist's questions, because everything else waits for them.
