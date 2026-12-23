# Trim Leading And Trailing Whitespace From Loaded Text

## Status

- **Implemented** (merged in [PR #1060](https://github.com/humlab-sead/sead_shape_shifter/pull/1060)); approved 2026-12-20, scope clarified 2026-12-22.
- Scope: project loading in Core, the reconciliation custom query, and project and entity settings
- Goal: stop stray whitespace in source files from creating near-duplicate values, without editing the delivery
- Validation: GitHub checks "Instruction file links and paths" and "Core does not import backend" passed; Container Release validate and publish were skipped; local tests were not run.

## Summary

Allow projects to remove whitespace from the start and end of loaded text before processing. Trimming is off by default to preserve existing outputs and identities; `trim_strings: true` enables it for a project or an entity.

## Problem

Shape Shifter keeps text exactly as the source holds it. `L.` and ` L.` are two different values to filtering, deduplication, linking and business keys.

In `tests/test_data/projects/arbodat-taxa/arbodat_taxa_auth.xlsx`, four authors each have two text variants for this reason alone: `L.`, `All.`, `Houtt.` and `(L.) Heywood`. An entity that deduplicates on the author name would create two authors for each.

A user can remove the whitespace today with `trim()` in an extra column or the `strip` step in a replacement rule. Both are set per column, so they help only after someone has found the problem.

SIMS business IDs retain the contents of string business keys, so changing ` L.` to `L.` can also change an existing identity. The impact on deployed projects has not been checked.

## Scope

- All loader types, including `fixed` entities and each append item.
- The reconciliation custom query, which calls a loader directly.
- The `trim_strings` setting in Core, the API entity model and the editor's save.
- Preserve exact mapping lookup and use trimmed key values when saving new fixed-row links with trimming enabled.

## Non-Goals

- Assessing or migrating existing project mappings, SIMS identities, or SEAD data as cutover work.
- Collapsing repeated spaces inside text, or changing case.
- Trimming values created later by extra columns, replacements or unnesting.
- Changing how a SQL query behaves. Its joins and conditions run before trimming and still see the stored values.
- Correcting the source files.
- Matching whitespace variants of stored mapping keys or rewriting saved mapping files. Handle existing mapping keys in a separate cutover.
- Migrating existing SIMS identities.

## Proposed Design

### Rule

When trimming is on:

- Remove whitespace from the start and end of every loaded text value. This includes tabs, line breaks and non-breaking spaces.
- A nonempty whitespace-only value becomes null. An already empty string and existing nulls are not changed.
- Leave spaces inside the text, numbers, dates and column names as they are. Column names have their own cleaning.
- Trim once, in one shared function, before replacements, extra columns, filtering, deduplication and linking.
- Log the number of changed values for each entity and column.

Directly loaded append items use the parent entity's effective setting. The reconciliation custom query uses the target entity's effective setting. A reference to an already-processed entity uses the values that entity produced; it does not trim them again.

### Settings

`trim_strings` is `false` when not set, for both existing and new projects.

```yaml
options:
  trim_strings: true # whole project

entities:
  site_code:
    trim_strings: false # override for this entity and its directly loaded append items
```

The entity setting overrides the project setting. It is an entity key, not part of the entity's `options`, because `options` is passed to the loader.

### Mapping lookup

Keep the existing exact encoded-key lookup. When trimming is enabled, new fixed-row links use trimmed key values so normalization can find them. Do not compare whitespace variants or rewrite existing mapping entries. A previously saved padded key may no longer match; review or update such mappings in a separate cutover.

## Alternatives Considered

| Alternative | Why not |
| --- | --- |
| Trim inside each loader | Each new loader has to remember to do it, and loaders can drift apart |
| Keep per-column trimming and add a validation warning | No output changes, but each project has to act on the warning, and the duplicates stay until then |
| Enable trimming by default | Changes existing output, saved-mapping matches and potentially SIMS identities without a project opting in |
| Match whitespace variants in saved mappings | Adds row-level history tracking to absorb a mapping cutover; keep lookup exact and handle existing mapping keys separately |

## Risks And Tradeoffs

Opting in can change a project's output and identifiers.

| Case | Effect | Handling |
| --- | --- | --- |
| Replacement rules or filters that expect the whitespace, such as `from: " All."` | The rule stops matching | Edit the rule, or turn trimming off for the entity |
| An existing SIMS business key contains surrounding whitespace | Its serialized business ID changes and may resolve to a different identity | Existing identity migration is outside this proposal; projects can keep trimming off to preserve current business IDs |
| A business key holds only whitespace | It becomes null; business-key validation already treats the original value as missing | Fix the source or the project's key handling |
| An existing saved mapping has a padded key | The trimmed loaded key may not match it; a new fixed-row link is saved under the trimmed key | Existing entries are not rewritten; handle them in a separate cutover, with no variant fallback |
| Values already in SEAD have leading or trailing whitespace | An exact comparison with the trimmed value may fail, which can add a second row | Assessing or changing existing SEAD data is separate cutover work |
| Fixed-width codes, position-based splitting or meaningful indentation | The content changes | Turn trimming off for the entity |

## Testing And Validation

- Test the shared rule, settings, loader types, append items and reconciliation queries.
- Test that a categorical CSV column trims and deduplicates values whose categories converge.
- Test that exact mapping lookup remains unchanged and a fixed-row link saved with trimming enabled resolves after normalization.
- Compare existing project output and provider-bound identity resolution with the setting omitted; explain differences from the current behavior.
- Compare output with trimming enabled and explain expected changes.

## Acceptance Criteria

- `P-AC-1` With trimming enabled and deduplication explicitly configured on an author column, `" L."` and `"L. "` both load as `"L."` and one row survives.
- `P-AC-2` With trimming enabled, whitespace-only text loads as null; existing empty strings, nulls, numbers, dates and inner spaces are unchanged. A categorical CSV column can trim distinct categories to one value before deduplication.
- `P-AC-3` With the setting omitted or `false`, loaded text is unchanged. An entity override wins over the project setting. A directly loaded append item follows its parent, including a project opt-out and an entity override; a reference to a processed entity keeps that entity's values.
- `P-AC-4` Mapping lookup keeps its existing exact-key behavior. A new fixed-row link saved with trimming enabled uses the trimmed key that normalization will look up. Existing mapping entries are not rewritten, and trimming adds no whitespace-variant fallback.
- `P-AC-5` A custom reconciliation query uses the same effective project and target-entity settings as direct loading. If two distinct raw query keys become equal after trimming, reconciliation reports duplicate keys.
- `P-AC-6` Saving through the API preserves `trim_strings`. Opening an entity with `trim_strings: false` in the structured editor, switching to YAML and back, changing an unrelated field, saving and reloading preserves the setting.
- `P-AC-7` When trimming is enabled, the log reports the number of changed values for each entity and column.
- `P-AC-8` `docs/CONFIGURATION_GUIDE.md` describes the setting, inheritance and default, including the identity risk.
- `P-AC-9` With the setting omitted, a provider-bound project retains its existing string business ID and resolves the same SIMS identity; existing saved mappings continue to match as before.

## Final Recommendation

Offer shared trimming after loading, off by default, with project and entity opt-ins. Document that opting in can change mapping matches and identity inputs. Reviewing or migrating existing mappings, identities, or SEAD data is separate cutover work and is not required by this proposal.
