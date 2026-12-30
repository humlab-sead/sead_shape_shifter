# Target Model SEAD Backlog

**Status:** Active backlog for aligning the shared SEAD target model with the SEAD schema reference

**Last updated:** 2026-12-25

**Scope:** Gaps and differences between `resources/target_models/sead_standard_model.yml` and `docs/sead/columns.csv`, plus the remaining model metadata decisions and audits carried by the standard model

**Related:** [Target Model Project Requirements](TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md) (project requirement rules and remaining Shape Shifter changes); [Report Target Model Coverage Against SEAD](SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) (coverage CLI); [Target Model Coverage Review](TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md) (2026-11-12 snapshot); closed inputs [TARGET_MODEL_REVIEW.md](TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_REVIEW.md), [TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md](TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md), and [TARGET_MODEL_CONDITIONAL_CANDIDATES.md](TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_CONDITIONAL_CANDIDATES.md)

Each active item below is intended for its own GitHub issue. The `Tracking issue` line gives a suggested title; replace `TBD` with the number when the issue is created. When an item is complete, close its tracking issue with links to the merged pull request and validation, and remove its detailed entry from this backlog. These entries describe open work, not an approved phase plan.

## Current measurement (2026-12-25)

Measured against `docs/sead/columns.csv` (158 `public` tables) and [sead_standard_model.yml](../../resources/target_models/sead_standard_model.yml) (model version 2.14.0). The 2026-11-12 snapshot in the [coverage review](TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md) is historical; these numbers replace it.

| Measure                                                                 | Value                                               |
|-------------------------------------------------------------------------|-----------------------------------------------------|
| Model entities / entities with `target_table`                           | 142 / 141 (`abundance_element_group` declares none) |
| Exported `public` source tables                                         | 158                                                 |
| Excluded tables (6 `%colours` / `%images`, 13 by name under TM-1)       | 19                                                  |
| In-scope tables                                                         | 139                                                 |
| Mapped / unmapped                                                       | 139 / 0                                             |
| Model `target_table` values absent from source / duplicates             | 0 / 0                                               |
| Model targets on excluded tables                                        | 2 (`tbl_colours`, `tbl_sample_colours`)             |
| Target-model specification validation                                   | 0 issues                                            |
| Source columns missing from the model                                   | 0                                                   |
| Model columns absent from their source table                            | 0                                                   |
| Type differences (compatible types matched)                             | 4                                                   |
| Nullability differences                                                 | 43 (39 model stricter, 4 model looser)              |
| Model foreign keys whose implied column is absent from the owning table | 7                                                   |
| Entities declaring `aggregate_parent`                                   | 59                                                  |

Measurement notes: table coverage and specification validation come from `.agents/skills/add-target-model-entity/scripts/verify_model_change.py --unmapped`; column and foreign-key comparisons compare the model to `docs/sead/columns.csv`. `docs/sead/columns.csv` does not report defaults, unique constraints, sequences, or triggers.

Since this measurement, model version 2.14.1 aligns the 43 explicit nullability differences with the same export. The other measurements above remain the 2026-12-25 snapshot.

## How to read an item

- **Status:** Open means no part of the item is complete; Partial means the remaining scope is described in the item; Deferred means the work is postponed with a named condition.
- **Priority:** Early blocks reliable model validation or correctness; Next follows the related rule or schema decisions; Later waits for a project need.
- **Depends on:** an item or proposal decision that must come first.
- Acceptance criteria are observable checks for the remaining work.

## Summary

