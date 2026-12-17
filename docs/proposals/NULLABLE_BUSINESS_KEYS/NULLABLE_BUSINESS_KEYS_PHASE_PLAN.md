# Nullable Business Keys: Phase Plan

Source proposal: [Allow Declared Business Key Columns To Hold NULL](NULLABLE_BUSINESS_KEYS.md) (draft for review). If a proposal decision changes, update this plan before starting a task plan.

## Summary

This plan delivers the proposal in four phases. The first two change how the Change Request ingester handles failures around SIMS: it checks required values that are known from local data before it calls SIMS, and it rejects a `proposed` binding set when a run fails for a reason that confirming would not fix. Both apply to every project and do not need `nullable_keys`.

The third phase moves the normalizer's key check after `drop_empty_rows`. The fourth delivers `nullable_keys` itself: the declaration, the presence and uniqueness checks, the `null` type tag in the business ID, and the guidance. It ships after the first three because a declared project fails dispatch on purpose, and those failures must not leave binding sets that block later runs.

## Problem

A provider-bound project cannot keep a missing value in a business key column: normalization stops, data validation reports an error, and the business ID cannot be built. The proposal adds `nullable_keys` for this case. Projects that use it will have dispatches that fail on purpose, for example on a missing `taxon_id`. Today a run that fails after SIMS has resolved identities leaves a `proposed` binding set that blocks every later run for the same rows until an operator rejects it by hand.

## Scope

This plan covers `P-AC-1` to `P-AC-14` of the proposal: Core, backend API model and mapper, the Change Request ingester and its SIMS adapter, and the configuration guidance.

It does not cover:
- migrating existing projects, including `Strucke_zenodo_v3_MS`
- SIMS changes: the reject operation in SIMS release `v2.1.0` is used as it is
- cleaning up `proposed` sets left by runs before Phase 2
- fixed entities, which keep their current key rules

## Current Position

From the proposal's verified Current Behavior and the repository on `dev`:

- `is_missing_key_value` (`src/business_keys.py`) is the one presence rule. `_part_for` raises `BusinessKeyError` for a missing value, so a row with a missing key cannot be encoded.
- The normalizer runs `_check_duplicate_keys` before `drop_empty_rows` for an entity without unnest.
- Data validation reports `MISSING_KEY_VALUE` from the entity output (`BusinessKeyValuesValidator`, `src/validators/data_validators.py`): an error for a bound project and a warning for an unbound one.
- The Change Request ingester checks business keys (`business_key_errors`) before any SIMS call. It resolves identities in SIMS (`orchestrate_identity_assignments`) before it projects target IDs and reports missing required values (`project_target_ids`).
- Validation and dispatch both run the shared preparation (`prepare_change_request`), and the backend gives both a SIMS client. Both can therefore leave a binding set.
- A set that is not `confirmed` blocks every row SIMS assigned and produces a pending-confirmation report. Dispatch reports the blocked rows before projection diagnostics.
- The backend SIMS adapter (`SeadChangeRequestSimsAdapter`) receives only the ordered key list per entity (`TrustedProjectContext.business_keys`). It has confirm and associate calls, but no reject call.
- SIMS release `v2.1.0` is deployed and has `POST /identity/binding-sets/{binding_set_uuid}/reject`.
- The existing SIMS integration tests in `backend/tests/ingesters/` use a disposable PostgreSQL allocator, not a running SIMS.

## Phase Plan

### Phase 1: Required-Value Check Before SIMS

**Goal**

Stop a Change Request run before it calls SIMS when a required target value is already known to be missing from local data.

**Focus**

- Run the required-column and required-FK checks of `project_target_ids` for values known from row data or a Core link (`system_id`) before `orchestrate_identity_assignments`.
- Leave values that come from identity assignment, a target-ID lookup, or `foreign_key_value_sources: public_id` to the check after projection.
- Keep the check after projection and its diagnostic text.

**Depends On**

- No earlier phase.

**Outputs**

