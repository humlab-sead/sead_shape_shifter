# Carry Missing Source Values Through As A System Marker And Write Them As NULL

## Status

- Proposed change request — draft for review
- Scope: project replacement rules, key validation, and the SEAD Change Request ingester
- Goal: let a project keep a data provider's missing values in business keys without editing the delivery, and write them to SEAD as `NULL`

## Summary

Add a replacement rule, `use_null_sentinel`, that fills missing values in a named column with one system-owned marker string. Have the Change Request ingester turn that marker back into `NULL` when it writes the package, but only in string columns the target model defines and only where the target model allows `NULL`. The marker is one fixed value for all projects.

A data provider's delivery cannot always be fixed. A blank in a business key currently stops a provider-bound project at normalization and at dispatch. Users work around it by typing their own placeholder, which is inconsistent and cannot be told apart from real data later. A rule the system owns makes the workaround uniform, visible, and reversible.

## Problem

A real delivery from the `strucke` provider (project `Strucke_zenodo_v3_MS`) has:

- 1 row with a blank `material`, which makes `element_name` blank in `abundance_element` and `abundance`.
- 12,061 rows with a blank `species`, which makes `species_split` blank in `abundance`. These rows are kept on purpose: they are material-only records.

Both columns are business keys. For a provider-bound project a missing key value is an error in normalization and in data validation (`MISSING_KEY_VALUE`), and it blocks Change Request dispatch. The data manager cannot edit the CSV, because it is the provider's delivery, and the curator has not yet decided what these rows should become.

The current workaround is to write a placeholder by hand. In that project it was `<missing>`, set through `replacements` on two derived columns. This works, but:

1. **Every user must type the same text.** A different spelling in another project or entity makes the values impossible to find or convert reliably.
2. **The marker reaches SEAD as real data.** Nothing turns it back into `NULL`. A dispatched package would insert a species named `<missing>`.
3. **The rule is placed by trial and error.** Replacements run after `extra_columns`, so a rule on `species` has no effect on `species_split`. Users must know that.
4. **Validation cannot tell a marker from a real value.** The repository guidance currently says not to use placeholders to pass the key check, because the check then hides the problem.

## Scope

- A replacement rule that fills missing values with the system marker.
- A check that rejects a column whose source already contains the marker.
- Change Request behavior: marker to `NULL` at package build, with target-model checks.
- Reporting how many values were marked and converted.
- Updating the repository guidance on placeholders.

## Non-Goals

- Deciding what the curator should do with the missing values. The marker defers that decision.
- A general policy model for missing foreign-key join values. See [FK Null-Key Policy Model](../future/FK_NULL_KEY_POLICY_MODEL.md).
- Marking numeric, date, or boolean columns. This proposal covers string columns only. A follow-up can add other types if a project needs them.
- Changing the target model or the SEAD schema. The target model is trusted as written; see Current Behavior.
- Changing how SIMS treats null keys.

## Current Behavior

Verified in the source:

- `is_missing_key_value` (`src/business_keys.py`) treats `None`, `NaN`, `NA`, `NaT`, empty text and whitespace-only text as missing. Normalization (`src/normalizer.py`) raises `MissingBusinessKeyError` for a provider-bound project. Data validation reports `MISSING_KEY_VALUE` as an error for a bound project and a warning for an unbound one.
- Dispatch builds the SIMS `business_id` from the declared keys with `business_id_for_row` (`backend/app/services/ingester_runtime.py`). It raises when a key value is missing, so a missing key cannot reach SIMS identity.
- `replacements` are applied at the end of `get_subset2` (`src/extract.py`), after `extra_columns` are evaluated. A rule can therefore only target a column that exists at that point, including derived columns, but not unnest output.
- Replacement rules are registered in `ReplacementRules` (`src/transforms/replace.py`). The existing `blank_out` rule with `fill: {constant: ...}` can write a constant, but the constant is user-typed and the rule is not recognized by anything downstream.
- The Change Request ingester renders a missing value as SQL `NULL` (`render_literal` in `sql_rendering.py`). It reads `nullable` from the target model column in `target_projection.py` and `direct_fk_validation.py`. It has no notion of a marker value.
- Target model columns have `required` and `nullable` fields (`ColumnSpec` in `src/target_model/models.py`). `nullable` is optional (`None` when unspecified).

