# Project Identity Strategy Overrides — Task Plan

## Phase Summary

**Plan type:** Direct single-phase task plan  
**Readiness:** Validated  
**Source:** [Project-Level Identity Strategy Overrides](PROJECT_IDENTITY_STRATEGY_OVERRIDES.md)

**Goal:** Let a project change a reconciled target-model entity to `tracked`/`allocate` without copying the shared model or requiring a reconciliation decision for each new row.

The user approved the proposal's current design and acceptance criteria for task planning in this conversation. The proposal file still labels itself a draft; this plan records the subsequent approval without changing that file. Backend, editor, schema, and documentation changes form one testable delivery; none needs an independently released milestone.

**Constraints and prerequisites**

- Support only an effective shared `reconciled` strategy overridden by the paired `identity_tracking: tracked` and `reconciliation: allocate`. Removing the entry restores the shared strategy.
- Resolve directives only through `ProjectMapper`; never write the resolved model over its `@load:` reference. Do not modify the shared target-model file.
- Apply existing business-key and `nullable_keys` rules. The user confirmed that an allowed nullable component may be missing; required components must be present, a complete key cannot be entirely missing, and keys must be unique.
- The user confirmed that a saved group with a New or undecided parent blocks the override even before export. All sidecar aliases block it, including uncommitted aliases. Accepted-parent groups remain usable through accepted links.
- Do not add a configuration restriction or rollout prerequisite based on live SIMS capabilities. Preserve the existing runtime capability preflight and its errors.
- Implementation must stop and report evidence if the repository state conflicts with this plan; do not substitute a different design or expand scope without approval.

**Acceptance criteria**

1. [x] `PH1-AC-1` (from `P-AC-1`) A project persists a selected entity's paired override in metadata, with the shared model unchanged.
2. [x] `PH1-AC-2` (from `P-AC-2`) Only `reconciled` → `tracked`/`allocate` is accepted; unknown entities, invalid pairs, and incompatible aggregate or sequence rules fail before ingestion. Removing the override restores the shared strategy.
3. [x] `PH1-AC-3` (from `P-AC-3`) A nonblank public ID remains an existing reference under both shared and overridden strategies.
4. [x] `PH1-AC-4` (from `P-AC-4`) Every transformed row of an overridden entity, including a row with an existing public ID, has a valid unique declared business key under existing nullable-key rules before any identity operation.
5. [x] `PH1-AC-5` (from `P-AC-5`) A valid mixed delivery references its supplied ID and requests allocation only for its blank ID, without a reconciliation specification or New approval.
6. [x] `PH1-AC-6` (from `P-AC-6`) Committed New approvals, any sidecar alias, and saved New-parent or undecided-parent groups block the override with an entity-specific error. Accepted links and existing public IDs remain usable and are not rewritten.
7. [x] `PH1-AC-7` (from `P-AC-7`) An entity without an override retains current reconciled behavior: approved New rows can allocate in `reconcile-exact` and `reconcile-fuzzy`, but not in `lookup-only` or `lookup-extensible`.
8. [x] `PH1-AC-8` (from `P-AC-8`) Validation, runtime capability preflight, and dispatch use the same validated project-effective strategy. A nonempty override fails if its target model is missing or unreadable.
9. [x] `PH1-AC-9` (from `P-AC-9`) The metadata editor exposes the two fields together, offers target-model entity names, preserves existing metadata, and shows actionable errors.

## Repository Findings

**Repository basis:** branch `housecleaning-december-2026-21st`, commit `f548658e028970301a3e3929f66f994ef1363c0a`, planned 2026-12-21. The worktree had uncommitted proposal and index changes plus unrelated changes; these were considered and must not be overwritten. Baselines below ran against that worktree.

