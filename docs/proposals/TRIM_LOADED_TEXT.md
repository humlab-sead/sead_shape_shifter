# Trim Leading And Trailing Whitespace From Loaded Text

## Status

- Proposed change request — draft for review
- Scope: project loading in Core, the reconciliation custom query, and project and entity settings
- Goal: stop stray whitespace in source files from creating near-duplicate values, without editing the delivery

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
- Matching of stored mapping keys.
- The `trim_strings` setting in Core, the API entity model and the editor's save.

## Non-Goals

- Collapsing repeated spaces inside text, or changing case.
- Trimming values created later by extra columns, replacements or unnesting.
- Changing how a SQL query behaves. Its joins and conditions run before trimming and still see the stored values.
- Correcting the source files.
- Migrating existing SIMS identities or rewriting saved mapping files.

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

### Stored mapping keys

Keep exact matching when trimming is off or did not change the loaded key. When trimming changed a loaded key part that was not subsequently changed by a transform, also match stored keys whose corresponding parts become equal under the same trimming rule. Other key parts, including values created by later transforms, still match exactly.

Consider both exact and eligible whitespace-variant matches. If they point to different target IDs, stop with an explicit error rather than choosing one. Multiple eligible matches to the same target ID are allowed. Preserve the distinction between null and empty text in compound keys, including when a whitespace-only part becomes null.

## Alternatives Considered

| Alternative | Why not |
| --- | --- |
| Trim inside each loader | Each new loader has to remember to do it, and loaders can drift apart |
| Keep per-column trimming and add a validation warning | No output changes, but each project has to act on the warning, and the duplicates stay until then |
| Enable trimming by default | Changes existing output, saved-mapping matches and potentially SIMS identities without a project opting in |

## Risks And Tradeoffs

Opting in can change a project's output and identifiers.

| Case | Effect | Handling |
| --- | --- | --- |
| Replacement rules or filters that expect the whitespace, such as `from: " All."` | The rule stops matching | Edit the rule, or turn trimming off for the entity |
| An existing SIMS business key contains surrounding whitespace | Its serialized business ID changes and may resolve to a different identity | Leave trimming off until the affected identities have been reviewed and a separate migration is agreed |
| A business key holds only whitespace | It becomes null; business-key validation already treats the original value as missing | Fix the source or the project's key handling |
| Saved mapping keys become equal after trimming but have different target IDs | A target cannot be chosen safely | Stop with an error and resolve the mappings before continuing |
| Values already in SEAD with leading or trailing whitespace (not checked) | An exact comparison with the trimmed value fails, which can add a second row | Check SEAD text columns used for matching before release |
| Fixed-width codes, position-based splitting or meaningful indentation | The content changes | Turn trimming off for the entity |

## Testing And Validation

- Test the shared rule, settings, loader types, append items and reconciliation queries.
- Test saved mapping matches, conflicting target IDs, compound keys and values created by later transforms.
- Compare existing project output and provider-bound identity resolution with the setting omitted; explain differences from the current behavior.
- Compare output with trimming enabled and explain expected changes.

## Acceptance Criteria

- `P-AC-1` With trimming enabled and deduplication explicitly configured on an author column, `" L."` and `"L. "` both load as `"L."` and one row survives.
- `P-AC-2` With trimming enabled, whitespace-only text loads as null; existing empty strings, nulls, numbers, dates and inner spaces are unchanged.
- `P-AC-3` With the setting omitted or `false`, loaded text is unchanged. An entity override wins over the project setting. A directly loaded append item follows its parent, including a project opt-out and an entity override; a reference to a processed entity keeps that entity's values.
- `P-AC-4` A stored whitespace-variant key matches when loading actually trimmed the corresponding key part. Different target IDs among eligible exact and variant matches produce an explicit error; matching IDs are accepted. Opt-outs, unchanged key parts and transform-created values retain exact matching. A compound-key test distinguishes null from empty text.
- `P-AC-5` A custom reconciliation query uses the same effective project and target-entity settings as direct loading. If two distinct raw query keys become equal after trimming, reconciliation reports duplicate keys.
- `P-AC-6` Saving through the API preserves `trim_strings`. Opening an entity with `trim_strings: false` in the structured editor, changing an unrelated field, saving and reloading preserves the setting.
- `P-AC-7` When trimming is enabled, the log reports the number of changed values for each entity and column.
- `P-AC-8` `docs/CONFIGURATION_GUIDE.md` describes the setting, inheritance and default, including the identity risk.
- `P-AC-9` With the setting omitted, a provider-bound project retains its existing string business ID and resolves the same SIMS identity; existing saved mappings continue to match as before.

## Final Recommendation

Offer shared trimming after loading, off by default, with project and entity opt-ins. Before enabling it for an existing project, review its saved mappings, SIMS identities and SEAD text used for matching.
