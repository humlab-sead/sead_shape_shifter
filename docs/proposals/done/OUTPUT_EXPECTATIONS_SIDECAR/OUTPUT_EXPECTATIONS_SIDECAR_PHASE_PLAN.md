# Output Expectations Sidecar: Phase Plan

## Summary

Deliver the [Output Expectations Sidecar proposal](./OUTPUT_EXPECTATIONS_SIDECAR.md) in one phase. Move declarations to `shapeshifter.expectations.yml` beside `shapeshifter.yml`, while preserving what the checks measure, when they block writes, and how results are reported.

## Problem

Saving a partial `options` mapping replaces the entire section. That can remove `options.output_expectations` without warning, even when the edit has nothing to do with output checks.

## Scope

This phase covers sidecar loading, declaration validation, full dispatcher runs and project-table ingestion, file protections, and project documentation. Maintainers author the file in the project folder. There are no new endpoints, editor changes, migration tools, or periods when both declaration sources are supported.

## Current Position

- The dispatcher workflow validates declarations from project configuration and reads them again for evaluation. Backend execution and project-table ingestion use the same declaration rules, and explicit project validation includes those rules without evaluating the output.
- Project copy already copies the directory. The generic file delete action protects `shapeshifter.yml`, but the target-model picker currently offers project-local YAML files without excluding sidecars.

## Phase Plan

### Phase 1: Switch to the project-local sidecar

**Goal**

Make the sidecar the only declaration source without changing full-run output checks.

**Focus**

- Load one file beside `shapeshifter.yml`, with a single required `expectations` list, no schema version, and no directive resolution. Share the parsed declarations across the full run.
- Switch Core and backend execution, ingestion, and explicit validation to the sidecar. Reject `options.output_expectations` rather than ignoring it or using it as a fallback.
- Reserve the filename in project file actions and document the new artifact in the same change.

**Depends On**

- The shipped output expectation validator and evaluator, and the existing project-folder file workflow.
- Project-folder authoring only for the first release. Browser-only authoring is out of scope.

**Outputs**

- A complete change to the declaration source, with file protections, project documentation, and validation results showing parity with the shipped checks.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-1`) Full dispatcher runs and full project-table ingestion runs evaluate every declared check. `row_count`, `distinct_key_count`, and `grouped_row_count` keep their comparison, grouping, and null rules.
- `PH1-AC-2` (from `P-AC-2`) With neither the sidecar nor the retired key, no checks run, `output_expectation_results` is empty, and there are no new errors or warnings. A project with the default in-memory filename never probes the working directory.
- `PH1-AC-3` (from `P-AC-3`) An unreadable or malformed file, invalid file shape, or invalid declaration blocks both write paths and reports a field path naming `shapeshifter.expectations.yml`. This check runs even when optional pre-run validation is off.
- `PH1-AC-4` (from `P-AC-4`) The presence of `options.output_expectations` fails declaration validation with an error naming the replacement file. No output is written, whether or not a sidecar also exists.
- `PH1-AC-5` (from `P-AC-5`) Each full run reads and parses the sidecar once. Validation and evaluation use the same declarations, even if the file changes or is removed after that read.
- `PH1-AC-6` (from `P-AC-6`) Explicit project validation reports sidecar declaration errors at the same field paths as full-run validation, without evaluating output.
- `PH1-AC-7` (from `P-AC-7`) Reports retain their API and CLI formats, include every configured check and group, and keep expectation status separate from `validation_passed`. A failed check or incomplete entity prevents dispatcher output and ingester writes.
- `PH1-AC-8` (from `P-AC-8`) A project copy retains the sidecar and resolves it in the new folder. Generic file deletion rejects it, and the target-model picker omits it. Deliberate removal from the project folder disables the checks without changing `shapeshifter.yml`.
- `PH1-AC-9` (from `P-AC-9`) The same change that ships the loader lists `shapeshifter.expectations.yml` beside `shapeshifter.mapping.yml` and `shapeshifter.tasks.yml` in the project documentation and explains the `expectations` list, one-file-per-project rule, and deliberate removal.

**Validation Milestones**

- `VM-1` (criteria `PH1-AC-2` through `PH1-AC-4`, plus `PH1-AC-6`): Confirm the missing-file and in-memory cases, matching field paths for declaration errors, and explicit rejection of the old key. Cover invalid YAML, a non-list or missing `expectations` key, unknown top-level keys, and invalid entity, column, business-key, limit, group-value, and name declarations.
- `VM-2` (criteria `PH1-AC-1` through `PH1-AC-5`, plus `PH1-AC-7`): Compare all three metrics and report formats with the shipped behavior on both full-run paths. Verify no writes on declaration errors, failed checks, or incomplete output; include optional validation disabled and a sidecar changed or deleted after the first read.
- `VM-3` (criteria `PH1-AC-8` and `PH1-AC-9`): Confirm copy, delete protection, picker exclusion, and deliberate removal. Check that the artifact documentation ships with the loader and describes the same behavior.

**Task-Plan Handoff**

- Plan `PH1-AC-1` through `PH1-AC-9` as one delivery. Reuse the shipped declaration and evaluation rules; choose the project documentation locations in the task plan.
- Keep the distinction between validation-only requests and the existing project-table ingestion dry run. The latter already shares ingestion preparation and returns expectation results; preserve that behavior.

**Readiness**

Ready for a task plan. Whether deployed projects use the old key is a release check, not a task-planning blocker.

## Cross-Phase Rules

- Evaluate complete normalized tables before optional foreign-key removal and column translation. Do not evaluate expectations in previews, samples, materialization, partial-entity runs, or validation-only requests.
- Preserve project-folder containment, authorization, and read-only SQL behavior. Core must not depend on backend modules.

## Validation Strategy

Use focused tests for file loading and declaration errors, then compare full-run results on the same input data before and after the declaration move. Include a regression check that excluded request types do not evaluate expectations.

Before release, verify whether any deployed project configuration still declares `options.output_expectations`. Resolve any usage before shipping the switch; do not silently ignore the retired key or add a second declaration source.
