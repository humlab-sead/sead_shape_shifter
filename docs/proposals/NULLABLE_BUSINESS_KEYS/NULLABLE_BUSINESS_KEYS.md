# Allow Declared Business Key Columns To Hold NULL

## Status

- Proposed change request — draft for review
- Scope: business-key declaration, key presence and uniqueness checks, business ID encoding, Change Request failure handling around SIMS, and project guidance
- Goal: let a project keep a data provider's missing values in business keys as `NULL`, with a stable SIMS identity, without editing the delivery
- Alternative to [Carry Missing Source Values Through As A System Marker](../archive/MISSING_VALUE_MARKER.md), which solves the same problem with a marker string
- Related: SIMS [Reject A Proposed Binding Set](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/done/SIMS_REJECT_BINDING_SET/SIMS_REJECT_BINDING_SET.md), implemented and deployed in SIMS release `v2.1.0`

## Summary

Add an entity field, `nullable_keys`, that lists the business key columns allowed to be empty. For those columns, normalization and data validation accept a missing value and report a warning instead. The business ID encodes the missing value with its own type tag. The data stays `NULL` all the way through: in Core linking, in the Change Request, and in SEAD.

The marker proposal puts a reserved string into the data and converts it back to `NULL` at the end. This proposal keeps `NULL` in the data and changes only the identity encoding. Nothing needs converting, no source value can collide with a marker, and the existing null handling in linking and in the Change Request keeps working. The marker's one advantage, a visible value in previews, does not justify the extra design.

Because such projects will have dispatches that fail on purpose, the Change Request also checks required values known from local data before it calls SIMS. When a run still fails after SIMS, it rejects the `proposed` binding set it got, using the SIMS reject operation from release `v2.1.0`, so that the set does not block later runs.

## Problem

A real delivery from the `strucke` provider (project `Strucke_zenodo_v3_MS`) has a blank `material` in 1 row and a blank `species` in 12,061 rows. Both reach business keys: `element_name` in `abundance_element` and `abundance`, and `species_split` in `abundance`. The 12,061 rows are kept on purpose because they are material-only records.

For a provider-bound project a missing key value stops normalization, is an error in data validation (`MISSING_KEY_VALUE`), and blocks dispatch, because the business ID cannot be built. The data manager cannot edit the provider's CSV, and the curator has not decided what these rows should become.

Today the only workaround is a hand-typed placeholder through `replacements`. This has three problems:
- The spelling varies between projects.
- The placeholder reaches SEAD as real data.
- The rule must target a column that exists before unnest, not the key column itself.

The repository guidance currently forbids such placeholders, so a provider-bound project with missing key values has no supported path.

Once such a project can be dispatched, some dispatches will fail on purpose, for example on a missing `taxon_id`. A Change Request run that fails after SIMS has resolved identities leaves a `proposed` binding set. That set blocks every later run for the same rows until an operator finds it and rejects it by hand.

## Scope

- An entity field, `nullable_keys`, that declares which business key columns may be empty, and its structural validation.
- Every place that checks or encodes business keys of a normal entity honors the declaration:
  - normalization
  - data validation
  - the Change Request's own key check (`business_key_errors`)
  - dispatch identity (`ingester_runtime`)
- The field is carried through the API entity model and `ProjectMapper` like other entity fields.
- In declared columns, every kind of missing value is treated as one value before keys are checked.
- The normalizer checks keys after `drop_empty_rows`.
- The Change Request checks required target values that are already known from local data before it calls SIMS, so a dispatch that will fail leaves no binding set. This applies to every project, not only to projects that use `nullable_keys`.
- A Change Request run that fails after SIMS has resolved identities rejects the `proposed` binding set it got, through the SIMS reject operation, unless confirming the set could still make the run succeed. This applies to every project.
- Updated configuration guidance and documentation.

## Non-Goals

