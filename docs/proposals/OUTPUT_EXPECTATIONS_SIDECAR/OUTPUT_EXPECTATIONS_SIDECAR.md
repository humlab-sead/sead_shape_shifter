# Output Expectations Sidecar File

## Status

- Proposed change request, revised after a KISS/YAGNI review
- Scope: Replace `options.output_expectations` with a fixed-name file in the project folder as the only place output expectations are declared.
- Goal: Keep full-run output checks separate from the project transformation config, and stop unrelated `options` edits from silently removing them.

Follows the shipped feature in [Output Dataset Expectations](../done/OUTPUT_DATASET_EXPECTATIONS/OUTPUT_DATASET_EXPECTATIONS.md) (PR #730). This proposal changes where the declaration lives, not what the checks measure.

## Summary

Declare output expectations in `shapeshifter.expectations.yml`, a fixed-name file next to `shapeshifter.yml`. Core loads it from the project folder once per full run, validates those declarations with the existing declaration rules, and evaluates the same declarations with the existing evaluator. Gating and reporting stay as shipped. The sidecar replaces `options.output_expectations`, which no project is stated to use, so there is no deprecation period and no coexistence of the two sources.

The repository already uses this pattern three times: `shapeshifter.mapping.yml`, `shapeshifter.tasks.yml`, and `shapeshifter.layout.yml`. A fourth fixed-name sidecar follows an established convention instead of adding another key to `options`.

The smallest version is a project-local YAML file, a loader, and lifecycle protection for the file name. It adds no API, no editor, and no schema version.

## Problem

Output expectations are declared at `options.output_expectations`, in the same section as `data_sources`, `validation`, `translations`, `ingesters`, `reconciliation`, `finally`, `fixed_entity_types`, and the deprecated `mappings`. Two failures follow from that placement.

First, the `options` section is written as a whole. `ProjectService.save_options_boundary` calls `YamlService.merge_boundary(file_path, "options", options)`, which replaces `doc["options"]` entirely. A client that sends a partial options mapping through `PUT /projects/{name}` therefore removes the expectation declarations without touching them. Nothing reports that the checks stopped running: a project with no expectations looks like a project that is correctly configured to have none.

Second, the declarations are hard to find and review. They are run-time checks on produced data, not project transformation settings, and they sit in a section that is edited for unrelated reasons. In the project folder they have no distinct artifact, unlike mappings, tasks, and layout.

This matters now because the feature is new and no editor for it exists, so the intended authoring surface is YAML. The project owner states that no project declares `options.output_expectations`. This was not verified against deployed project folders (see Risks And Tradeoffs).

## Scope

- A fixed-name sidecar file: name, location, and schema.
- Loading and declaration validation for Core, backend execution, project-table ingestion, and explicit project validation.
- Loading the sidecar once per full run, so validation and evaluation use the same declarations.
- Removing `options.output_expectations` as a declaration source. The sidecar is the only source.
- Reserving the file name in the generic project-file delete action and the target-model file picker.
- Project documentation that lists the sidecar as a project artifact, shipped in the same change as the loader.

## Non-Goals

- Changing metrics, comparison rules, null-key handling, grouping rules, write gating, or result payloads.
- Read and write endpoints for the sidecar content. Authors edit the file in the project folder (see Authoring).
- Adding an authoring form, file picker, project YAML editor tab, or schema-driven editor for expectations.
- A `version` field in the file. A later format change can introduce one.
- Moving other `options` groups into sidecars.
- Applying expectations to previews, samples, materialization, or partial-entity requests.
- Supporting more than one expectation file per project, or shared cross-project expectation files. Decided: not supported now or later; the fixed-name, one-file-per-project rule stays.
- Migration or cutover work: migration scripts, converters, a deprecation period, or running both sources side by side.

## Current Behavior

Verified in the repository:

- Declarations live at `options.output_expectations`. `src/output_expectations.py` reads `project.options.get("output_expectations", [])`; `src/specifications/output_expectations.py` reads `project_cfg["options"]["output_expectations"]` and reports issues with field paths under `options.output_expectations[...]`.
- `src/workflow.py::workflow` validates declarations from `resolved_project.cfg`, then calls `normalize_project`, which reads `resolved_project.options` again to decide whether to evaluate and to evaluate. Validation and evaluation are two separate reads of the declarations.
- `workflow()` returns a failed evaluation before `store()` and raises when output is incomplete.
- Declaration checks run on both full-run write paths even when optional pre-run validation is disabled (`ExecuteService.execute_workflow`, `ProjectIngesterService`).
- Explicit project validation (`ValidationService`) runs `CompositeProjectSpecification`, which includes `OutputExpectationsSpecification`.
- No dedicated endpoint, editor, or CLI flag exists for expectations. Writers use `PUT /projects/{name}` (boundary save that replaces `options`) or `PUT /projects/{name}/raw-yaml`.
- Three fixed-name sidecars already resolve from the project folder: `MappingManager` reads `shapeshifter.mapping.yml`, `TaskListSidecarManager` reads `shapeshifter.tasks.yml`, and `LayoutSidecarManager` reads `shapeshifter.layout.yml`. The tasks sidecar is a plain named YAML section without a version field.
- `ShapeShiftProject.filename` defaults to `in-memory-config.yml` when no file name is given (`src/model.py`).
- `ProjectFileManager.delete_project_file` protects only the name `shapeshifter.yml`. `ProjectService.list_target_model_files` offers every project-local `.yml` and `.yaml` file as a target model.
- `ProjectService.copy_project` copies the entire project directory, so a new sidecar file is copied without additional work.
- `options.mappings` is already deprecated with a warning that names the replacement sidecar (`src/normalizer.py`).
- Superseded configuration still has to be resolved before validation: `ShapeShiftProject.from_file` resolves `@include:`, `@load:`, and `@value:` before the project object exists.

## Proposed Design

### File and schema

Add `shapeshifter.expectations.yml` in the project folder, beside `shapeshifter.yml`.

```yaml
expectations:
  - name: site-count
    entity: site
    metric: row_count
    equals: 7
  - name: dataset-count
    entity: dataset
    metric: row_count
    min: 10
    max: 15
  - name: sites-per-project
    entity: site
    metric: grouped_row_count
    column: Projekt
    groups:
      "19_0013": { min: 1 }
      "19_0014": { min: 1 }
      null: { max: 0 }
```

- `expectations` is a list of the same declarations accepted today, with the same fields, metrics, comparisons, group rules, and uniqueness requirements.
- The file shape is validated strictly. `expectations` must be a list, and unknown top-level keys are declaration errors. The file is a checked declaration, not a place for notes.
- There is no `version` field. The declaration format carries over unchanged, so a version would add an authoring requirement without distinguishing any format. If a later change alters the format, it can add a version key then; the unknown-key rule means today's files are not misread.
- No `@include`, `@load`, `@value`, or `${ENV}` resolution inside this file in the first version. The file is read as written, so what validation sees is what authors wrote.

### Resolution rule

Core resolves the sidecar from the directory containing the project file.

- The sidecar path is `Path(project.filename).parent / "shapeshifter.expectations.yml"`.
- A project that has no real file name (`filename` left at the `in-memory-config.yml` default) resolves no sidecar, never probes the working directory, and has expectations off. This keeps existing in-memory callers and tests working unchanged.
- Because the name is fixed, nothing in `shapeshifter.yml` references the file. A project folder containing only `shapeshifter.yml` and the sidecar is a complete configuration.

### One set of declarations per run

Core reads and parses the sidecar once when it resolves the project for a full run. The existing declaration validator and the existing evaluator both receive that parsed result. Neither reads the file itself. An edit or deletion of the file during a run therefore cannot change which checks run between validation and evaluation.

### Loading and declaration validation

- A loader in `src/sidecars/` reads and parses the file, following the existing sidecar modules.
- `OutputExpectationsSpecification` validates the parsed declarations. The metric, limit, entity, column, key, and group-value rules do not change.
- Reported field paths change from `options.output_expectations[i]` to `shapeshifter.expectations.yml: expectations[i]`, so error messages name the file an author must edit.
- A missing file is not an error and means no checks. A file that exists but cannot be read or parsed (for example malformed YAML) produces a declaration error with the file name and the YAML problem. A silent "expectations off" result is not acceptable for a file that exists and is broken.
- Declaration errors block both full-run write paths, which keep running the declaration check even when optional pre-run validation is disabled.
- Explicit project validation reports the same sidecar declaration errors, so authors see them without starting a run.

### Execution and reporting

Unchanged. Evaluation still runs on complete normalized tables before optional foreign-key removal and column translation. A failed check is still an execution validation failure that withholds dispatcher output and ingester writes. Response fields, `output_expectation_results`, CLI reporting, and the separation from `validation_passed` stay as shipped.

### Replacing `options.output_expectations`

- Core stops reading `options.output_expectations`. The sidecar is the only declaration source.
- A project that still has the options key gets a declaration error that names `shapeshifter.expectations.yml`, so the key is never silently ignored. This error stays even though no project is stated to use the key.
- No migration tooling, deprecation warning, or two-source rule is needed.

### Authoring

This proposal adds no API or editor. Maintainers author the file in the project folder and deploy it with the project through the existing project-folder workflow, the same way as the other three sidecars. The shared-copy `PUT /projects/{name}/raw-yaml` route is not extended.

The upload route accepts only data files (Excel and CSV), so a user who works only in the browser cannot add the file. Whether that is acceptable for the first release is an open question below. If it is not, a whole-file read and write endpoint pair is the follow-up; it has no read-modify-write step, so it would need only an atomic replacement under the existing project write lock.

### Lifecycle

- Copying a project copies the sidecar, because `copy_project` copies the directory.
- The sidecar is project configuration, not a data file. The generic project-file delete action rejects the name `shapeshifter.expectations.yml`, as it already does for `shapeshifter.yml`, and the target-model picker does not offer it. Without this, the unused-data-file action could delete the file and silently disable the checks, and the picker could offer it as a target model.
- Deliberate removal means deleting the file from the project folder. It disables the checks and leaves `shapeshifter.yml` untouched. The documentation states this.
- No per-run log line reports whether expectations were configured. It would add noise on every run and could not tell an intentional absence from an accidental deletion.

### Documentation

The change that ships the loader also documents `shapeshifter.expectations.yml` as a first-class project artifact, listed beside `shapeshifter.mapping.yml` and `shapeshifter.tasks.yml` in the project documentation. The entry names the file, its `expectations` schema, the one-file-per-project rule, and how to remove the checks deliberately. Which documents carry the listing is decided in the task plan.

## Alternatives Considered

- **`metadata.output_expectations` with a file picker.** Metadata already carries identity, provider binding, and target-model selection, and part of it is server-managed. Adding a run-time check there mixes two responsibilities. It also requires a new `ProjectMetadata` field, an allow-list entry in `ProjectMapper.to_core_dict` (that mapping drops unknown metadata keys), schema regeneration, a picker in `MetadataEditor.vue`, and an upload allow-list change: all to store one reference that a fixed filename avoids. Rejected.
- **A top-level `output_expectations:` section in `shapeshifter.yml`.** Simpler than metadata and avoids the `options` replacement problem, but still grows the main file and still shares a whole-file rewrite boundary. Deferred; the sidecar is the smaller surface.
- **Sidecar plus read and write endpoints in this change.** Gives browser-only users an authoring path, but adds two routes, authorization rows, backups, and writer coordination while the editor stays out of scope. Deferred until hosted authoring is a stated requirement.
- **Keep declarations in `options`.** Requires no work, but leaves the silent-loss failure and the placement problem in place.

## Risks And Tradeoffs

- **Silent disable when the file is renamed or deleted.** A missing sidecar means "no checks". The delete action and target-model picker cannot cause it, because they reject the name. A manual rename or deletion in the project folder still can. Accepted because the same exposure already exists for the other three sidecars; the documentation names the file and the removal procedure.
- **A second configuration file per project.** Authors must know the file exists. The fixed name, the project documentation, and the declaration-error paths are the discovery mechanism.
- **No browser authoring path.** Users who cannot reach the project folder cannot configure expectations until the endpoint follow-up exists.
- **Whole-section replacement no longer matters for expectations, but still matters for other options.** This proposal does not fix partial `options` writes for `data_sources`, `validation`, or `ingesters`.
- **Unverified cutover assumption.** The statement that no project uses `options.output_expectations` comes from the project owner and was not checked against deployed project folders. Direct cutover is reasonable on that statement. The explicit error for the old key limits the damage if it is wrong, but usage must be confirmed before release.
- **Test churn.** Existing tests that declare expectations in `options.output_expectations` or assert its field paths move to the sidecar.

## Testing And Validation

- Sidecar declared: checks evaluate on both full-run paths, with results matching the current behavior for all three metrics.
- No sidecar: behavior identical to today, empty `output_expectation_results`.
- In-memory project (default file name): no sidecar probed, even when the working directory contains the file.
- Single read per run: a test that changes or removes the file after validation and before evaluation still evaluates the validated declarations.
- `options.output_expectations` present: declaration error naming the sidecar; no output written.
- Malformed sidecar, `expectations` not a list, unknown top-level key, unknown entity, invalid column, invalid limits, non-scalar group value, duplicate name: declaration errors before either write path, with the file named.
- Explicit project validation reports the same sidecar declaration errors.
- Failed check and incomplete entity: no dispatcher output and no ingester writes, results reported for every configured check and group.
- Preview, sample, materialization, and partial-entity requests: no expectation evaluation.
- Project copy: the sidecar is present under the new project folder and resolves there.
- Generic file delete rejects `shapeshifter.expectations.yml`; the target-model picker does not list it.
- Reporting parity: API response fields and CLI output unchanged for the same declarations.

## Acceptance Criteria

- `P-AC-1` A project folder with `shapeshifter.yml` and `shapeshifter.expectations.yml` evaluates every declared check in full dispatcher runs and full project-table ingestion runs, with unchanged metrics, comparisons, grouping, and null rules.
- `P-AC-2` A project without a sidecar behaves exactly as today: no evaluation, empty `output_expectation_results`, and no new errors or warnings. A project with the default in-memory file name never probes the working directory for a sidecar.
- `P-AC-3` Declaration errors from the sidecar, including a malformed file, a non-list `expectations`, an unknown top-level key, unknown entity, invalid grouping column, missing business keys, and invalid limits, prevent both full-run write paths and name `shapeshifter.expectations.yml` in the reported field path.
- `P-AC-4` Core no longer evaluates checks from `options.output_expectations`. A project that contains the key fails declaration validation with an error that names `shapeshifter.expectations.yml`, and no output is written.
- `P-AC-5` Each full run reads and parses the sidecar once. The same parsed declarations feed declaration validation and evaluation, and a change to the file after that read does not alter the run.
- `P-AC-6` Explicit project validation reports the sidecar declaration errors with the same field paths as the full-run check.
- `P-AC-7` Expectation results keep their shipped shape and gating behavior: every configured check and group is reported, a failed check or incomplete entity withholds dispatcher output and ingester writes, and expectation status stays separate from `validation_passed`.
- `P-AC-8` Copying a project copies the sidecar. The generic project-file delete action rejects `shapeshifter.expectations.yml`, and the target-model picker does not list it. Removing the file from the project folder disables the checks without editing `shapeshifter.yml`.
- `P-AC-9` The project documentation lists `shapeshifter.expectations.yml` beside `shapeshifter.mapping.yml` and `shapeshifter.tasks.yml`, states how to remove the checks deliberately, and ships in the same change as the loader.

## Planning Handoff

Confirmed decisions:

- Sidecar file, not metadata and not a top-level section. Fixed name `shapeshifter.expectations.yml`, no reference from `shapeshifter.yml`.
- Schema is a single `expectations` list with strict file-shape validation. No `version` field. Same declarations as today.
- No directive resolution inside the sidecar.
- The sidecar replaces `options.output_expectations`; the old key gets an explicit error. No migration, deprecation, or coexistence.
- The sidecar is read once per full run, and validation and evaluation share that result.
- Explicit project validation reports sidecar declaration errors.
- The file name is reserved in the generic file delete action and the target-model picker.
- No read or write API and no frontend component in this change.
- Evaluation, gating, and reporting behavior is unchanged.
- One sidecar per project. No shared or cross-project expectation file.
- The sidecar is documented as a first-class project artifact in the same change that ships the loader.

Constraints and behavior to preserve:

- Expectation evaluation stays on complete normalized tables before optional foreign-key removal and column translation.
- Declaration checks run on both full-run write paths regardless of optional pre-run validation.
- No evaluation for previews, samples, materialization, validation-only requests, or partial-entity runs.
- Read-only SQL, project-folder containment, and authorization behavior for project files stay as they are.
- `src/` must not import backend modules.

Expected validation outcomes:

- Parity with the shipped behavior: the same declarations, written in the sidecar, produce the same results as before.
- No dispatcher output and no ingester writes on any failed check.
- Reported field paths name the sidecar file.

## Open Questions

- Must browser-only users author the sidecar in the first release? Default: no, maintainers author it in the project folder. If yes, add the whole-file read and write endpoints (with route inventory rows, authorization, and an atomic replace under the project write lock) before the loader ships. Resolve before the phase plan is written.
- Do any deployed project folders declare `options.output_expectations`? Resolve before release. Not blocking for phase planning.

## Final Recommendation

Adopt `shapeshifter.expectations.yml` as the only declaration source for output expectations and remove `options.output_expectations`. Keep the first version minimal: one `expectations` list, one read per run shared by validation and evaluation, reserved file-name handling in the delete action and target-model picker, and no new API. The change follows three existing sidecar precedents, removes the silent-loss failure caused by whole-section `options` writes, and keeps every measurement, gating, and reporting behavior already shipped.