| Evidence | Current behavior | Planning implication |
| --- | --- | --- |
| `src/target_model/effective_identity.py::resolve_effective_identity`, `src/target_model/spec_validator.py::TargetModelSpecValidator` | Roles and aggregate parents supply defaults; spec validation checks strategy pairs and related rules. | Resolve the shared default first, apply the paired override to a copy, then validate the effective model. |
| `backend/app/models/project.py::ProjectMetadata`, `backend/app/mappers/project_mapper.py::ProjectMapper`, `backend/app/services/project/project_operations.py::update_metadata` | Metadata fields are explicitly modeled and mapped; metadata PATCH writes a sparse boundary. | Extend every contract, including omitted versus explicitly cleared updates. Preserve inline models, directives, and unrelated metadata. |
| `backend/app/services/validation_service.py::ValidationService.validate_target_model`, `backend/app/services/project_ingester_service.py::ProjectIngesterService._create_trusted_config` | Validation and ingestion separately parse the resolved model. | Both must call one project-effective model helper; test cross-project isolation and agreement. |
| `backend/app/services/project_ingester_service.py::ProjectIngesterService._attach_local_only_approvals`, `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager.load_catalog` | Committed approvals and aliases are attached from a mapping snapshot; a saved reconciliation catalog can exist without a sidecar. | Check both stores, including saved unexported groups, without dropping or rewriting decisions. |
| `backend/app/services/project_service.py::ProjectService.save_metadata_boundary` | Metadata saving already acquires the per-project lock; reconciliation writes also use that lock. | Perform the save-time check inside the existing lock without reacquiring it. Recheck for validation and dispatch using saved snapshots. |
| `ingesters/sead_change_request/planning.py`, `ingesters/sead_change_request/ingester.py::_validate_business_keys`, `src/business_keys.py` | Existing IDs are references; tracked rows with blank IDs allocate; declared keys are checked before identity work. | Exercise actual mixed-row planning and dispatch, including nullable keys and invalid keys, rather than changing identity semantics. |
| `ingesters/sead_change_request/tracked_rows.py::tracked_model_diagnostics` | A new tracked insert also needs a target-model `public_uuid` and `submission` entity. | Use a valid model in positive allocation tests and preserve these existing diagnostics in negative tests. |
| `backend/app/services/target_model_entity_options_service.py::TargetModelEntityOptionsService.get_entity_options` | The existing endpoint returns only target-model entities not yet configured in the project. | Add an opt-in to include configured entities, preserving the existing default and `project:read` authorization. |
| `frontend/src/components/MetadataEditor.vue` | The editor is a structured form and its target-model input is a string reference. | Add paired form controls and preserve an existing inline model on unrelated edits. Do not implement a separate YAML editor. |

## Scope

**In scope:** project metadata and generated schema; project-effective target-model resolution and validation; safe reconciliation-state checks; Change Request validation, preflight, and dispatch integration; metadata editor and entity options; focused tests and user documentation.

**Out of scope:** changes to SIMS policy or deployment, live SIMS rollout checks, changing shared target models, automatic conversion or deletion of reconciliation records, new matching or ranking behavior, new row-level decisions, and unrelated editor changes. A manually supplied public ID remains a reference; do not claim that it automatically creates a SIMS source-identity binding.

## Work Breakdown

### Area 1: Persist and resolve the paired override

**Objective:** Round-trip metadata and produce an isolated, validated project-effective target model.

**Affected code:** `backend/app/models/project.py::ProjectMetadata`, `backend/app/api/v1/endpoints/projects.py::MetadataUpdateRequest` and `update_project_metadata`, `backend/app/services/project_service.py`, `backend/app/services/project/project_operations.py::update_metadata`, `backend/app/mappers/project_mapper.py::ProjectMapper`, `src/target_model/effective_identity.py`, `src/target_model/spec_validator.py`; tests named below.

**Dependencies:** None.

**Tasks:**

- [x] `T1.1` **Change:** Add the optional typed `metadata.identity_overrides` mapping and round-trip it through project metadata.
  - **Target:** `ProjectMetadata`, `MetadataUpdateRequest`, the metadata PATCH route, `ProjectService` and `ProjectOperations.update_metadata`, `ProjectMapper.to_api_config`, `to_core_dict`, and `to_core`; `frontend/src/types/config.ts`.
  - **Current → required:** The explicit metadata contracts omit this field; they must preserve entity-keyed pairs through YAML, API, and Core conversion.
  - **Implementation:** Require both supported values and reject partial, extra, or invalid fields. In PATCH, omission preserves the existing block; explicit `null` or `{}` clears it. Serialize absent/cleared metadata consistently with existing sparse metadata behavior.
  - **Constraints:** Preserve other metadata and an inline target model or literal `@load:` directive. Continue using the existing project-edit authorization and boundary save; do not mutate a resolved config.
  - **Validation:** `V-2`, `V-6`; add round-trip, omission, clear, malformed-pair, inline-model, directive, and denied-write cases in `backend/tests/api/v1/test_projects.py`, `backend/tests/mappers/test_project_mapper_file_path_integration.py`, and `backend/tests/services/test_project_service_boundary.py`.

