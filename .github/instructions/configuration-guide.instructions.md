---
description: "Use for docs/CONFIGURATION_GUIDE.md, the reference for the settings in shapeshifter.yml. People read it, and the AI Advisor searches it."
applyTo: "docs/CONFIGURATION_GUIDE.md"
---
# Configuration Guide Documentation Instructions

## Purpose

`docs/CONFIGURATION_GUIDE.md` is the reference for `shapeshifter.yml` and for the expectations file beside it. For each setting it says what the setting does, what happens when it is left out, and which mistakes stop a run.

It has two kinds of readers:

- People who write or review project YAML. Many are researchers and data managers, not developers.
- The AI Advisor. It searches the guide and gets at most three sections, without the text around them.

To add, change or check the description of a setting, follow the [`update-configuration-guide` skill](../../.agents/skills/update-configuration-guide/SKILL.md). It has the steps, and a script that checks the rules below.

## Rules for the Advisor search

`backend/app/services/advisor/tools/search_documentation.py` decides how the guide is searched.

- **Put the exact setting name in the heading**, as in ``### Missing Keys (`allow_null_keys`, `null_keys_equal`)``. A word in a heading counts three times as much as a word in the text.
- **Describe each setting in one place.** Link to it from other sections instead of repeating it.
- **Write sections that can be read alone.** Name the setting or entity. Do not write "as above" or "the previous example".
- **Keep a `##` section under 6,000 characters**, its `###` sections included. A longer one is split at its subheadings, so each `###` section must then make sense without the others.
- **Keep a section without subheadings under 8,000 characters.** The Advisor does not get the rest.
- **Quote error messages and codes exactly.** Users paste them into a question.
- **Keep headings stable.** Other guides and the help page link to them. If you must rename one, update the links, or put `<a id="old-name"></a>` above the new heading.

## Parts of a setting section

Use the parts that apply, in this order:

1. One or two sentences on what the setting does.
2. The smallest YAML example that shows it.
3. A table of its options, with the default and the allowed values.
4. What happens when it is left out or wrong, with the message that the user sees.

## Content that belongs elsewhere

| Content | Document |
|---|---|
| Steps in the editor, tabs and buttons | `docs/USER_GUIDE.md` |
| Writing a target model, and its issue codes | `docs/TARGET_MODEL_GUIDE.md` |
| Moving an older project to current settings | `docs/PROJECT_CONFIGURATION_UPGRADE_GUIDE.md` |
| Settings under `options.ingesters` | `docs/other/INGESTER_CONFIGURATION.md` |
| Passwords, server settings, allowed environment variables | `docs/OPERATIONS.md` |
| Classes, registries, API routes, how to add a loader or rule | `docs/DEVELOPMENT.md` |

Mention a class or file name only when the user sees it, for example in an error message.

## Sources to trust

The code decides. Check each claim against the code that implements it:

| Topic | Source |
|---|---|
| Setting names, defaults | `src/model.py`, `backend/app/models/entity.py` |
| Structural errors and warnings | `src/specifications/` |
| Entity types and file or database options | `src/loaders/` |
| Filters, replacements, formula functions | `src/transforms/filter.py`, `src/transforms/replace.py`, `src/transforms/dsl.py` |
| Foreign key constraints | `src/specifications/constraints.py` |
| Data validation codes | `src/validators/data_validators.py` |
| Conformance rules and their severities | `src/target_model/conformance.py` |
| Output expectations | `src/output_expectations.py`, `src/specifications/output_expectations.py` |
| `@value`, `@include`, `@load` and variables | `src/configuration/resolve.py`, `backend/app/mappers/project_mapper.py` |
| Validation from the command line | `scripts/project/validate_project.py` |

Other guides, docstrings, field descriptions, JSON schemas and AI instruction files, `shapeshifter-configuration.instructions.md` included, can be out of date. Use them to find what to check, not as proof.

## Common failure modes

- Copying a claim from another document, or keeping an old one, without checking it
- Writing "all", "every" or "always" without looking for the exception in the code
- Writing that the editor and the command line behave the same; they load and check projects differently
- Removing a default, limit or error message as "detail" when no other place has it
- Explaining how the code works instead of what the user gets
- Adding a section that lists settings already described elsewhere in the guide

## Quality checks

Before finalizing edits, verify:

- The skill's check script reports no problem, and you have looked at each line under `REVIEW`
- Every new or changed example has been run, not only read
- The Advisor search and help page tests pass
