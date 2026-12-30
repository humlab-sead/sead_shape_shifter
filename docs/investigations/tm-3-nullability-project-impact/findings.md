# Investigation findings: TM-3 nullability alignment and project impact

**Brief:** [brief.md](brief.md)

**Status:** Partially conclusive

**Baseline:** 2026-12-30; branch `feat/target-model-backlog-fixes`, commit `d91b9e97b8de97fd5a4b1a5361ef049250430ce0`; SEAD standard model 2.14.0

These findings describe the 2.14.0 baseline. Model version 2.14.1 aligns the 43 explicit nullability differences with the checked-in export and retains the `required` declarations. To repeat the baseline comparison from the current checkout, extract the model from the recorded commit and pass its path to both helpers using `--model-path`. The project files and other inputs may also have changed. Live SEAD was not verified.

## Executive summary

- **Verified:** The repository model and the checked-in `public` schema export have exactly the 43 TM-3 differences: 39 model columns are stricter and four are looser. All 39 stricter columns also have `required: true`; all four looser columns have `required: false`. [Column comparison](column-differences.csv).
- **Verified:** `nullable` is not just documentation. It changes data validation, reconciliation curation, and Change Request checks. Aligning the 39 stricter columns would remove some null-value checks even though project conformance would still require the columns. Independent foreign-key, business-key, and other rules can still block a row.
- **Verified on a local snapshot:** `lund_archaeology` has 6,966 missing `analysis_dating_range.high_value` values in 7,675 saved rows. Running the current data validator directly on that snapshot reports those 6,966 values; changing only that column's `nullable` to `true` removes that particular issue. This does **not** prove that 6,966 rows will reach validation or be inserted in an actual run.
- **Verified:** Tightening `analysis_dating_range.age_type_id` makes the direct-ID check reject a missing value on a selected insert. `lund_archaeology` declares that direct-ID path, but its saved snapshot has no nulls in the field. No actual project failure from this change has been established.
- **Recommendation:** Do not treat the proposed edit as behavior-neutral. Confirm the live schema and deployment model, then decide which null checks are intentional project policy. Align the model only with regression checks for these paths and a separate decision on any checks that should remain.

The live database and effective deployment environment were not available for verification. The results below distinguish the repository export, raw project configuration, saved snapshots, and actual runtime behavior.

## Verified observations and reproduction

### Baseline and comparison

The [SEAD export](../../sead/columns.csv) was last changed in commit `33fcaaeb33a7d6bbb3c3b5082f97cf3ceae9ab9b` on 2026-12-19. That is a Git timestamp, not proof of when the database was exported. The [standard model](../../../resources/target_models/sead_standard_model.yml) was last changed in `0acac6c88afc3db46ecbe1a748e3890c04b7f0a9` on 2026-12-25. Their SHA-256 hashes were, respectively:

```text
columns.csv                 e55c5c6ea01a670a0d1672c60a40b71d14677a7e49bf69b2f4d2a5fbe980e4f7
sead_standard_model.yml     49166872e9ad19cc5f10bee6088be5df1a1c98bc577ba82f23af5f981233a4b8
```

The collector matched model `target_table` and column names to `public` export rows. There were no conflicting duplicate nullability values or unmapped declared model columns. The 43 resulting names exactly match the backlog list. The export excludes the table families and `date_updated` described in [columns.sql](../../sead/columns.sql); it does not establish defaults, sequences, or triggers.

