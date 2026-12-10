# How Sqitch Changes Give IDs To Tracked Rows

## Purpose

Lists which Sqitch changes in `sead_change_control` insert rows into tracked SEAD tables, and whether each change writes the IDs as fixed values (frozen) or takes them from a column default or sequence. It supports the [cutover plan](../SEAD_IDENTITY_CUTOVER.md) questions on which writers rely on the ID defaults that state S drops, and on whether builds from the plan give the same IDs.

Scan of `sead_change_control` on 2026-12-09, read-only. Tracked tables are the 75 tables of `tracked` or `reconciled` entities in the standard target model, as in the [backfill](../BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#entity-set-and-names).

## Scope

Covered: `adna`, `archaeobotany`, `bugs`, `ceramics`, `dendrochronology`, `general`, `isotope`, `mal` and `sead_model`, 108 changes in their `sqitch.plan` files.

Left out:

- `facet`: inserts only into the `facet` schema.
- `utility`: its inserts into tracked tables are inside the function `sead_utility.import_pending_results_chronologies`, which writes only when someone calls it. Check it with the other writers that are not change requests.
- `subsystem`: the Clearinghouse changes will be deprecated; the remaining change adds the `authority` schema.
- `sead_api`, `security`, `radiocarbon` and `sdf`: no data changes.

## Summary

| Class                                                      | Changes |
|------------------------------------------------------------|---------|
| No writes to tracked tables (DDL, views, empty changes)    | 50      |
| Frozen: explicit IDs, including 4 full-row copies          | 26      |
| Updates or deletes of existing rows only                   | 23      |
| Not frozen: ID from a column default or sequence           | 7       |
| Not frozen: writes inside a function that the change calls | 1       |
| Function definition only; nothing written at deploy        | 1       |

## Changes With IDs That Are Not Frozen

| Change | Tracked tables that get IDs from a default or sequence |
|---|---|
| `adna 20260201_DML_ADNA_ACCESSION_LINK` | `tbl_sample_group_description_types`, `tbl_sample_group_descriptions` |
| `archaeobotany 20200315_DML_ECOCODE_ADD_SYSTEM_4` | `tbl_ecocode_definitions`, `tbl_ecocode_groups` |
| `bugs 20190503_DML_METHOD_ADD_BUGS_METHODS` | `tbl_methods` |
| `bugs 20190503_DML_TAXA_ADD_SPECIES_ASSOC_TYPES` | `tbl_species_association_types` |
| `bugs 20190503_DML_DATINGLAB_ADD_UNKNOWN_LAB` | `tbl_dating_labs` |
| `bugs 20220916_DDL_RESULTS_CHRONOLOGY_LOOKUPS` | `tbl_methods`, `tbl_project_stages`, `tbl_project_types`, `tbl_projects` |
| `sead_model 20260212_DDL_PROPERTY_VALUE_TABLES` | `tbl_property_type_groups`, `tbl_property_types` |
| `sead_model 20260830_DML_SUBMISSION_MODEL_MIGRATE` | `tbl_submission_tasks`, inside `fn_migrate_submission_datasets`, which the change calls at the end. Providers and submissions get explicit IDs. |

These IDs are the same in every build only while the plan order does not change. They are also the changes that fail when the ID defaults are dropped.

## Findings

- Most explicit-ID changes leave UUIDs to the column default. Only the value types (`20240924_DML_MEASURED_VALUES_LOOKUPS`) and the Lund living trees datasets supply UUIDs.
- `20240924_DML_MEASURED_VALUES_LOOKUPS` gives qualifier symbol IDs with `row_number()` ordered by symbol. The IDs are repeatable, but they are not written in the file.
- Seven commit changes contain no inserts: the four `isotope` changes (Glykou and Strucke), which are placeholders for later Shape Shifter exports, `archaeobotany 20260901_DML_SUBMISSION_ARBODAT_PILOT_PROJECT_COMMIT`, and the `dendrochronology` changes for the Lund archaeological data and the GBG/STH living trees. Only the `isotope` files were read.
- Analysis value tables (`tbl_analysis_*_values`, `tbl_analysis_identifiers`, `tbl_analysis_notes`) are written with default IDs, but they are not tracked, so the backfill does not depend on them.

## What This Means For State S

The backfill takes S from a dump because a build from the plan is not known to give the same values each time. This scan narrows that reason.

- **IDs:** after [sead_change_control#486](https://github.com/humlab-sead/sead_change_control/issues/486) writes fixed IDs into the eight changes above, every tracked ID in the plan is written in the change files. A build from empty then gives the same tracked IDs whatever the plan order, and dropping the ID defaults breaks no change request in the plan.
- **UUIDs:** most changes still take UUIDs from the column default, so each build gets new values. This matters only if a database built after the backfill must match SIMS on existing rows.
- **Choice of S:** with #486 done, a fresh build is a real alternative to the dump of S, as long as the UUID question is settled one of two ways. Either the UUIDs of existing rows are adopted once and only new rows must match SIMS, or databases that must match SIMS are copies of the database the backfill read. With a fresh build, the open question about a starting point taken partway through the plan no longer applies.
- **Still unchecked:** functions that insert tracked rows when called, such as `sead_utility.import_pending_results_chronologies`, and writers outside `sead_change_control`.

## Method

A Python script read the change files as text. It did not connect to a database or run any SQL.

1. **Tracked tables.** The script read the standard target model and applied the defaults in `src/target_model/effective_identity.py`: `fact` means tracked, `lookup` and `classifier` mean reconciled, `bridge` means derived, and an aggregate parent means child. That gives the 75 tables of `tracked` or `reconciled` entities. It took each table's primary key and `*_uuid` columns from [docs/sead/columns.csv](../../../sead/columns.csv).
2. **Files of each change.** For each change in the `sqitch.plan` of the nine projects, it read `deploy/<change>.sql`, the SQL files, hooks and scripts in `deploy/<change>/`, and the `COPY` and `INSERT` header lines of compressed payloads, streamed with `zcat` without reading the data rows.
3. **Statements.** After removing comments, it recorded every `INSERT INTO`, `COPY` or `\copy`, `UPDATE ... SET` and `DELETE FROM`, with the target table and its column list. It noted whether each statement runs at deploy, including inside a `do $$` block, or only inside a `create function` body, which runs only when the function is called. It also noted `perform` and `call` statements, dynamic SQL (`execute`), sequence changes (`setval`, `sync_sequences`) and `\i` includes.
4. **Classes.** For an insert or copy into a tracked table:
   - the column list contains the ID column: explicit ID, frozen
   - there is no column list: every column is written, IDs included, frozen; this covers the full-row copies in `mal` and `SEAD_DATABASE_LOOKUPS`
   - the column list leaves out the ID column: the ID comes from the default or sequence, not frozen

   UUID columns were checked the same way. For example, `bugs:20190503_DML_TAXA_ADD_SPECIES_ASSOC_TYPES` inserts into `tbl_species_association_types (association_type_name, date_updated)` without `association_type_id`, so it is not frozen.
5. **Checks by hand.** Most changes named as data changes that came out with no tracked writes were opened; they are stubs, guards or views. The three `dendrochronology` data changes with no inserts were not opened. The inserts of several not-frozen changes, the bugs methods, the aDNA accession link, the property types and the submission tasks, were read to confirm how they get their IDs. So were the two changes that compute IDs: `row_number()` in the measured values lookups, and the submission migration.

## Limits

- It is a pattern match, not a SQL parser.
- Statements built as strings and run with `execute` are not inspected.
- An ID computed in a `select`, for example `max(id) + 1`, counts as explicit because the ID column is listed.
- Compressed payloads were checked only through their header lines.

## All Changes

| Project | Change | Class | Tracked tables written (ID mode) |
|---|---|---|---|
| adna | `20250108_DML_SUBMISSION_ADNA_PILOT_COMMIT` | Frozen: explicit IDs | tbl_alt_ref_types (explicit ID); tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_dataset_masters (explicit ID; UUID default); tbl_datasets (explicit ID; UUID default); tbl_locations (explicit ID); tbl_methods (explicit ID; UUID default); tbl_physical_samples (explicit ID); tbl_projects (explicit ID); tbl_record_types (explicit ID); tbl_sample_groups (explicit ID; UUID default); tbl_sites (explicit ID; UUID default); tbl_taxa_tree_families (explicit ID); tbl_taxa_tree_genera (explicit ID); tbl_taxa_tree_master (explicit ID); tbl_taxa_tree_orders (explicit ID); tbl_taxonomic_order_systems (explicit ID; UUID default); tbl_value_classes (explicit ID; UUID explicit); tbl_value_types (explicit ID; UUID explicit) |
| adna | `20250402_DML_ADNA_EXPLODE_ANALYSIS_VALUES` | No writes to tracked tables |  |
| adna | `20260201_DML_ADNA_ACCESSION_LINK` | **Not frozen: ID from default or sequence** | tbl_sample_group_description_types (ID from default/sequence); tbl_sample_group_descriptions (ID from default/sequence) |
| archaeobotany | `20180222_DML_BIBLIO_ADD_RECORD` | Frozen: explicit IDs | tbl_biblio (explicit ID; UUID default) |
| archaeobotany | `20200315_DML_ECOCODE_ADD_SYSTEM_4` | **Not frozen: ID from default or sequence** | tbl_ecocode_definitions (ID from default/sequence); tbl_ecocode_groups (ID from default/sequence); tbl_ecocode_systems (explicit ID; UUID default) |
| archaeobotany | `20191222_DML_DATASET_SUBMISSION_UPDATE` | Frozen: explicit IDs | tbl_dataset_submission_types (explicit ID) |
| archaeobotany | `20221206_DML_SITE_DESCRIPTION_HOGDAL_UPDATE` | Updates or deletes existing rows only | tbl_sites (update) |
| archaeobotany | `20260901_DML_SUBMISSION_ARBODAT_PILOT_PROJECT_COMMIT` | No writes to tracked tables |  |
| bugs | `20190503_DDL_BUGS_SETUP_SCHEMA` | No writes to tracked tables |  |
| bugs | `20190503_DDL_BUGS_ADD_TRANSLATIONS` | No writes to tracked tables |  |
| bugs | `20191221_DDL_UDF_BUGS_IMPORT_POST_APPLY` | Function definition only; nothing written at deploy | tbl_ecocode_definitions (update); tbl_ecocode_groups (update) |
| bugs | `20190503_DML_METHOD_ADD_BUGS_METHODS` | **Not frozen: ID from default or sequence** | tbl_methods (ID from default/sequence; UUID default) |
| bugs | `20190503_DML_TAXA_ADD_SPECIES_ASSOC_TYPES` | **Not frozen: ID from default or sequence** | tbl_species_association_types (ID from default/sequence); tbl_species_association_types (update) |
| bugs | `20190503_DML_DATINGLAB_ADD_UNKNOWN_LAB` | **Not frozen: ID from default or sequence** | tbl_dating_labs (ID from default/sequence) |
| bugs | `20191212_DML_UPDATE_SAMPLE_ALT_REFS` | Frozen: explicit IDs | tbl_alt_ref_types (explicit ID) |
| bugs | `20231211_DML_SUBMISSION_BUGS_20231219_COMMIT` | Frozen: explicit IDs | tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_datasets (explicit ID; UUID default); tbl_ecocode_definitions (explicit ID); tbl_ecocode_groups (explicit ID); tbl_locations (explicit ID); tbl_physical_samples (explicit ID); tbl_rdb_codes (explicit ID); tbl_rdb_systems (explicit ID; UUID default); tbl_relative_ages (explicit ID; UUID default); tbl_sample_groups (explicit ID; UUID default); tbl_site_other_records (explicit ID; UUID default); tbl_sites (explicit ID; UUID default); tbl_taxa_tree_authors (explicit ID); tbl_taxa_tree_families (explicit ID); tbl_taxa_tree_genera (explicit ID); tbl_taxa_tree_master (explicit ID) |
| bugs | `20220916_DDL_RESULTS_CHRONOLOGY_LOOKUPS` | **Not frozen: ID from default or sequence** | tbl_methods (ID from default/sequence; UUID default); tbl_project_stages (ID from default/sequence); tbl_project_types (ID from default/sequence); tbl_projects (ID from default/sequence) |
| bugs | `20220916_DDL_RESULTS_CHRONOLOGY` | No writes to tracked tables |  |
| bugs | `20200422_DML_UPDATE_BUGS_REFERENCES_YEAR` | Updates or deletes existing rows only | tbl_biblio (update) |
| bugs | `20200316_DDL_BUGS_ECOCODE_GEOJSON` | No writes to tracked tables |  |
| bugs | `20240602_DML_RRB_KOCH_UPDATE` | Updates or deletes existing rows only | tbl_ecocode_definitions (update) |
| bugs | `20261030_DML_REALIGN_BUGS_SITE_IDS` | No writes to tracked tables |  |
| ceramics | `20191213_DDL_CERAMICS_MODEL` | No writes to tracked tables |  |
| ceramics | `20191213_DML_CERAMICS_LOOKUP` | Frozen: explicit IDs | tbl_alt_ref_types (explicit ID); tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_dataset_masters (explicit ID; UUID default); tbl_dimensions (explicit ID); tbl_feature_types (explicit ID); tbl_locations (explicit ID); tbl_methods (explicit ID; UUID default); tbl_relative_ages (explicit ID; UUID default); tbl_sample_group_description_types (explicit ID); tbl_sample_types (explicit ID); tbl_units (explicit ID) |
| ceramics | `20200109_DML_SUBMISSION_CERAMICS_COMMIT` | Frozen: explicit IDs | tbl_datasets (explicit ID; UUID default); tbl_features (explicit ID); tbl_physical_samples (explicit ID); tbl_sample_group_descriptions (explicit ID); tbl_sample_groups (explicit ID; UUID default); tbl_sites (explicit ID; UUID default) |
| ceramics | `20221205_DML_CERAMICS_METHOD_ID_UPDATE` | No writes to tracked tables |  |
| ceramics | `20221206_DML_QUALITY_CONTROL_DATASETS_CERAMICS_UPDATES` | Updates or deletes existing rows only | tbl_datasets (update) |
| dendrochronology | `20231120_DML_DENDRO_MODEL` | No writes to tracked tables |  |
| dendrochronology | `20191213_DML_DENDRO_LOOKUP` | Frozen: explicit IDs | tbl_age_types (explicit ID); tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_data_type_groups (explicit ID); tbl_data_types (explicit ID); tbl_dataset_masters (explicit ID; UUID default); tbl_dendro_lookup (explicit ID); tbl_feature_types (explicit ID); tbl_locations (explicit ID); tbl_project_stages (explicit ID); tbl_project_types (explicit ID); tbl_sample_description_types (explicit ID); tbl_sample_group_description_types (explicit ID); tbl_sample_group_sampling_contexts (explicit ID); tbl_sample_location_types (explicit ID); tbl_taxa_tree_master (explicit ID) |
| dendrochronology | `20231120_DML_DENDRO_LOOKUP` | Frozen: explicit IDs | tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_dendro_lookup (explicit ID); tbl_locations (explicit ID); tbl_sample_types (explicit ID); tbl_seasons (explicit ID) |
| dendrochronology | `20221121_DML_DENDRO_ADD_ANALYSIS_METHODS` | No writes to tracked tables |  |
| dendrochronology | `20221121_DML_QSE_DENDRO_DATING` | No writes to tracked tables |  |
| dendrochronology | `20240119_DML_SUBMISSION_DENDROCHRONOLOGY_COMMIT` | Frozen: explicit IDs | tbl_datasets (explicit ID; UUID default); tbl_physical_samples (explicit ID); tbl_projects (explicit ID); tbl_sample_group_descriptions (explicit ID); tbl_sample_groups (explicit ID; UUID default); tbl_sites (explicit ID; UUID default) |
| dendrochronology | `20240530_DML_DENDRO_METHOD_UNIT` | Updates or deletes existing rows only | tbl_methods (update) |
| dendrochronology | `20241023_DML_NEW_DENDRO_LOOKUPS` | Frozen: explicit IDs | tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_dimensions (explicit ID); tbl_feature_types (explicit ID); tbl_locations (explicit ID); tbl_project_stages (explicit ID); tbl_sample_description_types (explicit ID); tbl_sample_group_description_types (explicit ID); tbl_sample_group_sampling_contexts (explicit ID); tbl_sites (explicit ID; UUID default); tbl_value_classes (explicit ID; UUID explicit); tbl_value_classes (update); tbl_value_types (explicit ID; UUID default) |
| dendrochronology | `20241031_DML_MIGRATE_DENDRO_SUBMISSION` | No writes to tracked tables |  |
| dendrochronology | `20241213_DML_SUBMISSION_LUND_LIVING_TREES_COMMIT` | Frozen: explicit IDs | tbl_dataset_submission_types (explicit ID); tbl_datasets (explicit ID; UUID explicit); tbl_dimensions (explicit ID); tbl_physical_samples (explicit ID); tbl_projects (explicit ID); tbl_sample_group_descriptions (explicit ID); tbl_sample_groups (explicit ID; UUID explicit); tbl_sample_location_types (explicit ID) |
| dendrochronology | `20250107_DML_SUBMISSION_LUND_ARCHAELOGICAL_DATA_20200630_COMMIT` | No writes to tracked tables |  |
| dendrochronology | `20260101_DML_SUBMISSION_GBG_STH_LIVING_TREES_COMMIT` | No writes to tracked tables |  |
| general | `20191014_DML_DATASET_NULL_MASTER_ID` | Updates or deletes existing rows only | tbl_datasets (update) |
| general | `20170911_DDL_ANALYSIS_ENTITY_ALTER_AGES_PRECISION` | No writes to tracked tables |  |
| general | `20190408_DDL_DATASET_CREATE_TABLE_DATASET_METHODS` | No writes to tracked tables |  |
| general | `20190408_DDL_ECOCODE_REFACTOR_MODEL` | No writes to tracked tables |  |
| general | `20170906_DDL_RELATIVE_DATES_ALTER_RELATION` | No writes to tracked tables |  |
| general | `20180601_DDL_SITE_ADD_LOCATION_ACCURACY` | No writes to tracked tables |  |
| general | `20180601_DDL_TAXA_DROP_VIEWS` | No writes to tracked tables |  |
| general | `20180601_DDL_DROP_RADIOCARBON_CALIBRATION` | No writes to tracked tables |  |
| general | `20180601_DDL_SITE_ALTER_TYPE` | No writes to tracked tables |  |
| general | `20190410_DDL_SAMPLE_CREATE_INDEX` | No writes to tracked tables |  |
| general | `20190410_DDL_TAXA_CREATE_VIEW_ALPHABETICALLY` | No writes to tracked tables |  |
| general | `20190410_DDL_COMMENTS_UPDATE_COMMENTS` | No writes to tracked tables |  |
| general | `20190410_DDL_RELATIVE_DATING_RENAME_COLUMN` | No writes to tracked tables |  |
| general | `20190411_DDL_ASSIGN_SEQUENCES` | No writes to tracked tables |  |
| general | `20190503_DDL_TAXA_ATTRIBUTE_TYPE_LENGTH` | No writes to tracked tables |  |
| general | `20170101_DDL_BIBLIO_REFACTOR_MODEL` | Updates or deletes existing rows only | tbl_biblio (update) |
| general | `20180607_DDL_SAMPLE_ALTER_TYPES` | No writes to tracked tables |  |
| general | `20180502_DML_METHOD_UPDATE_METHOD_TL` | Updates or deletes existing rows only | tbl_method_groups (update); tbl_methods (update) |
| general | `20120921_DML_RECORD_TYPE_UPDATE_PLANTS_POLLEN` | Updates or deletes existing rows only | tbl_record_types (update) |
| general | `20140417_DML_RELATIVE_AGE_ADD_DATA` | Frozen: explicit IDs | tbl_relative_age_types (explicit ID); tbl_relative_ages (explicit ID; UUID default) |
| general | `20131113_DML_SITE_UPDATE_LAT_LONG` | Updates or deletes existing rows only | tbl_sites (update) |
| general | `20170517_DML_DATATYPE_ADD_TYPES` | Frozen: explicit IDs | tbl_data_types (explicit ID) |
| general | `20120921_DML_DATATYPE_UPDATE_DESCRIPTION` | Updates or deletes existing rows only | tbl_data_types (update) |
| general | `20150522_DML_TAXA_ADD_GENERA_SPHAGNUM` | Frozen: explicit IDs | tbl_taxa_tree_families (explicit ID); tbl_taxa_tree_genera (explicit ID); tbl_taxa_tree_orders (explicit ID) |
| general | `20121220_DML_HORIZON_UPDATE_DESCRIPTION` | Updates or deletes existing rows only | tbl_horizons (update) |
| general | `20190513_DML_DATA_TYPE_ADD_TYPES_CALENDER_DATES` | Frozen: explicit IDs | tbl_data_types (explicit ID) |
| general | `20191212_DML_ADD_RECORD_TYPE` | Frozen: explicit IDs | tbl_methods (update); tbl_record_types (explicit ID) |
| general | `20191219_DML_METHODS_UPDATE` | Updates or deletes existing rows only | tbl_methods (update) |
| general | `20200115_DDL_TABLE_TEMPERATURES` | No writes to tracked tables |  |
| general | `20200203_DML_ADD_YEAR_TYPES` | No writes to tracked tables |  |
| general | `20200203_DML_METHOD_UPDATE` | Updates or deletes existing rows only | tbl_methods (update) |
| general | `20200219_DML_SITE_LOCATIONS_UPDATE` | No writes to tracked tables |  |
| general | `20241113_DDL_ADD_UNIQUE_CONSTRAINTS` | No writes to tracked tables |  |
| general | `20220923_DDL_DEPRECATE_CHRON_CONTROLS` | No writes to tracked tables |  |
| general | `20231129_DML_ADD_TAXONOMIC_ORDER_DYNTAXA` | Frozen: explicit IDs | tbl_taxonomic_order_systems (explicit ID; UUID default) |
| general | `20231129_DDL_MISSING_UNIQUE_CONSTRAINTS` | No writes to tracked tables |  |
| general | `20240327_DML_METHODS_MISSING_RECORD_TYPES` | Updates or deletes existing rows only | tbl_methods (update) |
| general | `20241028_DML_UPDATE_INCORRECT_COORDINATES` | Updates or deletes existing rows only | tbl_sites (update) |
| isotope | `20191213_DDL_ISOTOPE_MODEL` | No writes to tracked tables |  |
| isotope | `20191213_DML_ISOTOPE_LOOKUP` | Frozen: explicit IDs | tbl_biblio (explicit ID; UUID default); tbl_contacts (explicit ID); tbl_data_types (explicit ID); tbl_dataset_masters (explicit ID; UUID default); tbl_locations (explicit ID); tbl_project_stages (explicit ID); tbl_project_types (explicit ID); tbl_projects (explicit ID); tbl_sample_location_types (explicit ID) |
| isotope | `20260101_DML_SUBMISSION_GLYKOU_CARBON_COMMIT` | No writes to tracked tables |  |
| isotope | `20260101_DML_SUBMISSION_GLYKOU_RADIOCARBON_COMMIT` | No writes to tracked tables |  |
| isotope | `20260101_DML_SUBMISSION_GLYKOU_STRONTIUM_COMMIT` | No writes to tracked tables |  |
| isotope | `20260901_DML_STRUCKE_PILOT_PROJECT_COMMIT` | No writes to tracked tables |  |
| mal | `20100101_DML_SUBMISSION_MAL_000_LOOKUPS` | Frozen: explicit IDs (full-row copy) | tbl_abundance_elements (full row, IDs included); tbl_biblio (full row, IDs included; UUID col present); tbl_contacts (full row, IDs included); tbl_coordinate_method_dimensions (full row, IDs included); tbl_dataset_masters (full row, IDs included; UUID col present); tbl_dating_labs (full row, IDs included); tbl_dating_uncertainty (full row, IDs included); tbl_dimensions (full row, IDs included); tbl_features (full row, IDs included); tbl_horizons (full row, IDs included); tbl_identification_levels (full row, IDs included); tbl_method_groups (full row, IDs included); tbl_methods (full row, IDs included; UUID col present); tbl_sample_group_sampling_contexts (full row, IDs included); tbl_sites (explicit ID; UUID default) |
| mal | `20100101_DML_SUBMISSION_MAL_000_TAXA` | Frozen: explicit IDs (full-row copy) | tbl_taxa_tree_authors (full row, IDs included); tbl_taxa_tree_families (full row, IDs included); tbl_taxa_tree_genera (full row, IDs included); tbl_taxa_tree_master (full row, IDs included); tbl_taxa_tree_orders (full row, IDs included); tbl_taxonomic_order_systems (full row, IDs included; UUID col present) |
| mal | `20100101_DML_SUBMISSION_MAL_000_COMMIT` | Frozen: explicit IDs (full-row copy) | tbl_datasets (full row, IDs included; UUID col present); tbl_ecocode_definitions (full row, IDs included); tbl_ecocode_groups (full row, IDs included); tbl_ecocode_systems (full row, IDs included; UUID col present); tbl_physical_samples (full row, IDs included); tbl_relative_ages (full row, IDs included; UUID col present); tbl_sample_groups (full row, IDs included; UUID col present) |
| mal | `20200210_DML_MAL_QOS_UPDATE_01` | Updates or deletes existing rows only | tbl_locations (update); tbl_physical_samples (update); tbl_sites (update); tbl_taxa_tree_master (update) |
| mal | `20200422_DML_MAL_QOS_UPDATE_02` | Updates or deletes existing rows only | tbl_physical_samples (update); tbl_sample_groups (update); tbl_sites (update); tbl_taxa_tree_master (update) |
| mal | `20200422_DML_MAL_TAXA_SP_SPP_QOS_UPDATE` | Updates or deletes existing rows only | tbl_taxa_tree_master (delete); tbl_taxa_tree_master (update) |
| mal | `20221206_DML_QUALITY_CONTROL_DATASETS_UPDATES` | Updates or deletes existing rows only | tbl_datasets (update) |
| mal | `20221205_DML_QUALITY_CONTROL_BIBLIO_UPDATES` | Updates or deletes existing rows only | tbl_biblio (update) |
| mal | `20240601_DML_BIBLIO_EMPTY_YEARS` | Updates or deletes existing rows only | tbl_biblio (update) |
| mal | `20240602_DML_MAL_CONTACT_UPDATE` | Updates or deletes existing rows only | tbl_contacts (update); tbl_dataset_masters (update) |
| sead_model | `SEAD_DATABASE_MODEL` | No writes to tracked tables |  |
| sead_model | `SEAD_DATABASE_LOOKUPS` | Frozen: explicit IDs (full-row copy) | tbl_activity_types (full row, IDs included); tbl_alt_ref_types (full row, IDs included); tbl_contact_types (full row, IDs included); tbl_data_type_groups (full row, IDs included); tbl_data_types (full row, IDs included); tbl_dataset_submission_types (full row, IDs included); tbl_feature_types (full row, IDs included); tbl_languages (full row, IDs included); tbl_location_types (full row, IDs included); tbl_locations (full row, IDs included); tbl_modification_types (full row, IDs included); tbl_project_stages (full row, IDs included); tbl_project_types (full row, IDs included); tbl_record_types (full row, IDs included); tbl_relative_age_types (full row, IDs included); tbl_sample_description_types (full row, IDs included); tbl_sample_group_description_types (full row, IDs included); tbl_sample_types (full row, IDs included); tbl_season_types (full row, IDs included); tbl_seasons (full row, IDs included); tbl_species_association_types (full row, IDs included); tbl_units (full row, IDs included) |
| sead_model | `20240104_DDL_DATE_SUBMITTED_TYPE` | No writes to tracked tables |  |
| sead_model | `20240530_DDL_UDF_DROP_DEPRECATED_TABLES` | No writes to tracked tables |  |
| sead_model | `20240404_DDL_ADD_AGES_NUMRANGE` | No writes to tracked tables |  |
| sead_model | `20240924_DDL_MEASURED_VALUES_REFACTOR` | No writes to tracked tables |  |
| sead_model | `20240924_DML_MEASURED_VALUES_LOOKUPS` | Frozen: explicit IDs | tbl_value_qualifier_symbols (explicit ID; UUID default); tbl_value_qualifiers (explicit ID; UUID default); tbl_value_types (explicit ID; UUID explicit) |
| sead_model | `20240925_DDL_SAMPLE_DIMENSION_QUALIFIER` | No writes to tracked tables |  |
| sead_model | `20241025_DIMENSIONS_ALTER_TYPE` | No writes to tracked tables |  |
| sead_model | `20231123_DDL_BIBLIO_UUID` | No writes to tracked tables |  |
| sead_model | `20251120_DDL_SITE_TYPES` | Frozen: explicit IDs | tbl_site_type_groups (explicit ID); tbl_site_types (explicit ID) |
| sead_model | `20260212_DDL_PROPERTY_VALUE_TABLES` | **Not frozen: ID from default or sequence** | tbl_property_type_groups (ID from default/sequence); tbl_property_types (ID from default/sequence) |
| sead_model | `SEAD_MODEL_COMMENTS` | No writes to tracked tables |  |
| sead_model | `20260830_DDL_SUBMISSION_MODEL_REFACTOR` | Frozen: explicit IDs | tbl_submission_states (explicit ID); tbl_submission_task_types (explicit ID) |
| sead_model | `20260830_DML_SUBMISSION_MODEL_MIGRATE` | Not frozen: writes inside a function that the change calls | tbl_data_providers (explicit ID; UUID explicit); tbl_datasets (update); tbl_submission_tasks (ID from default/sequence); tbl_submissions (explicit ID; UUID default) |