| ID | Item | Status | Priority | Depends on |
|---|---|---|---|---|
| TM-1 | Give the unmapped source tables an outcome | Complete | Early | — |
| TM-2 | Fix the 7 foreign-key declarations that name missing columns | Open | Early | Proposal decision on local foreign-key columns and text-symbol references |
| TM-3 | Decide the 43 nullability differences | Complete | Early | — |
| TM-4 | Decide the 4 type differences | Open | Early | — |
| TM-5 | Apply or reject the 12 conditional foreign-key pairs | Open | Next | TM-2 for the `value_qualifier_symbol` pair |
| TM-6 | Resolve the remaining entity metadata decisions | Open | Next | — |
| TM-7 | Refresh the deployment-time ID generator audit | Open | Next | Schema choice for the audit |
| TM-8 | Decide whether `colour` and `sample_colour` stay as excluded targets | Open | Later | Coverage CLI (optional) |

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

## TM-2. Fix the 7 foreign-key declarations that name missing columns

**Tracking issue:** `TBD` — "Target model: fix foreign keys on missing columns" (labels: `target-model`)

**Remaining scope.** Seven model foreign keys imply a local column, the target entity's `public_id`, that the owning table does not have:

| Entity | Target | Implied column | Source column(s) | Source target |
|---|---|---|---|---|
| `analysis_integer_value` | `value_qualifier_symbol` | `qualifier_symbol_id` | `qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `analysis_numerical_value` | `value_qualifier_symbol` | `qualifier_symbol_id` | `qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `analysis_integer_range` | `value_qualifier_symbol` | `qualifier_symbol_id` | `low_qualifier`, `high_qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `analysis_numerical_range` | `value_qualifier_symbol` | `qualifier_symbol_id` | `low_qualifier`, `high_qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `analysis_dating_range` | `value_qualifier_symbol` | `qualifier_symbol_id` | `low_qualifier`, `high_qualifier` (text) | `tbl_value_qualifier_symbols.symbol` |
| `value_qualifier_symbol` | `value_qualifier` | `qualifier_id` | `cardinal_qualifier_id` (integer) | `tbl_value_qualifiers.qualifier_id` |
| `site_preservation_status` | `contact` | `contact_id` | no source foreign key; `assessment_author_contact_id` declares `reference_entity: contact` | — |

Apply the representation decided in the [Target Model Project Requirements proposal](TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md):

- Use the local `column` field for the ID-valued foreign key `value_qualifier_symbol.cardinal_qualifier_id` to `value_qualifier`.
- Remove the five analysis text-symbol foreign-key declarations; the columns stay listed and the database constraints stay in force. Update the foreign-key audit so a source foreign key on a non-`public_id` column is reported separately instead of as a missing entity foreign key.
- Remove the `site_preservation_status` to `contact` foreign key; `assessment_author_contact_id` keeps `reference_entity: contact`.

Also decide the two self-referencing foreign keys that currently use the table's primary key because the format has no local column: `value_class.parent_id` and `dataset.updated_dataset_id`. With local column support, align them with the source columns or record why they keep the current form. `tests/target_model/test_sead_model_schema_reference.py` exempts them through `SELF_REFERENCING_ENTITIES`.

**Acceptance criteria.**

- No model foreign key implies a column absent from its owning table.
- `value_qualifier_symbol` to `value_qualifier` uses `cardinal_qualifier_id` or has a recorded decision; the analysis qualifier columns remain listed.
- `site_preservation_status` declares no foreign key to `contact` and keeps `reference_entity: contact` on `assessment_author_contact_id`.
- Structural validation and `tests/target_model` pass; the foreign-key audit reports no unrecorded mismatch.

## TM-3. Decide the 43 nullability differences

**Tracking issue:** `TBD` — "Target model: decide column nullability differences" (labels: `target-model`)

**Outcome.** Model version 2.14.1 aligns all 43 explicit `nullable` differences with `docs/sead/columns.csv`. All existing `required` declarations remain unchanged. The lists below describe the differences in version 2.14.0.

