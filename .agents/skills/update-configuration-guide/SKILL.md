---
name: update-configuration-guide
description: Use when docs/CONFIGURATION_GUIDE.md must be changed or checked, such as when a shapeshifter.yml setting, default, error message or validation code was added, renamed or removed in the code, when the guide is suspected to be wrong, stale or incomplete, or when the AI Advisor cannot find a setting or explains it wrongly. Do not use for editing project YAML files or other guides.
---

# Update the Configuration Guide

The guide is a reference that people and the AI Advisor act on, so a wrong sentence costs more than a missing one. **Write only what you have seen the code do.**

Read the [configuration guide instructions](../../../.github/instructions/configuration-guide.instructions.md) first. They say what belongs in the guide, how a section is built, and where each topic is implemented. Read the [writing style](../../../.github/instructions/writing-style.instructions.md) too.

## Steps

1. **Settle the scope:** one setting, a check of the guide against the code, or a rewrite. For a check, report what you find and change only what the user asked for.
2. **Run the check script** before you edit, so that you know which results are old:

   ```bash
   .venv/bin/python .agents/skills/update-configuration-guide/scripts/check_configuration_guide.py
   ```

   It changes no files. It lists settings in the code that the guide does not mention, but it cannot tell whether a description is right.
3. **Read the code** for each claim you will write or keep, using the source table in the instructions. Look for the default, the exception and the error text.
4. **Run each claim** as described below. If you cannot run one, for example because it needs a database, tell the user which claim rests on reading only.
5. **Edit the guide.** When you move text to another guide, change both in the same commit.
6. **Run the check script again.** Fix each `PROBLEM`. Look at each `REVIEW` line and decide: a setting that lost its heading or name must be somewhere on purpose. After a commit, compare with the commit before the change: `--base <commit>`.
7. **Run the tests and link checks**, which can run at the same time:

   ```bash
   .venv/bin/python -m pytest backend/tests/services/advisor/test_search_documentation.py backend/tests/api/v1/test_help_docs.py
   make check-doc-links
   ```

   If a section path in the search test changed on purpose, update the test.
8. **Report** what changed, what you ran, and each difference between code and guide that looks like a mistake in the code. Do not hide such a mistake by describing it as intended.

## Run a claim

Put a small project in a temporary folder outside the repository. Fixed entities need no files or database:

```yaml
metadata: {type: shapeshifter-project, name: example}
entities:
  survey:
    type: fixed
    public_id: survey_id
    keys: [site_code]
    columns: [site_code, x, y]
    values: [[A, 1, 2], [B, 3, null]]
  coordinate:
    type: entity
    source: survey
    public_id: coordinate_id
    keys: [site_code, axis]
    columns: [site_code, x, y]
    unnest: {id_vars: [site_code], value_vars: [x, y], var_name: axis, value_name: value}
```

Run from the repository root, with the folder in `$dir`:

```bash
touch "$dir/empty.env"
.venv/bin/python scripts/project/validate_project.py "$dir/shapeshifter.yml" --workflow all --output-format report > "$dir/report.md" 2> "$dir/validate.log"; echo "exit $?"
.venv/bin/python -m src.shapeshift "$dir/out" --project "$dir/shapeshifter.yml" --env-file "$dir/empty.env" --mode csv > "$dir/run.log" 2>&1; echo "exit $?"
```

Read the report, the log and the CSV files in `$dir/out`. Then change one thing, such as leaving the setting out or giving a wrong value, and run again. That second run shows the default and the error message.

| Claim | How to check it |
|---|---|
| "The default is X" | Leave the setting out |
| "All rules or types do X" | Try each one, or read the class of each one |
| "X gives error Y" | Cause it, and copy the message |
| "The command ends with exit code N" | Print `$?` directly after the command. After a pipe, `$?` belongs to the last command |
| "The editor does X" | Call the backend service or route. The command-line script loads and checks projects differently |
| "The Advisor finds X" | `find_sections("<words>")` in `backend/app/services/advisor/tools/search_documentation.py` |

## Mistakes made before in this guide and the Target Model Guide

| Text | What was wrong |
|---|---|
| "The command ends with exit code 0 even when it finds errors" | Copied from an AI instruction file that was older than a change in the code |
| "The severity of each rule can be changed" | One rule ignores the setting |
| "The editor does not have this limit" | The editor also refuses a project that it cannot load |
| One section for all directives | The Advisor no longer found this guide for `@value`. Each directive now has its own section |