- [x] `T1.2` **Change:** Resolve one project-effective model without mutating its source.
  - **Target:** `src/target_model/effective_identity.py` and `src/target_model/spec_validator.py`; `tests/target_model/test_project_identity_overrides.py` **NEW**.
  - **Current → required:** `resolve_effective_identity` resolves a shared entity only; consumers need the same validated model with project overrides.
  - **Implementation:** Add a pure Core helper that takes the already resolved model and overrides, copies the model, checks the original effective identity, applies the allowed pair, and runs existing target-model spec validation. Report entity-specific unknown, invalid, aggregate-child, and incompatible sequence errors. Translate helper failures at API boundaries rather than introducing a backend import into Core.
  - **Constraints:** Empty overrides preserve current behavior, including the no-model case. A nonempty block requires a readable model. Never modify the source model, other entities, or another project's effective model.
  - **Validation:** `V-1`, `V-2`; use two projects sharing one in-memory and one `@load:` model, check override removal and defaults, invalid pairs, unknown entities, missing model, aggregate/sequence conflicts, and source-copy isolation.

**Completion evidence:** Metadata round-trips with no unintended changes, and only the configured project receives the validated override.

### Area 2: Guard reconciliation state and use the effective model

**Objective:** Reject unsafe transitions and use the same strategy for validation and Change Request work.

**Affected code:** `backend/app/services/project_service.py::save_metadata_boundary`, `backend/app/services/reconciliation/mapping_manager.py::EntityMappingManager.load_catalog`, `backend/app/services/project_ingester_service.py::_create_trusted_config` and `_attach_local_only_approvals`, `backend/app/services/validation_service.py::validate_target_model`, `backend/app/validators/target_model_validator.py::TargetModelValidator.validate`, `backend/app/services/documentation_service.py::generate_target_model_docs`, `backend/app/services/target_model_entity_options_service.py::_resolve_target_model`, `backend/app/services/reconciliation/service.py::_resolve_curation_target_model`, and Change Request tests.

**Dependencies:** Area 1.

**Tasks:**

- [x] `T2.1` **Change:** Check persisted reconciliation state before allowing or using an override.
  - **Target:** `backend/app/services/identity_override_guard.py` **NEW**, `ProjectService.save_metadata_boundary`, `ValidationService.validate_target_model`, and `ProjectIngesterService._attach_local_only_approvals`; `backend/tests/services/test_identity_override_guard.py` **NEW**.
  - **Current → required:** Existing attachment checks committed approvals and committed aliases, but does not check unexported groups or uncommitted aliases for this transition.
  - **Implementation:** Before merging metadata, validate the proposed metadata against its proposed target model using `T1.2`; resolve a changed reference through `ProjectMapper` and reject a missing or unreadable model when overrides are nonempty. Inspect the mapping snapshot for committed `local_only_approvals` and every alias, and load the saved reconciliation catalog independently even if the mapping sidecar is absent. For each overridden entity, inspect each resolution set's groups: a parent with a `LOCAL_ONLY` decision or no decision blocks the override. Return an entity-specific error directing the user to resolve or remove the records. Accepted-parent groups are not rejected merely for existing; preserve and verify their committed links through the existing path.
  - **Constraints:** Save-time checks run inside the lock already held by `save_metadata_boundary`, without a nested lock. Recheck saved state during validation and before Change Request identity work so later edits do not silently bypass the guard; use the normalization mapping snapshot where applicable. Do not hold a project lock across external calls or mutate either sidecar. Report unreadable or malformed state rather than treating it as empty.
  - **Validation:** `V-2`, `V-3`; cover committed versus uncommitted approvals, committed and uncommitted aliases, New and undecided saved groups without a sidecar, accepted-parent links, missing catalog, malformed state, a later state change, unchanged files after rejection, and no nested-lock deadlock.

