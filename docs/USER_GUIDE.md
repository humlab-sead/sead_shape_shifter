# Shape Shifter Project Editor — User Guide

---

# Table of Contents

1. Introduction
2. Quick Start
3. Typical Workflow
4. Projects and Workspace
5. Working with Entities
6. Entity Types
7. Validation
8. Reconciliation
9. Execute and Export
10. Dispatch
11. Advanced Features
12. YAML Editing
13. Automation and CLI
14. Troubleshooting
15. FAQ
16. Additional Documentation

---

# 1. Introduction

## What Is Shape Shifter?

Shape Shifter is a configuration-driven data transformation system used to restructure, validate, reconcile, and export data into formats expected by downstream systems such as SEAD.

It helps bridge the gap between:

- how source data is originally organized
- how target systems expect that data to look

Typical source data includes:

- spreadsheets
- CSV files
- SQL databases
- exported reports
- manually curated lookup tables

Typical users include:

- researchers
- data managers
- integrators
- ETL and migration specialists
- SEAD project contributors

---

## What Problems Does It Solve?

Shape Shifter helps when:

- source data uses inconsistent naming
- identifiers differ between systems
- relationships between tables are unclear
- data must be normalized before delivery
- controlled vocabularies or authority records are required
- exports must follow strict target-system rules

---

## What You Can Do with Shape Shifter

With Shape Shifter you can:

- load data from files or databases
- define transformation pipelines
- create relationships between entities
- preview transformed data
- validate structure and contents
- reconcile values against authority systems
- export normalized datasets
- dispatch processed data to downstream systems

---

## Before You Start Editing

There are a few important things to understand early:

- Shape Shifter automatically manages `system_id`
- Validation is incremental and should be run often
- Projects support backups and restore operations
- Multiple users can edit the same project
- Save conflicts may occur during concurrent editing
- Previewing entities before execution is strongly recommended

---

# 2. Quick Start

This section walks through the simplest successful workflow.

## Create Your First Project

1. Open the **Projects** page.
2. Click **New Project**.
3. Enter a project name.
4. Select a registered **Data Provider** and one of its **Provider Schemas**.
5. Click **Create**, then open the new project.

The provider and schema must be a registered pair. If the provider list cannot be loaded or contains no entries, the dialog disables project creation until the registry is available.

### Assign a Pair to an Existing Project

An existing project without a provider pair can receive its first assignment in the **Metadata** tab. Select a registered provider and one of its schemas, then save. After the assignment succeeds, both values are shown as read-only. Application saves and raw YAML edits cannot change or remove the pair; direct file changes require repository review.

Projects already checked into the repository may remain unbound until the planned Phase 4 migration. Run **YAML Validation** to see missing, partial, blank, or unregistered provider values reported under project metadata.

---

## Upload a Source File

1. Open the **Files** tab.
2. Upload a `.csv` or `.xlsx` file.
3. Confirm the file appears in the project.

---

## Create an Entity

1. Open the **Entities** tab.
2. Click **Add Entity**.
3. Choose an entity type.
4. Select the uploaded source file.
5. Configure identity fields.
6. Save the entity.

---

## Preview the Data

1. Open the entity editor.
2. Switch to **Split View** or **Preview Only**.
3. Confirm columns and row counts look correct.

---

## Run Validation

1. Open the **Validate** tab.
2. Run **YAML Validation**.
3. Run **Sample Data Validation** (choose **Sample** for a quick check or **Complete** for full data).
4. Review warnings and errors.

---

## Export the Result

1. Click **Execute**.
2. Choose an output format.
3. Select a destination.
4. Run the workflow.

You now have your first normalized export.

---

# 3. Typical Workflow

Most projects follow the same general lifecycle.

```text
Load Data
   ↓
Create Entities
   ↓
Preview & Validate
   ↓
Reconcile Values
   ↓
Execute Export
   ↓
Dispatch to Target System
```

---

## Step 1 — Load Data

Bring data into the project using:

- uploaded files
- shared data sources
- SQL queries
- inline fixed values

---

## Step 2 — Create Entities

Entities define:

- data sources
- transformations
- relationships
- identifiers
- validation behavior

---

## Step 3 — Preview and Validate

Use previews and validation continuously while editing.

Recommended workflow:

1. Preview entity output
2. Run YAML validation
3. Run complete validation (the default)
4. Use sample validation only for a quick check while editing

---

## Step 4 — Reconcile Values

If the project uses controlled vocabularies or authority systems:

1. Configure reconciliation
2. Run auto-reconcile
3. Review uncertain matches
4. Save accepted mappings

---

## Step 5 — Execute Export

Run the normalization pipeline and generate:

- Excel exports
- CSV folders
- ZIP archives
- database output

---

## Step 6 — Dispatch

Dispatch sends already-processed data to downstream systems using ingester configuration.

For a SEAD Change Request, you can click **Dry run** first. It creates the complete Change Request and a list of the identities it would request, without contacting SIMS, the SEAD identity service. Use it when you want to:

- inspect the Change Request before any permanent ID is created
- see how many new identities each entity would get
- prepare a project whose entity types are not yet enabled in SIMS

The result shows the simulated new identities per entity, the checks that were not made, and the folder with the files. The folder is `output/dry-runs/` in the project folder on the server; ask your administrator if you cannot open it.

If Validate, Dry run or Dispatch fails, the errors are grouped per entity. Errors that differ only in the row number are shown once, with the number of rows and the row numbers.

A dry run has limits:

- A successful dry run does not guarantee that Dispatch succeeds, because SIMS can still reject the data.
- Rows that SIMS already knows from an earlier delivery are also shown as new, unless they have an approved existing ID.
- New rows have temporary negative IDs. A Change Request from a dry run cannot be deployed. Run **Dispatch** to create the real one.

---

# 4. Projects and Workspace

## Projects Page

The **Projects** page is the main entry point.

From here you can:

- create projects
- search projects
- open projects
- duplicate projects
- delete projects
- run quick validation

---

## Project Workspace

A project contains:

- a header toolbar
- validation status
- session status
- tabbed workspace tools

---

## Workspace Tabs

| Tab            | Purpose                                    |
|----------------|--------------------------------------------|
| Entities       | Create and manage entities                 |
| Dependencies   | Visualize entity dependency graph          |
| Reconciliation | Configure and run reconciliation           |
| Validation     | Run validation workflows                   |
| Dispatch       | Run the ingester to deliver processed data |
| Data Sources   | Connect shared database sources            |
| Metadata       | Edit project metadata                      |
| Files          | Upload local files                         |
| YAML           | Edit raw project YAML directly             |

---

## Global Navigation

The sidebar provides access to top-level pages:

| Page            | Purpose                                               |
|-----------------|-------------------------------------------------------|
| Projects        | Create and open projects                              |
| Data Sources    | Manage shared database connections                    |
| Schema Explorer | Browse database table and column structure            |
| Query Tester    | Run SQL queries against connected data sources        |
| Data Ingestion  | Run registered ingesters to load data into a database |
| Settings        | Application preferences                               |
| What's New      | Recent release notes                                  |

## Header Actions