Model stricter (39; model `nullable: false` while the source allows null): `location_type.location_type`, `site.site_name`, `sample_group.site_id`, `sample_group_coordinate.sample_group_position`, `sample_group_note.note`, `sample_group_reference.sample_group_id`, `dimension.dimension_abbrev`, `value_type_item.name`, `sample_location_type.location_type`, `sample_location.location`, `dataset.method_id`, `submission.submission_state_id`, `analysis_entity.physical_sample_id`, `analysis_entity.dataset_id`, `analysis_boolean_value.value`, `analysis_integer_value.value`, `analysis_integer_range.low_value`, `analysis_integer_range.high_value`, `analysis_numerical_value.value`, `analysis_dating_range.low_value`, `analysis_dating_range.high_value`, `identification_level.identification_level_abbrev`, `identification_level.identification_level_name`, `ecocode_system.name`, `ecocode_group.ecocode_system_id`, `ecocode_group.name`, `ecocode_definition.ecocode_group_id`, `ecocode_definition.name`, `ecocode.ecocode_definition_id`, `ecocode.taxon_id`, `taxonomic_order.taxon_id`, `taxonomic_order.taxonomic_order_system_id`, `season_type.season_type`, `chronology.chronology_name`, `dating_uncertainty.uncertainty`, `dating_material.material_dated`, `site_preservation_status.site_id`, `data_type_group.data_type_group_name`, `data_type.data_type_name`.

Model looser (4; model `nullable: true` while the source column is `NOT NULL`): `sample_group_sampling_context.sort_order`, `value_qualifier.description`, `analysis_dating_range.age_type_id`, `data_type.data_type_group_id`.

For `sample_group.site_id` and `sample_group_reference.sample_group_id`, the project `required: true` declarations remain in place. The required foreign-key checks also remain in place.

**Acceptance criteria.**

- Every one of the 43 differences is corrected in the model or recorded as accepted with a reason.
- The `nullable` comparison against `docs/sead/columns.csv` lists only accepted differences.
- Structural validation and the target-model tests pass.

## TM-4. Decide the 4 type differences

**Tracking issue:** `TBD` — "Target model: decide column type differences" (labels: `target-model`)

**Remaining scope.** Four model columns use a type that does not match the source data type:

| Column | Model type | Source type |
|---|---|---|
| `analysis_entity_age.age_range` | `string` | `int4range` |
| `dendro_date.age_range` | `string` | `int4range` |
| `chronology.date_prepared` | `date` | `timestamp without time zone` |
| `taxa_synonyms.synonym_uuid` | `string` | `uuid` |

Change the model type to match the source or record the accepted difference with a reason. The other UUID columns formerly typed `string` are aligned; do not re-list them.

**Acceptance criteria.**

- Each of the four differences is corrected or accepted with a reason.
- The type comparison against `docs/sead/columns.csv` lists only accepted differences.
- Structural validation and the target-model tests pass.

## TM-5. Apply or reject the 12 conditional foreign-key pairs

**Tracking issue:** `TBD` — "Target model: decide the 12 conditional foreign-key pairs" (labels: `target-model`)

**Remaining scope.** The closed [conditional-FK inventory](TARGET_MODEL_PROJECT_REQUIREMENTS/archive/TARGET_MODEL_CONDITIONAL_CANDIDATES.md) recommended 12 of 98 eligible pairs; all 12 still declare an unconditional `required: true` foreign key, and the target column is required where that column exists. Decide each pair, then apply or record why not. The `value_qualifier_symbol` to `value_qualifier` pair also depends on the TM-2 foreign-key fix.

Group A (target is already `required: false`; only the foreign key and column change): `feature` to `feature_type`; `ecocode_group` to `ecocode_system`; `ecocode_definition` to `ecocode_group`; `coordinate_method_dimension` to `dimension`; `value_class` to `value_type`; `value_qualifier_symbol` to `value_qualifier`.

Group B (target is shared and `required: true`; decide once per target because relaxing the target affects every referrer): `coordinate_method_dimension` to `method`; `colour` to `method`; `value_class` to `method`; `horizon` to `method`; `rdb_system` to `citation`; `rdb_system` to `location`.