- Fixed entities. The inline fixed-row check (`src/specifications/entity.py`) and the fixed-entity mapping check (`src/reconciliation/fixed_entity_mapping_changes.py`) keep their current rules, and `nullable_keys` on a fixed entity is a structural error.
- Deciding what the curator should do with the missing values.
- A general policy for missing foreign-key join values. See [FK Null-Key Policy Model](../future/FK_NULL_KEY_POLICY_MODEL.md). This proposal uses the existing `allow_null_keys` and `null_keys_equal` options as they are.
- Changing the target model or the SEAD schema to make columns nullable that SEAD does not allow to be null.
- New Change Request behavior beyond the key check, the earlier required-value check and the reject on failure. Existing null rendering and diagnostics are used as they are.
- Rejecting a `confirmed` set, or a set whose only problem is that it waits for confirmation. SIMS refuses the first, and the second must be confirmed, not rejected.
- Cleaning up `proposed` sets left by runs before this change. Operators reject those by hand.
- Migrating existing projects, including replacing the manual `<missing>` rules in `Strucke_zenodo_v3_MS`. Project owners adopt `nullable_keys` as separate project work.
- Treating an all-missing key as a valid identity. At least one key column of a row must have a value.

## Current Behavior

Verified in the source:

- `is_missing_key_value` (`src/business_keys.py`) treats `None`, `NaN`, `NA`, `NaT`, empty text and whitespace-only text as missing. It is used by normalization, data validation, the inline fixed-row check, the fixed-entity mapping check, and, through `business_id_for_row`, the Change Request.
- Normalization (`src/normalizer.py`, `_check_duplicate_keys`) raises `MissingBusinessKeyError` for a provider-bound project on a missing key value or on repeated keys. Data validation reports `MISSING_KEY_VALUE` as an error for a bound project and a warning for an unbound one, and repeated keys as `NON_UNIQUE_KEYS`.
- Both repeated-key checks use pandas duplicate detection. It treats `NaN` as equal to `NaN`, but `""`, whitespace and `NaN` as different values.
- For an entity without unnest, `_check_duplicate_keys` runs before `drop_empty_rows`. A row the project asks to drop can therefore still fail the key check. For an entity with unnest, `drop_empty_rows` can run earlier, right after unnest.
- The business ID is a versioned JSON array of `[column, type_tag, value]` parts (`serialize_business_key`, `BUSINESS_ID_FORMAT_VERSION = 1`). Type tags are `string`, `number`, `boolean`, `date` and `datetime`. `_part_for` raises `BusinessKeyError` for a missing value. The Change Request ingester checks every row with `business_key_errors` (`ingesters/sead_change_request/ingester.py`), which also rejects two rows with the same business ID. Dispatch builds SIMS identities with `business_id_for_row` (`backend/app/services/ingester_runtime.py`).
- The SIMS scope contract registers only the ordered list of key column names for each entity (`EntityContractDeclaration.business_keys`). Type tags and values are not part of the contract.
- Core FK linking has documented null-key options: `allow_null_keys` (nulls allowed, never matched) and `null_keys_equal` (nulls matched). `drop_empty_rows` (`src/transforms/drop.py`) drops rows whose listed columns are all empty. It treats nulls and empty text (`""`) as empty, but not whitespace-only text. Its mapping form also treats the listed values as empty, by exact match.
- The Change Request ingester renders missing values as SQL `NULL` (`render_literal`). `target_projection.py` reports nulls in target columns that are required and not nullable, and missing values in required FK columns. These reports are package diagnostics, not row-level skips.
- SIMS (`sead_authority_service`, `src/identity/`) receives the business ID as `identity_value` and stores it as text in `source_identity_keys.key_value`. It matches it by equality and does not parse the parts or check type tags. The contract check only requires a registered contract per entity type.
- The Change Request ingester resolves identities in SIMS (`orchestrate_identity_assignments`, `preparation.py`) before it projects target IDs and reports missing required values (`project_target_ids`). SIMS `resolve_batch` commits a `proposed` binding set in that call.
- SIMS refuses to resolve a source identity that already has a `proposed` binding (`IdentityBindingConflict`), and the message names the blocking binding set. A dispatch without a stored `run_id` gets a new one, so it does not replay an earlier resolve.
- Since release `v2.1.0`, SIMS has `POST /identity/binding-sets/{binding_set_uuid}/reject`. It moves a `proposed` set to `rejected` and invalidates the tracked identities the set minted. Their aggregate IDs are not reissued. It returns a rejected set unchanged and `409` for any other state. A later resolve with a new `run_id` then succeeds for the same source identities, and a replay of the rejected `run_id` returns `409`. A `confirmed` binding does not block a later resolve: SIMS reuses it.
- Shape Shifter's SIMS client (`backend/app/clients/sims_client.py`) has no reject call, and the Change Request ingester does not reject a set when it fails. An operator rejects the set by hand.
- Validation and dispatch both run the shared preparation (`prepare_change_request`), and the backend gives both a SIMS client (`inject_ingester_runtime_dependencies`). Both therefore call SIMS resolve and can leave a binding set.
- When the set is not `confirmed`, `orchestrate_identity_assignments` blocks every row that SIMS assigned, and preparation builds a pending-confirmation report. Dispatch (`check_ingestion_preconditions`) reports these blocked rows as "Binding Set confirmation incomplete" before it looks at projection diagnostics. Direct-FK diagnostics come first. Target collision checks and artifact building run only when no row is blocked.