- [x] `T2.2` **Change:** Use the validated project-effective model consistently.
  - **Target:** `TargetModelValidator.validate`, `ValidationService.validate_target_model`, `ProjectIngesterService._create_trusted_config`, `DocumentationService.generate_target_model_docs`, `TargetModelEntityOptionsService._resolve_target_model`, `ReconciliationService._resolve_curation_target_model`; `backend/tests/services/test_documentation_service.py` **NEW**.
  - **Current → required:** These consumers parse models independently. Project-aware consumers must apply `T1.2` to the same resolved model and metadata before spec/conformance validation or use.
  - **Implementation:** Preserve each service's error format, translate invalid override or load failures explicitly, and pass the effective model to the ingester so capability preflight and row planning consume it. Generated project-context documentation must use the effective strategy where it displays identity fields.
  - **Constraints:** No override and no model retains current validation behavior; a nonempty override with a missing or unreadable model fails. Do not disable reconciliation curation or alter accepted-link verification. Do not call live SIMS while saving or validating configuration.
  - **Validation:** `V-1`–`V-4`; compare two projects sharing a model, verify conformance and ingester agree, verify project documentation reflects the effective model, and check missing/unreadable-model errors and no-model regression.

- [x] `T2.3` **Change:** Verify existing row planning and identity protections with the override.
  - **Target:** `backend/tests/ingesters/test_sead_change_request_planning.py`, `test_sead_change_request_ingester.py`, `test_sead_change_request_preflight.py`, `test_sead_change_request_identity_resolution.py`, and `backend/tests/services/test_project_ingester_service.py`.
  - **Current → required:** Existing row planning and business-key checks already implement most required behavior; prove that project-effective metadata reaches them without weakening existing checks.
  - **Implementation:** Add a mixed-row test using a valid target model with `public_uuid` and `submission`, a fake SIMS client, one supplied public ID, and one blank ID. Assert the reference stays unchanged and only the blank row requests allocation without a specification or approval. Add missing, duplicate, all-missing, and permitted nullable-component key cases, including an invalid existing-ID row; assert failures precede every identity operation. Preserve existing matched-ID, collision, tracked-row diagnostics, accepted-link binding, and repeat-delivery behavior.
  - **Constraints:** SIMS may return a previously matched identity for an allocation request; do not assume every request creates a new ID. Keep the existing capability preflight: a simulated denial of `allocate_new` stops identity operations, without creating a new configuration or rollout restriction.
  - **Validation:** `V-3`, `V-4`; also verify default reconcile-exact/fuzzy versus lookup-only/extensible approval behavior and no-override regression.

**Completion evidence:** Unsafe saved decisions stop the override without data loss; validation and dispatch agree, and mixed deliveries retain existing identity safeguards.

### Area 3: Add metadata editor controls

**Objective:** Let a user select entities and edit the supported pair without losing saved configuration.

**Affected code:** `frontend/src/components/MetadataEditor.vue`, `frontend/src/types/config.ts`, `frontend/src/api/projects.ts`, `backend/app/api/v1/endpoints/projects.py::get_project_target_model_entities`, `backend/app/services/target_model_entity_options_service.py::get_entity_options`.

**Dependencies:** Areas 1 and 2.

**Tasks:**

- [x] `T3.1` **Change:** Expose configured and unconfigured target-model entity names to the editor.
  - **Target:** `get_project_target_model_entities`, `TargetModelEntityOptionsService.get_entity_options`, `frontend/src/api/projects.ts`; corresponding service, endpoint, and API tests.
  - **Current → required:** The endpoint returns only missing project entities. Add an optional `include_configured` query flag, default `false`, and pass it through the client. With `true`, return all target-model entities using the existing response shape.
  - **Constraints:** Existing callers and default ordering/behavior remain unchanged; preserve `project:read`. If the model reference has changed in the form but is not saved, show that the model must be saved before choosing options instead of presenting the old model as the new one. Surface option-load failures and preserve unsaved overrides.
  - **Validation:** `V-2`, `V-5`; test default versus opt-in results, configured entity inclusion, authorization, changed-unsaved model, and failed option loading.

