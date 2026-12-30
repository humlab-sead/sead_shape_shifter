# Target Models

This folder contains target model specification files for the SEAD database.
This README is the authoritative record of the standard target model's current
completeness state. Counts last verified 2026-12-30 against the source declared by the
target-model completeness investigation (`docs/investigations/sead-target-model-completeness/`,
now closed; see its `findings.md` for how the investigation resolved).

`sead_standard_model.yml` (version 2.14.9) is the shared standard target model.
`sead_superset_model.yml` is a symlink to it, so both names resolve to one file.

## Current status (verified 2026-12-30)

Measured against the declared source of truth below:

| Measure | Value |
|---|---|
| Model entities | 142 (141 declare a `target_table`; `abundance_element_group` declares none) |
| Source-of-truth tables (effective surface) | 141 |
| Mapped by a model entity | 141 |
| Unmapped (candidate gaps) | 0 |
| Model `target_table` values absent from the source | 0 |

### Source of truth

`docs/sead/columns.csv` — a run of `docs/sead/columns.sql` against `sead_staging`,
declared the source of truth by the maintainer on 2026-11-10. Refresh it with
`make sead-schema`, which also regenerates `docs/sead/SCHEMA.md`; see
[docs/sead/README.md](../../docs/sead/README.md). The investigation's copy in
`docs/investigations/sead-target-model-completeness/` is the dated snapshot behind its
findings. Earlier surfaces (the `docs/sead/01_tables.sql` dump, the 136-table filtered
import snapshot) are historical context only.

### Exclusions from the completeness surface

- Tables dropped by the export query filters (`tbl_aggregate*`, `tbl_mcr%`,
  `tbl_tephra%`, `tbl_isotope%`, `tbl_updates_log`) are pending deprecation or
  unused: tables of no interest to the standard target model, never counted as gaps.
- Tables ending in `images` and tables ending in `colours` other than
  `tbl_colours` and `tbl_sample_colours` are excluded. The four excluded image
  tables in the export are `tbl_sample_group_images`, `tbl_sample_images`,
  `tbl_site_images`, and `tbl_taxa_images`. The `colour` and `sample_colour`
  entities and their tables are included in coverage (decision 2026-12-30).
- 13 more tables are excluded by decision (2026-12-25): the two submission
  metadata tables, which Shape Shifter is not allowed to ingest; six reference and
  taxonomy tables whose future use is undecided; and five ceramics and dendro
  tables that will most likely be deprecated. `EXCLUDED_TABLES` in
  [verify_model_change.py](../../.agents/skills/add-target-model-entity/scripts/verify_model_change.py)
  lists them.

### Stricter nullability rules

`sample_group_description.sample_group_id` and `sample_group_reference.sample_group_id`
are required and non-nullable in the model, although `docs/sead/columns.csv` lists
both database columns as nullable. The `sample_group_description` foreign-key
declaration remains optional; the column requirement is separate.

### Dataset project requirements

The `dataset` columns and foreign keys for `method`, `master_dataset`, and
`project` are optional; the SEAD columns allow null. `method` and
`master_dataset` are not required in every project. The dataset's `submission`
and `data_type` columns and foreign keys remain required, as does the
`submission` entity.

The proposed conditional `site` to `location` bridge is not implemented;
[#1099](https://github.com/humlab-sead/sead_shape_shifter/issues/1099) tracks
that work. The current model still requires `site_location` and the bridge link.

### Conditional foreign keys

The following foreign keys require resolved target IDs for newly inserted owner rows:

- `feature` to `feature_type`; `ecocode_group` to `ecocode_system`; and
  `ecocode_definition` to `ecocode_group`.
- `coordinate_method_dimension` to `method` and `dimension`; `value_class` to
  `method` and `value_type`; and `colour` and `horizon` to `method`.
- `rdb_system` to `citation` and `location`.

Matched rows and accepted updates do not activate these requirements, although
supplied values are still validated. Projects matching on a unique set that uses
one of these columns may still need its value. `citation` is optional for projects,
but remains required by relationships such as `sample_group_reference` to
`citation`. `location` is required in every project. The `value_qualifier_symbol`
to `value_qualifier` change is deferred to
[#1098](https://github.com/humlab-sead/sead_shape_shifter/issues/1098).

### Column types

`chronology.date_prepared` is a `date` in the model, although the database column
is a timestamp; the time of day is not recorded. A `uuid` model type describes
the target column, but the data and curation validators do not check UUID format.

### Database-generated columns

`analysis_entity_age.age_range` and `dendro_date.age_range` are omitted from
the model because SEAD generates them. The ingester skips them if a project
supplies them. SEAD generates the dendro range from `age_older` and `age_younger`.

### Known model gaps and project-configuration follow-up (verified 2026-11-12)

- The model now represents the optional `site` to `site_type` relationship through
  the `site_site_type` entity mapped to `tbl_site_site_types`. Some project
  configurations, including arbodat-rebecka, still declare `site.site_type_id`
  directly; this model-only update did not migrate those configurations.
- `site` also omits the `site_uuid` and `site_location_accuracy` columns that
  `tbl_sites` declares. Neither is an FK; both are unmodelled columns.
- As of 2026-12-30, six FKs imply a column absent from the target table: five analysis-value/range
  entities reference `value_qualifier_symbol`, but their real FK column is the text
  `qualifier` / `low_qualifier` / `high_qualifier` (referencing
  `tbl_value_qualifier_symbols.symbol`); `value_qualifier_symbol` → `value_qualifier`
  has the real column `cardinal_qualifier_id`.
- No automated check compares the model to the schema source. The
  coverage-boundary proposal (issue #532, `scripts/target_model_coverage.py`) is
  not implemented.

### Foreign-key consistency (verified 2026-11-10)

Every foreign key that `columns.csv` declares for a modelled table is present in
the model, and every FK column the model declares has a matching FK entity. The
2026-12-25 audit checked 141 modelled tables and reported zero foreign-key problems.
The 2026-11-10 pass resolved ten dangling references: it added the missing
`property_type_group` and `site_preservation_status` entities, added the
`site.site_preservation_status_id`, `method.unit_id`, `dataset.updated_dataset_id`,
`property_type.property_type_group_id`, `dating_material.geochron_id` and
`dating_material.taxon_id` columns, and declared the missing FKs to `unit`,
`contact`, `citation`, `geochronology` and `taxa`. Re-run the audit after adding
entities: it compares `columns.csv` FK rows against the model's `foreign_keys`
declarations.

## Documents in this folder

| File | Purpose | Status |
|---|---|---|
| `sead_standard_model.yml` | The standard target model | Current |
| `sead_superset_model.yml` | Symlink to the standard model | Current |
| `sead_taxa_tree_model.yml` | Taxa sub-model, version 1.2.1 (17 entities copied from the standard model) | Current |

The review notes, gap triage, and conditional-FK inventory moved on 2026-11-12 to
[docs/proposals/TARGET_MODEL_PROJECT_REQUIREMENTS/archive/](../../docs/proposals/TARGET_MODEL_PROJECT_REQUIREMENTS/archive/).
Open model and Shape Shifter work is now tracked by
[Target Model Project Requirements](../../docs/proposals/TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md);
the current coverage state is recorded in
[TARGET_MODEL_COVERAGE_REVIEW.md](../../docs/proposals/TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md).