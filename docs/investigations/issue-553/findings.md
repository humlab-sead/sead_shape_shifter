# Investigation findings: #553

**Brief:** [Issue #553](https://github.com/humlab-sead/sead_shape_shifter/issues/553), “Support supplied system_id values for non-fixed entities”
**Status:** Conclusive
**Environment / baseline:** `humlab-sead/sead_shape_shifter`, branch `dec-23rd-house-cleaning`, HEAD `6274322c67879d8ece270762a7877a338d469672`; checked 2026-12-23.

## Executive summary

**Issue #553 is not fixed in the inspected checkout.** Non-fixed entities may retain a supplied `system_id`, and structural validation allows the configuration with a warning. However, the runtime still does not validate those IDs as positive, unique integers. The integrity specification explicitly skips non-fixed entities, and the configuration guide documents that limitation.

The change lets workflows proceed with source-supplied IDs, but it does not meet the issue's requested validation and row-shaping behavior. The issue remains open on GitHub.

## Verified observations and reproduction

- `NonFixedIdentityColumnsSpecification` adds a warning when a non-fixed entity lists `system_id` in `columns`; it does not add an error. The warning states that runtime preserves the values but does not check them for positive, unique integer values (`src/specifications/entity.py:513-534`).
- `FixedEntitySystemIdSpecification` returns successfully for any entity whose type is not `fixed`, so its null, type, positivity, and uniqueness checks do not apply to non-fixed entities (`src/specifications/entity.py:537-557`).
- The SQL loader generates IDs only when the loaded data does not already contain the configured `system_id` column (`src/loaders/sql_loaders.py:211-212`). This supports preservation, not integrity validation.
- The guide describes the same limitation and characterizes source-supplied IDs as appropriate only when intentional and stable (`docs/CONFIGURATION_GUIDE.md:220`).
- The focused tests assert that a SQL entity with `system_id` in `columns` passes with a warning (`tests/specifications/test_entity.py:748-768`). The integrity tests below that class exercise fixed entities, not non-fixed source rows (`tests/specifications/test_entity.py:812-906`).
- The issue's October 15, 2026 comment calls the warning-only behavior interim and reports that the Arbodat run passed structural validation but later failed for a separate null `site_location.EVNr`. That comment does not establish that the requested ID-integrity behavior was implemented.

## Evidence ledger

| ID | Observation or test | Source | Result | Assessment |
| --- | --- | --- | --- | --- |
| E1 | GitHub issue state | [Issue #553](https://github.com/humlab-sead/sead_shape_shifter/issues/553) | Open at the time checked | Verified |
| E2 | Non-fixed identity configuration check | `src/specifications/entity.py:513-534` | Emits a warning; supplied IDs are not validated | Verified |
| E3 | ID integrity specification | `src/specifications/entity.py:537-557` | Returns without checking non-fixed entities | Verified |
| E4 | SQL loading behavior | `src/loaders/sql_loaders.py:211-212` | Preserves a present ID column; generates IDs only when absent | Verified |
| E5 | Documented behavior | `docs/CONFIGURATION_GUIDE.md:220` | Explicitly says positive/unique checks are absent for non-fixed IDs | Verified |
| E6 | Focused specification tests | `tests/specifications/test_entity.py:748-768,812-906` | Warning behavior is tested; integrity cases shown are for fixed entities | Verified |

## Timeline or causal chain

The current warning was introduced in code on 2026-10-15 (`git blame` for `src/specifications/entity.py:514-529`). On that date, the issue comment described it as an interim change. The same warning-only behavior and limitation remain in the inspected checkout.

## Root-cause assessment

**Confirmed mechanism:** the non-fixed configuration specification treats a supplied `system_id` as a warning, while the separate integrity specification is guarded to run only for fixed entities. Thus, source values can pass structural validation and be preserved without the required runtime integrity checks.

| Hypothesis | Supporting evidence | Contrary evidence / checks | Status |
| --- | --- | --- | --- |
| The request was fully implemented after the interim warning | None found in the inspected source or focused tests | Current code and documentation still explicitly state the checks are absent; issue remains open | Ruled out for this checkout |
| Supplied source IDs are preserved | The SQL loader generates only when the column is missing; the non-fixed warning states values are preserved | This does not establish the requested checks after filters, deduplication, unnesting, or append | Verified, with limited scope |

## Impact and extent

**Confirmed affected cases:** Non-fixed entities that supply `system_id` can proceed with values that this validation path does not check for nulls, invalid types, non-positive values, or duplicates.

**Potential wider impact:** Any downstream FK link that uses those values may be unstable or invalid if the source IDs are malformed or duplicated. The exact effects of filters, deduplication, unnesting, and append were not reproduced in this check. The Arbodat `relative_ages` example is described in the issue but was not rerun here.

## Remediation options

| Option | Benefits | Risks / compatibility | Prerequisites / validation |
| --- | --- | --- | --- |
| Keep the warning-only behavior | Preserves current workflows and supplied values | Does not satisfy #553; invalid IDs can pass without an error | Treat as an explicit interim limitation |
| Add integrity validation for supplied IDs on final non-fixed entity rows | Meets the requested integrity behavior while preserving automatic generation when IDs are absent | Validation timing must account for filters, deduplication, unnesting, and append; invalid values must not be silently replaced | Decide null handling and computed-ID support; test valid Excel IDs, generated-ID default, invalid/duplicate IDs, row shaping, FK linking, and downstream identity |

**Recommended next step:** Implement and test final-row integrity validation for non-fixed entities before treating #553 as fixed. Keep automatic generation as the default when no source `system_id` is supplied, and report invalid supplied IDs rather than replacing them.

**Prevention / regression detection:** Add focused tests for an Excel source with stable supplied IDs, generated IDs when the source column is absent, invalid and duplicate IDs, and row-shaping cases from the issue. Verify linked FK values still refer to the supplied parent `system_id` values.

## Unresolved questions and blockers

- Should supported supplied IDs include only source columns, or computed values as well?
- How should nulls behave, and at which final processing stage should validation run?
- What should validation do when filtering, deduplication, unnesting, or append changes the rows associated with supplied IDs?
- The original Arbodat workbook was not executed in this check; its reported 17 IDs and processing behavior were not independently reproduced.

## Verification record

- `gh issue view 553 --repo humlab-sead/sead_shape_shifter --json number,title,body,state,labels,closedAt,comments,url` — issue returned as **OPEN**.
- `rtk uv run pytest tests/specifications/test_entity.py -k 'system_id' -q` — **11 passed**.
- An earlier malformed invocation (`uv run rtk pytest ...`) collected no tests; it is not counted as validation.
- No end-to-end Excel pipeline test was run.

## References

- [Issue #553](https://github.com/humlab-sead/sead_shape_shifter/issues/553)
- [Issue comment describing the warning as interim](https://github.com/humlab-sead/sead_shape_shifter/issues/553#issuecomment-6189896581)
- `src/specifications/entity.py:513-557`
- `src/loaders/sql_loaders.py:211-212`
- `tests/specifications/test_entity.py:748-768,812-906`
- `docs/CONFIGURATION_GUIDE.md:220`