| Button       | Purpose                                                           |
|--------------|-------------------------------------------------------------------|
| Advisor      | Ask questions about the project; shown only when it is turned on  |
| Execute      | Run the normalization workflow and produce output                 |
| Backups      | View and restore earlier project versions                         |
| Refresh      | Reload project state from disk                                    |
| Save Changes | Save current edits                                                |

---

## Ask the Advisor

The **Advisor** is a chat that answers questions about the open project. Use it when a validation message is
unclear, when you want advice on how to set up or link an entity, or when you do not know how to do something in
Shape Shifter. You need only read access to the project. The buttons are shown only when your administrator has turned
the Advisor on.

1. Select **Advisor** in the project header. The chat opens on the right and stays open when you change tabs.
2. Type a question and press **Enter**, or select **Send**. Press **Shift+Enter** for a new line.
3. Read the answer and its **Sources**. The line below them shows how long you waited for the answer.
4. Ask a follow-up question, or select **New chat** to start again.

Name the entity that you are asking about, or select it first as described below. For example:

- "What does `sample` link to, and through which columns?"
- "Why does the entity `sample` fail validation?"
- "Which columns and links does the target model require for `sample`?"
- "If I add a `site` entity, how should `sample_group` link to it?"
- "What do the first rows of `sample` look like?"
- "How do I add a source file?"
- "Run a full data check of `sample`." Without the word "full", the Advisor checks only a sample of the rows.

If your question is unclear, the Advisor asks you a question back.

The Advisor can be wrong. Check important answers, for example by running validation yourself.

### Ask About a Message or an Entity

Use **Ask the Advisor** to open the chat with a validation message or an entity already selected:

| Item               | Where to find the button                                                              |
|--------------------|---------------------------------------------------------------------------------------|
| Validation message | In the **Validate** tab, select a message to open it, then select **Ask the Advisor** |
| Entity             | In the **Entities** tab, select the chat icon on the entity's row                     |
| Entity             | In the **Graph** tab, click an entity, then the chat icon at the top of its details   |

The selected item is shown above the input field. For a validation message, the chat also suggests a question when the
input field is empty. Press **Enter** to send it, or write your own.

You can select one item at a time, and it is sent with your next question only. To send a question without it, remove it
with the **x** next to it.

### What the Sources Mean

**Sources** lists what the Advisor looked at to answer that question. Shape Shifter writes the list, not the
language model. It shows what was read, not that the answer is correct.

| Source                                               | Meaning                                                                                         |
|------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| Read project overview                                | The Advisor read the names, types, and dependencies of the entities                             |
| Read `sample`: saved configuration                   | The Advisor read the saved settings of this entity                                              |
| Previewed `sample`: 20 of 134 rows                   | The Advisor saw the columns and the first 20 rows. It does not know what the other rows contain |
| Could not preview `sample`                           | The entity could not be processed, so the Advisor did not see its data                          |
| Checked `sample`: data checks, sample mode           | The check ran while the Advisor was answering, on a sample of the rows                          |
| Checked `sample`: data checks, complete mode         | The check ran on all rows                                                                       |
| Could not check the project: target model checks     | The check did not run, so the project has not passed it. For example, no target model is set    |
| Read target entity `sample`                          | The Advisor read what the project's target model requires for this entity                       |
| Read the entity names in the target model            | The Advisor read which entities the target model has, and which of them the project lacks       |
| Could not read the target model                      | The advice is not based on a target model, because none is set or it could not be loaded        |
| Read the user guide: 2. Quick Start > Run Validation | The Advisor read this section of a guide. You can read the user guide under **Help**            |
| Read the configuration rules                         | The Advisor read short rules about project settings                                             |

A documentation search can list sections that turned out not to be useful for the answer. An answer without sources means
that the Advisor did not look at the project or the documentation again for that question.

### What to Know Before You Ask

- The Advisor sees only the saved version of the project. Save your changes first if you want to ask about them.
- It cannot change the project. You make the changes yourself.
- It can search this guide, the configuration guide, the target model guide, and the glossary. If it finds no answer
  there, it refers you to **Help**.
- It sees at most the first 20 rows of an entity, after all transformations. It does not open your source files.
- It cannot read the mapping file, the provider registry, SIMS, or the reconciliation service. Use the **Reconcile**
  tab to see how far the reconciliation of an entity has come.
- It checks data for one entity at a time. Use the **Validate** tab to check the data of the whole project.
- Your question, the selected item, and the parts of the project needed to answer it are sent to the language model
  server that your administrator has chosen. This can include rows of data.
- Other users cannot see your conversation. It is cleared when you open another project or reload the page, and
  removed from the server two hours after your last question or when the server restarts.
- Select **Cancel** to stop a question. A question that is cancelled or fails returns to the input field with its
  selected item, so that you can change it and send it again.
- If the Advisor needs too many steps or too much time, ask about one entity at a time.
- If the conversation is too long for the language model, select **New chat**. Your question stays in the input field.

---

## Concurrent Editing

Projects support multiple editing sessions.

If another user changes the project while you are editing:

- save may fail
- refresh may be required
- your changes may need to be reapplied

Always save regularly.

---

# 5. Working with Entities

## What Is an Entity?

An entity is the core transformation object in Shape Shifter.

Entities:

- load data
- transform rows
- define relationships
- expose normalized columns
- participate in validation and export

Conceptually, entities are similar to:

- database tables
- SQL views
- ETL pipeline stages

---

## Common Entity Workflow

Typical editing process:

1. Create entity
2. Configure source
3. Define keys and IDs
4. Preview results
5. Add relationships
6. Validate output
7. Execute export

---

## Entity Editor Modes

| Mode         | Purpose                   |
|--------------|---------------------------|
| Form Only    | Focused editing           |
| Split View   | Edit and preview together |
| Preview Only | Inspect transformed data  |

Shortcut:

- `Ctrl+Shift+P` toggles split view

---

## Entity Editor Tabs

| Tab           | Purpose                      |
|---------------|------------------------------|
| Basic         | Core settings                |
| Foreign Keys  | Relationship configuration   |
| Filters       | Row filtering                |
| Unnest        | Wide-to-long transformations |
| Append        | Concatenate data             |
| Replace       | Value replacement rules      |
| Extra Columns | Add derived fields           |
| YAML          | Raw configuration editing    |

---

## Filtering Rows

A filter keeps some of an entity's rows and removes the rest.

To add a filter, open a saved entity, go to the **Filters** tab and choose **Add Filter**. A new filter is a **Pandas Query**; change **Filter Type** to use the other kind:

- **Pandas Query** keeps the rows that match a condition.
- **Exists In** keeps the rows whose value also occurs in another entity.

The same filters in YAML:

```yaml
filters:
  - type: query
    query: "status != 'rejected'"
  - type: exists_in
    column: site_code
    other_entity: site
```

When there are several filters, a row must pass all of them.

### Common Query Filters

Enter the expression in the query field. To exclude rows, write the condition for the rows to **keep**, or negate it with `not`.

