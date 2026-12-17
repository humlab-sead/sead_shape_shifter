# Nullable Business Keys: Phase 3 Task Plan

Task plan for **Phase 3: Key Check After `drop_empty_rows`** of the [phase plan](NULLABLE_BUSINESS_KEYS_PHASE_PLAN.md#phase-3-key-check-after-drop_empty_rows). Source proposal: [Allow Declared Business Key Columns To Hold NULL](NULLABLE_BUSINESS_KEYS.md), section 3 and `P-AC-7`.

## Phase Summary

- **Goal:** Make the normalizer check business keys only on rows that remain after `drop_empty_rows`, with and without unnest.
- **Readiness:** **Validated.** The phase is marked ready and the change is one reordering in `ShapeShifter._process_entity`. The phase plan's check on data validation input is answered below: no extra change is needed.
- **Dependencies:** None. Phase 4 relies on the output for its parent-entity pattern.
- **Fixed decision:** the order changes for every project that uses `drop_empty_rows`. Every row that remains is checked as today.

Acceptance criteria:

1. [x] `PH3-AC-1` (from `P-AC-7`) In a provider-bound project, an entity without unnest whose missing key row is removed by `drop_empty_rows` passes normalization, and the row is not in the output.
2. [x] `PH3-AC-2` (from `P-AC-7`) The same holds for an entity with unnest.
3. [x] `PH3-AC-3` (from `P-AC-7`) A missing or repeated key on a row that `drop_empty_rows` keeps still fails normalization in a bound project, as today.
4. [x] `PH3-AC-4` (from `P-AC-7`) Data validation reports no `MISSING_KEY_VALUE` for a row that `drop_empty_rows` removes.

## Repository Findings

**Repository basis:** branch `dev` at `3ac8050d`, planned 2026-12-17. The uncommitted changes are the proposal and the phase plan; they were used as inputs.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/normalizer.py::ShapeShifter._process_entity` | For each entity: delayed `drop_duplicates`, then `_check_duplicate_keys`, then `drop_empty_rows` unless it was already applied. With unnest, `_drop_empty_rows_if_ready` runs right after unnest, before the `after_unnest` link pass. | Moving the `_check_duplicate_keys` call after the final `drop_empty_rows` block covers both paths. |
| `src/normalizer.py::ShapeShifter._drop_empty_rows_if_ready` | Applies only a list or mapping subset whose columns all exist right after unnest. It returns `False` for `drop_empty_rows: true` or for a subset with a column added later, for example by the `after_unnest` link. | With unnest, those cases are checked before the drop today. The reorder fixes them; the early path is already correct. |
| `src/normalizer.py::ShapeShifter.get_subset` | Calls `SubsetService.get_subset(..., drop_empty=False)`. | The normalizer does not drop empty rows during extraction. `_process_entity` is the only place that does. |
| `src/normalizer.py::ShapeShifter._check_duplicate_keys` | Raises `MissingBusinessKeyError` for a missing or repeated key in a bound project when `enforce_business_keys` is true; otherwise logs. Uses `find_missing_key_values` and `DataFrame.duplicated`. | Logic unchanged. Its docstring does not state the order relative to `drop_empty_rows`; add it. |
| `src/transforms/drop.py::drop_empty_rows` | Replaces `""` with `NA` in the subset and drops rows where all subset columns are `NA`. Whitespace-only text is **not** treated as empty; this was confirmed by running it with `["x", "", "  ", None]`, which keeps `"  "`. | A whitespace-only key value survives `drop_empty_rows` and still fails the key check (`PH3-AC-3`). The proposal (Current Behavior and section 3) states this limit. See Risks. |
| `backend/app/validators/data_validation_orchestrator.py` (`FullDataFetchStrategy`, `SinglePassDataFetchStrategy`, `PreviewDataFetchStrategy`, `TableStoreDataFetchStrategy`) | Every strategy reads the entity from a normalizer `table_store`, filled by `_process_entity` with `enforce_business_keys=False` (`backend/app/services/shapeshift_service.py`). `BusinessKeyValuesValidator` runs on that frame. | The validator already sees output after `drop_empty_rows`, so `PH3-AC-4` holds today. It needs a test, not a code change. |
| `tests/process/test_business_key_values.py` | Helper `_normalizer(keys, source, monkeypatch, bound, enforce)` builds a one-entity project and mocks `get_subset`; `_process_site` runs `_process_entity`. It cannot pass `drop_empty_rows` or `unnest` today. | Extend the helper with an optional extra-config argument. |
| `tests/process/test_shapeshifter.py::test_process_entity_marks_after_unnest_pass` | Shows an unnest entity config (`id_vars`, `value_vars`, `var_name`, `value_name`) run through `_process_entity` with a mocked `get_subset`. | Template for the unnest cases. |
| `.github/instructions/features/execution.instructions.md` step 6 (generated copy `.claude/rules/features/execution.md`); `docs/CONFIGURATION_GUIDE.md` (`keys` and `drop_empty_rows` entries) | Step 6 says: run delayed `drop_duplicates`, check duplicate keys, apply `drop_empty_rows`. The guide's `drop_empty_rows` "Stage" note and key rule do not mention the key check. | Update the instruction source and regenerate the copy with `make claude-rules`. Add one sentence each to the two guide entries. |

## Scope

**In scope:**

- Moving the key check after `drop_empty_rows` in `_process_entity`.
- Core tests for entities with and without unnest, and for data validation input.
- The execution instruction and its generated copy.
- The two `docs/CONFIGURATION_GUIDE.md` entries.

**Out of scope:**

- `nullable_keys` and every other Phase 4 change.
- Changing what `drop_empty_rows` treats as empty, including whitespace-only text (see Risks).
- Fixed entities and data validation code.

**Affected:** Core normalizer, Core tests, configuration guide, one instruction file and its generated copy. No backend, ingester, API or schema change.

## Work Breakdown

### Area 1: Check Keys After `drop_empty_rows`

**Objective:** Rows that `drop_empty_rows` removes never reach the key check; every remaining row is checked as today.

**Affected code:** `src/normalizer.py::ShapeShifter._process_entity`, `ShapeShifter._check_duplicate_keys` (docstring); `tests/process/test_business_key_values.py`.

**Dependencies:** None.

- [x] `T1.1` **Change:** Call `_check_duplicate_keys` after the final `drop_empty_rows` block.
  - **Target:** `src/normalizer.py::ShapeShifter._process_entity`.
  - **Current → required:** The order is `drop_duplicates` (delayed), key check, `drop_empty_rows` (if not applied). It becomes `drop_duplicates` (delayed), `drop_empty_rows` (if not applied), key check. Nothing else moves; `system_id`, `public_id` and the mapping sidecar links still come after the key check.
  - **Implementation:** Swap the `self._check_duplicate_keys(entity, table_cfg)` line with the `if table_cfg.drop_empty_rows and not drop_empty_rows_applied:` block. Add one sentence to the `_check_duplicate_keys` docstring: it runs after `drop_empty_rows`, so rows the project drops are not checked.
  - **Constraints:** Error text, warning text, enforcement and provider-bound rules stay the same.
  - **Validation:** `V-1`, `V-3`.
- [x] `T1.2` **Change:** Add normalization tests for dropped and kept rows, with and without unnest.
  - **Target:** `tests/process/test_business_key_values.py`. Extend `_normalizer` with a keyword `entity_config: dict | None = None` that is merged into the `site` entity config. Add a **NEW** class `TestKeyCheckAfterDropEmptyRows`.
  - **Implementation:** Cases are listed under `V-1`. Follow `test_process_entity_marks_after_unnest_pass` for the unnest config.
  - **Validation:** `V-1`.
- [x] `T1.3` **Change:** Add a data validation test for dropped rows.
  - **Target:** `tests/process/test_business_key_values.py`, **NEW** test in `TestKeyCheckAfterDropEmptyRows`.
  - **Implementation:** Normalize with `enforce=False`, as the data validation strategies do. Then call `BusinessKeyValuesValidator.validate(output, keys, "site", bound=True)` from `src/validators/data_validators.py` and assert `[]`. Add a control case: the same data without `drop_empty_rows` gives one `MISSING_KEY_VALUE` error.
  - **Validation:** `V-2`.

**Completion evidence:** `V-1` and `V-2` pass, and `V-3` shows no changed expectation in existing tests.

### Area 2: Documentation

**Objective:** The stage order and the configuration guide describe the new order.

**Affected files:**

- `.github/instructions/features/execution.instructions.md`
- `.claude/rules/features/execution.md` (generated)
- `docs/CONFIGURATION_GUIDE.md`

**Dependencies:** `T1.1`.

- [x] `T2.1` **Change:** Update step 6 of "Order Inside `_process_entity()`".
  - **Target:** `.github/instructions/features/execution.instructions.md`, then run `make claude-rules` to regenerate `.claude/rules/features/execution.md`.
  - **Current → required:** "Run delayed `drop_duplicates`, check duplicate keys, apply `drop_empty_rows` if not already applied." becomes "Run delayed `drop_duplicates`, apply `drop_empty_rows` if not already applied, then check business keys on the remaining rows."
  - **Constraints:** Edit only the source; never edit the generated file by hand.
  - **Validation:** `V-4`.
- [x] `T2.2` **Change:** State the order in the configuration guide.
  - **Target:** `docs/CONFIGURATION_GUIDE.md`, the `keys` entry ("Key values must be present and unique") and the `drop_empty_rows` entry ("Stage").
  - **Implementation:** In `keys`, add: "The check runs after `drop_empty_rows`, so a row that `drop_empty_rows` removes is not checked." In `drop_empty_rows`, add the same order to the "Stage" note, and state that whitespace-only text is not treated as empty.
  - **Validation:** `V-4`.

**Completion evidence:** `make check-claude-rules` reports the rules up to date; the guide entries state the order.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH3-AC-1` | `T1.1`, `T1.2` | `V-1` | Bound project, no unnest, `drop_empty_rows: ["EVNr"]`, rows with `None` and `""` in `EVNr`: no error; output has only the complete rows |
| `PH3-AC-2` | `T1.1`, `T1.2` | `V-1` | Unnest entity, both the early path (subset available after unnest) and the late path: no error; dropped rows are absent |
| `PH3-AC-3` | `T1.1`, `T1.2` | `V-1`, `V-3` | Missing key on a kept row (subset on another column; whitespace-only value) and a repeated key on kept rows still raise `MissingBusinessKeyError`; existing tests unchanged |
| `PH3-AC-4` | `T1.3` | `V-2` | `BusinessKeyValuesValidator` returns `[]` for output with dropped rows; the control case gives one `MISSING_KEY_VALUE` |

## Validation And Testing

Run from the repository root. Use `-o addopts="-n auto"` to see the summary line.

| ID | Check and target | Command or method | Covers | Expected result | Baseline (2026-12-17) |
|---|---|---|---|---|---|
| `V-1` | **NEW** `TestKeyCheckAfterDropEmptyRows` in `tests/process/test_business_key_values.py`, bound project, `enforce=True`. Cases: (a) no unnest, keys `["Fustel", "EVNr"]`, `drop_empty_rows: ["EVNr"]`, `EVNr = ["1", None, ""]`: passes, output `EVNr == ["1"]`; (b) as (a) with two dropped rows that would also be repeated keys: passes; (c) unnest early path: keys `["site_code", "variable", "value"]`, `unnest` melts `measure_a` and `measure_b`, `drop_empty_rows: ["value"]`, one measure `None`: passes, melted row absent; (d) unnest late path: same as (c) with `ShapeShifter._drop_empty_rows_if_ready` patched to return `False`, as happens when the subset includes a column added by the `after_unnest` link: passes, row absent (fails before `T1.1`); (e) kept row with a missing key: `drop_empty_rows: ["Fustel"]` and `EVNr = None` on a row with `Fustel` set: raises `MissingBusinessKeyError` naming `EVNr`; (f) whitespace-only `EVNr = "  "` with `drop_empty_rows: ["EVNr"]`: row kept, raises; (g) repeated key on kept rows with `drop_empty_rows` set: raises | `uv run pytest tests/process/test_business_key_values.py -o addopts="-n auto"` | `PH3-AC-1`–`PH3-AC-3` | All pass. Cases (a), (b) and (d) fail on the current code | Existing file passes (in the 100 below); new cases not written |
| `V-2` | **NEW** validator case (`T1.3`) in the same file | Same command as `V-1` | `PH3-AC-4` | Pass: `[]` with `drop_empty_rows`, one `MISSING_KEY_VALUE` without | Not run: test not written |
| `V-3` | Regression: key, drop and validator tests, then the full suites | `uv run pytest tests/process/test_business_key_values.py tests/transforms/test_drop_duplicates.py tests/validators/test_data_validators.py backend/tests/validators/test_data_validation_orchestrator.py -o addopts="-n auto"`; `uv run pytest tests -o addopts="-n auto"`; `uv run pytest backend/tests -o addopts="-n auto"` | `PH3-AC-3`, existing behavior | No new failures. The only allowed changed expectation is a removed error for a row that `drop_empty_rows` drops; record any such test here | Focused: 100 passed. Core: 2684 passed, 1 skipped. Backend: 3630 passed, 39 skipped, 1 order-dependent failure in `test_project_service.py::TestProjectService::test_load_configuration_multiple_entities` (passes alone and with its file) |
| `V-4` | Generated rules in sync; lint and doc links | `make claude-rules` then `make check-claude-rules`; `make lint` | `T2.1`, `T2.2` | Rules up to date; no new lint or link findings | `make check-claude-rules`: 37 rule files up to date. `make lint` not run because `tidy` rewrites files |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Reordered key check | `src/normalizer.py::ShapeShifter._process_entity`; `_check_duplicate_keys` docstring | `T1.1` | `V-1` cases (a), (b) and (d) pass |
| Normalization and validation tests | `tests/process/test_business_key_values.py` (`_normalizer` extended; **NEW** `TestKeyCheckAfterDropEmptyRows`) | `T1.2`, `T1.3` | `V-1`, `V-2` |
| Stage order instruction | `.github/instructions/features/execution.instructions.md`; regenerated `.claude/rules/features/execution.md` | `T2.1` | `V-4` |
| Configuration guide | `docs/CONFIGURATION_GUIDE.md` (`keys`, `drop_empty_rows`) | `T2.2` | `V-4` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Check keys after `drop_empty_rows` | Done | None | `T1.1`–`T1.3` done; `V-1`, `V-2`, `V-3` pass (see Execution Record) |
| Area 2: Documentation | Done | Area 1 | `T2.1`, `T2.2` done; `make check-claude-rules` passes |

## Definition Of Done

- [x] `PH3-AC-1`–`PH3-AC-3`: `V-1` passes; cases (a), (b) and (d) were seen failing before `T1.1`.
- [x] `PH3-AC-4`: `V-2` passes.
- [x] `V-3` shows no new failures; the one changed expectation is listed in the Execution Record (it is a stage-order swap, not a removed error, and was approved).
- [x] `V-4` passes; the instruction source, its generated copy and the guide describe the new order.
- [ ] This plan's checkboxes and Progress Tracker are updated, and the phase plan's Phase 3 is marked complete in the same change.
- [x] If the repository differs from the findings above, stop and report the difference instead of changing the design.

## Execution Record

Executed 2026-12-17 on branch `dev`, starting from a clean working tree.

- **`V-1`, `V-2`:** Before `T1.1`, cases (a), (b) and (d) failed, as did case (g) (it hit the missing-value error first). After `T1.1`: `uv run pytest tests/process/test_business_key_values.py -o addopts="-n auto"` gives 19 passed (10 existing, 9 new).
- **`V-3`:** the four focused files pass (109 passed). Core suite: 2693 passed, 1 skipped. Backend suite: 3684 passed, 40 skipped, 1 failed, the known order-dependent `test_project_service.py::TestProjectService::test_load_configuration_multiple_entities` (same as baseline; 119 passed when its file runs alone).
- **Changed expectation (approved by the user):** `tests/process/test_shapeshifter.py::test_process_entity_post_link_stages_match_the_baseline_projection_contract` lists the stages after the last link in order. `T1.1` swaps `_check_duplicate_keys` and `drop_empty_rows`, so its expected list swapped those two entries. This is not a removed error for a dropped row. `backend/app/services/link_baseline_service.py::build_replay_project` sets `keys = []`, so the swap does not change the link baseline.
- **`V-4`:** `make claude-rules` regenerated `.claude/rules/features/execution.md`; `make check-claude-rules` reports 37 rule files up to date. `black --check` and `isort --check` pass on `src/normalizer.py` and `tests/process/test_business_key_values.py`. `make lint` was not run because `tidy` rewrites files.
- **Acceptance criteria with evidence:** `PH3-AC-1` and `PH3-AC-2` (`V-1`), `PH3-AC-3` (`V-1` cases (e)–(g) and `V-3`), `PH3-AC-4` (`V-2`).

## Risks And Open Questions

- **Whitespace-only values are not dropped.** `drop_empty_rows` treats `""` and nulls as empty, not whitespace-only text, while `is_missing_key_value` treats all three as missing. A whitespace-only key value survives the drop and still fails the key check. Phase 3 keeps this (case (f)), because changing what `drop_empty_rows` drops would affect every project that uses it. The proposal text has been corrected to say so (Current Behavior, section 3 and Alternatives Considered). It matters for Phase 4's parent-entity pattern, where a material may be whitespace-only. **Recommended resolution in Phase 4:** either accept the limit and document it, or make `drop_empty_rows` treat whitespace-only text as empty, as a separate, documented behavior change. Issue [#955](https://github.com/humlab-sead/sead_shape_shifter/issues/955) tracks this decision. Phase 3 is not blocked.
- **A project that relied on the error loses it.** Projects that use `drop_empty_rows` on a key column no longer get a key error for rows they drop. The proposal accepts this.
- **Late-path test uses a patch.** Case (d) patches `_drop_empty_rows_if_ready` to reach the late path. A test without the patch would need a second entity and an `after_unnest` link whose output column is in the drop subset. The patch keeps the test small; the late-path code it reaches is the same line `T1.1` moves.
