# Target Model SEAD Backlog

**Status:** Active backlog for aligning the shared SEAD target model with the SEAD schema reference

**Last updated:** 2026-12-30

**Scope:** Gaps and differences between `resources/target_models/sead_standard_model.yml` and `docs/sead/columns.csv`, plus the remaining model metadata decisions and audits carried by the standard model

**Related:** [Target Model Project Requirements](../TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md) (project requirement rules and remaining Shape Shifter changes); [Report Target Model Coverage Against SEAD](../SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) (coverage CLI); [Target Model Coverage Review](../TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md) (2026-11-12 snapshot); closed inputs [TARGET_MODEL_REVIEW.md](../TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_REVIEW.md), [TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md](../TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md), and [TARGET_MODEL_CONDITIONAL_CANDIDATES.md](../TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_CONDITIONAL_CANDIDATES.md)

Each active item below is intended for its own GitHub issue. The `Tracking issue` line gives a suggested title; replace `TBD` with the number when the issue is created. When an item is complete, close its tracking issue with links to the merged pull request and validation, and remove its detailed entry from this backlog. These entries describe open work, not an approved phase plan.

## Current measurement (2026-12-30)

Coverage and specification validation were measured against `docs/sead/columns.csv` (158 `public` tables) and [sead_standard_model.yml](../../../resources/target_models/sead_standard_model.yml) (model version 2.14.9). The 2026-11-12 snapshot in the [coverage review](../TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md) is historical.

| Measure                                                                 | Value                                               |
|-------------------------------------------------------------------------|-----------------------------------------------------|
| Model entities / entities with `target_table`                           | 142 / 141 (`abundance_element_group` declares none) |
| Exported `public` source tables                                         | 158                                                 |
| Excluded tables (4 `%images`, 13 by name under TM-1)                    | 17                                                  |
| In-scope tables                                                         | 141                                                 |
| Mapped / unmapped                                                       | 141 / 0                                             |
| Model `target_table` values absent from source / duplicates             | 0 / 0                                               |
| Model targets on excluded tables                                        | 0                                                   |
| Target-model specification validation                                   | 0 issues                                            |
| Source columns omitted from the model                                   | 2 (database-generated age ranges; see TM-4)         |
| Model columns absent from their source table                            | 0                                                   |
| Type differences (compatible types matched)                             | 1 accepted difference (see TM-4)                   |
| Nullability differences                                                 | 2 accepted model-stricter differences              |
| Model foreign keys whose implied column is absent from the owning table | 6                                                   |
| Entities declaring `aggregate_parent`                                   | 59                                                  |

Measurement notes: table coverage and specification validation come from `.agents/skills/add-target-model-entity/scripts/verify_model_change.py --unmapped`; column and foreign-key comparisons compare the model to `docs/sead/columns.csv`. `docs/sead/columns.csv` does not report defaults, unique constraints, sequences, or triggers.

Model version 2.14.1 aligned the 43 explicit nullability differences with the same export. Version 2.14.3 adds the two accepted exceptions listed under TM-3; versions 2.14.4 and 2.14.5 omit the generated columns listed under TM-4; version 2.14.6 aligns `synonym_uuid` with its source type; version 2.14.7 removes the incorrect preservation-status contact foreign key; version 2.14.8 applies the TM-6 project-requirement decisions; and version 2.14.9 applies the unblocked TM-5 decisions. The other column and foreign-key comparisons remain the 2026-12-25 snapshot.

## How to read an item

- **Status:** Open means no part of the item is complete; Partial means the remaining scope is described in the item; Deferred means the work is postponed with a named condition.
- **Priority:** Early blocks reliable model validation or correctness; Next follows the related rule or schema decisions; Later waits for a project need.
- **Depends on:** an item or proposal decision that must come first.
- Acceptance criteria are observable checks for the remaining work.

## Summary

