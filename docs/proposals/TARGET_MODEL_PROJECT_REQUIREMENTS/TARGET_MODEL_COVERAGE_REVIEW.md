# Target Model Coverage Review

## Status

- Closed review record, frozen 2026-11-12.
- Scope: the coverage and completeness state of `resources/target_models/sead_standard_model.yml` (version 2.10.0), and the close-out of the three earlier target-model working documents.
- Companion to the [Target Model Project Requirements](TARGET_MODEL_PROJECT_REQUIREMENTS.md) proposal, which now carries the remaining decisions.
- A new staging ID-generator audit was recorded on 2026-12-30; the earlier coverage snapshot remains unchanged.

This document replaces three working documents that were closed on 2026-11-12. It records what they established and where the remaining work went. It is a snapshot, not a live tracker; refresh it only when a fresh measurement is taken.

## Closed documents

| Closed document | What it held | Remaining work now tracked in |
|---|---|---|
| [TARGET_MODEL_REVIEW.md](archive/TARGET_MODEL_REVIEW.md) | Entity-by-entity review, aggregate-child inventory, root-row rules, deployed ID-generator audit | Proposal sections "Complete the standard model" and "Support the model in Shape Shifter" |
| [TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md](archive/TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md) | Gap triage for tables with no model entity | Proposal section "Complete the standard model" |
| [TARGET_MODEL_CONDITIONAL_CANDIDATES.md](archive/TARGET_MODEL_CONDITIONAL_CANDIDATES.md) | Inventory of 98 conditional-FK candidates, with a 12-pair recommendation | Proposal sections "Complete the standard model" and "Support the model in Shape Shifter" |

The archived copies keep their original findings. Their open items are not restated in full here; the proposal owns them now.

## Coverage snapshot (2026-11-12)

The counts below were measured again on 2026-11-26 against `docs/sead/columns.csv`, after `dendro_date` and `dendro_lookup` were added. Other findings keep their 2026-11-12 basis, except where either entity is named.

Measured against the declared source of truth, `docs/investigations/sead-target-model-completeness/columns.csv`, exported from `sead_staging`.

| Measure | Value |
|---|---|
| Model entities | 138 (137 declare a `target_table`) |
| Effective source tables | 150 (156 exported, minus 6 `%colours` / `%images` exclusions) |
| Mapped by a model entity | 135 |
| Unmapped | 15 |
| Model `target_table` values absent from the source | 0 |
| Duplicate model `target_table` values | 0 |
| Target-model specification validation | 0 issues |
| Foreign-key audit across 137 modelled tables | 0 problems |

## What remains unmapped

Fifteen source tables have no model entity. All Tier 1 and Tier 2 tables are modelled; the rest are reference and subsystem tables that need an inclusion decision.

- Taxonomy and reference: `tbl_imported_taxa_replacements`, `tbl_temperatures`, `tbl_text_biology`, `tbl_text_distribution`, `tbl_text_identification_keys`, `tbl_years_types`.
- Vocabulary-context bridges: `tbl_sample_description_sample_group_contexts`, `tbl_sample_group_description_type_sampling_contexts`, `tbl_sample_location_type_sampling_contexts`.
- Subsystem tables: `tbl_ceramics`, `tbl_ceramics_lookup`, `tbl_ceramics_measurements`, `tbl_dendro`, `tbl_dendro_date_notes`, `tbl_image_types`.

`dendro_date.season_id` has no foreign key because `columns.csv` declares no foreign key for it on `tbl_dendro_dates`.

## Model-to-source differences

These are comparisons, not automatic defects. Column `required` is a project requirement, while nullability is a target-schema property; the two are decided separately.

- Every column of a modelled table is listed by its entity since version 2.12.2 (2026-12-20). `tests/target_model/test_sead_model_schema_reference.py` checks this, because the Change Request Ingester does not write unlisted columns. At the 2026-11-12 review, 17 columns across 15 entities were missing, most of them UUID columns.
- One model column is absent from its source table: `site_location.site_location_id`, the model's generated bridge key.
- 7 declared type differences: `analysis_entity_age.age_range` and `dendro_date.age_range` (`int4range` as `string`), `chronology.date_prepared` (timestamp as `date`), and four UUID columns typed `string`.
- 47 nullability differences, split between model-stricter and model-looser.
- 7 foreign keys imply a column that does not exist in the target table: six analysis-value/range entities reference `value_qualifier_symbol` through text columns `qualifier` / `low_qualifier` / `high_qualifier`, and `value_qualifier_symbol` → `value_qualifier` has the real column `cardinal_qualifier_id`.