- [x] `T3.2` **Change:** Add direct paired override controls.
  - **Target:** `frontend/src/components/MetadataEditor.vue`, `frontend/src/types/config.ts`, `frontend/src/components/__tests__/MetadataEditor.test.ts`.
  - **Current → required:** The form has no identity override controls. Display both `identity_tracking` and `reconciliation` with the supported values together for each selected entity, and allow adding and removing entries.
  - **Implementation:** Load existing pairs; include them in change detection, save, and reset; render server validation errors with the entity name. Preserve overrides on unrelated edits and preserve an inline target model unless the user deliberately changes or clears it.
  - **Constraints:** Do not silently drop unknown saved values or data when options cannot load. Reject or visibly report invalid/duplicate selections rather than saving a different pair. Removal restores the default via the metadata PATCH contract.
  - **Validation:** `V-5`, `V-6`; component tests cover load, add/remove, reset, change detection, unrelated save, inline model, server rejection, loading failure, and unsaved target-model change.

**Completion evidence:** Existing projects can select a target-model entity and save or remove its paired override without losing metadata.

### Area 4: Synchronize schema and documentation

**Objective:** Publish the supported configuration and generated editor schema.

**Affected code:** `frontend/src/schemas/projectSchema.json` (generated), `docs/CONFIGURATION_GUIDE.md`, `docs/TARGET_MODEL_GUIDE.md`, `docs/USER_GUIDE.md`, `ingesters/sead_change_request/README.md`.

**Dependencies:** Areas 1–3.

**Tasks:**

- [x] `T4.1` **Change:** Regenerate schemas from the API model.
  - **Target:** `frontend/src/schemas/projectSchema.json`; `tests/scripts/test_generate_schemas.py`.
  - **Current → required:** The generated project schema has no override field. Run `PYTHONPATH=.:backend uv run --no-sync python scripts/project/generate_schemas.py`; do not edit generated JSON by hand.
  - **Constraints:** Preserve unrelated schemas and directive support; include the paired-field descriptions and validation represented by the model.
  - **Validation:** `V-7`; schema check and generator tests pass.

- [x] `T4.2` **Change:** Document the configuration and editor workflow.
  - **Target:** `docs/CONFIGURATION_GUIDE.md`, `docs/TARGET_MODEL_GUIDE.md`, `docs/USER_GUIDE.md`, `ingesters/sead_change_request/README.md`.
  - **Current → required:** Describe the example metadata pair, supported transition and removal, shared-model isolation, saved-decision blockers, business-key requirements including existing nullable-key rules, and supplied-ID versus allocation behavior. Explain that existing runtime preflight and tracked-insert requirements still apply.
  - **Constraints:** Keep reconciliation available; do not promise that supplied IDs create SIMS bindings or that an allocation request always mints an ID. Do not document live SIMS capability configuration as a project-edit prerequisite.
  - **Validation:** `V-8`; check documentation claims against the implementation and run the repository link check.

**Completion evidence:** Generated schema matches the API model and the documented workflow matches shipped behavior.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
| --- | --- | --- | --- |
| `PH1-AC-1` | `T1.1`, `T1.2`, `T3.1`, `T3.2` | `V-1`, `V-2`, `V-5`, `V-7` | Metadata persists and a shared model remains unchanged across projects. |
| `PH1-AC-2` | `T1.1`, `T1.2`, `T2.2` | `V-1`, `V-2`, `V-4` | Invalid, unknown, aggregate, and sequence cases fail; removal restores defaults. |
| `PH1-AC-3` | `T2.3` | `V-4` | Supplied IDs retain reference behavior under both strategies. |
| `PH1-AC-4` | `T2.3`, `T4.2` | `V-4`, `V-8` | Invalid keys fail before identity work; allowed nullable components pass. |
| `PH1-AC-5` | `T2.2`, `T2.3` | `V-3`, `V-4` | Mixed rows request allocation only for the blank ID without New approval. |
| `PH1-AC-6` | `T2.1`, `T2.3` | `V-2`, `V-3`, `V-4` | Unsafe state blocks without file mutation; accepted links continue to work. |
| `PH1-AC-7` | `T2.2`, `T2.3` | `V-4` | Existing reconcile and lookup modes retain their distinct behavior. |
| `PH1-AC-8` | `T1.2`, `T2.1`, `T2.2`, `T2.3` | `V-1`, `V-3`, `V-4` | Validation and dispatch agree; missing models and simulated capability denials fail explicitly. |
| `PH1-AC-9` | `T1.1`, `T3.1`, `T3.2`, `T4.1` | `V-2`, `V-5`, `V-6`, `V-7` | Paired controls, round-trip, option errors, and generated schema are verified. |