The SEAD schema reference (`docs/sead/columns.csv`) and the target model (`resources/target_models/sead_standard_model.yml`) agree on the two columns in the Strucke case:

- `tbl_abundance_elements.element_name` is `NOT NULL`. The target model has `nullable: false` for `abundance_element.element_name`. The table has no rows with a null name.
- `tbl_abundances.taxon_id` is `NOT NULL`.
- `tbl_abundances.abundance_element_id` is nullable, so an abundance row can exist without an element.

The target model is trusted. It is not changed to make a column nullable that SEAD does not allow to be null.

Assumption to confirm before design is final: SIMS accepts a re-run when a business-key value is the marker. The marker is part of the `business_id`, so it should be stable, but this has not been exercised.

## Proposed Design

### 1. One marker, owned by the system

Define one constant, `MISSING_VALUE_MARKER = "<missing>"`, in `src/` next to the business-key code. Users never type it. The rule inserts it.

### 2. The `use_null_sentinel` replacement rule

```yaml
replacements:
  element_name:
  - use_null_sentinel: true
  species_1:
  - use_null_sentinel: true
```

- Registered in `ReplacementRules`. Fills every value that `is_missing_key_value` treats as missing with the marker.
- Fails with a clear error when the column already contains the marker text in the source. This prevents a real value from being converted to `NULL` later.
- Applies to string columns only. A non-string column raises a configuration error.
- The marker is one fixed, reserved value. It is not configurable, so every project, report and search uses the same text.
- Because replacements run after `extra_columns`, the rule goes on the column that exists at that stage (`species_1`, not the unnest output `species_split`). Structural validation should report a rule on a column that does not exist at that stage, instead of skipping it silently as it does now.

### 3. The Change Request works only on target-model columns

The Change Request writes only the columns that the target model defines for an entity. It does not need to know how the marker got into a column, so it does not follow derived columns or unnest. For each target-model string column, it converts a value equal to the marker. Columns the target model does not define are not written, as today.

The marker is reserved and the rule rejects a source that already contains it, so a real value is not converted by mistake.

### 4. Validation

- Key checks (`MISSING_KEY_VALUE`) pass for a column with the rule, because the value is present.
- Add a data-validation **warning** per column: "N values are marked missing in key column X." The curator sees how many rows depend on a decision.
- Update the placeholder rule in `shapeshifter-configuration.instructions.md`. A placeholder made by hand stays discouraged. A declared `use_null_sentinel` is the supported form.

### 5. Change Request: marker to `NULL`

At package build, after identity resolution and projection:

1. The `business_id` is built from the marked values, so identity stays stable between runs. SIMS never sees `NULL` keys.
2. For each target-model string column that holds the marker, replace it with `NULL` in the written rows when the column is nullable.
3. When the column is `nullable: false`, or `required: true` without `nullable: true`, stop with an error that names the entity, column, and row count. The curator must then decide. Never insert the marker text as a fallback.
4. When a column's `nullable` is not specified, treat it as not allowed and report it. The target model owner can then set it.

### 6. Rows that exist only because of the marker

A lookup row built from marked values, such as the `abundance_element` row for `<missing>`, should not be written. The Change Request should:

1. Skip rows whose every non-identity column is the marker, in an entity that is a foreign-key parent.
2. Write `NULL` in the child's foreign key column that pointed to that row, if the target FK column is nullable. Otherwise stop with an error.

For the Strucke case:

- **`abundance_element`:** `tbl_abundances.abundance_element_id` is nullable, so the marker row is skipped and the abundance row is written without an element. No target-model change is needed.
- **`species`:** `tbl_abundances.taxon_id` is `NOT NULL`, so dispatch stops for the 12,061 rows without a species until the curator chooses a taxon for them. The marker still lets validation, review and the other entities proceed.

### 7. Reporting

The Change Request result lists, per entity and column, how many values were converted to `NULL` and how many rows were skipped. A dispatch that converts values is still allowed; the report makes it visible.

## Alternatives Considered