- A Change Request run that fails on a known missing required value makes no SIMS call and leaves no binding set.
- A narrower set of failures that can still happen after SIMS, used by Phase 2.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-11`) A missing required value from row data stops preparation before any SIMS call, with the same diagnostic text the check after projection gives today.
- `PH1-AC-2` (from `P-AC-11`) A required FK with no Core link stops preparation before any SIMS call, with the same diagnostic text as today.
- `PH1-AC-3` (from `P-AC-11`) A required value that projection supplies, including through `foreign_key_value_sources: public_id`, is not reported early, and the run gives the same result as today.
- `PH1-AC-4` (from `P-AC-11`) Runs without an early failure give the same results and diagnostics as before the change, in validation and in dispatch.

**Validation Milestones**

- `VM-1` Ingester tests with SIMS mocked show no SIMS call and the expected diagnostic for a missing row value and a missing Core link (`PH1-AC-1`, `PH1-AC-2`).
- `VM-2` Ingester tests show that FK columns filled by projection, including `public_id` sources, are not reported early (`PH1-AC-3`).
- `VM-3` The existing Change Request ingester tests pass without changed expectations (`PH1-AC-4`).

**Task-Plan Handoff**

- Source criteria: `P-AC-11`.
- Fixed decisions: the check applies to every project; diagnostic text stays the same; the check after projection stays.
- Constraint: validation and dispatch share preparation, so both get the check.
- Risk to cover in tests: a column wrongly classified as known early blocks a valid dispatch.
- No blocking questions.

**Readiness**

Ready for a task plan.

### Phase 2: Reject An Abandoned Binding Set

**Goal**

Make a Change Request run that fails after SIMS reject its `proposed` binding set, unless confirming the set could still make the run succeed.

**Focus**

- Add a reject call to `SimsClient`, to the SIMS protocol the ingester uses (`ingesters/sead_change_request/orchestration.py`), and to `SeadChangeRequestSimsAdapter`.
- Classify failures as fixable by confirming (only rows blocked by the set) or not (an exception or SIMS error after the resolve, direct-FK diagnostics, projection diagnostics for rows the set does not block). When unsure, keep the set.
- Change the failure result after a reject: name the set, say the next run needs a new `run_id`, and drop the pending-confirmation report.
- Keep the original failure when the reject call fails, and add the set UUID.

**Depends On**

- SIMS release `v2.1.0` (deployed).
- No earlier Shape Shifter phase. It can run in parallel with Phase 1.

**Outputs**

- No failed validation or dispatch run leaves a `proposed` set that confirming cannot use.
- The confirm-and-rerun path is unchanged for sets that only wait for confirmation.

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-12`) A run with a `proposed` set that fails with an exception after the resolve, a direct-FK diagnostic, or a projection diagnostic for an unblocked row makes exactly one reject call for that set. Its result names the set, says the next run needs a new `run_id`, and has no pending-confirmation report.
- `PH2-AC-2` (from `P-AC-12`) Validation and dispatch give the same reject behavior for the same failure.
- `PH2-AC-3` (from `P-AC-13`) A run whose only failure is rows blocked by a `proposed` set makes no reject call and reports pending confirmation as today, including when its projection diagnostics come only from blocked rows.
- `PH2-AC-4` (from `P-AC-13`) A run with a `confirmed` set never makes a reject call.
- `PH2-AC-5` (from `P-AC-13`) When the reject call fails or SIMS answers `409`, the run keeps its original failure and adds a diagnostic with the set UUID.
- `PH2-AC-6` (from `P-AC-14`) Against a non-production SIMS `v2.1.0`, a run that rejected its set is followed by a run with a new `run_id` that resolves the same rows without `IdentityBindingConflict`.

**Validation Milestones**

- `VM-4` Ingester and adapter tests with SIMS mocked at the client cover each failure type, the blocked-rows-only case, a `confirmed` set, and a failed or `409` reject, in validation and dispatch (`PH2-AC-1` to `PH2-AC-5`).
- `VM-5` A run against a non-production SIMS `v2.1.0` rejects its set, and the next run with a new `run_id` resolves without conflict (`PH2-AC-6`).

**Task-Plan Handoff**

- Source criteria: `P-AC-12`, `P-AC-13`, `P-AC-14`.
- Fixed decisions: reject only `proposed` sets; never reject a set whose only problem is that it waits for confirmation; when unsure, keep the set; a failed reject never replaces the original failure.
- Constraint: projection diagnostics are needed per row to tell blocked from unblocked rows. The task plan must check what they carry today. If a diagnostic cannot be tied to an unblocked row, the run keeps the set.
- Constraint: `VM-5` needs a non-production SIMS; see Cross-Phase Rules. How the run reaches it is a task-plan decision.
- No blocking questions.

