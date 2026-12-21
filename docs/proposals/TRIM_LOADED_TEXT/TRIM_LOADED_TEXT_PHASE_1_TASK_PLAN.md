# Trim Loaded Text — Phase 1 Task Plan

## Phase Summary

**Goal:** Add opt-in trimming before processing while preserving default-off output, mappings, and provider-bound identity resolution.

**Readiness: Blocked.** The [phase plan](TRIM_LOADED_TEXT_PHASE_PLAN.md#phase-1-trim-loaded-text-with-explicit-opt-in) requires a verified provider-bound comparison setup before this plan can be validated. The existing live SIMS test requires a local Authority Service and disposable PostgreSQL database; the required environment variables are unset in this session. The Python test environment is also absent. Do not start implementation under this plan until the comparison setup is available and the baseline in `V-6` can be recorded.

**Sources:** [Proposal](TRIM_LOADED_TEXT.md), [Phase 1](TRIM_LOADED_TEXT_PHASE_PLAN.md#phase-1-trim-loaded-text-with-explicit-opt-in), and milestones `VM-1`–`VM-5`.

**Fixed decisions and constraints:**

- `trim_strings` defaults to false. An entity key overrides the project option; it is not a loader option.
- Apply the shared rule to directly loaded values before subset operations. Directly loaded append items use the parent setting. References to processed entities are not trimmed again.
- Retain exact matching when trimming is off or the relevant key part was unchanged or subsequently changed by a transform. Consider exact and eligible variant mappings together; conflicting target IDs are errors.
- When deduplication combines an unchanged row with a trimmed row, mapping eligibility follows the **surviving row's history**. The user confirmed this on 2026-12-20.
- Do not alter SQL semantics, trim transform-created values, migrate identities, or rewrite existing mapping files. Stop and report evidence if repository state conflicts with this plan rather than inventing a replacement design.

### Acceptance Criteria

1. [ ] `PH1-AC-1` (`P-AC-1`): With trimming and author-column deduplication enabled, `" L."` and `"L. "` become `"L."` and one row survives.
2. [ ] `PH1-AC-2` (`P-AC-2`): Nonempty whitespace-only text becomes null; empty strings, existing nulls, numbers, dates, and inner spaces are unchanged.
3. [ ] `PH1-AC-3` (`P-AC-3`): Omitted or false settings preserve loaded text; entity overrides and parent settings for directly loaded append items work, and processed-entity references retain their values.
4. [ ] `PH1-AC-4` (`P-AC-4`): Eligible stored variants match; conflicting target IDs fail and identical IDs succeed. Opt-outs, unchanged parts, and transform-created values match exactly, with null distinct from empty in compound keys.
5. [ ] `PH1-AC-5` (`P-AC-5`): Custom reconciliation queries use the target entity's effective setting and report keys made duplicate by trimming.
6. [ ] `PH1-AC-6` (`P-AC-6`): API saves preserve the setting, and a structured-editor unrelated edit preserves an explicit false override after save and reload.
7. [ ] `PH1-AC-7` (`P-AC-7`): Enabled trimming logs changed-value counts per entity and column.
8. [ ] `PH1-AC-8` (`P-AC-8`): The configuration guide explains the setting, inheritance, default, and identity risk.
9. [ ] `PH1-AC-9` (`P-AC-9`): With the setting omitted, a provider-bound project retains its string business ID, resolves the same SIMS identity, and matches existing saved mappings as before.

## Repository Findings

**Repository basis:** `feat/trim-loaded-text`, commit `a53cb273`, inspected 2026-12-20. The uncommitted approved proposal, phase plan, and index edits were considered. `graphify-out/graph.json` was absent; the graph was not rebuilt during this read-only investigation.

| Evidence | Current behavior | Planning implication |
| --- | --- | --- |
| `src/model.py::TableConfig`, `ShapeShiftProject.tables` | Project options reach top-level table configs. Append configs are built separately and currently do not receive `project_options`. | Resolve the effective setting from the parent, including for direct appends. |
| `src/normalizer.py::ShapeShifter.resolve_source`, `get_subset` | A loader returns a new frame; otherwise an existing `TableStore` entity is returned. Each append branch passes through `SubsetService` before concatenation. | Trim only loader results, before subsetting; carry eligibility through processed-entity references without trimming them again. |
| `src/extract.py::SubsetService.get_subset2`, `src/transforms/drop.py::drop_duplicate_rows` | Extra columns, deduplication, and replacements run inside subsetting; deduplication resets row indices. `src/transforms/unnest.py::unnest` uses `pd.melt`, and concatenation also resets indices. | Track changed key parts with their surviving rows through transformations; a mask keyed only by the original DataFrame index is insufficient. |
| `src/normalizer.py::ShapeShifter._apply_mapping_sidecar_links` | Committed sidecar links are looked up by the exact encoded key after processing. | Add eligible variant matching at this point without changing the saved sidecar or default-off lookup. |
| `src/reconciliation/mapping_model.py::decode_local_key` | Compound encoding distinguishes `<NULL>` from an empty component, but decoding returns an empty string for both. Existing tests assert that decoding behavior. | Use a null-preserving comparison for eligible matching without changing existing decode behavior or the stored format. |
| `backend/app/services/reconciliation/resolvers.py::SqlQueryReconciliationSourceResolver.resolve`, `service.py::ReconciliationQueryService.index_rows` | The SQL resolver loads separately; the query service reports duplicate encoded keys. | Apply the same rule after the custom query and before indexing, using the target entity's setting. |
| `backend/app/models/entity.py::Entity`, `backend/app/mappers/project_mapper.py::ProjectMapper._api_entity_to_dict` | Entity fields serialize with unset fields omitted. The entity update endpoint accepts a raw configuration dict. | Preserve explicit false and absence through both model mapping and the actual update route. |
| `frontend/src/components/entities/EntityFormDialog.vue::buildFormDataFromEntity`, `buildEntityConfigFromFormData` | The form constructs a selected set of fields; `trim_strings` is not currently carried through it. | Preserve the three states: omitted, true, and false. A new visible control is not required by the proposal. |
| `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter`, `src/business_keys.py::business_id_for_row` | Declared project keys become SIMS business IDs; string contents are preserved. | Compare the actual serialized ID and resolved target identity, not just output row counts. |
| `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py::environment_fixture` | The live fixture requires explicitly configured loopback services and can write permanent rows to its disposable database. | Treat a missing setup or skipped live test as blocked, not as a pass. Never use a shared service. |

## Scope

**In scope:** Core setting inheritance, loaded-text normalization and lineage, committed sidecar matching, reconciliation custom queries, API and structured-editor round trips, generated entity schema, configuration guidance, and focused regression tests.

**Out of scope:** Changing loader implementations individually, trimming column names or later-created values, changing SQL joins or conditions, rewriting mapping sidecars, identity migration, source-file correction, and unrelated editor or pipeline changes.

## Work Breakdown

### Area 1: Preserve The Setting

**Objective:** Resolve the effective setting and keep explicit overrides through saves.

**Affected code:** `src/model.py::TableConfig`, `backend/app/models/entity.py::Entity`, `backend/app/mappers/project_mapper.py::ProjectMapper`, `frontend/src/types/entity.ts`, `frontend/src/components/entities/EntityFormDialog.vue`, and generated `frontend/src/schemas/entitySchema.json`.

**Dependencies:** None.

- [ ] `T1.1` **Change:** Resolve project and entity settings without putting the entity setting in loader `options`.
  - **Target:** `src/model.py::TableConfig`, `get_sub_table_configs`, and `backend/app/models/entity.py::Entity`.
  - **Current → required:** Neither config defines the field; omitted means false, and an explicitly present entity boolean wins over the project boolean. Direct append loading uses the parent's effective value, even though append configs are constructed separately.
  - **Implementation:** Add an optional API entity field and a Core effective-setting accessor. Pass or resolve the parent setting explicitly for append branches rather than relying on missing append `project_options`.
  - **Constraints:** Preserve sparse YAML and directive handling through `ProjectMapper`; do not treat false as missing.
  - **Validation:** `V-1`, `V-4`, `V-7`.
- [ ] `T1.2` **Change:** Preserve the setting through entity editing and generated schema.
  - **Target:** `EntityFormDialog.vue::buildFormDataFromEntity`, `buildEntityConfigFromFormData`, its default form state, `frontend/src/types/entity.ts`, and `frontend/src/schemas/entitySchema.json`.
  - **Current → required:** Form serialization omits the field; carry omitted, true, and false unchanged through load, unrelated edit, save, and reload.
  - **Implementation:** Use an optional boolean in the typed form state and serialize only a present value. Regenerate the schema from the backend model with `make generate-schemas`; do not hand-edit generated JSON.
  - **Constraints:** Do not add a new editor control or change unrelated field serialization.
  - **Validation:** `V-4`, `V-5`, `V-7`.

**Completion evidence:** Project inheritance and both boolean overrides work; API and editor saves preserve explicit false and leave absent fields absent.

### Area 2: Trim Loaded Values And Preserve Row History

**Objective:** Apply one rule before transformations and retain enough per-cell history for safe mapping.

**Affected code:** `src/loaded_text.py` **NEW**; `src/normalizer.py::ShapeShifter.resolve_source`, `get_subset`, `_process_entity`; `src/extract.py::SubsetService.get_subset2`; and the relevant row-changing operations in `src/transforms/drop.py`, `filter.py`, `replace.py`, `extra_columns.py`, and `unnest.py`.

**Dependencies:** `T1.1`.

- [ ] `T2.1` **Change:** Normalize loaded text and count changes.
  - **Target:** `src/loaded_text.py::trim_loaded_text` **NEW** and `ShapeShifter.resolve_source`/`get_subset`.
  - **Current → required:** Loader results currently pass through unchanged. Strip surrounding Unicode whitespace from strings, turn nonempty whitespace-only strings into null, and leave existing empty strings, nulls, non-text values, inner spaces, and column names unchanged.
  - **Implementation:** Return the normalized frame and per-cell change information from one shared function without mutating the source frame. Call it for direct loader results only, using the parent entity's effective setting for each append; log changed counts by entity and column.
  - **Constraints:** The off path must preserve existing output and dtypes. SQL executes before trimming; do not trim stored entity references or rerun the rule after replacement, extra-column, filter, deduplication, or link processing.
  - **Validation:** `V-1`, `V-3`.
- [ ] `T2.2` **Change:** Keep trim eligibility aligned with the actual surviving key cells.
  - **Target:** `ShapeShifter.get_subset` and `_process_entity`, `SubsetService.get_subset2`, and the row-changing transform functions listed above.
  - **Current → required:** The pipeline has no per-cell trim history and resets or reshapes row indices. Carry internal history alongside rows through selection, append renaming and concatenation, filtering, deduplication, references, and unnesting.
  - **Implementation:** Retain history for an unchanged loaded cell; clear eligibility for a key value created or changed by a later transform. Follow the retained row when deduplicating; never transfer eligibility from a discarded row. Keep this metadata out of user-visible columns, deduplication comparisons, output, and persisted mappings.
  - **Constraints:** Do not infer eligibility merely from the final string or a reset index. Preserve the existing transformation order and default-off behavior.
  - **Validation:** `V-1`, `V-2`.

**Completion evidence:** Tests cover direct and referenced sources, append alignment, filtered and deduplicated rows, transformed keys, and no leakage of internal history.

### Area 3: Match Eligible Stored Keys

**Objective:** Apply eligible whitespace variants without changing unrelated or ambiguous matches.

**Affected code:** `src/normalizer.py::ShapeShifter._apply_mapping_sidecar_links`, `src/reconciliation/mapping_model.py`, `tests/process/test_shapeshifter.py`, and `tests/reconciliation/test_mapping_sidecar.py`.

**Dependencies:** `T2.2`.

- [ ] `T3.1` **Change:** Compare exact and eligible variant sidecar keys.
  - **Target:** `_apply_mapping_sidecar_links` and the key parsing helpers in `mapping_model.py`.
  - **Current → required:** Lookup is exact only. For each surviving row, compare exact keys and variants only for key parts actually trimmed during loading, still unchanged, and enabled for the entity. Match every other part exactly.
  - **Implementation:** Use null-preserving compound-part comparison, respecting escaped separators and backslashes. Gather all eligible committed exact and variant matches; accept the shared target ID or raise an explicit error identifying the entity and key when IDs differ.
  - **Constraints:** Preserve the existing decoder's public behavior, sidecar encoding, committed-link rules, and exact-only path when trimming is off. Do not write mapping files or silently select a conflicting link.
  - **Validation:** `V-2`, `V-6`.

**Completion evidence:** Variant, conflict, exact-only, survivor-history, escaped compound-key, null, and empty-key cases pass without sidecar changes.

### Area 4: Apply The Rule To Reconciliation Queries

**Objective:** Make custom SQL sources use the same setting and duplicate-key behavior.

**Affected code:** `backend/app/services/reconciliation/resolvers.py::SqlQueryReconciliationSourceResolver.resolve`, `backend/app/services/reconciliation/service.py::ReconciliationQueryService.index_rows`, and `backend/tests/services/test_reconciliation_service.py`.

**Dependencies:** `T1.1`, `T2.1`.

- [ ] `T4.1` **Change:** Normalize a custom query result before reconciliation indexes it.
  - **Target:** `SqlQueryReconciliationSourceResolver.resolve`.
  - **Current → required:** The resolver returns `loader.load()` results directly. Resolve the real target entity's effective setting, call the shared rule on the returned frame, and pass normalized rows to the existing duplicate-key reporting path.
  - **Constraints:** Execute the SQL unchanged; use the existing data-source authorization and async loader path. Do not change other reconciliation source strategies or silently drop duplicates.
  - **Validation:** `V-3`.

**Completion evidence:** Inheritance and overrides agree with direct loading, and two distinct query keys that become equal both receive duplicate-key errors.

### Area 5: Validate Identity Compatibility And Document Use

**Objective:** Prove default-off compatibility and explain the consequences of opting in.

**Affected code:** `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py`, `tests/test_business_keys.py`, and `docs/CONFIGURATION_GUIDE.md`.

**Dependencies:** `T1.1`, `T2.2`, `T3.1`; `T5.1` also requires the local SIMS setup.

- [ ] `T5.1` **Change:** Add and run a provider-bound default-off regression.
  - **Target:** `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py` and `tests/test_business_keys.py`.
  - **Current → required:** The existing integration fixture tests deliveries against a local service but does not compare a whitespace-bearing project before and after this feature.
  - **Implementation:** Add a test using a provider-bound project, an unchanged padded string key, a committed saved mapping, and the same disposable provider scope and existing target identity across comparisons. Assert the exact `business_id_for_row` string, mapping target, SIMS target ID and tracked identity before and after implementation. Adjust the test fixture only as needed to reuse the comparison scope.
  - **Constraints:** Record the pre-change baseline before implementation. Use only a disposable local database and service; do not treat a skipped test or fake SIMS response as proof of the live identity comparison.
  - **Validation:** `V-2`, `V-6`.
- [ ] `T5.2` **Change:** Document when and how to enable trimming.
  - **Target:** `docs/CONFIGURATION_GUIDE.md`, Options Section and entity settings.
  - **Current → required:** No `trim_strings` guidance exists. Describe default false, project and entity precedence, append and reference behavior, whitespace-only handling, and mapping conflict errors.
  - **Constraints:** Explain that existing SIMS business IDs can change and SEAD matching columns need review; do not imply identity migration is provided.
  - **Validation:** `V-8`.

**Completion evidence:** The recorded default-off identity and mapping comparison passes, and the guide describes both configuration and risks.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
| --- | --- | --- | --- |
| `PH1-AC-1` | `T2.1`, `T2.2` | `V-1` | Explicit author deduplication leaves one `"L."` row. |
| `PH1-AC-2` | `T2.1` | `V-1` | Boundary values retain their specified types and values. |
| `PH1-AC-3` | `T1.1`, `T2.1`, `T2.2` | `V-1`, `V-6` | Default, overrides, direct append, and references behave as specified. |
| `PH1-AC-4` | `T2.2`, `T3.1` | `V-2`, `V-6` | Eligible variants match safely; exact-only and null/empty cases are preserved. |
| `PH1-AC-5` | `T4.1` | `V-3` | Query settings and duplicate-key errors match direct loading. |
| `PH1-AC-6` | `T1.1`, `T1.2` | `V-4`, `V-5` | API and structured-editor round trips retain false and absence. |
| `PH1-AC-7` | `T2.1`, `T4.1` | `V-1`, `V-3` | Captured logs report entity, column, and changed-value counts. |
| `PH1-AC-8` | `T5.2` | `V-8` | Guide covers inheritance, default, and identity risk. |
| `PH1-AC-9` | `T2.2`, `T3.1`, `T5.1` | `V-2`, `V-6` | Baseline output, sidecar match, business ID, and live SIMS identity agree. |

## Validation And Testing

Run the new default-off identity test and record its baseline before implementing the feature. Run the other checks after the corresponding work. `-n 0` keeps Python tests serial; all new tests use existing fixture patterns and `tmp_path` for local files.

| ID | Check and exact target | Command or method | Expected result | Baseline |
| --- | --- | --- | --- | --- |
| `V-1` | `tests/test_loaded_text.py` **NEW**: mixed object/string values, tabs, line breaks, non-breaking spaces, whitespace-only/null/empty, numbers, dates, column names, and log counts. `tests/integration/test_trim_loaded_text.py` **NEW**: fixed, CSV, mocked SQL/Excel loader results, deduplication, project/entity overrides, direct appends and references. Existing append tests cover inheritance and alignment. | `uv run pytest -n 0 tests/test_loaded_text.py tests/integration/test_trim_loaded_text.py tests/model/test_append.py tests/integration/test_append_processing.py` | Specified values and counts match; off path is unchanged. | Not run: new tests do not exist; project Python environment is absent. |
| `V-2` | `tests/process/test_shapeshifter.py`: committed exact and variant keys, same/different IDs, off and unchanged paths, mixed eligible/ineligible parts, changed/reverted or newly created values, and both dedup survivor orders. `tests/reconciliation/test_mapping_sidecar.py`: compound whitespace-only-to-null versus empty, escaped separators, and unchanged existing decoding. | `uv run pytest -n 0 tests/process/test_shapeshifter.py tests/reconciliation/test_mapping_sidecar.py` | Eligible matches resolve; conflicts raise; all exact-only and encoding regressions pass. | Not run: `pytest` is unavailable; the focused baseline attempt failed before collection. |
| `V-3` | `backend/tests/services/test_reconciliation_service.py`: mocked loader returns padded keys, using project on/off and target overrides; check log counts and `ReconciliationQueryService.index_rows` errors for both duplicate rows. | `uv run pytest -n 0 backend/tests/services/test_reconciliation_service.py` | Query receives unchanged SQL; normalized rows and duplicate errors are correct. | Not run: project Python environment is absent. |
| `V-4` | `backend/tests/mappers/test_project_mapper_nested_models.py` and `backend/tests/api/v1/test_entities.py`: omitted/true/false mapper round trips and an authorized create, update, and reload with explicit false. | `uv run pytest -n 0 backend/tests/mappers/test_project_mapper_nested_models.py backend/tests/api/v1/test_entities.py` | Explicit false survives; omitted stays omitted; API returns the saved value. | Not run: project Python environment is absent. |
| `V-5` | `frontend/src/components/entities/__tests__/EntityFormDialog.test.ts`: open a false override, edit another field, save and reopen; also cover true and omitted. | `pnpm --dir frontend test:run src/components/entities/__tests__/EntityFormDialog.test.ts` | Saved payload and reloaded form preserve each state. | Pass: 64 existing tests. The command restored ignored frontend dependencies from the local pnpm store; expected error-path messages appeared on stderr. |
| `V-6` | Add `test_trim_loaded_text_default_off_preserves_existing_identity` to the existing two-delivery SIMS integration file. With the fixture's local service and disposable DB, record the padded source, normalized row, sidecar target, serialized string business ID, provider scope, target ID, and tracked identity before implementation; repeat against the same scope and baseline identity after implementation. | `uv run pytest -n 0 backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py -k trim_loaded_text_default_off_preserves_existing_identity` | Test is collected and passes, not skipped; all recorded default-off values and identities match. | Blocked: `SEAD_DISPOSABLE_POSTGRES_HOST`, `PORT`, `DB`, `USER` and `SIMS_DELIVERY_E2E_SERVICE_URL`, `CONTRACT_CALLER`, `CONTRACT_TOKEN`, `SCOPE_PREFIX` are unset. The test itself is not yet written. |
| `V-7` | Generated schema, layer boundary, Python and frontend static checks. | `make check-schemas`; `make check-layer-imports`; `uv run ruff check src backend/app tests backend/tests`; `pnpm --dir frontend exec vue-tsc --noEmit`; `pnpm --dir frontend exec eslint src/types/entity.ts src/components/entities/EntityFormDialog.vue src/components/entities/__tests__/EntityFormDialog.test.ts` | Checks pass without changing source files. | Not run: Python environment absent; checks cover planned changes. |
| `V-8` | Review `docs/CONFIGURATION_GUIDE.md` against the proposal; before release, inspect relevant SEAD matching columns for surrounding whitespace using an approved read-only database connection. | Manual comparison and read-only data check; record checked columns and results. | Guide contains all required behavior and risks; release check is reported or explicitly blocked. | Not run: documentation and SEAD release check are pending. |

The existing live test's setup instructions are in its module docstring. Its fixture accepts loopback hosts only and its deliveries can leave database rows; do not point it at a shared Authority Service or database.

## Deliverables

| Deliverable | Target | Tasks | Completion evidence |
| --- | --- | --- | --- |
| Settings | `src/model.py`, `backend/app/models/entity.py` | `T1.1` | Inheritance and sparse model serialization pass. |
| Editor and schema | `frontend/src/types/entity.ts`, `frontend/src/components/entities/EntityFormDialog.vue`, `frontend/src/schemas/entitySchema.json` | `T1.2` | False and omission survive saves; generated schema is in sync. |
| Shared trimming | `src/loaded_text.py` **NEW**, `src/normalizer.py`, `src/extract.py` | `T2.1`, `T2.2` | Loaded values and row history meet `V-1` and `V-2`. |
| Row-history propagation | `src/transforms/drop.py`, `filter.py`, `replace.py`, `extra_columns.py`, `unnest.py` | `T2.2` | Relevant operations retain only the surviving unchanged cells' history. |
| Mapping compatibility | `src/normalizer.py`, `src/reconciliation/mapping_model.py` | `T3.1` | Exact and eligible variant matches meet `V-2`. |
| Reconciliation query | `backend/app/services/reconciliation/resolvers.py` | `T4.1` | Query settings and duplicate errors meet `V-3`. |
| Core tests | `tests/test_loaded_text.py` **NEW**, `tests/integration/test_trim_loaded_text.py` **NEW**, `tests/model/test_append.py`, `tests/integration/test_append_processing.py`, `tests/process/test_shapeshifter.py`, `tests/reconciliation/test_mapping_sidecar.py`, `tests/test_business_keys.py` | `T1.1`, `T2.1`, `T2.2`, `T3.1`, `T5.1` | `V-1`, `V-2`, and the business-ID assertion pass. |
| Backend and frontend tests | `backend/tests/services/test_reconciliation_service.py`, `backend/tests/mappers/test_project_mapper_nested_models.py`, `backend/tests/api/v1/test_entities.py`, `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py`, `frontend/src/components/entities/__tests__/EntityFormDialog.test.ts` | `T1.1`, `T1.2`, `T4.1`, `T5.1` | `V-3`–`V-6` pass. |
| Configuration guidance | `docs/CONFIGURATION_GUIDE.md` | `T5.2` | `V-8` guide review passes. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| 1: Setting | Not started | None | |
| 2: Loaded values and history | Not started | Area 1 | |
| 3: Stored keys | Not started | Area 2 | |
| 4: Reconciliation queries | Not started | Areas 1–2 | |
| 5: Identity and guidance | Blocked | Areas 1–3; local SIMS comparison setup | Record `V-6` baseline before implementation. |

## Definition Of Done

- [ ] Unblock and record the provider-bound baseline before implementation.
- [ ] Every phase criterion has passing task and validation evidence.
- [ ] All work areas and deliverables are complete.
- [ ] Focused tests, schema synchronization, type checks, and layer checks pass.
- [ ] Default-off output, existing mappings, string business ID, and live SIMS identity are regression-tested.
- [ ] Configuration documentation matches the shipped behavior; the pre-release SEAD check is recorded.
- [ ] Deviations and follow-up work are documented; no unresolved question affects correctness or validation.

## Risks And Open Questions

- **Blocked dependency:** The required local SIMS service, disposable PostgreSQL configuration, and project Python environment are unavailable in this session. Supply the test setup described by the integration test and record `V-6` before changing implementation; no credentials belong in the plan.
- **Row history:** Deduplication resets indices, while appends and unnesting reshape frames. Incorrect alignment can make an unchanged or transform-created key eligible. The tests in `V-1` and `V-2` must exercise those transitions and the confirmed survivor rule.
- **Release data:** Existing SEAD values with surrounding whitespace may not match trimmed values. The `V-8` read-only check is a release prerequisite, not authorization to migrate identities.
