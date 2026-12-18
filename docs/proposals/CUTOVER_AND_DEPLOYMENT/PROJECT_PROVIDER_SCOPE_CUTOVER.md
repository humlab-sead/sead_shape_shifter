# Move Existing Projects To Provider-Schema Scopes

## Status

- Proposed cutover — draft for review
- Scope: a per-project checklist for using a provider-schema scope in production; no application code
- Goal: enable projects one at a time, with a recorded check for each

Related: [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (this checklist is its gate 8 and phase 8 of the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md)) and the completed [provider scope proposal](../done/PROJECT_DATA_PROVIDER_SCOPE/PROJECT_DATA_PROVIDER_SCOPE.md).

## Summary

The provider-schema scope code is complete. What remains for each project is deployment data and review: an approved pair, a verified provider row, reviewed business keys and one recorded delivery.

## Problem

A project's pair decides its SIMS scope. Scope names cannot be changed once used, so each assignment needs approval and a check before real data is delivered.

## Scope

- one check for old `sead-change-request:*` scopes
- a checklist per project

## Non-Goals

- application changes; report needed changes as separate development work
- migrating, merging or renaming SIMS scopes
- backfill and other prerequisites in the cutover proposal

## Current Behavior

Checked against the repository on 2026-12-04:

- A project without a registered saved pair fails before any SIMS request, target-database access or file write. There is no fallback to a project-name scope.
- The registry files under `deployment/container/resources/data-providers` include `swedigarch`, `mal`, `strucke`, `skea`, `afl_sth`, `bugscep`, `dendro_guld`, `dendro_lund` and `dendro_sth` providers. The `arbodat-pilot` record is still there, but the Arbodat pilot uses `swedigarch` (decided 2026-12-18).
- Shape Shifter registers a project's ordered business keys with SIMS before identity resolution. SIMS rejects a different key list for the same scope and entity. Registration needs `SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN` and a matching caller in the Authority Service.
- Live project files under `data/` are deployment data and are not in git. Their current assignments on the target server have not been checked.

## Proposed Design

### Once: old scopes

List scopes named `sead-change-request:*` with `GET /identity/scopes` and check for bindings. If none must be kept, record that they are abandoned. If any must be kept, stop: SIMS has no merge or rename, so migration needs its own proposal.

Checked 2026-12-18: the running Authority Service listed only the internal scopes `sead://admin`, `sead://migration` and `sead://reconciliation`. There is no `sead-change-request:*` scope, so there is nothing to keep or abandon.

### For each project

These steps can be done early:

1. The data owner approves one registered pair.
2. Review the business keys of the transformed delivery: each ordered key identifies the intended entity, and a repeated key in a later delivery means the same source entity. Every tracked entity needs keys.
3. With ingestion for the project stopped, set `data_provider_code` and `provider_schema` in the project file. Record who changed it and when.
4. Add one `type: fixed` `data_provider` entity with `public_id: data_provider_id`, `keys: [data_provider_code]` and exactly one row. The operator confirms that the ID and code identify the same row in `tbl_data_providers`.
5. Run project validation.

These steps need gate 7 to have passed:

6. Run one delivery. Check that the response and `manifest.json` report the same `scope_name` and `run_id`, and that the generated change request has one provider row and one submission row.
7. Deploy the generated change request and run the [coverage check](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md#coverage-check).

For the first project, also run a second delivery that links to a row created by the first.

To stop a project, remove its saved pair or make it invalid. Ingestion then fails with no side effects. Do not rename the scope or schema code.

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
- `P-AC-4` The first enabled project has a second delivery that links to a row from the first.

## Open Questions

- Which projects are enabled, in which order, and with which pair? Resolve before step 1.
- Is BugsCEP part of this cutover? The registry now contains it, although the earlier plan excluded it.
- Who approves assignments and key reviews? `TBD`.

## Final Recommendation

Check the old scopes once, then take projects through the checklist one at a time.