The SEAD schema (`docs/sead/columns.csv`) and the target model agree on the two columns that matter:
- `tbl_abundance_elements.element_name` and `tbl_abundances.taxon_id` are `NOT NULL`.
- `tbl_abundances.abundance_element_id` is nullable, and the target model's `abundance → abundance_element` FK is not required.

## Proposed Design

### 1. Declaration

Illustrative example. The key list is not taken from the Strucke project.

```yaml
abundance:
  keys: [sample_name, element_name, species_split]
  nullable_keys: [element_name, species_split]
```

- `nullable_keys` is optional and defaults to empty.
- Structural validation reports an error when:
  - a listed column is not in `keys`
  - `nullable_keys` covers every column in `keys`. A row whose whole key is missing is never valid, so declaring all key columns would accept nothing.
  - the entity is a fixed entity
- The declaration sits on the key column as it appears in the entity's output, after extra columns, unnest and linking. No rule has to be placed on an earlier column.
- `nullable_keys` is project configuration, not part of the SIMS contract. Adding or removing a column does not change the registered key list.

### 2. Presence and uniqueness checks

- **One missing value.** In declared columns, every value that `is_missing_key_value` treats as missing (`None`, `NaN`, `NA`, empty or whitespace-only text) is set to `NA` before the key checks run. The repeated-key checks in normalization and `NON_UNIQUE_KEYS` then treat all missing values in a column as equal. The Change Request's check on business IDs does the same, so all three agree.
- **Presence.** For a declared column, normalization does not raise `MissingBusinessKeyError`, and data validation reports `MISSING_KEY_VALUE` as a **warning** with the count of missing values. The warning names the entity and column so the curator can see how many rows depend on a decision.
- For undeclared columns, the current rules are unchanged.
- A row where every key column is missing is an error, declared or not.

### 3. Order of the key check

