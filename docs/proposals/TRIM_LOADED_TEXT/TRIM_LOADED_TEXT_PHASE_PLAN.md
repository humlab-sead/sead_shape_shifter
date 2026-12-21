# Trim Loaded Text — Phase Plan

## Summary

Deliver the [approved proposal](TRIM_LOADED_TEXT.md) in one phase. Trimming remains off unless a project or entity enables it.

## Problem

Leading and trailing whitespace can create duplicate values and affect links and identities. Enabling trimming also changes values that existing rules and mappings may expect.

## Scope

The phase covers loaded text, project and entity settings, directly loaded append items, reconciliation custom queries, stored mapping matches, API and editor save behavior, logging, and configuration documentation.

It does not change SQL query semantics, trim values created later by transforms, edit source files, migrate SIMS identities, or rewrite saved mapping files.

## Current Position

- The proposal is approved and not implemented. The current application code does not define `trim_strings`.
- Core resolves either a loader or a previously processed entity before applying the subset operations. The reconciliation custom-query resolver calls a loader separately.
- The project mapper serializes entity model fields; preserving an explicit entity override also depends on the structured editor's save behavior.

## Phase Plan

### Phase 1: Trim Loaded Text With Explicit Opt-In

**Goal**

Apply the approved trimming rule before processing, while preserving existing behavior when the setting is omitted or disabled.

**Focus**

- Apply one shared rule to directly loaded text, including fixed entities, append items, and custom reconciliation queries.
- Resolve project and entity settings consistently, preserving an explicit entity `false` through API and editor saves.
- Match eligible stored whitespace variants without changing unrelated key parts or silently accepting conflicting target IDs.
- Validate default-off output, saved mappings, provider-bound identity resolution, and the documented identity risk.

**Depends On**

- The approved proposal and its default-off and mapping-compatibility decisions.
- A provider-bound project and identity-resolution test setup for the regression comparison.

**Outputs**

- Opt-in trimming and per-entity, per-column change counts.
- Compatible mapping and reconciliation behavior, preserved configuration saves, and updated configuration guidance.
- Validation results for enabled and default-off behavior.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-1`) With trimming enabled and deduplication configured on the author column, `" L."` and `"L. "` load as `"L."` and one row survives.
- `PH1-AC-2` (from `P-AC-2`) Nonempty whitespace-only text becomes null; existing empty strings, nulls, numbers, dates, and inner spaces are unchanged.
- `PH1-AC-3` (from `P-AC-3`) Omitted or false settings leave loaded text unchanged. Entity settings override project settings; directly loaded append items use the parent's effective setting, while references to processed entities retain their existing values.
- `PH1-AC-4` (from `P-AC-4`) Stored whitespace variants match when loading changed the corresponding key parts and later transforms did not change them. Exact and eligible variant matches with different target IDs fail explicitly; matches with the same ID are accepted. Opt-outs, unchanged parts, and transform-created values retain exact matching, and compound keys distinguish null from empty text.
- `PH1-AC-5` (from `P-AC-5`) A custom reconciliation query uses the target entity's effective setting and reports duplicate keys when distinct raw keys become equal after trimming.
- `PH1-AC-6` (from `P-AC-6`) API saves preserve `trim_strings`; opening an entity with `trim_strings: false`, changing an unrelated field in the structured editor, saving, and reloading preserves the false override.
- `PH1-AC-7` (from `P-AC-7`) Enabled trimming logs the number of changed values for each entity and column.
- `PH1-AC-8` (from `P-AC-8`) The configuration guide describes the setting, inheritance, default, and identity risk.
- `PH1-AC-9` (from `P-AC-9`) With the setting omitted, a provider-bound project retains its string business ID, resolves the same SIMS identity, and matches existing saved mappings as before.

**Validation Milestones**

- `VM-1` Focused loading and processing checks pass for the trimming rule, deduplication, setting inheritance, append items, processed-entity references, and per-column counts (`PH1-AC-1`, `PH1-AC-2`, `PH1-AC-3`, `PH1-AC-7`).
- `VM-2` Mapping checks pass for eligible and ineligible variants, conflicting and identical target IDs, transformed values, and compound null versus empty keys (`PH1-AC-4`).
- `VM-3` Custom-query checks pass for effective settings and duplicate-key reporting (`PH1-AC-5`).
- `VM-4` API and structured-editor save and reload checks pass, and the configuration guide contains the required guidance (`PH1-AC-6`, `PH1-AC-8`).
- `VM-5` A default-off comparison confirms unchanged output and saved-mapping matches, the same provider-bound string business ID, and the same resolved SIMS identity (`PH1-AC-3`, `PH1-AC-4`, `PH1-AC-9`).

**Task-Plan Handoff**

- Carry all `P-AC-1` through `P-AC-9` mappings and validation milestones into the task plan. Verify the provider-bound comparison setup; if it is unavailable, mark the task plan blocked until the regression can be run.
- Trim after loading and before replacements, extra columns, filtering, deduplication, and linking. Do not retrim a reference to a processed entity or values created by later transforms.
- Treat whitespace-only nonempty text as null without conflating it with an existing empty string. Preserve column names and non-text values.
- Consider exact and eligible variant mappings together, and stop on conflicting target IDs; do not migrate identities or rewrite mapping files.
- The SQL query runs before trimming. Keep loader `options` separate from the entity-level `trim_strings` key.
- Before release, check SEAD text columns used for matching for surrounding whitespace. This check is separate from task-plan readiness and does not authorize identity migration.

**Readiness**

Ready for a task plan.

## Validation Strategy

Use focused rule and integration checks for enabled behavior, then compare default-off output, mappings, and provider-bound identity resolution against current behavior. Validate the API and structured editor together so an explicit false override survives a save and reload. Record any unavailable external identity or SEAD checks rather than treating them as passed.