## Validation And Testing

Run the following after implementation. `NEW` test files are planned deliverables, so commands containing them were not run as written during planning. Do not run live SIMS or write to a shared database for these checks.

| ID | Check and exact command or method | Covers | Expected result | Baseline | Implementation result |
| --- | --- | --- | --- | --- |
| `V-1` | `rtk uv run --no-sync pytest -q tests/target_model/test_project_identity_overrides.py tests/target_model/test_effective_identity.py tests/test_business_keys.py backend/tests/validators/test_target_model_validator.py backend/tests/services/test_validation_service.py::TestValidateTargetModel` | `PH1-AC-1`, `PH1-AC-2`, `PH1-AC-8` | New helper and existing default, conformance, and key tests pass. | Not run as written: new test file does not exist. Existing subset passed in `B-1`. | **PASS** — effective-model, conformance, and business-key tests passed. |
| `V-2` | `rtk uv run --no-sync pytest -q backend/tests/mappers/test_project_mapper_file_path_integration.py backend/tests/services/test_project_service_boundary.py::TestSaveMetadataBoundary backend/tests/api/v1/test_projects.py backend/tests/services/test_target_model_entity_options_service.py backend/tests/api/v1/test_target_model_entity_options.py backend/tests/authorization/test_route_authentication.py backend/tests/authorization/test_cross_resource_access.py` | `PH1-AC-1`, `PH1-AC-2`, `PH1-AC-6`, `PH1-AC-9` | Round-trip, safe save, options, and access tests pass. | Not run as written; overlapping existing tests passed in `B-1` and `B-2`. | **PASS** — metadata PATCH, safe save, entity options, and authorization tests passed. |
| `V-3` | `rtk uv run --no-sync pytest -q backend/tests/services/test_identity_override_guard.py backend/tests/services/test_documentation_service.py backend/tests/services/test_project_ingester_service.py` | `PH1-AC-5`, `PH1-AC-6`, `PH1-AC-8` | Sidecar/catalog, accepted-link, project isolation, docs, validation, dry-run, and dispatch tests pass. | Not run as written: two new files do not exist. Existing ingester-service file passed in `B-2`. | **PASS** — guard, documentation, validation, dry-run, and dispatch tests passed. |
| `V-4` | `rtk uv run --no-sync pytest -q backend/tests/ingesters/test_sead_change_request_planning.py backend/tests/ingesters/test_sead_change_request_preflight.py backend/tests/ingesters/test_sead_change_request_identity_resolution.py backend/tests/ingesters/test_sead_change_request_ingester.py` | `PH1-AC-2`–`PH1-AC-8` | Mixed rows, key failures before identity calls, capability denial, modes, matched identities, collisions, and repeat behavior pass. | Not run as written; planning/preflight passed in `B-1` and selected ingester classes passed in `B-2`. | **PASS** — planning, identity, key, preflight, collision, and repeat-delivery tests passed. |
| `V-5` | `rtk pnpm --dir frontend exec vitest run src/components/__tests__/MetadataEditor.test.ts src/api/__tests__/projects.test.ts` | `PH1-AC-1`, `PH1-AC-9` | Editor and API option/round-trip tests pass. | Not run as written; editor's existing 5 tests passed in `B-3`. | **PASS** — 47 tests passed across the editor and project API files. |
| `V-6` | `rtk pnpm --dir frontend exec vue-tsc --noEmit` and `rtk pnpm --dir frontend exec eslint src/components/MetadataEditor.vue src/api/projects.ts src/types/config.ts src/components/__tests__/MetadataEditor.test.ts src/api/__tests__/projects.test.ts` | `PH1-AC-1`, `PH1-AC-9` | Type check and focused lint pass. | Type check passed; lint passed for the same list except `src/api/__tests__/projects.test.ts` in `B-4`. | **PASS** — Vue type-check and ESLint passed on the planned targets and related changed frontend files. |
| `V-7` | `PYTHONPATH=.:backend rtk uv run --no-sync python scripts/project/generate_schemas.py --check` and `rtk uv run --no-sync pytest -q tests/scripts/test_generate_schemas.py` | `PH1-AC-1`, `PH1-AC-9` | All generated schemas are in sync and generator tests pass. | Both passed separately in `B-2` and `B-5`. | **PASS** — all four generated schemas are in sync; all 7 generator tests passed. |
| `V-8` | `rtk make check-doc-links` and review the four `T4.2` documents against the implementation and tests. | `PH1-AC-4` and documentation accuracy | Links resolve and the stated rules match actual behavior. | Link check passed in `B-6`; implementation documentation review not run. | **PASS** — link check passed; configuration, target-model, user, and ingester guidance matches implementation and tests. |
| `V-9` | Run `rtk make check-layer-imports`. For each Python deliverable actually changed, run `rtk uv run --no-sync black --check` and `rtk uv run --no-sync isort --check-only`, each with that file's path as its argument. | Architecture and formatting | No Core-to-backend imports or formatting failures. | Import check passed in `B-6`; formatting not run because implementation files have not yet changed. | **PASS** — layer check passed; Black and isort passed for all 22 changed Python files. |

