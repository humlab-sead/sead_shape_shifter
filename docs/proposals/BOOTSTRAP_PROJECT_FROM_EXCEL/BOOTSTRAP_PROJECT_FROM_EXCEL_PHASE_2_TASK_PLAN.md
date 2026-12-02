# Bootstrap A Project From A Curated Excel Workbook: Phase 2 Task Plan

## Phase Summary

**Phase:** 2, Project Output And Command.

**Goal:** Create a project that loads and normalizes with unchanged identities, through a command that writes nothing when the run is blocked.

**Readiness:** Validated. On 2026-11-26 the user made these decisions: trim headers; load a sheet only if its name, after any options mapping, is a target model entity name or table name; ignore columns with invalid names; leave values in text and mixed-type columns unchanged; accept the loss of the time of day in other date columns; and, because the command bootstraps a project and does not certify its data, block only when it cannot create a loadable project or would silently lose data or invent IDs, and log other findings as warnings. The proposal and phase plan were updated to match. On 2026-12-02, during implementation, the user also decided that ID values beyond ±2^53 block. Other cases where the proposal is silent are settled under [Decisions](#decisions).

**Sources:** [proposal](BOOTSTRAP_PROJECT_FROM_EXCEL.md) (`P-AC-1`, `P-AC-2`, `P-AC-4` to `P-AC-12`), [phase plan](BOOTSTRAP_PROJECT_FROM_EXCEL_PHASE_PLAN.md) (`PH2-AC-1` to `PH2-AC-10`, `VM-4` to `VM-7`) and [Phase 1 task plan](BOOTSTRAP_PROJECT_FROM_EXCEL_PHASE_1_TASK_PLAN.md). The proposal was a draft for review when this plan was written.

**Dependencies:** Phase 1 is complete. `VM-7` uses the corrected workbook, which is available locally and is not in Git.

**Constraints:**

- Never assign, change or infer a `system_id`, public ID or foreign key value. Do not repair or write to workbooks.
- Do not change values in text or mixed-type columns. See [Column Types](#column-types).
- Conversion logic stays in `src/` and does not import `backend`.
- Do not change the target model, existing-row validation, the change request ingester, Core loading or linking, or the backend.
- The error report of a blocked run holds only blocking errors. Warnings are logged to standard error. No option excludes a sheet or changes which findings block.
- Do not add confirmation or exclusion options, or new Shape Shifter validators.
- Do not remove or defer links to avoid a circular dependency.
- Tests use small made-up workbooks. Do not add curated workbooks or created projects to Git.
- If the repository or the workbook disagrees with this plan, stop and report what differs. Do not redesign or widen the scope.

**Acceptance criteria** (full wording in the phase plan):

- [x] `PH2-AC-1` (`P-AC-1`) Each sheet that is not skipped becomes a `fixed` entity with a Parquet sidecar file and empty `keys`. The only other entities are a missing `submission` or `data_provider`. The project references the standard target model.
- [x] `PH2-AC-2` (`P-AC-4`) The only columns added to a sheet are a missing public ID column and, when every row has a public ID, missing non-generated required columns. Added columns are empty.
- [x] `PH2-AC-3` (`P-AC-2`) Without circular links, the project loads and normalizes with all `system_id`, public ID and foreign key values unchanged. Text and mixed-type columns keep each value's full content. This includes empty columns and skipped links.
- [x] `PH2-AC-4` (`P-AC-8`) `foreign_keys` and `foreign_key_value_sources` follow the proposal. No `public_id` value source is declared for `submission`, `data_provider` or `submission_state`.
- [x] `PH2-AC-5` (`P-AC-10`) A missing `submission` or `data_provider` is created with no rows or invented values.
- [x] `PH2-AC-6` (`P-AC-11`) The command requires `--data-provider-code` and `--provider-schema` and writes both without checking them as a pair.
- [x] `PH2-AC-7` (`P-AC-9`) A blocked run reports only the blocking errors in a form that can be saved, exits with a non-zero status and writes no project files. The command never writes into a non-empty directory.
- [x] `PH2-AC-8` (`P-AC-12`) The corrected example workbook produces a project that satisfies `PH2-AC-3`.
- [x] `PH2-AC-9` (`P-AC-1`, `P-AC-4`) A sheet is loaded if its name, after any options mapping, is a target model entity name or table name. Other sheets are skipped, and a column with an invalid name is ignored. Each skipped sheet and ignored column is logged as a warning outside the error report, and neither is checked or loaded. Headers are trimmed before their names are checked.
- [x] `PH2-AC-10` (`P-AC-5` to `P-AC-7`) Blank, non-positive and repeated `system_id` values, repeated public IDs and unmatched references do not block. Each is logged as a warning with all its details, and the project is created with the values unchanged. A sheet with rows but no `system_id` column, and ID values that are not integers from -2^53 to 2^53, block the run.

## Repository Findings

**Repository basis:** branch `bootstrap-project-from-excel`, commit `3f39e339`, 2026-11-26. The working tree held the uncommitted Phase 1 work (`src/excel_bootstrap/`, `tests/excel_bootstrap/` and the Phase 1 task plan). This plan depends on it. [PR #835](https://github.com/humlab-sead/sead_shape_shifter/pull/835) was merged into the branch later, in `78f3e870`. The findings about stored ID columns of `fixed` entities were updated for it; the other findings were not checked again.

Findings marked "probe" come from throwaway scripts outside the repository. They are not tests or deliverables.

| Source | Finding | Planning implication |
|---|---|---|
| `src/excel_bootstrap/models.py`, `checks.py` | `CheckResult` holds only blocking errors, and a blocked run returns no sheets. Phase 1 blocks every identity and reference finding. `SYSTEM_ID_MISSING` covers both blank values and a missing column, and `SYSTEM_ID_INVALID` both non-integer and non-positive values. | `T1.1` separates errors from warnings and splits these two codes. |
| `src/loaders/fixed_loader.py::FixedLoader.load`, `src/model.py::TableConfig.columns` | For rows from `@load:`, only the names in `TableConfig.columns` are kept. For a `fixed` entity without `append`, these include `system_id` and the public ID when the stored rows hold them, even if `columns` does not list them (PR #835). | The command still lists **every** Parquet column in `columns`, including `system_id` and the public ID. |
| Same, probe before PR #835 | With `columns` holding data columns only, `system_id` `[10, 20]` loaded as `[1, 2]` and public IDs `[501, 502]` loaded as nulls, with no error. | A round-trip test must use `system_id` values that are not 1, 2, 3, so that renumbering shows. |
| `backend/app/utils/fixed_schema.py::normalize_fixed_entity`, used by `FixedEntityPersistenceStrategy.prepare_for_persistence` on entity add and update | Removes `system_id` and the public ID from `columns`. Since PR #835, Core reads both back from the stored rows, except in the cases under [Risks](#risks-and-open-questions). | No change in this phase. |
| `src/types/fixed_entity_types.py::FixedEntityTypeCoercer` | Without `column_types`, an `_id` column must hold integers. An integer column rejects decimal values such as `2.0`. A `string` column keeps text as it is. Whitespace-only text becomes null in every column. `date` keeps only the date part. | Declare a type for every column and convert whole decimal numbers before writing. Never declare `date` for a text or mixed-type column. |
| `src/configuration/utility.py::load_data_file` | Parquet rows are read with `pandas.read_parquet`. A file that cannot be read is logged as a warning and the `@load:` text is kept. | The round-trip test compares loaded values, not only that loading succeeds. |
| Probe: load and normalize | Integer columns with nulls become `float64` (501 loads as 501.0). Identity and foreign key values stay numerically equal. | Compare values numerically. Do not change Core types. |
| `src/transforms/link.py::ForeignKeyLinker.link_entity`, `src/model.py::ForeignKeyConfig.has_foreign_key_link` | A link is skipped when the child already has the parent's public ID column. Each declared local key is that column. | Declarations order the entities and leave values unchanged. |
| Probe: two entities that link to each other | Normalization raises `Circular or unresolved dependencies detected`. | Expected for circular links. The command does not detect or report them. |
| `src/configuration/resolve.py::_resolve_node` and resolvers | Every YAML string is checked for directives. A header `${HOME}` in `columns` was replaced and loading failed. Parquet cell values are not resolved. | The column name rule excludes such headers. Entity and public ID names come from the target model, so sheet names are not written. |
| `src/utility.py::dotget`, `dotexpand`; `backend/app/models/entity.py::Entity.validate_name`; probe | Core cannot load an entity name with a space, `.`, `,` or `:`, and the backend rejects names with a space or without lowercase letters. All 138 standard model entity names pass both. | Entity names come from the model, so no entity name check is needed. |
| `src/specifications/project.py::ForeignKeyValueSourceSpecification`, `src/target_model/conformance.py::ForeignKeyValueSourceConformanceValidator` | A value source needs `metadata.target_model`, a direct model foreign key, the target column in the entity, and no `foreign_keys` link to the same target. | The declaration rules below meet these. |
| `resources/target_models/sead_standard_model.yml` | Required columns include direct foreign key columns. `submission` and `data_provider` have required and optional columns and direct foreign keys. | Added columns can be foreign key columns and are declared. |
| Same, probe on the corrected workbook | Model column types include `string` (226 columns), `uuid` (5) and `numrange` (1). `sample.date_sampled` and `dataset_submission.date_submitted` are `string` and mix years with date cells. `sample_group_description.group_description` and `analysis_value.analysis_value` are `string` and mix text with numbers. | The model type decides before the cell values, so a text column is never declared `int`, `float`, `bool` or `date`. |
| `src/excel_bootstrap/naming.py`, `options.py`; Phase 1 tests | Phase 1 loads sheets outside the model with `public_ids` from the options, blocks unknown mapped tables, and has tests for both. | `T1.1` removes this behavior and updates the tests. |
| Probe: small broken project, `validate_project.py` | Structural validation reported blank, zero and repeated `system_id` values. For a declared link, data validation warned about unmatched values and listed them without row numbers. No finding was reported for a repeated public ID. | These findings can be warnings. The log is the only report seen for a repeated public ID and the only one with row numbers. |
| Same | The project with these faults still normalized, with values unchanged. A `fixed` entity without a `system_id` column got `1, 2` with no finding. | A missing `system_id` column must block. |
| Probe: `system_id` values `143, 7, 2000, 900001, 12` | The entity and references to it loaded unchanged, with no `system_id` or reference finding. | Gaps and any order are kept. Nothing is renumbered. |
| `src/normalizer.py::ShapeShifter`, `src/loaders/fixed_loader.py::FixedLoader`, `src/transforms/utility.py::add_system_id` | In the paths a `fixed` entity uses, `system_id` is generated only when the column is missing. | Existing values are kept. |
| `backend/app/services/auto_fix_service.py` (code reading) | Offers to fill blank `system_id` values with numbers after the highest one, and to reassign repeated or invalid ones. These methods receive only that entity's rows, so references in other entities are not updated. | See [Risks](#risks-and-open-questions). The user documentation must warn about it. |
| Probe: uncorrected workbook, current checker, sorted by the new rule | The 47 Phase 1 errors become 2 blocking errors (data after empty rows in `tbl_value_types`, and no `system_id` column in `tbl_value_qualifiers`) and 45 warnings: 43 unmatched references, 1 blank `system_id` finding and 1 non-positive one. All six unmatched columns are direct model foreign keys, so a project would declare links for them. | `V-6` has an expected result. |
| `data/projects/arbodat/shapeshifter.yml` | References the model as `@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml`. `from_file` resolves it only when `SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR` is set; otherwise the text is kept. | Tests and `V-5` set the variable. Document it. |
| `data/shared/target-models/sead_standard_model.yml` | The local shared copy is version 2.1.0. The repository model is 2.10.0. | The command checks with the repository model. Document that the shared copy must match. |
| `src/dispatch.py::ExcelDispatcher` (`xlsx`) | Writes one sheet per entity, named after the entity. The constructor takes the project. | An exported workbook can be bootstrapped again in a test. |
| Probe: headers and dates in both workbooks | The corrected workbook has no invalid column name, no headers with surrounding whitespace and no headers that differ only in case. The uncorrected workbook has five columns with invalid names: `tbl_value_classes` H, M and S, `tbl_value_types` K and `tbl_value_qualifiers` D. No row holds data only in those columns. No date cell in either file has a time other than midnight. With the three mappings, every sheet matches the model. | The new rules do not change the `V-5` expected result. Ignored columns add five warnings to `V-6`. |
| Probe: headers `Name`, `name` and `NAME` | Core loads them as three columns. | Names stay case-sensitive. |
| `scripts/project/validate_project.py`, `scripts/README.md` | Scripts use `click`, import `REPO_ROOT` from `scripts._shared.paths`, and are listed per folder in the README. | Follow the same pattern. |
| Probe: output rules applied to the corrected workbook | 27 entities, 28 `foreign_keys`, 30 value sources, one added column (`analysis_value.analysis_value_id`). Structural validation passed. Normalization changed no values and found no cycle. The `xlsx` export passed the Phase 1 checks. The four mixed-type columns were written as text with each value in full. | `VM-7` is feasible and has an expected result (`V-5`). The probe is not a deliverable. |

## Scope

**In scope:** separating errors from warnings, trimming headers, skipping sheets, ignoring columns, the ID range check, building the project content, writing `shapeshifter.yml` and Parquet files, the command, its tests and documentation, and the `VM-7` run.

**Out of scope:** the items under [Needed Before Ingestion](BOOTSTRAP_PROJECT_FROM_EXCEL.md#needed-before-ingestion), updating existing projects, an API or web interface, cycle detection, SEAD lookups, and fixes to the existing Core, backend and materialization behavior listed above.

**Affected contracts:** `check_workbook` keeps its signature and now logs warnings. `CheckResult` gains `warnings`, and `sheets` is returned whenever there is no blocking error, also with warnings. `CheckedSheet.columns` holds trimmed headers, and `CheckedSheet.in_target_model` is removed. Some sheets and columns are no longer checked or returned. The options file no longer takes `public_ids`. `MAPPED_TABLE_UNKNOWN` and `OPTIONS_UNUSED_PUBLIC_ID` are removed, and `SYSTEM_ID_COLUMN_MISSING` is added. Several codes become warnings. This replaces the parts of `PH1-AC-1` to `PH1-AC-5` named in the phase plan, and the Phase 1 decision to compare header text without trimming. The Phase 1 task plan stays as the record of Phase 1.

### Interface

```python
build_project(sheets: list[CheckedSheet], target_model: TargetModel) -> list[ProjectEntity]
write_project(entities: list[ProjectEntity], settings: ProjectSettings, output_directory: Path) -> None
```

- `ProjectEntity`: `name`, `public_id`, `columns` (final column order), `column_types` (one per column), `data` (converted values per column), `foreign_keys` and `foreign_key_value_sources`.
- `ProjectSettings`: `name`, `data_provider_code`, `provider_schema`.
- `build_project` does not read or write files and does not change the checked sheets.
- `CheckResult.errors` holds blocking errors and `CheckResult.warnings` holds `CoreIssue` entries with `severity="warning"`. Both are in workbook order. `is_blocked` is true only when `errors` is not empty. Warnings are filled whether or not the run is blocked.
- `check_workbook` logs each warning once with `loguru`. `CheckResult.sheets` has no skipped sheet and no ignored column.

### Command

```text
uv run python scripts/project/bootstrap_project_from_excel.py WORKBOOK OUTPUT_DIRECTORY \
    --name NAME --data-provider-code CODE --provider-schema SCHEMA [--options FILE]
```

| Result | Exit status | Standard output | Standard error | Files |
|---|---:|---|---|---|
| Created, with or without warnings | 0 | Nothing | Logged warnings, output path, number of entities and number of warnings | The new project |
| Blocked by workbook or options errors | 1 | One `CODE: message` per error, nothing else | Logged warnings, and the number of errors and warnings | None |
| Output path is not a new or empty directory | 1 | Nothing | Reason | None |
| Writing fails | 1 | Nothing | Reason | None |
| Missing or invalid argument | 2 | Nothing | Usage error | None |

Logging uses the default `loguru` output to standard error. The command adds no log file; redirect standard error to keep the warnings. The error report is saved by redirecting standard output. The command reads the target model from `resources/target_models/sead_standard_model.yml` in the repository.

### Project Output

- `metadata`: `type: shapeshifter-project`, `name`, `version: 1.0.0`, `data_provider_code`, `provider_schema` and `target_model: '@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml'`.
- Entities: loaded sheets in workbook order, then created entities in the order `submission`, `data_provider`. Each has `type: fixed`, `public_id`, `keys: []`, `columns`, `column_types` and `values: '@load:materialized/<entity>.parquet'`. `foreign_keys` and `foreign_key_value_sources` appear only when not empty. No `materialized` block.
- `columns` lists every Parquet column in file order: the sheet's loaded, trimmed headers, then added columns. A missing public ID column is added first, then required columns in model order. A sheet without a `system_id` column (possible only with no rows) gets none.

**Added columns.** Add the public ID column when missing. For a sheet where every row has a public ID, also add each missing column that the model marks `required` and not `generated`. A sheet without rows meets this condition. A column that was ignored counts as missing.

**Created entities.** For `submission` and `data_provider`, when the model defines the entity and no sheet resolves to it: `system_id`, the public ID, the non-generated model columns in model order, then missing direct foreign key columns. No rows.

**Declarations.** For each direct foreign key of an entity, excluding self-references and `via`, whose column (the target's `public_id`) is in `columns`, use the first match:

| Case | Declaration |
|---|---|
| The target is a sheet, or both entities are created | `foreign_keys` with `entity`, `local_keys: [<target public ID>]` and `remote_keys: [system_id]` |
| The target is created and the source is a sheet | None |
| The target is `submission`, `data_provider` or `submission_state` | None |
| Otherwise | `foreign_key_value_sources.<target>: public_id` |

### Column Types

Blank means the same as in Phase 1. ID columns are `system_id`, the public ID, the sheet's reference columns and every declared foreign key column. A model text column is one whose type in the target model is `string`, `uuid` or `numrange`. For each column, use the first match, based on its non-blank values where the rule mentions values:

| Column | `column_types` | Written as |
|---|---|---|
| ID column | `int` | Nullable integers |
| Model text column | `string` | Text |
| No values, name ends with `_id` | `int` | Nulls |
| No values, other name | `string` | Nulls |
| All booleans | `bool` | Booleans |
| All integers, as Phase 1 defines them, within signed 64 bits | `int` | Integers |
| All numbers, none a boolean, each whole number within ±2^53 | `float` | Decimal numbers |
| All dates, with or without a time of day | `date` | `YYYY-MM-DD` text, without the time |
| Anything else, including mixed types | `string` | Text |

**Text values are not changed.** In a `string` column, a text value is written exactly as read, including surrounding spaces. Every other value is written as `str(value)` of the value `openpyxl` returns, with nothing removed or reformatted. A date cell is therefore written with its time, also at midnight, for example `2024-11-05 00:00:00`. Do not apply the date conversion to a `string` column. This text can differ from how Excel displays the cell, because Excel's number format is not applied.

Blank cells are null in every type. This includes whitespace-only text, which Core also loads as null.

### Errors And Warnings

A finding is an error only when the command cannot create a loadable project, or would silently lose data or invent IDs. A dependent check is still skipped under the Phase 1 skip rules, whether the finding it depends on is an error or a warning.

| Code | Severity | Reported for |
|---|---|---|
| `WORKBOOK_UNREADABLE`, `OPTIONS_INVALID`, `OPTIONS_UNKNOWN_SHEET` | Error | Input that cannot be used as written |
| `DUPLICATE_HEADER`, `DUPLICATE_ENTITY_NAME`, `DUPLICATE_PUBLIC_ID_NAME` | Error | Names that a project cannot hold twice |
| `PUBLIC_ID_NAME_MISSING`, `PUBLIC_ID_NAME_INVALID` | Error | A target model entity without a usable public ID name. The standard model has none. |
| `ID_VALUE_NOT_INTEGER` | Error | A `system_id`, public ID or reference value that is not an integer from -2^53 to 2^53 |
| `SYSTEM_ID_COLUMN_MISSING` | Error | A sheet with rows and no `system_id` column, including when its header was ignored |
| `HEADER_ROW_MISSING`, `DATA_AFTER_EMPTY_ROW`, `DATA_WITHOUT_HEADER`, `FORMULA_WITHOUT_VALUE` | Error | Data that would be left out or loaded as empty |
| `SYSTEM_ID_MISSING` | Warning | Blank values in an existing `system_id` column |
| `SYSTEM_ID_INVALID` | Warning | Integer `system_id` values that are zero or negative |
| `SYSTEM_ID_DUPLICATE`, `PUBLIC_ID_DUPLICATE` | Warning | A repeated value, with all its rows |
| `REFERENCE_UNMATCHED` | Warning | A value that matches no positive `system_id` in the loaded referenced sheet, with all its rows and `matches_public_id` |
| `ENTITY_SKIPPED`, `COLUMN_IGNORED` | Warning | Input left out on purpose |

### Decisions

These apply to this phase. The severities above, and the rows from Header trimming to SEAD ID references, come from the user's decisions of 2026-11-26 and are part of the proposal. Code names, message details and the other rows are choices of this plan. Raise a disagreement with them before implementation starts.

| Case | Decision |
|---|---|
| Header trimming | `str.strip()` is applied to the header text before any use. The trimmed text is the column name in checks and output, including `system_id` and public ID columns. Headers that are equal after trimming give `DUPLICATE_HEADER`, with the trimmed name. Sheet names, options values and cell values are not trimmed. |
| Sheet matching | The tested name is `options.sheets.get(sheet_name, sheet_name)`. It is matched against target model entity names first, then `target_table` names, exactly and case-sensitively. If neither matches, the sheet is skipped with `ENTITY_SKIPPED`. A mapped sheet is not also tested by its own name. In the standard model, no entity name is another entity's table name. |
| Invalid column name | The column is ignored with `COLUMN_IGNORED`, one per sheet and column. A valid name starts with a character for which `str.isalpha()` is true, or `_`. Each later character is such a letter, `_` or one of `0` to `9`. The rule applies to the trimmed header. A number as a header is invalid. |
| Text and dates | As described under Column Types. Only a `date` column loses the time of day. |
| Largest ID | An ID value beyond ±2^53 blocks (user decision of 2026-12-02). Core loads an integer column with blank cells as decimal numbers and would round it. Other integer columns keep the signed 64-bit limit under Column Types. |
| SEAD ID references | A reference to an entity that is not in the workbook is checked only to be an integer. It gets a value source as under Declarations. No confirmation, exclusion list or skipped sheet rule applies. |
| Logging | `check_workbook` calls `logger.warning` once per warning, as `CODE: message`, and the message gives all details, including every row number. A skipped sheet message gives the sheet name and any mapped name, says that the tested name is not a target model entity or table name, and suggests adding or correcting a `sheets` mapping. An ignored column message gives the sheet, column letter, header and number of non-blank cells. Messages are passed as logger arguments, not placed in the format string, because sheet names and headers can contain braces. |
| Skipping and ignoring | A skipped sheet or ignored column is treated as absent. A skipped sheet has no naming, layout, identity or reference checks, takes no part in repeated names, and is not matched by any reference. An ignored column has no formula, duplicate header or value checks, is not declared, and its cells do not count when deciding whether a row is empty. A column without a header still blocks if it holds data. A header row that holds only invalid names is not `HEADER_ROW_MISSING`. If every sheet is skipped, the project holds only the created entities. |
| `public_ids` in the options file | Removed, because only model entities are loaded. The only key is `sheets`; any other key gives `OPTIONS_INVALID`. |
| Options entry for a sheet not in the workbook | Blocks with `OPTIONS_UNKNOWN_SHEET`. An entry whose mapped name matches nothing does not block; its sheet is skipped. |
| `--name`, `--data-provider-code` or `--provider-schema` is blank, contains `${` or `@value:`, or starts with `@include` or `@load` | Usage error, exit status 2. Core would read such text as a directive. No other format check. |
| Existing output path | Allowed only when it is an empty directory that is not a symbolic link. The parent directory must exist. |
| Failure while writing | Write to a temporary directory beside the output, then rename it. On failure, remove it. The new directory has normal permissions for the current user. |
| Circular links | The project is created. Normalizing it fails. Document this. |

Trimming, skipping, ignoring and every finding belong to `check_workbook`, so that one run reports every error and logs every warning.

## Work Breakdown

### Area 1: Report Warnings And Leave Out Input That Is Not Loaded

**Objective:** `check_workbook` blocks only on errors, and checks and returns only what the project will load.

**Affected code:** `src/excel_bootstrap/models.py`, `options.py`, `naming.py`, `checks.py`, `checker.py`, `__init__.py`; `tests/excel_bootstrap/test_options.py`, `test_naming.py`, `test_sheet_checks.py`, `test_reference_checks.py`, `test_check_workbook.py`, `workbook_builder.py`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Separate blocking errors from warnings.
  * **Target:** `src/excel_bootstrap/models.py::CheckResult` and the issue helpers; `checks.py::_check_system_ids`, `_check_public_ids`, `_check_matches`; `checker.py::check_workbook`.
  * **Current → required:** Every finding blocks → severities as under Errors And Warnings, with `CheckResult.warnings` and one log call per warning.
  * **Implementation:** Report a missing `system_id` column as `SYSTEM_ID_COLUMN_MISSING`, and blank values as `SYSTEM_ID_MISSING`. Report non-integer `system_id` values as `ID_VALUE_NOT_INTEGER`, and non-positive integers as `SYSTEM_ID_INVALID`; a column can have both. Keep each severity next to its code in one place.
  * **Constraints:** Do not change which values match or which dependent checks are skipped. Keep the metadata and full row lists.
  * **Validation:** `V-1`: each code and severity; warnings only gives sheets and `is_blocked` false; errors with warnings gives both and no sheets; a column with non-integer and non-positive values; a missing column, also when its header was ignored, blocks; a sheet without rows or `system_id` column passes; one log entry per warning with all rows, also for more than 100 rows; same order in two runs; a message with braces is logged without a format error. Capture warnings with a `loguru` sink that the test removes. Update Phase 1 tests that expect blocking results.
* [x] `T1.2` **Change:** Match sheets by their mapped or own name, skip the others, and remove the behavior for sheets outside the model.
  * **Target:** `src/excel_bootstrap/naming.py::resolve_names`; `options.py::BootstrapOptions`; `checks.py::_find_reference_target`; `checker.py::check_workbook`; `models.py::CheckedSheet`.
  * **Current → required:** A mapping must name a table, outside sheets are loaded with `public_ids`, and an unknown mapped table blocks → sheets are matched as under Sheet matching, and unmatched sheets are skipped, logged and left out of all checks and results.
  * **Implementation:** Apply naming first, then drop skipped sheets before layout checks, repeated names and references. Remove `public_ids`, `in_target_model`, `MAPPED_TABLE_UNKNOWN`, `OPTIONS_UNUSED_PUBLIC_ID` and code that only served outside sheets. Keep `OPTIONS_UNKNOWN_SHEET`.
  * **Validation:** `V-1`: unmapped sheets named after an entity and after a table are loaded; mappings to a table name and to an entity name are loaded; a mapping applies before the sheet's own name is tested; an unmatched sheet and a sheet with an unmatched mapped name are skipped, the latter also when its own name matches the model; matching is case-sensitive; a skipped sheet with errors reports none; it takes no part in repeated names; a reference to the entity it was meant to be passes without a finding when it holds integers, also for a direct and a name-only reference; `public_ids` gives `OPTIONS_INVALID`; a workbook where every sheet is skipped; one warning per skipped sheet with the details under Logging. Remove Phase 1 tests for removed behavior. Rewrite tests that use outside sheets for other rules so that they use model entities, and keep each of those rules tested.
* [x] `T1.3` **Change:** Trim headers, ignore columns with invalid names, log them, and limit ID values.
  * **Target:** `src/excel_bootstrap/checks.py::check_layout`, `as_integer`; `checker.py::check_workbook`; the `CheckedSheet` docstring in `models.py`.
  * **Current → required:** Headers are compared as written, every named column is checked, and any integer passes → as described under Decisions and Errors And Warnings.
  * **Implementation:** Put the column name rule in one function. Trim, then remove ignored columns, before deciding which rows are empty and before duplicate checks. Set `metadata.sheet`, `value` and `column_letters` as for other column issues.
  * **Constraints:** Change header text only by trimming. Do not change cell values. The reader does not change.
  * **Validation:** `V-1`: headers with leading and trailing spaces, tabs and non-breaking spaces are trimmed, including `system_id`; headers that are equal after trimming; column names with an inner space, brackets, a hyphen, a leading digit, a number header, `${` and `@`; valid names with `_`, digits and non-ASCII letters; names that differ only in case; data, formulas and repeats in ignored columns; a row with data only in an ignored column is empty; a header row with only invalid names; one warning per ignored column with the details under Logging, on blocked and successful runs. 2^53 and -2^53 pass, and 2^53 + 1, -2^53 - 1 and 2^63 fail, in `system_id`, a public ID and a reference column. Update Phase 1 tests that expect untrimmed headers, such as `name `. Add `submission`, `data_provider` and `submission_state`, with their foreign keys, to the test model in `workbook_builder.py` for Area 2.

**Completion evidence:** `V-1` passes.

### Area 2: Build The Project Content

**Objective:** Checked sheets become entity definitions and typed column data.

**Affected code:** `src/excel_bootstrap/build.py` `NEW`, `models.py`, `__init__.py`; `tests/excel_bootstrap/test_build_project.py` `NEW`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Add columns, choose column types and convert values.
  * **Target:** `src/excel_bootstrap/build.py` `NEW`; `ProjectEntity` and `ProjectSettings` in `models.py`.
  * **Current → required:** No output types exist → each sheet becomes a `ProjectEntity` as described under Project Output and Column Types.
  * **Implementation:** Reuse `as_integer` and the Phase 1 blank rule. Keep the choice of type and the conversion in one place.
  * **Constraints:** ID values stay numerically equal, including blank, zero, negative and repeated ones. Row count and row order do not change. Do not modify the input sheets.
  * **Validation:** `V-2`: every row of the Column Types table, including mixed booleans and integers, numbers beyond both limits, dates with and without a time of day in a date column; a model text column that holds only integers, only booleans or only dates stays `string`; mixed and model text columns keep every value in full, including a date at midnight, a date with a time and fractions of a second, a time-only value, numbers, booleans and text with surrounding spaces; whitespace-only text; each added-column case: missing public ID, all rows with public IDs, one new row, no rows, generated column, column already present.
* [x] `T2.2` **Change:** Add created entities and declarations.
  * **Target:** `src/excel_bootstrap/build.py` `NEW`.
  * **Current → required:** None → `submission` and `data_provider` when missing, and declarations as in the Declarations table.
  * **Implementation:** Decide declarations after all entities and columns exist, so added columns are included.
  * **Validation:** `V-2`: each row of the Declarations table; link from an added column; no declaration for self-reference, `via`, a column named only after another entity, or a missing column; no value source for any of the three excluded targets; created entities with neither, one and both sheets present.

**Completion evidence:** `V-2` passes.

### Area 3: Write The Project And Check The Round Trip

**Objective:** The written project loads and normalizes with unchanged values.

**Affected code:** `src/excel_bootstrap/writer.py` `NEW`, `__init__.py`; `tests/excel_bootstrap/test_writer.py` `NEW`, `test_round_trip.py` `NEW`.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Write `shapeshifter.yml` and the Parquet files without leaving partial output.
  * **Target:** `src/excel_bootstrap/writer.py` `NEW`.
  * **Current → required:** No writer exists → `write_project` creates the directory, one `materialized/<entity>.parquet` per entity, and `shapeshifter.yml`.
  * **Implementation:** Write Parquet with nullable pandas types (`Int64`, `string`, `boolean`, `Float64`); write `date` columns as text. Include all columns of an entity without rows. Write YAML with `yaml.safe_dump`, `sort_keys=False`, `allow_unicode=True`, UTF-8. Provide a function that tells why an output path cannot be used.
  * **Constraints:** Write only inside the output directory and its temporary sibling. Never overwrite a file.
  * **Validation:** `V-3`: output files and YAML content; no `materialized` block; empty `keys`; non-empty directory, file and symbolic link refused and unchanged; empty directory accepted; an injected Parquet write error leaves no new files.
* [x] `T3.2` **Change:** Test bootstrap, load, normalize and compare.
  * **Target:** `tests/excel_bootstrap/test_round_trip.py` `NEW`.
  * **Current → required:** No round-trip test exists → tests cover `PH2-AC-3`.
  * **Implementation:** Run `check_workbook`, `build_project` and `write_project` into `tmp_path`, then `ShapeShiftProject.from_file` and `await ShapeShifter(project).normalize()`. For workbooks without warnings, also require `CompositeProjectSpecification` to pass. Set `SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR` with `monkeypatch` to a directory holding the test model. Compare every column, treating blank as null. Compare numbers numerically in number columns and exact text in `string` columns. Use `system_id` values that are not consecutive from 1.
  * **Validation:** `V-3`: identity and foreign key values; new rows with null public IDs; empty columns; mixed-type and model text columns, compared with `str()` of each workbook value so that no content is lost, including dates with a time; an unlisted `_id` column with text; non-ASCII headers, headers that differ only in case and headers with surrounding spaces; a skipped sheet and an ignored column, both absent from the project, with a reference to the entity of the skipped sheet declared as a value source; a workbook with blank, zero, negative and repeated `system_id` values, a repeated public ID and unmatched references through a declared link and a name-only column, which loads and normalizes with every value unchanged; a date column that loses its time of day; a sheet without rows; created entities; a skipped link; unchanged column set apart from added columns. One test asserts that two circular links make normalization fail. One test exports the normalized tables with `Dispatchers.get("xlsx")`, bootstraps that workbook again, and compares IDs.

**Completion evidence:** `V-3` passes.

### Area 4: Add The Command And Documentation

**Objective:** A user can create a project and keep its warnings, or save the full list of blocking errors.

**Affected code:** `scripts/project/bootstrap_project_from_excel.py` `NEW`; `tests/excel_bootstrap/test_command.py` `NEW`; `scripts/README.md`.

**Dependencies:** Area 3.

**Tasks:**

* [x] `T4.1` **Change:** Add the command.
  * **Target:** `scripts/project/bootstrap_project_from_excel.py` `NEW`.
  * **Current → required:** No command exists → behaves as in the Command table.
  * **Implementation:** Use `click`. Check arguments and the output path before reading the workbook. Load the model with `TargetModel.model_validate(yaml.safe_load(...))` from `REPO_ROOT`. Call `check_workbook`, then `build_project` and `write_project`. Keep logging on standard error. Keep conversion logic out of the script.
  * **Validation:** `V-4` with `click.testing.CliRunner` and workbooks that use standard model sheet names: each Command table row; exact standard output of a blocked run with errors in several sheets; a run with only warnings exits with status 0 and creates the project; in the subprocess test, warnings are on standard error, and not on standard output, for blocked and successful runs; both required options missing one at a time; unregistered provider values written unchanged; blank and directive-like values refused; `tmp_path` unchanged after each failure. One test runs the script as a subprocess and checks that standard output holds only error lines.
* [x] `T4.2` **Change:** Document the command.
  * **Target:** `scripts/README.md`, under `project/`.
  * **Current → required:** Not documented → a table row and a section.
  * **Implementation:** Cover arguments, the options file, saving the error report, exit status, the checks' repository model and the `SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR` shared copy that must match it, header trimming, which sheets are skipped and which columns are ignored, the logged warnings, that text and mixed-type values are stored in full as text, that date columns lose the time of day, which findings block and which are warnings, how to keep the warnings, which of them Shape Shifter validation reports, that references to absent entities are treated as SEAD IDs and where to review them under `foreign_key_value_sources`, that `system_id` values are not renumbered, expected validation errors, circular links, and the items still needed before ingestion with links to #829 and #830. Warn that adding `append` to a bootstrapped entity and saving it through the backend makes loading number `system_id` from 1 and drop the stored public IDs. Warn that the `system_id` auto-fixes assign new values without updating references in other entities.
  * **Validation:** `V-9`; the documented command is the one run in `V-5`.

**Completion evidence:** `V-4` and `V-9` pass.

### Area 5: Validate With The Corrected Workbook

**Objective:** `VM-7` passes, and the remaining validation errors are recorded.

**Affected code:** this task plan.

**Dependencies:** Area 4.

**Tasks:**

* [x] `T5.1` **Change:** Run `V-5` and `V-6`, and record the results.
  * **Target:** the results under [Validation And Testing](#validation-and-testing).
  * **Current → required:** Only the planning probe has built a project from the workbook → the command's results are recorded.
  * **Implementation:** Create the project outside Git. The method also saves every entity through the backend in a copy and compares again. Compare each count and finding with the expected result, and explain every difference from the workbook cells. If the command is wrong, fix it and add a test. If a proposal rule is wrong, stop and report it.
  * **Validation:** `V-5`, `V-6`.
* [x] `T5.2` **Change:** Run the final checks and update progress.
  * **Target:** this task plan.
  * **Current → required:** Open → checklists, results and the tracker are up to date.
  * **Implementation:** Run `V-7` to `V-9`, and `V-1` to `V-6` again if code changed after they ran.
  * **Validation:** `V-7`, `V-8`, `V-9`.

**Completion evidence:** `V-5` to `V-9` have recorded results.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` | `T2.1`, `T2.2`, `T3.1` | `V-2`, `V-3`, `V-5` | `fixed` entities with Parquet files, empty `keys`, model reference and no other entities |
| `PH2-AC-2` | `T2.1` | `V-2`, `V-3`, `V-5` | Only the allowed columns are added, all empty |
| `PH2-AC-3` | `T1.3`, `T2.1`, `T3.1`, `T3.2`, `T5.1` | `V-1`, `V-3`, `V-5` | Projects load and normalize with unchanged values |
| `PH2-AC-4` | `T2.2` | `V-2`, `V-3`, `V-5` | Declarations match the table; structural and conformance checks report no declaration error |
| `PH2-AC-5` | `T2.2` | `V-2`, `V-3`, `V-5` | Missing entities are created without rows |
| `PH2-AC-6` | `T4.1` | `V-4` | Required options, written unchanged |
| `PH2-AC-7` | `T1.1`, `T3.1`, `T4.1` | `V-3`, `V-4`, `V-6` | Blocked and failed runs leave no files; output holds only errors |
| `PH2-AC-8` | `T5.1` | `V-5` | The corrected workbook meets `PH2-AC-3` |
| `PH2-AC-9` | `T1.2`, `T1.3`, `T3.2`, `T4.1`, `T5.1` | `V-1`, `V-3`, `V-4`, `V-6` | Skipped sheets and ignored columns are logged and absent from checks and output |
| `PH2-AC-10` | `T1.1`, `T3.2`, `T4.1`, `T5.1` | `V-1`, `V-3`, `V-4`, `V-6` | Warnings are logged in full and do not block; projects with them load with unchanged values |

Phase plan milestones: `VM-4` is `V-3`, `VM-5` is `V-2` and `V-4`, `VM-6` is `V-4`, and `VM-7` is `V-5`.

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Checks, including Phase 1 | `uv run pytest tests/excel_bootstrap/test_options.py tests/excel_bootstrap/test_reader.py tests/excel_bootstrap/test_naming.py tests/excel_bootstrap/test_sheet_checks.py tests/excel_bootstrap/test_reference_checks.py tests/excel_bootstrap/test_check_workbook.py` | AC 3, 7, 9, 10 | Tests pass | Existing tests pass; new cases not run |
| `V-2` | Project content | `uv run pytest tests/excel_bootstrap/test_build_project.py` | AC 1, 2, 4, 5 | Tests pass | Not run: tests do not exist |
| `V-3` | Writer and round trip | `uv run pytest tests/excel_bootstrap/test_writer.py tests/excel_bootstrap/test_round_trip.py` | AC 1 to 5, 7, 9, 10 | Tests pass | Not run: tests do not exist |
| `V-4` | Command | `uv run pytest tests/excel_bootstrap/test_command.py` | AC 6, 7, 9, 10 | Tests pass | Not run: tests do not exist |
| `V-5` | Corrected workbook | Manual method below | AC 1 to 5, 8 | Expected result below | Not run: command does not exist |
| `V-6` | Uncorrected workbook | Manual method below | AC 7, 9, 10 | Exit status 1, 2 error lines, 45 check warnings and 5 ignored column warnings, no output directory | Not run: command does not exist. The probe predicts these counts |
| `V-7` | Core regression | `uv run pytest tests` | Existing behavior | No failures | Pass: 2381 passed, 1 skipped, including 123 in `tests/excel_bootstrap/` |
| `V-8` | Style and layers | `uv run ruff check src/excel_bootstrap tests/excel_bootstrap scripts/project && uv run black --check src/excel_bootstrap tests/excel_bootstrap scripts/project && uv run isort --check-only src/excel_bootstrap tests/excel_bootstrap scripts/project && uv run pylint src/excel_bootstrap tests/excel_bootstrap scripts/project && make check-layer-imports` | Conventions | No findings | Layer check passes; `pylint` on these paths scores 10.00; other tools not run on `scripts/project` |
| `V-9` | Document links | `make check-doc-links` | This plan and `scripts/README.md` | No broken links | Pass before this file was added |

### V-5 And V-6 Manual Method

Run from the repository root. Neither workbook is in Git. Check the SHA-256 values first. If a file is missing or differs, stop and report it.

| File | SHA-256 |
|---|---|
| `data/living_trees_gothenburg_stockholm_20241219.xlsx` (corrected) | `e7bfa0826ffd1f1218776003637035b9e6f9961afd41f9a722d09de7199a944b` |
| `data/living_trees_gothenburg_stockholm_20241219_uncorrected.xlsx` | `4f7f517af0b2908278035f5749dc01a3c04f37928923835b4c826e48a8289636` |

```bash
work=$(mktemp -d)
cat > "$work/options.yml" <<'YAML'
sheets:
  tbl_s_g_descriptions: tbl_sample_group_descriptions
  tbl_sample_description: tbl_sample_descriptions
  tbl_genera: tbl_taxa_tree_genera
YAML
export SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR="$PWD/resources/target_models"
bootstrap() {
  uv run python scripts/project/bootstrap_project_from_excel.py "$1" "$2" --options "$work/options.yml" \
    --name living_trees --data-provider-code vm7-test --provider-schema test/vm7-test
}

# V-6: blocked run
bootstrap data/living_trees_gothenburg_stockholm_20241219_uncorrected.xlsx "$work/blocked" > "$work/errors.txt" 2> "$work/stderr.txt"
echo "exit=$?"; wc -l < "$work/errors.txt"; test ! -e "$work/blocked" && echo "no output"
cut -d: -f1 "$work/errors.txt" | sort | uniq -c
grep -oE "(SYSTEM_ID_[A-Z]+|PUBLIC_ID_DUPLICATE|REFERENCE_UNMATCHED|COLUMN_IGNORED|ENTITY_SKIPPED):" "$work/stderr.txt" | sort | uniq -c
grep "COLUMN_IGNORED:" "$work/stderr.txt"

# V-5: create, compare and validate
bootstrap data/living_trees_gothenburg_stockholm_20241219.xlsx "$work/project" 2> "$work/created_stderr.txt"; echo "exit=$?"
grep -cE "(SYSTEM_ID_[A-Z]+|PUBLIC_ID_DUPLICATE|REFERENCE_UNMATCHED|COLUMN_IGNORED|ENTITY_SKIPPED):" "$work/created_stderr.txt"
uv run python - "$work" <<'PY'
import asyncio
import shutil
import sys
from pathlib import Path

import yaml

from backend.app.core.config import settings
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.services.project_service import ProjectService
from src.excel_bootstrap import check_workbook
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter
from src.target_model.models import TargetModel
from src.types.fixed_entity_types import is_missing_fixed_entity_value as is_blank

work = Path(sys.argv[1])
model = TargetModel.model_validate(yaml.safe_load(Path("resources/target_models/sead_standard_model.yml").read_text(encoding="utf-8")))
checked = check_workbook(Path("data/living_trees_gothenburg_stockholm_20241219.xlsx"), model, work / "options.yml")
project_file = work / "project" / "shapeshifter.yml"
entities = yaml.safe_load(project_file.read_text(encoding="utf-8"))["entities"]

def compare(project, report_added=False):
    """Normalize a project and compare its ID and text columns with the workbook."""
    tables = asyncio.run(ShapeShifter(project).normalize()).table_store
    differences, id_columns, text_columns = [], 0, 0
    for sheet in checked.sheets:
        table = tables[sheet.entity_name]
        ids = {"system_id", sheet.public_id, *(item.column for item in sheet.references)}
        for position, column in enumerate(sheet.columns):
            is_text = entities[sheet.entity_name]["column_types"][column] == "string"
            if column not in ids and not is_text:
                continue
            convert = str if is_text else (lambda value: value)  # text columns must hold each value in full
            expected = [None if is_blank(row[position]) else convert(row[position]) for row in sheet.rows]
            actual = [None if is_blank(value) else value for value in table[column].tolist()]
            id_columns += column in ids
            text_columns += is_text
            if expected != actual:
                differences.append((sheet.entity_name, column))
        if report_added:
            print(sheet.entity_name, "added:", [name for name in entities[sheet.entity_name]["columns"] if name not in sheet.columns])
    return f"compared ID columns: {id_columns} text columns: {text_columns} differences: {differences}"


created = compare(ShapeShiftProject.from_file(str(project_file)), report_added=True)
print("entities:", len(entities), "links:", sum(len(e.get("foreign_keys", [])) for e in entities.values()),
      "value sources:", sum(len(e.get("foreign_key_value_sources", {})) for e in entities.values()))
print("created:", created)

# Save every entity unchanged through the backend, in a copy, then reload and compare again.
saved_dir = work / "saved" / "living_trees"
shutil.copytree(work / "project", saved_dir)
settings.PROJECTS_DIR = saved_dir.parent
service = ProjectService(projects_dir=saved_dir.parent)
for name in entities:
    entity = dict(service.load_project(saved_dir.name, force_reload=True).entities[name])
    service.update_entity_by_name(saved_dir.name, name, entity)
print("saved, read by Core:", compare(ShapeShiftProject.from_file(str(saved_dir / "shapeshifter.yml"))))
backend_project = service.load_project(saved_dir.name, force_reload=True)
print("saved, read by backend:", compare(ProjectMapper.to_core(backend_project, validate_mapping_sidecar=False)))
PY
uv run python scripts/project/validate_project.py "$work/project/shapeshifter.yml" --workflow all --log-level error
```

**Expected `V-6` result:** exit status 1 and no output directory. `errors.txt` has 2 lines: `DATA_AFTER_EMPTY_ROW` for `tbl_value_types` and `SYSTEM_ID_COLUMN_MISSING` for `tbl_value_qualifiers`. Standard error has 43 `REFERENCE_UNMATCHED`, 1 `SYSTEM_ID_MISSING` (23 rows in `tbl_value_classes`), 1 `SYSTEM_ID_INVALID` (row 2 of `tbl_value_types`) and 5 `COLUMN_IGNORED` warnings, for `tbl_value_classes` columns H, M and S, `tbl_value_types` column K and `tbl_value_qualifiers` column D. No `ENTITY_SKIPPED` warning.

**Expected `V-5` result:**

- The command exits with status 0, with no warnings: the count printed after it is 0.
- 27 entities: 25 sheets and the created `submission` and `data_provider`.
- 28 `foreign_keys` entries and 30 value sources.
- The only added column in a sheet is `analysis_value.analysis_value_id`.
- Normalization succeeds with no differences in the compared ID and text columns.
- After every entity is saved through the backend in a copy of the project, both reloads give the same compared column counts and no differences. The saved `columns` no longer list `system_id` or the public ID. If a save fails or a reload differs, stop and report it. Do not change the backend or Core in this phase.
- Structural validation reports no errors. It warns that `values` is empty for `submission` and `data_provider`.
- Conformance reports 3 `MISSING_REQUIRED_ENTITY`, 2 `MISSING_REQUIRED_FOREIGN_KEY_TARGET` and 2 `MISSING_REQUIRED_COLUMN` errors, no declaration errors, and information about pending ID checks and conditional links.

The counts come from the planning probe. Record every other validation finding, including data validation, which the probe did not run. Findings do not fail `V-5` unless they show that the command produced wrong output.

**Result:** run on 2026-12-02. Both hashes matched. `V-5` and `V-6` gave the expected results, with no difference to explain.

- `V-6`: exit status 1 and no output directory. `errors.txt` held the 2 expected lines (`tbl_value_types` rows 16 to 26; `tbl_value_qualifiers` rows 2 to 12). Standard error held 43 `REFERENCE_UNMATCHED`, 1 `SYSTEM_ID_MISSING` (rows 2 to 24 of `tbl_value_classes`), 1 `SYSTEM_ID_INVALID` (row 2 of `tbl_value_types`: 0), the 5 expected `COLUMN_IGNORED` warnings and no `ENTITY_SKIPPED`. The command counted 2 errors and 50 warnings.
- `V-5`: exit status 0 with 0 warnings. 27 entities, 28 `foreign_keys`, 30 value sources, and one added sheet column, `analysis_value.analysis_value_id`.
- Created project, saved project read by Core, and saved project read by the backend: each compared 105 ID columns and 78 text columns with no differences. No saved `columns` listed `system_id` or the public ID.
- Structural validation: no errors; 2 warnings that `values` is empty (`submission`, `data_provider`).
- Data validation: 2 `EMPTY_RESULT` warnings, for `submission` and `data_provider`. No other finding.
- Conformance: 3 `MISSING_REQUIRED_ENTITY` (`sample_type`, `method`, `citation`), 2 `MISSING_REQUIRED_FOREIGN_KEY_TARGET` (`dataset` to `submission`, `submission` to `submission_state`), 2 `MISSING_REQUIRED_COLUMN` (`dataset.submission_id`, `dataset_contact.event_date`), no declaration errors, and as information 30 `DIRECT_FK_TARGET_CHECK_PENDING` and 4 `CONDITIONAL_FK_AWAITING_RECONCILIATION`.

## Implementation Results

Implemented on 2026-12-02 on branch `bootstrap-project-from-excel`, from commit `940deb79`, with the changes uncommitted. Results of the last runs:

| ID | Result |
|---|---|
| `V-1` | Pass: 172 passed |
| `V-2` | Pass: 49 passed |
| `V-3` | Pass: 24 passed |
| `V-4` | Pass: 35 passed |
| `V-5` | Pass: see [V-5 And V-6 Manual Method](#v-5-and-v-6-manual-method) |
| `V-6` | Pass: see the same section |
| `V-7` | Pass: `uv run pytest tests` exited 0; 2561 passed, 1 skipped |
| `V-8` | Pass: no `ruff`, `black` or `isort` findings, `pylint` 10.00, layer check passes |
| `V-9` | Pass: documentation links are valid |

`uv run pytest scripts/tests` also passed (298 tests).

### Very Large IDs

The first implementation accepted signed 64-bit IDs. Core loads an integer column with blank cells as decimal numbers, and a probe loaded the ID `9007199254740993` as `9007199254740992`, so `PH2-AC-3` was not met. The user decided on 2026-12-02 to block ID values beyond ±2^53 (`checks.py::as_id`). The proposal, the phase plan and this plan were updated. Core is unchanged.

The limit applies to ID columns only. Another integer column with a value beyond ±2^53 and a blank cell is still written in full and rounded on load. By code reading, this includes an `_id` column that is not an identity or reference column. The user accepted this as a risk on 2026-12-02, because such values are very unlikely.

### Differences From This Plan

- `models.py` also has `ISSUE_SEVERITIES`, which holds the severity of every code, and `workbook_issue`, which applies it. `blocking_error` remains for `reader.py`, which is unchanged.
- The error for a non-integer ID says "not integers from -2^53 to 2^53", so that it also describes a value outside the range.
- The tests of the integer limits write the exact digits into the sheet XML (`workbook_builder.py::save_exact_integer`).
- An unprefixed `GLOBAL_TARGET_MODEL_DIR` takes precedence over `SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR`. `validate_project.py::load_project` sets it in the process, which made the round-trip tests fail in the full test run. The tests now control both names, and `scripts/README.md` states the precedence.


## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Warnings, trimming, skipping, ignoring and the ID range check | `src/excel_bootstrap/models.py`, `options.py`, `naming.py`, `checks.py`, `checker.py` | `T1.1` to `T1.3` | `V-1` |
| Output types | `src/excel_bootstrap/models.py`, `__init__.py` | `T2.1` | `V-2` |
| Project builder | `src/excel_bootstrap/build.py` `NEW` | `T2.1`, `T2.2` | `V-2` |
| Project writer | `src/excel_bootstrap/writer.py` `NEW` | `T3.1` | `V-3` |
| Command | `scripts/project/bootstrap_project_from_excel.py` `NEW` | `T4.1` | `V-4`, `V-5`, `V-6` |
| Tests | `tests/excel_bootstrap/test_build_project.py`, `test_writer.py`, `test_round_trip.py`, `test_command.py` `NEW`; updated `workbook_builder.py` and Phase 1 test files | `T1.1` to `T4.1` | `V-1` to `V-4` |
| Documentation | `scripts/README.md` | `T4.2` | `V-9` |
| Example results | This task plan | `T5.1`, `T5.2` | Recorded comparison |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Warnings and input that is not loaded | Done | None | `V-1` passes |
| 2. Project content | Done | Area 1 | `V-2` passes |
| 3. Writer and round trip | Done | Area 2 | `V-3` passes |
| 4. Command and documentation | Done | Area 3 | `V-4` and `V-9` pass |
| 5. Corrected workbook | Done | Area 4 | `V-5` to `V-9` recorded |

## Definition Of Done

- [x] `PH2-AC-1` to `PH2-AC-10` have implementation and validation results.
- [x] All tasks and deliverables are complete.
- [x] `V-1` to `V-9` pass, and the `V-5` and `V-6` results are recorded.
- [x] Core loading and linking, the backend, the target model and the ingester are unchanged.
- [x] No curated workbook, created project or error report is in Git.
- [x] Any difference from this plan or the proposal is recorded.
- [x] The tracker and checklists in this plan are up to date.

## Risks And Open Questions

No open question blocks implementation.

- **Stored IDs can still be lost in two cases.** The backend saves a `fixed` entity with only data columns in `columns`. Before [PR #835](https://github.com/humlab-sead/sead_shape_shifter/pull/835), the next load then numbered `system_id` from 1 and dropped public IDs without an error. Core now includes both ID columns when the stored rows hold them. Two cases are not fixed:
  - **Entities with `append`** behave as before: `system_id` is numbered from 1 and stored public IDs are dropped, so foreign key values can point to the wrong rows. If `columns` lists the ID names and the appended rows hold only data, the entity fails to load. Appended rows may hold no ID values, so this needs a separate decision.
  - **An entity with only ID columns and inline rows** is saved with empty `columns` and fails to load, because validation rejects values without columns (a rule added for [#266](https://github.com/humlab-sead/sead_shape_shifter/issues/266)). The same entity with rows from a file loads.

  The command writes rows to Parquet files and adds no `append`, so neither case applies to a project as created. Before the merge, a prototype project with all 27 entities from the corrected workbook was saved through the backend with the fix, with no differences. The tests for PR #835 did not cover the HTTP endpoint, the web editor, materialization to CSV or adding an entity.
- **A created project can hold broken identities and references.** Warnings do not block. The planning probe saw no validation finding for a repeated public ID. Data validation reports unmatched values only for declared links, without row numbers, and as a warning. Keep the command's log.
- **`system_id` auto-fixes can lose the meaning of references.** By code reading, the auto-fixes for blank, repeated and invalid values assign new numbers without updating references in other entities. In the uncorrected example, filling the blank `value_class` values this way would number them after the highest existing value, while `analysis_value.value_class_id` refers to their public IDs. The curator's fix was different: copy each public ID into `system_id`. Review such rows by hand.
- **Local IDs can be treated as SEAD IDs.** If a referenced sheet is missing, wrongly named or wrongly mapped, references to its entity are not checked, and their local `system_id` values are declared as SEAD IDs. Leaving out the `tbl_genera` mapping does this to `taxa_tree_master.genus_id`. A skipped sheet appears only in the log, and a missing sheet is not detected. The planning work did not test the ingester's check against the target database, and such a check cannot show that an existing ID names the intended row.
- **Data can be left out.** A skipped sheet or ignored column appears only in a logged warning. For example, the header `dataset name` drops the column. If every row has a public ID, an empty `dataset_name` is then added, so conformance validation does not report it. A misnamed reference column is not checked. The corrected example workbook has no such sheet or column.
- **Model versions.** The command checks with the repository model, while the created project uses the deployment's shared copy. The local shared copy is much older. An older copy changes validation results and can lack entities that the declarations name.
- **Value types.** Core loads integer columns with nulls as decimal numbers, and date columns as text without a time of day. ID values stay numerically equal. A date cell in a text column is stored with its time, such as `2024-11-05 00:00:00`, which can look different from Excel.
- **Draft proposal.** A review change to a design rule or `P-AC-*` criterion means updating the phase plan and this plan first.
- **Local workbooks.** `V-5` and `V-6` depend on files outside Git. A changed file changes the expected counts.
