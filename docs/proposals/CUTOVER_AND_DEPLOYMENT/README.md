# Cutover And Deployment

Documents for switching SEAD to SIMS-issued identities. Start with the cutover proposal for the order of the work, then the phase plan for what each step delivers. All five proposals are approved.

| Document | Type | Decides or covers |
|---|---|---|
| [Cutover summary](SEAD_IDENTITY_CUTOVER_SUMMARY.md) | Summary | The gates, state S, the change requests behind it and the backfill, with status as of 2026-12-27 |
| [Cutover](SEAD_IDENTITY_CUTOVER.md) | Proposal | The eight gates and their order, the freeze, the rule for regenerated change requests |
| [Cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) | Phase plan | One phase per gate: what it delivers, when it passes, and which decisions it waits for |
| [Backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) | Proposal | How existing SEAD identities get into SIMS (gates 2, 3, 5 and 6) |
| [Identity snapshot change request](IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) | Proposal | How the change request `CR_s` defines state S, and the rules for editing older change requests (gate 5) |
| [Identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) | Proposal | Who issues IDs and UUIDs, and how later deliveries link to new rows (gates 3 and 7) |
| [Provider-schema scopes](PROJECT_PROVIDER_SCOPE_CUTOVER.md) | Proposal | Checklist for enabling each project (gate 8) |
| [SIMS entity set](SIMS_ENTITY_SET.md) | Reference list | The entities that get SIMS identities, with their child entities |

Project reviews:

- [`arbodat-taxa`](ARBODAT_TAXA_REVIEW.md), 2026-12-20: what is left before this project can generate a SEAD change request (gate 8)

Background:

- [Review of the proposals](background/CUTOVER_AND_DEPLOYMENT_REVIEW.md), 2026-12-09
- [How Sqitch changes give IDs to tracked rows](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/SQITCH_CHANGE_ID_CLASSIFICATION.md), 2026-12-09, in `sead_change_control`
- [PostgreSQL contract validation](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md)
- [Submission metadata proposal](../done/CHANGE_REQUEST_INGESTER/done/REFACTOR_SEAD_SUBMISSION_METADATA/REFACTOR_SEAD_SUBMISSION_METADATA.md)
