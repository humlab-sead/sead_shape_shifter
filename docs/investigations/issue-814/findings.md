# Investigation findings: #814

**Brief:** [Issue #814](https://github.com/humlab-sead/sead_shape_shifter/issues/814)  
**Status:** Conclusive  
**Environment / baseline:** `dec-23rd-house-cleaning` at `b23d70fc`; `origin/main` is `v2.18.0`. Checked 2026-12-23.

## Executive summary

The reported identity-loss bug is fixed in the current code and in `origin/main` v2.18.0. Running the issue's exact parent/child example now preserves parent `system_id` values `7, 3` and public IDs `53, 54`; the child's `method_id` values remain `7, 3`. The fix commit, `5808222` (`fix(core): keep stored ids of fixed entities after backend saves`), is included from tag `v2.10.0` onward.

GitHub still lists #814 as open. The issue can be closed as fixed for versions containing that commit. Deployments older than v2.10.0 were not inspected and may still have the problem. The existing regression tests cover inline rows, CSV/Parquet `@load:` rows, child references, and append behavior, but do not explicitly test `drop_duplicates`.

## Verified observations and reproduction

The issue's exact `method` and `sample` configuration was normalized in memory using `ShapeShiftProject(cfg=...)` and `ShapeShifter.normalize()`, without a mapping sidecar. The result was:

```text
method: system_id=7, method_id=53, name=Sampling
method: system_id=3, method_id=54, name=Digging
sample: system_id=1, sample_id=null, code=S1, method_id=7
sample: system_id=2, sample_id=null, code=S2, method_id=3
```

The parent's saved IDs are retained, and both child references match a parent `system_id`. The child's null `sample_id` is expected in this no-sidecar example and is separate from the reported parent-ID loss.

## Evidence ledger

| ID | Observation or test | Source | Result | Assessment |
| --- | --- | --- | --- | --- |
| E1 | Issue state and discussion | GitHub [#814](https://github.com/humlab-sead/sead_shape_shifter/issues/814), checked 2026-12-23 | State is `OPEN`; no comments. A repository PR search for `814` returned no results. | Verified |
| E2 | Fix commit and release reach | Commit [`5808222`](https://github.com/humlab-sead/sead_shape_shifter/commit/580822206c5a51792d750cab72d18ec5a61cc1e6); local refs and tags | Commit dated 2026-11-26 is present on `origin/dev` and `origin/main`; first containing tag is `v2.10.0`. `origin/main` points to `v2.18.0`. | Verified |
| E3 | Fixed entities include stored identity fields when their full rows contain them | [`model.py`](../../../src/model.py#L461), [`fixed_entity_types.py`](../../../src/types/fixed_entity_types.py#L60) | `TableConfig.columns` adds stored identity fields for applicable fixed entities; the helper recognizes full-width positional rows. | Verified |
| E4 | Loader uses the effective fixed columns and only generates `system_id` when absent | [`fixed_loader.py`](../../../src/loaders/fixed_loader.py#L25) | Stored identity values remain in the loaded table rather than being replaced by generated values. | Verified |
| E5 | Regression coverage preserves non-sequential IDs and child references | [`test_fixed_identity_columns.py`](../../../tests/integration/test_fixed_identity_columns.py#L69), [child-reference test](../../../tests/integration/test_fixed_identity_columns.py#L92) | Inline and file-backed values retain stored IDs; a child FK reference remains within the parent's stored IDs. | Verified |
| E6 | Optional-path coverage | [`test_fixed_identity_columns.py`](../../../tests/integration/test_fixed_identity_columns.py#L80), [append test](../../../tests/integration/test_fixed_identity_columns.py#L164) | File-backed `@load:` rows are tested for CSV and Parquet; append behavior is also tested. There is no explicit `drop_duplicates` case in this file. | Verified |
| E7 | `drop_duplicates` diagnostic | [`drop.py`](../../../src/transforms/drop.py#L16), [`model.py`](../../../src/model.py#L507) | With functional-dependency checking disabled, deduplication retained the first row's stored IDs (`7`, `53`). With the default check enabled, conflicting IDs for the same `name` raised `FunctionalDependencyError`; this is a separate data-consistency check. | Verified |

## Root-cause assessment

**Confirmed original mechanism:** Fixed rows could contain positional `system_id` and public-ID values even when `columns` listed only data fields. The effective column list did not include those stored identity fields, so later normalization could generate a new `system_id` and an empty public-ID column.

**Confirmed resolution:** Commit `5808222` changes the effective columns for fixed entities when stored rows contain identity values. The test added with that commit checks non-sequential IDs and a child reference; the current exact reproduction confirms the reported output is corrected.

## Impact and extent

**Confirmed affected case before the fix:** Full positional fixed rows with identity fields omitted from `columns` could lose those fields during normalization, breaking child references that used the stored `system_id`.

**Current code:** The exact issue case is corrected on the checked branch and `origin/main` v2.18.0. The fix is in tags from `v2.10.0` onward.

**Unverified:** No deployed environment or project data was inspected. Versions predating the fix may still be affected.

## Remediation options

| Option | Benefits | Risks / compatibility | Prerequisites / validation |
| --- | --- | --- | --- |
| Close #814 as fixed for versions containing `5808222`. | Aligns issue tracking with the verified code and release state. | Users on older deployments may still encounter the bug. | Confirm deployment version when assessing a specific affected project. |
| Add a focused `drop_duplicates` regression case separately. | Completes the additional test coverage suggested in the issue. | Conflicting IDs for duplicate keys may intentionally fail functional-dependency validation. | Define the intended FD-check behavior in the fixture; test both retained IDs and the expected conflict case. |

**Recommended next step:** Close #814 as fixed, noting the fix commit and that the `v2.10.0` tag contains it. If an older deployment is reported, check its version before treating the issue as resolved there.

**Prevention / regression detection:** Keep the existing non-sequential-ID and child-reference assertions. Add a separate deduplication test only with an explicit expectation for functional-dependency validation.

## Unresolved questions and blockers

- Whether any specific deployment or project is running a version earlier than `v2.10.0` was not checked.
- The intended treatment of duplicate business keys with differing stored identity values should be decided before adding a `drop_duplicates` regression test.

## Verification record

- `rtk uv run pytest -q tests/integration/test_fixed_identity_columns.py` — **23 passed**.
- Ran the issue's exact parent/child configuration through `ShapeShifter.normalize()` — stored parent IDs and child references were preserved.
- Ran a deduplication diagnostic with `check_functional_dependency: False` — first row's stored IDs were preserved. With the default FD check and conflicting IDs for the same key, normalization raised `FunctionalDependencyError`.
- Read-only checks of GitHub issue state, commit history, `origin/main`, and release tags. No source code, issue state, or deployment was changed.

## References

- [Issue #814](https://github.com/humlab-sead/sead_shape_shifter/issues/814)
- [Fix commit `5808222`](https://github.com/humlab-sead/sead_shape_shifter/commit/580822206c5a51792d750cab72d18ec5a61cc1e6)
- [`src/model.py`](../../../src/model.py)
- [`src/types/fixed_entity_types.py`](../../../src/types/fixed_entity_types.py)
- [`src/loaders/fixed_loader.py`](../../../src/loaders/fixed_loader.py)
- [`tests/integration/test_fixed_identity_columns.py`](../../../tests/integration/test_fixed_identity_columns.py)
