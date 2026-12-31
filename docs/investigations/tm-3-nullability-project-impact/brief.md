# Investigation brief: TM-3 nullability alignment and project impact

## Objective

Assess the consequences of changing the SEAD standard target model's `nullable` declarations to match the SEAD database for the differences listed under TM-3. Determine what would change for each project under the specified deployment projects directory, what would stay the same, and what cannot be determined from the available configuration and data.

The main comparison changes `nullable` only. Keep project `required` flags and other model settings unchanged in that comparison; assess any changes to those settings separately.

**Mode:** Investigation only. Model, project, and database changes require separate approval.

## Issue description

**Observed behavior:** The [TM-3 backlog entry](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#tm-3-decide-the-43-nullability-differences) reports 43 differences between the model and the SEAD column export: 39 columns where the model is stricter and four where it is looser. These are the backlog's measurements from 2026-12-25, not counts independently verified while preparing this brief.

**Expected behavior / invariant:** The proposed scenario sets each affected model column's `nullable` value to match the corresponding SEAD database column. Database nullability and project `required` settings have different purposes; matching the former must not silently change the latter. The backlog also calls for an explicit decision about the existing `required` settings for `sample_group.site_id` and `sample_group_reference.sample_group_id`.

**Impact:** No project failure or data loss has been established. Possible consequences include changes to validation, generated packages or deployment checks, and differences between what a project supplies and what the database accepts. The investigation must establish which consequences actually occur, including whether the model setting is used at all by each relevant path.

**Known evidence and timeline:**

| Observation or artifact | Source / location | Date or version | Status / qualification |
| --- | --- | --- | --- |
| TM-3 lists 39 model-stricter and four model-looser columns and names every difference. | [Target Model SEAD Backlog](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#tm-3-decide-the-43-nullability-differences) | 2026-12-25; model version 2.14.0 | Verified as a backlog claim; the comparison has not been rerun. |
| The model declares version 2.14.0 and includes `nullable` and `required` on columns. | [SEAD standard model](../../../resources/target_models/sead_standard_model.yml) | Working tree at brief creation | Verified from the file header and example columns, not a full model audit. |
| The maintained column export includes nullability but not defaults, unique constraints, sequences, or triggers. | [SEAD schema reference](../../sead/README.md), [backlog measurement notes](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#current-measurement-2026-12-25) | Working tree at brief creation | Documentation claim; record export provenance and freshness during the investigation. |
| The target model guide says `nullable` describes the destination column and is not checked in v1; `required` controls whether the project provides the column. | [Target Model Guide](../../TARGET_MODEL_GUIDE.md#column-specs) | Working tree at brief creation | Documentation claim; verify against current implementation and tests before drawing conclusions. |
| The requested projects path exists and is reached through the `sead-tools/shape-shifter.sead.se` symlink. One project references `@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml`. | [Projects directory](../../../sead-tools/shape-shifter.sead.se/container-data/projects), [living trees project](../../../sead-tools/shape-shifter.sead.se/container-data/projects/living_trees_gothenburg_stockholm/shapeshifter.yml) | Inspected during brief creation | The effective environment value and deployed model content are unknown. This example does not establish how other projects load their models. |

This is a proposed change, not a reported regression. The repository commit at brief creation was `d91b9e97`; record the actual commit, worktree state, project snapshot, model versions, and schema reference used when the investigation starts.

## Working hypotheses

- **H1:** Changing `nullable` affects metadata but not a particular validation or execution path. Check all consumers and compare results rather than assuming the guide's v1 statement still applies everywhere.
- **H2:** One or more consumers use `nullable` for validation, package generation, or another decision, so loosening or tightening it changes project behavior. Identify the exact path and conditions that support or refute this.
- **H3:** Some project requirements intentionally remain stricter than the database. Check `required`, foreign keys, keys, reconciliation, and other independent rules; a nullable database column does not by itself make a project field optional.
- **H4:** The reported differences or project exposure differ from the current deployment because the schema snapshot, deployed model, project model reference, or environment has changed. Compare their versions and provenance rather than treating filenames as proof of identical content.

## System context

The [standard target model](../../../resources/target_models/sead_standard_model.yml) describes target entities and columns. Projects can reference a model through `metadata.target_model`, and the [Target Model Guide](../../TARGET_MODEL_GUIDE.md) describes the distinction between project conformance and target-column nullability. The [project requirements proposal](../../proposals/TARGET_MODEL_PROJECT_REQUIREMENTS/TARGET_MODEL_PROJECT_REQUIREMENTS.md) is a draft; do not assume its proposed behavior has shipped.

**Relevant entry points:**

- [TM-3 and its complete column list](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#tm-3-decide-the-43-nullability-differences).
- [SEAD standard target model](../../../resources/target_models/sead_standard_model.yml) and [SEAD columns export](../../sead/columns.csv).
- [Requested deployment projects](../../../sead-tools/shape-shifter.sead.se/container-data/projects), including nested project directories and separately identified archives.
- [Target-model code](../../../src/target_model/), [target-model tests](../../../tests/target_model/), and the [SEAD Change Request Ingester](../../../ingesters/sead_change_request/). Follow actual consumers and tests from these entry points as needed.
- [SEAD schema reference instructions](../../sead/README.md), including the export's omissions and the warning about historical SQL dumps.

**Environment and baseline:** The requested projects directory is outside the repository through a symlink and may change independently. The schema version, live database and target schema, deployed model file and version, project inventory, and project data availability are **Unknown — to investigate**. The repository model and `columns.csv` are the initial comparison pair; do not assume the deployed copies or live database match them.

## Investigation priorities

### 1. Establish the baseline and characterize the differences

- Record date, repository commit and worktree state, model version and content identity, and the column export's provenance and date. Inspect the export and its query to determine the schema and omissions.
- Recompute the full model-to-export nullability comparison using each entity's `target_table` and column name. Reconcile all results against the 39/4 backlog list, including any added, removed, unmapped, or ambiguous columns. Record both directions: model `false` to database `true` and model `true` to database `false`.
- If an authorized, read-only SEAD schema reference is available, compare its nullability, target schema, and version with the export without refreshing tracked files. Otherwise report the live comparison as unknown. Do not infer defaults or generated values from `columns.csv`.
- Start with `sample_group.site_id` and `sample_group_sampling_context.sort_order` as examples of opposite directions. Include `sample_group_reference.sample_group_id` when checking the separately flagged project requirements, then expand to all differences.

### 2. Trace the effect of `nullable`

- Locate every relevant reader of the model's `nullable` setting. Trace actual behavior through model loading, project conformance, data processing, package construction, and deployment or database checks where applicable. Cite code and tests, including paths that do not use the setting.
- Distinguish an omitted column, an explicit null, an empty value, and a generated or database-defaulted value where the implementation or database treats them differently. Consider insert versus update and reconciled existing versus new rows where relevant.
- For the main comparison, hold `required`, keys, foreign keys, reconciliation settings, and project configuration fixed. Check whether any of these independently require a column or value and whether changing `nullable` alone changes structural validation, messages, package contents, or acceptance.
- Use a representative case from each direction to compare the current model with an isolated hypothetical model copy. Use safe synthetic data or fixtures where possible. If a path cannot be exercised without external services or real project data, explain the limit instead of inferring the result.

### 3. Assess every requested project

- Inventory project roots and nested projects under the requested directory, including test and verification projects. Identify archives and backups separately; do not silently count them as current projects or extract them by default. Record unreadable, skipped, duplicate, or ambiguous entries.
- For every inventoried project, identify its configuration and effective target-model reference, including inline models, aliases, directives, environment-dependent paths, and projects without a model reference. Determine whether the effective model is the repository model, another copy, or unresolved; do not print environment values or credentials.
- Map project entities and supplied fields to the affected target entities and columns. For each relevant project and difference, record whether the field is supplied, required, derived, linked, omitted, or unresolved, as supported by configuration. Distinguish a configuration-level exposure from a demonstrated row-level outcome.
- Compare baseline and hypothetical behavior where safe and feasible. Identify projects that gain or lose validation messages or behavior, projects for which the change has no demonstrated effect, and projects that cannot be assessed. Do not treat an unexamined or unresolved project as unaffected.
- Assess whether the four tightened declarations expose missing or null values and whether the 39 relaxed declarations change anything beyond metadata. Check actual insertion requirements, defaults, and row selection only with authorized evidence; do not assume a database default exists or that an existing value will be inserted.

### 4. Evaluate decisions and safeguards

- For all current differences, compare aligning the model with retaining a documented exception. State the project and database consequences, uncertainty, and any reason a stricter project requirement should remain independent of `nullable`.
- Give specific recommendations for the two backlog-flagged `required` settings, without changing them. Identify any dependencies on other TM items or draft proposals without treating their proposed work as complete.
- Recommend focused checks for model-to-schema alignment, both directions of nullability change, and affected project behavior. If a later change is recommended, describe validation and rollback considerations without implementing it.

## Scope and constraints

**In scope:** The TM-3 comparison, its current replacements or additions if the baseline has drifted, the consequences of aligning `nullable`, and all identifiable projects in the requested directory. Include evidence needed to distinguish model metadata, project requirements, and actual database behavior.

**Secondary scope:** Schema defaults, generated values, target schema selection, ingester behavior, and related TM items only where they affect the nullability decision or project impact. Inventory archive files separately and state that their contents were not assessed unless separately authorized.

**Out of scope:** Fixing the model or projects, changing project `required` flags, migrating or repairing database data, implementing other backlog items, deploying, and publishing issues or pull requests.

**Permissions / safety:** Treat the shared projects directory and all databases and services as read-only. No production mutation, destructive commands, deployments, commits, pushes, migrations, or fixes without explicit approval. Use isolated copies and synthetic fixtures for experiments; prevent tests from contacting or writing to shared services and projects. Use live database metadata only through an authorized read-only connection. Do not expose credentials, environment-variable values, or sensitive project data in findings. Record inaccessible inputs and seek approval before expanding access or examining archived contents.

## Expected deliverables

Produce [findings.md](findings.md) in this directory with:

1. A concise recommendation, confidence, scope, and known limitations.
2. The baseline and provenance of the repository model, schema export, any live schema checked, and each effective project model; exact commands and results for checks actually run.
3. A complete column-level comparison with entity, target table, column, model and database nullability, proposed direction, project `required` setting, current result, and evidence or uncertainty. Reconcile the table with the backlog's 43 entries.
4. A project inventory and project-by-column impact matrix, or equivalent linked tables, that account for every inventoried project and affected column. Include effective model source, applicable configuration, observed or potential consequence, evidence status, and reasons for unknown or excluded cases.
5. Evidence for each relevant consumer of `nullable`, representative before-and-after checks, counterexamples, and the distinction between metadata, validation, package, and database effects. Do not claim a runtime change or root cause without supporting evidence.
6. Alternatives, the two `required` decisions, risks, recommended validation and rollback considerations, and unresolved questions or approval needs.

## Completion criteria

- The reported 43 differences are reconciled with the actual comparison, or each unresolved discrepancy has a stated blocker and next check.
- Every project in the inventory has an explicit assessment or documented reason it could not be assessed; archived contents are not represented as examined unless they were examined with approval.
- Both tightening and loosening are assessed against current implementation, with project `required` and database nullability kept distinct.
- Every material project-impact claim is traceable to a project configuration, source or test, safe experiment, or authorized schema evidence; unknowns are not reported as unaffected projects.
- Findings compare options and identify validation needs without making unapproved changes.

## References

- [TM-3: Decide the 43 nullability differences](../../proposals/done/TARGET_MODEL_SEAD_BACKLOG.md#tm-3-decide-the-43-nullability-differences).
- [SEAD standard target model](../../../resources/target_models/sead_standard_model.yml).
- [SEAD schema reference](../../sead/README.md) and [column export](../../sead/columns.csv).
- [Target Model Guide](../../TARGET_MODEL_GUIDE.md).
- [Requested deployment projects](../../../sead-tools/shape-shifter.sead.se/container-data/projects).