| ID | Item | Status | Priority | Depends on |
|---|---|---|---|---|
| TM-1 | Give the unmapped source tables an outcome | Complete | Early | — |
| TM-2 | Fix the 6 remaining foreign-key declarations that name missing columns | Deferred | Early | Proposal decision on local foreign-key columns and text-symbol references; tracked by [#1098](https://github.com/humlab-sead/sead_shape_shifter/issues/1098) |
| TM-3 | Decide the 43 nullability differences | Complete | Early | — |
| TM-4 | Decide the remaining type differences | Complete | Early | — |
| TM-5 | Apply the conditional foreign-key decisions | Complete | Next | `value_qualifier_symbol` pair deferred to [#1098](https://github.com/humlab-sead/sead_shape_shifter/issues/1098) |
| TM-6 | Resolve the remaining entity metadata decisions | Complete | Next | — |
| TM-7 | Refresh the deployment-time ID generator audit | Complete | Next | — |
| TM-8 | Retain `colour` and `sample_colour` and include them in coverage | Complete | Later | — |

## TM-1. Give the unmapped source tables an outcome

**Tracking issue:** `TBD` — "Target model: decide the unmapped SEAD tables" (labels: `target-model`)

**Remaining scope.** None. All 14 tables that were unmapped have an outcome (2026-12-25): 13 are deliberately excluded and `tbl_image_types` is modelled. `EXCLUDED_TABLES` in `verify_model_change.py` records the exclusions; add any further exclusion there. Remove this entry once the change is merged.

| Group | Tables | Outcome | Reason |
|---|---|---|---|
| Submission metadata | `tbl_submission_tracked_entities`, `tbl_tracked_entity_types` | Deliberately excluded | Shape Shifter is not allowed to ingest these tables. |
| Reference and taxonomy | `tbl_imported_taxa_replacements`, `tbl_temperatures`, `tbl_text_biology`, `tbl_text_distribution`, `tbl_text_identification_keys`, `tbl_years_types` | Deliberately excluded | Their future use is undecided. |
| Subsystem | `tbl_ceramics`, `tbl_ceramics_lookup`, `tbl_ceramics_measurements`, `tbl_dendro`, `tbl_dendro_date_notes` | Deliberately excluded | These tables will most likely be deprecated. |
| Subsystem | `tbl_image_types` | Modelled (`image_type`) | The table has no UUID column, so the entity declares `identity_tracking: derived` and has no SIMS identity. |

`tbl_dendro_dates` and `tbl_dendro_lookup` are mapped (`dendro_date`, `dendro_lookup`), and `tbl_property_type_groups` is mapped (`property_type_group`). The three vocabulary-context bridge tables are mapped since model version 2.13.0 (`sample_desc_type_context`, `sample_group_desc_type_context`, `sample_location_type_context`). The two submission metadata tables are present in the current `columns.csv` and were not in the 2026-11-12 snapshot.

**Acceptance criteria.**

- Every one of the 14 tables has exactly one recorded outcome.
- Modelled tables have entities whose columns, types, nullability, and foreign keys match `docs/sead/columns.csv` or have recorded accepted differences.
- The coverage measurement reflects the mapped count and the remaining deferred tables; no table remains in a triage list without a decision.

## TM-2. Fix the 6 remaining foreign-key declarations that name missing columns

**Tracking issue:** [#1098](https://github.com/humlab-sead/sead_shape_shifter/issues/1098) — "target-model: resolve foreign-key representation for TM-2"

**Status.** Deferred to #1098 pending decisions on local foreign-key columns and text-symbol references. This item does not block closure of this backlog.

**Qualifier relationships.** `tbl_value_qualifier_symbols.symbol` is unique. The analysis qualifier columns reference that text value, not `qualifier_symbol_id`. A `value_qualifier` groups symbols with the same meaning and provides their representative symbol in `tbl_value_qualifiers.symbol`. Each symbol row's `cardinal_qualifier_id` references `tbl_value_qualifiers.qualifier_id`, not a symbol-row ID.

**Completed (2026-12-30).** Model version 2.14.7 removes the `site_preservation_status` to `contact` foreign key; `assessment_author_contact_id` keeps `reference_entity: contact`.

**Remaining scope.** Six model foreign keys imply a local column, the target entity's `public_id`, that the owning table does not have:

| Entity | Target | Implied column | Source column(s) | Source target |
|---|---|---|---|---|
| `analysis_integer_value`   | `value_qualifier_symbol` | `qualifier_symbol_id` | `qualifier` (text)                       | `tbl_value_qualifier_symbols.symbol` |
| `analysis_numerical_value` | `value_qualifier_symbol` | `qualifier_symbol_id` | `qualifier` (text)                       | `tbl_value_qualifier_symbols.symbol` |
| `analysis_integer_range`   | `value_qualifier_symbol` | `qualifier_symbol_id` | `low_qualifier`, `high_qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `analysis_numerical_range` | `value_qualifier_symbol` | `qualifier_symbol_id` | `low_qualifier`, `high_qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `analysis_dating_range`    | `value_qualifier_symbol` | `qualifier_symbol_id` | `low_qualifier`, `high_qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `value_qualifier_symbol`   | `value_qualifier`        | `qualifier_id`        | `cardinal_qualifier_id` (integer)        | `tbl_value_qualifiers.qualifier_id`  |

**Design status.** The [Target Model Project Requirements proposal](../TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md) recommends the approach below, but the representations of text-key foreign keys and differently named ID-valued foreign keys have not been decided:

- Use the local `column` field for the ID-valued foreign key `value_qualifier_symbol.cardinal_qualifier_id` to `value_qualifier`.
- Remove the five analysis text-symbol foreign-key declarations; the columns stay listed and the database constraints stay in force. Update the foreign-key audit so a source foreign key on a non-`public_id` column is reported separately instead of as a missing entity foreign key.

Also decide the two self-referencing foreign keys that currently use the table's primary key because the format has no local column: `value_class.parent_id` and `dataset.updated_dataset_id`. With local column support, align them with the source columns or record why they keep the current form. `tests/target_model/test_sead_model_schema_reference.py` exempts them through `SELF_REFERENCING_ENTITIES`.

**Acceptance criteria.**

- No model foreign key implies a column absent from its owning table.
- `value_qualifier_symbol` to `value_qualifier` uses `cardinal_qualifier_id` or has a recorded decision; the analysis qualifier columns remain listed.
- `site_preservation_status` declares no foreign key to `contact` and keeps `reference_entity: contact` on `assessment_author_contact_id`.
- Structural validation and `tests/target_model` pass; the foreign-key audit reports no unrecorded mismatch.

## TM-3. Decide the 43 nullability differences

**Tracking issue:** `TBD` — "Target model: decide column nullability differences" (labels: `target-model`)

**Outcome.** Model version 2.14.1 aligns all 43 explicit `nullable` differences with `docs/sead/columns.csv`. All existing `required` declarations remain unchanged. The lists below describe the differences in version 2.14.0.

**Later decision (2026-12-30).** Model version 2.14.3 requires non-null `sample_group_id` values for `sample_group_description` and `sample_group_reference`, even though both database columns are nullable. The description column is now required in project configuration; the reference column was already required. Their foreign-key declarations are unchanged.

Model stricter (39; model `nullable: false` while the source allows null): `location_type.location_type`, `site.site_name`, `sample_group.site_id`, `sample_group_coordinate.sample_group_position`, `sample_group_note.note`, `sample_group_reference.sample_group_id`, `dimension.dimension_abbrev`, `value_type_item.name`, `sample_location_type.location_type`, `sample_location.location`, `dataset.method_id`, `submission.submission_state_id`, `analysis_entity.physical_sample_id`, `analysis_entity.dataset_id`, `analysis_boolean_value.value`, `analysis_integer_value.value`, `analysis_integer_range.low_value`, `analysis_integer_range.high_value`, `analysis_numerical_value.value`, `analysis_dating_range.low_value`, `analysis_dating_range.high_value`, `identification_level.identification_level_abbrev`, `identification_level.identification_level_name`, `ecocode_system.name`, `ecocode_group.ecocode_system_id`, `ecocode_group.name`, `ecocode_definition.ecocode_group_id`, `ecocode_definition.name`, `ecocode.ecocode_definition_id`, `ecocode.taxon_id`, `taxonomic_order.taxon_id`, `taxonomic_order.taxonomic_order_system_id`, `season_type.season_type`, `chronology.chronology_name`, `dating_uncertainty.uncertainty`, `dating_material.material_dated`, `site_preservation_status.site_id`, `data_type_group.data_type_group_name`, `data_type.data_type_name`.

Model looser (4; model `nullable: true` while the source column is `NOT NULL`): `sample_group_sampling_context.sort_order`, `value_qualifier.description`, `analysis_dating_range.age_type_id`, `data_type.data_type_group_id`.

For `sample_group.site_id` and `sample_group_reference.sample_group_id`, the project `required: true` declarations remain in place. The required foreign-key checks also remain in place.

**Acceptance criteria.**

- Every one of the 43 differences is corrected in the model or recorded as accepted with a reason.
- The `nullable` comparison against `docs/sead/columns.csv` lists only accepted differences.
- Structural validation and the target-model tests pass.

## TM-4. Decide the remaining type differences

**Tracking issue:** `TBD` — "Target model: decide column type differences" (labels: `target-model`)

**Decision (2026-12-30).** Removed `dendro_date.age_range` from the model because `sead_staging` generates it from `age_older` and `age_younger`; it is not a writable project column.

**Decision (2026-12-30).** Removed `analysis_entity_age.age_range` from the model because SEAD generates it; it is not a writable project column.

**Decisions (2026-12-30).** Changed `taxa_synonyms.synonym_uuid` to `uuid` to match the source. Kept `chronology.date_prepared` as `date`, although the source is `timestamp without time zone`, because the time of day is not recorded.

**Acceptance criteria.**

- Each type difference is corrected or accepted with a reason.
- The type comparison against `docs/sead/columns.csv` lists only accepted differences.
- Structural validation and the target-model tests pass.

## TM-5. Apply the conditional foreign-key decisions

**Tracking issue:** `TBD` — "Target model: apply the conditional foreign-key decisions" (labels: `target-model`)

**Decisions (2026-12-30).** Make each relationship below conditional on new rows of its owning entity. When the condition is active, every inserted row requires a resolved foreign-key value. Matched rows and accepted updates do not activate it. Model version 2.14.9 applies the 11 unblocked relationships; the remaining pair is deferred.

| Owner | Foreign-key target | Application |
|---|---|---|
| `feature` | `feature_type` | Applied |
| `ecocode_group` | `ecocode_system` | Applied |
| `ecocode_definition` | `ecocode_group` | Applied |
| `coordinate_method_dimension` | `dimension` | Applied |
| `value_class` | `value_type` | Applied |
| `coordinate_method_dimension` | `method` | Applied |
| `colour` | `method` | Applied |
| `value_class` | `method` | Applied |
| `horizon` | `method` | Applied |
| `rdb_system` | `citation` | Applied |
| `rdb_system` | `location` | Applied |
| `value_qualifier_symbol` | `value_qualifier` | Deferred to #1098 |

`citation` is optional at the entity level: projects without citations need not include it. Its other required foreign keys remain required. `location` remains required in every project, as decided under TM-6; making `rdb_system` → `location` conditional does not change that independent requirement. `method` is already optional at the entity level.

**Remaining scope.** Apply `value_qualifier_symbol` → `value_qualifier` after #1098 resolves how to represent `cardinal_qualifier_id`; that deferred implementation does not block closure of TM-5. The 11 applied FK columns retain their existing nullability without an unconditional project requirement. No other candidates from the closed [conditional-FK inventory](../TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_CONDITIONAL_CANDIDATES.md) are included.

`feature` and `rdb_system` default to `reconcile-exact` and can allocate locally approved rows. The other owners default to `lookup-only`, which blocks allocation in the normal reconciled-ID path; a supported project override can use `tracked` / `allocate` instead. Several FK columns also belong to model unique sets, so projects matching on those keys may still need the values even when the foreign key is conditional.

**Validation.** Specification validation and the foreign-key audit passed. The model, conformance, projection, direct-FK and planning tests passed, including new and existing rows and the effective identity defaults and overrides.

**Acceptance criteria.**

- The 11 unblocked pairs use `required_when` for new rows of their owner; the `value_qualifier_symbol` pair is explicitly deferred pending #1098.
- `citation` is optional at the entity level, `location` remains required, and unrelated foreign-key requirements remain unchanged.
- Structural validation, specification tests, and conformance baselines are updated and pass.

## TM-6. Resolve the remaining entity metadata decisions

**Tracking issue:** `TBD` — "Target model: settle remaining entity metadata" (labels: `target-model`)

**Decisions (2026-12-30).**

- `value_type_item` keeps the `classifier` role and `aggregate_parent: value_type` because each category belongs to a value type.
- `dataset` uses the `fact` role. Its explicit `identity_tracking: tracked` and `reconciliation: allocate` remain unchanged. The orphan-fact check now applies to `dataset`, and a link to `dataset` alone no longer counts as a path to a lookup.
- `sample_group_description.sample_group_id` and `sample_group_reference.sample_group_id` are required and non-nullable in the model, as recorded under TM-3.
- The `dataset` columns and foreign keys for `method`, `master_dataset`, and `project` are optional; the corresponding SEAD columns allow null. `method` and `master_dataset` are not required in every project. The `submission` and `data_type` columns and foreign keys remain required, as does the `submission` entity.
- `sample_group.site_id` and its `site` foreign key remain required; `sample_group_reference.sample_group_id` and its `sample_group` foreign key remain required. These relationships identify the site and sample group for the submitted rows.
- `site` and `location` remain required in every project. `location_type` remains optional, with its foreign key conditional on new `location` rows. `method_group` remains optional while `method_group_id` remains a required project column, so known group IDs can be supplied without the group entity.
- The `site` to `location` relationship should be conditional on new `site` rows, and `site_location` should be optional. Implementation and the dependent model changes are deferred to [#1099](https://github.com/humlab-sead/sead_shape_shifter/issues/1099); until then, both remain required in the model.

**Remaining scope.** None for the metadata decisions. The conditional bridge implementation is tracked separately in #1099.

All source UUID columns on modelled tables are now represented (as `public_uuid` or listed columns). The provider-UUID identity policy (which keys stay stable, conflict precedence, Business Key and SIMS representation) remains deferred from the archived review and is not a model-defect item.

**Acceptance criteria.**

- Each decision above is recorded with a reason, and the model metadata matches it except for the conditional bridge deferred to #1099.
- Structural validation and target-model tests pass.

## TM-7. Refresh the deployment-time ID generator audit

**Tracking issue:** `TBD` — "Target model: refresh the staging ID generator audit" (labels: `target-model`, `change-request-ingester`)

**Completed (2026-12-30).** The read-only audit checked all 59 aggregate children in model version 2.14.7 against `sead_staging`, schema `public`. All 59 have supported generators; the command and per-entity results are in the [coverage review](../TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md#staging-id-generator-audit-2026-12-30).

`value_type_item` now has a sequence-backed default and is supported by the generator audit. This supersedes its earlier `missing_id_generator` result for this staging schema. The 2026-10-17 audit covered 40 candidates: 39 supported and one unsupported.

**Remaining scope.** None for this audit. Its results describe this staging schema on the audit date, not other databases.

**Acceptance criteria.**

- Every aggregate child in the current model has a current audit row with a qualified relation, status, and reason, or an explicit exclusion.
- `value_type_item` is recorded as ineligible unless a generator is added.
- The audit command, schema argument, and date are recorded; the run uses a read-only session and performs no writes.

## TM-8. Retain `colour` and `sample_colour` and include them in coverage

**Tracking issue:** `TBD` — "Target model: decide colour and sample_colour entities" (labels: `target-model`)

**Decision (2026-12-30).** Keep `colour` and `sample_colour` in the standard model and include `tbl_colours` and `tbl_sample_colours` in coverage counts. Both tables are mapped. `image_type` (`tbl_image_types`) also remains modelled; every table that refers to it is an excluded `%images` table.

**Remaining scope.** None for this item. The proposed coverage CLI is not implemented; its expected counts are recorded in the [coverage proposal](../SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md).

**Acceptance criteria.**

- The decision to retain both entities and include their tables in coverage is recorded.
- The coverage verifier counts both tables as mapped and leaves no unexplained model targets on excluded tables.
