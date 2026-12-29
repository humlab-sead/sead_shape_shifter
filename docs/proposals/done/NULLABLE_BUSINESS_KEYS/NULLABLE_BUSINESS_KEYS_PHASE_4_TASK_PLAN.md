# Nullable Business Keys: Phase 4 Task Plan

Task plan for **Phase 4: `nullable_keys` Declaration, Checks And Encoding** of the [phase plan](NULLABLE_BUSINESS_KEYS_PHASE_PLAN.md#phase-4-nullable_keys-declaration-checks-and-encoding). Source proposal: [Allow Declared Business Key Columns To Hold NULL](NULLABLE_BUSINESS_KEYS.md), sections 1, 2, 4, 5 and 9, and `P-AC-1` to `P-AC-6`, `P-AC-8` to `P-AC-10`. Related: [Phase 1](NULLABLE_BUSINESS_KEYS_PHASE_1_TASK_PLAN.md), [Phase 2](NULLABLE_BUSINESS_KEYS_PHASE_2_TASK_PLAN.md) and [Phase 3](NULLABLE_BUSINESS_KEYS_PHASE_3_TASK_PLAN.md) task plans.

## Phase Summary

- **Goal:** Let a project declare business key columns that may be empty, keep the missing values as `NULL`, and give those rows a stable SIMS identity.
- **Readiness:** **Validated.** The phase plan marks Phase 4 ready once Phases 1 to 3 are complete. All three task plans are Done and merged on `dev` (pull requests #956, #957 and #958). Every target below was verified in the repository. The one design choice the phase plan left to this plan, how `business_key_errors` and the backend adapter learn the declared columns, is fixed in `T4.1` to `T4.3`.
- **Dependencies:** Phase 1 (required-value check before SIMS, used by `PH4-AC-8`), Phase 2 (reject an abandoned binding set), Phase 3 (key check after `drop_empty_rows`, used by the parent-entity pattern in `PH4-AC-8`). All Done.
- **Fixed decisions:** data stays `NULL`; the `null` type tag; `BUSINESS_ID_FORMAT_VERSION` stays `1`; `nullable_keys` is a proper subset of `keys` on normal entities only; it is not part of the SIMS contract (`EntityContractDeclaration.business_keys` stays the ordered key list).
- **Constraints:** the phase completes only when the declaration, checks, encoding and guidance are all done. Edit only `.github/instructions/`, then regenerate `.claude/rules` with `make claude-rules`. Checks that need a real SIMS run only against a local Authority Service with a disposable identity database. `is_missing_key_value` stays the one presence rule.
- **Handoff rule:** if the repository differs from a finding below in a way that changes a task, stop and report the difference. Do not invent a replacement design or broaden scope.

Acceptance criteria:

1. [x] `PH4-AC-1` (from `P-AC-1`) Structural validation reports an error when a listed column is not in `keys`, when the list covers every key column, or when the entity is a fixed entity. The field round-trips through the API model and `ProjectMapper`, and saved YAML keeps directives as written.
2. [x] `PH4-AC-2` (from `P-AC-2`) A bound project with a missing value in a declared key column passes normalization; without the declaration it fails with `MissingBusinessKeyError`.
3. [x] `PH4-AC-3` (from `P-AC-3`) Data validation reports one `MISSING_KEY_VALUE` warning per declared column with the number of missing values, and keeps the error for undeclared columns.
4. [x] `PH4-AC-4` (from `P-AC-4`) Two rows that differ only in the kind of missing value in a declared column are reported as duplicates by normalization, `NON_UNIQUE_KEYS` and `business_key_errors`.
5. [x] `PH4-AC-5` (from `P-AC-5`) A missing value in a declared column encodes as `[column, "null", ""]`. A missing value in an undeclared column, or a row with every key column missing, raises `BusinessKeyError` in the Change Request key check and in dispatch identity.
6. [x] `PH4-AC-6` (from `P-AC-6`) Business IDs of rows without missing key values are byte-identical to the current encoding.
7. [x] `PH4-AC-7` (from `P-AC-8`) Against a non-production SIMS `v2.1.0`, two dispatch runs resolve the same identity for a row with a missing declared value.
8. [x] `PH4-AC-8` (from `P-AC-9`) The end-to-end test project shaped like the Strucke case passes normalization and validation with warnings, writes no placeholder text, gives the abundance row without a material a null `abundance_element_id`, and ends with a Change Request that reports the missing `taxon_id` values before SIMS is called and is not dispatched.
9. [x] `PH4-AC-9` (from `P-AC-10`) The instruction file, its generated copy and `docs/CONFIGURATION_GUIDE.md` describe `nullable_keys`, keep the ban on hand-made placeholders, show the parent-entity pattern, and state that a missing value in a non-nullable target column blocks dispatch.

## Repository Findings

**Repository basis:** branch `dev` at `3fe31059`, planned 2026-12-17. The working tree was clean.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/business_keys.py::_part_for`, `encode_business_key`, `business_id_for_row` | `_part_for` raises `BusinessKeyError` for any value `is_missing_key_value` treats as missing. `encode_business_key(keys, row)` builds parts in key order. Type tags are module constants; `SUPPORTED_TYPE_TAGS` is not used outside the module. | Add a keyword-only `nullable_keys` argument down this chain and a `NULL_TYPE = "null"` constant. Complete rows take the existing code path unchanged (`PH4-AC-6`). |
| `src/business_keys.py::business_key_errors`, `_declaration_errors` | Checks the key declaration, then encodes every row; a repeated business ID is a duplicate. Called only from `ingesters/sead_change_request/ingester.py::SeadChangeRequestIngester._validate_business_keys`. | Pass `nullable_keys` through. Duplicates across kinds of missing value come for free, because every kind encodes to the same part (`PH4-AC-4`). |
| `src/business_keys.py::find_missing_key_values` | Returns per-column count and first row. Used by the normalizer and `BusinessKeyValuesValidator`. | Unchanged; callers split declared from undeclared columns. |
| `src/model.py::TableConfig.keys`, `safe_keys` | `safe_keys` returns the ordered key list, accepting a scalar string. No `nullable_keys` property exists. `TableConfig.type` gives `"fixed"` for fixed entities. | Add `TableConfig.nullable_keys` modeled on `safe_keys`. Return `[]` for a fixed entity, so fixed entities keep today's rules at run time even if structural validation is skipped. |
| `src/normalizer.py::ShapeShifter._check_duplicate_keys` | Runs after `drop_empty_rows` (Phase 3). Raises `MissingBusinessKeyError` for a missing value or a repeated key combination when `enforce_business_keys` and the project is bound; otherwise logs. Uses `DataFrame.duplicated`, which treats `NaN` as equal to `NaN` but `""`, whitespace and `NaN` as different. | Before the checks, write `pd.NA` into missing cells of declared key columns in `self.table_store[entity]`. Skip declared columns in the missing-value loop and add an all-key-missing check. |
| `src/validators/data_validators.py::BusinessKeyValuesValidator.validate`, `NaturalKeyUniquenessValidator.validate` | The first reports `MISSING_KEY_VALUE` per column (error when bound, warning otherwise). The second reports `NON_UNIQUE_KEYS` with `DataFrame.duplicated`. Neither knows about declared columns. | Add a keyword `nullable_keys` to both. |
| `backend/app/validators/data_validation_orchestrator.py::DataValidationOrchestrator._validate_entity` | Reads `entity_cfg.get("keys", [])` and calls the three key validators. Every fetch strategy reads a normalizer `table_store` filled by `_process_entity` (Phase 3 finding). | Pass `core_project.get_table(entity_name).nullable_keys`. The validators already see `NA` from the normalizer; they also normalize on a copy so a direct caller gets the same result. |
| `src/specifications/entity.py::ENTITY_SPECIFICATION`, `EntitySpecification.get_specifications` | Every class registered with `@ENTITY_SPECIFICATION.register(key=...)` runs for every entity. `DropDuplicatesSpecification` is a small example. | Add a registered `NullableKeysSpecification` (`PH4-AC-1`). |
| `backend/app/models/entity.py::Entity` | Pydantic entity model; `keys: list[str]`. `Project.entities` holds raw dicts (`backend/app/models/project.py`), so unknown fields already pass through. | Add `nullable_keys: list[str]` so the field is documented and appears in the generated schema. |
| `backend/app/mappers/project_mapper.py::ProjectMapper._dict_to_api_entity`, `_api_entity_to_dict` | Copy every entity field; no field list. | No mapper code change. Add round-trip tests, following `backend/tests/mappers/test_project_mapper_nested_models.py::test_foreign_key_value_sources_survive_project_mapper_round_trip`. |
| `backend/app/services/yaml_service.py::YamlService._order_entity_keys` (`ENTITY_KEY_ORDER`) | Unlisted keys go to the end alphabetically. | Add `"nullable_keys"` right after `"keys"`. |
| `scripts/project/generate_schemas.py`; `frontend/src/schemas/entitySchema.json` | `make generate-schemas` writes the entity schema from `Entity`; `make check-schemas` compares. The Monaco YAML editor loads it (`frontend/src/composables/useMonacoYamlIntelligence.ts`). | Regenerate after `T1.3`. |
| `ingesters/sead_change_request/contracts.py::TrustedProjectContext` | Carries `business_keys: dict[str, tuple[str, ...]]`; no declared-nullable field. | Add `nullable_keys: dict[str, tuple[str, ...]]` with an empty default. This is the decision the phase plan left to the task plan. |
| `backend/app/services/project_data_provider_service.py::ProjectDataProviderService.build_trusted_context` | Builds `business_keys` from `core_project.tables[...].safe_keys`. | Build `nullable_keys` the same way from `TableConfig.nullable_keys`. |
| `ingesters/sead_change_request/input_resolution.py` (trusted context parsing) | Accepts a typed `TrustedProjectContext` or a dict; the dict branch types `business_keys`. | Type `nullable_keys` in the dict branch with the same rules. |
| `backend/app/services/ingester_runtime.py::inject_ingester_runtime_dependencies`, `SeadChangeRequestSimsAdapter.__init__`, `_build_identity_value`, `_ensure_scope_contract` | The adapter receives `business_keys` from the trusted context and calls `business_id_for_row(declared_keys, row)`. The row is the full planned-table row (`ingesters/sead_change_request/orchestration.py`), so a missing value arrives as `None` or `NaN`. Contract registration sends only `business_keys`. | Add a `nullable_keys` constructor argument and pass it to `business_id_for_row`. Leave `_ensure_scope_contract` unchanged. |
| `ingesters/sead_change_request/preparation.py::prepare_change_request`; `ingester.py::_resolve_inputs` | Order: `_validate_business_keys`, provider-row check (only when the target model has `submission`), then `known_required_value_diagnostics` before SIMS (Phase 1). | With a declared column, the key check passes and the Phase 1 early check reports the missing `taxon_id` before SIMS (`PH4-AC-8`). |
| `backend/tests/ingesters/test_sead_change_request_group_sims_integration.py` | Opt-in test against a local Authority Service and disposable database: `LocalEnvironment`, `RecordingSimsAdapter`, `_target_model()` for `feature_type`, setup with `allocate_new: true` and `auto_confirm: true`, loopback hosts only. `test_repeated_group_before_and_after_deployment` shows a second run getting outcome `matched`. | Model the `PH4-AC-7` test on it. `tbl_feature_types.feature_type_description` is nullable text (`docs/sead/columns.csv`), so it can be the declared column. |
| `tests/integration/test_declarative_business_keys.py` | Runs `ShapeShifter.normalize()` over a real CSV in `tmp_path` (`type: csv`, `options.filename`). | Pattern for the end-to-end source (`T5.1`). |
| `backend/tests/ingesters/test_sead_change_request_ingester.py::TestRequiredValuesBeforeSims` | Shows the early-check message `Entity '<entity>' has <n> missing required FK value(s) for '<column>'` and `dispatch.message == "PK/FK projection incomplete"` with no SIMS call. | Expected wording for `PH4-AC-8`. |
| `.github/instructions/shapeshifter-configuration.instructions.md` (key rule bullet, "Do not replace nulls with a placeholder…"); `docs/CONFIGURATION_GUIDE.md` (`#### keys`); `ingesters/sead_change_request/README.md` (`business_keys` bullet and the encoding paragraph) | Describe the presence rule and the encoding without `nullable_keys`. | Update all three (`T6.1`–`T6.3`). |

## Scope

**In scope:**

- `TableConfig.nullable_keys`, its structural validation, the API `Entity` field, YAML key order and the generated entity schema.
- The `null` type tag and missing-value handling in `src/business_keys.py`.
- Normalizer and data validation rules for declared columns.
- Carrying the declaration to the Change Request key check and to the backend SIMS adapter through `TrustedProjectContext`.
- One end-to-end test project shaped like the Strucke case, and one opt-in test against a local SIMS.
- Guidance in the instruction source, its generated copy, `docs/CONFIGURATION_GUIDE.md` and the ingester README.

**Out of scope:**

- Fixed entities: the inline fixed-row check and the fixed-entity mapping check keep their rules.
- The SIMS contract and SIMS itself.
- Frontend form support. The YAML editor gets completion from the regenerated schema; `frontend/src/types/entity.ts` and `EntityFormDialog.vue` are not changed.
- Migrating `Strucke_zenodo_v3_MS` or any other project.
- Changing what `drop_empty_rows` treats as empty was outside this phase; follow-up fix [#955](https://github.com/humlab-sead/sead_shape_shifter/issues/955) now treats whitespace-only text as empty when the default string handling is enabled.

**Affected:** Core (`src/business_keys.py`, `src/model.py`, `src/normalizer.py`, `src/validators/data_validators.py`, `src/specifications/entity.py`), backend (entity model, YAML service, data validation orchestrator, project data provider service, ingester runtime), the Change Request ingester (contracts, input resolution, ingester), generated schema, tests and documentation.

## Work Breakdown

### Area 1: Declaration And Structural Validation

**Objective:** A project can write `nullable_keys`, structural validation reports the three errors, and the field survives load and save unchanged.

**Affected code:** `src/model.py::TableConfig`; `src/specifications/entity.py` (`NullableKeysSpecification`, **NEW** class); `backend/app/models/entity.py::Entity`; `backend/app/services/yaml_service.py::YamlService._order_entity_keys`; `frontend/src/schemas/entitySchema.json` (generated).

**Dependencies:** None.

- [x] `T1.1` **Change:** Add `TableConfig.nullable_keys`.
  - **Target:** `src/model.py::TableConfig`, new property next to `safe_keys`.
  - **Current → required:** No property → `nullable_keys: list[str]`, the declared list in order. A scalar string becomes a one-item list, non-string items are dropped, and a missing field gives `[]`. For `type == "fixed"` it returns `[]`.
  - **Implementation:** Mirror `safe_keys`. Docstring: lists the business key columns that may hold a missing value; empty for fixed entities, which keep their own key rules.
  - **Validation:** `V-2`.
- [x] `T1.2` **Change:** Add structural validation for `nullable_keys`.
  - **Target:** `src/specifications/entity.py`, **NEW** class `NullableKeysSpecification` registered with `@ENTITY_SPECIFICATION.register(key="nullable_keys")`.
  - **Current → required:** No check → when the raw entity config has `nullable_keys`:
    1. `check_fields(entity_name, ["nullable_keys"], "is_string_list/E")`; stop if it fails.
    2. Fixed entity (`table.type == "fixed"`): error `Entity '<e>': fixed entities cannot declare nullable_keys.`
    3. Columns not in `table.safe_keys`: error `Entity '<e>': nullable_keys lists column(s) <sorted list> that are not in 'keys'.`
    4. `set(safe_keys)` non-empty and a subset of the declared set: error `Entity '<e>': nullable_keys covers every column in 'keys'; at least one key column must always have a value.`
    All errors use `field="nullable_keys"`. An empty list is valid.
  - **Implementation:** Call `self.clear()` first, read the raw value with `self.get_entity_cfg(entity_name).get("nullable_keys")`, return `True` when it is absent. Follow `DropDuplicatesSpecification` for style.
  - **Validation:** `V-2`.
- [x] `T1.3` **Change:** Add the field to the API entity model and the YAML key order.
  - **Target:** `backend/app/models/entity.py::Entity`; `backend/app/services/yaml_service.py::YamlService._order_entity_keys` (`ENTITY_KEY_ORDER`).
  - **Current → required:** No field → `nullable_keys: list[str] = Field(default_factory=list, description="Business key columns that may hold a missing value. A proper subset of keys; not allowed on fixed entities.")`, placed after `keys`. In `ENTITY_KEY_ORDER`, add `"nullable_keys"` after `"keys"`.
  - **Constraints:** No mapper code change. Saved YAML stays sparse: `_api_entity_to_dict` uses `exclude_unset=True`, so an unset field is not written.
  - **Validation:** `V-3`.
- [x] `T1.4` **Change:** Regenerate the entity JSON schema.
  - **Target:** `frontend/src/schemas/entitySchema.json`.
  - **Implementation:** `make generate-schemas`, then `make check-schemas`.
  - **Validation:** `V-3`.

**Completion evidence:** `V-2` and `V-3` pass.

### Area 2: Encoding And One Missing Value

**Objective:** A missing value in a declared column encodes as `[column, "null", ""]`; other rows encode exactly as today; one helper turns every kind of missing value into `pd.NA`.

**Affected code:** `src/business_keys.py` (`NULL_TYPE` **NEW** constant, `_part_for`, `encode_business_key`, `business_id_for_row`, `business_key_errors`, `_declaration_errors`, `normalize_missing_key_values` **NEW** function).

**Dependencies:** None. Can run in parallel with Area 1.

- [x] `T2.1` **Change:** Encode declared missing values with the `null` tag.
  - **Target:** `src/business_keys.py::_part_for`, `encode_business_key`, `business_id_for_row`; new constant `NULL_TYPE = "null"`.
  - **Current → required:**
    - `_part_for(column, raw_value)` → `_part_for(column, raw_value, *, nullable: bool = False)`. When the value is missing and `nullable` is true, return `BusinessKeyPart(column, NULL_TYPE, "")`. Otherwise behavior is unchanged.
    - `encode_business_key(keys, row)` → `encode_business_key(keys, row, *, nullable_keys: Collection[str] = ())`. It passes `nullable=column in nullable_keys`. After building the parts, if every part has `NULL_TYPE`, raise `BusinessKeyError(", ".join(keys), "every business key value is missing")`.
    - `business_id_for_row(keys, row)` → `business_id_for_row(keys, row, *, nullable_keys: Collection[str] = ())`, passed through.
  - **Constraints:** `BUSINESS_ID_FORMAT_VERSION` stays `1`. Do not add `NULL_TYPE` to `SUPPORTED_TYPE_TAGS`, which lists value types. Update the module docstring to name the `null` tag and say that it is used only for declared columns.
  - **Validation:** `V-1`.
- [x] `T2.2` **Change:** Add a helper that turns every kind of missing value into `pd.NA`.
  - **Target:** `src/business_keys.py`, **NEW** function `normalize_missing_key_values(frame: pd.DataFrame, columns: Sequence[str]) -> pd.DataFrame`.
  - **Implementation:** Return `frame` itself when no listed column (present in the frame) has a missing value. Otherwise return a copy in which each cell where `is_missing_key_value` is true, in the listed columns only, is `pd.NA`. Rewrite only columns that contain a missing value, so other columns keep their dtype. Do not mutate the input. Follow-up after review of PR #959: rewrite only object, string and categorical columns, and keep each column's dtype. Numeric, boolean and datetime columns can only hold NaN or `NaT`, which already count as one value, and converting them to `object` made database output store a numeric key column as `TEXT`.
  - **Validation:** `V-1`.
- [x] `T2.3` **Change:** Make `business_key_errors` honor declared columns.
  - **Target:** `src/business_keys.py::business_key_errors`, `_declaration_errors`.
  - **Current → required:** New keyword `nullable_keys: Sequence[str] = ()`, passed to `business_id_for_row`. `_declaration_errors` gets the same keyword and adds two messages: `<label> '<e>' declares nullable business key column(s) not in its keys: <comma list>` and `<label> '<e>' declares every business key column nullable; at least one key column must have a value`.
  - **Constraints:** The existing messages and their order are unchanged.
  - **Validation:** `V-1`.

**Completion evidence:** `V-1` passes, including the byte-identical literals for complete rows.

### Area 3: Normalizer And Data Validation

**Objective:** Declared missing values pass normalization, become warnings in data validation, and count as one value in both repeated-key checks.

**Affected code:** `src/normalizer.py::ShapeShifter._check_duplicate_keys`; `src/validators/data_validators.py::BusinessKeyValuesValidator.validate`, `NaturalKeyUniquenessValidator.validate`; `backend/app/validators/data_validation_orchestrator.py::DataValidationOrchestrator._validate_entity`.

**Dependencies:** `T1.1`, `T2.2`.

- [x] `T3.1` **Change:** Apply the declaration in the normalizer key check.
  - **Target:** `src/normalizer.py::ShapeShifter._check_duplicate_keys`.
  - **Current → required:**
    1. After `available_keys` is computed, set `declared = [k for k in table_cfg.nullable_keys if k in available_keys]`. When `declared` is non-empty, store `normalize_missing_key_values(self.table_store[entity], declared)` back in `self.table_store[entity]` and use it as `data`. This runs for every project, enforced or not, so data validation and the Change Request receive `NA` (section 2 of the proposal: missing values "are set to `NA`"; the data stays `NULL`).
    2. In the missing-value loop, skip a column in `declared`; log one `logger.info` line per declared column with the count instead.
    3. Add an all-key-missing check: rows where every column of `available_keys` is missing. When any exist, use the existing enforcement rule: raise `MissingBusinessKeyError` when enforced and bound, otherwise log a warning. Message: `Entity '<e>': <n> row(s) have no value in any key column <available_keys>, first at row <label>. At least one key column must have a value.`
    4. The repeated-key check is unchanged; it now sees one missing value per declared column.
  - **Constraints:** Messages for undeclared columns and repeated keys are unchanged. Entities without `nullable_keys` take exactly the current path.
  - **Validation:** `V-4`.
- [x] `T3.2` **Change:** Report declared missing values as warnings.
  - **Target:** `src/validators/data_validators.py::BusinessKeyValuesValidator.validate`.
  - **Current → required:** New keyword `nullable_keys: Sequence[str] = ()`. For a column in `nullable_keys`, the issue has `severity="warning"` in any project, the same `code="MISSING_KEY_VALUE"`, `column` and count, message `Entity '<e>': nullable business key '<col>' has a missing value in <n> row(s), first at row <label>.`, and suggestion `These rows keep NULL in '<col>' and get a null key part in their identity. Where the target column is not nullable, the Change Request is not dispatched until the values are supplied or the rows are removed.` Other columns are unchanged.
  - **Validation:** `V-4`.
- [x] `T3.3` **Change:** Treat all missing values in declared columns as one value in `NON_UNIQUE_KEYS`.
  - **Target:** `src/validators/data_validators.py::NaturalKeyUniquenessValidator.validate`.
  - **Current → required:** New keyword `nullable_keys: Sequence[str] = ()`. Run the duplicate check on `normalize_missing_key_values(df, [c for c in nullable_keys if c in key_columns])`.
  - **Validation:** `V-4`.
- [x] `T3.4` **Change:** Pass the declaration from the orchestrator.
  - **Target:** `backend/app/validators/data_validation_orchestrator.py::DataValidationOrchestrator._validate_entity`.
  - **Implementation:** `nullable_keys = core_project.get_table(entity_name).nullable_keys`; pass it to `BusinessKeyValuesValidator.validate` and `NaturalKeyUniquenessValidator.validate`.
  - **Validation:** `V-4`, `V-6`.

**Completion evidence:** `V-4` passes and existing tests in the same files pass unchanged.

### Area 4: Change Request Key Check And Dispatch Identity

**Objective:** The Change Request key check and SIMS identity use the declaration from the authorized saved project.

**Affected code:** `ingesters/sead_change_request/contracts.py::TrustedProjectContext`; `ingesters/sead_change_request/input_resolution.py` (trusted context parsing); `ingesters/sead_change_request/ingester.py::SeadChangeRequestIngester._validate_business_keys`; `backend/app/services/project_data_provider_service.py::ProjectDataProviderService.build_trusted_context`; `backend/app/services/ingester_runtime.py::inject_ingester_runtime_dependencies`, `SeadChangeRequestSimsAdapter.__init__`, `_build_identity_value`.

**Dependencies:** `T1.1`, `T2.1`, `T2.3`.

- [x] `T4.1` **Change:** Carry the declaration in the trusted project context.
  - **Target:** `TrustedProjectContext`; `ProjectDataProviderService.build_trusted_context`; the dict branch of the trusted context parser in `input_resolution.py`.
  - **Current → required:** Add `nullable_keys: dict[str, tuple[str, ...]] = field(default_factory=dict)` after `business_keys`, and one docstring bullet (declared nullable columns per entity; not part of the SIMS contract). `build_trusted_context` fills it with `{name: tuple(table.nullable_keys) for name, table in core_project.tables.items() if table.nullable_keys}`. The dict parser reads `raw_context.get("nullable_keys") or {}` and types it with the same rules and error wording as `business_keys` (`... nullable_keys must map entity names to key lists`, `... nullable_keys['<e>'] must be a list of column names`).
  - **Constraints:** The parser does not check the subset rule; `business_key_errors` reports it (`T2.3`), so one place owns that message.
  - **Validation:** `V-5`.
- [x] `T4.2` **Change:** Use the declaration in the Change Request key check.
  - **Target:** `SeadChangeRequestIngester._validate_business_keys`.
  - **Implementation:** Pass `nullable_keys=trusted_project_context.nullable_keys.get(entity_name, ())` to `business_key_errors`.
  - **Validation:** `V-5`.
- [x] `T4.3` **Change:** Use the declaration in dispatch identity.
  - **Target:** `SeadChangeRequestSimsAdapter.__init__`, `_build_identity_value`; `inject_ingester_runtime_dependencies`.
  - **Current → required:** The constructor gets `nullable_keys: dict[str, tuple[str, ...]] | None = None`, stored as `self._nullable_keys`. `_build_identity_value` calls `business_id_for_row(declared_keys, row, nullable_keys=self._nullable_keys.get(entity_name, ()))`. `inject_ingester_runtime_dependencies` passes `trusted_project_context.nullable_keys` when a context exists. Update the class docstring.
  - **Constraints:** `_ensure_scope_contract` still sends only `business_keys`; the registered contract does not change.
  - **Validation:** `V-5`.

**Completion evidence:** `V-5` passes; the contract registration test still sees the ordered key list only.

### Area 5: End-To-End And Real SIMS Checks

**Objective:** A Strucke-shaped project runs from CSV to a stopped Change Request, and a local SIMS gives one identity across two runs for a row with a declared missing value.

**Affected code:** tests only: `backend/tests/integration/test_nullable_business_keys_end_to_end.py` (**NEW**); `backend/tests/ingesters/test_sead_change_request_nullable_key_sims_integration.py` (**NEW**).

**Dependencies:** Areas 1 to 4.

- [x] `T5.1` **Change:** Add the end-to-end test project.
  - **Target:** **NEW** `backend/tests/integration/test_nullable_business_keys_end_to_end.py`. No external services; do not mark it `integration`.
  - **Implementation:**
    1. Write `raw.csv` in `tmp_path` with header `row_no,sample_name,material,species,count` and rows `1,S1,leaf,Betula,3`, `2,S1,,Pinus,1`, `3,S1,leaf,,2`, `4,S2,leaf,,5`.
    2. Build `ShapeShiftProject(cfg=..., filename=str(tmp_path / "project.yml"))` with `metadata` holding `data_provider_code` and `provider_schema` (bound), and entities:
       - `raw`: `type: csv`, `options.filename`, `columns: [row_no, sample_name, material, species, count]`, `keys: [row_no]`.
       - `species`: `type: entity`, `source: raw`, `columns: [species]`, `keys: [species]`, `public_id: taxon_id`, `drop_duplicates: [species]`, `drop_empty_rows: [species]`.
       - `abundance_element`: `type: entity`, `source: raw`, `columns: [material]`, `keys: [material]`, `public_id: abundance_element_id`, `drop_duplicates: [material]`, `drop_empty_rows: [material]`.
       - `abundance`: `type: entity`, `source: raw`, `columns: [row_no, sample_name, material, species, count]`, `keys: [sample_name, material, species]`, `nullable_keys: [material, species]`, `public_id: abundance_id`, and FKs to `abundance_element` (`local_keys`/`remote_keys: [material]`) and `species` (`[species]`), each with `constraints: {allow_null_keys: true}`.
    3. `ShapeShifter(project).normalize()` with the default `enforce_business_keys=True`. Assert: no exception; `abundance_element` has one row (`leaf`); in `abundance`, row 2 has a null `abundance_element_id` and a null `material`; rows 3 and 4 have a null `taxon_id` and a null `species`; no string cell in any table equals `""` or `<missing>` or is whitespace-only.
    4. Run `DataValidationOrchestrator(TableStoreDataFetchStrategy(normalizer.table_store)).validate_all_entities(project, "nullable-e2e")`. Assert: exactly two `MISSING_KEY_VALUE` issues, both `warning`, for `abundance` (`material` count 1, `species` count 2); no issue has `severity == "error"`.
    5. Build `SeadChangeRequestIngester` with `tables` = the three normalized frames, a local target model (`abundance` with `public_id: abundance_id`, `target_table: tbl_abundances`, `foreign_keys: [{entity: species, required: true}, {entity: abundance_element, required: false}]`; `species` with `public_id: taxon_id`; `abundance_element` with `public_id: abundance_element_id`), a trusted context whose `business_keys` and `nullable_keys` come from the project's `TableConfig`s, and `sims_client=AsyncMock()`. Follow `TestRequiredValuesBeforeSims` for `validate_tables` and `ingest_tables`. Assert: validation is invalid and its errors contain `Entity 'abundance' has 2 missing required FK value(s) for 'taxon_id'`; dispatch has `success is False`; `sims_client.mock_calls == []`; the output folder is empty.
  - **Constraints:** If the ingester stops for a reason caused by the test target model's shape, fix the test model only. If the stop comes from product code, stop and report.
  - **Validation:** `V-6`.
- [x] `T5.2` **Change:** Add the opt-in real SIMS check.
  - **Target:** **NEW** `backend/tests/ingesters/test_sead_change_request_nullable_key_sims_integration.py`.
  - **Implementation:** Copy `LocalEnvironment`, `RecordingSimsAdapter`, `_target_model()` and the fixture from `test_sead_change_request_group_sims_integration.py`. Use variables `SIMS_NULLABLE_E2E_SERVICE_URL`, `_CONTRACT_CALLER`, `_CONTRACT_TOKEN`, `_SCOPE_PREFIX` with `SEAD_DISPOSABLE_POSTGRES_*`, and keep the loopback-only rule and the module docstring setup (`feature_type` with `allocate_new: true`, `auto_confirm: true`). Business keys `("feature_type_name", "feature_type_description")`, nullable `("feature_type_description",)`, passed to both the trusted context and the adapter. Add `feature_type_description: {type: string, nullable: true}` to the target model columns. One test, `test_null_key_part_resolves_to_the_same_identity_across_runs`: submit one row with a new label and `feature_type_description=None` twice (each submit gets a new run ID). Assert: both results succeed; the first batch outcome mints `next_id`; the second batch outcome is `matched` with the same `tracked_identity_uuid` and `target_id`; `next_feature_type_id()` is `next_id + 1` after both runs. Mark `@pytest.mark.integration` and `@pytest.mark.asyncio`.
  - **Constraints:** Never run against `authority-service.sead.se` or another shared instance; the test mints IDs.
  - **Validation:** `V-7`.

**Completion evidence:** `V-6` passes in the normal suite; `V-7` passes against a local Authority Service (a skip is not evidence).

### Area 6: Guidance

**Objective:** Project authors and agents find `nullable_keys`, the parent-entity pattern and the dispatch limit in the guidance.

**Affected code:** `.github/instructions/shapeshifter-configuration.instructions.md`; `.claude/rules/shapeshifter-configuration.md` (generated); `docs/CONFIGURATION_GUIDE.md`; `ingesters/sead_change_request/README.md`.

**Dependencies:** Areas 1 to 4 (document shipped behavior only).

- [x] `T6.1` **Change:** Update the key rule in the instruction source.
  - **Target:** `.github/instructions/shapeshifter-configuration.instructions.md`, the bullet that starts "`keys` identify business rows…".
  - **Implementation:** Keep the placeholder ban. Add: `nullable_keys` is the supported way to keep a provider's missing key values; it must be a proper subset of `keys` and is not allowed on fixed entities; a declared missing value is a warning, stays `NULL`, and gets a `null` part in the business ID; a link on a declared column needs `allow_null_keys: true`; a parent entity built from the column drops the empty row with `drop_empty_rows` instead of declaring the column; a missing value in a non-nullable target column blocks dispatch of the whole Change Request. Then run `make claude-rules`.
  - **Validation:** `V-8`.
- [x] `T6.2` **Change:** Document `nullable_keys` in the configuration guide.
  - **Target:** `docs/CONFIGURATION_GUIDE.md`: **NEW** `#### nullable_keys` section directly after `#### keys`; update the `keys` bullets "Key values must be present and unique" and "Fixing a missing key value" to point to it.
  - **Implementation:** Use the format of the neighboring entries (Type, Required, Description, Example, Validation Rules, Common Issues). Include the three structural errors, the warning, "every kind of missing value counts as one value", the `null` part, the parent-entity pattern as a YAML example (`abundance_element` with `drop_empty_rows: [element_name]`, `abundance` with `nullable_keys` and an FK with `constraints: {allow_null_keys: true}`), and the dispatch limit for non-nullable target columns.
  - **Validation:** `V-8`.
- [x] `T6.3` **Change:** Update the Change Request README.
  - **Target:** `ingesters/sead_change_request/README.md`: the `business_keys` bullet of the trusted context list, and the paragraph "Declared keys become one deterministic SIMS business key…".
  - **Implementation:** Add a `nullable_keys` bullet; state that a missing value in a declared column encodes as `[column, "null", ""]`, an undeclared missing value or a row with every key missing still blocks the run, and the SIMS contract stays the ordered key list.
  - **Validation:** `V-8`.

**Completion evidence:** `V-8` passes and the manual check finds the four `PH4-AC-9` points in each of the three documents.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH4-AC-1` | `T1.1`–`T1.4` | `V-2`, `V-3` | Three structural errors; `nullable_keys` and a directive survive `to_api_config` and `to_core_dict` unchanged and resolve in `to_core`; schema in sync |
| `PH4-AC-2` | `T1.1`, `T2.2`, `T3.1` | `V-4`, `V-6` | Bound, enforced normalization passes with a declared blank; the same data without the declaration raises `MissingBusinessKeyError` |
| `PH4-AC-3` | `T3.2`, `T3.4` | `V-4`, `V-6` | One warning per declared column with its count; undeclared column still an error in a bound project |
| `PH4-AC-4` | `T2.1`, `T2.2`, `T2.3`, `T3.1`, `T3.3`, `T4.2` | `V-1`, `V-4`, `V-5` | `""`/`NaN`/whitespace pairs reported as repeated by the normalizer, `NON_UNIQUE_KEYS` and `business_key_errors` |
| `PH4-AC-5` | `T2.1`, `T2.3`, `T4.1`–`T4.3` | `V-1`, `V-5` | `[column, "null", ""]` for every kind of missing value; `BusinessKeyError` for undeclared and all-missing, in the key check and in `_build_identity_value` |
| `PH4-AC-6` | `T2.1` | `V-1` | Hard-coded business ID literals for complete rows match with and without `nullable_keys` |
| `PH4-AC-7` | `T4.3`, `T5.2` | `V-7` | Second run `matched`, same tracked identity and target ID, no extra ID used |
| `PH4-AC-8` | `T3.1`, `T3.4`, `T4.1`, `T4.2`, `T5.1` | `V-6` | Warnings only; null `abundance_element_id`; no placeholder text; `taxon_id` diagnostic with no SIMS call and nothing written |
| `PH4-AC-9` | `T6.1`–`T6.3` | `V-8` | Generated copy in sync; four points present in each document |

## Validation And Testing

Phase plan milestones map as follows: `VM-9` → `V-1`; `VM-10` → `V-2`, `V-4`; `VM-11` → `V-3`, `V-5`; `VM-12` → `V-6`; `VM-13` → `V-7`; `VM-14` → `V-8`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Encoding. `tests/test_business_keys.py`, **NEW** classes. `TestNullableKeyEncoding`: (a) parametrize `None`, `float("nan")`, `pd.NA`, `""`, `"   "` in declared column `b` of keys `["a", "b"]`: every case gives `[1,[["a","string","A"],["b","null",""]]]`; (b) the same values in an undeclared column raise `BusinessKeyError`; (c) keys `["a","b"]`, both declared, both missing: raises with `every business key value is missing`; (d) complete rows of string, number, boolean, date and UTC datetime give hard-coded literals equal to today's output, with and without `nullable_keys`. `TestNormalizeMissingKeyValues`: blanks become `NA` in listed columns only; input frame unchanged; no copy when nothing is missing. `TestBusinessKeyErrors` additions: rows `("A","")` and `("A", NaN)` with `b` declared give the "share one business key value" message; declaration errors for a non-key column and for all columns | `uv run pytest tests/test_business_keys.py` | `PH4-AC-4`, `PH4-AC-5`, `PH4-AC-6` | All pass | Existing file passes (part of 279 below) |
| `V-2` | Structural rules. `tests/specifications/test_entity.py`, **NEW** class `TestNullableKeysSpecification` with a plain `project_cfg` dict: valid subset (no errors); non-key column; every key column; fixed entity; non-list value; absent field. Plus `TableConfig.nullable_keys` tests: declared order, scalar string, fixed entity gives `[]` | `uv run pytest tests/specifications/test_entity.py -k "NullableKeys or nullable_keys"` | `PH4-AC-1` | All pass; each error has `field == "nullable_keys"` and the message from `T1.2` | Existing file passes (part of 279 below) |
| `V-3` | API model, mapper, YAML, schema. `backend/tests/mappers/test_project_mapper_nested_models.py`, **NEW** tests: (a) `nullable_keys: ["b"]` round-trips through `to_api_config`, `to_core_dict` and `to_core` (`get_table(...).nullable_keys == ["b"]`); (b) `nullable_keys: "@value: entities.template.nullable_keys"` stays the literal string after `to_api_config` and `to_core_dict` and resolves to the template's list after `to_core`; (c) `_api_entity_to_dict(Entity(name="x"))` has no `nullable_keys`. `backend/tests/services/test_yaml_service.py`, **NEW** test: `nullable_keys` is written right after `keys` | `uv run pytest backend/tests/mappers/test_project_mapper_nested_models.py backend/tests/services/test_yaml_service.py` and `make check-schemas` | `PH4-AC-1` | All pass; schemas in sync | Files pass (part of 771 below); `make check-schemas` passes |
| `V-4` | Normalizer and data validation. `tests/process/test_business_key_values.py`, **NEW** class `TestNullableKeys` using `_normalizer(..., entity_config={"nullable_keys": [...]})`: (a) bound, enforced, blank in declared column passes and the output cell is `NA`; (b) same data without the declaration raises `MissingBusinessKeyError` (control); (c) `("A","")` and `("A",NaN)` in declared column raise the "more than one row has the same value" error; (d) `("A","  ")` and `("A",None)` the same; (e) a row missing every key column raises the all-key-missing error; (f) unbound project logs and does not raise. `tests/validators/test_data_validators.py`, **NEW** tests: `BusinessKeyValuesValidator` with `nullable_keys=["b"]` and `bound=True` gives one warning for `b` with the right count and an error for undeclared `a`; `NaturalKeyUniquenessValidator` reports `NON_UNIQUE_KEYS` for `""` vs `NaN` in a declared column and not when the column is undeclared | `uv run pytest tests/process/test_business_key_values.py tests/validators/test_data_validators.py` | `PH4-AC-2`, `PH4-AC-3`, `PH4-AC-4` | All pass; existing tests unchanged | Existing files pass (part of 279 below) |
| `V-5` | Change Request and adapter. `backend/tests/ingesters/test_sead_change_request_ingester.py::TestDeclaredBusinessKeys`, **NEW** cases (extend `minimal_trusted_project_context` with `nullable_keys`): declared blank passes the key check and reaches SIMS; undeclared blank fails before SIMS; `""` vs `NaN` in a declared column gives the duplicate message. `backend/tests/ingesters/test_sead_change_request_runtime.py::TestTrustedScopeAndBusinessKeys`, **NEW** cases: adapter with `nullable_keys` sends `identity_value` containing `["site_code","null",""]`; undeclared missing raises `ValueError` with `Cannot serialize declared business key` before any SIMS request; registered contract still lists only `business_keys`. `backend/tests/ingesters/test_sead_change_request_input_resolution.py`, **NEW** tests: dict context types `nullable_keys`; a non-list value raises `SubmissionContextError`. `backend/tests/services/test_project_data_provider_service.py`, **NEW** test: `build_trusted_context` fills `nullable_keys` only for entities that declare it | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py backend/tests/ingesters/test_sead_change_request_runtime.py backend/tests/ingesters/test_sead_change_request_input_resolution.py backend/tests/services/test_project_data_provider_service.py` | `PH4-AC-4`, `PH4-AC-5` | All pass | Files pass (part of 771 below) |
| `V-6` | End to end (`T5.1`) | `uv run pytest backend/tests/integration/test_nullable_business_keys_end_to_end.py` | `PH4-AC-2`, `PH4-AC-3`, `PH4-AC-8` | Passes | Not run: file not written |
| `V-7` | Real SIMS (`T5.2`). Manual setup from the new file's docstring: local Authority Service at `v2.1.0` or later, disposable identity database, `feature_type` with `allocate_new: true` and `auto_confirm: true`; then set `SEAD_DISPOSABLE_POSTGRES_*` and `SIMS_NULLABLE_E2E_*` | `uv run pytest backend/tests/ingesters/test_sead_change_request_nullable_key_sims_integration.py -o addopts="" -rs` | `PH4-AC-7` | Passes. It skips when the variables are unset, and a skip is not evidence | Not run: file not written; no local Authority Service configured during planning |
| `V-8` | Guidance. Generated copy in sync, links valid; manual read of the three documents for the four `PH4-AC-9` points (`nullable_keys` described, placeholder ban kept, parent-entity pattern, dispatch limit) | `make check-claude-rules` and `make check-doc-links` | `PH4-AC-9` | Both pass; manual check finds all four points in each document | `make check-claude-rules` passes (37 files up to date) |
| `V-9` | Regression: full Core and backend suite | `uv run pytest tests backend/tests -o addopts="-n auto -q"` | Existing behavior | No failures; any changed expectation in an existing test has a reason from the proposal | 6378 passed, 41 skipped |
| `V-10` | Lint, formatting, layer imports | `make lint` | All tasks | No new findings | Not run: `make lint` runs `tidy`, which rewrites files |

Focused baselines run during planning: `uv run pytest tests/test_business_keys.py tests/process/test_business_key_values.py tests/validators/test_data_validators.py tests/specifications/test_entity.py tests/integration/test_declarative_business_keys.py -o addopts="-n auto -q"` → 279 passed. `uv run pytest backend/tests/ingesters backend/tests/services/test_project_data_provider_service.py backend/tests/mappers backend/tests/services/test_yaml_service.py backend/tests/validators -o addopts="-n auto -q"` → 771 passed, 22 skipped. `make check-schemas` → all schemas in sync.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Declaration property | `src/model.py::TableConfig.nullable_keys` | `T1.1` | `V-2` |
| Structural rule | `src/specifications/entity.py::NullableKeysSpecification` (**NEW**) | `T1.2` | `V-2` |
| API model and YAML order | `backend/app/models/entity.py::Entity`; `backend/app/services/yaml_service.py::YamlService._order_entity_keys` | `T1.3` | `V-3` |
| Generated schema | `frontend/src/schemas/entitySchema.json` | `T1.4` | `make check-schemas` |
| Encoding and helper | `src/business_keys.py` (`NULL_TYPE`, `_part_for`, `encode_business_key`, `business_id_for_row`, `business_key_errors`, `_declaration_errors`, `normalize_missing_key_values` **NEW**) | `T2.1`–`T2.3` | `V-1` |
| Normalizer | `src/normalizer.py::ShapeShifter._check_duplicate_keys` | `T3.1` | `V-4` |
| Data validators and orchestrator | `src/validators/data_validators.py::BusinessKeyValuesValidator`, `NaturalKeyUniquenessValidator`; `backend/app/validators/data_validation_orchestrator.py::DataValidationOrchestrator._validate_entity` | `T3.2`–`T3.4` | `V-4`, `V-6` |
| Trusted context | `ingesters/sead_change_request/contracts.py::TrustedProjectContext`; `ingesters/sead_change_request/input_resolution.py`; `backend/app/services/project_data_provider_service.py::ProjectDataProviderService.build_trusted_context` | `T4.1` | `V-5` |
| Key check and identity | `ingesters/sead_change_request/ingester.py::SeadChangeRequestIngester._validate_business_keys`; `backend/app/services/ingester_runtime.py` (`inject_ingester_runtime_dependencies`, `SeadChangeRequestSimsAdapter`) | `T4.2`, `T4.3` | `V-5` |
| Tests | `tests/test_business_keys.py`; `tests/specifications/test_entity.py`; `tests/process/test_business_key_values.py`; `tests/validators/test_data_validators.py`; `backend/tests/mappers/test_project_mapper_nested_models.py`; `backend/tests/services/test_yaml_service.py`; `backend/tests/ingesters/test_sead_change_request_ingester.py`; `backend/tests/ingesters/test_sead_change_request_runtime.py`; `backend/tests/ingesters/test_sead_change_request_input_resolution.py`; `backend/tests/services/test_project_data_provider_service.py` | `T1.1`–`T4.3` | `V-1`–`V-5` |
| End-to-end test | `backend/tests/integration/test_nullable_business_keys_end_to_end.py` (**NEW**) | `T5.1` | `V-6` |
| Real SIMS test | `backend/tests/ingesters/test_sead_change_request_nullable_key_sims_integration.py` (**NEW**) | `T5.2` | `V-7` |
| Guidance | `.github/instructions/shapeshifter-configuration.instructions.md`; `.claude/rules/shapeshifter-configuration.md` (generated); `docs/CONFIGURATION_GUIDE.md`; `ingesters/sead_change_request/README.md` | `T6.1`–`T6.3` | `V-8` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Declaration and structural validation | Done | None | `V-2`, `V-3` pass; schema in sync |
| Area 2: Encoding and one missing value | Done | None | `V-1` passes |
| Area 3: Normalizer and data validation | Done | `T1.1`, `T2.2` | `V-4` passes |
| Area 4: Change Request key check and dispatch identity | Done | `T1.1`, `T2.1`, `T2.3` | `V-5` passes |
| Area 5: End-to-end and real SIMS checks | Done | Areas 1–4 | `V-6` passes. `V-7` passed against a local Authority Service on 2026-12-17 (see the Execution Record) |
| Area 6: Guidance | Done | Areas 1–4 | `V-8` passes |

## Definition Of Done

- [x] Every `PH4-AC-*` criterion has implementation and validation evidence as mapped above, including a passing (not skipped) `V-7`.
- [x] All six areas and every deliverable are complete.
- [x] `V-1` to `V-9` pass, and `V-10` reports no new findings.
- [x] Preserved behavior is regression-tested: business IDs of complete rows (`V-1` literals), undeclared columns and fixed entities (`V-2`, `V-4`), the SIMS contract (`V-5`), and the full suite (`V-9`).
- [x] The generated schema and `.claude/rules` copy match their sources.
- [x] This plan's checkboxes, Progress Tracker and an Execution Record with command results are updated. The phase plan has no status field for Phase 4, so it is unchanged.
- [x] Deviations and follow-up work are recorded in this plan.
- [x] No unresolved question affects implementation, correctness or validation.

## Execution Record

Implemented on 2026-12-17 from `dev` at `3fe31059`, on branch `feat/nullable-business-keys-phase-4`. Committed as `59100e33` and opened as pull request #959. The two follow-ups after review of PR #959 (`T2.2` and the deviation list below) are later changes on the same branch.

| Check | Command | Result |
|---|---|---|
| `V-1` | `uv run pytest tests/test_business_keys.py -o addopts="-n auto -q"` | 91 passed |
| `V-2` | `uv run pytest tests/specifications/test_entity.py -k "NullableKeys or nullable_keys" -o addopts="-n auto -q"` | 17 passed |
| `V-3` | `uv run pytest backend/tests/mappers/test_project_mapper_nested_models.py backend/tests/services/test_yaml_service.py -o addopts="-n auto -q"`; `make check-schemas` | 40 passed; all schemas in sync (`make generate-schemas` changed only `frontend/src/schemas/entitySchema.json`) |
| `V-4` | `uv run pytest tests/process/test_business_key_values.py tests/validators/test_data_validators.py -o addopts="-n auto -q"` | 92 passed |
| `V-5` | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py backend/tests/ingesters/test_sead_change_request_runtime.py backend/tests/ingesters/test_sead_change_request_input_resolution.py backend/tests/services/test_project_data_provider_service.py -o addopts="-n auto -q"` | 286 passed, 2 skipped (the 2 skips were already in these files) |
| `V-6` | `uv run pytest backend/tests/integration/test_nullable_business_keys_end_to_end.py -o addopts="-q" -n 0` | 1 passed. A copy of the test with `nullable_keys` removed fails with `MissingBusinessKeyError` for `material`, so the test does exercise the declaration (the copy was deleted) |
| `V-7` | `source <env file>` with `SEAD_DISPOSABLE_POSTGRES_*` and `SIMS_NULLABLE_E2E_*` set, then `uv run pytest backend/tests/ingesters/test_sead_change_request_nullable_key_sims_integration.py -o addopts="" -rs -n 0` | 1 passed (not skipped), 2026-12-17. A first run without the variables skipped; that skip was not counted. Authority Service checkout `78f97d2` on loopback port 8032 (its code and identity schema match tag `v2.1.0`; only docs and the version string differ), disposable PostgreSQL 18 (PostGIS) podman container `sead-sims-nullable-e2e` on loopback port 55434. A scratch policy set `feature_type` to `allocate_new: true` and `auto_confirm: true`; `/identity/capabilities` reported version `1.1`, `shared_identity_requests: true` and those two flags. The service log shows two `POST /identity/resolve`, each after a `POST /identity/scope-contracts`, all 200. The `feature_type` allocator went from 619 to 620, so only one ID was used. `sead_identity` holds one tracked `feature_type` identity and one source identity, whose stored business key is `[1,[["feature_type_name","string","<label>"],["feature_type_description","null",""]]]` |
| `V-8` | `make claude-rules`; `make check-claude-rules`; `make check-doc-links` | 37 rule files up to date; links valid. Manual read: the instruction source, its generated copy and `docs/CONFIGURATION_GUIDE.md` each describe `nullable_keys`, keep the placeholder ban, show the parent-entity pattern and state the dispatch limit. The generated bullet is identical to its source |
| `V-9` | `uv run pytest tests backend/tests -o addopts="-n auto -q"` | 6466 passed, 42 skipped (baseline 6378 passed, 41 skipped; the extra skip is `V-7`) |
| `V-10` | `make lint`; `make check-layer-imports` | Black and isort reformatted 4 files that this change touches. Pylint scores 10.00/10 but exits with 16 because of 5 `C1803` findings in lines that were committed before this change (`tests/validators/test_data_validators.py` lines 244, 269, 272 and 273; `tests/process/test_business_key_values.py` line 275). The findings in this change's own lines were fixed. Layer check: no `src/` file imports `backend` |

**Acceptance criteria with implementation and validation evidence:** `PH4-AC-1` to `PH4-AC-6`, `PH4-AC-8` and `PH4-AC-9`.
**Also supported by evidence:** `PH4-AC-7` (`V-7`). All nine `PH4-AC-*` criteria now have implementation and validation evidence.

**Deviations and decisions inside the plan's scope:**

- `T3.1` step 3: the all-key-missing check runs only for an entity that declares `nullable_keys`. Without a declaration, a missing value in any key column already fails (or warns, when not enforced), and the plan requires entities without `nullable_keys` to take exactly the current path.
- `T1.2`: when the value is an unresolved `@value:` directive string, the specification skips the subset checks, because the list is not known until `ProjectMapper.to_core()` resolves it. The `is_string_list` check already accepts that form.
- `T3.4`: the orchestrator reads the declaration through a small helper, `DataValidationOrchestrator._nullable_keys`. Like `_saved_foreign_keys`, it returns an empty list when the project is not a `ShapeShiftProject` or does not have the entity, instead of calling `get_table` directly.
- `T5.2`: the target model sets `feature_type` to `role: fact` (tracked identity) and drops the group test's `reconcile-exact` and local-only approvals, because this test needs no approvals. The model ran without change against the local SIMS, so no model fix was needed. (A check through the in-repo fake client, run before `V-7`, was inconclusive because the fake returns no target ID for `feature_type`.)
- `T6.3`: besides the two planned edits, the README paragraph also states the dispatch limit for required target columns.
- Follow-up after review of PR #959 (outside the planned tasks): the `distinct_key_count` output expectation (`src/output_expectations.py`) skipped every row with a null key part, so it undercounted entities with `nullable_keys`. It now requires a value only in undeclared key columns and counts every kind of missing value in a declared column as one value. Tests: `tests/test_output_expectations.py`; documented under `nullable_keys` and output expectations in `docs/CONFIGURATION_GUIDE.md`.

**Remaining work:** none for this phase. The local service used for `V-7` is disposable; remove it with `podman rm -f sead-sims-nullable-e2e` and by stopping the service process when it is no longer needed.

## Risks And Open Questions

- **Output values change in declared columns.** `T3.1` writes `NA` over `""` and whitespace-only text in declared key columns of the normalized output. This follows the proposal ("set to `NA`", "the data stays `NULL`") and keeps the Change Request from writing blank text into SEAD. Previews show these cells as null. Undeclared columns are not touched.
- **Dtype changes.** Writing `pd.NA` into a numeric or boolean column through `object` changed its dtype, and `to_sql` then created the column as `TEXT`. Resolved: `T2.2` rewrites only object, string and categorical columns and keeps every column's dtype. `tests/test_business_keys.py::TestNormalizeMissingKeyValues` and `tests/process/test_business_key_values.py::TestNullableKeys` check float, nullable integer, nullable boolean, datetime, string and categorical columns.
- **End-to-end target model.** `T5.1` uses a small test target model. The ingester may report problems that come from the model's shape rather than from this phase; fix the test model, not product code, and record what changed.
- **Real SIMS check.** `V-7` needs a local Authority Service at `v2.1.0` or later with a disposable database. It mints IDs. A skipped run does not count as evidence.
- No open questions.