### Planning baseline evidence

- `B-1` **Pass:** `rtk uv run --no-sync pytest -q tests/target_model/test_effective_identity.py tests/test_business_keys.py backend/tests/ingesters/test_sead_change_request_planning.py backend/tests/ingesters/test_sead_change_request_preflight.py backend/tests/validators/test_target_model_validator.py backend/tests/mappers/test_project_mapper_file_path_integration.py backend/tests/services/test_validation_service.py::TestValidateTargetModel backend/tests/services/test_project_service_boundary.py::TestSaveMetadataBoundary`.
- `B-2` **Pass:** `rtk uv run --no-sync pytest -q backend/tests/ingesters/test_sead_change_request_ingester.py::TestDeclaredBusinessKeys backend/tests/ingesters/test_sead_change_request_ingester.py::TestLocalOnlyApprovals backend/tests/ingesters/test_sead_change_request_ingester.py::TestGroupChangeRequests backend/tests/services/test_project_ingester_service.py backend/tests/services/test_target_model_entity_options_service.py backend/tests/api/v1/test_target_model_entity_options.py backend/tests/api/v1/test_projects.py backend/tests/authorization/test_route_authentication.py tests/scripts/test_generate_schemas.py`.
- `B-3` **Pass:** `rtk pnpm --dir frontend exec vitest run src/components/__tests__/MetadataEditor.test.ts` — 5 tests.
- `B-4` **Pass:** `rtk pnpm --dir frontend exec vue-tsc --noEmit` and `rtk pnpm --dir frontend exec eslint src/components/MetadataEditor.vue src/api/projects.ts src/types/config.ts src/components/__tests__/MetadataEditor.test.ts`.
- `B-5` **Pass:** `PYTHONPATH=.:backend rtk uv run --no-sync python scripts/project/generate_schemas.py --check` — all four generated schemas are in sync.
- `B-6` **Pass:** `rtk make check-doc-links` and `rtk make check-layer-imports`.
- Additional filtered baseline **Pass:** `rtk uv run --no-sync pytest -q backend/tests/ingesters/test_sead_change_request_ingester.py::TestDeclaredBusinessKeys backend/tests/ingesters/test_sead_change_request_ingester.py::TestLocalOnlyApprovals backend/tests/ingesters/test_sead_change_request_ingester.py::TestGroupChangeRequests backend/tests/services/test_project_ingester_service.py -k 'business_key or approval or attach_local_only or group_alias or child_link or saved_project_writes_a_new_child'`. The filter applies to all listed test targets.

## Deliverables

