# Proposal: Report Target Model Coverage Against SEAD

## Status

- Proposed change request (revised: scope limited to a coverage CLI and prose counts, measured against the maintained SEAD column export)
- Scope: a CLI that reports target-model table coverage against `docs/sead/columns.csv`, and replacing hand-written coverage counts in prose with that command
- Goal: make "complete" a computed result instead of a prose claim
- Related: [SEAD v2 Target Model Completeness](../done/SEAD_V2_TARGET_MODEL_COMPLETENESS.md) (closed metadata-boundary decision), [Target Model Conformance Enhancements](../done/TARGET_MODEL_CONFORMANCE_ENHANCEMENTS.md)
- Coverage record: [Target Model Coverage Review](../TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_COVERAGE_REVIEW.md)
- Tracking issue: [#532 feat(target-model): track SEAD standard model coverage completion](https://github.com/humlab-sead/sead_shape_shifter/issues/532)

## Summary

The shared SEAD target model at [resources/target_models/sead_standard_model.yml](../../../resources/target_models/sead_standard_model.yml) (version 2.12.2) is described as nearly complete, but nothing computes what "complete" means. Hand-written counts are stale: [docs/TARGET_MODEL_GUIDE.md](../../TARGET_MODEL_GUIDE.md) states 102 entities and 42 unmapped tables, and [resources/target_models/README.md](../../../resources/target_models/README.md) states 150 source tables, 135 mapped, and 15 unmapped. Measured now against the declared source of truth [docs/sead/columns.csv](../../sead/columns.csv), the model has 138 entities with 137 target tables, and the 152-table effective surface leaves 17 tables unmapped.

Recommendation: add one read-only CLI that compares a target model to `docs/sead/columns.csv` and reports in-scope, mapped, unmapped, out-of-source, excluded-target, and duplicate target tables. Then replace the hand-written counts in the guide and the target-model README with that command. The target-model format, the model files, and the build stay as they are.

This is the right time because the counts are already wrong in the repository, and `columns.csv` is maintained and refreshed by `make sead-schema`.

## Problem

### Nothing computes table-level coverage

`TargetModelSpecValidator` checks internal consistency only. `tests/target_model/test_sead_model_schema_reference.py` checks modelled columns, UUID columns, and foreign keys against `columns.csv`, but no test, script, or Makefile target reports how many source tables have a model entity. `make lint` runs `check-target-model-schema-reference` (generated schema reference) and `sead-schema-check` (`SCHEMA.md` matches `columns.csv`); neither reports table coverage.

### Prose and the model disagree today

- [docs/TARGET_MODEL_GUIDE.md](../../TARGET_MODEL_GUIDE.md) states 102 entities and "136 tables are in scope and 42 do not yet have a matching target-model entity". That count came from the 136-table filtered import snapshot, which predates live tables now in `columns.csv`, for example `tbl_data_providers`, `tbl_submissions`, `tbl_dendro_dates`, and `tbl_ceramics`.
- [resources/target_models/README.md](../../../resources/target_models/README.md) states 150 source tables, 135 mapped, and 15 unmapped, measured against an earlier `columns.csv` export.

Comparing the current model's `target_table` values to the 158 public tables in `columns.csv`, with the declared `%colours` / `%images` exclusion (6 tables), gives 152 in scope, 135 mapped, 17 unmapped, 0 out of source, 2 excluded targets (`tbl_colours`, `tbl_sample_colours`), and 0 duplicates.

Coverage claims have gone unverified before. The accepted completeness proposal states that `coordinate_system` is "modeled explicitly" and "kept in the shared superset"; the entity was added, disabled, and removed, and `tbl_coordinate_systems` exists in none of the schema sources checked. The claim survived because no tool connected prose coverage claims to the model.

## Scope

- A CLI that reports model-to-SEAD table coverage against `docs/sead/columns.csv`: source tables, excluded tables, in-scope, mapped, unmapped, out-of-source, excluded targets, and duplicates.
- Replacing hand-written coverage counts in [docs/TARGET_MODEL_GUIDE.md](../../TARGET_MODEL_GUIDE.md) and [resources/target_models/README.md](../../../resources/target_models/README.md) with the CLI command.

## Non-Goals

- A `coverage` block in the model metadata or per-entity provenance fields. The model format stays unchanged.
- Live SEAD database mode. The CLI reads the maintained `columns.csv` export, not the database.
- Changing the completeness exclusions. The `%colours` / `%images` rule and the export query filters stay as declared.
- CI/CD workflow changes. Running tests on pull requests is worth doing but is separate work with its own decisions.
- A lint gate that fails on unmapped tables. Unmapped tables are known gaps, not errors.
- Fixing the 17 coverage gaps. This proposal measures them; the coverage review triages them.
- Reopening the metadata-boundary decision (target model versus `SeadSchema`). That decision stays closed.

## Current Behavior

Verified against the current tree on `dev`:

- `sead_standard_model.yml` is version 2.12.2 and loads to 138 entities; 137 declare a `target_table`; `abundance_element_group` declares none; no two entities share a `target_table`.
- `docs/sead/columns.csv` contains 158 `public` tables. Excluding the 6 tables ending in `colours` or `images` (`tbl_colours`, `tbl_sample_colours`, `tbl_sample_group_images`, `tbl_sample_images`, `tbl_site_images`, `tbl_taxa_images`) gives a 152-table effective surface.
- Comparing the two gives 135 mapped, 17 unmapped, 0 out of source, 2 model targets on excluded tables (`tbl_colours`, `tbl_sample_colours`), and 0 duplicates.
- The filtered import snapshot at [filtered_import_tables.csv](../done/CHANGE_REQUEST_INGESTER/resources/filtered_import_tables.csv) has 136 tables and lacks live tables now in `columns.csv`, such as `tbl_data_providers`, `tbl_submissions`, `tbl_dendro_dates`, and `tbl_ceramics`. It is historical context only.
- [docs/TARGET_MODEL_GUIDE.md](../../TARGET_MODEL_GUIDE.md) states "currently defines 102 entities" and "136 tables are in scope and 42 do not yet have a matching target-model entity" by hand (lines 585-587).
- [resources/target_models/README.md](../../../resources/target_models/README.md) states 150 source tables, 135 mapped, and 15 unmapped, measured 2026-11-26 against an earlier `columns.csv` export.
- `make lint` runs `tidy`, `ruff`, `pylint`, `check-target-model-schema-reference`, `sead-schema-check`, `check-claude-rules`, `check-doc-links`, `check-instruction-refs`, and `check-layer-imports`. No check reports table coverage.
- `tests/target_model/test_sead_model_schema_reference.py` loads `columns.csv` and checks modelled columns, tracked UUID columns, reference entities, and foreign-key columns. It does not check table-level coverage.
- `docs/TARGET_MODEL_SCHEMA_REFERENCE.md` is generated by `scripts/target_model/generate_target_model_schema_reference.py` with a `--check` mode. That pattern informs the CLI here, but this proposal commits no generated report.

## Proposed Design

### 1. A CLI reports model-to-SEAD coverage

Add `scripts/target_model/report_target_model_coverage.py`:

```
uv run python scripts/target_model/report_target_model_coverage.py resources/target_models/sead_standard_model.yml
```

It loads the model and defaults `--source` to `docs/sead/columns.csv`, keeps `public` schema tables, applies the declared `%colours` / `%images` exclusion, and reports:

| Measure | Meaning |
|---|---|
| `source_tables` | Public tables in the source |
| `excluded` | Source tables matching the exclusion rule |
| `in_scope` | Effective surface: source tables minus excluded |
| `mapped` | In-scope tables with a model entity |
| `unmapped` | In-scope tables with no entity |
| `out_of_source` | Model `target_table` values absent from the source |
| `excluded_targets` | Model `target_table` values in excluded tables |
| `duplicates` | `target_table` values declared by two entities |

- Default exit code 0; `--strict` fails only on `out_of_source` or `duplicates`, never on `unmapped` or `excluded_targets`.
- `--format md` writes the same report to stdout for linking from documents; nothing is committed.
- The comparison lives in `src/target_model/coverage.py`, is read-only, and loads no project or database.

### 2. Prose stops carrying counts

Replace the hand-written entity and coverage counts in [docs/TARGET_MODEL_GUIDE.md](../../TARGET_MODEL_GUIDE.md) and [resources/target_models/README.md](../../../resources/target_models/README.md) with the CLI command and links to the coverage review.

## Alternatives Considered

**Keep the 136-table filtered snapshot as the source.** Rejected. It predates live tables now in `columns.csv`, including the submission and dendro tables, which is what produced the stale out-of-source claims.

**Declare the source in the model file.** Deferred. One model and one source exist today, so a CLI default is enough. A `coverage` block can be added when a second model needs a different source.

**Separate coverage manifest with per-table dispositions.** Rejected. The model already states what it maps; a manifest adds a file to maintain and a second coverage question (manifest versus SEAD) on top of the real one (model versus SEAD).

**Keep completeness as prose.** Rejected. The counts in the guide and the target-model README are already wrong.

**Measure against the live database.** Rejected. `columns.csv` is the maintained export refreshed with `make sead-schema`; the CLI stays offline.

**Ignore the declared exclusions.** Rejected. The export query filters and the `%colours` / `%images` exclusion are decisions already recorded in `docs/sead/README.md` and `resources/target_models/README.md`.

**Require every in-scope table to be modeled.** Rejected. Text blocks and operational lookups have no change-request mapping value.

## Risks And Tradeoffs

- **Unmapped tables stay a document judgement.** Without per-table dispositions, "gap versus deliberate omission" lives in the coverage review rather than structured data. Accepted: the review already carries the triage.
- **Exclusion rule is a naming convention.** A new excluded table family needs the rule updated in one place. Accepted: the rule is already declared in the README.
- **Pinned counts in tests.** A test asserting today's counts fails when the model or schema changes. That is intended drift detection; the count update belongs in the change that moves it.
- **Two excluded model targets.** The `colour` and `sample_colour` entities target excluded tables. The CLI reports them as `excluded_targets`, not as `out_of_source`.
- **Frozen prose elsewhere.** The coverage review keeps its dated snapshot counts; only the guide and the target-model README are replaced.

## Testing And Validation

- Unit tests for the coverage comparison with fixture model/source pairs: fully mapped, partially unmapped, out-of-source, excluded tables with model targets, duplicate target tables, and an entity without `target_table`.
- A CLI test against the committed model and `columns.csv` asserting the known counts: 158 source tables, 6 excluded, 152 in scope, 135 mapped, 17 unmapped, 0 out of source, 2 excluded targets, 0 duplicates.
- A `--strict` test: fails on out-of-source, passes on unmapped tables and excluded targets.
- Existing suites stay green: `tests/target_model`, `tests/model/test_target_model_conformance.py`, `tests/validators/test_target_model_data_validators.py`, and the backend target-model tests.

## Acceptance Criteria

- `P-AC-1` The CLI reports `source_tables`, `excluded`, `in_scope`, `mapped`, `unmapped`, `out_of_source`, `excluded_targets`, and `duplicates` for the committed model against `docs/sead/columns.csv`, matching 158 / 6 / 152 / 135 / 17 / 0 / 2 / 0.
- `P-AC-2` The CLI runs offline, loads no project or database, defaults to `docs/sead/columns.csv`, accepts a source override, filters to the `public` schema, and applies the declared `%colours` / `%images` exclusion.
- `P-AC-3` `--strict` fails on out-of-source or duplicate target tables and passes on unmapped tables and excluded targets.
- `P-AC-4` `--format md` prints the same report to stdout; no generated artifact is committed.
- `P-AC-5` Hand-written coverage counts in `docs/TARGET_MODEL_GUIDE.md` and `resources/target_models/README.md` are replaced by the CLI command and links to the coverage review.
- `P-AC-6` `make lint` and `make test` pass unchanged.

## Planning Handoff

Confirmed decisions:

- Coverage is measured model-to-SEAD against `docs/sead/columns.csv` with the declared exclusions; the target-model format is unchanged.
- No `coverage` block, no per-entity provenance, no separate manifest, no committed generated report, no live database mode, and no CI/CD work.
- Unmapped tables are reported gaps, triaged in the coverage review; they never fail the build.
- Earlier surfaces (the filtered import snapshot and the historical schema dump) stay historical context only.

Constraints to preserve:

- The comparison loads no project and no database.
- Entities without a `target_table` remain legal.
- Existing `tests/target_model` assertions stay the contract for currently modeled entities.
- Export query filters stay as declared in `docs/sead/README.md`; the CLI adds only the `%colours` / `%images` exclusion.

Open questions and where to resolve them:

| Question | Resolve by |
|---|---|
| Q1: Should `--strict` be wired into `make lint`, or stay a manual check? | CLI slice |
| Q2: Should the CLI emit JSON for later tooling? | CLI slice |
| Q3: Should the `colour` and `sample_colour` entities stay as excluded targets or leave the model? | After CLI slice |

## Recommended Delivery Order

1. **Checker and CLI slice.** `src/target_model/coverage.py`, `scripts/target_model/report_target_model_coverage.py`, source default and override, exclusions, `--strict`, `--format md`, tests.
2. **Docs slice.** Replace the hand-written counts in `docs/TARGET_MODEL_GUIDE.md` and `resources/target_models/README.md` with the CLI command and links to the coverage review.
3. **Gap slices** (from the coverage review). Each is done when the CLI unmapped count falls.

## Open Questions

- Should `--strict` be wired into `make lint`, or stay a manual/release-time check?
- Should the CLI emit JSON for later tooling (dashboards, CI) even though no consumer exists yet?
- Should the `colour` and `sample_colour` entities stay as excluded targets or leave the model?

## Final Recommendation

Add one read-only CLI that compares a target model to `docs/sead/columns.csv` with the declared exclusions and reports source, in-scope, mapped, unmapped, out-of-source, excluded-target, and duplicate target tables, then replace the hand-written counts in the guide and target-model README with that command. One artifact (the model), one maintained source, and one tool; the model format, the database, and the build stay unchanged.
