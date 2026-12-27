# Shape Shifter Proposal Index

This index covers proposals and initiative records that need attention or provide current project context. It lists decision documents, not their supporting task plans, diagrams, or handoffs. Those remain linked from their parent documents.

## Open Proposals

| Proposal | Status | Decision or scope |
|---|---|---|
| [Linked Art Export from Shape Shifter](LINKED_ART_EXPORT/LINKED_ART_EXPORT.md) | Proposed change request — draft for review | Evaluate SEAD-to-Linked Art output through relational transformations and a registered output dispatcher before deciding on production support. |
| [Report Target Model Coverage Against SEAD](SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) | Proposed change request | Add a CLI that reports model-to-SEAD coverage against `docs/sead/columns.csv` and replace hand-written coverage counts in the guide and target-model README with the command. |
| [Publish Container Images From CI To GHCR And Deploy By Pull](GHCR_IMAGE_RELEASE.md) | Proposed change request | Build images in GitHub Actions, publish to GHCR, and deploy by digest-pinned pull instead of host-side builds and release archives. |
| [Move Existing Projects To Provider-Schema Scopes](CUTOVER_AND_DEPLOYMENT/PROJECT_PROVIDER_SCOPE_CUTOVER.md) | Approved 2026-12-19; not implemented | Check old project scopes once, then enable projects one at a time with an approved pair, reviewed keys, a verified provider row and a recorded delivery. |
| [Target Model Project Requirements](TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md) | Proposed change request — draft for review | Define project entity, link, and foreign-key value requirements and the remaining Shape Shifter support; model-to-SEAD gaps move to the [Target Model SEAD backlog](TARGET_MODEL_SEAD_BACKLOG.md). |
| [Carry Missing Source Values Through As A System Marker And Write Them As NULL](archive/MISSING_VALUE_MARKER.md) | Proposed change request — draft for review | Add a `use_null_sentinel` replacement rule that fills missing key values with one system marker, and have the Change Request write `NULL` for it where the target model allows. |
| [Project Folder Navigation With Breadcrumbs](FOLDER_NAVIGATION_WITH_BREADCRUMBS.md) | Proposed feature | Browse projects by their existing folder structure client-side, with breadcrumbs and URL-persisted folder state. |
| [Security Hardening Follow-up](SECURITY_HARDENING_FOLLOWUP/SECURITY_HARDENING_FOLLOWUP.md) | Proposed change request | Remediate unresolved application, authorization, deployment, and verification issues, including safeguards for future generic ingester routes. |
| [AI Project Advisor](SHAPESHIFTER_PROJECT_AI_ADVISOR/SHAPESHIFTER_PROJECT_AI_ADVISOR.md) | Feature proposal | Provide project-scoped advice grounded in project state, SEAD knowledge, and source-level investigation. |
| [Git-Backed Project Backups](GIT_BACKED_PROJECT_BACKUP.md) | Proposed feature — draft for review | Add an opt-in per-project git repository backend that commits project source files at the operation boundary, keeping the file-copy backend as default. |
| [Backfill Existing SEAD Identities Into SIMS](CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) | Approved 2026-12-04; released, backfill run 2026-12-27 | Build a SEAD starting state with a UUID on every tracked entity and no ID or UUID defaults, then copy its IDs and UUIDs into SIMS in one all-or-nothing run, initialize allocators, and check coverage. |
| [Keep SEAD And SIMS Identities In Step After Cutover](CUTOVER_AND_DEPLOYMENT/IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) | Approved 2026-12-19; software released, in effect after the backfill | Make SIMS the only issuer of tracked IDs and UUIDs, write both into new rows, and rely on SEAD constraints and guards instead of tracking deployment in SIMS. |
| [Cut Over SEAD To SIMS-Issued Identities](CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER.md) | Approved 2026-12-19; gates 1 to 6 passed | Order the switch into eight gates, from SEAD prerequisites through state S and backfill to per-project enablement. |
| [Create State S With An Identity Snapshot Change Request](CUTOVER_AND_DEPLOYMENT/IDENTITY_SNAPSHOT_CHANGE_REQUEST.md) | Approved 2026-12-26; `CR_s` deployed to staging 2026-12-27 | Define state S with a SEAD change request that sets all tracked UUIDs from a snapshot, so that builds from an empty database match SIMS. |

## Future Proposals

These proposals are deferred or not yet approved. See each document for its detailed status and scope.

