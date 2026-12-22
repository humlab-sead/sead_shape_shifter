# Trim Loaded Text — Phase 1 Task Plan

## Phase Summary

**Goal:** Add opt-in trimming before processing while preserving default-off output and provider-bound identity resolution. Keep mapping lookup exact; handle old padded mapping keys in a separate cutover.

**Readiness: Validated.** The scope was clarified on 2026-12-22: this one-phase project adds no whitespace-variant mapping fallback or mapping-file migration. The provider-bound `V-6` baseline passed before implementation and passed again after implementation against the same scope and identity.

**Sources:** [Proposal](TRIM_LOADED_TEXT.md), [Phase 1](TRIM_LOADED_TEXT_PHASE_PLAN.md#phase-1-trim-loaded-text-with-explicit-opt-in), and milestones `VM-1`–`VM-6`.

**Fixed decisions and constraints:**

- `trim_strings` defaults to false. An entity key overrides the project option; it is not a loader option.
- Apply the shared rule to directly loaded values before subset operations. Directly loaded append items use the parent setting. References to processed entities are not trimmed again.
- Keep committed mapping lookup exact. Do not add whitespace-variant matching, rewrite mapping files, or track per-cell trim history.
- New fixed-row links use the entity's effective trimmed key when trimming is enabled, so normalization can find the link. Existing mapping entries are not migrated.
- Handle existing padded mapping keys in a separate cutover, outside this one-phase project.
- Do not alter SQL semantics, trim transform-created values, or migrate identities. Stop and report evidence if repository state conflicts with this plan rather than inventing a replacement design.

### Acceptance Criteria

1. [x] `PH1-AC-1` (`P-AC-1`): With trimming and author-column deduplication enabled, `" L."` and `"L. "` become `"L."` and one row survives.
2. [x] `PH1-AC-2` (`P-AC-2`): Nonempty whitespace-only text becomes null; empty strings, existing nulls, numbers, dates, and inner spaces are unchanged. Categorical CSV values that trim to the same string become one value before deduplication.
3. [x] `PH1-AC-3` (`P-AC-3`): Omitted or false settings preserve loaded text; entity overrides and parent settings for directly loaded append items work, and processed-entity references retain their values.
4. [x] `PH1-AC-4` (`P-AC-4`): Mapping lookup stays exact. New fixed-row links use the trimmed key when trimming is enabled; existing entries are not rewritten and no whitespace-variant fallback is added.
5. [x] `PH1-AC-5` (`P-AC-5`): Custom reconciliation queries use the target entity's effective setting and report keys made duplicate by trimming.
6. [x] `PH1-AC-6` (`P-AC-6`): API saves preserve the setting, and a structured-editor unrelated edit preserves an explicit false override after switching to YAML and back, saving, and reloading.
7. [x] `PH1-AC-7` (`P-AC-7`): Enabled trimming logs changed-value counts per entity and column.
8. [x] `PH1-AC-8` (`P-AC-8`): The configuration guide explains the setting, inheritance, default, and identity risk.
9. [x] `PH1-AC-9` (`P-AC-9`): With the setting omitted, a provider-bound project retains its string business ID, resolves the same SIMS identity, and matches existing saved mappings as before.

## Repository Findings

**Repository basis:** `feat/trim-loaded-text`, commit `8a6451e3`, checked 2026-12-22; uncommitted changes were considered.

| Evidence | Current behavior | Planning implication |
| --- | --- | --- |
| `src/model.py::TableConfig`, `ShapeShiftProject.tables` | Project options reach top-level table configs. Append configs are built separately and currently do not receive `project_options`. | Resolve the effective setting from the parent, including for direct appends. |
| `src/normalizer.py::ShapeShifter.resolve_source`, `get_subset` | A loader returns a new frame; otherwise an existing `TableStore` entity is returned. Each append branch passes through `SubsetService` before concatenation. | Trim only loader results, before subsetting; carry eligibility through processed-entity references without trimming them again. |
| `src/normalizer.py::ShapeShifter._apply_mapping_sidecar_links` | Committed sidecar links are looked up by the exact encoded key after processing. | Preserve exact lookup; do not add a whitespace-variant fallback. |
| `src/reconciliation/fixed_entity_mapping_changes.py::build_row_index`, `backend/app/services/fixed_entity_mapping_change_service.py::compute_change_set` | Fixed-row saves currently encode key values as stored. | Use the effective trim setting for new link keys so they match normalized values. |
| `src/reconciliation/mapping_model.py::encode_local_key`, `decode_local_key` | Compound keys use the existing encoded format, and the decoder has established behavior for null and empty components. | Leave the encoding and decoding unchanged; this feature does not compare alternate key variants. |
| `backend/app/services/reconciliation/resolvers.py::SqlQueryReconciliationSourceResolver.resolve`, `service.py::ReconciliationQueryService.index_rows` | The SQL resolver passed a flat config to `TableConfig`, which expects a mapping keyed by entity name and raised `KeyError` before loading. The query service reports duplicate encoded keys. | Build the temporary table config with its entity key, then apply the target entity's effective setting before indexing. |
| `backend/app/models/entity.py::Entity`, `backend/app/mappers/project_mapper.py::ProjectMapper._api_entity_to_dict` | Entity fields serialize with unset fields omitted. The entity update endpoint accepts a raw configuration dict. | Preserve explicit false and absence through both model mapping and the actual update route. |
| `frontend/src/components/entities/EntityFormDialog.vue::buildFormDataFromEntity`, `buildEntityConfigFromFormData` | The form constructs a selected set of fields; `trim_strings` is not currently carried through it. | Preserve the three states: omitted, true, and false. A new visible control is not required by the proposal. |
| `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter`, `src/business_keys.py::business_id_for_row` | Declared project keys become SIMS business IDs; string contents are preserved. | Compare the actual serialized ID and resolved target identity, not just output row counts. |
| `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py::environment_fixture` | The live fixture requires explicitly configured loopback services and can write permanent rows to its disposable database. | Treat a missing setup or skipped live test as blocked, not as a pass. Never use a shared service. |

## Scope

**In scope:** Core setting inheritance, loaded-text normalization, exact mapping lookup, fixed-row mapping saves, reconciliation custom queries, API and structured-editor round trips, generated entity schema, configuration guidance, and focused regression tests.

**Out of scope:** Per-cell trim history, whitespace-variant mapping lookup, mapping-file updates or migration, cutover work, changing loader implementations individually, trimming column names or later-created values, changing SQL joins or conditions, identity migration, source-file correction, and unrelated editor or pipeline changes.

## Work Breakdown

### Area 1: Preserve The Setting

**Objective:** Resolve the effective setting and keep explicit overrides through saves.

**Affected code:** `src/model.py::TableConfig`, `backend/app/models/entity.py::Entity`, `backend/app/mappers/project_mapper.py::ProjectMapper`, `frontend/src/types/entity.ts`, `frontend/src/components/entities/EntityFormDialog.vue`, and generated `frontend/src/schemas/entitySchema.json`.

**Dependencies:** None.

- [x] `T1.1` **Change:** Resolve project and entity settings without putting the entity setting in loader `options`.
  - **Target:** `src/model.py::TableConfig`, `get_sub_table_configs`, and `backend/app/models/entity.py::Entity`.
  - **Current → required:** Neither config defines the field; omitted means false, and an explicitly present entity boolean wins over the project boolean. Direct append loading uses the parent's effective value, even though append configs are constructed separately.
  - **Implementation:** Add an optional API entity field and a Core effective-setting accessor. Pass or resolve the parent setting explicitly for append branches rather than relying on missing append `project_options`.
  - **Constraints:** Preserve sparse YAML and directive handling through `ProjectMapper`; do not treat false as missing.
  - **Validation:** `V-1`, `V-4`, `V-7`.
- [x] `T1.2` **Change:** Preserve the setting through entity editing, YAML tab conversion, and generated schema.
  - **Target:** `EntityFormDialog.vue::buildFormDataFromEntity`, `buildEntityConfigFromFormData`, its default form state, `frontend/src/types/entity.ts`, and `frontend/src/schemas/entitySchema.json`.
  - **Current → required:** The YAML-to-form conversion drops the field; carry omitted, true, and false through form-to-YAML, YAML-to-form, unrelated edit, save, and reload.
  - **Implementation:** Use an optional boolean in the typed form state and serialize only a present value. Keep the YAML tab's conversion symmetric with the structured form. Regenerate the schema from the backend model with `make generate-schemas`; do not hand-edit generated JSON.
  - **Constraints:** Do not add a new editor control or change unrelated field serialization.
  - **Validation:** `V-4`, `V-5`, `V-7`.

**Completion evidence:** Project inheritance and both boolean overrides work; API and editor saves preserve explicit false and leave absent fields absent.

### Area 2: Trim Loaded Values

**Objective:** Apply one rule to directly loaded text before transformations.

**Affected code:** `src/loaded_text.py` **NEW** and `src/normalizer.py::ShapeShifter.resolve_source`, `get_subset`.

**Dependencies:** `T1.1`.

- [x] `T2.1` **Change:** Normalize loaded text, including categorical CSV columns, and count changes.
  - **Target:** `src/loaded_text.py::trim_loaded_text` **NEW** and `ShapeShifter.resolve_source`/`get_subset`.
  - **Current → required:** Loader results currently pass through unchanged. Strip surrounding Unicode whitespace from strings, turn nonempty whitespace-only strings into null, and leave existing empty strings, nulls, non-text values, inner spaces, and column names unchanged. A categorical CSV column must support new trimmed values and categories that collapse to the same string.
  - **Implementation:** Return a normalized copy from one shared function without adding metadata to it or mutating the source frame. Convert categorical columns to a dtype that accepts trimmed values before assignment. Call the helper for direct loader results only, using the parent entity's effective setting for each append; log changed counts by entity and column.
  - **Constraints:** The off path must preserve existing output and dtypes. SQL executes before trimming; do not trim stored entity references or rerun the rule after replacement, extra-column, filter, deduplication, or link processing. Do not retain per-cell trim history.
  - **Validation:** `V-1`, `V-3`.

**Completion evidence:** Tests cover loaded-value boundaries, default-off behavior, direct append inheritance, processed-entity references, and change counts.

### Area 3: Keep Mapping Lookup Exact And Save Matching Keys

**Objective:** Keep sidecar lookup exact and save new fixed-row links under the key normalization uses.

**Affected code:** `src/normalizer.py::ShapeShifter._apply_mapping_sidecar_links`, `src/reconciliation/fixed_entity_mapping_changes.py::build_row_index`, `backend/app/services/fixed_entity_mapping_change_service.py`, `backend/app/services/project/entity_operations.py`, `backend/app/services/entity_values_service.py`, and focused tests.

**Dependencies:** `T2.1`.

- [x] `T3.1` **Change:** Test exact sidecar lookup with trimmed input.
  - **Target:** `tests/process/test_shapeshifter.py` and the existing `_apply_mapping_sidecar_links` behavior.
  - **Current → required:** Committed sidecar links use exact encoded-key lookup. Preserve that behavior when a loaded key is trimmed; do not treat a padded key as equivalent.
  - **Implementation:** Add a focused test showing that a mapping with the exact processed key resolves and a mapping differing only by surrounding whitespace is not used as a fallback. Assert that the sidecar is unchanged.
  - **Constraints:** Do not add trim-history tracking, change key encoding, rewrite mappings, or migrate existing keys in this phase.
  - **Validation:** `V-2`, `V-6`.

- [x] `T3.2` **Change:** Encode newly saved fixed-row links with the effective trimmed key.
  - **Target:** `compute_fixed_row_change_set`, `FixedEntityMappingChangeService`, and both inline and external fixed-row save callers.
  - **Current → required:** Save-time key encoding uses raw string values, while normalization uses trimmed values when enabled.
  - **Implementation:** Resolve the entity override against project options, trim only string key components before encoding, and use the same behavior for inline and `@load:` fixed-row saves. Keep lookup exact and leave existing sidecar entries unchanged.
  - **Constraints:** Do not add whitespace-variant lookup, migrate old keys, or change saved row values.
  - **Validation:** `V-9`.

**Completion evidence:** Exact lookup remains in force; a fixed-row save writes a link under the effective key, and normalization resolves it without changing existing mapping entries.

### Area 4: Apply The Rule To Reconciliation Queries

**Objective:** Make custom SQL sources use the same setting and duplicate-key behavior.

**Affected code:** `backend/app/services/reconciliation/resolvers.py::SqlQueryReconciliationSourceResolver.resolve`, `backend/app/services/reconciliation/service.py::ReconciliationQueryService.index_rows`, and `backend/tests/services/test_reconciliation_service.py`.

**Dependencies:** `T1.1`, `T2.1`.

- [x] `T4.1` **Change:** Normalize a custom query result before reconciliation indexes it.
  - **Target:** `SqlQueryReconciliationSourceResolver.resolve`.
  - **Current → required:** The resolver passes a flat SQL config to `TableConfig`, which raises `KeyError` before the loader runs. Build the temporary config with the `recon_temp` entity key, then resolve the real target entity's effective setting, normalize the loaded frame when enabled, and pass rows to the existing duplicate-key reporting path.
  - **Constraints:** Execute the SQL unchanged; use the existing data-source authorization and async loader path. Do not change other reconciliation source strategies or silently drop duplicates.
  - **Validation:** `V-3`.

**Completion evidence:** Inheritance and overrides agree with direct loading, and two distinct query keys that become equal both receive duplicate-key errors.

### Area 5: Validate Identity Compatibility And Document Use

**Objective:** Prove default-off compatibility and explain the consequences of opting in.

**Affected code:** `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py`, `tests/test_business_keys.py`, and `docs/CONFIGURATION_GUIDE.md`.

**Dependencies:** `T1.1`, `T2.1`, `T3.1`; `T5.1` also requires the local SIMS setup.

- [x] `T5.1` **Change:** Repeat the provider-bound default-off regression after implementation.
  - **Target:** `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py` and `tests/test_business_keys.py`.
  - **Current → required:** The new integration test has a passing pre-implementation baseline. Repeat it after implementation using the same provider scope and target identity.
  - **Implementation:** Preserve the test's provider-bound project, unchanged padded string key, committed mapping, disposable database and recorded target identity. Assert that the exact `business_id_for_row` string, mapping target, SIMS target ID and tracked identity remain unchanged when `trim_strings` is omitted.
  - **Constraints:** Record the pre-change baseline before implementation. Use only a disposable local database and service; do not treat a skipped test or fake SIMS response as proof of the live identity comparison.
  - **Validation:** `V-6`.
- [x] `T5.2` **Change:** Document when and how to enable trimming.
  - **Target:** `docs/CONFIGURATION_GUIDE.md`, Options Section and entity settings.
  - **Current → required:** No `trim_strings` guidance exists. Describe default false, project and entity precedence, append and reference behavior, whitespace-only handling, exact mapping lookup, and the possibility that an old padded key will not match.
  - **Constraints:** Explain that opt-in trimming can change identity inputs. Keep mapping-file updates and identity migration out of scope.
  - **Validation:** `V-8`.

**Completion evidence:** The post-implementation default-off identity comparison passes, and the guide describes configuration, exact mapping lookup, and opt-in risks.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
| --- | --- | --- | --- |
| `PH1-AC-1` | `T2.1` | `V-1` | Explicit author deduplication leaves one `"L."` row. |
| `PH1-AC-2` | `T2.1` | `V-1` | Boundary values retain their specified types and values; converging categorical CSV values deduplicate. |
| `PH1-AC-3` | `T1.1`, `T2.1` | `V-1`, `V-6` | Default, overrides, direct append, and references behave as specified. |
| `PH1-AC-4` | `T3.1`, `T3.2` | `V-2`, `V-6`, `V-9` | Exact lookup remains; newly saved trimmed keys resolve and old entries are not rewritten. |
| `PH1-AC-5` | `T4.1` | `V-3` | Query settings and duplicate-key errors match direct loading. |
| `PH1-AC-6` | `T1.1`, `T1.2` | `V-4`, `V-5` | API and structured-editor round trips retain false and absence through a YAML tab switch. |
| `PH1-AC-7` | `T2.1`, `T4.1` | `V-1`, `V-3` | Captured logs report entity, column, and changed-value counts. |
| `PH1-AC-8` | `T5.2` | `V-8` | Guide covers inheritance, default, and identity risk. |
| `PH1-AC-9` | `T2.1`, `T3.1`, `T5.1` | `V-2`, `V-6` | Default-off output, exact sidecar match, business ID, and live SIMS identity agree. |

## Validation And Testing

Run the new default-off identity test and record its baseline before implementing the feature. Run the other checks after the corresponding work. `-n 0` keeps Python tests serial; all new tests use existing fixture patterns and `tmp_path` for local files.

| ID | Check and exact target | Command or method | Expected result | Baseline |
| --- | --- | --- | --- | --- |
| `V-1` | `tests/test_loaded_text.py` **NEW**: mixed object/string values, tabs, line breaks, non-breaking spaces, whitespace-only/null/empty, numbers, dates, column names, and log counts. `tests/integration/test_trim_loaded_text.py` **NEW**: fixed, categorical CSV, mocked SQL/Excel loader results, deduplication, project/entity overrides, direct appends and references. The CSV case has two categories that trim to the same value. Existing append tests cover inheritance and alignment. | `uv run pytest -n 0 tests/test_loaded_text.py tests/integration/test_trim_loaded_text.py tests/model/test_append.py tests/integration/test_append_processing.py` | Specified values and counts match; categorical values trim and deduplicate, and the off path is unchanged. | Pass: focused regressions, including the categorical CSV case, succeeded. The earlier full check recorded one existing skipped test and the append integration test's existing `AsyncMock` warning. |
| `V-2` | `tests/process/test_shapeshifter.py`: a committed exact key resolves after trimming, a key differing only by surrounding whitespace is not used as a fallback, and the sidecar remains unchanged. | `uv run pytest -n 0 tests/process/test_shapeshifter.py` | Exact lookup remains in force; padded variants do not match and the sidecar is unchanged. | Pass. |
| `V-3` | `backend/tests/services/test_reconciliation_service.py`: mocked loader returns padded keys, using project on/off and target overrides; check log counts and `ReconciliationQueryService.index_rows` errors for both duplicate rows. | `uv run pytest -n 0 backend/tests/services/test_reconciliation_service.py` | Query receives unchanged SQL; normalized rows and duplicate errors are correct. | Pass. |
| `V-4` | `backend/tests/mappers/test_project_mapper_nested_models.py` and `backend/tests/api/v1/test_entities.py`: omitted/true/false mapper round trips and an authorized create, update, and reload with explicit false. | `uv run pytest -n 0 backend/tests/mappers/test_project_mapper_nested_models.py backend/tests/api/v1/test_entities.py` | Explicit false survives; omitted stays omitted; API returns the saved value. | Pass. |
| `V-5` | `frontend/src/components/entities/__tests__/EntityFormDialog.test.ts`: open omitted/true/false values, switch from structured form to YAML and back, edit another field, save and reopen. | `pnpm --dir frontend test:run src/components/entities/__tests__/EntityFormDialog.test.ts` | Saved payload and reloaded form preserve each state across the tab conversion. | Pass: 67 tests. Expected error-path messages appeared on stderr. |
| `V-6` | Add `test_trim_loaded_text_default_off_preserves_existing_identity` to the existing two-delivery SIMS integration file. With the fixture's local service and disposable DB, record the padded source, normalized row, sidecar target, serialized string business ID, provider scope, target ID, and tracked identity before implementation; repeat against the same scope and baseline identity after implementation. | `uv run pytest -n 0 backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py -k trim_loaded_text_default_off_preserves_existing_identity` | Test is collected and passes, not skipped; all recorded default-off values and identities match. | Pre-implementation and post-implementation passes (1 passed, not skipped each): source and normalized `site_name` are `"  trim-loaded-text-v6-baseline  "` with `trim_strings` omitted; saved mapping target and SIMS target ID are `6487`; serialized business ID is `[1,[["site_name","string","  trim-loaded-text-v6-baseline  "]]]`; provider scope is `provider://shape-shifter/trim-loaded-text/v6/trim-loaded-text-default-off`; tracked identity UUID is `79a94208-06ce-439c-947e-05d69d738647`, matching both `tbl_sites.site_uuid` and `tracked_identities.tracked_identity_uuid`. The post-implementation delivery added rows to the disposable database. |
| `V-7` | Generated schema, layer boundary, Python and frontend static checks. | `make check-schemas`; `make check-layer-imports`; `uv run ruff check src backend/app tests backend/tests`; `pnpm --dir frontend exec vue-tsc --noEmit`; `pnpm --dir frontend exec eslint src/types/entity.ts src/components/entities/EntityFormDialog.vue src/components/entities/__tests__/EntityFormDialog.test.ts` | Checks pass without changing source files. | Pass: schema, layer, Ruff, Vue type-check, and targeted ESLint checks. |
| `V-8` | Review `docs/CONFIGURATION_GUIDE.md` against the proposal. | Manual comparison with the proposal and phase acceptance criteria. | Guide describes the setting, inheritance, exact mapping lookup, and opt-in identity risk without implying migration support. | Pass: the guide now covers the setting, inheritance, default, behavior, and cutover scope. |
| `V-9` | `backend/tests/integration/test_trim_loaded_text_fixed_mapping.py`: save a fixed-row mapping link with project trimming enabled, then normalize the entity; also verify an explicit entity opt-out. | `uv run pytest -n 0 backend/tests/integration/test_trim_loaded_text_fixed_mapping.py` | New links use the effective key and normalization resolves the saved target; an entity opt-out retains the raw key, and with trimming enabled a pre-existing padded link stays unchanged. | Pass: both parameter cases passed. |

The existing live test's setup instructions are in its module docstring. Its fixture accepts loopback hosts only and its deliveries can leave database rows; do not point it at a shared Authority Service or database.

## Deliverables

| Deliverable | Target | Tasks | Completion evidence |
| --- | --- | --- | --- |
| Settings | `src/model.py`, `backend/app/models/entity.py` | `T1.1` | Inheritance and sparse model serialization pass. |
| Editor and schema | `frontend/src/types/entity.ts`, `frontend/src/components/entities/EntityFormDialog.vue`, `frontend/src/schemas/entitySchema.json` | `T1.2` | False and omission survive saves; generated schema is in sync. |
| Shared trimming | `src/loaded_text.py` **NEW**, `src/normalizer.py` | `T2.1` | Loaded values and logging meet `V-1`. |
| Exact mapping lookup | `tests/process/test_shapeshifter.py` | `T3.1` | Exact keys resolve; padded variants do not match and sidecars remain unchanged (`V-2`). |
| Fixed-row mapping save | `src/reconciliation/fixed_entity_mapping_changes.py`, `backend/app/services/fixed_entity_mapping_change_service.py`, `backend/app/services/project/entity_operations.py`, `backend/app/services/entity_values_service.py`, `backend/tests/integration/test_trim_loaded_text_fixed_mapping.py` **NEW** | `T3.2` | New links use the effective trimmed key and resolve in normalization (`V-9`). |
| Reconciliation query | `backend/app/services/reconciliation/resolvers.py` | `T4.1` | Query settings and duplicate errors meet `V-3`. |
| Core tests | `tests/test_loaded_text.py` **NEW**, `tests/integration/test_trim_loaded_text.py` **NEW**, `tests/model/test_append.py`, `tests/integration/test_append_processing.py`, `tests/process/test_shapeshifter.py`, `tests/test_business_keys.py` | `T1.1`, `T2.1`, `T3.1`, `T5.1` | `V-1`, `V-2`, and the business-ID assertion pass. |
| Backend and frontend tests | `backend/tests/services/test_reconciliation_service.py`, `backend/tests/mappers/test_project_mapper_nested_models.py`, `backend/tests/api/v1/test_entities.py`, `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py`, `backend/tests/integration/test_trim_loaded_text_fixed_mapping.py`, `frontend/src/components/entities/__tests__/EntityFormDialog.test.ts` | `T1.1`, `T1.2`, `T3.2`, `T4.1`, `T5.1` | `V-3`–`V-7` and `V-9` pass. |
| Configuration guidance | `docs/CONFIGURATION_GUIDE.md` | `T5.2` | `V-8` guide review passes. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| 1: Setting | Done | None | `V-1`, `V-4`, `V-5`, and `V-7` pass. |
| 2: Loaded values | Done | Area 1 | `V-1` passes; no row-history metadata is used. |
| 3: Exact mapping and fixed-row saves | Done | Area 2 | `V-2` and `V-9` pass; existing entries are not migrated. |
| 4: Reconciliation queries | Done | Areas 1–2 | `V-3` passes, including target-setting overrides and duplicate-key errors. |
| 5: Identity and guidance | Done | Areas 1–3 | `V-6` passes against the disposable database; `T5.2` and `V-8` are complete. |

## Definition Of Done

- [x] Unblock and record the provider-bound baseline before implementation.
- [x] Every phase criterion has passing task and validation evidence.
- [x] All work areas and deliverables are complete.
- [x] Focused tests, schema synchronization, type checks, and layer checks pass.
- [x] Default-off output, exact mapping lookup, fixed-row save-to-normalize behavior, string business ID, and live SIMS identity are regression-tested.
- [x] Configuration documentation matches the shipped behavior.
- [x] Deviations and follow-up work are documented; no unresolved question affects correctness or validation.

## Risks And Open Questions

- **Provider-bound regression:** The pre-implementation and post-implementation `V-6` checks passed against the disposable database and the same tracked identity. The test writes a delivery and leaves its rows in that disposable database; never run it against a shared service or database.
- **Existing mapping keys:** A padded key may not match a trimmed loaded value after a project opts in. This project does not inspect or migrate mapping files and does not add a runtime fallback; any mapping cutover is outside this phase.
- **Opt-in identity changes:** Trimming can change values used in identity matching. The provider-bound default-off regression checks unchanged default behavior; identity migration remains out of scope.