**Readiness**

Ready for a task plan.

### Phase 3: Key Check After `drop_empty_rows`

**Goal**

Make the normalizer check business keys only on rows that remain after `drop_empty_rows`, with and without unnest.

**Focus**

- Move `_check_duplicate_keys` after `drop_empty_rows` for entities without unnest, and confirm the order for entities with unnest.
- Keep the check unchanged for every row that remains.

**Depends On**

- No earlier phase.

**Outputs**

- The parent-entity pattern from the proposal (drop the row built from a missing value with `drop_empty_rows`) works without `nullable_keys` on the parent entity. Phase 4 relies on it.

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-7`) In a provider-bound project, an entity without unnest whose missing key row is removed by `drop_empty_rows` passes normalization, and the row is not in the output.
- `PH3-AC-2` (from `P-AC-7`) The same holds for an entity with unnest.
- `PH3-AC-3` (from `P-AC-7`) A missing or repeated key on a row that `drop_empty_rows` keeps still fails normalization in a bound project, as today.
- `PH3-AC-4` (from `P-AC-7`) Data validation reports no `MISSING_KEY_VALUE` for a row that `drop_empty_rows` removes.

**Validation Milestones**

- `VM-6` Core normalization tests for entities with and without unnest cover dropped and kept rows (`PH3-AC-1` to `PH3-AC-3`).
- `VM-7` A data validation test confirms that dropped rows produce no `MISSING_KEY_VALUE` (`PH3-AC-4`).
- `VM-8` The existing Core test suite passes; any changed expectation is a removed error for a dropped row (`PH3-AC-3`).

**Task-Plan Handoff**

- Source criteria: `P-AC-7`.
- Fixed decision: the order changes for every project that uses `drop_empty_rows`.
- Check: `BusinessKeyValuesValidator` reads the entity output. The task plan confirms that this output is taken after `drop_empty_rows`; if not, `PH3-AC-4` adds that change.
- No blocking questions.

**Readiness**

Ready for a task plan.

### Phase 4: `nullable_keys` Declaration, Checks And Encoding

**Goal**

Let a project declare business key columns that may be empty, keep the missing values as `NULL`, and give those rows a stable SIMS identity.

**Focus**

- The `nullable_keys` entity field, its structural validation, and its path through the API entity model and `ProjectMapper`.
- Treat every kind of missing value in a declared column as one value before the key checks.
- Presence and uniqueness rules in normalization, data validation and `business_key_errors`.
- The `null` type tag in the business ID, used by the Change Request key check and by dispatch identity.
- Guidance in `.github/instructions/shapeshifter-configuration.instructions.md`, its generated `.claude/rules` copy, and `docs/CONFIGURATION_GUIDE.md`.

**Depends On**

- Phase 1: `PH4-AC-8` expects the missing `taxon_id` to be reported before SIMS.
- Phase 2: the proposal requires the reject on failure to ship no later than dispatch with the new encoding.
- Phase 3: the parent-entity pattern in `PH4-AC-8` and in the guidance.

**Outputs**

- `nullable_keys` available to projects, documented, and safe to dispatch.

**Acceptance Criteria**

- `PH4-AC-1` (from `P-AC-1`) Structural validation reports an error when a listed column is not in `keys`, when the list covers every key column, or when the entity is a fixed entity. The field round-trips through the API model and `ProjectMapper`, and saved YAML keeps directives as written.
- `PH4-AC-2` (from `P-AC-2`) A bound project with a missing value in a declared key column passes normalization; without the declaration it fails with `MissingBusinessKeyError`.
- `PH4-AC-3` (from `P-AC-3`) Data validation reports one `MISSING_KEY_VALUE` warning per declared column with the number of missing values, and keeps the error for undeclared columns.
- `PH4-AC-4` (from `P-AC-4`) Two rows that differ only in the kind of missing value in a declared column are reported as duplicates by normalization, `NON_UNIQUE_KEYS` and `business_key_errors`.
- `PH4-AC-5` (from `P-AC-5`) A missing value in a declared column encodes as `[column, "null", ""]`. A missing value in an undeclared column, or a row with every key column missing, raises `BusinessKeyError` in the Change Request key check and in dispatch identity.
- `PH4-AC-6` (from `P-AC-6`) Business IDs of rows without missing key values are byte-identical to the current encoding.
- `PH4-AC-7` (from `P-AC-8`) Against a non-production SIMS `v2.1.0`, two dispatch runs resolve the same identity for a row with a missing declared value.
- `PH4-AC-8` (from `P-AC-9`) The end-to-end test project shaped like the Strucke case passes normalization and validation with warnings, writes no placeholder text, gives the abundance row without a material a null `abundance_element_id`, and ends with a Change Request that reports the missing `taxon_id` values before SIMS is called and is not dispatched.
- `PH4-AC-9` (from `P-AC-10`) The instruction file, its generated copy and `docs/CONFIGURATION_GUIDE.md` describe `nullable_keys`, keep the ban on hand-made placeholders, show the parent-entity pattern, and state that a missing value in a non-nullable target column blocks dispatch.

**Validation Milestones**

- `VM-9` Encoding tests cover every kind of missing value, undeclared columns, all-missing rows, and unchanged IDs for complete rows (`PH4-AC-5`, `PH4-AC-6`).
- `VM-10` Core normalization and data validation tests cover declared and undeclared columns, duplicates across kinds of missing value, and the structural errors (`PH4-AC-1` to `PH4-AC-4`).
- `VM-11` Backend tests cover the API model and `ProjectMapper` round trip, and the Change Request key check and dispatch identity with a declared column (`PH4-AC-1`, `PH4-AC-4`, `PH4-AC-5`).
- `VM-12` The end-to-end test project gives the results in `PH4-AC-8`.
- `VM-13` Two dispatch runs against a non-production SIMS `v2.1.0` resolve the same identity (`PH4-AC-7`).
- `VM-14` The guidance is updated in the instruction source, the generated copy matches it, and `docs/CONFIGURATION_GUIDE.md` covers the four points (`PH4-AC-9`).

**Task-Plan Handoff**

- Source criteria: `P-AC-1` to `P-AC-6`, `P-AC-8` to `P-AC-10`.
- Fixed decisions: data stays `NULL`; `null` type tag; `BUSINESS_ID_FORMAT_VERSION` stays `1`; `nullable_keys` is a proper subset of `keys` on normal entities only; it is not part of the SIMS contract.
- Constraint: the proposal ships the declaration, checks, encoding and guidance together. The task plan may order work items, but the phase completes only when all of them are done.
- Constraint: `business_key_errors` and the backend adapter must learn which columns are declared. The adapter receives only the ordered key list today (`TrustedProjectContext.business_keys`); how the declaration reaches both is a task-plan decision.
- Constraint: edit only `.github/instructions/`, then regenerate `.claude/rules` with `make claude-rules`.
- No blocking questions.

**Readiness**

Ready for a task plan once Phases 1 to 3 are complete.

## Cross-Phase Rules

- Run checks that need a real SIMS (`VM-5`, `VM-13`) against a non-production SIMS `v2.1.0` with a disposable identity database. The deployed instance issues real IDs that reach production, and a reject uses them up.
- Keep today's results for projects that do not use the new behavior: Change Request results without an early failure, business IDs of complete rows, and normalization of entities without `drop_empty_rows`. A changed expectation in an existing test needs a reason from the proposal.
- Phase 4 does not ship before Phases 1 and 2.
- Update documentation only for behavior that has shipped.

## Validation Strategy

- Unit tests for the business ID encoding and the failure classification.
- Ingester and adapter tests with SIMS mocked at the client for Phases 1 and 2.
- Core normalization and data validation tests for Phases 3 and 4.
- Backend tests for the API model, `ProjectMapper`, and dispatch identity.
- One end-to-end test project shaped like the Strucke case, in Phase 4.
- Checks against a non-production SIMS for `P-AC-8` and `P-AC-14`.
- The full test suite at the end of each phase, so earlier phases keep their results.

Exact commands, test files and fixtures belong in each phase's task plan.
