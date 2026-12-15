# Investigation findings: missing source value blocks a New decision

**Brief:** User-provided screenshot and question about staging a New decision in the reconciliation workspace.
**Status:** Conclusive
**Environment / baseline:** `humlab-sead/sead_shape_shifter`, branch `feat/add-shared-identity-request-support`, commit `9f339b1d`

## Executive summary

This is a frontend validation bug, not an error in the checked target-model definition or SEAD column. When an optional source column is absent, the dialog displays “Source: not present” and treats its value as JavaScript `undefined`. The scalar check then rejects that value and disables “Save as New”.

The standard target model defines `feature_type_description` as a nullable string, and the SEAD schema reference defines the matching database column as nullable text. Backend curation validation also accepts a missing value when the column is not required. The dialog should allow an absent optional source value to remain omitted.

Issue [#891](https://github.com/humlab-sead/sead_shape_shifter/issues/891) was filed, and the frontend validation fix and regression tests have now been implemented.

## Verified observations and reproduction

The supplied screenshot shows:

- `feature_type_description` has no “required” label and shows `Source: not present`.
- “Use source” is selected.
- The dialog reports `Target column 'feature_type_description' must have a scalar value.`
- “Save as New” is disabled.

This behavior was reproduced with a temporary component test: provide an optional `description` column but omit `description` from `sourceValues`. The dialog showed “Source: not present”, displayed the same scalar-value error, and disabled the save button. The temporary test was removed after the run.

## Evidence ledger

| ID | Observation or test | Source | Result | Assessment |
| --- | --- | --- | --- | --- |
| E1 | The workspace passes the normalized target-row values to the dialog; the backend includes only columns actually present in the target row. | [ReconciliationWorkspace.vue](../../../frontend/src/components/reconciliation/ReconciliationWorkspace.vue#L475); [service.py](../../../backend/app/services/reconciliation/service.py#L448) | An absent source column is absent from `sourceValues`, so the dialog reads `undefined`. | Verified |
| E2 | The dialog renders an undefined source value as “not present”. | [NewDecisionCurationDialog.vue](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L201) | Matches the screenshot. | Verified |
| E3 | In “Use source” mode, the dialog returns the source value. The scalar check rejects any non-null value whose type is not string, number, or boolean. | [NewDecisionCurationDialog.vue](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L247); [NewDecisionCurationDialog.vue](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L259) | `undefined !== null`, and its type is not in the accepted list, so the exact displayed error is returned. | Verified |
| E4 | The save button is disabled whenever `formError` is set; source-mode values are otherwise omitted from the curated override payload. | [NewDecisionCurationDialog.vue](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L124); [NewDecisionCurationDialog.vue](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L319) | The UI blocks before saving, although “Use source” does not need to submit an override. | Verified |
| E5 | The standard model defines `feature_type_description` as `type: string`, `nullable: true`, with no `required: true`; the target-model schema defaults `required` to false. The project copy checked has the same definition. | [sead_standard_model.yml](../../../resources/target_models/sead_standard_model.yml#L3780); [ColumnSpec](../../../src/target_model/models.py#L41); [arbodat-rebecka/sead_standard_model.yml](../../../data/projects/arbodat-rebecka/sead_standard_model.yml#L1274) | The checked model definitions permit the value to be absent. | Verified |
| E6 | The schema reference lists `tbl_feature_types.feature_type_description` as nullable `text`. | [columns.csv](../../../docs/sead/columns.csv#L286) | The checked database schema agrees with the model. | Verified |
| E7 | Backend validation only reports an absent value when its target-model column is required. | [curation.py](../../../src/reconciliation/curation.py#L78) | An absent value for this non-required column is accepted by the backend curation validator. | Verified |
| E8 | A temporary component test exercised the screenshot state. | `NewDecisionCurationDialog.test.ts` (temporary test, removed after execution) | The exact error and disabled button were reproduced. The run reported 88 test files and 1,260 tests passed, including the temporary case. | Verified |

## Timeline or causal chain

1. The backend builds `curation_source_values` only from target-row columns that are present.
2. The workspace passes those values to `NewDecisionCurationDialog`.
3. For an absent optional column, “Use source” resolves to `undefined`; the dialog displays this as “not present”.
4. The required-value check does not reject the field because it is not required.
5. The scalar check rejects `undefined` and sets `formError`.
6. The dialog disables “Save as New”.

## Root-cause assessment

**Confirmed mechanism:** The dialog's scalar check treats an absent optional source value as an invalid non-scalar. It should distinguish an omitted source value from an explicit non-scalar value. The save path already treats “Use source” as no override, and backend validation accepts an absent optional value.

| Hypothesis | Supporting evidence | Contrary evidence / checks | Status |
| --- | --- | --- | --- |
| The target model incorrectly requires `feature_type_description`. | The screenshot is a target-model validation error. | The checked standard and project model definitions do not mark it required; the SEAD schema says nullable; backend validation permits absent non-required values. | Ruled out for the checked definitions |
| The frontend rejects an absent optional source value. | `undefined` reaches the scalar check, which returns the exact screenshot message; temporary component test reproduced the blocked save. | None found. | Verified |

## Impact and extent

**Confirmed affected case:** A New-decision curation dialog cannot be saved when an optional editable target column is absent from the source values.

**Potential wider impact:** The same dialog is used by the reconciliation workspace and grid. The issue can therefore affect any such dialog where an optional editable column is missing from its normalized target row. Required missing values follow a separate validation message.

## Remediation options

| Option | Benefits | Risks / compatibility | Prerequisites / validation |
| --- | --- | --- | --- |
| Update frontend validation to allow `undefined` when the mode is “Use source” and the column is optional. | Matches current save semantics and backend validation; fixes the screenshot without changing the model. | Keep required-value checks and explicit “Set NULL” behavior intact. | Add a focused component test asserting save is enabled and the absent column is omitted from `curated_values`; retain tests for missing required values and explicit NULL. |
| Change the target model to require a value or substitute NULL. | None for the reported case. | Would misstate the checked nullable database column or collapse “Use source” into an explicit override. | Not recommended. |

**Resolution:** Implemented under [#891](https://github.com/humlab-sead/sead_shape_shifter/issues/891). The frontend now allows an absent source value for an optional column while retaining the required-value check. No target-model change was needed.

**Prevention / regression detection:** Test an optional column absent from `sourceValues` in “Use source” mode. Verify the dialog allows saving and omits the column from the curated override payload.

## Unresolved questions and blockers

The screenshot does not identify which project configuration supplied the target model. The checked standard model, the `arbodat-rebecka` model, and the SEAD schema reference agree for this column. The failure mechanism is in the frontend and does not depend on changing these definitions.

## Verification record

- `rtk pnpm --dir /data/roger/source/sead_shape_shifter/frontend run test:run -- src/components/reconciliation/__tests__/NewDecisionCurationDialog.test.ts` — passed; Vitest reported 88 test files and 1,260 tests passed. A temporary missing-source reproduction case was included for this run and then removed.
- `cd /data/roger/source/sead_shape_shifter/frontend && rtk pnpm test:run src/components/reconciliation/__tests__/NewDecisionCurationDialog.test.ts` — passed; 1 test file and 5 tests passed, including absent optional and required source cases.
- `rtk git -C /data/roger/source/sead_shape_shifter diff --check` — passed after removing the temporary test.
- The follow-up changed the dialog and its component tests; target-model files remain unchanged.

## References

- User-provided screenshot in the investigation request.
- [NewDecisionCurationDialog.vue](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue)
- [ReconciliationWorkspace.vue](../../../frontend/src/components/reconciliation/ReconciliationWorkspace.vue)
- [reconciliation service](../../../backend/app/services/reconciliation/service.py)
- [curation validation](../../../src/reconciliation/curation.py)
- [standard target model](../../../resources/target_models/sead_standard_model.yml)
- [SEAD schema columns](../../../docs/sead/columns.csv)
