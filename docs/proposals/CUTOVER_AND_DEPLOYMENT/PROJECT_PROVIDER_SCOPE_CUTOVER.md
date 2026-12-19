# Move Existing Projects To Provider-Schema Scopes

## Status

- Approved 2026-12-19 by Roger Mähler; not implemented
- Scope: a per-project checklist for using a provider-schema scope in production; no application code
- Goal: enable projects one at a time, with a recorded check for each

Related: [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (this checklist is its gate 8 and phase 8 of the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md)) and the completed [provider scope proposal](../done/PROJECT_DATA_PROVIDER_SCOPE/PROJECT_DATA_PROVIDER_SCOPE.md).

## Summary

The provider-schema scope code is complete. What remains for each project is deployment data and review: an approved pair, a verified provider row, reviewed business keys and one recorded delivery. The first project, `arbodat-taxa`, also needs [changes in Shape Shifter and SIMS](#taxa-changes-prerequisite), and [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830) must be resolved for projects on the standard target model.

## Problem

A project's pair decides its SIMS scope. Scope names cannot be changed once used, so each assignment needs approval and a check before real data is delivered.

## Scope

- one check for old `sead-change-request:*` scopes
- a checklist per project
- preparing two projects, `arbodat-taxa` and `rebecka-arbodat-2`; the others follow later with the same checklist

## Non-Goals

- application changes; report needed changes as separate development work
- migrating, merging or renaming SIMS scopes
- backfill and other prerequisites in the cutover proposal
- the data flow from BugsCEP through Shape Shifter to SEAD, which is undecided

## Current Behavior

Checked against the repository on 2026-12-04:

- A project without a registered saved pair fails before any SIMS request, target-database access or file write. There is no fallback to a project-name scope.
- The registry files under `deployment/container/resources/data-providers` include `swedigarch`, `mal`, `strucke`, `skea`, `afl_sth`, `bugscep`, `dendro_guld`, `dendro_lund` and `dendro_sth` providers. The `arbodat-pilot` record is still there, but the Arbodat pilot uses `swedigarch` (decided 2026-12-18).
- Shape Shifter registers a project's ordered business keys with SIMS before identity resolution. SIMS rejects a different key list for the same scope and entity. Registration needs `SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN` and a matching caller in the Authority Service.
- When the target model has a `submission` entity, the ingester rejects a project's `data_provider` table, which the backend requires ([#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830), open). The standard target model has one. This comes from the code; a full delivery has not been run.
- A change request writes new child rows, such as `analysis_entity` or `abundance`, only with the `inline_staging` deploy strategy. With `inline_insert` and `copy_csv` they are blocked. A saved project can select `inline_staging` when the server sets `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA` ([#980](https://github.com/humlab-sead/sead_shape_shifter/issues/980)).
- Live project files under `data/` are deployment data and are not in git. Their current assignments on the target server have not been checked.

## Proposed Design

### Once: old scopes

List scopes named `sead-change-request:*` with `GET /identity/scopes` and check for bindings. If none must be kept, record that they are abandoned. If any must be kept, stop: SIMS has no merge or rename, so migration needs its own proposal.

Checked 2026-12-18: the running Authority Service listed only the internal scopes `sead://admin`, `sead://migration` and `sead://reconciliation`. There is no `sead-change-request:*` scope, so there is nothing to keep or abandon.

### For each project

These steps can be done early:

1. The approver, Roger Mähler, approves one registered pair.
2. Review the business keys of the transformed delivery: each ordered key identifies the intended entity, and a repeated key in a later delivery means the same source entity. Every tracked entity needs keys.
3. With ingestion for the project stopped, set `data_provider_code` and `provider_schema` in the project file. Record who changed it and when.
4. Add one `type: fixed` `data_provider` entity with `public_id: data_provider_id`, `keys: [data_provider_code]` and exactly one row. The operator confirms that the ID and code identify the same row in `tbl_data_providers`.
5. Run project validation.

These steps need gate 7 to have passed:

6. Run one delivery, with the `inline_staging` deploy strategy if it adds child rows. Check that the response and `manifest.json` report the same `scope_name` and `run_id`, and that the generated change request has one provider row, one submission row and one `tbl_submission_tracked_entities` row for each new tracked row.
7. Deploy the generated change request and run the [coverage check](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md#coverage-check).

After the first project's delivery is deployed, run a later delivery that links by approved ID to a row it created. `rebecka-arbodat-2` linking to a taxon added by `arbodat-taxa` meets this.

To stop a project, remove its saved pair or make it invalid. Ingestion then fails with no side effects. Do not rename the scope or schema code.

### First two projects

Decided 2026-12-18 by Roger Mähler: prepare these two, in this order.

| Order | Project | Saved pair | Needed before its first delivery |
|-------|---------|------------|----------------------------------|
| 1 | `arbodat-taxa` | `swedigarch`, `archeobotany/arbodat-taxa` | the taxa changes below |
| 2 | `rebecka-arbodat-2` | `swedigarch`, `archeobotany/arbodat-pilot` | #830 resolved; the staging target schema set on the server, for `inline_staging` ([#980](https://github.com/humlab-sead/sead_shape_shifter/issues/980)); taxon identities from `arbodat-taxa` reconciled; `data_provider_id` in the provider row changed from 1 to 4 |

Step 1 approval still applies to both pairs.

#### Taxa changes (prerequisite)

`arbodat-taxa` cannot produce a change request yet. [#977](https://github.com/humlab-sead/sead_shape_shifter/issues/977) tracks the work; owner Rebecka Weegar. Checked 2026-12-18:

- **Provider row:** the backend requires a fixed `data_provider` entity, but the ingester rejects source tables that are not in the target model, and the taxa model has no `data_provider`. Adding the entity (step 4) is not enough.
- **Project and model:** the model does not have the project's `taxa_tree_master` or its helper table `arbodat_taxa_auth`. The model's taxon entity is `taxa`, with `public_id: taxon_id`.
- **Data:** #977 reports missing family `order_id` and taxon `genus_id` values, and text in the taxon `author_id`. All five entities have empty `keys`.
- **Shape Shifter allocation:** it allocates IDs only for `reconcile-exact` and `reconcile-fuzzy` entities. The taxa model marks `taxa` as `lookup-extensible` and sets no mode for order, family, genus and author.
- **SIMS identity policy:** the repository default has `allocate_new: false` for `taxa_tree_master`, and no entry for `taxa`, order, family, genus or author. The deployed policy was not checked. The backfill proposal already renames `taxa_tree_master` to `taxa`.
- **Step 6:** the taxa model has no `submission` entity, so the change request has no provider row or submission row. Adding the entity also needs [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830).

### Project overview

| Project                           | Status      | Notes |
|-----------------------------------|-------------|-------|
| arbodat-taxa                      | Completed   |       |
| rebecka-arbodat-2                 | Completed   |       |
| Athena_Ceramics                   | Not started |       |
| Riia-PetterLarrsonsDatasets       | Not started |       |
| Victoria-pilot-bone-data          | Not started |       |
| living_trees_gothenburg_stockholm | In progress |       |
| lund_archaeology                  | In progress |       |
| lund_living_trees                 | In progress |       |
| riia-glykou_et_al_2021            | In progress |       |
| Strucke_zenodo_v3                 | In progress |       |

#### Test projects, or old copies

| Project                      | Notes                 |
|------------------------------|-----------------------|
| arbodat-rebecka              | Copy of Arbodat pilot |
| Riia_copy_Brunos-Strucke     | Copy of early Strucke |
| Athena_copy__Brunos-Strucke  | Copy of early Strucke |
| Strucke_zenodo_v3_MS         | Copy of early Strucke |
| Victoria_copy_Brunos-Strucke | Copy of early Strucke |
| copy_strucke_MS              | Copy of early Strucke |

## Alternatives Considered

- **Switch every project at once:** removes the per-project check.
- **Derive pairs from project names:** the pair must be an approved choice.

## Risks And Tradeoffs

- The first delivery fixes the scope name and the registered keys. Review before running it.
- Editing a project file directly bypasses the application's save checks. Validation and ingestion are the only later checks.
- Projects that share a pair share identities, so their keys must mean the same thing.

## Testing And Validation

The completed checklist is the record. No automated suite is added.

## Acceptance Criteria

- `P-AC-1` Old `sead-change-request:*` scopes and the decision about them are recorded before the first project is enabled.
- `P-AC-2` Each enabled project has an approved registered pair, reviewed keys and one verified provider row.
- `P-AC-3` Each enabled project has a recorded delivery with matching `scope_name` and `run_id` in the response and manifest, deployed and reconciled.
- `P-AC-4` After the first project's delivery is deployed, a later delivery, from that project or another, links by approved ID to a row it created.

## Open Questions

- Which Shape Shifter projects follow the [first two](#first-two-projects), in which order, and with which pair? Data already in SEAD is not enabled project by project. To be answered in phase 8, before step 1 of each.
- Decided 2026-12-18 by Roger Mähler: the BugsCEP data already in SEAD is part of the cutover. A `bugscep` provider is defined, but how new BugsCEP data reaches SEAD through Shape Shifter is not decided here.
- Decided 2026-12-18 by Roger Mähler: Roger Mähler approves provider-schema pairs and business key reviews.
- Does step 6 get an exception for a taxa-only delivery, or does the taxa model get a `submission` entity? To be answered in phase 8, before `arbodat-taxa` reaches step 6.

## Final Recommendation

Check the old scopes once, then take projects through the checklist one at a time, starting with `arbodat-taxa`.