- **Keep hand-typed placeholders.** Rejected. It is the problem described above: inconsistent, invisible to the Change Request, and written to SEAD as data.
- **Allow `NULL` in business keys.** Rejected for now. SIMS builds the `business_id` from the key values, and null does not equal null in SQL, so a re-run could create duplicate rows.
- **Key on a row identifier such as `abundance_key`.** Works without a marker, but changes the provider-schema identity of a bound project. It remains the right choice when a project has a natural row identifier and has not yet registered keys.
- **Make the target model nullable to fit the data.** Rejected. The model matches the SEAD schema reference, and SEAD would reject the insert.

## Risks And Tradeoffs

- The marker is part of the `business_id`. When the curator later supplies a real value, the key changes, which for a bound project means an identity migration. The proposal makes this visible; it does not remove it.
- Skipping marker-only parent rows and nulling child FKs is new behavior in a hot path. It needs careful tests, including FK chains that pass through more than one entity.
- Converting at the end hides the marker from the SQL, so a reviewer of the deploy script sees `NULL` and not the reason. The report and the manifest must say so.
- One more replacement rule adds to the surface users must learn. The rule replaces a worse habit, and the configuration guide gains a short section.

## Testing And Validation

- Unit tests for the rule: null, empty, whitespace-only, and present values; a column that already contains the marker; a non-string column.
- Normalization test: a provider-bound project with a blank key and the rule passes `MissingBusinessKeyError`; without the rule it fails.
- Ingester tests: marker converted to `NULL` for a nullable column; error for a non-nullable and an unspecified column; marker-only parent row skipped; child FK set to `NULL`; identical `business_id` before and after conversion.
- Report test: counts appear in the result.
- Project check: run the data workflow for `Strucke_zenodo_v3_MS` after replacing its two manual rules with `use_null_sentinel`, and confirm the same result.

## Acceptance Criteria

- `P-AC-1` The `use_null_sentinel` rule fills missing values with `MISSING_VALUE_MARKER` and rejects a column that already contains the marker.
- `P-AC-2` A provider-bound project with a blank key value passes normalization and `MISSING_KEY_VALUE` validation when the column has the rule, and fails without it.
- `P-AC-3` Data validation reports one warning per marked key column with the number of marked values.
- `P-AC-4` The Change Request writes `NULL` instead of the marker in target-model string columns that are nullable, and writes no marker text anywhere.
- `P-AC-5` The Change Request stops with an error naming entity, column, and row count when a column holding the marker is not nullable in the target model, or when nullability is not specified.
- `P-AC-6` The SIMS `business_id` for a row is the same before and after the conversion.
- `P-AC-7` Rows that hold only marked values in a foreign-key parent are not written, and the child foreign key is written as `NULL` when its column is nullable.
- `P-AC-8` The Change Request result reports converted values and skipped rows per entity and column.
- `P-AC-9` `shapeshifter-configuration.instructions.md` and `docs/CONFIGURATION_GUIDE.md` describe the rule and no longer tell users to avoid every placeholder.

## Planning Handoff

Confirmed by this draft:

- One system-owned, fixed marker; users do not type it and it is not configurable.
- The target model is trusted and not changed to fit the data.
- The Change Request works only on target-model columns and converts the marker only in string columns.
- Scope is string columns; other types are a follow-up.
- Missing nullability stops the dispatch; the marker text is never written.
- Business keys keep the marker, and SIMS identity uses it.

Preserve:

- The business-key presence rule (`is_missing_key_value`) and its use in normalization, validation, and dispatch.
- Existing `blank_out`, `map` and other replacement forms.
- Rendering of existing nulls as SQL `NULL`.

Expected validation: the tests above, plus a dry run of the Strucke project.

Open questions and the phase by which each must be resolved:

- Q1, before the Change Request phase starts.

## Open Questions

1. Does SIMS accept a re-run when a business-key value is the marker? The `business_id` should be stable, but it has not been tried.

Resolved in this draft: the target model is trusted and unchanged (SEAD's `element_name` and `taxon_id` are `NOT NULL`); the Change Request handles only target-model columns; scope is string columns; the marker is one fixed value.

## Final Recommendation

Add `use_null_sentinel` and convert the marker to `NULL` in the Change Request, with the nullability check and the marker-only parent rule. Start with the replacement rule and validation, because they help projects today. Add the Change Request conversion after Q1 is answered. Do not dispatch a project that still carries marked values in a non-nullable column; the Change Request stops there on purpose.
