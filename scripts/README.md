# Scripts

This directory contains CLI scripts for Shape Shifter workflows.

**New here?** [Layout](#layout) explains the folders, [Script Index](#script-index)
lists every script with one line of purpose, and the sections after the index
give options and worked examples.

## Layout

Scripts are grouped by who runs them and when:

| Folder | Purpose | Examples |
| --- | --- | --- |
| `_shared/` | Import bootstrap and environment-file helpers used by the scripts below | `paths.py`, `env.py` |
| `ci/` | Checks run by `make` and CI | `check_doc_links.sh`, `check_instruction_references.py`, `check_layer_imports.py`, `verify_promotion_provenance.sh` |
| `workflow/` | Pull request, promotion, and release automation | `create_change_pr.py`, `update_pr_descriptions.py`, `generate_whats_new.py` |
| `project/` | Shape Shifter project configuration and data tooling | `validate_project.py`, `sort_project_yaml.py`, `auto_reconcile.py` |
| `target_model/` | Target-model generation, export, and audits | `print_target_model_entity.py`, `export_target_tables.py` |
| `dev/` | Diagnostics and local test infrastructure run on demand | `profile_normalization.py`, `spinup_disposable_postgres.py` |
| `postgres/` | Role setup and grant verification assets | `create-readonly-role.sh` |
| `tests/` | Tests for the scripts, mirroring the folders above | `tests/workflow/test_create_change_pr.py` |

Run scripts from the repository root, for example
`uv run python scripts/project/validate_project.py <project>`. Each folder is a
package, so `scripts.project.sort_project_yaml` is importable and backs the
`sort-project` console script.

## Shared Setup

`scripts/_shared/` holds the two things that more than one script needs. Import
from the concrete module, so a script that only needs the repository root does
not pull in the environment-file dependencies:

```python
from scripts._shared.paths import REPO_ROOT
from scripts._shared.env import apply_env_files
```

- `REPO_ROOT` is the repository root, derived from the package location, so a
  script keeps working when it moves between the folders above.
- `apply_env_files()` merges environment files with a per-file override flag.
- `load_local_env()` copies only the named keys from a file into `os.environ`.

### Running a script

Run scripts inside the project environment, from the repository root:

```bash
uv run python scripts/project/validate_project.py <project>   # or: make <target>
```

That environment installs the repository in editable mode, so `src`, `backend`,
`ingesters`, and `scripts` are all importable from any directory; a script needs
no `sys.path` changes of its own.

If you invoke a script with an interpreter that has no such install, the module
imports fail before the script runs. Set the path explicitly instead:

```bash
PYTHONPATH=. python scripts/target_model/generate_target_model_docs.py <model.yml>
```

`scripts/` is formatted and ruff-checked by `make tidy` and `make ruff`. It is
not yet part of `make pylint`. Most of the remaining messages are
`import-outside-toplevel` in the diagnostic scripts, which defer imports until
they have set up the environment they need. That is intentional, so pylint stays
off the folder until its configuration can express the intent instead of
suppressing it file by file.

## Script Index

Every script, in folder order. Sections further down give the options and
worked examples.

### `ci/`

| Script | Purpose |
| --- | --- |
| `check_doc_links.sh` | Report relative Markdown links that no longer resolve inside `README.md`, `docs/*.md`, and `deployment/container/*.md`. |
| `check_instruction_references.py` | Report links and backticked paths in the AI instruction files that point at missing files. |
| `check_layer_imports.py` | Report `backend` imports in `src/`. |
| `verify_promotion_provenance.sh` | Fail a promotion when a commit on a protected path reached the source branch without its own pull request. |

### `workflow/`

| Script | Purpose |
| --- | --- |
| `create_change_pr.py` | Open a pull request into `dev` from pending work or the current feature branch, then merge it. |
| `update_pr_descriptions.py` | Draft and publish pull request title and body files from `docs/whats-new/PRs/`. |
| `draft_all_pr_descriptions.py` | Draft descriptions for many pull requests in batches by driving `update_pr_descriptions.py`. |
| `generate_whats_new.py` | Build a versioned What's New note and the rolling `PENDING.md` snapshot from merged pull requests. |
| `generate_user_release_notes.py` | Build a release-note draft from `CHANGELOG.md` entries. |
| `prepare_copilot_release_notes.py` | Produce a heuristic release-note draft plus a ready-to-paste Copilot CLI prompt. |
| `promote.sh` | Promote `dev` into `staging`, or `staging` into `main`, through a pull request. |
| `merge_main_back.sh` | Merge `main` back into `staging` and `dev` through pull requests after a release. |

### `project/`

| Script | Purpose |
| --- | --- |
| `validate_project.py` | Run structural, data, and target-model conformance validation for one project file. |
| `evaluate_advisor.py` | Score reviewed Advisor responses against the frozen synthetic scenarios. |
| `bootstrap_project_from_excel.py` | Create a new project from a curated workbook with one sheet per table. |
| `sort_project_yaml.py` | Re-order entity keys the way a full project save does, to remove key-order noise from diffs. |
| `generate_schemas.py` | Generate the frontend Monaco JSON schemas from the backend Pydantic models. |
| `auto_reconcile.py` | Run the entity reconciliation workflow from the command line. |
| `record_sims_site_no_match.py` | Record a reviewer-approved site no-match in a project after checking the source row and saved mapping. |

### `target_model/`

| Script | Purpose |
| --- | --- |
| `print_target_model_entity.py` | Print one entity specification from a target model YAML file. |
| `generate_target_model_schema_reference.py` | Generate or check `docs/TARGET_MODEL_SCHEMA_REFERENCE.md` from the Pydantic schema. |
| `generate_sead_schema_reference.py` | Generate or check `docs/sead/SCHEMA.md` from `docs/sead/columns.csv` (`make sead-schema-docs`, `make sead-schema-check`). Standard library only, no database connection. |
| `generate_target_model_docs.py` | Render target-model documentation as HTML, Markdown, Excel, or a SIMS reference. |
| `generate_project_template.py` | Build a starter `shapeshifter.yml` scaffold from a target model. |
| `export_target_tables.py` | Export target-model entities from a PostgreSQL schema to one Excel workbook. |
| `export_types_tables.py` | Export every `*_types` table from a PostgreSQL schema to one Excel workbook. |
| `review_staging_id_generators.py` | Report whether deployed ID generators can allocate IDs at deploy time. Read-only audit. |
| `compare_target_models.py` | Compare conformance validation results between two target models. |

### `dev/`

| Script | Purpose |
| --- | --- |
| `spike_advisor_harness.py` | Compare Advisor candidates using the approved synthetic fixtures and provider. |
| `profile_normalization.py` | Profile normalization: per-entity wall time plus `cProfile` summaries. |
| `profile_validation.py` | Profile full data validation for the Arbodat test project. |
| `profile_workflow.py` | Profile the access-database CSV workflow end to end. |
| `profile_projects_listing.py` | Profile the backend path behind `GET /projects`. |
| `spinup_disposable_postgres.py` | Start, inspect, and remove a loopback disposable PostgreSQL container for integration tests. |
| `install-uncanccess.sh` | Download the UCanAccess JDBC package into `lib/ucanaccess/`. |
| `archie` | Archive a directory to `archive/<name>_<timestamp>.tar.gz`. |
| `status.sh` | Show the status of graphify, repository hooks, branch promotion and the SEAD schema reference, with the command for each action (`make status`). Read-only and offline. |
| `graphify-to-wiki.py` | Convert `graphify-out/graph.json` into graphify wiki pages. |

### `postgres/`

| Script | Purpose |
| --- | --- |
| `create-readonly-role.sh` | Create a least-privilege read-only role for a schema. |
| `test-readonly-role.sh` | Verify that a read-only role can read one table and cannot write, change schema, grant, or copy. |
| `configure_readonly_role.sql` | SQL template used by `create-readonly-role.sh`. |

## Advisor Evaluation

Run the offline self-check from the repository root:

```bash
uv run python scripts/project/evaluate_advisor.py --self-check \
  --suite docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/mvp_scenarios.yml \
  --pack docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/mvp_knowledge_pack.yml
```

The self-check uses approved alternatives as synthetic input; it does not
measure model quality. Its negative-claim checks cover the frozen fixture
wording, not every possible paraphrase. For reviewed responses, use `--responses <file.json>
--output <new-file.json>` instead of `--self-check`. The JSON input contains
`suite_sha256`, `pack_sha256`, and a `responses` array. Each response has a
`scenario_id`, `run_id` from 1 to 3, `response_kind`, and `claims`. An answer's
claims have `id`, `text`, `kind`, `support`, `scope`, `citations`, and
`limitations`; a clarification instead has an empty `claims` array and one
`clarification` question. Text that is not an approved alternative also needs a
`review` (or `clarification_review`) with a non-blank `reviewer`, `accepted`,
and non-blank `notes`. Invalid kind/support combinations are rejected. Only
screened, synthetic content belongs in these records; pattern screening alone
cannot guarantee that text contains no secrets.

Claim IDs in reviewed input identify the fixture's required claims. If a model
uses different IDs, retain its original output and record the reviewer's
explicit mapping to fixture IDs before scoring. Do not change the claim's text,
scope, citations, or limitations to make it pass.

All three runs for every scenario are required for a full-suite result. Use
`--scenario <id>` to score a subset; the result identifies that limited scope.
The output file must not already exist or be inside a project directory. Within
the repository, output is restricted to `tmp/` and the Advisor foundation folder.
For reviewed responses, the output records the SHA-256 digest of the exact input
file. Retain the screened input file if the score must be audited or repeated.

The `advisor-spike` extra provides the Pydantic AI and OpenAI SDKs. The
comparison accepts only the two approved synthetic scenarios. Set
`ADVISOR_SPIKE_BASE_URL` and `ADVISOR_SPIKE_APPROVED_BASE_URL` to the same
operator-approved university endpoint through private environment settings.
Do not pass a credential or endpoint on the command line. Pydantic AI also
requires `PYDANTIC_AI_NO_VERSION_CHECK=1`.

Run the comparison with `--candidate`, `--scenario`, `--repeats 3`, `--suite`,
`--pack`, and `--output`. The output must be a new file in an owner-only
scratch directory, outside project directories. The CLI writes screened
synthetic attempts and unreviewed scores; those scores are not a substitute for
review.

The guard checks the exact serialized request, destination, loaded model,
server-reported slot limits, and token count before each generation request.
It uses the provider's rendered template and two token-count endpoints for the
specific text-only requests, and checks the reported input count afterward.
The pack identity and tokenizer are maintainer attestations; the server does
not expose an immutable pack digest. Requests use no proxy, redirect, retry, or
external fallback. The adapters refuse HTTP request or debug logging and
disable Pydantic AI instrumentation. The
[decision report](../docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/PHASE_2_HARNESS_DECISION.md)
records the tested provider and the remaining evaluation limits.

## Documentation Link Checking

`scripts/ci/check_doc_links.sh` reports relative Markdown links that do not
resolve. It scans `README.md`, the documents directly in `docs/`, and the
documents directly in `deployment/container/` — deeper folders such as
`docs/proposals/` are out of scope. Links and image targets inside fenced code
blocks are skipped, because link syntax shown as an example is documentation,
not a link.

```bash
# Same check as `make check-doc-links`
scripts/ci/check_doc_links.sh
```

Broken links print to standard error as `Broken link: <document> -> <link>` and
the script exits 1. `make lint` runs it, so a broken link fails the standard
quality gate.

## Instruction File Reference Checking

`scripts/ci/check_instruction_references.py` checks links and backticked paths in
the AI instruction files: every `AGENTS.md`, `RTK.md`, `.clinerules/`,
`.agents/skills/` and the instruction, agent and prompt files under `.github/`.
The script docstring lists what counts as a path and what is skipped. It runs in
`make lint`, in pre-commit and in CI.

```bash
make check-instruction-refs
```

When it reports a path, correct the path in the instruction file. Write the path
from the repository root when a shorter form is reported. If the text is an
invented example, add it to `EXAMPLES` in the script, under the file that uses
it. The script also reports `EXAMPLES` entries that no longer match any text.
For rules generated into `.claude/rules/`, edit the source in
`.github/instructions/` and run `make claude-rules`.

## Read-Only PostgreSQL Role

`scripts/postgres/` holds the least-privilege role setup and its verification
check. Both shell scripts take their options on the command line; connection
details come from `psql` itself through `~/.pgpass`, `PGPASSFILE`,
`PGPASSWORD`, or an interactive prompt, so no credential is written into a file
in the repository.

```bash
# Create the role, owned objects excluded and no schema CREATE
scripts/postgres/create-readonly-role.sh \
  --role ss_ro_test --database ss_ro_test --schema public

# Verify the role reads one table and cannot write, change schema, grant, or copy
scripts/postgres/test-readonly-role.sh \
  --role ss_ro_test --database ss_ro_test --schema public \
  --table tbl_site --column site_id
```

`create-readonly-role.sh` runs the statements in
`configure_readonly_role.sql`. `test-readonly-role.sh` connects as an
administrator, switches to the role with `SET ROLE`, and then checks the role's
effective privileges. It exits 2 on a usage error.

## Local Environment Helpers

Three helpers support local setup and housekeeping rather than a Shape Shifter
workflow.

```bash
# Install the UCanAccess JDBC package into lib/ucanaccess/ (requires a Java JRE)
scripts/dev/install-uncanccess.sh

# Archive a directory, optionally removing the original afterwards
scripts/dev/archie <folder>
scripts/dev/archie -d <folder>

# Rebuild the graphify wiki pages from the current graph
uv run python scripts/dev/graphify-to-wiki.py
```

`install-uncanccess.sh` downloads the current UCanAccess release from
SourceForge and unpacks it into `lib/ucanaccess/`, replacing any earlier copy.
The Access-database loaders read their JAR files from that directory.

`archie` writes `archive/<folder>_<YYYYmmddHHMMSS>.tar.gz` and leaves the
original directory in place unless `-d` is given. It takes no other options.

`graphify-to-wiki.py` reads `graphify-out/graph.json` and writes the wiki pages
graphify uses for navigation. Run it from the repository root, after
`graphify update`.

## Disposable PostgreSQL Container

`spinup_disposable_postgres.py` starts a throwaway PostgreSQL container with podman
for the loopback integration tests that read `SEAD_DISPOSABLE_POSTGRES_*`. The
container binds to loopback only, holds no real data, and the tests create and drop
their own schemas in it.

```bash
# Start (or reuse) the container and print the export lines
uv run python scripts/dev/spinup_disposable_postgres.py up

# Print only the export lines, for eval
eval "$(uv run python scripts/dev/spinup_disposable_postgres.py env)"

# Check container readiness, then remove the container and its data
uv run python scripts/dev/spinup_disposable_postgres.py status
uv run python scripts/dev/spinup_disposable_postgres.py down
```

The same actions are available as Make targets: `make pg-disposable-up`,
`pg-disposable-env`, `pg-disposable-status`, and `pg-disposable-down`.

## Profiling Project Normalization

`profile_normalization.py` profiles normalization for `data/projects/copy_strucke_MS`
by default. It reports elapsed time and output size for each entity, then shows the
most expensive functions by cumulative and self time. The script reads source data
and does not write normalized output files.

Because normalization is asynchronous, use the per-entity wall times for end-to-end
comparisons. `cProfile` cumulative times can include time spent awaiting async work.

```bash
# Profile the default project
uv run python scripts/dev/profile_normalization.py

# Save a profile for interactive inspection
uv run python scripts/dev/profile_normalization.py --out tmp/copy_strucke_MS.prof
uv run snakeviz tmp/copy_strucke_MS.prof

# Profile another project configuration
uv run python scripts/dev/profile_normalization.py --project data/projects/example/shapeshifter.yml
```

The script loads `data/test.env` and `data/.env` using the same precedence as
`profile_validation.py`.

## Profiling Validation

`profile_validation.py` follows the data-validation test: it normalizes the
Arbodat test project, then runs the data validators against the normalized table
store. It reports elapsed time and the most expensive functions.

```bash
# Text report to stdout
uv run python scripts/dev/profile_validation.py

# Flamegraph via flameprof (pip install flameprof)
uv run python scripts/dev/profile_validation.py --svg

# Save a profile for snakeviz or py-spy
uv run python scripts/dev/profile_validation.py --out validation.prof
```

The project is fixed to `tests/test_data/projects/arbodat/shapeshifter.yml`, so
there is no `--project` option. Both this script and `profile_normalization.py`
merge `data/test.env` first without replacing exported values, then
`data/.env` as an override.

## Profiling the Access-Database Workflow

`profile_workflow.py` mirrors the Arbodat access-database workflow test: it
loads the project, runs the workflow into `tmp/arbodat-profile-run`, and prints
`cProfile` statistics.

```bash
# Text report to stdout
uv run python scripts/dev/profile_workflow.py

# Flamegraph via flameprof
uv run python scripts/dev/profile_workflow.py --svg

# Save a profile for snakeviz or py-spy
uv run python scripts/dev/profile_workflow.py --out my.prof
```

The script reads its arguments from `sys.argv` directly rather than through
`argparse`, so `--help` does not print usage; an unknown argument is ignored and
the profile runs. The project file and output directory are fixed at the top of
the script. A Java runtime is required, because the Access loader starts a JVM.

## Profiling the Project Listing

`profile_projects_listing.py` measures the backend work behind `GET /projects`,
which is slow on its first visit. It runs the real
`ProjectService.list_authorized_projects()` against a project directory and
reports wall time for directory scanning, `list_projects()`, and the
authorization loop, plus a per-file breakdown of the heaviest projects.

```bash
# Text report, three runs (first is cold, the rest warm)
uv run python scripts/dev/profile_projects_listing.py

# Compare against a single real service call
uv run python scripts/dev/profile_projects_listing.py --verify

# Profile with cProfile and keep the statistics
uv run python scripts/dev/profile_projects_listing.py --cprofile --out listing.prof

# Machine-readable summary
uv run python scripts/dev/profile_projects_listing.py --json > listing-508.json
```

`--runs` sets the run count (default 3) and `--top` sets how many files the
per-file table shows (default 20). `--verbose` keeps application log output,
which the script silences by default. This covers the backend only: if the
endpoint is fast here but the page is still slow, the remaining time is frontend
bundle loading or row rendering.

## Normalizing Entity Key Order

`sort_project_yaml.py` re-orders each entity's keys in a project file the way a full
project save does (`type`, `source`, `system_id`, `public_id`, `keys`, `columns`,
`values`, …). Use it before comparing two versions of a project file so that key-order
noise does not hide real changes. It is registered as the `sort-project` console script:

```bash
# Print the sorted project to stdout
sort-project data/projects/example/shapeshifter.yml > sorted.yml

# Rewrite the file in place
sort-project --inplace data/projects/example/shapeshifter.yml
```

Without an activated virtualenv, run it through `uv` or the module path:

```bash
uv run sort-project --inplace data/projects/example/shapeshifter.yml
uv run python scripts/project/sort_project_yaml.py data/projects/example/shapeshifter.yml
```

The script reformats only; it runs no project validation. The `sort-project` command
exists only after installing the project in editable mode (`make install`), so rerun
that after changing `[project.scripts]` in `pyproject.toml`.

## Creating a Project From a Curated Workbook

`bootstrap_project_from_excel.py` creates a new project of `fixed` entities from a
workbook with one sheet per table. It bootstraps a project that loads and normalizes.
It does not certify the data or make it ready for ingestion. The rules are decided in the
[proposal](../docs/proposals/done/BOOTSTRAP_PROJECT_FROM_EXCEL/BOOTSTRAP_PROJECT_FROM_EXCEL.md).

```bash
uv run python scripts/project/bootstrap_project_from_excel.py WORKBOOK OUTPUT_DIRECTORY \
    --name NAME --data-provider-code CODE --provider-schema SCHEMA [--options FILE] \
    > errors.txt 2> warnings.txt
```

| Argument | Meaning |
| --- | --- |
| `WORKBOOK` | The `.xlsx` file. It is not changed. |
| `OUTPUT_DIRECTORY` | The new project directory. It must not exist, or be an empty directory that is not a symbolic link. Its parent must exist. |
| `--name` | Project name. |
| `--data-provider-code`, `--provider-schema` | Written to `metadata`. The command does not check that they are a registered pair; project validation does. |
| `--options` | Optional YAML file that maps sheet names and lists columns to ignore. |

The three option values must not be blank or contain a directive such as `${...}` or `@value:`.

The command writes `shapeshifter.yml` and one `materialized/<entity>.parquet` file per entity.

### Options file

```yaml
sheets:                       # sheet name: target model table or entity name
  tbl_s_g_descriptions: tbl_sample_group_descriptions
  tbl_genera: tbl_taxa_tree_genera
ignore:
  columns:                    # exact, case-sensitive headers after trimming
    tbl_notes: [review_note]  # only this sheet
    wildcard: [review_note]   # every sheet; may be absent from any or all sheets
```

An entry under `sheets` for a sheet that is not in the workbook blocks the run. Under
`ignore.columns`, a named sheet and each column listed for it must exist; `wildcard` applies
its exact column names to every sheet, and those columns may be absent from any or all sheets.
Column names are case-sensitive and are matched after header whitespace is trimmed. Names
are not patterns. A workbook sheet named `wildcard` cannot be combined with a non-empty
global `wildcard` list.

The command blocks attempts to ignore `system_id`, a public ID, a column checked as a foreign
key or public-ID reference, or a target-model required column. Other explicitly ignored columns
are omitted from the project and column-level checks, just like columns with invalid names.
Sheet-level checks still apply. The options file cannot exclude sheets or change which findings
block.

### Target model

The command checks the workbook against `resources/target_models/sead_standard_model.yml`
in the repository. The created project refers to
`@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml`, so set
`SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR` to a directory whose copy matches the repository
model. An older copy changes validation results and can lack entities that the project names.
A `GLOBAL_TARGET_MODEL_DIR` variable without the prefix takes precedence when it is set.

### What is loaded

- A sheet is loaded if its name, or its mapped name, is a target model entity name or table
  name. Other sheets are skipped.
- Surrounding whitespace is removed from headers. A column is loaded if its name starts with
  a letter or `_` and continues with letters, `_` or the digits 0-9. Other named columns are
  ignored. For example, the header `dataset name` drops the column. A valid column can also be
  ignored by listing it under `ignore.columns`.
- A skipped sheet or ignored column is not checked or loaded. Only a warning reports it.
- A missing public ID column is added. When every row of a sheet has a public ID, missing
  required columns are added too. Added columns are empty.
- A missing `submission` or `data_provider` entity is created without rows.
- Columns that the target model types as text, and columns with mixed types, are stored as
  text with every value in full. A date cell in such a column keeps its time, for example
  `2024-11-05 00:00:00`, which can look different from Excel. Other columns that hold only
  dates lose the time of day.
- A column of numbers is also stored as text when no number type can hold every value
  exactly: an integer outside the signed 64-bit range, or a column with decimals that has a
  whole number beyond ±2^53. The text form of a large decimal number can use scientific
  notation, for example `1e+20`. No warning reports this.
- `system_id` values are kept as they are, including gaps. Nothing is renumbered.

### Output and exit status

| Result | Exit status | Standard output |
| --- | ---: | --- |
| Project created, with or without warnings | 0 | Nothing |
| Blocked by the workbook or the options file | 1 | One `CODE: message` line per blocking error |
| Output path cannot be used, or writing fails | 1 | Nothing |
| Missing or invalid argument | 2 | Nothing |

Redirect standard output to save the error report. Warnings and all other messages go to
standard error. The command writes no log file, so redirect standard error to keep the
warnings. A run that does not create a project writes no project files.

### Blocking errors and warnings

A finding blocks the run only when no loadable project can be created, or data would be lost
or IDs invented without notice.

| Blocks the run |
| --- |
| The workbook cannot be read, or the options file is invalid, names a missing sheet or per-sheet column, or conflicts with a sheet named `wildcard`. |
| Two non-ignored columns of a sheet have the same name, or two sheets have the same entity or public ID name. |
| An ignored column is an identity, foreign key, public-ID reference or target-model required column. |
| A matched target model entity has no usable public ID name. |
| A `system_id`, public ID or reference value is not an integer from -2^53 to 2^53. Loading would round a larger one. |
| A sheet with rows has no `system_id` column. |
| A sheet has no header row, has data without a header or after an empty row, or has a formula without a saved result. |

| Warning | Reported later by Shape Shifter validation |
| --- | --- |
| A blank, zero, negative or repeated `system_id` | Structural validation reports an error. |
| A reference that matches no `system_id` in the referenced sheet | Data validation warns for a declared link, without row numbers. References without a declared link are not checked. |
| A repeated public ID | None found. The command's warning may be the only report. |
| A skipped sheet or ignored column | No. |

### After creating a project

- A reference to an entity that is not in the workbook is treated as a SEAD ID, also when its
  sheet was skipped, missing or wrongly mapped. Review these assumptions under
  `foreign_key_value_sources` in the project file. A database check cannot show that an
  existing ID names the intended row.
- Validation errors are expected, for example for required tables and links that the workbook
  does not hold.
- Normalizing a project with circular links fails. The command creates the project and does
  not report the cycle.
- Do not add `append` to a bootstrapped entity and save it through the backend: loading then
  numbers `system_id` from 1 and drops the stored public IDs.
- The `system_id` auto-fixes assign new values without updating references in other
  entities. Review such rows by hand.
- Columns that the target model does not list are loaded into the project, but a SEAD Change
  Request does not write them. Validation lists them in a warning, so they can stay in the
  workbook.
- Before ingestion, business keys must be added and the remaining validation errors
  resolved. See
  [Needed Before Ingestion](../docs/proposals/done/BOOTSTRAP_PROJECT_FROM_EXCEL/BOOTSTRAP_PROJECT_FROM_EXCEL.md#needed-before-ingestion)
  and
  [#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830) (`submission` and
  `data_provider`).

## Printing a Target Model Entity

`print_target_model_entity.py` prints one entity specification from a target model YAML file:

```bash
python scripts/target_model/print_target_model_entity.py \
  --spec resources/target_models/sead_standard_model.yml \
  --entity data_type
```

`--spec` also accepts the alias `--target-model`. Unknown entity names print the
available names and exit 1.

## Generating the Frontend Schemas

`generate_schemas.py` builds JSON Schema Draft 7 files from the backend Pydantic
models so the Monaco YAML editor can autocomplete project files. The schemas
drive autocomplete only; validation happens in the backend against the actual
models.

```bash
# Regenerate and write into frontend/src/schemas/
make generate-schemas

# Fail when a committed schema is out of date
make check-schemas
```

Running the script directly gives the same three modes:
`--check`, `--print`, and a plain write.

```bash
uv run python scripts/project/generate_schemas.py
uv run python scripts/project/generate_schemas.py --check
uv run python scripts/project/generate_schemas.py --print
```

Edit the Pydantic models and regenerate. Do not hand-edit the JSON files.

## Generating the Target Model Schema Reference

`generate_target_model_schema_reference.py` writes
`docs/TARGET_MODEL_SCHEMA_REFERENCE.md`, a Markdown list of the YAML sections
and keys the strict target-model schema accepts.

```bash
# Regenerate the reference
make generate-target-model-schema-reference

# Fail when the committed file is out of sync (part of `make lint`)
make check-target-model-schema-reference
```

`--print` sends the rendered Markdown to standard output, and `--output` writes
to a different path. `--check` prints a unified diff to standard error when the
committed file differs.

## Other Target Model Tools

### `generate_target_model_docs.py`

Renders target-model documentation from a model YAML file.

```bash
# All formats
uv run python scripts/target_model/generate_target_model_docs.py \
  resources/target_models/sead_standard_model.yml

# One format
uv run python scripts/target_model/generate_target_model_docs.py \
  resources/target_models/sead_standard_model.yml --format html --output-dir /tmp/model-docs
```

`--format` accepts `html`, `markdown`, `excel`, `sims`, or `all` (the default).
Output goes to `docs/generated` unless `--output-dir` is given. This is a thin
CLI wrapper around `src.target_model.TargetModelDocumentGenerator`; the
rendering logic lives in `src/` so the backend can reuse it.

### `generate_project_template.py`

Builds a starter `shapeshifter.yml` scaffold from a target model, for starting a
new project from the standard model rather than from a blank file.

```bash
uv run python scripts/target_model/generate_project_template.py \
  --spec resources/target_models/sead_standard_model.yml \
  --entity site \
  --output /tmp/new-project-shapeshifter.yml
```

Without `--output` the scaffold is written to standard output. `--domain` and
`--entity` are repeatable filters; `--project-name` overrides the generated
metadata name.

### `export_target_tables.py`

Exports target-model entities from a live PostgreSQL schema into one Excel
workbook, one sheet per entity, for review and annotation.

```bash
# Default: lookup and classifier roles in the standard model
make export-target-tables

# Explicit roles and output path
uv run python scripts/target_model/export_target_tables.py output/tables.xlsx \
  --role lookup --role classifier
```

`--model` selects a different target-model file, and `--role` is repeatable
(`bridge`, `classifier`, `fact`, `lookup`); omitting it exports every role.
Connection settings default to the vault file
`~/vault/sead_staging@staging_cluster` and `--host`, `--port`, `--dbname`, and
`--user` override single values from it.

### `export_types_tables.py`

Exports every table named `*_types` in a schema to an Excel workbook. It is the
narrower companion to `export_target_tables.py` and does not read a target
model.

```bash
uv run python scripts/target_model/export_types_tables.py output/types.xlsx
uv run python scripts/target_model/export_types_tables.py output/types.xlsx --schema sead_staging
```

`--schema` defaults to `public`. Sheet names drop the `tbl_` prefix and are
truncated to Excel's 31-character limit. Connection defaults match
`export_target_tables.py`.

### `review_staging_id_generators.py`

Reports whether the deployed ID generators behind target-model aggregate
children can allocate IDs at deploy time. Supported means a positive,
non-cycling sequence with `CACHE 1` and a usable column default or identity
mode. An enabled insert trigger is reported for manual review, because catalog
metadata cannot show whether it rewrites IDs.

```bash
PGUSER=sead_ro PGDATABASE=sead_staging PGHOST=db.example.test \
  uv run python scripts/target_model/review_staging_id_generators.py \
  resources/target_models/sead_standard_model.yml

# Machine-readable output
uv run python scripts/target_model/review_staging_id_generators.py \
  resources/target_models/sead_standard_model.yml --json
```

The audit is read-only: it opens a `default_transaction_read_only=on` session
and never calls `nextval`. Sequence mutation and lock checks belong on a
disposable clone. Connection settings come from the libpq environment; `--host`,
`--port`, `--dbname`, and `--user` override them, and `--schema` restricts which
tables are resolved.

Exit status is 0 when every candidate is supported and 1 when any candidate is
unsupported or needs manual review, so a release check can fail on it.

### `compare_target_models.py`

Runs the target-model conformance validator against the Arbodat test project for
two model files and prints the difference in reported errors. Supply separate
paths for the original and extended models; the script prints each model's
name, version, and path. The Arbodat project path is fixed.

```bash
uv run python scripts/target_model/compare_target_models.py \
  --original-model path/to/original_model.yml \
  --extended-model path/to/extended_model.yml
```

The two options are required and must refer to different files. Use `--help` to
see the command-line options.

## Release Notes Drafting

The `prepare_copilot_release_notes.py` script prepares a user-facing release-notes draft for refinement with Copilot CLI.
The `generate_whats_new.py` script builds the release-note file from the authored user-facing and upgrade-note sections of merged pull requests. It selects pull requests by commit ancestry: a pull request ships in release `Rn` when its merge commit is reachable from the release ref (`vRn` when the tag exists, otherwise `HEAD`) and not from the previous release ref. It reads pull requests whose base branch is `dev`, `staging`, or `main`, so feature pull requests are included even though they never target `main`. `CHANGELOG.md` supplies only the version date and previous version. If an AI API key is configured, it consolidates overlapping notes; otherwise it preserves the authored notes. The older `generate_user_release_notes.py` script remains available for changelog-derived drafts.

Promotion pull requests carry the `<!-- promotion-pr -->` marker and contribute no notes of their own, so promoted changes are never reported twice. Every run writes a rolling pending snapshot to `docs/whats-new/PENDING.md`; it never adds pending changes to a versioned note or GitHub release body. It uses `gh pr list` and `git rev-list`, so `gh` must be authenticated and full history and tags must be available. See [the What's New workflow](../docs/whats-new/README.md).

Generate a release draft manually with:

```bash
python3 -m scripts.workflow.generate_whats_new --version X.Y.Z
```

Use `--current-ref`, `--previous-tag`, or `--source-branches` when you need a custom release window.

The release-note generators and standard PR-description drafting can use shared provider settings from the repository-root `.env` or process environment:

- `REPO_SCRIPTS_DEFAULT_MODEL`
- `REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE`
- `REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL`
- `REPO_SCRIPTS_DEFAULT_PROVIDER_KEY`
- `RELEASE_NOTES_API_TIMEOUT` (default: 60 seconds; release-note generators only)

Use provider type `openai` or `openai-compatible` and an API-root base URL, such as one ending in `/v1`. The generators append `/chat/completions`. There are no built-in provider defaults; incomplete or unsupported settings produce a warning and a non-AI draft. `COPILOT_PROVIDER_*` environment variables override the shared `.env` settings. Standard PR drafting requires these settings; promotion PRs do not need a model. The script does not read VS Code's secret store.

For a changelog-based draft and Copilot CLI prompt:

```bash
python3 scripts/workflow/prepare_copilot_release_notes.py --version X.Y.Z
```

## `update_pr_descriptions.py`

### Usage

```bash
# Draft into docs/whats-new/PRs/PR_<number>.txt
python3 scripts/workflow/update_pr_descriptions.py 620-634 --draft

# Write a promotion PR's description straight to GitHub (no draft file)
python3 scripts/workflow/update_pr_descriptions.py 627 --update-promotion

# Same, but list these included pull requests instead of detecting them
python3 scripts/workflow/update_pr_descriptions.py 627 --update-promotion --included-prs 621,626

# Record commits that reached the base branch without a pull request
python3 scripts/workflow/update_pr_descriptions.py 620-634 --draft --include-orphaned

# Remove terminal escape sequences from existing drafts, without publishing
python3 scripts/workflow/update_pr_descriptions.py 620-634 --clean-drafts

# List every detected commit instead of filtering housekeeping
python3 scripts/workflow/update_pr_descriptions.py 620-634 --draft --include-orphaned --show-all-orphaned

# Publish the reviewed files
python3 scripts/workflow/update_pr_descriptions.py 620-634 --publish
```

Use `--update-promotion` for promotion pull requests. It writes the description to the pull request on GitHub and stores nothing under `docs/whats-new/PRs/`; review or edit the description on GitHub. It refuses pull requests that are not promotions. `--draft` still writes draft files for promotions too, so the bulk backfill in `draft_all_pr_descriptions.py` never changes GitHub.

Promotion pull requests (`dev` into `staging`, or `staging` into `main`) are drafted from branch history without a model, listing the pull requests merged into the source branch and absent from the target branch. If an included pull request is itself a promotion, the draft expands it into the pull requests it carried using that promotion's own base and merge commits. If ancestry does not identify any carried pull requests, the draft reads their numbers from that promotion's `## Included PRs` section. Duplicate pull requests are removed and the final list is ordered by merge time. Issues resolved by the included pull requests are listed as `Closes #<issue>` lines in `Summary`, so merging the promotion into `main` closes them; they are kept out of `Included PRs`, which the release generator reads as pull request numbers. GitHub records no closing reference for a pull request into `dev`, so the issues come from `Closes` lines at the start of a line in each included pull request's `Summary`, with any recorded reference used as well. A keyword quoted inside a sentence is ignored.

`--include-orphaned` appends a `Detected orphaned commits` section covering the commits pushed to the base branch between the previous merged pull request and this one. Generated output, release bookkeeping, documentation-only commits, and contributor configuration are filtered out of that section by default, and the filtered counts stay visible in the section and on standard error. See [the What's New workflow](../docs/whats-new/README.md#recording-commits-without-a-pull-request).

## `create_change_pr.py`

`create_change_pr.py` opens a pull request into `dev` from pending work or from
the current feature branch and merges it. Run it whenever a change touches
`scripts/`, `src/`, `backend/`, `frontend/`, `ingesters/`, `tests/`, or
`.github/workflows/`, because those paths need pull request provenance before
`dev` can be promoted. See the
[promotion guard workflow](../.github/workflows/promotion-guard.yml).

```bash
# Show the branch, commit message, file list, and pull request body first
uv run python scripts/workflow/create_change_pr.py \
  --type chore --scope deps \
  --subject "upgrade dev tooling and adapt code to new checks" \
  --path uv.lock --path src/loaders --path src/specifications \
  --validation "uv run pylint -j 0 src tests backend ingesters: exit 0" \
  --dry-run

# Create the branch, commit, push, open the pull request, and merge it
uv run python scripts/workflow/create_change_pr.py \
  --type chore --scope deps \
  --subject "upgrade dev tooling and adapt code to new checks" \
  --path uv.lock --path src/loaders --path src/specifications

# Open the pull request and stop before merging
uv run python scripts/workflow/create_change_pr.py \
  --type fix --subject "reject blank entity keys" \
  --path src/validators --no-merge

# Stage the whole working tree when every pending change is one logical commit
uv run python scripts/workflow/create_change_pr.py \
  --type feat --scope workflow \
  --subject "add script and skill for change pull requests" \
  --all --generate-description

# Report the default pylint and pytest lines instead of typing them
uv run python scripts/workflow/create_change_pr.py \
  --type fix --subject "reject blank entity keys" \
  --path src/validators --default-validation

# Let Copilot draft the commit subject from the pending diff
uv run python scripts/workflow/create_change_pr.py \
  --generate-subject --all --default-validation --dry-run

# Record the issues this change resolves
uv run python scripts/workflow/create_change_pr.py \
  --type fix --subject "evaluate deferred extra columns before post-unnest fk linking" \
  --path src --closes 695 --default-validation
```

On `dev`, the script creates a new branch, commits the pending paths, pushes it,
and opens the pull request. On a feature branch, it commits the pending paths to
the current branch and opens the pull request from it. When the feature branch
already has commits ahead of the base branch and the working tree is clean, omit
both `--path` and `--all` to open the pull request for those commits; without
them, a dirty working tree is refused so pending work is not silently left out.
If a pull request is already open for the branch and base, the script pushes the
new commits and reuses it without replacing its title or description. `--branch`
names a new branch created from the base and is ignored on a feature branch
unless it matches the current branch. Without pending changes, `--subject` is
used as the pull request title without Conventional Commit validation, or the
latest commit subject is used when `--subject` is omitted.

The script stages only the paths given with `--path`, so unrelated work stays
uncommitted. `--all` stages every pending change instead, for the case where the
whole working tree is one logical commit; it is mutually exclusive with `--path`.
Both modes refuse the literal blanket values such as `.`, reject a dirty index,
and refuse `staging` and `main` as targets because those are promotion branches.
The pull request body uses the four sections required by
[.github/pull_request_template.md](../.github/pull_request_template.md);
`--release-note`, `--upgrade-notes`, and `--validation` supply the content that
the author knows, and the template fallback text is used otherwise.

`--closes` records the issues a change resolves. It accepts `695` or `#695`,
repeats one `Closes #<issue>` line per issue at the end of `Summary`, and adds
the same lines to the commit message body. The body line gives the pull request
a closing reference that the promotion description copies; the commit message
line closes the issue when the commit reaches `main`. A pull request into `dev`
closes nothing on its own, because `dev` is not the default branch.

`--generate-description` runs `update_pr_descriptions.py` for the new pull
request once it exists, so the Copilot-written description replaces the scaffold
body. That step needs the Copilot provider settings described above. The draft
file it writes under `docs/whats-new/PRs/` is committed and pushed to the pull
request branch by default, as a second commit named
`docs(whats-new): record the description for pull request #<n>`, because the
repository tracks those files. Pass `--no-commit-description-draft` to leave the
file untracked instead.

`--default-validation` adds the two repository default lines,
`uv run pylint -j 0 src tests backend ingesters: exit 0` and
`pytest: all passed`, before any `--validation` lines you pass. The script never
runs those checks, so it records text you are responsible for having verified.
Run both commands yourself first, and pass `--validation` for narrower or
different evidence.

`--generate-subject` drafts the commit subject from the pending changes with
Copilot CLI, so `--type`, `--scope`, and `--subject` can be omitted. It sends the
status list, the tracked diff, and a short preview of each new untracked file,
because a plain `git diff` omits new files. The result still passes the same
checks as a hand-written subject, and `--subject` and `--generate-subject` are
mutually exclusive. The call happens before the commit, so `--dry-run` shows the
subject it would use. A generation failure stops the run and asks for
`--subject`.

## `draft_all_pr_descriptions.py`

### Usage

```bash
# Show the plan without writing anything
python3 scripts/workflow/draft_all_pr_descriptions.py --dry-run

# Draft every merged pull request that has no draft file yet
python3 scripts/workflow/draft_all_pr_descriptions.py

# Redraft everything, newest first, in batches of 10
python3 scripts/workflow/draft_all_pr_descriptions.py --force --newest-first --batch-size 10

# Retry a malformed model response up to three times per pull request
python3 scripts/workflow/draft_all_pr_descriptions.py --attempts 3

# Include closed and open pull requests, newest first
python3 scripts/workflow/draft_all_pr_descriptions.py --state all --newest-first
```

Enumerates pull requests with `gh pr list` and drives `update_pr_descriptions.py` with `--draft --include-orphaned`. Existing drafts are kept unless `--force` is given, so an interrupted run resumes and a later run retries only missing drafts. `--batch-size` controls how many pull requests each invocation receives. `--limit` caps the run size, `--fail-fast` stops after the first failing batch, and `--no-preflight` skips the Copilot configuration check for promotion-only sets. It never publishes. See [the What's New workflow](../docs/whats-new/README.md#drafting-every-pull-request).

## `prepare_copilot_release_notes.py`

### Usage

```bash
python3 scripts/workflow/prepare_copilot_release_notes.py --version 1.24.0

# List versions available in CHANGELOG.md
python3 scripts/workflow/prepare_copilot_release_notes.py --list-versions
```

## `generate_whats_new.py`

### Usage

```bash
# Generate notes from merged PR descriptions (heuristic fallback)
make release-notes VERSION=2.5.0

# Allow configured AI to consolidate overlapping notes
make release-notes-ai VERSION=2.5.0

# Direct usage
python3 -m scripts.workflow.generate_whats_new --version 2.5.0
```

The script requires authenticated `gh` access to merged PRs. It replaces the versioned output file and refreshes `PENDING.md` on each run. See [the What's New workflow](../docs/whats-new/README.md).

## `generate_user_release_notes.py` (legacy changelog-based generator)

The legacy generator remains available for listing versions and producing drafts directly from changelog entries.

### Quick Start

```bash
# Generate release notes for all missing versions since the last one
make release-notes-missing
make release-notes-missing-ai

# List versions available in CHANGELOG.md
make release-notes-list

# Generate release notes for all missing versions (heuristic mode)
python3 scripts/workflow/generate_user_release_notes.py --generate-missing --force-heuristic

# Generate release notes for all missing versions (AI mode)
python3 scripts/workflow/generate_user_release_notes.py --generate-missing

# Generate release notes for a specific version
python3 scripts/workflow/generate_user_release_notes.py --version 1.26.0 --force-heuristic
```

### What It Does

- Reads the selected release section from `CHANGELOG.md` and writes `docs/whats-new/vX.Y.Z.md` by default.
- Drafts highlights, new features, improvements, and fixes using local heuristics or AI. Use `--force-heuristic` to skip AI.
- Replaces the output file on each run. Review the generated content and reapply any manual edits after regenerating.
- Can update the matching GitHub Release body when run with `--update-github-release`.

### Optional Arguments

- `--version X.Y.Z`: Generate one release note file.
- `--generate-missing`: Generate files for missing changelog versions.
- `--list-versions`: Print release versions available in `CHANGELOG.md` and exit.
- `--output PATH`: Write the generated note to a custom path.
- `--force-heuristic`: Do not use AI drafting.
- `--update-github-release`: Update the matching GitHub Release body via `gh`.

## `verify_promotion_provenance.sh`

Fails a promotion when code changes were pushed straight to the source branch instead of arriving through a pull request. Direct pushes have no review record and cannot appear in generated release notes, because the generator reads merged pull requests only.

### Quick Start

```bash
# Check a dev into staging promotion before opening the pull request
GH_TOKEN=$(gh auth token) scripts/ci/verify_promotion_provenance.sh \
  --base origin/staging --base origin/main --head origin/dev

# Check one explicit range
scripts/ci/verify_promotion_provenance.sh --base 7a90e566 --head f4c8a177
```

### What It Does

- Walks the first-parent chain from `--head` back to the base commits. That chain is the source branch's own history.
- Accepts `--base` more than once. A commit reachable from any base is outside the range, so a check can name several branches.
- Passes merge commits whose subject is `Merge pull request #<n>`, and does not inspect the commits they merge.
- Treats every other commit on the chain as a squash merge, rebase merge, or direct push. It passes when GitHub associates the commit with a pull request whose base branch is not `staging` or `main`. Promotion pull requests are ignored, because merging a promotion associates it with every commit it carries.
- Reports each failing commit, its subject, and the protected paths it changes. Writes a Markdown summary to `GITHUB_STEP_SUMMARY` when that variable is set.

### Why `main` Is a Second Base

The release bot pushes the release commit (`chore(release): <version> [skip ci]`) straight to `main`, which the repository ruleset allows for that bot only. `main` then merges back into `dev`. A dev into staging promotion therefore names `origin/main` as a second base: those commits already passed the strictest gate and cannot carry a pull request of their own, so the check does not look at them again.

### Protected Paths

`scripts/`, `src/`, `backend/`, `frontend/`, `ingesters/`, `tests/`, and `.github/workflows/`. Override with the colon-separated `PROTECTED_PATHS` environment variable, for example `PROTECTED_PATHS="src/:backend/"` to check only backend code.

`backend/app/__init__.py` needs no pull request when the only change is its `__version__` assignment. It holds the version number that the release writes, so `main` can be merged back into `dev` by hand without failing the next promotion. Any other change to this file still requires a pull request.

### Local Commit Hook

The pre-commit hook rejects commits on `dev`, `staging`, or `main` when staged files use a protected path. It uses the same path list and `PROTECTED_PATHS` override as the promotion check. `make install` and `make sync` install the hook; run `make install-hooks` to install it separately.

The hook is a local safeguard and can be bypassed with `git commit --no-verify`. The promotion guard remains the enforced check for pull requests into `staging` and `main`.

### Exit Codes

- `0`: every commit touching a protected path carries pull request provenance.
- `1`: at least one such commit has none.
- `2`: usage error, unknown ref, or failed GitHub API request.

### Automation

`.github/workflows/promotion-guard.yml` runs the script on pull requests into `staging` and `main`. The workflow is advisory until it is added as a required status check on the repository ruleset. Commits already on the target branch are outside the range, so the check reports only what a promotion adds.

### Known Limitation

Squash and rebase merges pass only if GitHub still associates the resulting commit with its pull request. Merge commits are recognised from their subject and do not depend on that association, which is how this repository currently merges pull requests.

A pull request cannot repair an earlier direct push. Opening a pull request from a branch that contains the pushed commit associates that commit with the pull request while the branch exists, but the association disappears once the branch is merged and deleted. Fix a reported commit by reverting it through a pull request and re-applying the change on its own branch, or promote it with an explicit override.

## Promoting a branch

`promote.sh` moves `dev` into `staging`, and `staging` into `main`. Name the
branch you are promoting into:

```bash
scripts/workflow/promote.sh staging prepare               # dev into staging
scripts/workflow/promote.sh staging publish <pr-number>
scripts/workflow/promote.sh staging merge <pr-number>

scripts/workflow/promote.sh main prepare                  # staging into main
scripts/workflow/promote.sh main publish <pr-number>
scripts/workflow/promote.sh main merge <pr-number>
```

`prepare` verifies commit provenance, creates a draft promotion pull request and
writes its description to GitHub from branch history. No draft file is written.
`publish` checks provenance again and marks the pull request ready, keeping the
description as it is on GitHub, including your edits. `merge` merges with a merge
commit once the pull request checks pass.

`make promote-dev-to-staging` runs `promote.sh staging prepare`.

`promote.sh`, `merge_main_back.sh` and their tests read the repository from the
`origin` remote. SEAD Authority Service keeps identical copies, so change both
repositories together.

### Before merging into `main`

Merging into `main` starts the release. Test the `staging` commit you intend to
release, and name that commit (at least 7 characters) and the results in the
Validation section of the pull request. `main merge` refuses to merge if the
description does not name the current `staging` commit.

After testing, record the results without merging:

```bash
scripts/workflow/promote.sh main record-validation <pr-number> \
  --commit <tested-commit> \
  --validation "<check and result>" \
  --validation "<another check and result>"
```

The command requires the supplied commit to match the current staging head and
replaces the PR's single `## Validation` section. It does not run checks.
Use one `--validation` per single-line result and add `--dry-run` to preview
the updated description without saving it. If staging changes during the
update, test and record the new commit before merging.

If `staging` moves while the pull request is open, rewrite the description, then
test and record the new commit. The rewrite replaces the previous validation:

```bash
.venv/bin/python scripts/workflow/update_pr_descriptions.py <pr-number> --update-promotion
```

After the merge, `main merge` waits for the Release workflow and then runs
`merge_main_back.sh dev`. If the release fails, nothing is merged back: fix the
release, then run that command yourself. To merge without the back merge, use
`gh pr merge <pr-number> --merge`.

The script requires authenticated `gh` access, the repository `.venv`, and an
`origin` remote pointing to `humlab-sead/sead_shape_shifter`.

## Merging `main` back after a release

The release bot commits the version number, changelog and release notes to
`main`. `merge_main_back.sh` brings that commit back to `staging` and `dev`:

```bash
scripts/workflow/merge_main_back.sh --dry-run   # show what would be merged
scripts/workflow/merge_main_back.sh             # staging, then dev
scripts/workflow/merge_main_back.sh dev         # one branch only
```

It skips a branch that already contains `main`, or where no file would change. It
stops on a merge conflict, or when the merge would change a file that the
release does not commit. The list of
those files is `release_files` in the script; keep it in step with the
`@semantic-release/git` assets in `.releaserc.json`.

Each pull request comes from a temporary branch that holds the merge commit, so
the pull request checks run. The script deletes the branch after merging.

## Deployment Scripts (kept outside this directory)

These scripts package the deployment steps from the container deployment guide
into reusable command-line helpers. They are **not** part of `scripts/`: they
live in `deployment/container-host/`, outside the `deployment/container/`
release bundle, so they are never shipped in a release archive. They stay
described here because they are run from a repository checkout in the same way.
See [the container host guide](../deployment/container-host/README.md) for the
project-copy and bundle behaviour that guide covers.

### `deploy_environment.sh`

Deploy the project for a dedicated environment user and start the container stack.

```bash
# Deploy a single environment user
deployment/container-host/deploy/deploy_environment.sh shapeshifter-test

# Override the repository branch and host port
deployment/container-host/deploy/deploy_environment.sh shapeshifter-prod --branch main --host-port 8013
```

### `install_nginx_reverse_proxy.sh`

Install an NGINX vhost for HTTPS traffic to the Podman service. A TLS
certificate must exist first; until then install the HTTP-only bootstrap
vhost and obtain the certificate with it. The HTTPS template also includes the
file that `bootstrap-proxy-secret.sh` creates; see
[Create the proxy secret](../deployment/container-host/README.md#create-the-proxy-secret).

```bash
# Run as root
sudo deployment/container-host/deploy/install_nginx_reverse_proxy.sh --bootstrap shapeshifter.example.com
sudo certbot certonly --webroot -w /var/www/html -d shapeshifter.example.com
sudo deployment/container-host/deploy/bootstrap-proxy-secret.sh shapeshifter.example.com <DEPLOY_USER>
sudo deployment/container-host/deploy/install_nginx_reverse_proxy.sh shapeshifter.example.com 8012
```

### `install_systemd_service.sh`

Install and enable the user-level systemd service for the container.

```bash
deployment/container-host/deploy/install_systemd_service.sh shapeshifter-test
```

## Auto-Reconcile Script

`auto_reconcile.py` runs the entity reconciliation workflow from the command
line. It loads the project's reconciliation catalog, asks the reconciliation
service for candidates, and writes the proposed decisions back to that catalog.
Review them in the web interface before exporting them to the mapping.

### Usage

```bash
# Basic usage: the entity's only configured target field is used
python scripts/project/auto_reconcile.py PROJECT_NAME ENTITY_NAME

# Using make
make reconcile ARGS="PROJECT_NAME ENTITY_NAME"

# Name the target field when the entity has several configured fields
python scripts/project/auto_reconcile.py my_project site --target-field site_name

# With custom thresholds (0.90 = 90% confidence)
python scripts/project/auto_reconcile.py my_project site --threshold 0.90 --review-threshold 0.40

# With custom service URL
python scripts/project/auto_reconcile.py my_project site --service-url http://localhost:8000

# With verbose logging
python scripts/project/auto_reconcile.py my_project site -v

# All options combined
python scripts/project/auto_reconcile.py my_project site \
    --target-field site_name \
    --threshold 0.90 \
    --max-candidates 5 \
    --service-url http://reconciliation:8000 \
    --verbose
```

### Options

- `--target-field, -f`: Reconciliation target field. Default: the entity's only
  configured field. An entity with several fields is reported instead of
  guessed, so pass this option or reconcile each field separately.
- `--threshold, -t`: Auto-accept threshold (0.0-1.0). Default: the value saved in
  the specification.
- `--review-threshold, -r`: Review threshold (0.0-1.0). Default: the value saved
  in the specification.
- `--max-candidates, -m`: Maximum candidates per query. Default: 3
- `--service-url, -s`: Reconciliation service URL. Default:
  `SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL`. The Authority Service token is sent
  only to that configured address. For another service that needs a token, set
  `SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL` and
  `SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN` together in the environment or `.env`
  instead of using this option.
- `--project-dir, -p`: Directory containing the project folders. Default:
  `settings.PROJECTS_DIR`.
- `--verbose, -v`: Enable verbose logging (DEBUG level)
- `--help`: Show help message

Omitting `--threshold` or `--review-threshold` keeps whatever the specification
already holds, so a routine run does not silently change a tuned setting.

### Examples

**Reconcile site entity with high confidence threshold:**
```bash
python scripts/project/auto_reconcile.py arbodat_project site --threshold 0.98
```

**Reconcile with more candidate options:**
```bash
python scripts/project/auto_reconcile.py arbodat_project taxon --max-candidates 10
```

**Use custom reconciliation service:**
```bash
python scripts/project/auto_reconcile.py arbodat_project site \
    --service-url http://sead-reconciliation:8000
```

**Debug reconciliation issues:**
```bash
python scripts/project/auto_reconcile.py arbodat_project site -v
```

**Real workflow example:**
```bash
# 1. Check service health first
curl http://localhost:8000/reconcile

# 2. Run reconciliation with verbose output
python scripts/project/auto_reconcile.py arbodat-test site --verbose

# 3. Review the results
# Decisions proposed: rows where a candidate was proposed for review
# Unmatched: rows with no suitable candidates
# Rows not reconciled: rows skipped for a data problem, with the reason

# 4. Adjust threshold if needed and re-run
python scripts/project/auto_reconcile.py arbodat-test site --threshold 0.90
```

### Exit Codes

- `0`: Success - reconciliation completed
- `1`: Invalid argument, or an unexpected error
- `2`: Warning - no rows were processed
- `3`: Warning - every row was unmatched
- `4`: Entity or target field not found in the reconciliation catalog
- `5`: Bad request, including an entity with several target fields and no
  `--target-field`
- `6`: Reconciliation service unavailable

### Output

The report shows the target field used, the number of rows considered, the
number of decisions proposed, the number of unmatched rows, the proposal rate,
any rows that could not be reconciled with their reason, and sample candidates
with `--verbose`.

### Requirements

- Python virtual environment activated
- Backend dependencies installed (`uv pip install -e ".[api]"`)
- A project with a reconciliation specification for the entity
- A running reconciliation service (check the health endpoint first)

### Logging

All reconciliation operations are logged with the `[RECON]` prefix. To view logs:

```bash
# View all reconciliation logs
grep '\[RECON\]' logs/endpoint_errors.log

# Monitor in real-time
tail -f logs/endpoint_errors.log | grep '\[RECON\]'
```

### Integration with Make

The Makefile includes a convenient target:

```bash
# Using make
make reconcile ARGS="my_project site"
make reconcile ARGS="my_project site --threshold 0.90 -v"
```

## Recording a Reviewed SIMS Site No-Match

The `record_sims_site_no_match.py` script records an explicitly reviewed site no-match in a Shape Shifter project. It checks that the selected source row exists exactly once and has no accepted target ID, then verifies the saved `will_not_match` mapping. It does not call SIMS or allocate an ID.

The script requires the reviewer to supply snapshot details, a reason, and a non-empty reconciliation evidence file. It defaults to a dry run. It only accepts `disposable` or `staging`; disposable runs must use a loopback API URL. Production is not supported.

```bash
python scripts/project/record_sims_site_no_match.py \
  --base-url http://127.0.0.1:8012 \
  --environment disposable \
  --project my_project \
  --target-field site_name \
  --source-value "Site with no match" \
  --snapshot-id sead-staging-2026-10-02 \
  --snapshot-at 2026-10-02T10:00:00Z \
  --site-row-count 3462 \
  --reviewer "Reviewer name" \
  --reason "Reviewed all candidates; none identifies this site." \
  --evidence tmp/site-reconciliation-review.json

# After reviewing the dry-run checks:
python scripts/project/record_sims_site_no_match.py \
  --base-url http://127.0.0.1:8012 \
  --environment disposable \
  --project my_project \
  --target-field site_name \
  --source-value "Site with no match" \
  --snapshot-id sead-staging-2026-10-02 \
  --snapshot-at 2026-10-02T10:00:00Z \
  --site-row-count 3462 \
  --reviewer "Reviewer name" \
  --reason "Reviewed all candidates; none identifies this site." \
  --evidence tmp/site-reconciliation-review.json \
  --confirm-allocation-strategy \
  --approve-no-match \
  --apply
```

If the API requires a bearer token, provide it through `SHAPE_SHIFTER_API_TOKEN`; do not pass credentials as command-line arguments. The script stores the evidence file's SHA-256, snapshot details, reviewer, and reason in the reconciliation mapping notes. Run it against the Shape Shifter project configured for the same SEAD snapshot that supplied the reviewed candidates.

The script hashes but does not interpret the evidence file, and it cannot independently confirm which environment, snapshot, or target-model strategy the API uses. Before applying, verify that the project uses the reviewed SEAD snapshot and that its effective strategy permits allocation after a miss; `--confirm-allocation-strategy` records this operator check but does not inspect the model. The reviewer must also check that the evidence covers this exact source value and snapshot.