| Deliverable | Target | Tasks | Completion evidence |
| --- | --- | --- | --- |
| Core effective-model helper and tests | `src/target_model/effective_identity.py`; `tests/target_model/test_project_identity_overrides.py` **NEW** | `T1.2` | Pure validated copy and isolation cases pass. |
| Metadata contracts and persistence | `backend/app/models/project.py`, `backend/app/api/v1/endpoints/projects.py`, `backend/app/services/project_service.py`, `backend/app/services/project/project_operations.py`, `backend/app/mappers/project_mapper.py`, `frontend/src/types/config.ts` | `T1.1` | API/YAML/directive and omitted/clear round-trips pass. |
| Transition guard | `backend/app/services/identity_override_guard.py` **NEW**; `backend/tests/services/test_identity_override_guard.py` **NEW**; `backend/app/services/project_service.py`, `backend/app/services/validation_service.py`, `backend/app/services/project_ingester_service.py` | `T2.1` | Saved unsafe decisions fail without mutation, including unexported groups. |
| Effective-model consumers | `backend/app/validators/target_model_validator.py`, `backend/app/services/validation_service.py`, `backend/app/services/project_ingester_service.py`, `backend/app/services/documentation_service.py`, `backend/app/services/target_model_entity_options_service.py`, `backend/app/services/reconciliation/service.py`; `backend/tests/services/test_documentation_service.py` **NEW** | `T2.2` | Consumers use the same effective strategy; project documentation is tested. |
| Options and editor | `backend/app/api/v1/endpoints/projects.py`, `backend/app/services/target_model_entity_options_service.py`, `frontend/src/api/projects.ts`, `frontend/src/components/MetadataEditor.vue`, `frontend/src/types/config.ts` | `T3.1`, `T3.2` | Opt-in options and paired controls work without metadata loss. |
| Existing tests | `backend/tests/api/v1/test_projects.py`, `backend/tests/api/v1/test_target_model_entity_options.py`, `backend/tests/services/test_target_model_entity_options_service.py`, `backend/tests/services/test_project_service_boundary.py`, `backend/tests/services/test_validation_service.py`, `backend/tests/services/test_project_ingester_service.py`, `backend/tests/validators/test_target_model_validator.py`, `backend/tests/mappers/test_project_mapper_file_path_integration.py`, `backend/tests/ingesters/test_sead_change_request_planning.py`, `backend/tests/ingesters/test_sead_change_request_ingester.py`, `backend/tests/ingesters/test_sead_change_request_preflight.py`, `backend/tests/ingesters/test_sead_change_request_identity_resolution.py`, `backend/tests/authorization/test_cross_resource_access.py`, `frontend/src/components/__tests__/MetadataEditor.test.ts`, `frontend/src/api/__tests__/projects.test.ts` | `T1.1`–`T3.2` | Relevant new cases and existing regressions pass in `V-1`–`V-6`. |
| Generated schema and generator check | `frontend/src/schemas/projectSchema.json`, `tests/scripts/test_generate_schemas.py` | `T4.1` | `V-7` passes with generated schema in sync. |
| User documentation | `docs/CONFIGURATION_GUIDE.md`, `docs/TARGET_MODEL_GUIDE.md`, `docs/USER_GUIDE.md`, `ingesters/sead_change_request/README.md` | `T4.2` | Configuration, editor, and dispatch rules agree with tested behavior. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| 1 — Persist and resolve | Complete | None | `T1.1`–`T1.2`; `V-1`, `V-2`, and `V-7` passed. |
| 2 — Guard and consume | Complete | Area 1 | `T2.1`–`T2.3`; `V-1`–`V-4` passed. |
| 3 — Metadata editor | Complete | Areas 1–2 | `T3.1`–`T3.2`; `V-2`, `V-5`, and `V-6` passed. |
| 4 — Schema and docs | Complete | Areas 1–3 | `T4.1`–`T4.2`; `V-7` and `V-8` passed. |

## Definition Of Done

- [x] Every `PH1-AC-*` has passing implementation and validation evidence recorded in this plan.
- [x] All tasks, deliverables, and progress rows are complete.
- [x] `V-1`–`V-9` pass, or any failure and approved follow-up are recorded.
- [x] Existing public-ID, reconciliation, nullable-key, authorization, preflight, matched-ID, and collision behavior is regression-tested.
- [x] Metadata, generated schemas, user documentation, and API behavior are synchronized.
- [x] Deviations and follow-up work are documented; unrelated worktree changes remain untouched.
- [x] No unresolved question affects implementation, correctness, or validation.

Implementation completed without design deviations or follow-up work. Pre-existing changes in `docs/proposals/README.md` and the proposal directory were preserved.

## Risks And Open Questions

- Saved catalogs and sidecars may change after an override is saved. The save-time guard and later validation/dispatch checks must both run; do not silently remove or convert reconciliation records.
- SIMS capability configuration and operational rollout are out of scope. Existing runtime capability failures remain visible and can still block a dispatch.
- No unresolved design decision blocks this plan.
