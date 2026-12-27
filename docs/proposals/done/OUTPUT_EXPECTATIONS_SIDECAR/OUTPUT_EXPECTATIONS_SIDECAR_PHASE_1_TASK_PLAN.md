# Output Expectations Sidecar: Phase 1 Task Plan

## Phase Summary

**Goal:** Replace `options.output_expectations` with the project-local `shapeshifter.expectations.yml` in one delivery, preserving full-run measurement, gating, and reporting.

**Readiness:** Validated for implementation. The [phase plan](./OUTPUT_EXPECTATIONS_SIDECAR_PHASE_PLAN.md#phase-1-switch-to-the-project-local-sidecar) marks this phase ready. The [proposal](./OUTPUT_EXPECTATIONS_SIDECAR.md) supplies the fixed file format and behavior.

**Constraints:** One sidecar per project; one read and parse per full run; no directive resolution inside it. The retired key is an error, not a fallback. Keep evaluation before foreign-key removal and translation, and do not evaluate in previews, samples, materialization, partial-entity runs, or validation-only requests. The project-table ingestion dry run is different: it shares ingestion preparation and must retain expectation results.

**Phase acceptance criteria**

1. [x] `PH1-AC-1` (from `P-AC-1`): Both full-run write paths evaluate every check with the existing metric, comparison, grouping, and null rules.
2. [x] `PH1-AC-2` (from `P-AC-2`): No sidecar and no retired key means no checks, empty results, and no new errors or warnings; the default in-memory filename never probes the working directory.
3. [x] `PH1-AC-3` (from `P-AC-3`): Unreadable, malformed, wrongly shaped, or invalid sidecars block both write paths and report a field path naming the file, including with optional pre-run validation off.
4. [x] `PH1-AC-4` (from `P-AC-4`): The retired key fails declaration validation and names the replacement; no output is written, whether or not a sidecar exists.
5. [x] `PH1-AC-5` (from `P-AC-5`): Each full run reads and parses once; validation and evaluation use the same declarations even if the file changes or disappears.
6. [x] `PH1-AC-6` (from `P-AC-6`): Explicit project validation reports the same declaration field paths without evaluating output.
7. [x] `PH1-AC-7` (from `P-AC-7`): API and CLI report formats, all check and group results, and separation from `validation_passed` remain unchanged; failed checks and incomplete entities prevent writes.
8. [x] `PH1-AC-8` (from `P-AC-8`): Copies retain and resolve the sidecar in the copied folder; generic deletion rejects it and the target-model picker omits it. Deliberate folder removal disables checks without changing the project YAML.
9. [x] `PH1-AC-9` (from `P-AC-9`): Project documentation lists the sidecar beside the mapping and task files and explains its list, one-file rule, and deliberate removal in the same change.

## Repository Findings

**Repository basis:** `atomic-change-request-identity-confirmation`, commit `2a526f77`, 2026-12-22. The untracked phase plan was read as the requested source; no other uncommitted changes were reported. Graphify was current and its query was checked against the source below.

| Evidence | Current behavior | Planning implication |
| --- | --- | --- |
| `src/workflow.py::workflow`, `normalize_project` | `workflow` validates the options key; `normalize_project` reads it again and evaluates before output transforms. Incomplete output blocks storage. | Pass one loaded snapshot through both functions; retain the gate and transform order. |
| `src/output_expectations.py::evaluate_output_expectations`, `src/specifications/output_expectations.py::OutputExpectationsSpecification` | The evaluator and specification independently read the old key. The specification provides `OUTPUT_EXPECTATION_INVALID` issues and field paths. | Supply declarations to both; keep existing metric and declaration logic and issue mapping. |
| `src/specifications/project.py::CompositeProjectSpecification` | The default composite creates the expectation specification from a config dictionary. | Pass the snapshot into the composite without making the specification read files; config-only callers must still reject the old key. |
| `backend/app/services/execute_service.py::execute_workflow`, `_validate_project` | Optional composite validation or a mandatory expectation-only check occurs before `workflow`, which validates again. | Load before either branch and pass the same snapshot to the selected validation and Core workflow. |
| `backend/app/services/project_ingester_service.py::_load_validated_project`, `_prepare_ingestion` | Composite validation precedes normalization; ingestion and dry run share preparation. `validate_project_tables` normalizes without evaluation. | Return the snapshot with the validated project and pass it to full-run normalization; keep validation-only evaluation off. |
| `backend/app/services/validation_service.py::validate_project`, `backend/app/api/v1/endpoints/projects.py::validate_project`, `src/workflow.py::validate_project` | Explicit backend validation receives `source_path`; CLI validation has a Core project filename. The backend maps `SpecificationIssue.field` to API errors. | Load from that project path and use the same specification and fields as execution. An absent path must not use the working directory. |
| `src/model.py::ShapeShiftProject.__init__`, `backend/app/mappers/project_mapper.py::ProjectMapper.to_core` | The Core filename defaults to `in-memory-config.yml`; the mapper preserves a saved project's filename. | Recognize the default exactly and do not probe for in-memory projects; retain mapper and directive boundaries. |
| `src/path_resolution.py::resolve_contained_path`, `backend/app/services/project/file_manager.py::FileManager.delete_project_file`, `backend/app/services/project_service.py::ProjectService.list_target_model_files` | Managed paths are containment-checked; deletion reserves `shapeshifter.yml`, while the picker lists project-local YAML files. | Contain sidecar reads within the project folder, protect deletion, and exclude this name from local picker results. |
| `backend/app/services/project/project_operations.py::ProjectOperations.copy_project` | `shutil.copytree` copies the project directory before updating copied metadata. | Test copying and resolving from the destination; no copy implementation change is expected. |
| `docs/CONFIGURATION_GUIDE.md` | The project structure and Output Expectations section still describe the options key; no project artifact list names the task sidecar. | Replace those instructions and add the three sidecars together in Project File Structure. |

`default_entity` is a fallback source entity, not a partial-run selector. Do not treat it as a reason to disable expectations.

## Scope

**In scope:** Core sidecar loading and structural checks, full dispatcher and project-table ingestion paths, explicit validation, existing reporting contracts, project file protection, focused regression tests, and the configuration guide.

**Out of scope:** New endpoints or frontend controls, migration tooling, multiple sources or files, metric changes, and other options-save behavior. Do not change authorization, read-only SQL, project containment, or write ordering.

## Work Breakdown

### Area 1: Load and validate one sidecar snapshot

**Objective:** Represent a missing, valid, or invalid sidecar without losing errors or reading it from the declaration specification.

**Affected code:** `src/sidecars/expectations.py` **NEW**; `src/specifications/output_expectations.py::OutputExpectationsSpecification`; `src/specifications/project.py::CompositeProjectSpecification`; `tests/test_expectations_sidecar.py` **NEW**; `tests/specifications/test_project.py`.

**Dependencies:** None.

* [x] `T1.1` **Change:** Add a Core loader and a per-request snapshot.
  * **Target:** `src/sidecars/expectations.py` **NEW**.
  * **Current → required:** No expectations sidecar exists → read the fixed filename beside a real project filename once and return the parsed declaration data or a structured load/shape error.
  * **Implementation:** Use safe YAML parsing without the project directive resolver. Accept only a mapping with exactly one `expectations` key whose value is a list. A missing file yields an empty snapshot; default `in-memory-config.yml` and an absent filename do not probe the working directory. Preserve malformed YAML, decoding, permission, and other read errors as errors naming `shapeshifter.expectations.yml`, rather than treating them as absence. Check containment within the project folder, including symlinks; a dangling or escaping sidecar is not an absent optional file. Keep the snapshot independent of backend models and do not cache it across runs.
  * **Constraints:** Do not mutate project configuration, resolve directives, or add sidecar writes. Only ordinary file-not-found is an empty configuration.
  * **Validation:** `V-1` covers valid and empty lists, missing/in-memory files, shape and read errors, directives, and contained-path cases.
* [x] `T1.2` **Change:** Validate the snapshot and reject the retired key.
  * **Target:** `src/specifications/output_expectations.py::OutputExpectationsSpecification`, `src/specifications/project.py::CompositeProjectSpecification`.
  * **Current → required:** The specification reads `options.output_expectations` → it receives the snapshot, reports loader errors as structural issues, and checks its list with the existing rules. Any presence of the old key, including an empty list and when a sidecar exists, is an error naming the replacement.
  * **Implementation:** Pass the snapshot explicitly into the default expectation specification. Use `shapeshifter.expectations.yml: expectations[index]` and the corresponding nested suffixes for declaration issue fields; use a file-naming field for file/shape errors. Keep `OUTPUT_EXPECTATION_INVALID`, entity/column context, and all current checks. Config-only composite callers remain usable without file I/O and still reject the old key.
  * **Constraints:** No second read or directive resolution in either specification. Do not change metric semantics or silently ignore invalid input.
  * **Validation:** `V-1` compares the existing invalid entity, column, key, metric, limit, group-value, duplicate-name, and unknown-field cases and checks retired-key rejection.
* [x] `T1.3` **Change:** Add loader and specification regression cases.
  * **Target:** `tests/test_expectations_sidecar.py` **NEW**, `tests/specifications/test_project.py`.
  * **Current → required:** Existing declaration tests construct the retired options key → they supply snapshots and assert sidecar paths; separate cases retain the old key solely to assert rejection.
  * **Implementation:** Use `tmp_path`; inject a read failure rather than relying on filesystem permissions. Test malformed and empty YAML, non-mapping root, missing/non-list `expectations`, extra top-level keys, literal directive-like values, unknown YAML tags, file read errors, escaping/dangling symlinks, and an in-memory project while a sidecar exists in the working directory.
  * **Constraints:** Verify absence causes neither errors nor warnings and does not open the working-directory sidecar.
  * **Validation:** `V-1`.

**Completion evidence:** The loader returns one usable snapshot or explicit file-naming errors, and the pure specification reports the established declaration checks from that snapshot.

### Area 2: Share the snapshot in Core execution

**Objective:** Validate and evaluate exactly the same declarations for each Core full run.

**Affected code:** `src/workflow.py::{workflow,normalize_project,validate_project}`; `src/output_expectations.py::evaluate_output_expectations`; `tests/test_output_expectations.py`; `tests/test_workflow.py`; `tests/test_shapeshift_cli.py`.

**Dependencies:** Area 1.

* [x] `T2.1` **Change:** Thread the snapshot through validation and evaluation.
  * **Target:** `src/workflow.py::{workflow,normalize_project,validate_project}`, `src/output_expectations.py::evaluate_output_expectations`.
  * **Current → required:** Core checks the old key in separate steps → a full `workflow` loads once unless its caller already supplies the snapshot, validates it before normalization, and passes the same declarations to the evaluator.
  * **Implementation:** Give the full workflow an explicit optional snapshot input that distinguishes “not supplied” from an already loaded empty snapshot. Pass validated declarations to `normalize_project` and the evaluator; neither rereads the file. `normalize_project` with expectation checks off must not load or evaluate the sidecar. Explicit Core validation loads once and passes the snapshot to the composite. Keep `continue_on_error`, complete-table gating, existing return shapes, and evaluation before `drop_foreign_key_columns` and translation.
  * **Constraints:** Retain existing file/path project resolution and asynchronous calls. Empty snapshots produce the existing no-evaluation behavior.
  * **Validation:** `V-1`, `V-2`.
* [x] `T2.2` **Change:** Preserve Core metrics, reporting, and write gates with sidecar fixtures.
  * **Target:** `tests/test_output_expectations.py`, `tests/test_workflow.py`, `tests/test_shapeshift_cli.py`.
  * **Current → required:** Tests supply expectations through project options → direct evaluator tests pass declarations explicitly and full-run tests write the sidecar next to a `tmp_path` project.
  * **Implementation:** Keep the existing row-count, nullable and required business-key, grouped/null, inclusive-bound, missing-column, and incomplete-entity assertions. Count actual loader reads/parses and replace or delete the file after validation but before evaluation; assert original results and one read. Assert invalid declarations and failed/incomplete output do not call `store` or `log_shapes`. Exercise CLI validation-only and existing ordered result/exit output.
  * **Constraints:** The same inputs must give the existing measured values, group order, status, and failure reasons; no expectations must still return `None` from Core workflow.
  * **Validation:** `V-2`.

**Completion evidence:** A sidecar edit between validation and evaluation cannot change a Core run, and the previous metric and write-gating assertions pass.

### Area 3: Integrate backend runs and explicit validation

**Objective:** Use one snapshot across backend validation and Core execution, while preserving request-specific behavior.

**Affected code:** `backend/app/services/execute_service.py::{execute_workflow,_validate_project}`; `backend/app/services/project_ingester_service.py::{_load_validated_project,_prepare_ingestion,validate_project_tables,dry_run_project_tables}`; `backend/app/services/validation_service.py::validate_project`; existing backend service and API tests listed below.

**Dependencies:** Areas 1 and 2.

* [x] `T3.1` **Change:** Share a loaded snapshot through both write paths.
  * **Target:** `backend/app/services/execute_service.py::{execute_workflow,_validate_project}`, `backend/app/services/project_ingester_service.py::{_load_validated_project,_prepare_ingestion}`.
  * **Current → required:** Backend validation and Core execution separately access declarations → load once from the mapped project's filename and pass that snapshot through the composite or expectation-only check and into full-run normalization.
  * **Implementation:** Cover dispatcher requests with `run_validation` both true and false. Return the snapshot alongside the validated project in ingestion preparation and reuse it for normal ingestion and dry run. Keep failed declaration checks before output-target setup or ingester writes; pass load errors through the existing failure responses. Update directly affected mocks and calls for the new argument.
  * **Constraints:** Preserve `ProjectMapper.to_core`, authorization, result payloads, `validation_passed`, and existing behavior when no sidecar exists. Do not reload on workflow entry when a snapshot was supplied.
  * **Validation:** `V-3`, `V-5`.
* [x] `T3.2` **Change:** Use the same structural checks in explicit validation.
  * **Target:** `backend/app/services/validation_service.py::validate_project`; `backend/tests/services/test_validation_service.py`; `backend/tests/api/v1/test_projects.py`; `backend/tests/api/v1/test_validation.py`.
  * **Current → required:** Explicit validation passes only resolved project config to the composite → load by its existing `source_path`, pass the snapshot, and retain the same issue-to-API mapping as full-run checks.
  * **Implementation:** Compare exact `field` values for the same malformed/invalid sidecar in explicit validation, dispatcher validation, and ingestion. Assert no evaluator call during explicit project, entity, data, or project-table validation. With no source path, do not inspect the current directory.
  * **Constraints:** Resolve directives only in the main project config as before; never resolve the sidecar's values or save resolved configuration.
  * **Validation:** `V-4`, `V-5`.
* [x] `T3.3` **Change:** Test backend parity, one read, and excluded operations.
  * **Target:** `backend/tests/services/test_execute_service_expectations.py`, `backend/tests/services/test_project_ingester_service.py`, `backend/tests/services/test_shapeshift_service.py`, `backend/tests/services/test_materialization_service.py`, `backend/tests/api/v1/test_execute.py`, `backend/tests/api/test_project_ingester_routes.py`.
  * **Current → required:** Backend fixtures declare the old key or mock evaluations → use sidecar files and retain response assertions; add a real normalization/evaluation path rather than relying only on mocked results.
  * **Implementation:** With the same fixed-entity input and sidecar, assert row, distinct-key, and grouped results on both full-run paths, including nulls and all result fields. Test invalid YAML/declarations and the retired key with and without a sidecar; assert neither writer runs, including `run_validation=false`. Count loads/parses with validation on and off, and mutate/delete the file after validation on dispatcher and ingestion paths. Check failed and incomplete output, downstream failure results, API/CLI-compatible shapes, and dry-run results. With a configured sidecar, spy on evaluation for preview, sample, materialization, partial-entity, and validation-only requests and assert it is not called.
  * **Constraints:** Use temporary project folders, existing authorized client and fake ingester fixtures, and no real network or database. Keep dry-run behavior separate from validation-only behavior.
  * **Validation:** `V-3`, `V-4`, `V-5`.

**Completion evidence:** Both paths load once and return the original validated results after the sidecar changes; excluded operations do not evaluate it.

### Area 4: Protect and document the project file

**Objective:** Prevent generic project actions from disabling checks and explain project-folder authoring.

**Affected code:** `backend/app/services/project/file_manager.py::FileManager.delete_project_file`; `backend/app/services/project_service.py::ProjectService.list_target_model_files`; related service/API tests; `docs/CONFIGURATION_GUIDE.md`.

**Dependencies:** Areas 1–3 for the documented behavior.

* [x] `T4.1` **Change:** Reserve the sidecar name in the two existing file actions.
  * **Target:** `backend/app/services/project/file_manager.py::FileManager.delete_project_file`, `backend/app/services/project_service.py::ProjectService.list_target_model_files`, `backend/tests/services/test_file_manager.py`, `backend/tests/services/test_project_service.py`, `backend/tests/api/v1/test_projects.py`.
  * **Current → required:** Generic deletion protects only the project YAML, and the picker lists the sidecar → reject deletion using the existing bad-request behavior and omit it from project-local target models.
  * **Implementation:** Reuse the Core filename constant. Test protected deletion leaves the file intact; normal data deletion still works; the authorized picker omits the sidecar while keeping ordinary local and shared models. Extend the copy fixture with a valid sidecar, verify identical contents and resolution from the copied folder, then deliberately remove the source file and show the source has no checks while its `shapeshifter.yml` and the copied sidecar are unchanged.
  * **Constraints:** Keep containment, symlink checks, project authorization, and shared model selection intact. Do not change copy implementation unless a test demonstrates it is necessary.
  * **Validation:** `V-6`.
* [x] `T4.2` **Change:** Update the project configuration guide in the same delivery.
  * **Target:** `docs/CONFIGURATION_GUIDE.md` (Project File Structure and Output Expectations).
  * **Current → required:** The guide puts declarations under `options` → list `shapeshifter.expectations.yml` beside `shapeshifter.mapping.yml` and `shapeshifter.tasks.yml`, and show a top-level `expectations` list in the sidecar example.
  * **Implementation:** Explain fixed project-folder location, one file, strict shape, no directives, no file means no checks, deliberate removal, legacy-key error, and the preserved full-run/dry-run and validation-only behavior. Remove the old options example; preserve metric, comparison, grouping, null, and reporting explanations.
  * **Constraints:** No new API/editor or migration instructions; do not describe the planned loader as shipped before implementation.
  * **Validation:** `V-8`.

**Completion evidence:** File actions and copy tests pass, and the guide describes the implemented file and its removal.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
| --- | --- | --- | --- |
| `PH1-AC-1` | `T1.2`, `T2.1`, `T2.2`, `T3.1`, `T3.3` | `V-1`, `V-2`, `V-3` | Both write paths report matching metrics and all groups. |
| `PH1-AC-2` | `T1.1`, `T1.3`, `T2.1`, `T3.1` | `V-1`, `V-2`, `V-3` | Missing and in-memory cases stay quiet and return no results. |
| `PH1-AC-3` | `T1.1`, `T1.2`, `T1.3`, `T3.1`, `T3.3` | `V-1`, `V-3`, `V-4` | File-naming declaration errors precede both writes, also with validation disabled. |
| `PH1-AC-4` | `T1.2`, `T1.3`, `T3.1`, `T3.3` | `V-1`, `V-3` | Old key is rejected with or without the sidecar and no write occurs. |
| `PH1-AC-5` | `T1.1`, `T2.1`, `T2.2`, `T3.1`, `T3.3` | `V-2`, `V-3` | Read/parse count is one and later file edits do not change results. |
| `PH1-AC-6` | `T1.2`, `T2.1`, `T3.2` | `V-1`, `V-2`, `V-4` | Explicit and full-run field paths match without evaluation. |
| `PH1-AC-7` | `T2.1`, `T2.2`, `T3.1`, `T3.3` | `V-2`, `V-3`, `V-5` | Existing API/CLI shapes and write gates hold for all results. |
| `PH1-AC-8` | `T1.1`, `T4.1` | `V-1`, `V-6` | Copy, destination resolution, protected delete, picker, and deliberate removal pass. |
| `PH1-AC-9` | `T4.2` | `V-8` | Guide lists all three files and explains the sidecar. |

## Validation And Testing

Run from the repository root. Tests below use temporary files and fakes, not shared databases. New tests named for this feature must include `expectation` in their names where the command uses `-k`.

| ID | Check, command, and expected result | Baseline |
| --- | --- | --- |
| `V-1` | `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q tests/test_expectations_sidecar.py tests/specifications/test_project.py` — loader/shape/error matrix and existing declaration rules pass with exact file fields. | Existing declaration class passed; new loader tests not yet present. |
| `V-2` | `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q tests/test_output_expectations.py tests/test_workflow.py tests/test_shapeshift_cli.py` — metric parity, one-read mutation/deletion, no writes, and CLI output pass. | Existing files passed. Snapshot tests not yet present. |
| `V-3` | Run `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/services/test_execute_service_expectations.py backend/tests/services/test_project_ingester_service.py backend/tests/api/test_project_ingester_routes.py -k 'expectation or incomplete or dry_run'` and `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/api/v1/test_execute.py` — both paths, optional validation, same-snapshot behavior, dry run, and response fields pass. | Existing expectation/incomplete selection passed; one existing dry-run test passed. The full execution API file and new sidecar cases were not run during planning. |
| `V-4` | `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/services/test_validation_service.py backend/tests/api/v1/test_projects.py backend/tests/api/v1/test_validation.py -k 'expectation or target_models'` — validation reports matching fields and does not evaluate. | Basic validation and existing picker test passed; new sidecar cases not yet present. |
| `V-5` | `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/services/test_shapeshift_service.py backend/tests/services/test_materialization_service.py backend/tests/services/test_project_ingester_service.py backend/tests/api/test_project_ingester_routes.py -k 'expectation or preview_entity_success or materialize_inline_explicit or dry_run'` — excluded operations never evaluate, while ingestion dry run retains results. | Existing preview, materialization, and validation-only route tests passed; new sidecar cases not yet present. |
| `V-6` | `.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/services/test_file_manager.py backend/tests/services/test_project_service.py backend/tests/api/v1/test_projects.py -k 'delete_project_file or copy_project or target_models or expectation'` — protected delete, copy/resolution/removal, picker, and normal file actions pass. | Existing delete/copy selection and picker test passed; new sidecar cases not yet present. |
| `V-7` | `.venv/bin/ruff check src tests backend` ; `.venv/bin/black --check src tests backend` ; `.venv/bin/isort --check-only src tests backend` ; `make pyright` ; `make check-layer-imports` — checks pass without changing unrelated files. Record any pre-existing failures separately. | Layer-import check passed. Formatting, lint, and type baselines not run during planning. |
| `V-8` | Review Project File Structure and Output Expectations in `docs/CONFIGURATION_GUIDE.md` against the implemented loader and run `make check-doc-links`. The guide lists all three sidecars, contains a valid example, and has no instructions to configure the retired key. | Not run: documentation change is planned. |

Planning baseline commands, run with `PYTHONDONTWRITEBYTECODE=1`:

```sh
.venv/bin/python -m pytest -n 0 -p no:cacheprovider -q tests/test_output_expectations.py tests/test_workflow.py tests/specifications/test_project.py::TestOutputExpectationsSpecification tests/test_shapeshift_cli.py
.venv/bin/python -m pytest -n 0 -p no:cacheprovider -q backend/tests/services/test_execute_service_expectations.py backend/tests/services/test_project_ingester_service.py backend/tests/api/test_project_ingester_routes.py backend/tests/api/v1/test_execute.py -k 'expectation or incomplete'
.venv/bin/python -m pytest -n 0 -p no:cacheprovider -q backend/tests/services/test_file_manager.py backend/tests/services/test_project_service.py -k 'delete_project_file or copy_project'
.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/services/test_validation_service.py::TestValidationServiceBasic backend/tests/api/v1/test_projects.py::TestProjectsGet::test_list_target_models_includes_distinct_local_and_shared_references backend/tests/services/test_project_ingester_service.py::test_dry_run_stops_before_the_ingester_like_a_normal_run
.venv/bin/python -m pytest -n 0 -p no:cacheprovider -o addopts= -q backend/tests/services/test_shapeshift_service.py::TestShapeShiftService::test_preview_entity_success backend/tests/services/test_materialization_service.py::TestMaterializeEntity::test_materialize_inline_explicit backend/tests/api/test_project_ingester_routes.py::test_project_validate_route_reports_no_output_expectation_results
make check-layer-imports
```

All six commands passed. The fourth collected five tests and the fifth three. The proposed sidecar tests cannot run until implementation.

### Implementation Validation Results (2026-12-23)

* `V-1`: Passed — 88 tests in `tests/test_expectations_sidecar.py` and `tests/specifications/test_project.py`.
* `V-2`: Passed — 143 tests across `tests/test_expectations_sidecar.py`, `tests/specifications/test_project.py`, `tests/test_output_expectations.py`, `tests/test_workflow.py`, and `tests/test_shapeshift_cli.py`.
* `V-3`: Passed — 68 tests for both write paths, optional validation, dry run, and response fields; 3 tests in `backend/tests/api/v1/test_execute.py`.
* `V-4`: Passed — 7 tests in explicit validation and target-model picker selections.
* `V-5`: Passed — 58 tests for excluded operations and dry-run results.
* `V-6`: Passed — 13 tests for file deletion protection, copy/resolution/removal, and target-model picker selection.
* `V-7`: Ruff, Black, isort, `make check-layer-imports` passed. `make pyright` reported 41 pre-existing errors in unchanged lines and unchanged files (`ingesters/sead_change_request/ingester.py`, `ingesters/sead_change_request/sql_builder.py`, `src/excel_bootstrap/writer.py`, `src/loaded_text.py`, reconciliation tests, and two existing lines in `backend/tests/services/test_project_ingester_service.py`); none are in changed production code.
* `V-8`: `make check-doc-links` passed; `docs/CONFIGURATION_GUIDE.md` lists all three sidecars, uses a top-level `expectations` example, and has no retired-key configuration example.
* Broader regression selection: 555 passed across the touched backend service and API test files, plus 21 passed in `backend/tests/authorization/test_service_access.py` and `backend/tests/api/v1/test_validation.py`.

## Deliverables

| Deliverable | Exact target | Task IDs | Completion evidence |
| --- | --- | --- | --- |
| Core loader | `src/sidecars/expectations.py` **NEW** | `T1.1` | Missing, valid, and error snapshots; `V-1`. |
| Structural checks | `src/specifications/output_expectations.py`, `src/specifications/project.py` | `T1.2` | Same declaration rules and file-naming issues; `V-1`. |
| Core execution | `src/workflow.py`, `src/output_expectations.py` | `T2.1` | One snapshot and unchanged evaluation/gates; `V-2`. |
| Backend integration | `backend/app/services/execute_service.py`, `backend/app/services/project_ingester_service.py`, `backend/app/services/validation_service.py` | `T3.1`, `T3.2` | Full-run and explicit validation share the required declarations; `V-3`–`V-5`. |
| File protection | `backend/app/services/project/file_manager.py`, `backend/app/services/project_service.py` | `T4.1` | Delete rejects the file and picker excludes it; `V-6`. |
| Core tests | `tests/test_expectations_sidecar.py` **NEW**, `tests/specifications/test_project.py`, `tests/test_output_expectations.py`, `tests/test_workflow.py`, `tests/test_shapeshift_cli.py` | `T1.3`, `T2.2` | `V-1`, `V-2` pass. |
| Backend tests | `backend/tests/services/test_execute_service_expectations.py`, `backend/tests/services/test_project_ingester_service.py`, `backend/tests/services/test_validation_service.py`, `backend/tests/services/test_shapeshift_service.py`, `backend/tests/services/test_materialization_service.py`, `backend/tests/services/test_file_manager.py`, `backend/tests/services/test_project_service.py`, `backend/tests/api/v1/test_execute.py`, `backend/tests/api/v1/test_projects.py`, `backend/tests/api/v1/test_validation.py`, `backend/tests/api/test_project_ingester_routes.py` | `T3.2`, `T3.3`, `T4.1` | `V-3`–`V-6` pass. |
| Project guide | `docs/CONFIGURATION_GUIDE.md` | `T4.2` | `V-8` passes in the loader change. |
| Progress record | This task plan | All tasks | Tracker and validation results updated with implementation. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
| --- | --- | --- | --- |
| 1: Snapshot and validation | Done | None | Loader, specification, retired-key rejection, and regression cases complete. |
| 2: Core execution | Done | Area 1 | One snapshot shared by validation and evaluation; metric and write-gate parity retained. |
| 3: Backend integration | Done | Areas 1 and 2 | Dispatcher execution, ingestion, dry run, and explicit validation share the snapshot; excluded operations do not evaluate. |
| 4: File protection and guide | Done | Areas 1–3 | Delete protection, picker exclusion, copy/removal behavior, and configuration guide complete. |

## Definition Of Done

* [x] Every phase criterion has task and validation evidence.
* [x] All work areas, deliverables, and tracker entries are complete.
* [x] `V-1`–`V-8` pass, or any pre-existing failure is recorded with its impact.
* [x] Metric, write-gating, reporting, and excluded-operation behavior is regression-tested.
* [x] Documentation and contracts match the shipped behavior.
* [x] Deviations and follow-up work are documented; no unresolved question affects implementation or validation.
* [x] If current repository behavior conflicts with this plan, stop and report the evidence rather than inventing a replacement design or broadening scope.

## Risks And Release Check

Before release, verify whether deployed project folders contain `options.output_expectations` and resolve any usage before shipping. This is a release check, not a phase-planning blocker. Do not silently accept the old key or add a second declaration source.
