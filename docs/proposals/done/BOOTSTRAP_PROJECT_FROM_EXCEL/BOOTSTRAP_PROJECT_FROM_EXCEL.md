# Bootstrap A Project From A Curated Excel Workbook

## Status

- **Implemented** (branch `bootstrap-project-from-excel`; merged in [PR #856](https://github.com/humlab-sead/sead_shape_shifter/pull/856)).
- Scope: a command-line tool that creates a project from a workbook with one sheet per table
- Goal: turn a curated, reconciled dataset into a project that loads and normalizes, without changing its identities
- Validation: both phases are complete; see the [Phase 2 implementation results](BOOTSTRAP_PROJECT_FROM_EXCEL_PHASE_2_TASK_PLAN.md#implementation-results).
- Remaining follow-up: the items under [Needed Before Ingestion](#needed-before-ingestion), including [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830).

## Summary

Add a command that turns each sheet of a curated workbook that matches a standard target model entity into a `fixed` entity with a Parquet sidecar file. Entity names and foreign keys come from that model. Other sheets are skipped and logged. The command keeps all identities. It creates no project only when it cannot create a loadable one, or would silently lose data or invent IDs. It logs other problems as warnings, to be resolved in the project.

This command bootstraps a project. It does not certify the data: the delivery stops at a project that loads and normalizes, for inspection and further work, and does not make the datasets ready for ingestion.

## Problem

Several curated datasets are waiting to be processed. Each is a workbook laid out like a Shape Shifter export: one sheet per table. They are already reconciled: a filled public ID names an existing SEAD row. Shape Shifter cannot create a project from them. The example, `data/living_trees_gothenburg_stockholm_20241219.xlsx`, would need about 25 entities and thousands of rows set up by hand.

Its data also has problems. Other pending workbooks have not been inspected.

- **Altered sheet names.** Most sheets are named after a SEAD table. Three need a mapping, shown under Options File.
- **Rows and identities.** `tbl_value_types` has 11 extra rows after three empty rows, repeats `system_id` values and uses 0. Some rows in `tbl_value_classes`, and all rows in `tbl_value_qualifiers`, have no `system_id`.
- **Foreign keys.** Six columns break the foreign key rule:

| Column                               | Values that match no `system_id` in the referenced sheet                 |
|--------------------------------------|--------------------------------------------------------------------------|
| `tbl_site_locations.location_id`     | 96 of 148 rows                                                           |
| `tbl_abundances.taxon_id`            | 1009 of 1384 rows (taxa 974, 2614, 3590 and 18083)                       |
| `tbl_dataset_submissions.contact_id` | 38 of 114 rows (contact 67)                                              |
| `tbl_value_classes.value_type_id`    | 1 of 24 rows (value type 11)                                             |
| `tbl_taxa_tree_master.genus_id`      | 1 of 3 rows (genus 764)                                                  |
| `tbl_analysis_values.value_class_id` | All 3878 rows; they match the public ID of rows that have no `system_id` |

These need fixing before ingestion, but only some prevent creating a project; see Errors And Warnings. Where a value is a SEAD ID, the fix is a row in the referenced sheet with that `system_id` and public ID.

## Scope

Creating a new project from one workbook, including the workbook checks. A successful change request is not required.

### Needed Before Ingestion

The following remain after this delivery. The list covers known blockers; no full change request was run.

- **Provider and submission tables.** The ingester builds `submission` and `data_provider` itself and rejects input tables with those names. How projects with these entities reach it is unresolved; see [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830).
- **Business keys.** The [User Guide](../../../USER_GUIDE.md) states that a run rejects tracked entities without keys. Some new rows also need an approval matched on `keys`. Both must be added after the project is created.
- **Existing rows.** Validation must stop requiring other values on rows that only map a `system_id` to a public ID.
- **Unlisted columns.** Resolved 2026-12-20 in [#829](https://github.com/humlab-sead/sead_shape_shifter/issues/829): the ingester does not write them and reports them in a warning, so they can stay in the workbook.
- **Project data.** Remaining validation errors must be resolved, including missing required tables and links.

## Non-Goals

- Updating an existing project, or adding an API or web interface.
- Loading sheets that do not match a target model entity.
- Reconciliation, SEAD database lookups, or repairing workbooks.
- Adding target model entities. Apart from `submission` and `data_provider`, the command creates no entity for a table missing from the workbook.
- Changing how required values are validated on existing SEAD rows. A row that only maps a `system_id` to a public ID may lack them. This needs a separate change.
- Changing change request ingester behaviour. Skipping unlisted columns is tracked in [#829](https://github.com/humlab-sead/sead_shape_shifter/issues/829).
- Deciding how a project's `data_provider` entity is used in change requests, including the rows it needs and how the ingester receives it. This is deferred to [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830).

## Proposed Design

### Command

Add a script under `scripts/project/`, with the conversion logic in `src/`. It takes the workbook, a new output directory, the project name and an optional YAML options file. The required options `--data-provider-code` and `--provider-schema` set `metadata.data_provider_code` and `metadata.provider_schema` in the new project. It writes `shapeshifter.yml`, which references the standard target model, and one `materialized/<entity>.parquet` file per entity. It never writes into a non-empty directory. It does not check that the two values are a registered pair. Project validation reports an unregistered pair.

The command runs every possible check before writing. If there is a blocking error, it prints all blocking errors, exits with a non-zero status and writes no project files. The error report can be saved and contains only those errors. Warnings are logged to standard error and are not part of the report.

### Errors And Warnings

A finding blocks the run only when the command cannot create a loadable project, or would silently lose data or invent IDs. Other findings are warnings: the project is created with the values unchanged. A warning gives all its details, including every affected row.

| Blocks the run | Reason |
|---|---|
| The workbook cannot be read, the options file is invalid, or it names a sheet that is not in the workbook | The input cannot be used as written |
| Two columns of a sheet have the same name, or two sheets have the same entity name or public ID name | A project cannot hold both |
| A matched target model entity has no usable public ID name | The entity cannot be created |
| A `system_id`, public ID or reference value is not an integer from -2^53 to 2^53 | The project would not load, or would load a rounded ID |
| A sheet with rows has no `system_id` column | Shape Shifter would number the rows itself |
| A sheet has no header row, has data without a header or after an empty row, or has a formula without a saved result | Data would be left out or loaded as empty |

| Logged as a warning | Later checks seen in a test |
|---|---|
| A blank, non-positive or repeated `system_id` in an existing column | Structural validation reports an error |
| A reference value that matches no `system_id` in a loaded sheet | For a declared link, data validation warns and lists the values, not the rows |
| A repeated public ID in a sheet | None found, so the warning may be its only report |

Skipped sheets and ignored columns are also logged as warnings. They leave data out on purpose, as described under Sheets and Rows, Columns And Identities.

### Sheets

A sheet is loaded if its name is an entity name or a table name in the target model. If the options file maps the sheet, the mapped name replaces the sheet name before this test. For the name that is tested, the first matching rule applies:

| The name is                | Entity name                         | Public ID name        |
|----------------------------|-------------------------------------|-----------------------|
| A target model entity name | That name                           | From the target model |
| A target model table name  | The entity with that `target_table` | From the target model |
| Neither                    | None: the sheet is skipped          | None                  |

A logged warning names each skipped sheet and the name that was tested, which helps catch altered sheet names and mistyped mappings. A mapped sheet is tested only by its mapped name. A skipped sheet is treated as absent: it is not checked, and no reference is matched against it.

### Options File

```yaml
sheets:                       # sheet name: target model table or entity name
  tbl_s_g_descriptions: tbl_sample_group_descriptions
  tbl_sample_description: tbl_sample_descriptions
  tbl_genera: tbl_taxa_tree_genera
ignore:
  columns:                    # exact, case-sensitive headers after trimming
    tbl_notes: [review_note]  # only this sheet
    wildcard: [review_note]   # every sheet; may be absent from any or all sheets
```

The options file maps sheet names, as written in the workbook, to target model table or entity names. An entry for a sheet that is not in the workbook blocks the run. `ignore.columns` lists exact, case-sensitive column names after header whitespace is trimmed. Each listed sheet and each column listed for that sheet must exist in the workbook; otherwise the run blocks. The reserved `wildcard` key applies its column names to every sheet. A wildcard column may be absent from any or all sheets, and names are not patterns.

A sheet named `wildcard` cannot be combined with the global `wildcard` option, because the two uses of that name would be ambiguous. `system_id`, a sheet's public ID, any column checked as a foreign key or public-ID reference, and any target-model required column cannot be ignored. An explicit ignore treats the column as absent: it is not written, and its values do not take part in column-level checks or make a row non-empty. Sheet-level checks still apply.

### Submission And Data Provider

If the workbook has no sheet for `submission` or `data_provider`, the command creates that entity from the target model. It is a `fixed` entity with the model's `public_id`, `system_id`, its non-generated columns and direct foreign key columns, and no rows. The command invents no values.

The command declares foreign keys for a created entity under the rules in Foreign Keys. For the foreign key check, a created entity is not in the workbook.

### Rows, Columns And Identities

- A sheet holds one header row and one block of data. Data after an empty row blocks the run. The error gives the row numbers, and other checks skip those rows.
- Leading and trailing whitespace is removed from each header. The result is the column name.
- Every column with a valid name is loaded, including columns the target model does not list, unless the options file explicitly ignores it. A valid name starts with a letter (ASCII or other Unicode letter) or `_`, and continues with letters, `_` or the digits 0-9. Names are case-sensitive.
- A column with any other header is ignored, and a logged warning names it. The command treats it as absent, so its values are not loaded or checked. A column without a header is skipped if empty and blocks the run otherwise.
- An explicitly ignored column is treated like a column with an invalid name. It is not written or checked, and data in it does not keep a row non-empty. Sheet-level checks, including data in a column without a header and data after an empty row, still apply. The command blocks if an ignored column is an identity, foreign key or public-ID reference column, or is marked required by the target model.
- Two loaded columns with the same name in a sheet block the run, even if one is empty. Explicitly ignored columns are absent from this check. Repeated headers include names that differ only in surrounding whitespace. The error gives the sheet, the header and the Excel column letters. The command reads headers from the worksheet cells, because pandas renames a repeated header, for example `name` to `name.1`.
- The command adds a missing public ID column, left empty. In a sheet where every row has a public ID, it also adds missing columns that the target model marks as required, except generated columns. These are left empty. In a sheet with any new row, it adds no required columns, so conformance validation reports missing and misnamed ones.
- Each row should have a unique, positive `system_id`. The command never assigns or changes one, so gaps and any order are kept. A sheet with rows but no `system_id` column blocks the run. Blank, non-positive and repeated values are logged.
- Supplied public IDs are kept, never inferred. A row with one exists in SEAD; a row without one is new.
- A non-blank public ID should appear only once in a sheet, because it names one SEAD row. A repeated one is logged with the sheet, the ID and the Excel row numbers.
- The command declares `column_types`. Identity and foreign key columns are nullable integers.
- A column that the target model types as text (`string`, `uuid` or `numrange`), and a mixed-type column, is loaded as text. Its values are not changed: each keeps its full content, including the time of a date cell. Because a Parquet column has one type, a number, date or boolean in such a column is stored as its text form. Blank cells, including cells with only whitespace, are empty.
- Another column that holds only dates is loaded as a date column, without the time of day.
- Identity or foreign key values that are not integers from -2^53 to 2^53, and formulas without a saved result, block the run. Loading would round a larger ID in a column with blank cells.
- `keys` is empty for every entity. Business keys serve reconciliation, which is already done.

### Foreign Keys

| Referenced entity   | Each non-null value should be               | Project declaration                                                                         |
|---------------------|---------------------------------------------|---------------------------------------------------------------------------------------------|
| In the workbook     | A `system_id` in the referenced sheet       | `foreign_keys` entry with `local_keys: [<target public ID>]` and `remote_keys: [system_id]` |
| Not in the workbook | A SEAD ID. The command does not look it up. | `foreign_key_value_sources.<target>: public_id`                                             |

**Check.** A value that matches only a public ID does not match. The check covers direct target model foreign keys and any other column named after another entity's public ID. An entity whose sheet was skipped is not in the workbook. Unmatched values do not block the run. For every unmatched value, without truncation, a warning gives the sheet, column, referenced sheet, Excel row numbers, and whether the value matches a public ID there. Reference values must be integers.

**Declarations.** Only direct target model foreign keys whose column is in the entity, including added columns, are declared. A link is also used when the referenced entity was created by the command and the referring entity was created too. Self-references, `via` relationships and other ID columns keep their values without a declaration. An ID column that neither rule covers, such as `tbl_sample_dimensions.symbol_id`, is not checked.

No `public_id` value source is declared for `submission`, `data_provider` or `submission_state`. The change request ingester creates these tables and sets `submission_id` on new datasets to a local ID. From the code, a `public_id` declaration would make it treat that ID as a SEAD ID.

**SEAD ID values.** A reference to an entity that is not in the workbook is treated as a SEAD ID without confirmation, also when its sheet was skipped. The project records each declared assumption under `foreign_key_value_sources`, where it can be reviewed and changed. Validation reports the check of those values against the target database as pending.

The command must check linked values itself: Core skips a link when the child already has the parent's public ID column. A test confirmed that the values then stay unchanged. Data validation does not check references that have no declared link.

## Alternatives Considered

- **Add rows, rewrite values or assign IDs to repair references.** Rejected: this changes curated data or hides mistakes.
- **Renumber `system_id` as 1, 2, 3 and update the references.** Rejected: Shape Shifter does not need consecutive values. Renumbering cannot tell which row a reference to a repeated value means.
- **Block every broken workbook rule.** Rejected: the command bootstraps a project, and later work and validation happen there.
- **Require confirmation for SEAD ID references, or block them when a sheet is skipped.** Rejected: it adds options and blocks runs, while the project file already records the assumption.
- **Declare a column with mixed local and SEAD IDs as `public_id`.** Rejected: new rows have no SEAD ID.
- **Load sheets that do not match the target model, with public ID names from the options file.** Rejected: only sheets that the model covers are loaded.
- **Automatically leave out columns the target model does not list.** Rejected: the model may omit valid workbook data, so columns are excluded only when the options file names them.
- **Use CSV sidecar files.** Rejected: unlike Parquet, they do not store column types.

## Risks And Tradeoffs

- **Data can be left out.** A skipped sheet, invalid-name column or explicitly ignored column is reported only in a logged warning. A header such as `dataset name` drops that column, and a required `dataset_name` may then be added empty. An explicit ignore cannot remove a required target-model column. Times of day are dropped from date columns.
- **A created project can hold broken identities and references.** Warnings do not block. Validation does not report every one: none was found for a repeated public ID, and unmatched references without a declared link are not checked. Keep the command's log.
- **Local IDs can be treated as SEAD IDs.** If a referenced sheet is missing, wrongly named or wrongly mapped, its local `system_id` values are declared as SEAD IDs. A skipped sheet appears in the log. A check against the target database cannot show that an existing ID names the intended row.
- **Wrong references can pass.** A mistyped value may match another `system_id` without a warning. SEAD IDs are not looked up.
- **Misnamed optional columns are not reported.** Conformance reports `qualifier_symbol` and `master_set_name` indirectly, because `symbol` and `master_name` are required. It does not report `tbl_sample_dimensions.symbol_id` (1365 values), which may be meant as `qualifier_id`. The command does not report it either.
- **A created project can look more finished than it is.** Validation errors are expected, and a change request is expected to fail until the items under Needed Before Ingestion are resolved. The example lacks required tables such as `method` and `sample_type`. Created `submission` and `data_provider` entities have no rows, and `dataset` gets no `submission_id` column. One target model check is also expected to warn about links to new rows, because it compares them with public IDs.
- **Circular links stop normalization.** For example, `site` and `site_preservation_status` can refer to each other. Cycle detection stops such a project until one link is removed or deferred.
- **The project is a snapshot.** Later workbook changes do not update it.

## Testing And Validation

- Unit tests with small workbooks for each rule, blocking error and warning, including exact column ignores, wildcard ignores, invalid ignore entries and findings in several tables at once.
- Round-trip tests that bootstrap, load and normalize, then compare values. Cover empty, text and mixed-type columns, skipped sheets, and a workbook exported by the `xlsx` dispatcher.
- Run the example before and after the curator corrects it.

## Acceptance Criteria

- `P-AC-1` Every sheet that matches a target model entity becomes a `fixed` entity with a Parquet sidecar file. Other sheets are skipped and logged. The only other entities created are a missing `submission` or `data_provider`. Every entity has empty `keys`.
- `P-AC-2` Without circular links, the project loads and normalizes with all `system_id`, public ID and foreign key values unchanged. Values in text and mixed-type columns keep their full content.
- `P-AC-3` Entity names, public ID names and their blocking errors follow Sheets, using mappings from the options file.
- `P-AC-4` Every column with a valid name is loaded unless explicitly listed under `ignore.columns`. Other named columns and explicitly ignored columns are not loaded and are logged. Column names are headers without surrounding whitespace. The only added columns in a sheet are a missing public ID column and, when every row has a public ID, missing non-generated required columns.
- `P-AC-5` A repeated column name, data without a header or after an empty row, a missing header row, a formula without a saved result, an identity or foreign key value that is not an integer from -2^53 to 2^53, and a missing `system_id` column in a sheet with rows block the run. Blank, non-positive and repeated `system_id` values and repeated public IDs are logged as warnings. The command assigns and changes no `system_id`.
- `P-AC-6` An unmatched reference to a loaded sheet is logged as a warning and does not block the run. References to entities that are not in the workbook are accepted as SEAD IDs.
- `P-AC-7` One run reports every detectable blocking error and logs every warning, including all foreign key details under Foreign Keys.
- `P-AC-8` Declarations follow Foreign Keys.
- `P-AC-9` A blocked run reports only blocking errors, exits with a non-zero status and writes no project files. No existing project is overwritten.
- `P-AC-10` A missing `submission` or `data_provider` is created as described under Submission And Data Provider, with no rows.
- `P-AC-11` The command requires `--data-provider-code` and `--provider-schema`, and writes their values to the project metadata. It does not check whether they are a registered pair.
- `P-AC-12` This delivery is complete when the criteria above are met and the corrected example workbook produces a project that satisfies `P-AC-2`. Validation errors may remain, and a successful change request is not required.
- `P-AC-13` `ignore.columns` accepts exact, case-sensitive column names under workbook sheet names and the reserved `wildcard` key. A missing named sheet or per-sheet column blocks the run; wildcard columns may be absent. The command blocks attempts to ignore an identity, foreign key, public-ID reference or target-model required column. Explicitly ignored columns are omitted from the project and column-level checks, while sheet-level checks still apply. A workbook sheet named `wildcard` cannot be combined with the global wildcard option.

## Final Recommendation

Add the bootstrap command. Block only what prevents a loadable project or would silently lose data or invent IDs, and log the rest. Load all curated data that the target model covers, without changing identities. Stop at a project that loads and normalizes, and handle the work needed before ingestion separately.