## Shape Shifter support state

Verified in the current source, not assumed.

- Conditional foreign keys cannot declare `via`. `src/target_model/spec_validator.py` reports `CONDITIONAL_FOREIGN_KEY_VIA_UNSUPPORTED`, so the closest semantic case, `site` → `location` via `site_location`, cannot use the conditional feature.
- `ColumnSpec` in `src/target_model/models.py` has no `default` field, so the model cannot express a target-table default.
- No coverage command exists. `scripts/target_model_coverage.py` from the [coverage-boundary proposal](../SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) is not implemented, so these counts are a manual measurement.
- The model's `target_table` values are unqualified. `sead_staging` exposes the same table names in `public` and `clearing_house`, so an unscoped audit cannot resolve them.
- The 2026-10-17 generator audit covered 39 supported children and reported `value_type_item` as unsupported with no ID generator. A [new audit](#staging-id-generator-audit-2026-12-30) supersedes that result for the staging `public` schema.
- The Change Request Ingester derives `required_fk_columns` from column `required` flags in `ingesters/sead_change_request/target_projection.py`, so relaxing a column's `required` also removes it from the unconditional required-column check.

## Verification basis

- Counts and comparisons: the closed [completeness investigation](../../investigations/sead-target-model-completeness/findings.md) and `resources/target_models/README.md`.
- Foreign-key audit and generator status: the archived [TARGET_MODEL_REVIEW.md](archive/TARGET_MODEL_REVIEW.md), sections "Foreign-key consistency" and "Deployed ID generators".
- Feature restrictions: read from `src/target_model/spec_validator.py`, `src/target_model/models.py`, and `ingesters/sead_change_request/target_projection.py`.
- Not verified in this snapshot: target-table defaults, unique constraints, sequences, and triggers. `columns.csv` does not report them.

## Staging ID-generator audit (2026-12-30)

The audit checked model version 2.14.7 against `sead_staging` as `sead_ro`, restricted to schema `public`. The session used `default_transaction_read_only=on`; it did not call `nextval` or write to the database. The command exited 0:

```bash
PGCONNECT_TIMEOUT=8 .venv/bin/python -m scripts.target_model.review_staging_id_generators \
  resources/target_models/sead_standard_model.yml \
  --schema public --host 127.0.0.1 --port 9033 --dbname sead_staging --user sead_ro --json
```

All 59 aggregate children returned `supported`. Each ID column has a `nextval` default using its owned sequence; the sequence has a positive increment, does not cycle, and uses `CACHE 1`. None of the tables has an enabled INSERT trigger reported by the audit. The status covers these generator checks, not other deployment prerequisites or other databases.

`value_type_item` now uses `public.tbl_value_type_items_value_type_item_id_seq`; its earlier `missing_id_generator` result no longer applies to this staging schema.

| Entity | Qualified relation | Status | Reason |
|---|---|---|---|
| `abundance` | `public.tbl_abundances` | supported | serial; generator checks pass |
| `abundance_modification` | `public.tbl_abundance_modifications` | supported | serial; generator checks pass |
| `abundance_property` | `public.tbl_abundance_properties` | supported | serial; generator checks pass |
| `analysis_boolean_value` | `public.tbl_analysis_boolean_values` | supported | serial; generator checks pass |
| `analysis_categorical_value` | `public.tbl_analysis_categorical_values` | supported | serial; generator checks pass |
| `analysis_dating_range` | `public.tbl_analysis_dating_ranges` | supported | serial; generator checks pass |
| `analysis_entity` | `public.tbl_analysis_entities` | supported | serial; generator checks pass |
| `analysis_entity_age` | `public.tbl_analysis_entity_ages` | supported | serial; generator checks pass |
| `analysis_entity_dimension` | `public.tbl_analysis_entity_dimensions` | supported | serial; generator checks pass |
| `analysis_entity_prep_method` | `public.tbl_analysis_entity_prep_methods` | supported | serial; generator checks pass |
| `analysis_identifier` | `public.tbl_analysis_identifiers` | supported | serial; generator checks pass |
| `analysis_integer_range` | `public.tbl_analysis_integer_ranges` | supported | serial; generator checks pass |
| `analysis_integer_value` | `public.tbl_analysis_integer_values` | supported | serial; generator checks pass |
| `analysis_note` | `public.tbl_analysis_notes` | supported | serial; generator checks pass |
| `analysis_numerical_range` | `public.tbl_analysis_numerical_ranges` | supported | serial; generator checks pass |
| `analysis_numerical_value` | `public.tbl_analysis_numerical_values` | supported | serial; generator checks pass |
| `analysis_taxon_count` | `public.tbl_analysis_taxon_counts` | supported | serial; generator checks pass |
| `analysis_value` | `public.tbl_analysis_values` | supported | serial; generator checks pass |
| `analysis_value_dimension` | `public.tbl_analysis_value_dimensions` | supported | serial; generator checks pass |
| `dataset_method` | `public.tbl_dataset_methods` | supported | serial; generator checks pass |
| `dataset_submission` | `public.tbl_dataset_submissions` | supported | serial; generator checks pass |
| `dendro_date` | `public.tbl_dendro_dates` | supported | serial; generator checks pass |
| `ecocode` | `public.tbl_ecocodes` | supported | serial; generator checks pass |
| `feature_property` | `public.tbl_feature_properties` | supported | serial; generator checks pass |
| `geochron_reference` | `public.tbl_geochron_refs` | supported | serial; generator checks pass |
| `geochronology` | `public.tbl_geochronology` | supported | serial; generator checks pass |
| `lithology` | `public.tbl_lithology` | supported | serial; generator checks pass |
| `measured_value` | `public.tbl_measured_values` | supported | serial; generator checks pass |
| `measured_value_dimension` | `public.tbl_measured_value_dimensions` | supported | serial; generator checks pass |
| `rdb` | `public.tbl_rdb` | supported | serial; generator checks pass |
| `rdb_code` | `public.tbl_rdb_codes` | supported | serial; generator checks pass |
| `relative_age_reference` | `public.tbl_relative_age_refs` | supported | serial; generator checks pass |
| `relative_dating` | `public.tbl_relative_dates` | supported | serial; generator checks pass |
| `sample_alt_ref` | `public.tbl_sample_alt_refs` | supported | serial; generator checks pass |
| `sample_colour` | `public.tbl_sample_colours` | supported | serial; generator checks pass |
| `sample_coordinate` | `public.tbl_sample_coordinates` | supported | serial; generator checks pass |
| `sample_description` | `public.tbl_sample_descriptions` | supported | serial; generator checks pass |
| `sample_dimension` | `public.tbl_sample_dimensions` | supported | serial; generator checks pass |
| `sample_group_coordinate` | `public.tbl_sample_group_coordinates` | supported | serial; generator checks pass |
| `sample_group_description` | `public.tbl_sample_group_descriptions` | supported | serial; generator checks pass |
| `sample_group_dimension` | `public.tbl_sample_group_dimensions` | supported | serial; generator checks pass |
| `sample_group_note` | `public.tbl_sample_group_notes` | supported | serial; generator checks pass |
| `sample_group_reference` | `public.tbl_sample_group_references` | supported | serial; generator checks pass |
| `sample_horizon` | `public.tbl_sample_horizons` | supported | serial; generator checks pass |
| `sample_location` | `public.tbl_sample_locations` | supported | serial; generator checks pass |
| `sample_note` | `public.tbl_sample_notes` | supported | serial; generator checks pass |
| `site_natgridref` | `public.tbl_site_natgridrefs` | supported | serial; generator checks pass |
| `site_other_record` | `public.tbl_site_other_records` | supported | serial; generator checks pass |
| `site_preservation_status` | `public.tbl_site_preservation_status` | supported | serial; generator checks pass |
| `site_property` | `public.tbl_site_properties` | supported | serial; generator checks pass |
| `species_association` | `public.tbl_species_associations` | supported | serial; generator checks pass |
| `taxa_common_names` | `public.tbl_taxa_common_names` | supported | serial; generator checks pass |
| `taxa_measured_attributes` | `public.tbl_taxa_measured_attributes` | supported | serial; generator checks pass |
| `taxa_reference_specimen` | `public.tbl_taxa_reference_specimens` | supported | serial; generator checks pass |
| `taxa_seasonality` | `public.tbl_taxa_seasonality` | supported | serial; generator checks pass |
| `taxa_synonyms` | `public.tbl_taxa_synonyms` | supported | serial; generator checks pass |
| `taxonomic_order` | `public.tbl_taxonomic_order` | supported | serial; generator checks pass |
| `taxonomy_note` | `public.tbl_taxonomy_notes` | supported | serial; generator checks pass |
| `value_type_item` | `public.tbl_value_type_items` | supported | serial; generator checks pass |
