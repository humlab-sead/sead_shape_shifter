# Reconciliation Label Grouping — Phase 2 Task Plan

## Phase Summary

**Goal:** Let a reviewer curate a New reconciliation decision, export those values, and use them in the change request's insert after checking target-model uniqueness.

**Readiness:** Validated for implementation. Phase 1's version checks are in `dev`. Phase 2 adds the first formats that can carry curated values. No Authority Service release, SIMS request change, or grouping work is required.

**Sources:** [Proposal](RECONCILIATION_LABEL_GROUPING.md), [Phase 2](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-2-curated-values-and-uniqueness), and [Phase 1 execution record](RECONCILIATION_LABEL_GROUPING_PHASE_1_TASK_PLAN.md#execution-record).

1. [x] `PH2-AC-1` (`P-AC-4`): A reviewer can enter curated values when marking a row New. The form excludes the public ID, foreign keys, and generated columns. Target-model validation checks the values, and the inserted row contains them.
2. [x] `PH2-AC-2` (`P-AC-5`): Editing and exporting curated values again replaces the values in the committed sidecar approval.
3. [x] `PH2-AC-3` (`P-AC-13`): Replacing a New decision discards curated values only after the reviewer sees and confirms the values to be discarded.
4. [x] `PH2-AC-4` (`P-AC-14`): Two New rows with equal unique-set values block export and name both business keys. A match against an existing SEAD row blocks submission and names the source key. Compare all columns of a composite set.
5. [x] `PH2-AC-5` (`P-AC-11`): A New row with no curated values inserts its source values. Projects without a resolved target model continue to use the existing review and export behavior.

## Repository Findings

**Repository basis:** `dev` at `643933db`, inspected 2026-12-04. Phase 1 changes were initially inspected in the worktree and landed in that merge during planning. The worktree was clean after the merge. Source and tests were used to confirm the Graphify results.

| Evidence | Finding and planning implication |
|---|---|
| `src/reconciliation/model.py::ResolvedEntityPair`; `backend/app/mappers/reconciliation_mapper.py::ReconciliationMapper`; both `mapping_manager.py` files under Core and backend reconciliation | The catalog read/write path round-trips through DTOs and allows `3.0`. The mapping manager allows sidecar `2.0` and uses a separate content hash for optimistic locking. Preserve the hash protocol and the catalog's existing handling of pre-`3.0` files. |
| `backend/app/services/reconciliation/service.py::get_resolved_source_data`; `resolvers.py::TargetEntityReconciliationSourceResolver` | Another-entity and SQL search sources can overwrite same-named non-key fields in the displayed row. Curation defaults and export comparisons must use the original normalized target-entity row, not the merged search input. |
| `backend/app/services/target_model_entity_options_service.py::_resolve_target_model`; `src/target_model/models.py::{EntitySpec,ColumnSpec}`; `src/target_model/data_validators.py` | The resolved project model has column metadata and FK relationships. The existing data checks use DataFrames, skip absent columns, and treat type mismatch as a warning. A decision needs a row-level check that follows these rules without relying on a singleton DataFrame's inferred dtype. |
| `backend/app/services/reconciliation/service.py::{update_mapping,save_decision_batch,delete_decision,replace_catalog,export_to_mapping}` | Single and batch saves are separate; so are deletion and whole-catalog replacement. Export verifies accepted candidates outside the project lock, then checks captured inputs and saves the sidecar with an expected hash. Committed New approvals are skipped today even if the decision changes. |
| `frontend/src/components/reconciliation/{ReconciliationGrid,ReconciliationView,ReconciliationWorkspace}.vue`; `frontend/src/stores/reconciliation.ts` | The candidate grid saves one decision at a time; Search/Browse stages and batch-saves drafts. The store already compares loaded and current saved decisions, but that comparison is advisory. Grid deletion uses a separate dialog. Both review flows need the curation form and discard protection. |
| `backend/app/services/reconciliation/service.py::{search_selection,browse_selection}` | Browse can return a complete list within advertised limits. Search is ranked and bounded, not an exact-name endpoint. Compare returned names for exact equality; a search miss cannot establish absence. |
| `backend/app/services/project_ingester_service.py::_attach_local_only_approvals`; `ingesters/sead_change_request/ingester.py::_local_only_approval_errors` | Trusted submission context already carries committed approvals with checked ownership and encoded business keys. SIMS allocation reads source keys. Do not curate values before identity work or resolve approvals by matching labels. |
| `ingesters/sead_change_request/{preparation,target_projection,package_builder,collision_checks}.py`; `backend/app/services/ingester_runtime.py::SeadChangeRequestTargetCollisionChecker.row_exists` | Direct packages use projected target values; inline staging packages retain local FKs. `row_exists` already supports conjunctions, and staged deployment checks complete unique sets after FK resolution. The new submission check must use projected values, not staging-local IDs. |
| `resources/target_models/sead_standard_model.yml::{feature_type,colour}` | `feature_type` provides a name and description form example. `colour` has a composite unique set on `method_id` and `colour_name`. Its method ID must be included in uniqueness but never editable. |

## Scope

- **In:** Ungrouped New decisions; catalog and sidecar formats; target-model form and validation; advisory name warnings; confirmed discard; explicit export; curated insert values and uniqueness in the SEAD change request.
- **Out:** Groups, aliases, SIMS protocol and replay behavior, existing-row editing, changes to source or normalized output, and changes to ranked candidate matching.
- **Confirmed behavior:** Use existing Authority Search/Browse for name warnings. On submission, fail when an approved New insert has a checkable unique set but no target database checker. This includes approved New rows that keep source values; it does not change checker requirements for unrelated rows.

## Work Breakdown

### Area 1: Store curated values without migrating uncurated projects

**Objective:** Both files round-trip curated fields, and writes that contain none keep the existing formats.

**Dependencies:** Phase 1.

- [x] `T1.1` **Change:** Add a shared, optional `curated_values` field and conditional format versions.
  - **Target:** `src/reconciliation/model.py::ResolvedEntityPair`, `src/reconciliation/mapping_model.py::{LocalOnlyApproval,MappingCatalog}`, `src/reconciliation/mapping_manager.py::MappingManager`, `backend/app/models/reconciliation.py::{ResolvedEntityPair,DecisionUpdateRequest,DecisionDraft,SavedDecision,EntityResolutionCatalog}`, `backend/app/mappers/reconciliation_mapper.py::ReconciliationMapper`, `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager`, and catalog PUT handlers in `backend/app/api/v1/endpoints/reconciliation.py`.
  - **Current → required:** Decisions and approvals currently hold no insert overrides. Add an optional column-to-scalar map for New decisions and their approvals. An absent key keeps the source value; an explicit `null` is a requested NULL, subject to validation.
  - **Implementation:** Use finite scalars (including typed booleans and numbers, and serialized dates) and reject lists, objects, and non-finite numbers. Persist nonempty maps only for New. Support catalog `3.0`/`3.1` and sidecar `2.0`/`2.1`; select the newer format only if a saved file contains a nonempty curated map anywhere. Keep explicit null entries and omit absent/empty maps. Reject unsupported on-disk versions before mutation and reject curated data declared under an old on-disk format rather than dropping it. Share version rules with raw and structured PUT; return the saved version. Regenerate `frontend/src/schemas/reconciliationSchema.json` via `make generate-schemas`.
  - **Constraints:** Keep atomic writes, sidecar optimistic locking, existing owner and timestamp behavior, and older catalog handling. The content hash is not a format version. No eager rewrite.
  - **Validation:** `V-1`, `V-2`, `V-6`.

- [x] `T1.2` **Change:** Share target-model rules for eligible columns, effective values, and complete unique-set tuples.
  - **Target:** `src/reconciliation/curation.py` (`NEW`); use `EntitySpec`, `ColumnSpec`, and the semantics in `src/target_model/data_validators.py` and `RequiredColumnsConformanceValidator` in `src/target_model/conformance.py`.
  - **Current → required:** There is no pure helper shared by reconciliation and submission. Build the editable set from target-model columns minus the public ID, generated columns, direct FK columns (including optional/conditional FKs), and `system_id`; bridge-mediated relationships do not create a direct column.
  - **Implementation:** Validate overrides and the effective eligible values against requiredness, nullability, logical types, and `allowed_values`. Identify the column in each issue. Use the same scalar rules at decision save, export, and submission; do not turn an invalid value into a source fallback. Derive absent vs explicitly null before pandas coercion. For uniqueness, compare each declared set as an ordered tuple of normalized scalar values; distinguish real null/missing values from `0`, `false`, and `""`. Match current staging semantics: do not compare a set containing a genuine NULL or an omitted value as though it were a complete set.
  - **Constraints:** No I/O in Core, and no global change to the conformance validators or SQL equality rules. Do not trim or case-fold data for uniqueness.
  - **Validation:** `V-1` uses small inline specs with required and nullable fields, an enum, an optional FK, and a composite set.

**Completion evidence:** Both file kinds survive legacy and curated round trips, view schema and models agree, and all callers use the same eligibility and scalar rules.

### Area 2: Supply form defaults, protect writes, and check export

**Objective:** Authorized review writes and explicit export carry validated values by business key, without changing search input or overwriting newer decisions.

**Dependencies:** Area 1.

- [x] `T2.1` **Change:** Provide curation metadata and unmerged source defaults.
  - **Target:** `backend/app/services/reconciliation/{service,resolvers}.py`, `backend/app/models/reconciliation.py`, `backend/app/api/v1/endpoints/reconciliation.py`, `docs/AUTHORIZATION_ROUTE_INVENTORY.md`.
  - **Current → required:** The preview is a list of enriched rows but cannot identify which fields can be curated or which values came from the normalized target row.
  - **Implementation:** Keep the preview response a list, adding optional per-row `curated_values` and namespaced `curation_source_values` from the unmerged target row. Expose column descriptors once per spec at `GET /projects/{project_name}/reconciliation/{entity_name}/{target_field}/curation-options` (`NEW`, `project:read`); include required, nullable, type, choices, and an editable name field when identifiable (use the target model's `<entity>_name` column when present). Resolve through `ProjectMapper.to_core()` and `TargetModel.model_validate`, following the existing target-model resolution pattern. Distinguish no configured/matching model (unavailable) from an invalid configured model (show an error; don't silently enable unvalidated curation). Preserve existing preview fields and source strategies.
  - **Validation:** `V-2` includes authorization, no model, and a keyed alternate search source whose name differs from the normalized target name.

- [x] `T2.2` **Change:** Save and edit curated decisions; require confirmation for destructive row changes.
  - **Target:** `ReconciliationService::{update_mapping,save_decision_batch,delete_decision,mark_as_unmatched,replace_catalog,create_specification,delete_specification}`, their endpoint handlers and reconciliation DTOs.
  - **Current → required:** Decision writes can replace or delete a New decision even if another reviewer just changed it. Reuse key/row checks, edit authorization, locks, and row-specific issues; extend single and batch writes to validate and echo curated values.
  - **Implementation:** On a New-to-New update without a curation field, keep existing overrides. To change to another status, delete a decision, or intentionally clear all overrides, send the exact displayed old map as `expected_curated_values`. Compare it with the latest map under the project lock; missing or stale confirmation rejects the write with a reload/review message. Include no confirmation field in persisted data. Keep a batch atomic and return the failing key/column. Newly supplied or edited overrides require the current normalized target row; keep source snapshots separate from the edits. Guard whole-catalog PUT and spec creation/deletion against adding, changing, or dropping curated decisions outside the row editor; round-trip unchanged curated decisions and leave non-curated operations alone.
  - **Constraints:** Accepted references, manual-link conflicts, business-key identity, and existing permissions keep their rules. Discard rejection must precede catalog or sidecar cleanup.
  - **Validation:** `V-2` covers invalid fields and values, explicit null, save/reload/edit, an unconfirmed bulk deletion, and rejected stale confirmation with no file change.

- [x] `T2.3` **Change:** Check New rows at export and refresh changed committed approvals.
  - **Target:** `backend/app/services/reconciliation/service.py::ReconciliationExportPreflight`, `ReconciliationService::{export_to_mapping,_prepare_export_to_mapping_locked,_refresh_export_preflight_locked,_export_to_mapping_locked}`.
  - **Current → required:** Export skips an existing committed approval from the same owner. Now compare its normalized curated map; only a changed map (including removal) or an uncommitted/new approval warrants a write.
  - **Implementation:** For a resolved model and a spec with New decisions, load fresh unmerged target rows once and index by the existing encoded key. Revalidate curated decisions against their effective values. Check all New rows, including uncurated ones, against every declared unique set. For FK components use direct public IDs when declared, known parent public IDs when available, and otherwise compare the same local parent identity in its own namespace; distinct local parents can still resolve to the same target ID at submission. Reject ambiguous/missing New keys and duplicates before any write, giving both keys and the column set for duplicates. Do not await preview or Authority calls under the lock: capture inputs, do I/O, then recheck catalog/project/sidecar and resolved model before saving. Keep the final sidecar hash check.
  - **Constraints:** Preserve accepted verification, untouched/manual links, owner claims, obsolete-entry cleanup, and a no-op re-export. Without a resolved model, no new check for ordinary uncurated New decisions; reject exporting saved overrides if the model they require is no longer available.
  - **Validation:** `V-2`, `V-3`; include stale inputs, changed vs unchanged re-export, and a composite match with different-method counterexample.

**Completion evidence:** Both review APIs reload the persisted decision. Duplicate export writes nothing, unchanged re-export writes nothing, and edited values replace the exported map in one save.

### Area 3: Add the form to both review workflows

**Objective:** Reviewers can see the source defaults, choose insert values, and understand when they are about to lose saved edits.

**Dependencies:** Areas 1 and 2.

- [x] `T3.1` **Change:** Use one curation form in the candidate grid and Interactive Search/Browse.
  - **Target:** `frontend/src/components/reconciliation/NewDecisionCurationDialog.vue` (`NEW`); `ReconciliationGrid.vue::{confirmLocalOnly,persistDecision}`, `ReconciliationWorkspace.vue::{stageNew,stageSelected,buildDrafts,saveDecisions}`, `ReconciliationView.vue::{handleUpdateMapping,removeSavedEntry}`, `frontend/src/{api,stores,types}/reconciliation.ts`.
  - **Current → required:** New currently saves or stages a status without values. Open the form before that action; prefill from the unmerged normalized row and overlay any saved/staged edits. Keep the original label visible. Show curated values and an edit action under the grid's existing New filter.
  - **Implementation:** Use column descriptors for controls and explicit null vs use-source behavior. Save only overrides, not a copy of every default. Preserve staging, batch save, keyboard navigation, and restore of older browser drafts. Carry curated values through request bodies, saved-state comparison, and preview patching. Before replacing New via candidate acceptance, rejection, or removal, show the fields and values that would be discarded and require confirmation. Do the same for saved or staged workspace decisions as applicable; preserve drafts on cancel, validation error, or server conflict. With no curation options, keep the current New action.
  - **Warnings:** Compare the effective name with other saved/staged New rows in this specification, excluding the current key. Reuse type-scoped Authority Browse when a complete list is already loaded or can be fetched within advertised limits; otherwise use bounded ranked Search and compare the returned names for exact equality. Do not mistake `id:` syntax for a literal-name query. Debounce edits, discard stale replies, and show unavailable/limited coverage rather than asserting uniqueness on a miss. Never block a valid New save because the warning lookup failed or found a match.
  - **Validation:** `V-4`; cover both entry paths, an edited name, discard cancel/confirm, unavailable name lookup, stale responses, no-model fallback, and a batch that preserves edits after a failed save.

**Completion evidence:** Both review interfaces persist the same curated values without altering the source label, and no normal row action silently drops them.

### Area 4: Apply overrides and check inserts before emitting a change request

**Objective:** Only approved New inserts use curated values, and uniqueness is checked on the actual insert values.

**Dependencies:** Area 1 for shared rules, Area 2 for exported approvals.

- [x] `T4.1` **Change:** Carry validated overrides to insert packages without modifying identity inputs.
  - **Target:** `backend/app/services/project_ingester_service.py::_attach_local_only_approvals`; `ingesters/sead_change_request/{ingester,preparation,package_builder,contracts}.py`, `InlineInsertDeployStrategy` and `CopyCsvDeployStrategy` in `sql_builder.py`, and `render_inline_staging_deploy` in `inline_staging_sql.py`.
  - **Current → required:** Existing trusted approvals match normalized rows, but those rows' source values reach the artifact unchanged. Continue to take values only from a committed, owner-verified approval. If exported overrides and the current New decision differ, reject with an instruction to re-export rather than applying a draft or trusting edited sidecar values.
  - **Implementation:** Match approvals to normalized rows before overlay by encoded key; reject invalid or forbidden overrides against the resolved model before SIMS work. Apply to copies for insert row states only: share effective insert values between the projected collision input, direct package, and staging package, while retaining staging-local FKs for deployment. Make required-field checks see the effective insert values; do not use edited business-key column values for identity matching or SIMS requests. If a column was absent from the source and only some rows supply it, preserve per-insert column presence so other rows omit it and still get database defaults; explicit NULL remains NULL. Use per-row column selection for inline INSERT, deterministic column-set payloads for COPY, and insert-column groups within staging after its existing FK resolution and checks. Preserve table order, row totals, and one-file/statement paths for unchanged inputs.
  - **Constraints:** No curation of referenced or updated rows. No changes to the normalized frames, approved-link binding, or FK projection. Do not change deploy strategy defaults.
  - **Validation:** `V-5a`, `V-5b`; assert generated INSERT/COPY/staging data, original frame and SIMS identity values, omitted-column vs NULL behavior, and rejection of changed or invalid approval values.

- [x] `T4.2` **Change:** Block duplicate approved New inserts against the batch and SEAD.
  - **Target:** `ingesters/sead_change_request/collision_checks.py::{check_projected_collisions,TargetCollisionChecker}`, `SeadChangeRequestIngester::_ingest_resolved`, and the existing staging unique-set check. Reuse `backend/app/services/ingester_runtime.py::SeadChangeRequestTargetCollisionChecker.row_exists`.
  - **Current → required:** Primary allocated rows are checked for public-ID collisions; only derived bridge rows use `row_exists`. For approved New inserts, check complete unique sets after curation and projection. Detect same-batch duplicates again here (including distinct local FKs with one resolved target ID) and call `row_exists(target_table, {column: value, ...})` for each checkable set. Use the artifact's target schema for staging. A collision must identify the business key(s), target table, and columns and prevent artifact emission.
  - **Constraints:** Keep current target-ID and bridge checks. Do not use partial composite filters or local-system IDs for database checks. If staging can only resolve a value during deployment, leave that set to its existing post-resolution SQL check, not a guessed database probe. If a complete set is checkable but the checker is absent or the target lookup fails, report that uniqueness could not be verified and emit no artifact. Do not require a checker for unaffected rows.
  - **Validation:** `V-5a`, `V-5b`; include a target match, different composite FK, same-batch duplicates, missing checker, deferred staging FK, and regression for an uncurated insert without a conflict.

**Completion evidence:** All three deploy strategies carry the validated overrides for approved inserts only. A matching target tuple or duplicate batch tuple stops artifact emission.

### Area 5: Document the review and submission rules

**Dependencies:** Areas 1–4.

- [x] `T5.1` **Change:** Update [the reconciliation guide](../../../other/RECONCILIATION_GUIDE.md) and [in-app reconciliation help](../../../../frontend/src/components/reconciliation/reconciliationHelp.ts). Explain both New actions, edit via the New filter, confirmed discard, advisory warning limits, the need to re-export, checker requirements, and how to fix uniqueness conflicts. Describe the format versions and rollback limit in the guide's catalog reference. Record Phase 2 completion and evidence in the task and phase plans only after implementation.
  - **Validation:** `V-6`; verify wording against the shipped controls and messages.

**Completion evidence:** Reviewers can tell which actions save or export a decision, when values affect a change request, and why export or submission can be blocked.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` (`P-AC-4`) | `T1.1`, `T1.2`, `T2.1`, `T2.2`, `T3.1`, `T4.1` | `V-1`, `V-2`, `V-4`, `V-5a`, `V-5b` | Correct form defaults/exclusions, validated save, and exact values in an insert artifact. |
| `PH2-AC-2` (`P-AC-5`) | `T1.1`, `T2.2`, `T2.3`, `T4.1` | `V-2`, `V-3`, `V-5a` | Export updates a committed map after edit; reload reads it, and an unchanged export does not write. |
| `PH2-AC-3` (`P-AC-13`) | `T2.2`, `T3.1` | `V-2`, `V-4` | The prompt shows discarded values; cancel or stale confirmation leaves decisions unchanged. |
| `PH2-AC-4` (`P-AC-14`) | `T1.2`, `T2.3`, `T4.2` | `V-1`, `V-3`, `V-5a`, `V-5b` | Both business keys in the export error; every composite component in the database lookup; no artifact after a conflict. |
| `PH2-AC-5` (`P-AC-11`) | `T1.1`, `T2.3`, `T3.1`, `T4.1`, `T4.2` | `V-1`, `V-2`, `V-3`, `V-4`, `V-5a`, `V-5b` | Old formats stay old, absent values stay absent, and uncurated non-conflicting inserts use source values. |

## Validation And Testing

The Python baseline commands below were run in two combined invocations with `uv run --no-sync pytest -q -p no:cacheprovider` (excluding the new `test_curation.py`): **394 and 142 passed**. Baselines cover current behavior, not the new cases. New or modified protected routes use `authorized_client`; target-database and SIMS dependencies use stubs rather than deployed services.

| ID | Command from repository root | Cases and assertions | Baseline | Execution result |
|---|---|---|---|
| `V-1` (`VM-2`) | `uv run --no-sync pytest -q -p no:cacheprovider tests/reconciliation/test_curation.py tests/reconciliation/test_mapping_sidecar.py backend/tests/services/test_reconciliation_catalog_loading.py backend/tests/mappers/test_reconciliation_mapper.py` | `test_curation.py` (`NEW`): inline feature-type-like spec and colour-like composite; forbidden IDs/FKs/generated fields, invalid categorical/typed values, missing vs null and full tuple equality. Existing files: encoded key, explicit null, conditional format, unchanged old shape, and unsupported versions. | Pass for existing files; new file not run. | Pass. |
| `V-2` (`VM-2`) | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/services/test_reconciliation_service.py backend/tests/api/v1/test_reconciliation_decisions.py backend/tests/api/v1/test_reconciliation_decisions_batch.py backend/tests/api/v1/test_reconciliation_specifications.py backend/tests/api/v1/test_reconciliation_selection.py` | Use temporary catalog/sidecar and mocked preview rows. Assert authorized form metadata; mismatched alternate-source values cannot prefill the form; no model preserves ordinary New; rejected batches and stale/unconfirmed discard leave catalog bytes unchanged. Both whole-catalog PUT variants preserve curated data unchanged and refuse destructive writes. Existing selection tests protect ranked/ID/Browse contracts. | Pass. | Pass. The cache-only preview tests stub the optional target-model lookup as unavailable. |
| `V-3` (`VM-2`, `VM-3`) | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/api/v1/test_reconciliation_export.py` | Extend existing local-only export fixtures: two distinct encoded keys with edited values that collide; same name/different `method_id` does not collide; local-system and known public-ID input are not confused. Compare pre/post sidecar bytes on failure and no-op; edit, re-export, and reload a previously committed approval. Accepted verification and ownership regressions still pass. | Pass. | Pass. |
| `V-4` (`VM-4`) | `pnpm --dir frontend test:run src/components/reconciliation/__tests__/ReconciliationGrid.test.ts src/components/reconciliation/__tests__/ReconciliationView.test.ts src/components/reconciliation/__tests__/ReconciliationWorkspace.test.ts src/components/reconciliation/__tests__/NewDecisionCurationDialog.test.ts src/stores/__tests__/reconciliation.test.ts` | Stub descriptors, source defaults, Authority results, and decisions. Assert no ID/FK/generated controls, edited payload, two kinds of name warning, unavailable lookup without a blocked save, existing New filter with edit values, cancel vs confirm on replacement/removal, and no lost draft on rejected batch. | Pass: 116 tests. | Pass: 125 tests across five files. |
| `V-5a` (`VM-3`) | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/services/test_project_ingester_service.py backend/tests/ingesters/test_sead_change_request_ingester.py backend/tests/ingesters/test_sead_change_request_collision_checks.py` | Extend `test_compound_approval_matches_keys_not_duplicate_labels` and stub checker cases. Assert original keys in SIMS, exact curated and uncurated row values, all projected tuple filters sent to `row_exists`, no probe for a partial tuple, and no artifact for duplicate/failed/missing checks. Include owner-valid but stale approval and non-New rows. | Pass. | Pass. |
| `V-5b` (`VM-3`) | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/ingesters/test_sead_change_request_package_builder.py backend/tests/ingesters/test_sead_change_request_sql_builder.py` | Supply one normalized table with an optional column supplied for one insert, explicitly null for a second, and omitted for a third. Assert correct columns and values per row for all strategies, unchanged COPY totals, staging-local FK resolution, and post-resolution checks for deferred tuples. | Pass. | Pass. |
| `V-6` | `make check-schemas`; `uv run --no-sync pytest -q -p no:cacheprovider tests/scripts/test_generate_schemas.py`; `make check-layer-imports`; `pnpm --dir frontend exec vue-tsc --noEmit`; `make check-doc-links`; `git diff --check` | Add a schema assertion for the optional scalar map. Generated JSON agrees with the DTOs; no layer, TypeScript, link, or whitespace errors. | Pass: schema tests, layer imports, frontend types, and doc links. Fail: `make check-schemas` reports pre-existing drift in `reconciliationSchema.json`, which `T1.1` regenerates. Diff check not run on implementation. | Pass after `make generate-schemas`; schema, TypeScript, link, and whitespace checks all pass. |

## Deliverables

| Deliverable | Targets | Tasks | Completion evidence |
|---|---|---|---|
| Versioned decisions and approvals | `src/reconciliation/{model,mapping_model,mapping_manager}.py`; `backend/app/models/reconciliation.py`; `backend/app/mappers/reconciliation_mapper.py`; `backend/app/services/reconciliation/mapping_manager.py`; `frontend/src/schemas/reconciliationSchema.json` (generated) | `T1.1` | `V-1`, `V-2`, `V-6` |
| Shared curation rules | `src/reconciliation/curation.py` (`NEW`) | `T1.2` | `V-1`, `V-5a` |
| Reconciliation API, decisions, and export | `backend/app/api/v1/endpoints/reconciliation.py`; `backend/app/services/reconciliation/{service,resolvers}.py`; `docs/AUTHORIZATION_ROUTE_INVENTORY.md` | `T1.1`, `T2.1`–`T2.3` | `V-2`, `V-3` |
| Review forms and state | `frontend/src/components/reconciliation/{ReconciliationGrid,ReconciliationView,ReconciliationWorkspace}.vue`; `frontend/src/components/reconciliation/NewDecisionCurationDialog.vue` (`NEW`); `frontend/src/{api,stores,types}/reconciliation.ts` | `T3.1` | `V-4`, `V-6` |
| Insert data and uniqueness | `backend/app/services/project_ingester_service.py`; `ingesters/sead_change_request/{ingester,preparation,package_builder,contracts,collision_checks,sql_builder,inline_staging_sql}.py` | `T4.1`, `T4.2` | `V-5a`, `V-5b` |
| Tests | Exact targets in `V-1`–`V-6`; `tests/reconciliation/test_curation.py` (`NEW`) | `T1.1`–`T4.2` | `V-1`–`V-6` pass |
| Review and handoff docs | `docs/other/RECONCILIATION_GUIDE.md`; `frontend/src/components/reconciliation/reconciliationHelp.ts`; this task plan and the source phase plan (update progress and evidence during implementation) | `T5.1` | Review guide matches behavior; progress and validation recorded |

## Progress Tracker

| Area | Status | Dependencies |
|---|---|---|
| Area 1 | Done | Phase 1 merged |
| Area 2 | Done | Area 1 |
| Area 3 | Done | Areas 1, 2 |
| Area 4 | Done | Areas 1, 2 |
| Area 5 | Done | Areas 1–4 |

## Definition Of Done

- [x] Each phase criterion has passing evidence linked to task and validation IDs.
- [x] Old-format files, existing accepted/manual mappings, and uncurated source inserts behave as specified.
- [x] Curated values reach approved inserts only; source values, keys, and unrelated dispatchers are unaffected.
- [x] All three artifact strategies preserve omitted columns and explicit NULLs and report duplicate insert values at the appropriate check.
- [x] The schema, route inventory, help, guide, and both plans agree with the implemented behavior.
- [x] Deviations and remaining release constraints are recorded; no unresolved decision affects implementation or validation.

## Execution Record

Implemented in the current worktree on 2026-12-04; not committed.

| ID | Result |
|---|---|
| `V-1` | Pass |
| `V-2` | Pass after cache-only preview tests were updated to stub the optional target-model lookup as unavailable. |
| `V-3` | Pass |
| `V-4` | Pass: 125 tests across five files. An existing asynchronous workspace-search test failed in one concurrent run and passed in the standalone rerun; no change was made to that test or search behavior. |
| `V-5a` | Pass |
| `V-5b` | Pass |
| `V-6` | Pass after `make generate-schemas`; generated schema, schema test, layer-import, frontend type, documentation-link, and whitespace checks all pass. |

`PH2-AC-1` is supported by `V-1`, `V-2`, `V-4`, `V-5a`, and `V-5b`. `PH2-AC-2` is supported by `V-2`, `V-3`, and `V-5a`. `PH2-AC-3` is supported by `V-2` and `V-4`. `PH2-AC-4` is supported by `V-1`, `V-3`, `V-5a`, and `V-5b`. `PH2-AC-5` is supported by `V-1` to `V-5b`.

## Risks And Open Questions

- **Different search and insert rows:** Reconciliation can use a separate search source. Using the merged preview for curation would silently copy search-only values into the insert. Exercise both source paths in `V-2` and verify the actual artifact in `V-5a`.
- **Concurrent data changes:** Export can prove duplicates with comparable FK values; only submission sees the final projected target IDs. Generation-time checks cannot lock out later SEAD writes. Keep the existing staging-time checks and database constraints.
- **Rollback:** An older binary rejects the new format, by design. Back up files before rollout; restore a matching backup if rolling back. Do not bypass the version checks.
- **Execution handoff:** If source, tests, or approved decisions conflict with this plan, stop and report the evidence rather than filling the gap with a broader design.