One additional declaration, `data_provider.data_provider_code`, has no explicit model `nullable` value. The export says `NOT NULL` and the model marks the column required. It is not one of the 43 explicit true/false differences; the data validator treats an unspecified value as non-nullable when `required` is true. Do not silently include it in the 43-column edit. [Export row](../../sead/columns.csv#L180), [validator](../../../src/target_model/data_validators.py#L37).

A candidate shared file at `sead-tools/shape-shifter.sead.se/container-data/shared/target-models/sead_standard_model.yml` had the same hash as the repository model. The investigating process did not have `GLOBAL_TARGET_MODEL_DIR` set, so this does not prove which file the running service loads. The `arbodat-taxa` project names `sead_taxa_tree_model.yml` instead; its effective file was also not resolved.

### What changes in code

1. **Project conformance:** [RequiredColumnsConformanceValidator](../../../src/target_model/conformance.py#L549) checks `required` and `generated`, not `nullable`. Keeping `required` unchanged keeps this column-presence rule unchanged. It does not by itself guarantee non-null values.
2. **Data validation:** [NullabilityConformanceValidator](../../../src/target_model/data_validators.py#L27), called by the [backend data-validation orchestrator](../../../backend/app/validators/data_validation_orchestrator.py#L518), reports `NULL_IN_REQUIRED_COLUMN` for a present, required, non-nullable column in rows treated as new. It skips a column when `nullable` is `true`, and skips rows with an existing public ID. It uses pandas null detection; do not assume empty text is treated identically.
3. **Change Request preparation:** [Required-column diagnostics](../../../ingesters/sead_change_request/target_projection.py#L143) skip a column when `nullable` is `true`; [preparation](../../../ingesters/sead_change_request/preparation.py#L120) can stop before SIMS when these diagnostics are present. Required foreign keys have a separate check, so relaxing `sample_group.site_id` alone does not remove its required-FK diagnostic.
4. **Direct target IDs:** [Direct-FK validation](../../../ingesters/sead_change_request/direct_fk_validation.py#L36) treats `nullable: false` as a reason to require a value on selected inserts and on updates that actually assign that column. A required or conditional FK can independently require an insert value. An omitted insert column is also treated as missing by this check; whether a database default could otherwise supply it is unknown.
5. **Reconciliation curation:** [Curation validation](../../../src/reconciliation/curation.py#L42) uses `nullable` for explicit nulls on editable columns; [the backend](../../../backend/app/services/reconciliation/service.py#L1858) invokes it for curated New decisions. The [dialog](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L182) offers `Set NULL` when `nullable` is not false, but its [form check](../../../frontend/src/components/reconciliation/NewDecisionCurationDialog.vue#L254) still rejects a null for a `required` column. A backend helper accepting a value therefore does not mean the UI will save it. Direct FK and generated columns are excluded from editable curation columns.

The [Target Model Guide](../../TARGET_MODEL_GUIDE.md#column-specs) says nullability is not checked in v1. That statement conflicts with the current data-validation and curation code above; it should be corrected in separately authorized documentation work.

### Controlled before-and-after checks

[probe.py](probe.py) changes only four `nullable` values in an in-memory copy of the real model and uses synthetic rows. It produced:

| Case | Current model | Hypothetical aligned model |
| --- | --- | --- |
| New `site.site_name = NULL`: data validator | `NULL_IN_REQUIRED_COLUMN` | No issue for that field |
| Same value: curation helper and required-column projection | Both report an error | Neither reports an error for that field |
| `sample_group_sampling_context.sort_order = NULL`: data validator | No issue | No issue; the column is not `required` |
| Same value: curation helper | No issue | `null_not_allowed` |
| New `sample_group.site_id = NULL`: required-FK projection | Missing required FK | Same diagnostic |
| New direct `analysis_dating_range.age_type_id = NULL` | No direct-FK diagnostic | Missing direct-FK diagnostic |

These are function-level checks, not complete project runs. The dialog's independent `required` check and other row or FK constraints still apply. The selected unit tests also cover the nullability validator, curation, projection, and direct-ID insert/update rules.

### Saved project data

The [lund_archaeology configuration](../../../sead-tools/shape-shifter.sead.se/container-data/projects/lund_archaeology/shapeshifter.yml#L463) declares `high_value` and `age_type_id`, loads a local materialized snapshot, and declares `age_type: public_id`. The [schema export](../../sead/columns.csv#L46) permits null `high_value` but marks `age_type_id` `NOT NULL`.

The snapshot contained 7,675 rows, all with missing `analysis_dating_range_id`; 6,966 also had missing `high_value`. Invoking the data validator directly on those two snapshot columns returned `NULL_IN_REQUIRED_COLUMN` with count 6,966 under the current model and no `high_value` issue under an in-memory aligned copy. The snapshot SHA-256 was `8fb84d4ea60315e045cdb32cd22ce2fe83fee518d7827725fde61f0dfeb3ec13`; its filesystem modification time was 2026-12-03. Links, filters, sidecar mappings, reconciliation, and row selection were **not** run, so final row counts and dispatch outcomes remain unknown.

Across the project inventory, 26 affected project-column pairs had local materialized Parquet columns that could be counted. Only the `high_value` pair above had null/NaN values. In particular, `lund_archaeology.age_type_id` had 0 nulls in 7,675 rows, and `lund_living_trees.value_qualifier.description` had 0 in 11 rows. These are snapshot counts, not a guarantee about later inputs or actual inserts. The other 106 statically identified target-facing pairs had no such snapshot count.

## Evidence ledger

| ID | Observation | Evidence | Assessment |
| --- | --- | --- | --- |
| E1 | All 43 named backlog differences match the repository export, 39/4 by direction. | [column-differences.csv](column-differences.csv), [TM-3](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#tm-3-decide-the-43-nullability-differences), [collect.py](collect.py) | **Verified** against the checked-in export, not live SEAD. |
| E2 | Nullability changes data, curation, and direct-ID checks; column-presence `required` remains separate. | [data validator](../../../src/target_model/data_validators.py#L27), [projection](../../../ingesters/sead_change_request/target_projection.py#L143), [direct FK](../../../ingesters/sead_change_request/direct_fk_validation.py#L36), [curation](../../../src/reconciliation/curation.py#L42), [probe.py](probe.py) | **Verified** for the listed code paths and synthetic inputs. |
| E3 | The saved `lund_archaeology` range snapshot produces one current-validator issue counting 6,966 nulls; the issue disappears for `high_value` after alignment. | [Project definition](../../../sead-tools/shape-shifter.sead.se/container-data/projects/lund_archaeology/shapeshifter.yml#L463), snapshot count and hash above | **Verified** by a direct validator call on saved columns; actual pipeline outcome is **unverified**. |
| E4 | 22 project configurations were parsed; the matrix contains 43 entries for each. | [project-impact.csv](project-impact.csv), [collector](collect.py) | **Verified** static inventory; effective model resolution and complete row output are **unverified**. |
| E5 | A shared standard-model candidate equals the repository model; 15 raw project references name the standard model. | SHA-256 comparison and [project-impact.csv](project-impact.csv) | **Verified** candidate and raw references; running-service resolution is **unverified**. |
| E6 | The schema export still matches the live target database. | PostgreSQL MCP initialization failed; `SEAD_HOST`, `SEAD_PORT`, `SEAD_USER`, and `SEAD_DBNAME` were not configured in the investigating process. | **Unverified**; no database connection or query was made. |

## Project impact and coverage

The [project-impact matrix](project-impact.csv) has 946 rows: every inventoried project crossed with every difference. `target-facing-static` means the raw configuration's `TableConfig.get_target_facing_columns()` includes the field; it is not proof of a populated value, insertion, a resolved model, or a successful validation. `not-identified-static` means the entity is present but that method did not find the field. `entity-not-declared-raw` is not proof about unresolved runtime configuration. The matrix records raw direct-ID declarations and snapshot counts separately.

The inventory excluded archive and backup directories, did not extract archives, and did not follow nested directory symlinks. `materialized` directories were not treated as projects; eligible local Parquet snapshots were read only for aggregate null counts. No project row values or credentials are included in the report.

`L/T` below counts statically target-facing fields that would be **loosened/tightened**. `N` counts affected fields on present entities that were not identified as target-facing. Counts are conditional exposure, not confirmed failures.

| Project | Raw model reference | L/T | N | Snapshot columns counted |
| --- | --- | ---: | ---: | ---: |
| `Athena_Ceramics` | None declared | 0/0 | 0 | 0 |
| `Athena_copy__Brunos-Strucke` | Standard, unresolved | 9/0 | 1 | 0 |
| `Riia-PetterLarrsonsDatasets` | Standard, unresolved | 0/0 | 0 | 0 |
| `Riia_copy_Brunos-Strucke` | Standard, unresolved | 9/0 | 2 | 0 |
| `Strucke_zenodo_v3` | Standard, unresolved | 10/0 | 0 | 0 |
| `Strucke_zenodo_v3_MS` | Standard, unresolved | 10/0 | 1 | 0 |
| `Victoria-pilot-bone-data` | None declared | 0/0 | 0 | 0 |
| `Victoria_copy_Brunos-Strucke` | Standard, unresolved | 9/0 | 1 | 0 |
| `arbodat-rebecka` | Standard, unresolved | 15/0 | 1 | 0 |
| `arbodat-taxa` | Other model, unresolved | 0/0 | 0 | 0 |
| `copy_strucke_MS` | Standard, unresolved | 9/0 | 1 | 0 |
| `living_trees_gothenburg_stockholm` | Standard, unresolved | 7/0 | 0 | 7 |
| `lund_archaeology` | Standard, unresolved | 8/1 | 0 | 9 |
| `lund_living_trees` | Standard, unresolved | 9/1 | 0 | 10 |
| `rebecka-arbodat-2` | Standard, unresolved | 17/0 | 0 | 0 |
| `riia-glykou_et_al_2021` | Standard, unresolved | 9/0 | 1 | 0 |
| `test` | Standard, unresolved | 0/0 | 0 | 0 |
| `v8-check` | Standard, unresolved | 9/0 | 2 | 0 |
| `verification-containment-20260918121347-3074400` | None declared | 0/0 | 0 | 0 |
| `verification-containment-20260918122102-3084527` | None declared | 0/0 | 0 | 0 |
| `verification-containment-20260918122806-3094124` | None declared | 0/0 | 0 | 0 |
| `verification-containment-20260918123353-3101909` | None declared | 0/0 | 0 | 0 |

The four verification projects are under `verification-projects/`. Fifteen configurations name the standard model, six do not declare a target model, and one names another model. The table does not assume that a missing model reference makes every workflow unaffected. Of the four tightened fields, the matrix identifies `lund_archaeology.age_type_id` and `lund_living_trees.value_qualifier.description` as target-facing. The `data_type` entity is present in `riia-glykou_et_al_2021`, but its affected `data_type_group_id` was not identified as a target-facing field; its conditional FK and actual output need separate verification.

## Root-cause and hypothesis assessment

This is a proposed model change, not a reproduced regression. The reason for the original mismatches has not been established.

| Hypothesis from the brief | Assessment |
| --- | --- |
| H1: `nullable` may affect metadata only. | **Ruled out** as a general claim: E2 and the controlled checks show runtime uses. Some individual columns or project paths may still have no runtime effect. |
| H2: Consumers may change validation or package behavior. | **Verified** for the data, curation, required-column projection, and direct-ID checks described above. No general change to package column selection or a completed deployment was demonstrated. |
| H3: Independent project requirements can stay stricter. | **Verified** for column-presence and required-FK checks; whether each stricter business rule is intended is **unverified**. |
| H4: Snapshot, deployment model, or live schema may differ. | **Supported hypothesis / unresolved:** the candidate shared model matches, but the effective environment and live schema were not available. |

The recorded sequence is: snapshot file modification on 2026-12-03; latest export-file commit on 2026-12-19; model and backlog measurement on 2026-12-25; this investigation on 2026-12-30. These dates do not establish when the differences originated or when a deployed system changed.

## Remediation options

| Option | Benefits | Risks and required checks |
| --- | --- | --- |
| Align all 43 `nullable` values and leave `required` unchanged. | Describes the checked-in database export accurately. | Changes runtime null checks as shown above; confirm live schema, defaults, project selection, UI/backend differences, and intended data rules first. |
| Keep selected differences and document each exception. | Preserves current checks where they are intentional. | The field then no longer describes the exported database nullability; future maintainers need a clear explanation and an accepted-difference audit. |
| Align schema metadata and separately specify any desired project-level non-null rule. | Separates database facts from project policy. | Requires a separately designed and authorized change. `required` alone is not a replacement for the removed value check. |

For `sample_group.site_id` and `sample_group_reference.sample_group_id`, keep the existing `required` declarations in the main comparison and ask the domain owner whether projects must continue providing them. Their required model foreign keys independently remain in force in the current implementation; changing column nullability does not decide the project relationship requirement.

Before any later rollout, pin the model and project inputs, test both directions using representative new, existing, direct-ID, omitted, and explicit-null cases, and compare validation and generated package results. Keep the prior model available for rollback and verify the actual deployment's model reference. No implementation or rollout was performed here.

## Unresolved questions and blockers

1. Confirm the target database, schema, version, defaults, and current nullability with an authorized read-only connection. The PostgreSQL MCP service was unavailable; no live schema claim is made.
2. Resolve `GLOBAL_TARGET_MODEL_DIR` in the running deployment without recording its value, and confirm which model each project actually loads. Recheck the alternative model and any project-local or inline models.
3. For `lund_archaeology`, trace the 6,966 saved nulls through normalization, mappings, reconciliation, and row selection in an isolated environment before claiming an actual project validation or insert outcome.
4. Decide whether the 39 current non-null checks are intended business rules or accidental consequences of schema metadata, including the two backlog-flagged `required` settings.
5. Inspect other source data only with authorization. Static project mappings and 26 saved-column counts do not establish the values or row outcomes for the remaining project inputs.

## Verification record

The original checks ran from the repository root with Python 3.13.7 and the existing dependencies. To repeat them from the current checkout, pass the recorded baseline model to both scripts. The collector reads project files and local snapshots, writes to the temporary directory below, and does not resolve directives or connect to a service.

```bash
scratch=$(mktemp -d)
git show d91b9e97b8de97fd5a4b1a5361ef049250430ce0:resources/target_models/sead_standard_model.yml \
  > "$scratch/sead_standard_model.yml"
PYTHONDONTWRITEBYTECODE=1 uv run --no-sync python docs/investigations/tm-3-nullability-project-impact/collect.py \
  --model-path "$scratch/sead_standard_model.yml" --output-dir "$scratch"
PYTHONDONTWRITEBYTECODE=1 uv run --no-sync python docs/investigations/tm-3-nullability-project-impact/probe.py \
  --model-path "$scratch/sead_standard_model.yml"
```

- Collector: **passed**, 43 differences, 22 projects, 946 matrix rows, 26 snapshot columns counted. A second collection into a separate session directory reproduced both CSV files byte-for-byte.
- Synthetic probe: **passed** all assertions; results are shown above.
- The raw snapshot validator comparison below reported one issue counting 6,966 nulls before and no issue for that field after; it did not run the pipeline.
- `PYTHONDONTWRITEBYTECODE=1 rtk uv run pytest tests/validators/test_target_model_data_validators.py tests/reconciliation/test_curation.py backend/tests/ingesters/test_sead_change_request_target_projection.py -q -p no:cacheprovider --basetemp=/data/roger/.copilot/session-state/2871b6a4-4dc8-4b5c-84f2-f37062d304a2/files/tm3-pytest`: **passed**, 78 tests.
- `PYTHONDONTWRITEBYTECODE=1 rtk uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py -q -p no:cacheprovider --basetemp=/data/roger/.copilot/session-state/2871b6a4-4dc8-4b5c-84f2-f37062d304a2/files/tm3-pytest-direct -k 'test_validate_requires_missing_direct_values_on_selected_inserts or test_validate_checks_only_assigned_direct_fk_update_columns or test_validate_rejects_null_non_nullable_direct_fk_on_assigned_update'`: **passed**, 6 tests using fake checkers.
- `rtk uv run black --check docs/investigations/tm-3-nullability-project-impact/collect.py docs/investigations/tm-3-nullability-project-impact/probe.py` and the equivalent `isort --check-only` command: **passed**. Pylance diagnostic requests timed out; no Pylance result is claimed.
- `rtk uv run pyright docs/investigations/tm-3-nullability-project-impact/collect.py docs/investigations/tm-3-nullability-project-impact/probe.py` and `rtk uv run ruff check` on the same files: **passed**. The first wrapper-based test of the collector's output-path guard could not read the error from stderr; a direct subprocess check confirmed that output inside the shared projects directory is rejected.
- Live database checks, full project normalization, service-backed dispatch, and archive inspection: **not run**.

The exact snapshot comparison was:

```bash
PYTHONDONTWRITEBYTECODE=1 rtk uv run python - <<'PY'
from pathlib import Path
import pandas as pd
import yaml
from src.target_model.models import TargetModel
from src.target_model.data_validators import NullabilityConformanceValidator

root = Path('sead-tools/shape-shifter.sead.se/container-data/projects/lund_archaeology')
frame = pd.read_parquet(root / 'materialized/analysis_dating_range.parquet', columns=['analysis_dating_range_id', 'high_value'])
model = TargetModel.model_validate(yaml.safe_load(Path('resources/target_models/sead_standard_model.yml').read_text()))
spec = model.entities['analysis_dating_range']
for label, nullable in [('current', False), ('aligned', True)]:
    candidate = spec.model_copy(deep=True)
    candidate.columns['high_value'].nullable = nullable
    issues = [i for i in NullabilityConformanceValidator.validate(frame, candidate, 'analysis_dating_range') if i.field == 'high_value']
    print(label, 'issues:', [(i.code, i.message) for i in issues])
print('rows:', len(frame), 'missing IDs:', int(frame.analysis_dating_range_id.isna().sum()), 'missing high values:', int(frame.high_value.isna().sum()))
PY
```

## References

- [Investigation brief](brief.md)
- [TM-3 backlog](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#tm-3-decide-the-43-nullability-differences)
- [Column differences](column-differences.csv)
- [Project impact matrix](project-impact.csv)
- [Collector](collect.py) and [synthetic behavior probe](probe.py)