Before applying, confirm the owner's effective reconciliation mode. For a `reconcile-exact` or `lookup-only` owner, unmatched rows are blocked rather than inserted, so converting the pair removes the requirement instead of making it conditional. Record that as a deliberate decision. Do not convert the other 86 eligible pairs from the inventory; their condition would be permanently true and would weaken the current check.

**Acceptance criteria.**

- Each of the 12 pairs is converted to `required_when` or has a recorded decision to keep it unconditional.
- Group B targets are decided together and the target entity's `required` flag is consistent with the decision.
- Structural validation, specification tests, and conformance baselines are updated and pass.

## TM-6. Resolve the remaining entity metadata decisions

**Tracking issue:** `TBD` — "Target model: settle remaining entity metadata" (labels: `target-model`)

**Remaining scope.** Resolve these decisions carried from the archived review:

- `value_type_item`: confirm the `classifier` role and `aggregate_parent: value_type`; decide whether an existing role expresses a categorical item scoped to a value type or a role is needed.
- `dataset`: decide the `fact` versus `lookup` role. Identity behavior does not change while `identity_tracking: tracked` and `reconciliation: allocate` are explicit. Confirm the required foreign-key and column settings for `method`, `master_dataset`, `project`, `submission`, and `data_type`, especially where the source column is nullable.
- `sample_group` and `sample_group_reference`: TM-3 retained `required: true` for `site_id` and `sample_group_id`; review any broader relationship requirement separately.
- The project-requirement cases for `location`, `site`/`site_location`, and `method`/`method_group` follow the [Target Model Project Requirements proposal](TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md); record the model setting changes from that proposal with the related work.

All source UUID columns on modelled tables are now represented (as `public_uuid` or listed columns). The provider-UUID identity policy (which keys stay stable, conflict precedence, Business Key and SIMS representation) remains deferred from the archived review and is not a model-defect item.

**Acceptance criteria.**

- Each decision above is recorded with a reason, and the model metadata matches it.
- Structural validation and target-model tests pass.

## TM-7. Refresh the deployment-time ID generator audit

**Tracking issue:** `TBD` — "Target model: refresh the staging ID generator audit" (labels: `target-model`, `change-request-ingester`)

**Remaining scope.** `scripts/target_model/review_staging_id_generators.py` and its tests exist, but the recorded results are the 2026-10-17 audit of 39 candidates from an earlier inventory. The current model has 59 entities declaring `aggregate_parent`, and the archived review recorded 54 for model version 2.8.0. Re-run the read-only audit against staging with one explicit schema (`--schema public`); record each aggregate child's qualified relation, generator status, and reason (`supported`, `missing_id_generator`, ambiguous relation, manual review). Keep `value_type_item` ineligible for deployment-time ID allocation until it has a generator.

**Acceptance criteria.**

- Every aggregate child in the current model has a current audit row with a qualified relation, status, and reason, or an explicit exclusion.
- `value_type_item` is recorded as ineligible unless a generator is added.
- The audit command, schema argument, and date are recorded; the run uses a read-only session and performs no writes.

## TM-8. Decide whether `colour` and `sample_colour` stay as excluded targets

**Tracking issue:** `TBD` — "Target model: decide colour and sample_colour entities" (labels: `target-model`)

**Remaining scope.** The model targets `tbl_colours` and `tbl_sample_colours` through `colour` and `sample_colour`, while the declared coverage exclusion removes `%colours` and `%images` tables. The coverage report counts two `excluded_targets`. Decide whether these entities stay in the standard model with the exclusion recorded, or the entities leave the model. It also affects `image_type` (`tbl_image_types`): every table that refers to it is an excluded `%images` table.

**Acceptance criteria.**

- The decision is recorded for both entities.
- The coverage report shows either the retained excluded targets or zero excluded targets, with no unexplained `excluded_targets`.
