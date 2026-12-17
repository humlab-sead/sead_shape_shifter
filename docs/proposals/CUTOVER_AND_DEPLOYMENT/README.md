# Cutover And Deployment

Proposals for switching SEAD to SIMS-issued identities. Only the backfill is approved. Start with the cutover plan, which gives the order and gates.

| Document | Decides |
|---|---|
| [Cutover plan](SEAD_IDENTITY_CUTOVER.md) | Order, gates, SEAD release prerequisites and regenerated change requests |
| [Backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) | How existing SEAD identities get into SIMS |
| [Identity lifecycle after cutover](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) | Who issues IDs and UUIDs, and how later deliveries link to new rows |
| [Provider-schema scopes](PROJECT_PROVIDER_SCOPE_CUTOVER.md) | Checklist for enabling each project |

Background:

- [Review of the current versions](background/CUTOVER_AND_DEPLOYMENT_REVIEW.md), 2026-12-09
- [How Sqitch changes give IDs to tracked rows](https://github.com/humlab-sead/sead_change_control/blob/dev/docs/proposals/done/FIXED_IDS_FOR_TRACKED_TABLES/SQITCH_CHANGE_ID_CLASSIFICATION.md), 2026-12-09, in `sead_change_control`
- [PostgreSQL contract validation](../done/CHANGE_REQUEST_INGESTER/done/POSTGRESQL_CONTRACT_VALIDATION.md)
- [Submission metadata proposal](../done/CHANGE_REQUEST_INGESTER/done/REFACTOR_SEAD_SUBMISSION_METADATA/REFACTOR_SEAD_SUBMISSION_METADATA.md)