| Proposal | Topic |
|---|---|
| BugsCEP pilot | Pilot draft implemented and validated on the current branch; importer migration continues. | [Pilot status and next work](future/BUGSCEP_PILOT_PROJECT.md) |
| [SEAD Change Request Ingester Post-MVP](CHANGE_REQUEST_INGESTER_POST_MVP/README.md) | Deferred capability proposals for the change request ingester; no combined delivery is accepted. |
| [Advanced FK Validation Modes](future/ADVANCED_FK_VALIDATION_MODES.md) | Direct, transitive, and path-based foreign-key validation. |
| [App-Managed Team Membership](future/APP_MANAGED_TEAM_MEMBERSHIP.md) | Manage team membership in the authorization database. |
| [Branch-Scoped Consumers For Mixed-Branch Parents](future/BRANCH_SCOPED_CONSUMERS_FOR_MIXED_BRANCH_PARENTS.md) | Let downstream entities select which branch of a mixed parent they consume. |
| [Authorization Schema Migration Registry](future/AUTHORIZATION_SCHEMA_MIGRATION_REGISTRY.md) | Version and register authorization database migrations. |
| [BugsCEP Importer Migration Runtime Decision Spike](future/BUGSCEP_IMPORTER_MIGRATION_IMPLEMENTATION_DECISION/BUGSCEP_IMPORTER_MIGRATION_IMPLEMENTATION_DECISION.md) | Test candidate runtime paths against the completed policy contract before choosing one. |
| [Create Entity From Query Tester](future/CREATE_ENTITY_FROM_QUERY_TESTER.md) | Add a Create Entity action in Query Tester with create-mode prefill and an authorization-aware project selector. |
| [Fixed-Entity Type Convention Enhancements](future/FIXED_ENTITY_TYPE_CONVENTION_ENHANCEMENTS.md) | Possible extensions to fixed-entity typing conventions. |
| [FK Null-Key Policy Model](future/FK_NULL_KEY_POLICY_MODEL.md) | Decide how missing foreign-key join values should be handled. |
| [Log Injection Sanitization](future/LOG_INJECTION_SANITIZATION.md) | Prevent user-supplied newlines from forging application log records. |
| [Native Application Authentication](future/NATIVE_APPLICATION_AUTHENTICATION.md) | Add application-managed authentication. |
| [Production Flip To The Authorized Server](future/PRODUCTION_FLIP_TO_AUTHORIZED_SERVER.md) | Move production traffic to the authorization-enabled server. |
| [Query Filter Engine Selection](future/QUERY_FILTER_ENGINE_SELECTION.md) | Make query-filter engine selection explicit. |
| [Release Cycle Evidence And Locking](future/RELEASE_CYCLE_EVIDENCE_AND_LOCKING/README.md) | Define release identity, verification evidence, and comparisons between runs. |
| [RuleSync For Unified Agent Instructions](future/RULESYNC_AGENT_INSTRUCTIONS_UNIFICATION.md) | Generate shared agent instructions from one source and detect drift. |
| [Server-Owned Resource Identifiers](future/SERVER_OWNED_RESOURCE_IDENTIFIERS.md) | Resolve generated resources through server-owned records rather than client paths. |
| [Target Model Ecosystem Enhancements](future/TARGET_MODEL_ECOSYSTEM_ENHANCEMENTS.md) | Consider future target-model tooling and distribution improvements. |
| [Unified File-Backed Entity Type](future/UNIFIED_FILE_BACKED_ENTITY_TYPE.md) | Replace separate file entity types with a unified type and format option. |
| [Allow The Change Request To Insert New Classifier Rows](future/ALLOW_NEW_CLASSIFIER_ROWS.md) | Allow a committed New approval on a classifier row to allocate while other rows stay lookup-only; one Shape Shifter planner rule blocks it, and SIMS already allows it. Compare the alternatives before starting. |

## On Hold

| Record | Status | Topic |
|---|---|---|
| [Raw Source Data Explorer](onhold/RAW_SOURCE_DATA_EXPLORER_PROPOSAL.md) | On hold; proposed product and technical direction | Investigate raw source data before mapping and transformation. |
| [Auto-Fix](onhold/AUTO_FIX.md) | Provisional feature; UI hidden | The backend retains a limited set of confirmation-based validation fixes. |
| [Reconciliation Future Improvements](onhold/RECONCILIATION_FUTURE_IMPROVEMENTS.md) | On hold; deferred items do not yet have a finalized scope or delivery decision. | Track reconciliation lifecycle improvements beyond explicit export-to-mapping. |

Other paused implementation and migration plans are available in [onhold/](onhold/). Completed or decided proposal records are available in [done/](done/).