| To                            | Query expression                                                  |
|-------------------------------|-------------------------------------------------------------------|
| Exclude one value             | `status != 'rejected'`                                            |
| Exclude several values        | `site_code not in ['TEST', 'DUMMY']`                              |
| Keep values containing a text | `sample_name.str.contains('oak', case=False, na=False)`           |
| Exclude values containing it  | `not sample_name.str.contains('oak', case=False, na=False)`       |
| Keep values starting with     | `site_code.str.startswith('SE', na=False)`                        |
| Remove rows without a value   | `sample_name.notna()`                                             |
| Keep a numeric range          | `depth >= 0 and depth <= 100`                                     |
| Use a column name with spaces | `` `Sample Name`.notna() ``                                       |

In the YAML, put the whole expression in double quotes.

Missing values behave differently between conditions. `status != 'rejected'` keeps rows with no status, while `depth >= 0` removes rows with no depth.

`str.contains` reads the text as a regular expression. Add `regex=False` to match characters such as `.` or `(` literally.

### Keep Rows That Exist in Another Entity

Choose **Exists In** and set the column in this entity and the entity to compare with. Set the other column only when its name differs:

```yaml
filters:
  - type: exists_in
    column: PCODE
    other_entity: abundance
    other_column: taxon_code
```

### Choose a Stage

The **Stage** setting decides when the filter runs. Keep **After Extract** unless the filter needs a column that does not exist yet: use **After Link** for columns added by a foreign key, and **After Unnest** for columns created by unnesting.

### Check the Result

**If a filter fails while running, it is skipped and its rows are kept.** The error is written to the log, and the run continues. Compare the row count in the preview before and after adding a filter.

