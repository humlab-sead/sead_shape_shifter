# Project Delivery Checklist

Use this checklist to enable a Shape Shifter project to deliver data to SEAD, and to run its first delivery. It is for the operator who runs the delivery and the person who approves it. Keep a completed copy for each project, with names and dates.

The first Dispatch registers the project's scope and business keys in SIMS, the SEAD identity service, and issues permanent IDs. SIMS cannot rename or merge scopes. Finish steps 1 to 6 before it.

## Prepare the project

1. **Approve the provider-schema pair.** Roger Mähler approves one registered pair of `data_provider_code` and `provider_schema`. Projects that share a pair share identities, so their keys must mean the same thing.
2. **Review the business keys** of the transformed data. Each ordered key must identify the intended entity, and the same key in a later delivery must mean the same source entity. Every tracked entity needs keys. Roger Mähler approves them.
3. **Save the pair** in the project file, with ingestion for the project stopped. Record who changed it and when.
4. **Add the provider row.** The project needs one `type: fixed` entity called `data_provider`, with `public_id: data_provider_id`, `keys: [data_provider_code]` and exactly one row. Confirm that the ID and code identify the same row in `tbl_data_providers`. Do not add `submission` or `submission_state` entities, because the ingester builds those tables.
5. **Validate the project.** All validation types must pass.
6. **Link or approve every new row, then do a dry run.** See [Dispatch](USER_GUIDE.md#step-6--dispatch) in the user guide. A dry run reads SEAD, but does not contact SIMS and issues no IDs. Its change request cannot be deployed.

## Deliver

7. **Validate and Dispatch.** Use the `inline_staging` deploy strategy if the delivery adds child rows, such as `analysis_entity` or `abundance`. The other strategies block them. Check that:
   - the response and `manifest.json` have the same `scope_name` and `run_id`
   - the change request has one provider row, one submission row, and one `tbl_submission_tracked_entities` row for each new tracked row
8. **Withdraw any earlier generated change request** for the same submission before adding this one to the Sqitch plan, and record who checked. Rejecting identities in SIMS does not revoke generated SQL. If the earlier one is already deployed, do not withdraw it; correct it with a new change request.
9. **Deploy to staging and run the coverage check.** It must report no findings. See [Backfill and Coverage Check](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/SIMS/OPERATIONS.md#backfill-and-coverage-check) in the Authority Service.

## Stop a project

Remove its saved pair or make it invalid. Ingestion then fails before it contacts SIMS or writes files. Do not rename the scope or schema code.

## Projects

No project has completed the checklist (2026-12-29). The preparation column is the status recorded on 2026-12-19. It describes work on the project itself, not delivery.

| Project | Preparation | Notes |
|---|---|---|
| `arbodat-taxa` | Completed | First. See the [Arbodat proposal](proposals/ENABLE_ARBODAT_PROJECTS/ENABLE_ARBODAT_PROJECTS.md) |
| `rebecka-arbodat-2` | Completed | Second. See the same proposal, which lists corrections still needed |
| `Athena_Ceramics` | Not started | |
| `Riia-PetterLarrsonsDatasets` | Not started | |
| `Victoria-pilot-bone-data` | Not started | |
| `living_trees_gothenburg_stockholm` | In progress | |
| `lund_archaeology` | In progress | |
| `lund_living_trees` | In progress | |
| `riia-glykou_et_al_2021` | In progress | `sead_change_control` issues [#442](https://github.com/humlab-sead/sead_change_control/issues/442), [#443](https://github.com/humlab-sead/sead_change_control/issues/443) and [#444](https://github.com/humlab-sead/sead_change_control/issues/444). Add each export as a new change request |
| `Strucke_zenodo_v3` | In progress | `sead_change_control` issue [#446](https://github.com/humlab-sead/sead_change_control/issues/446) covers the Strucke pilot. Add the export as a new change request |

The order and pairs of the projects after the first two are not decided. Decide them before step 1 of each.

These are test projects or old copies, and are not delivered: `arbodat-rebecka`, `Riia_copy_Brunos-Strucke`, `Athena_copy__Brunos-Strucke`, `Strucke_zenodo_v3_MS`, `Victoria_copy_Brunos-Strucke` and `copy_strucke_MS`.