The normalizer runs `_check_duplicate_keys` after `drop_empty_rows`, for entities with and without unnest. A row the project has asked to drop is no longer checked. Every row that remains is checked as today. `drop_empty_rows` treats nulls and empty text as empty, so a project can drop a row built from such a missing value without listing the column in `nullable_keys`. It does not treat whitespace-only text as empty. A row whose value is whitespace-only is kept and still fails the key check, unless the project lists that exact value in the mapping form of `drop_empty_rows`. Issue [#955](https://github.com/humlab-sead/sead_shape_shifter/issues/955) tracks whether `drop_empty_rows` should treat whitespace-only text as empty.

### 4. Business ID encoding

- A missing value in a declared column is encoded as the part `[column, "null", ""]`. The `null` type tag cannot be produced by any real value, so it cannot collide with source text.
- A missing value in an undeclared column still raises `BusinessKeyError`. A project therefore cannot create an identity from a key it did not declare.
- `BUSINESS_ID_FORMAT_VERSION` stays `1`. No existing business ID changes, because rows with missing values cannot be encoded today.
- The encoding does not depend on how the value went missing, so identity is stable across re-runs.

### 5. Data, linking and the Change Request

The data stays `NULL`, so no new data handling is needed after normalization. Section 6 only moves an existing check earlier, and section 8 only cleans up after a failed run. Projects handle the effects with existing options:

- **Linking.** An FK whose join key includes a declared column sets `allow_null_keys: true`, so a null child row stays unlinked. It sets `null_keys_equal: true` only when null-to-null matches are intended.
- **Parent rows built from the missing value.** `abundance_element` drops the row without a material with `drop_empty_rows: [element_name]`. With the order in section 3, the key check no longer sees that row, so `abundance_element` does not need `nullable_keys`. The `abundance → abundance_element` link uses `allow_null_keys: true`. Abundance rows without a material then get `NULL` in `abundance_element_id`, which SEAD allows.
- **Non-nullable target columns.** Abundance rows without a species have no `taxon_id`. The Change Request reports the missing required FK values as package diagnostics, so the whole Change Request for the project is not dispatched. The other rows are not dispatched either. The project can be dispatched once the curator assigns a taxon to those rows, or filters them out. This stop is intended: normalization, validation and review can proceed, but dispatch cannot. With section 6 the stop comes before SIMS is called.

### 6. Required-value check before SIMS

The Change Request runs the required-column and required-FK checks of `project_target_ids` for known values before `orchestrate_identity_assignments` calls SIMS. When an early check fails, preparation stops with the same diagnostic text as today, and SIMS is not called.

- A value is known early when it comes from the row's own data or from a Core link (`system_id`). In the Strucke case the abundance row without a species has no link to `species`, so the missing `taxon_id` is known before projection.
- A value that comes from identity assignment or a target-ID lookup is not known early. It is checked after projection, as today.
- The check after projection stays. The early check only moves failures that can be found without SIMS to before the SIMS call.

Section 8 rejects an abandoned set, but the early check is still needed. Each rejected set uses up the aggregate IDs it minted and costs a SIMS round trip. The SIMS reject design relies on this check to keep such failures rare.

### 8. Reject an abandoned binding set

A Change Request run, whether validation or dispatch, rejects the binding set it got from SIMS when all of these hold:

- the run called SIMS resolve and got a binding set
- the set's last known state is `proposed`
- the run fails for a reason that confirming the set would not remove

These failures are not removed by confirming:
- an exception or SIMS error after the resolve returned
- direct-FK diagnostics (`validate_direct_foreign_keys`)
- projection diagnostics for a row that the set does not block and that does not need an ID from a blocked row

The run keeps the set when its only failure is rows blocked by the set. It reports pending confirmation as today, and the operator confirms the set and reruns with the same `run_id`. When the ingester cannot tell whether confirming would help, it keeps the set. A wrong keep costs a manual reject, which is today's behavior. A wrong reject costs IDs and a resubmission.

After a reject:
- The failure result keeps its diagnostics, names the rejected set, and says that the next run needs a new `run_id`.
- It has no pending-confirmation report, so the operator is not told to confirm a rejected set.

When the reject call fails, for example because SIMS is unreachable or answers `409` because someone confirmed the set in the meantime, the run keeps its original failure. It adds a diagnostic with the set UUID, so an operator can act by hand. A failed reject never replaces the original failure.

The reject call is added to `SimsClient`, to the SIMS protocol the ingester uses (`ingesters/sead_change_request/orchestration.py`), and to the backend adapter (`SeadChangeRequestSimsAdapter`), next to the existing confirm call.

### 9. Guidance

- Update the key rule in `.github/instructions/shapeshifter-configuration.instructions.md`, and its generated `.claude/rules` copy:
  - A hand-made placeholder stays forbidden.
  - `nullable_keys` is the supported way to keep a provider's missing key values.
- Document `nullable_keys` in `docs/CONFIGURATION_GUIDE.md`, with the parent-entity pattern from section 5, and note that a declared missing value blocks dispatch where the target column is not nullable.

## Alternatives Considered

- **System marker string converted to `NULL` in the Change Request** ([MISSING_VALUE_MARKER.md](../archive/MISSING_VALUE_MARKER.md)). Rejected. It needs several pieces this design avoids:
  - a reserved value and a source collision check
  - a conversion step and a nullability check in the Change Request
  - a skip rule for parent rows made only of markers
  - a guard against the marker being built into other strings

  It also bypasses the null-key rules in Core linking, because the marker is not null. Its only advantage is visibility in previews, which the warning counts already give.
- **Drop the parent row with a `query` filter instead of moving the key check.** Works without a code change, because filters at the `extract` stage run before the key check. Rejected as the documented pattern: `drop_empty_rows` drops null and empty values from a column list, while a pandas query that does the same is awkward to write.
- **Keep hand-typed placeholders.** Rejected. They are inconsistent and reach SEAD as data.
- **Key on a row identifier such as `abundance_key`.** Avoids missing values, but changes the provider-schema identity of a bound project. Still the right choice when a natural row identifier exists and keys are not yet registered.
- **Make target columns nullable to fit the data.** Rejected. SEAD rejects `NULL` in these columns.

## Risks And Tradeoffs

- A missing value is part of the business ID. When the curator later supplies a value, the key changes, which for a bound project is an identity migration. The same holds for the marker design.
- `nullable_keys` lets a project accept missing keys on purpose. Misuse can hide a delivery problem. The per-column warning and the structural rules in section 1 limit this, but the decision stays with the project author.
- Moving the key check after `drop_empty_rows` changes behavior for every project that uses both. It only removes errors for rows that are dropped anyway, but a project that relied on the error to notice such rows no longer gets it.
- Projects must set `allow_null_keys` and `drop_empty_rows` themselves where a declared column feeds a link or a parent entity. A missing setting shows up as the existing FK null-key error, as a key error on the parent entity, or as a Change Request required-column error, not as wrong data.
- A project with missing values in a column that maps to a non-nullable target column cannot be dispatched at all until the curator decides. The proposal makes that state valid for normalization and review, not for dispatch.
- The early check covers only values known from local data. A failure found after SIMS has resolved identities is handled by the reject in section 8, which uses up the set's aggregate IDs. A project that fails often leaves gaps in the ID sequence, which forward-only change control accepts.
- The reject decision depends on classifying failures. When a failure is wrongly treated as removable by confirming, the set stays and an operator rejects it by hand, as today. When a failure is wrongly treated as not removable, a set that only needed confirmation is rejected, and the project must be resubmitted. Tests must cover projection diagnostics caused by blocked rows.
- Pending confirmation can hide other failures. With blocked rows, dispatch stops before collision checks, so a collision is found only on the rerun after confirm. By then the set is `confirmed` and is not rejected. It does not block later runs, because SIMS reuses confirmed bindings.
- A reject cannot be undone. The SIMS lock orders a reject and a concurrent confirm, and the loser gets `409`.
- The early check must not report a value that projection would supply. If it classifies a column wrongly, it blocks a valid dispatch. Tests must cover FK columns filled by projection, including `foreign_key_value_sources: public_id`.
- In previews, a missing key value looks like any other null.

## Testing And Validation

- Encoding: a declared column with `None`, `NaN`, `NA`, empty and whitespace-only values gives one identical part with the `null` tag. An undeclared column still raises. A row with all key columns missing raises. Business IDs of rows without missing values are unchanged.
- Normalization: a provider-bound project with a blank key passes when the column is declared and fails when it is not.
- Check order: an entity without unnest, with a missing key and `drop_empty_rows` on that column, passes normalization in a bound project, and the row is dropped.
- Uniqueness: two rows that differ only in `""` and `NaN` in a declared column are reported as duplicates by normalization, `NON_UNIQUE_KEYS` and `business_key_errors`.
- Data validation: one `MISSING_KEY_VALUE` warning per declared column with the correct count, an error for undeclared columns, and the structural errors in section 1.
- Change Request: `business_key_errors` and dispatch identity accept a missing value in a declared column and reject one in an undeclared column.
- Early check: a missing required value from row data or a missing Core link stops preparation before SIMS is called, with the same diagnostic as after projection. A required FK filled by projection, including through `foreign_key_value_sources: public_id`, does not stop it.
- Reject on failure, with SIMS mocked at the client:
  - a run with a `proposed` set and a direct-FK or projection diagnostic for an unblocked row rejects the set, names it in the result, and has no pending-confirmation report
  - a run whose only failure is rows blocked by a `proposed` set does not reject and reports pending confirmation, including when projection diagnostics come only from blocked rows
  - a run with a `confirmed` set never calls reject
  - an exception after the resolve rejects the set and keeps the original error
  - a reject that fails, or answers `409`, keeps the original failure and adds the set UUID
  - validation and dispatch behave the same
- Reject against a real SIMS: a run rejects its set, and the next run with a new `run_id` resolves the same rows without `IdentityBindingConflict`.
- End to end: a test project shaped like the Strucke case, with a blank material in one row and blank species in others, uses `nullable_keys`, `drop_empty_rows` and `allow_null_keys`. Confirm that:
  - normalization and validation pass with warnings
  - `abundance_element` has no row without a material, and the matching abundance row has a null `abundance_element_id`
  - the Change Request reports the missing `taxon_id` values before SIMS is called, and is not dispatched

## Acceptance Criteria

- `P-AC-1` An entity can declare `nullable_keys`. Structural validation reports an error when a listed column is not in `keys`, when the list covers every key column, or when the entity is a fixed entity.
- `P-AC-2` A provider-bound project with a missing value in a declared key column passes normalization. Without the declaration it fails with `MissingBusinessKeyError`, as today.
- `P-AC-3` Data validation reports a `MISSING_KEY_VALUE` warning per declared column with the number of missing values, and keeps the error for undeclared columns.
- `P-AC-4` In a declared column, every kind of missing value is treated as one value. Normalization, `NON_UNIQUE_KEYS` and `business_key_errors` all report two rows that differ only in the kind of missing value as duplicates.
- `P-AC-5` A missing value in a declared column encodes as `[column, "null", ""]`. A missing value in an undeclared column, or a row with every key column missing, still raises `BusinessKeyError`, in both the Change Request key check and dispatch identity.
- `P-AC-6` Business IDs of rows without missing key values are byte-identical to the current encoding.
- `P-AC-7` The normalizer checks keys after `drop_empty_rows`. A row removed by `drop_empty_rows` never causes a key error, with or without unnest.
- `P-AC-8` SIMS resolves the same identity for a row with a missing declared value across two dispatch runs.
- `P-AC-9` The end-to-end test project, shaped like the Strucke case, passes normalization and validation with warnings, writes no placeholder text, gives the abundance row without a material a null `abundance_element_id`, and ends with a Change Request that reports the missing `taxon_id` values before SIMS is called and is not dispatched.
- `P-AC-10` `shapeshifter-configuration.instructions.md` and `docs/CONFIGURATION_GUIDE.md` describe `nullable_keys`, keep the ban on hand-made placeholders, show the parent-entity pattern, and state that a missing value in a non-nullable target column blocks dispatch.
- `P-AC-11` The Change Request reports a missing required value that is known from row data or a Core link before it calls SIMS, and then calls no SIMS operation. A required value that projection supplies is not reported early.
- `P-AC-12` A validation or dispatch run that got a `proposed` binding set and fails for a reason that confirming would not remove calls the SIMS reject operation once for that set. Its result names the rejected set, says the next run needs a new `run_id`, and has no pending-confirmation report.
- `P-AC-13` A run whose only failure is rows blocked by a set waiting for confirmation, or whose set is `confirmed`, makes no reject call and reports as today. A failed reject call keeps the run's original failure and adds the set UUID.
- `P-AC-14` After a rejected run, a new run with a new `run_id` for the same rows resolves in SIMS without `IdentityBindingConflict`.

## Planning Handoff

Confirmed decisions:
- Missing values stay `NULL` in the data. There is no marker value.
- Identity uses a `null` type tag in the business ID, and the format version stays `1`.
- Columns must be declared on purpose through `nullable_keys`: a proper subset of `keys`, on normal entities only. Undeclared columns and fixed entities keep today's rules.
- In declared columns, every kind of missing value is treated as one value before the key checks.
- The normalizer checks keys after `drop_empty_rows`.
- The target model and SEAD schema are not changed. A missing value in a non-nullable target column blocks dispatch of the whole Change Request.
- Linking and parent rows use the existing `allow_null_keys`, `null_keys_equal` and `drop_empty_rows` options.
- The Change Request checks required values known from local data before it calls SIMS, for every project. SIMS accepts the `null` type tag without change; it stores the business ID as opaque text.
- A run, in validation or dispatch, that fails after SIMS rejects its `proposed` set unless confirming could still make it succeed. When unsure, it keeps the set. `confirmed` sets are never rejected. The SIMS reject operation (`v2.1.0`) is used as it is.

Preserve:
- `is_missing_key_value` as the one rule for presence.
- Business IDs of all rows that encode today.
- The SIMS contract, which stays the ordered key list.
- Existing Change Request null rendering, required-column and required-FK checks.
- The pending-confirmation report and the confirm-and-rerun path for sets that only wait for confirmation.
- Directives in saved YAML. `nullable_keys` goes through `ProjectMapper` like other entity fields.

Expected validation: the tests above, including the end-to-end test project. Migrating `Strucke_zenodo_v3_MS` or other projects is not part of this work.

Ordering: the early required-value check must ship no later than the phase that enables dispatch with the new encoding. Otherwise each dispatch that fails on a declared missing value leaves a binding set and uses up the IDs it minted. The reject on failure should ship in the same phase or earlier. Neither depends on `nullable_keys`, and both can ship first.

No open questions. Resolved in this draft (2026-12-16, from the `sead_authority_service` `dev` source): SIMS accepts the `null` type tag, and a failed dispatch is stopped before SIMS by the early check. `P-AC-8` confirms the SIMS behavior with a real resolve. Updated 2026-12-17: the SIMS reject operation is implemented and deployed in release `v2.1.0`, and the Shape Shifter call to it is now in scope (section 8). `P-AC-14` confirms it against a real SIMS.

## Final Recommendation

Adopt `nullable_keys` with a `null` type tag in the business ID, in place of the marker design. Move the normalizer key check after `drop_empty_rows`, and treat all missing values in declared columns as one value before checking keys. Ship the declaration, checks, encoding and guidance together, because the encoding is what makes the declaration safe to dispatch. Add the required-value check before SIMS, so that a dispatch stopped by a missing required value leaves no binding set. Reject the `proposed` set of any run that fails after SIMS for a reason that confirming would not remove, so that no failed run blocks later dispatches.