A common cause is `str.contains` without `na=False` on a column that has missing values. [Validation](#7-validation) does not detect this.

To remove duplicate or empty rows, use `drop_duplicates` and `drop_empty_rows` in the YAML instead of a filter. See the [Configuration Guide](CONFIGURATION_GUIDE.md#data-filters) for these settings and the full filter reference.

---

## Reshape Data with Unnest

Use the **Unnest** tab to turn wide data (one column per measurement) into long data (one row per measurement). It reshapes the table with a melt operation.

The tab has two column lists that behave differently:

| Setting             | What happens to these columns                                                                 |
|---------------------|-----------------------------------------------------------------------------------------------|
| **ID Variables**    | Retained and repeated. The values are copied onto every generated row, so each row keeps its identifier. |
| **Value Variables** | Reshaped and removed. Their names become rows in the variable-name column, their values become rows in the value-name column, and the original columns no longer appear in the output. |

Value-variable columns are consumed by the reshape. Do not add them to **ID Variables** to keep them; listing a column there stops it being melted and changes the result.

If you leave **Value Variables** empty, every column that is not an ID variable is melted.

**Example.** With `site_id` as an ID variable and `KoordX`, `KoordY`, and `KoordZ` as value variables, one row becomes three:

```
| site_id | coordinate_type | coordinate_value |
|---------|-----------------|------------------|
| 1       | KoordX          | 100              |
| 1       | KoordY          | 200              |
| 1       | KoordZ          | 50               |
```

To keep an original value beside the melted result, add a copy of the column first (for example an alias under **Extra Columns**) and list the copy under **ID Variables**. The copy is retained and repeated on each row; the original is still melted.

For the full `unnest` field reference, see [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md).

---

## Preview While Editing

Preview helps verify:

- row counts
- column names
- inferred data types
- transformation logic
- filter behavior
- dependency joins

Preview early and often.

---

## Working with Source Data

Depending on entity type, entities can load data from:

- another entity
- SQL queries
- CSV files
- Excel files
- inline fixed values

---

## Common Editing Patterns

### Create from Scratch

1. Add entity
2. Choose type
3. Configure source
4. Define IDs and keys
5. Add transformations
6. Save

---

### Create from Database Source

1. Open **Data Sources**
2. Connect shared source
3. Use **Create Entity from Table**
4. Review generated configuration

---

### Edit YAML Directly

1. Open entity editor
2. Switch to **YAML**
3. Edit configuration
4. Save

---

# 6. Entity Types

## Overview

Different entity types support different workflows.

| Type     | Purpose                            |
|----------|------------------------------------|
| entity   | Derived entity from another entity |
| sql      | Query-based entity                 |
| fixed    | Inline static values               |
| merged   | Combined multi-source entity       |
| csv      | CSV or TSV file import             |
| xlsx     | Excel import via Pandas            |
| openpyxl | Excel import with range support    |

---

## Fixed Entities

Use `fixed` entities for:

- lookup tables
- small controlled vocabularies
- manually curated lists
- frozen cached values

The fixed editor supports spreadsheet-style pasting.

### Fixed Row Order and Business Keys

The fixed grid shows the schema Shape Shifter uses for the stored rows:

- Managed identity fields lead the grid: `system_id`, then the entity's `public_id` when it has one.
- Produced data fields follow in their configured order.
- Business keys label fields that already exist in the grid. Adding a key does not add a grid column, and a key that no produced field matches is reported by validation.

If a fixed entity stores its values in a separate file (an `@load:` directive), the editor loads those rows into the same displayed order. When the values file columns cannot be matched to the displayed schema, the editor shows an error and disables saving instead of writing rows into the wrong fields.

### Edit a Fixed Entity

Use this workflow when you need to maintain a lookup table directly in the project:

1. Open the entity in the editor.
2. Paste or type values into the fixed grid.
3. Review any validation messages shown in the grid.
4. Save the project.
5. Run validation before executing the full workflow.

### Partial Saves and Mapping Retry

Saving a fixed entity updates the mapping sidecar when the saved rows change a linked ID or row key. The mapping sidecar is a separate file, so the rows can be saved while the mapping update does not happen. When that occurs, the editor reports a partial save instead of a full success:

- The editor shows **Rows saved; mapping changes pending** and a **Retry mapping** button.
- **Save & Close** keeps the dialog open while changes are pending.
- The pending result is retained until the retry succeeds or you close and reopen the editor.

Use these steps to recover:

1. Click **Retry mapping**. Shape Shifter applies only the recorded mapping changes; it does not resend the rows.
2. If the retry succeeds, the pending notice is replaced by the usual save confirmation.
3. If the retry reports a conflict, the editor lists the changed keys under the notice. Review the current rows and mapping links for those keys, adjust them, and retry, or reload the entity.

A retry does not change rows or links at unaffected keys, so edits you made elsewhere while the mapping was pending are preserved.

### What Happens to `_id` Columns

Fixed entities treat columns ending in `_id` as integers by default.

This matters in two common situations:

- If you paste a quoted integer such as `"53"`, the editor normalizes it to `53` when it can do so safely.
- If a project is loaded with coercible fixed-entity values, the project page shows a **Load-Time Normalizations Detected** warning banner.

When that banner appears, Shape Shifter has normalized values in memory only. Save the project if you want those normalized values written back to YAML.

### When to Use `column_types`

Most fixed entities work without extra type configuration. Add `column_types` in YAML only when a fixed column should be treated as something other than the default:

- `_id` columns default to `int`
- other fixed columns default to `string`
- declare `column_types` when a column should be `int`, `float`, `bool`, or `date`

Use the configuration reference for the exact YAML format and allowed values: [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md).

---

## Merged Entities

### When to Use Merged Entities

Use `type: merged` when:

- multiple sources represent one logical parent
- branch sources differ structurally
- unified exports are needed
- sparse branch lineage must be preserved

---

### What Merged Entities Produce

Merged entities create:

- discriminator columns
- sparse lineage foreign keys
- unified parent outputs
- new local `system_id` values

---

### Recommended Workflow

1. Validate each branch source independently
2. Create merged parent
3. Add branches
4. Preview merged output
5. Run validation

---

### Debugging Merged Entities

If merged previews look incorrect:

- switch preview to **Branch Source**
- inspect branch-specific rows
- verify branch keys
- check source entities independently

---

# 7. Validation

## Why Validation Matters

Validation catches:

- broken references
- invalid structure
- missing columns
- duplicate keys
- empty outputs
- target-model violations

---

## Validation Workflow

Recommended sequence:

1. YAML Validation
2. Sample Data Validation
3. Complete Data Validation
4. Conformance Validation

---

## Validation Types

### YAML Validation

Checks:

- configuration structure
- entity references
- consistency rules

---

### Data Validation

Checks actual processed data.

Selectable checks:

- Column Exists
- Natural Key Uniqueness
- Warn on Empty Results — warns when an entity returns no data

Clear a check to skip it for that run. Foreign-key checks always run.

---

### Conformance Validation

Checks whether the project satisfies a target model.

Examples:

- required entities
- required columns
- required foreign keys
- naming conventions

---

## Reading Validation Results

Results are grouped by:

- severity
- entity
- category
- issue type

Categories include:

- structural
- data
- performance
- conformance

---

## Troubleshooting a Link

A row-count or foreign-key warning can offer a **Troubleshoot link** action. The action opens
a read-only dialog for the saved link that raised the warning.

Opening the dialog reproduces the warning from current data and keeps that snapshot while the
dialog stays open. The dialog re-reads the data when it opens and when the snapshot expires
after 15 minutes. Changing the exception group, the baseline or trial view, the page, or the row
size reads nothing new; those controls only browse rows the backend already returned.

Use **Run trial** to compare the saved link with different key pairs, join type, or missing-key
settings. A trial never changes the saved link and never becomes the baseline. **Reset** restores
the latest baseline and its original settings without running anything. **Close** releases the
snapshot.

If the snapshot expires while the dialog is open, the next trial reopens the link from current
data, announces the refresh, and requires a new trial. If the data changed since validation ran,
the dialog reports that the warning could not be reproduced and names the reason.

The action is not offered for sample data validation results, because a sample cannot settle
whether a value exists in the full parent entity. Run complete data validation to troubleshoot
a link.

---

## Recommended Best Practice

- validate after structural edits
- use complete validation; it is the default and reports foreign-key data honestly
- use sample validation only as a fast smoke check, and re-run complete validation before
execution
- re-run complete validation before troubleshooting a link; troubleshooting is turned off for
sample results, because a parent value outside the sample is reported as missing

---

# 8. Reconciliation and Mapping

## What Is Reconciliation?

Reconciliation links local source values to authoritative target-system records.

Examples:

- taxon names
- site names
- method names
- vocabulary terms

---

## Use a Project Identity Override

Use an identity override when a project already supplies trusted SEAD IDs for existing rows and wants SIMS to handle rows that have no ID, without reviewing each one as a reconciliation decision. The override changes only the project's effective settings; it does not edit the shared target model or create SIMS bindings for supplied IDs.

1. Open the project and select the **Metadata** tab.
2. Select the target-model entity and set both strategy fields to `tracked` and `allocate`.
3. Save the metadata. The project must have a readable target model, and the selected entity must use a reconciled strategy in that model. Aggregate children and entities that use database-sequence IDs cannot be overridden.
4. Run validation, then dispatch as usual. The existing SIMS capability check still applies.

Rows with a nonblank `public_id` continue to reference that ID. Rows without one are sent to SIMS for allocation; SIMS may match an existing identity rather than issue a new ID. Every transformed row, including a row with an existing ID, needs a valid and unique declared business key. A component listed in `nullable_keys` may be missing, but required key components must be present and the complete key cannot be missing.

Resolve or remove the affected reconciliation state before saving the override. Committed New approvals, any mapping-sidecar alias, and saved groups whose parent is New or has no decision block the override. Accepted-parent groups remain usable through their accepted links. See [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) for the metadata rules and [TARGET_MODEL_GUIDE.md](TARGET_MODEL_GUIDE.md) for target-model requirements.

---

## Create a Reconciliation Specification

A reconciliation specification tells Shape Shifter which entity column to match, which remote type and properties to use, and where the rows being matched come from. Create one specification for each entity and search field pair you want to reconcile.

You need:

- a saved project that contains the entities you want to reconcile
- a reconciliation service the project can reach — the Reconciliation tab shows **Online** with the number of supported types when the service answers

### Steps

1. Open the project and select the **Reconciliation** tab.
2. On the **Configuration** tab, select **Add Specification**.
3. Choose the **Entity** whose rows contain the values to match.
4. Choose the **Search Field** — the entity column that holds the values sent to the reconciliation service, for example a site name or taxon name column. The matched ID is written to the entity's `public_id` column. The search field supplies the value sent to the service; exported links are keyed by the row's encoded business key, which is built from the entity's `keys`.
5. Select the **Source Type** under **Local Entity Configuration**:

   | Source Type | Rows used |
   |-------------|-----------|
   | Entity | The entity's own rows. This is the default. |
   | Another Entity | Rows from another entity in the same project, for example a prepared variant of the entity. |
   | SQL Query | Rows from a custom SQL query. Column checks are skipped because the columns are defined inside the query. |

6. Select a **Remote Type**. The list is read from the reconciliation service. A type the service no longer offers is listed with an `(unsupported)` or `(cannot be verified)` suffix and cannot be used for matching.
7. Fill in **Property Mappings**. Each row names a property the remote type serves; choose the source column that supplies its value. A property the service does not declare is flagged **Unsupported** or **Cannot verify**.
8. Adjust **Match Thresholds** if needed. The **Review Threshold** marks rows that need attention. The **Auto-accept Threshold** is kept for compatibility and does not accept candidates on its own.
9. Select **Save**.

For a remote type that serves `source_language`, you can map that property to a source column containing language codes,
such as `sv`. The service must have translation enabled for that type. If the service operator removes the translation
setting, remove this property mapping before matching again; the service will no longer declare it.

The specification is saved in the project folder as `shapeshifter.reconciliation.yml`, alongside `shapeshifter.yml`.

To enter the same content as raw YAML, use the **YAML** tab inside the specification dialog, or the project's **Reconciliation → YAML** tab.

### Edit or Remove a Specification

- **Entity** and **Search Field** are read-only after creation (lock icon). To change either value, delete the specification and create a new one.
- A specification is identified by its entity and search field together, so one entity can have several specifications, one per search field.
- Deleting a specification also removes its mapping links and New-row approvals. Manual links and links owned by other specifications are kept.

### Check the Specification Status

The **Configuration** tab lists each specification with a status icon. Hover the icon to read the details.

| Icon | Meaning |
|------|---------|
| Green check | No problems detected |
| Yellow warning | Configuration warnings, such as a missing remote type |
| Red alert | Configuration errors that must be fixed before matching |

The checks confirm that the entity still exists, that the search field and mapped columns exist in the entity's output columns, and that the remote type and its properties are still served.

### Next Step

Select the **Reconcile & Review** button on the specification row, then **Find Candidates** to search the normalized rows. See [Reconciliation Workflow](#reconciliation-workflow) for the review, export, and approval steps.

---

## How Mappings Are Stored

Applied ID links and manual overrides are persisted in a **mapping sidecar file** (`shapeshifter.mapping.yml`) stored alongside `shapeshifter.yml`. This file is the source of truth for links applied during normalization. Review choices are held separately in `shapeshifter.reconciliation.yml` and do not become applied links merely by being accepted there. The candidates, translated search terms, and matching errors are cached in the project's `.cache/candidates/` folder; deleting that folder removes this search information but not the saved decisions. Run **Find Candidates** again to restore search information for rows without a decision. Accepted, rejected, and local-only rows keep their decisions but stay without candidates until you select **Clear decision** and run **Find Candidates** again.

Shape Shifter blocks renaming an entity that has a mapping entry, including an entry with no links. Ask a project maintainer to move or remove that entry before renaming the entity.

Legacy `options.mappings` in `shapeshifter.yml` is no longer used for new projects.

The mapping sidecar stores per-entity links with full provenance:

- **source**: who or what created the link (`manual`, `reconciliation`, `import`)
- **committed_at**: when the link was finalized (null = draft, not yet applied)
- **owner**: the reconciliation entity and target field that own an exported link; absent for older, manual, and imported links
- **verified_at**: when export confirmed that a reconciliation candidate exists in SEAD; exports of accepted links now require successful verification, so null marks only older or unchecked links
- **confidence**: match confidence (0.0–1.0)
- **created_by / reviewed_by**: audit trail

## Mapping Precedence

During normalization, mappings are applied in this order (first match wins):

1. **Manual overrides** (`source: "manual"`, committed) — highest priority
2. **Reconciliation exports** (`source: "reconciliation"`, committed)
3. **Imported links** (`source: "import"`, committed)
4. **Draft links** (`committed_at: null`) — skipped, not applied

## Reconciliation Workflow

1. Configure a reconciliation specification for an entity and search field, as described in [Create a Reconciliation Specification](#create-a-reconciliation-specification).
2. Select the **Reconcile & Review** button on the specification row, then **Find Candidates** to search the normalized rows. Each result is addressed by its encoded business key, not its search label. Missing or duplicate keys, missing labels, and row errors are reported. Candidate scores and thresholds are informational; matching never accepts a candidate for you.
3. Select a row in the grid and decide it in the decision pane: accept a record from the **Candidates**, **Search**, or **Browse** tab, reject the row, or mark it New when it has no mapping to an existing target. These decisions are staged; select **Save** to write them. Saved review choices are kept by business key, and rerunning candidate search preserves them. Rows without a review choice or candidates are unresolved; rows without a business key are unreviewable. Preview and matching failures are shown separately from an empty result.
4. To apply a target ID, select **Add Manual Link** and enter the encoded business key and an integer target ID. This saves a trusted `source: manual` link in the mapping sidecar without checking the ID against SEAD. The committed sidecar ID is effective during the next normalization and takes precedence over the fixed row's saved `public_id`.
5. Select **Export to Mapping** to check accepted candidate URIs against SEAD and add valid links to the mapping sidecar. Accepting a candidate does not change the normalized ID; the link takes effect after export. A candidate reported as absent or invalid blocks the whole export, so no link is written or removed. If the Authority Service is unavailable or returns an invalid response, the export stops without changing the sidecar; export again after recovery. A New-only export needs no verification and still works during an outage. Older accepted review choices that have only a numeric target ID have an invalid saved reference and must be accepted again before export: select the **Needs attention** row, choose the target record, select **Accept**, then **Save**. Re-export updates only links owned by that specification and removes its stale owned links; manual and unowned links are protected. A conflicting owner or mismatched sidecar metadata stops the export without changing the sidecar. Normalization continues to apply committed sidecar links offline and does not check IDs.
6. Export a row marked **New** to store a separate, committed, owner-tagged approval keyed by the row's business key. It does not set `public_id`. The SEAD Change Request ingester allocates an ID only for an exported New approval in `reconcile-exact` or `reconcile-fuzzy` mode. It blocks rows without a review choice and New approvals in `lookup-only` or `lookup-extensible` mode. Existing committed ID links and non-conflicting pre-linked IDs keep their existing behavior.
7. Deleting a specification or replacing the catalog removes only the links and New-row approvals owned by specifications that are removed. Cleanup saves the sidecar before the catalog; the two files are not updated in one transaction. If the catalog save fails after cleanup, the error reports the partial operation so you can retry.

Old reconciliation catalogs are ignored with a warning; recreate their specifications and run candidate search again. Invalid or unsupported new catalogs fail rather than silently discarding their contents. The mapping sidecar is a separate file and is unaffected.

### Understand the review grid

The grid shows each normalized row, its review status, any selected target ID, and the active ID used by normalization. Additional mapped property columns vary by specification. The **To review** filter is selected when the view opens and leaves out rows saved as accepted or rejected that have nothing staged. **All** lists every row.

| Column | Meaning |
|---|---|
| Review status | The narrow first column. Its title is hidden; point at the header to see it. Shows an icon for Proposed, Accepted, Rejected, or New, or the staged decision with an unsaved marker. New means the row has no mapping to an existing target. Unresolved, Needs attention, and Unreviewable identify rows that need review or cannot be reviewed. |
| Search label | The configured field value used to find candidates, marked with the **Find Candidates** icon in its header. It is not the row identity. |
| Business key | The encoded key built from the entity keys. Your review choice is saved against this key. |
| Other mapped columns | Additional normalized values used by the reconciliation specification. |
| Selected ID | The target ID of the staged accepted record, otherwise of the saved decision. It does not become the active ID until exported. |
| Score | The highest score among the cached candidates of the row, as a percentage. Blank when no cached candidate has a score. A score does not accept a candidate. |
| Active ID | The ID currently used by normalization. Its icons show whether it comes from the normalized row or a committed mapping, and whether a reconciliation mapping was verified; point at them for the explanation. |
| Row errors | Shown only when a row has an error. Problems reported for this row. A decision can be staged, but the save refuses a row with a source error. |

Point at a column header or a cut-off value to read it. Columns are sized to their content when the rows first appear. A width that you drag is saved in the browser for that entity and target field; **Reset column widths**, above the grid, removes the saved widths.

### Use the review controls

The decision pane beside the grid shows the selected row. Its header shows the row's label and key, with an **Unsaved** chip while the row has a staged decision.

For a translated search, the pane shows the source and target languages and the English search terms, even when no candidates
were found. The **Score from** column identifies the English term that supplied a candidate's score, or says **Original label**
when the score came from the original label. A term explains the score, not every way the candidate was found, and does not
accept the candidate. If the service omits a query, the pane shows an error for that row instead of old candidates.
After you save a decision for the row, the old search error is no longer shown.

| Control | What it does |
|---|---|
| Info | Tab with one table that holds the source row and, beside it, the SEAD record it is compared with: the selected one, else the staged, saved or active target ID; the column heading says which. Every source column is listed once. Columns used in matching come first, marked with a link icon, and show the SEAD value next to the source value; the distance is shown when both sides have coordinates. Values that exist only in SEAD are listed under **Only in SEAD**. When a New decision is saved or staged, an **Edited value** column shows the values it inserts, and New values for columns that are not source columns are listed under **New values for other columns**. The check box above the table hides columns that are neither used in matching nor edited. Above the table, a status chip shows the saved decision with an icon and color (accepted, New, rejected, proposed, or no decision); when a change is staged and not saved, an **Unsaved change** chip follows it. Under the chips are the key, the active ID, saved notes and the parent of a grouped row. Opening the tab keeps the selection, and **Accept** stages that selection. Record values need a reconciliation service that provides them; without them the tab says why, and deciding works as before. |
| Candidates, Search, Browse | Tabs for choosing a target record in a table, by clicking a row or pressing Enter or Space on it: the cached matches, with the score coloured by the two thresholds, a search by text or `id: <number>`, or the complete target list. When record search is unavailable, the pane states the reason, **Search** shows up to ten suggestions for at least two characters, and **Browse** is disabled. |
| Accept | Stages the selected record and moves to the next row. On **Info** it is off unless a record is selected. |
| New… / Edit New values | Records that the row has no mapping to an existing target and sets any insert overrides. The ingester handles it as a new record according to its mode. |
| Reject | Stages a rejection and moves to the next row. |
| Skip | Moves to the next row without staging anything. **Previous** and **Next**, above the grid next to the row search, do the same in either direction. |
| Clear staged | Shown when a decision is staged for the row; removes it. |
| More → Manual link | Opens the manual-link form with the row's business key filled in. The saved ID is trusted and is not checked against SEAD. |
| Notes | Saved with the row's decision. |

The toolbar above the grid holds the entity name, **Find Candidates**, **Matching settings** (shows the review and high-score thresholds of the specification), **Add Manual Link**, **Save (n)**, where n is the number of unsaved decisions, **Discard**, **Export to Mapping**, and the control that hides the pane.

- **Save** writes all staged decisions in one batch; **Discard** removes them. The save checks only the staged rows and refuses the whole batch when one of them is missing, repeated, changed in the source, or has a source error. The row is named; use **Clear staged** on it or correct the source data. Staged decisions are kept in the browser, so a reload restores them.
- **Find Candidates** searches the normalized rows and creates or refreshes proposals. It does not accept candidates.
- **Add Manual Link** saves a trusted link for an encoded business key and target ID immediately. It does not check the ID against SEAD.
- **Export to Mapping** checks accepted candidates against SEAD and adds valid links to the mapping sidecar. New approvals are exported separately; manual and unowned links are protected.
- With staged decisions, **Find Candidates** and **Export to Mapping** first ask you to **Save and continue**, **Discard and continue**, or **Cancel**.
- **More → Remove saved data…**, shown for rows that have a saved decision, saved notes, or a sidecar mapping, opens a dialog that clears the saved decision, deletes the sidecar mapping, or both. The dialog writes immediately.
- **Preview** is temporarily unavailable while the preview is updated to show the source labels and values used to find each candidate.
- **Status filters and row search** narrow the grid to review statuses or errors, chosen in a dropdown, or find matching text. When a row has an error, an **Errors** button beside the dropdown lists those rows. The same row shows how many rows are listed, **Previous** and **Next**, and **Group under…** while rows are selected.

Keyboard shortcuts are Alt+Right and Alt+Left (next and previous row), Alt+Down (skip), Alt+Enter (accept the selected record), and Alt+Backspace (open New). They do nothing while you type, and Alt+Enter and Alt+Backspace do nothing while the pane is hidden. The pane can be resized and hidden. See [Interactive Search/Browse](other/RECONCILIATION_GUIDE.md#30-interactive-searchbrowse) for the Search and Browse rules.

## Materialized Entity Edits

When editing a materialized entity and assigning `public_id` values:

- Saving fixed rows updates sidecar links for ID or row-key changes and adds a missing link for a saved non-blank ID. Saving the same key with the same row ID keeps its existing link and metadata, including a different manual target ID. Editing that row ID replaces the sidecar target with the saved ID. Links at unaffected keys keep their source and details.
- During normalization, a committed manual link takes precedence over the fixed row's saved `public_id`, reconciliation-sourced links, and imported links. Adding a manual link does not edit the fixed row values or check the target ID against SEAD.

Use **Sync from materialized entity** in Mapping Sidecar Management to seed or repair links from all saved rows. A request without options adds links only where no link exists and keeps every existing link. To rebuild manual links and remove stale manual entries, explicitly set `replace_manual_links` to `true`. A rebuilt link can replace another source at the same key because the sidecar stores one link per key.

## Mapping Sidecar Management

The sidecar file supports full CRUD via API endpoints:

| Action                        | Endpoint                                                       |
|-------------------------------|----------------------------------------------------------------|
| List links for entity         | `GET /projects/{project}/mapping/{entity}`                     |
| Get single link               | `GET /projects/{project}/mapping/{entity}/{key}`               |
| Create/update link            | `PUT /projects/{project}/mapping/{entity}/{key}`               |
| Sync from materialized entity | `PATCH /projects/{project}/mapping/from-materialized/{entity}` |
| Retry pending fixed-entity mapping | `PATCH /projects/{project}/mapping/retry-fixed-entity/{entity}` |
| Commit draft links            | `POST /projects/{project}/mapping/commit`                      |
| Delete link                   | `DELETE /projects/{project}/mapping/{entity}/{key}`            |
| Export to CSV                 | `GET /projects/{project}/mapping/export?format=csv`            |
| Import from CSV               | `POST /projects/{project}/mapping/import`                      |

## Reconcile Tab Areas

| Area               | Purpose                        |
|--------------------|--------------------------------|
| Configuration      | Define reconciliation specs    |
| YAML               | Edit raw reconciliation config |
| Reconcile & Review | Interactive review grid        |

For the full procedure, including catalog fields, validation, and troubleshooting, see [RECONCILIATION_GUIDE.md](other/RECONCILIATION_GUIDE.md).

---

# 9. Execute and Export

## What Execute Does

Execute runs the normalization workflow and produces output.

---

## Common Output Types

| Type             | Dispatcher |
|------------------|------------|
| CSV Folder       | csv        |
| ZIP CSV          | zipcsv     |
| Excel            | xlsx       |
| Excel (advanced) | openpyxl   |
| Database         | db         |

---

## Recommended Execution Workflow

1. Save changes
2. Run complete validation
3. Execute export
4. Review output
5. Dispatch if needed

---

## Execution Options

| Option               | Purpose                       |
|----------------------|-------------------------------|
| Run validation first | Validate before processing    |
| Apply translations   | Apply mapping rules           |
| Drop FK columns      | Remove FK columns from output |

---

## After Execution

The dialog reports:

- success or failure
- processed entity count
- destination path
- downloadable result files

---

# 10. Dispatch and Data Ingestion

## Execute vs. Dispatch vs. Ingestion

These three actions are distinct:

| Action             | Where                  | Purpose                                                                                                     |
|--------------------|------------------------|-------------------------------------------------------------------------------------------------------------|
| **Execute**        | Header button          | Runs the normalization pipeline and produces output files (CSV, Excel, ZIP, or database)                    |
| **Dispatch**       | Project → Dispatch tab | Runs a configured ingester directly from the project workspace to deliver processed data to a target system |
| **Data Ingestion** | Top-level page         | Runs project-independent ingesters without a project                                                       |

## Dispatch Tab (in Project Workspace)

The Dispatch tab lets you configure and run an ingester from within your project.

Workflow:
1. Open a project and go to the **Dispatch** tab.
2. Select a registered ingester from the list.
3. For a file-based ingester, use output from **Execute** or enter a suitable configured output path.
4. For **SEAD Change Request**, enter the submission details and selected deploy output, then run **Validate**.
5. If validation passes, run **Dispatch** and review the generated deploy bundle.

To see what a field is for, point at it or move to it with the Tab key. **Context Help** in the left sidebar lists the
SEAD Change Request requirements and describes each deploy output.

Enter **Dispatch Timestamp** as `YYYY-MM-DD HH:MM:SS`, for example `2026-12-21 14:30:00`. Keep the same value when you
rerun the same submission.

For a SEAD Change Request, reconciliation is the only review of new identities. **Validate** checks the proposed
IDs and then rejects its Binding Set, whether the checks pass or fail. **Dispatch** confirms the Binding Set only
after all checks pass and the package files are written under a temporary name, then publishes the package. If
Dispatch fails before confirmation, it rejects the set and removes the run folder.

If Dispatch fails after confirmation, for example while associating the change request name, the confirmed IDs
stay in SEAD and no package is published. Run **Dispatch** again for the same submission; the same rows get the
same IDs, and rows whose IDs are not yet in SEAD are inserted.

If Validate reports that it could not reject its set, or if a run stops before confirmation, a proposed set may
remain in SIMS. The error names that Binding Set. Reject it in SIMS by hand, then run Validate or Dispatch
again. The UI uses a fresh run ID for each real Validate or Dispatch action, so a later action does not replay
the earlier run.

SEAD Change Request uses normalized tables from the saved project and does not need a workbook path or a previous
**Execute** run. The operator needs **Execute** access to the saved project. The application-level permission to run
ingesters is not required for this route; file-based ingesters still require it.

## Data Ingestion Page

The top-level **Data Ingestion** page runs ingesters that do not require a saved project. It does not list SEAD Change
Request because that workflow must use an authorized saved project.

Use it for:
- one-off ingestion runs
- batch imports
- testing ingester configuration before using it in a project

Workflow:
1. Open **Data Ingestion** from the sidebar.
2. Select an ingester from the list.
3. Enter connection and configuration details.
4. Run the ingester.

To run a SEAD Change Request, open its saved project and use **Project → Dispatch**. The form fixes the project
locator to the open project and sends only the named submission details and selected deploy output.

## SEAD Change Request Requirements

A SEAD Change Request run validates the saved project before it normalizes data or creates a bundle. It uses that
project's normalized tables directly; it does not read a dispatched workbook.

The project needs:

1. **A registered provider-schema pair.** `metadata.data_provider_code` and
   `metadata.provider_schema` must match one reviewed pair in the provider registry. The pair
   selects the SIMS scope as `provider://<provider-code>/<provider-schema>`.
2. **One fixed `data_provider` row.** The entity must use `type: fixed`,
   `public_id: data_provider_id`, `keys: [data_provider_code]`, and exactly one row. Enter the
   SEAD `data_provider_id` yourself. Before SIMS work, the run confirms the ID and code identify
   one existing `tbl_data_providers` row. Data validation makes the same check earlier, against the
   same target database, and reports a mismatch as an error on the `data_provider` row.
   With a target model that has a `submission` entity, do not declare `submission` or `submission_state`
   entities: the run builds those tables itself and refuses a project that supplies them.
3. **Declared business keys.** Every tracked project entity declares its identity columns in
   `keys`. The run rejects a missing key column, a blank value, or a duplicate value in one
   delivery before any SIMS request or bundle write. Before identity work, the run registers
   the project's ordered key lists with SIMS for its provider scope. SIMS accepts an exact
   ordered match; a different key list or order stops the run with a conflict and no batch is
   sent. Projects that share a provider scope must therefore declare the same keys in the same
   order before either can send identity work.
   The submission is identified by its submission name, so give each new delivery a new name.
4. **A target database connection.** The provider row check reads SEAD, so a run without target
   database details stops before SIMS.

**Entities and columns outside the target model.** A project may contain entities and columns that the target model does
not have, such as intermediate tables, source codes and helper columns used for links. You do not need to remove them:
the run does not write them to SEAD. Validation names them in warnings. Read the names before you deploy, because a
misspelled entity or column also ends up there. If SEAD has the table or column and the target model does not, the model
must be corrected before the values can be written. The run stops if none of the project's entities are in the target
model, not counting `data_provider`.

**Rows that already exist in SEAD.** A row that only refers to an existing SEAD record does not need values in the
required columns, because the run does not write it. New rows and updates of existing records do.

Project saves no longer lock the `keys` declarations or compare them with other projects on
disk. SIMS is the enforcement point for the provider-scope key contract, so a conflicting key
edit is reported by the next Change Request run rather than at save time. When that happens,
either restore the key list the registered contract holds or, when the new keys are the
approved contract, move the project to a new provider schema. See
[OPERATIONS.md](OPERATIONS.md#provider-scope-key-contract-conflicts).

**Deploy Output.** The choice decides how the bundle writes rows:

- **Inline SQL Insert Package** (default) and **COPY CSV Bundle** write rows whose target IDs are known when the
  bundle is generated. A new child row, such as `analysis_entity` or `abundance`, has no target ID of its own,
  so the run blocks it.
- **Inline Staging SQL Package** stages the rows and lets the database assign child IDs when the deploy SQL runs.
  Use it when the delivery adds child rows. Each child table needs an ID default, and the server must set
  `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA` (see [OPERATIONS.md](OPERATIONS.md)). New child rows of
  `value_type` are not supported yet.

The response and the emitted `manifest.json` both show the effective `scope_name` and `run_id`.
A `run_id` is meaningful only together with its scope, so compare the two values together.

The operator needs **Execute** access to the saved project. This route does not require the application-level
permission to run ingesters; file-based ingesters still require it.

---

# 11. Advanced Features

## Dependencies Graph

The Dependencies tab shows the full entity dependency graph for the project.

Features:
- visualize data flow between entities
- detect circular dependencies (shown as alerts)
- navigate directly to any entity by clicking a node
- filter by task completion status
- switch layout algorithms
- inspect entity YAML or notes in a side drawer

Useful for:
- understanding a complex project before editing
- locating circular dependency errors
- tracking task progress across entities

---

## Schema Explorer

The **Schema Explorer** page lets you browse the table and column structure of connected data sources.

Use it to:
- confirm column names before configuring an entity
- explore available tables in a connected database
- understand source data structure before writing SQL

Requires at least one data source to be connected.

---

## Query Tester

The **Query Tester** page lets you run SQL queries against connected data sources.

Use it to:
- test SQL before adding it to an entity
- explore data quality in source tables
- verify joins and filters

Requires at least one data source to be connected.

---

## Backups

Use backups before:

- large YAML refactors
- bulk operations
- schema restructuring

Access backups via the **Backups** button in the project header. Restoring replaces the current project YAML with the selected version.

---

## Materialized Entities

An entity can be materialized — its output is cached to disk instead of recalculated on every preview or execution.

When to materialize:
- the entity's source data is slow to query
- the source is no longer available but the output is stable
- execution time needs to be reduced

The entity shows a **Materialized** badge when cached output is in use. Use the unmaterialize action to restore the live definition. The saved output file remains in the project's `materialized/` folder and may contain edits made after materialization.

---

## Foreign Keys

Always declare foreign keys explicitly.

Benefits include:

- clearer documentation
- improved validation
- stronger conformance checking
- future compatibility

---

## Direct Target IDs

Use **Direct target IDs** when your source already contains the target database ID for a direct target-model relationship. The entity editor shows this control on the **Basic** tab and lists every direct relationship the target model declares for the entity. The control is hidden when there is nothing to choose: the project has no target model, or the model declares no direct foreign key for the entity.

Selecting a target stores a `public_id` value source for it; clearing the selection removes only that entry. The control creates no project Foreign Keys or dependencies, and a choice whose target already has a project Foreign Key is disabled until that link is removed.

Entries set to `system_id`, targets the target model does not declare, and unrecognized values appear under **Preserved value sources** with an explanation. They are kept as written; change or remove them in the YAML tab.

If the entity does not output the selected target ID column, validation names the entity and the missing column. In the expanded issue, **Open column settings** opens the entity's column fields so you can add the column or remove the selection. Field rules are in [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md).

---

# 12. YAML Editing

## When to Use YAML Editing

Use raw YAML editing when:

- bulk changes are required
- advanced directives are needed
- form editing is insufficient
- debugging configuration problems

Use [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) for field names, entity types,
identity rules, relationships, directives, and valid YAML examples. This guide
only covers when and why to switch from form editing to YAML.

---

## YAML Editor Features

The YAML editor supports:

- syntax-aware editing
- reload from disk
- direct save
- partial validation

---

## Best Practices

- validate frequently
- save before major edits
- use backups before refactors
- preview after structural changes

---

# 14. Troubleshooting

## Project Will Not Save

Possible causes:

- concurrent editing conflict
- invalid YAML
- failed validation

Try:

1. refresh project
2. rerun validation
3. reopen editor
4. save again

---

## Entity Preview Shows No Data

Check:

- source selection
- uploaded files
- SQL correctness
- filters removing all rows
- missing data sources

---

## Validation Fails

Start with YAML validation first.

Fix structural problems before investigating data validation.

---

## Error Includes a Correlation ID

Some server errors include a `Correlation ID`. This ID identifies the request in the server logs; it does not explain the cause. Copy the full message and note what action you were taking and when it happened. Send those details to your project administrator or support so they can find the matching log entry.

---

## Change Request Stops Because a Link Is Missing

A change request stops before it writes any output when a submitted row has no usable link to a related record. A typical example is a new location row with no location type.

Shape Shifter links a row to a related record in two steps. It looks the related record up among the rows in your submission, and it writes the target system's ID for that record into the link column. The link fails when either step has nothing to work with.

The message wording is technical. Use it to identify the cause and who can resolve it:

| If the message mentions | The cause is | Resolved by |
|------------------------|--------------|-------------|
| a missing link column, or a missing link | The project does not connect the two entities, so the link column is never produced | The project owner |
| a missing value | A cell in the source data is empty | The data provider |
| a value that is unresolved, or that could not be found | The value does not match any row in the related data | The data provider |
| a related entity that could not be found | The related data was not part of this submission | The project owner or the data provider |

To resolve it:

1. Read the entity, column, and related entity names in the message. They name the link that failed.
2. Check that the related rows are present in the submission.
3. Check that the link values are filled in and spelled the same way as the related rows.
4. If the link column is missing from the submission entirely, ask the project owner to connect the two entities.
5. Re-run validation after fixing the source data. Correcting values does not need a project change.

Some submissions do not need link values at all. When every row matches a record that already exists in the target system, Shape Shifter inserts nothing and does not require the link. This is why the same project can report a link error for one submission and accept another.

For the rule that decides when a link is required, see [TARGET_MODEL_GUIDE.md](TARGET_MODEL_GUIDE.md).

---

## Execute Succeeds but Output Looks Wrong

Review:

- foreign keys
- unnest logic
- replacement rules
- translation settings
- export options

---

## Need to Undo Changes?

Use the **Backups** feature to restore an earlier version.

---

# 15. FAQ

## Should I use Graph or Entities to edit?

Use:

- **Entities** for routine editing
- **Graph** for dependency analysis and navigation

---

## Why is `system_id` read-only?

Because Shape Shifter manages it internally for stable relationships.

---

## What does the Materialized badge mean?

The entity uses cached output instead of recalculating live results.

---

## What does the External badge mean?

The entity loads values from external storage rather than inline YAML.

---

## Can I paste spreadsheet data into a fixed entity?

Yes.

The fixed editor supports rectangular spreadsheet pasting.

After pasting:

1. Check the grid for validation problems.
2. Review `_id` columns carefully, because they are treated as integers by default.
3. Save the project if you want normalized values to be persisted back to YAML.

If the project shows **Load-Time Normalizations Detected**, Shape Shifter has already normalized coercible fixed values in memory while loading the project.

---

## Where do I upload source files?

Use the **Files** tab.

Upload Excel or CSV files there. If a file with the same name already exists, confirm **Replace** to update it without changing entity settings. Cancel the prompt to keep the existing file and upload the new file under a suffixed name.

Use the delete button beside a file to remove it when it is no longer needed. Shape Shifter will prevent deletion while a local entity references that file; update the entity configuration first.

---

## Where do shared database connections come from?

They are managed outside the project and connected through **Data Sources**.

---

# 16. Additional Documentation

## User-Oriented References

- [USER_GUIDE_APPENDIX.md](other/USER_GUIDE_APPENDIX.md)
- [RECONCILIATION_GUIDE.md](other/RECONCILIATION_GUIDE.md)
- [TARGET_MODEL_GUIDE.md](TARGET_MODEL_GUIDE.md)

---

## Technical References

- [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md)
- [DESIGN.md](DESIGN.md)
- [DEVELOPMENT.md](DEVELOPMENT.md)
- [CHANGELOG.md](../CHANGELOG.md)

---

## Release Notes

User-facing release notes are published in:

```text
docs/whats-new/
```

These focus on:

- visible improvements
- workflow changes
- upgrade notes
- new features

---

**Audience**: End Users, Data Managers, Integrators
**Focus**: Workflow-Oriented User Documentation
