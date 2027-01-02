# Shape Shifter Project Editor — User Guide

This guide explains how to work in the Shape Shifter web editor, from a source file to a finished export or delivery. YAML fields and their rules are in the [Configuration Guide](CONFIGURATION_GUIDE.md).

# Table of Contents

1. [Introduction](#1-introduction)
2. [Quick Start](#2-quick-start)
3. [Typical Workflow](#3-typical-workflow)
4. [Projects and Workspace](#4-projects-and-workspace)
5. [Working with Entities](#5-working-with-entities)
6. [Entity Types](#6-entity-types)
7. [Validation](#7-validation)
8. [Reconciliation and Mapping](#8-reconciliation-and-mapping)
9. [Execute and Export](#9-execute-and-export)
10. [Dispatch](#10-dispatch)
11. [Advanced Features](#11-advanced-features)
12. [YAML Editing](#12-yaml-editing)
13. [Troubleshooting](#13-troubleshooting)
14. [FAQ](#14-faq)
15. [Additional Documentation](#15-additional-documentation)

# 1. Introduction

## What Is Shape Shifter?

Shape Shifter reads data from spreadsheets, CSV files and databases, and turns it into the tables another system expects. SEAD is the main example. You describe the tables you want, where their data comes from, and how they are linked. Shape Shifter builds the tables, checks them, and exports or delivers the result.

It helps when the source data has its own names, IDs and layout, when the target system has strict rules, or when your sites, taxa or methods must be matched to records that the target system already has.

Three terms are used throughout:

| Term         | Meaning                                                                                                        |
|--------------|----------------------------------------------------------------------------------------------------------------|
| Project      | The settings and files for one set of source data                                                              |
| Entity       | One table in the project, such as `site` or `sample`, with its source, columns, keys and links                 |
| Target model | A description of the tables, columns and links the target system requires. A project can be checked against it |

The [Glossary](GLOSSARY.md) explains more terms.

## Before You Start Editing

- **There is no automatic saving.** Each editor has its own save button, which writes to the project file at once and makes a backup of the previous version.
- **Validation, Execute and Dispatch use the saved version.** Only the preview in the entity editor includes changes that you have not saved.
- **Shape Shifter numbers the rows itself.** The `system_id` column holds these numbers and is used to link entities. You cannot edit it in the forms.
- **Other people can edit the same project.** See [Concurrent Editing](#concurrent-editing).

# 2. Quick Start

This is the shortest way from a source file to an export.

## Create Your First Project

1. Open **Projects** in the sidebar and click **New Project**.
2. Enter a **Project Name or Path** of 3 to 100 characters. Use a path such as `arbodat/my-project` to put the project in a folder.
3. Select a **Data Provider** and one of its **Provider Schemas**.
4. Click **Create**, then open the new project.

If the provider list is empty or cannot be loaded, you cannot create a project. Ask your administrator.

### Assign a Pair to an Existing Project

Older projects may have no provider and schema. Select both in the **Metadata** tab and save. You can do this only once: after that, neither the forms nor the YAML editor can change the pair. **Run YAML Validation** reports an error for a project whose pair is missing, incomplete or not registered.

## Upload a Source File

Add the source file to the project:

1. Open the **Files** tab in the project.
2. Drag an `.xlsx`, `.xls` or `.csv` file to the upload area, or click **Select Files**.
3. Check that the file appears in the list.

## Create an Entity

1. Open the **Entities** tab and click **Add Entity**.
2. Enter an **Entity Name**, for example `site`, and select a **Type**: **CSV File** or one of the **Excel File** types.
3. Select the uploaded file and, for Excel, the sheet.
4. Enter a **Public ID** that ends with `_id`, for example `site_id`.
5. Select one or more **Business Keys**. These are the columns that identify a row in your data, such as a site code.
6. Select the **Columns** to keep and click **Save**.

## Preview the Data

1. Open the saved entity and switch to **Split View** or **Preview Only**.
2. Check the columns, the values and the number of rows.

## Run Validation

1. Open the **Validate** tab.
2. Click **Run YAML Validation** and correct any errors.
3. Click **Run Data Validation**. It processes the project and checks all rows.
4. Read the errors and warnings. Select a message to see its details.

## Export the Result

1. Click **Execute** in the project header.
2. Select an **Output Format**, such as Excel or a ZIP file with CSV files.
3. Check the output name and run the export.
4. Click **Download result file**.

# 3. Typical Workflow

```text
Load Data → Create Entities → Preview and Validate → Reconcile Values → Execute Export → Dispatch
```

You will usually move back and forth between the first steps. Reconcile and Dispatch are needed only when the data goes to a target system such as SEAD.

## Step 1 — Load Data

Upload files in the **Files** tab, or connect a shared database in the **Data Sources** tab. Short lists can be typed directly into a [fixed entity](#fixed-entities).

## Step 2 — Create Entities

Create one entity for each table you need, and link them with [foreign keys](#foreign-keys). Start with entities that do not depend on others, such as lookup tables and sites. If the project has a target model, **Start from target model** in the **Add Entity** dialog shows what the target system requires.

## Step 3 — Preview and Validate

Preview an entity each time you have changed it. Run YAML validation after changes to names, keys or links, and data validation before you export. See [Validation](#7-validation).

## Step 4 — Reconcile Values

Reconcile an entity when its rows may already exist in the target system, for example sites, taxa or methods:

1. Create a reconciliation specification for the entity in the **Reconcile** tab.
2. Click **Find Candidates** to search for matching records.
3. Accept a record, reject the row, or mark it as new. Then click **Save**.
4. Click **Export to Mapping**. Accepted records have no effect on the output before this step.

See [Reconciliation and Mapping](#8-reconciliation-and-mapping) for the details.

## Step 5 — Execute Export

Click **Execute** to process the whole project and write the result to Excel, CSV or a database. See [Execute and Export](#9-execute-and-export).

## Step 6 — Dispatch

Dispatch creates a SEAD Change Request: the SQL files that add your data to SEAD. Use the **Dispatch** tab and work in this order:

1. **Validate** checks the data against the requirements of a Change Request.
2. **Dry run** creates a complete Change Request for inspection, with temporary IDs.
3. **Dispatch** requests permanent IDs and creates the real Change Request.

Only **Dispatch** creates permanent IDs. See [Dry Run](#dry-run) for what a dry run shows and where its files are, and [Dispatch](#10-dispatch) for the full procedure.

# 4. Projects and Workspace

## Projects Page

The **Projects** page lists the projects you have access to. You can search the list and sort it by name, number of entities or last change. The buttons on each row open, copy, validate or delete the project.

A copy includes the project settings, materialized files and reconciliation configuration.

Your access decides what you can do in a project:

| Access   | Allows                                                |
|----------|-------------------------------------------------------|
| Viewer   | Read the project                                      |
| Editor   | Read and change the project                           |
| Executor | Read the project and run **Execute** and **Dispatch** |
| Owner    | All of this, and delete the project                   |

If you need both editing and execution without being an owner, ask your administrator for both.

## Project Workspace

The header shows the number of entities, the validation status and the buttons described under [Header Actions](#header-actions). The line below it shows your editing session and whether others are editing the project.

Messages above the tabs point to problems found when the project was loaded. Correct **Project Load Errors** before you validate or execute. **Load-Time Normalizations Detected** is explained under [What Happens to `_id` Columns](#what-happens-to-_id-columns).

## Workspace Tabs

| Tab          | Purpose                                                                                     |
|--------------|---------------------------------------------------------------------------------------------|
| Entities     | Create, open and delete entities. Search the list or filter it by type                      |
| Graph        | See how entities depend on each other. See [Dependencies Graph](#dependencies-graph)        |
| Reconcile    | Match rows to existing records in the target system                                         |
| Validate     | Run checks and read the results                                                             |
| Dispatch     | Create a SEAD Change Request                                                                |
| Data Sources | Connect shared databases to the project                                                     |
| Metadata     | Edit the description, version, default entity, target model and identity strategy overrides |
| Files        | Upload, replace and delete source files                                                     |
| YAML         | Edit the project file as text, and download documentation of the target model               |

## Manage Source Files

The **Files** tab lists the project's own files and shared files, which are read-only.

- **Add a file:** drag it to the upload area or click **Select Files**.
- **Replace a file:** upload a file with the same name and confirm with **OK**. Entity settings stay as they are. **Cancel** keeps the old file and uploads the new one under another name.
- **Delete a file:** use the delete button beside it. A file that an entity uses cannot be deleted until you change that entity.

A file can be at most 50 MB.

## Global Navigation

| Page            | Purpose                                                         |
|-----------------|-----------------------------------------------------------------|
| Projects        | Create and open projects                                        |
| Data Sources    | Add, test and edit shared database connections                  |
| Schema Explorer | Look at tables, columns and sample rows in a connected database |
| Query Tester    | Try out SQL queries                                             |
| What's New      | Release notes                                                   |
| Context Help    | Short help for the page you are on                              |
| Settings        | Theme, compact mode, and suggestions for foreign keys           |
| Help            | This guide and the other guides                                 |

## Header Actions

| Button  | Purpose                                                          |
|---------|------------------------------------------------------------------|
| Advisor | Ask questions about the project. Shown only when it is turned on |
| Execute | Process the project and write the output                         |
| Backups | See and restore earlier versions of the project                  |
| Refresh | Read the project again from disk                                 |

Save your work with the button in the editor you are using: **Save** in the entity editor, **Save Metadata** in the **Metadata** tab and **Save YAML** in the **YAML** tab.

## Keyboard Shortcuts

| Shortcut       | Action                                                                                                         |
|----------------|----------------------------------------------------------------------------------------------------------------|
| `Ctrl+K`       | Open **Quick Actions** to go to a page or run a command                                                        |
| `Ctrl+H`       | Go to Home                                                                                                     |
| `Ctrl+Shift+C` | Go to Projects                                                                                                 |
| `Ctrl+Shift+P` | Turn **Split View** on or off in the entity editor                                                             |
| `Ctrl+Enter`   | Run the query in **Query Tester**                                                                              |
| `Ctrl+Shift+L` | Open or close the log viewer. Works only if you have permission to read the logs                               |
| `Esc`          | Close a dialog. Some dialogs, such as the entity editor, stay open until you close them with their own buttons |

## Ask the Advisor

The **Advisor** is a chat that answers questions about the open project. Use it when a validation message is
unclear or you doubt that it is right, when you want advice on how to set up or link an entity, or when you do not know how to do something in
Shape Shifter. It can also suggest a change to an entity, which you review and save yourself. You need only read access
to the project to ask. The buttons are shown only when your administrator has turned the Advisor on.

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
- "Is the warning about the link from `sample` to `feature` real, and how many rows does it affect?"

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

### Check Whether a Warning Is Real

A link warning can have a larger cause than it shows, and a message can be wrong. Ask about it before you change the
project, for example:

- "Is the warning about the link from `sample` to `feature` real, and how many rows does it affect?"
- "Why does `sample` lose rows when it is linked to `feature`?"
- "Which check reports this, and what does it compare?", with the message selected

For a question about a link, the Advisor checks all rows of the entity again and examines the warnings about the link. This
can take longer than other answers, and the chat shows which link is being diagnosed. The answer says how many rows were
compared and how many of them have no match.

Sometimes a warning cannot be examined, for example because the entities are too large. The answer then says why. The
warning can still be right.

For a question about a check, the Advisor reads the code that produces the message. If it calls a message a false alarm,
compare its reasons with your data, and report the message to a maintainer of Shape Shifter.

### Ask for a Change

The Advisor can suggest a change to one saved entity. Name the entity and say what you want, for example:

- "Allow rows of `sample` that have no match in `sample_type`."
- "Remove `date_submitted` from the extra columns of `dataset_submission`."

The Advisor checks the change together with the whole project and previews the entity with it. You get a suggestion only
if the change adds no error to these checks and the entity can be previewed. Otherwise the answer says why there is no
suggestion.

Sometimes a check cannot run on the saved project, for example because a file is missing, and the change repairs this. The
Advisor then cannot tell which errors are new. You still get the suggestion, and **Not checked** says so.

A suggestion is shown as a card below the answer:

| Part of the card           | Meaning                                                                                                         |
|----------------------------|-----------------------------------------------------------------------------------------------------------------|
| This removes               | Settings that the saved entity has and the suggestion does not. Check that you want to remove them              |
| Lines with **+** and **-** | What is added to the saved entity and what is removed from it. A changed line is shown as both                  |
| Rows                       | The number of rows in the entity before and with the change                                                     |
| Messages that remain       | Errors and warnings about the entity that you may still have to deal with                                       |
| Not checked                | What the Advisor did not check, such as the data checks and the rows of the entities that use this one          |

To use a suggestion:

1. Select **Open in editor**. The entity editor opens with the change, and a notice names the changed settings.
   Nothing is saved yet.
2. Review the change, and edit it if needed.
3. Select **Save**, or **Close** to leave the entity as it was. You need edit access to the project to save.
4. Run the data checks for the entity in the **Validate** tab. They need the saved entity, so they are never part of a
   suggestion.

The editor saves the entity in its usual way. It can change the order of the settings and write out a default value, such
as `check_functional_dependency: true`, in addition to the suggested change.

If the entity has changed since the suggestion was made, it does not open, and you are told to ask again. This also
happens when you have saved the suggestion and select **Open in editor** once more.

A suggestion cannot:

- add, rename, or delete an entity, or change more than one entity
- change the type, the local identity settings, or the fixed values of an entity
- change the columns or the public ID of a `fixed` entity, or remove the public ID of any entity
- change a materialized entity. Unmaterialize it first

For these changes, ask the Advisor how to make them yourself.

### What the Sources Mean

**Sources** lists what the Advisor looked at to answer that question. Shape Shifter writes the list, not the
language model. It shows what was read, not that the answer is correct.

| Source                                                  | Meaning                                                                                         |
|---------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| Read project overview                                   | The Advisor read the names, types, and dependencies of the entities                             |
| Read `sample`: saved configuration                      | The Advisor read the saved settings of this entity                                              |
| Previewed `sample`: 20 of 134 rows                      | The Advisor saw the columns and the first 20 rows. It does not know what the other rows contain |
| Could not preview `sample`                              | The entity could not be processed, so the Advisor did not see its data                          |
| Checked `sample`: data checks, sample mode              | The check ran while the Advisor was answering, on a sample of the rows                          |
| Checked `sample`: data checks, complete mode            | The check ran on all rows                                                                       |
| Could not check the project: target model checks        | The check did not run, so the project has not passed it. For example, no target model is set    |
| Diagnosed the link from `sample` to `feature`, all rows | The Advisor checked all rows of `sample` and examined the warnings about this link              |
| Could not diagnose the links of `sample`                | The data check did not run, so the Advisor knows nothing about warnings for these links         |
| Read the check `ForeignKeyIntegrityValidator.validate`  | The Advisor read the code of the check that produces a message                                  |
| Read the function `compare_foreign_key_values`          | The Advisor read code that a check uses                                                         |
| Checked a change to `sample`: structural checks, ...    | The Advisor ran these checks on a changed copy of the entity, even if it then suggested nothing |
| Read target entity `sample`                             | The Advisor read what the project's target model requires for this entity                       |
| Read the entity names in the target model               | The Advisor read which entities the target model has, and which of them the project lacks       |
| Could not read the target model                         | The advice is not based on a target model, because none is set or it could not be loaded        |
| Read the user guide: 2. Quick Start > Run Validation    | The Advisor read this section of a guide. You can read the user guide under **Help**            |
| Read the configuration rules                            | The Advisor read short rules about project settings                                             |

A documentation search can list sections that turned out not to be useful for the answer. An answer without sources means
that the Advisor did not look at the project or the documentation again for that question.

### What to Know Before You Ask

- The Advisor sees only the saved version of the project. Save your changes first if you want to ask about them.
- It cannot save anything. It can suggest a change to an entity, and you decide whether to save it.
- It can search this guide, the configuration guide, the target model guide, and the glossary. If it finds no answer
  there, it refers you to **Help**.
- In a preview, it sees at most the first 20 rows of an entity, after all transformations. When it diagnoses a link, it
  sees how many rows are affected and some of their key values. It does not open your source files.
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

## Concurrent Editing

Several people can work in the same project. The line below the header warns you when others have it open.

If someone else has changed the same entity before you, your save is refused. The same happens in the **YAML** tab when the file has changed since you opened it, also when you saved an entity yourself in the meantime. To continue:

1. Copy or note the changes you have not saved.
2. Load the current version: click **Refresh** in the project header, or **Reload** in the **YAML** tab.
3. Make your changes again and save.

Metadata and data sources are saved without this check. If two people change them at the same time, the last save wins.

# 5. Working with Entities

## What Is an Entity?

An entity describes one table: where its rows come from, which columns it has, what identifies a row, and how it links to other entities. For example, a `sample` entity can read a sheet in an Excel file, use the sample code as its key and link each row to a `site`.

Every entity has three kinds of identifiers:

| Field             | What it is for                                                                              |
|-------------------|---------------------------------------------------------------------------------------------|
| **System ID**     | Row number created by Shape Shifter and used in links. It applies only inside the project   |
| **Business Keys** | The source columns that identify a row, such as a site code. Used to match and check rows   |
| **Public ID**     | Name of the ID column in the target system, such as `site_id`. The name must end with `_id` |

The public ID column holds the target system's IDs once rows have been reconciled or the source supplies them.

## Add an Entity

1. In the **Entities** tab, click **Add Entity**.
2. If the project has a target model, you can choose a target entity under **Start from target model**. The dialog then shows the keys, columns and links it requires.
3. Enter the name and select the type. [Entity Types](#6-entity-types) explains the choices.
4. Fill in the source, **Public ID**, **Business Keys** and **Columns**. For an SQL entity, **Use detected columns** copies the column names from the query.
5. Click **Save**. The other tabs and the preview become available.
6. Add links, filters and other changes on their tabs, and check the preview after each one.

To create an entity from a database table instead, open the project's **Data Sources** tab, click **Connect Data Source**, and then use the **Create Entity from Table** icon on the source. Review the keys and columns it suggests before you save.

To rename an entity, open it and change its name. This is refused while other entities refer to it, and the message lists them. An entity with an entry in the mapping file cannot be renamed either; see [How Mappings Are Stored](#how-mappings-are-stored).

## Entity Editor Modes

| Mode         | Purpose                               |
|--------------|---------------------------------------|
| Form Only    | Edit with the full width of the page  |
| Split View   | Edit with the preview beside the form |
| Preview Only | Look at the resulting rows            |

## Entity Editor Tabs

| Tab           | Purpose                                                                                        |
|---------------|------------------------------------------------------------------------------------------------|
| Basic         | Source, identifiers, columns, dependencies, and removal of duplicate or empty rows             |
| Branches      | The entities that a merged entity combines. Shown only for [merged entities](#merged-entities) |
| Foreign Keys  | Links to other entities. See [Foreign Keys](#foreign-keys)                                     |
| Filters       | Keep or remove rows                                                                            |
| Unnest        | Turn columns into rows                                                                         |
| Append        | Add rows from another source. Not available for merged entities                                |
| Extra Columns | Add constant, copied or calculated columns                                                     |
| Replace       | Change values in a column                                                                      |
| YAML          | Edit the entity's settings as text                                                             |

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

| To                            | Query expression                                            |
|-------------------------------|-------------------------------------------------------------|
| Exclude one value             | `status != 'rejected'`                                      |
| Exclude several values        | `site_code not in ['TEST', 'DUMMY']`                        |
| Keep values containing a text | `sample_name.str.contains('oak', case=False, na=False)`     |
| Exclude values containing it  | `not sample_name.str.contains('oak', case=False, na=False)` |
| Keep values starting with     | `site_code.str.startswith('SE', na=False)`                  |
| Remove rows without a value   | `sample_name.notna()`                                       |
| Keep a numeric range          | `depth >= 0 and depth <= 100`                               |
| Use a column name with spaces | `` `Sample Name`.notna() ``                                 |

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

The full filter reference is in the [Configuration Guide](CONFIGURATION_GUIDE.md#data-filters).

## Remove Duplicate or Empty Rows

Both settings are on the **Basic** tab:

- **Drop Duplicates** keeps one row for each combination of values in the **Deduplication Columns**. **Check Functional Dependency** reports when rows that are treated as duplicates differ in other columns.
- **Drop Empty Rows** removes rows without values. To look at some columns only, select them in **Columns to Check for Empty Values**. A row is then removed when all of those are empty.

## Reshape Data with Unnest

Use the **Unnest** tab when the source has one column per measurement and you need one row per measurement.

1. Turn on **Enable Unnest**.
2. Under **ID Variables**, select the columns to repeat on every new row, such as the sample code.
3. Under **Value Variables**, select the columns to turn into rows. If you leave this empty, every column that is not an ID variable is used.
4. Name the two new columns in **Variable Name Column** and **Value Name Column**.

With `site_id` as the ID variable and `KoordX`, `KoordY` and `KoordZ` as value variables, one row becomes three:

| site_id | coordinate_type | coordinate_value |
|---------|-----------------|------------------|
| 1       | KoordX          | 100              |
| 1       | KoordY          | 200              |
| 1       | KoordZ          | 50               |

The value-variable columns are not in the result. To keep one of them, first make a copy under **Extra Columns** and add the copy to **ID Variables**. Do not add the original to **ID Variables**, because it is then no longer turned into rows.

The `unnest` settings are described in the [Configuration Guide](CONFIGURATION_GUIDE.md#unnest).

## Add Calculated Columns

The **Extra Columns** tab adds columns that the source does not have:

| To                             | Enter                                                       |
|--------------------------------|-------------------------------------------------------------|
| Copy a column                  | The column name                                             |
| Use the same value in all rows | The value                                                   |
| Combine columns                | Text with column names in braces, such as `{site} {trench}` |
| Calculate a value              | A formula that starts with `=`                              |
| Leave the column empty         | Nothing                                                     |

If the source has the target system's ID under another name, add an extra column with the public ID's name and copy the source column into it.

To enter text that starts with an equals sign, type `==`. The available functions are listed under [`extra_columns`](CONFIGURATION_GUIDE.md#extra_columns) in the Configuration Guide.

## Replace Values

The **Replace** tab changes values in a column, for example to correct spellings or to turn codes into names. Add a rule, select the column and how to compare, and enter the new value. Rules can match whole values, parts of values, lists or regular expressions, and **Not** reverses a match. They run from top to bottom, so a later rule sees the result of an earlier one.

## Append Rows

The **Append** tab adds rows from fixed values, an SQL query or another entity below the entity's own rows. Columns are matched by name or by position. Match by position only when the columns are in the same order in both sources.

## Preview While Editing

The preview shows the entity's rows after its filters, links and other settings have been applied. It is available once the entity has been saved for the first time, and then includes changes in the form that you have not saved. Other entities are read as they were last saved.

Use **Rows** to choose how many rows to show, and **Refresh** to run it again. **Auto-refresh** is off at first.

Check these after each change:

- The number of rows. An unexpected increase often comes from a link that matches several rows, and a decrease from a filter or an inner join.
- The link columns. Empty values mean that no matching row was found.

# 6. Entity Types

## Overview

| Type in the editor    | In YAML    | Use it for                                                           |
|-----------------------|------------|----------------------------------------------------------------------|
| Data (Derived)        | `entity`   | A table made from the rows of another entity                         |
| SQL Query             | `sql`      | A query on a connected database, or on other entities in the project |
| Fixed Values          | `fixed`    | Short lists that you type or paste                                   |
| CSV File              | `csv`      | A text file. Select the delimiter that it uses                       |
| Excel File (Pandas)   | `xlsx`     | A whole sheet in an Excel file                                       |
| Excel File (OpenPyXL) | `openpyxl` | A range of cells in a sheet, such as `A3:F200`                       |
| Merged (Multi-Branch) | `merged`   | One table made from several entities                                 |

To query other entities in the project with SQL, use `@internal` as the data source and list the entities under **Depends On**. See [DuckDB Internal Workspace](CONFIGURATION_GUIDE.md#duckdb-internal-workspace).

For a lookup table (a *classifier* in the target model), use **Fixed Values** or **SQL Query**.

## Fixed Entities

### Edit a Fixed Entity

1. Open the entity.
2. Type values in the grid, paste a block of cells from a spreadsheet, or use **Add Row** and **Delete Selected**. **Undo** (`Ctrl+Z`) and **Redo** (`Ctrl+Y`) cover the last 50 edits.
3. Correct the problems listed above the grid.
4. Click **Save**, then run validation.

### Fixed Row Order and Business Keys

The grid shows `system_id` first, then the public ID column, then the other columns in the configured order. A business key must be one of these columns. Selecting a key does not add a column, and validation reports a key that matches none.

If the values are stored in a separate file, the entity has the **External Data Storage** badge and you edit it in the same way. If the columns in the file do not match the entity's columns, the editor shows an error and you cannot save until it is corrected.

### What Happens to `_id` Columns

Columns whose names end with `_id` hold whole numbers. If you paste `"53"` as text, it is changed to `53`.

The project page shows **Load-Time Normalizations Detected** when such values were converted while the project was loaded. The project file still has the old values. They are replaced the next time you open and save the entity named in the message. You can ignore the message until then.

### When to Use `column_types`

Columns ending with `_id` are whole numbers and all other columns are text. To make a column a number, a true/false value or a date, select the type in the column's header in the grid. This is stored as [`column_types`](CONFIGURATION_GUIDE.md#column_types).

### Partial Saves and Mapping Retry

If you change an ID or a business key in a fixed entity, its entries in the [mapping file](#how-mappings-are-stored) are updated too. The rows can be saved even though that update fails. The editor then shows **Rows saved; mapping changes pending**, and **Save & Close** keeps the dialog open.

1. Click **Retry mapping**. Only the mapping is updated; the rows are not saved again.
2. If the retry reports a conflict, check the rows and links for the listed keys. Correct them and retry, or reload the entity.

The pending update is forgotten when you close the editor. A retry does not change rows or links for other keys.

## Merged Entities

### When to Use Merged Entities

Use a merged entity when several entities describe the same kind of thing but have different columns, and the target system has one table for them. An example is one `analysis_entity` table for both dendrochronology and ceramics.

### Create a Merged Entity

1. Create each source entity and check it on its own.
2. Add an entity with the type **Merged (Multi-Branch)**.
3. Add a branch for each source entity on the **Branches** tab.
4. Save, and check the preview.

The result has all rows from all branches, with new `system_id` values. A column named after the entity, such as `analysis_entity_branch`, shows which branch each row comes from. Each branch also gets a link column to its source entity, which is empty for rows from other branches.

### Debugging Merged Entities

Switch the preview from **Merged result** to **Branch source rows** and select a branch to see its rows before they are combined. If they are wrong there too, correct the source entity.

# 7. Validation

## Validation Workflow

Run the checks in this order, because errors in the settings often cause errors in the data:

1. **Run YAML Validation** after each change to names, keys, links or sources.
2. **Run Data Validation** before you execute or dispatch.
3. **Check Conformance** if the project has a target model.

## Validation Types

### YAML Validation

Checks the settings without reading any data: required fields, references between entities, and circular dependencies.

### Data Validation

Processes the project and checks the resulting rows. Select **Options** to limit the run to some entities, to choose between complete data and a sample, or to turn these checks off:

| Check                  | Reports                                         |
|------------------------|-------------------------------------------------|
| Column Exists          | Configured columns that are missing in the data |
| Natural Key Uniqueness | Rows with the same business key                 |
| Warn on Empty Results  | Entities without rows                           |

Links between entities are always checked.

**Complete** is the default. **Sample** reads a limited number of rows per entity and is useful for a quick check of large data. **Sample Size** sets the number, from 10 to 10,000; the default is 1,000. It can report links as broken only because the related row is not in the sample, so run a complete check before you act on its link errors and before you export.

### Conformance Validation

Compares the entities in the project with the target model and reports missing entities, columns and links, and names that break the rules. It looks at the settings, not at the rows. See the [Target Model Guide](TARGET_MODEL_GUIDE.md#conformance-validation).

## Reading Validation Results

The results are shown on several tabs: all issues, errors, warnings, by category and by entity. Select a message to see the full text and a suggestion. Depending on the message you can also:

- click the entity name to open it in the editor
- use **Open column settings** to go to the columns that the message is about
- use **Troubleshoot link** to examine a link (see below)
- use **Ask the Advisor** to have the message explained

**Copy** copies the results, for example to send them to a colleague.

## Troubleshooting a Link

Warnings about links or unexpected row counts can have a **Troubleshoot link** button. It opens a dialog that shows which rows cause the warning. Nothing you do in the dialog changes the project.

1. Look at the rows that have no match or several matches.
2. To test another setup, change the key columns, the join type or the handling of missing keys, and click **Run trial**. Switch between **Configured link** and **Last trial** to compare.
3. Click **Reset to configured link** to start again.
4. When a trial gives the right result, close the dialog and make the same change on the entity's **Foreign Keys** tab.

The dialog uses data read when you opened it. After 15 minutes the next trial reads the data again, and you have to run the trial once more. If the data has changed since the validation, the dialog may report that the warning no longer occurs.

The button is not available for results from a sample. Run a complete data validation first.

If you do not know what a link warning means or what to change, select **Ask the Advisor** for the message. The Advisor
examines the same warning and explains it. See [Check Whether a Warning Is Real](#check-whether-a-warning-is-real).

# 8. Reconciliation and Mapping

## What Is Reconciliation?

Reconciliation finds out which of your rows already exist in the target system. For example, your site "Ageröd" may already have an ID in SEAD. You search for matching records, decide row by row, and export the decisions so that the IDs are used in the output.

The [Reconciliation Guide](other/RECONCILIATION_GUIDE.md) covers the same work in more detail, including spelling variants, older decisions and error messages.

## Reconcile Tab Areas

| Area               | Purpose                                |
|--------------------|----------------------------------------|
| Configuration      | Create and edit specifications         |
| YAML               | Edit the specifications as text        |
| Reconcile & Review | Search for matches and decide each row |

The tab shows **Online** when the reconciliation service can be reached.

## Create a Reconciliation Specification

A specification says which entity and column to match, and what kind of record to search for. You need one for each combination of entity and search field.

1. Open the **Reconcile** tab and then **Configuration**. Click **Add Specification**.
2. Select the **Entity** to match.
3. Select the **Search Field**: the column with the text to search for, such as the site name.
4. Select the **Source Type**:

   | Source Type    | Rows used                                                                 |
   |----------------|---------------------------------------------------------------------------|
   | Entity         | The entity's own rows. This is the default                                |
   | Another Entity | Rows from another entity in the project, for example a cleaned-up version |
   | SQL Query      | Rows from an SQL query. The columns are not checked                       |

5. Select the **Remote Type**, the kind of record to search for. A type marked `(unsupported)` or `(cannot be verified)` cannot be used.
6. Under **Property Mappings**, select the columns that give the service more to compare, such as coordinates or a national site number. If the type has the property `source_language`, you can map it to a column with language codes such as `sv`, and the service translates the search text.
7. Change the **Review Threshold** if needed. It marks rows with low scores. The **Auto-accept Threshold** does not accept anything; you always decide yourself.
8. Click **Save**.

### Edit or Remove a Specification

You cannot change the entity or the search field of a specification. Delete it and create a new one instead.

Deleting a specification also removes the links and approvals for new rows that were exported from it. Manual links, and links from other specifications, are kept.

### Check the Specification Status

The icon on each specification shows whether its entity, columns and remote type are valid. Point at it to read the details. Green means no problems, yellow a warning such as a missing remote type, and red an error that you must correct before matching.

## Reconciliation Workflow

1. Click **Reconcile & Review** on the specification.
2. Click **Find Candidates**. Shape Shifter searches for each row and shows the best scores. It never accepts a match for you.
3. Select a row. The pane beside the grid shows the row and the records found.
4. Decide the row:
   - **Accept** uses the record selected on the **Candidates**, **Search** or **Browse** tab.
   - **New…** says that the target system does not have the record and that it should be added. You can edit the values to insert.
   - **Reject** says that none of the records is right.
   - **Skip** moves on without a decision.
5. Click **Save**. Until then your decisions are kept only in your browser.
6. Click **Export to Mapping**. Accepted and new rows take effect in the output only after the export.

The export checks that every accepted record still exists in SEAD. If one does not, nothing is exported. If the service cannot be reached, nothing is changed either; try again later. An export with only new rows works without the service.

You can run **Find Candidates** again at any time. Decisions are stored by business key and are kept. Rows with a missing or repeated business key cannot be decided until you correct the data.

To change a row after it has been exported, change the decision, save and export again.

### Understand the Review Grid

The **To review** filter is on when you open the grid. It hides rows that are saved as accepted or rejected. Select **All** to see every row.

| Column        | Meaning                                                                                                                                       |
|---------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| Review status | An icon for Proposed (records found, not decided), Accepted, Rejected or New. Other rows are unresolved, need attention or cannot be reviewed |
| Search label  | The text that is searched for                                                                                                                 |
| Business key  | The key that the decision is stored under                                                                                                     |
| Selected ID   | The ID you have accepted. Not used in the output until you export it                                                                          |
| Score         | The best score among the records found                                                                                                        |
| Active ID     | The ID used in the output now. Point at its icon to see where it comes from                                                                   |
| Row errors    | Shown only when a row has a problem                                                                                                           |

Columns used for matching are shown as well.

### Use the Review Controls

| Control                   | What it does                                                                                                     |
|---------------------------|------------------------------------------------------------------------------------------------------------------|
| Info                      | Compares the row with the selected record, or with the one already accepted                                      |
| Candidates                | Lists the records found by **Find Candidates**                                                                   |
| Search                    | Searches by text, or by ID with `id: 1234`                                                                       |
| Browse                    | Lists all records of the type                                                                                    |
| Notes                     | Stores a comment with the decision                                                                               |
| Clear staged              | Removes a decision that you have not saved                                                                       |
| Discard                   | Removes all decisions that you have not saved                                                                    |
| Group under…              | Lets several rows share one decision. See below                                                                  |
| Add Manual Link           | Links a business key to an ID that you already know. It is saved at once, and the ID is not checked against SEAD |
| More → Remove saved data… | Clears the saved decision, deletes the exported link, or both. It takes effect at once                           |

If the service does not support record search, **Browse** is off and **Search** shows up to ten suggestions. The pane says why.

If one row in a save has changed in the source or has an error, no decisions are saved. The message names the row. Correct it, or use **Clear staged** on it, and save again.

Keyboard shortcuts: `Alt+Right` and `Alt+Left` go to the next and previous row, `Alt+Down` skips, `Alt+Enter` accepts the selected record, and `Alt+Backspace` opens **New…**.

### Group Spelling Variants

When several rows mean the same thing, such as "Posthole" and "Post hole", you can decide them together. This is available for entities that the target model defines as classifiers.

1. Select the rows with their checkboxes and click **Group under…**.
2. Choose the row that the others should follow.
3. Decide that row, then **Save** and **Export to Mapping**.

Use **Ungroup** to take a row out. The rules are in [Group Rows](other/RECONCILIATION_GUIDE.md#36-group-rows).

## How Mappings Are Stored

Three files or folders in the project folder hold the results:

| File                              | Contents                                                                           |
|-----------------------------------|------------------------------------------------------------------------------------|
| `shapeshifter.reconciliation.yml` | Specifications and your saved decisions                                            |
| `shapeshifter.mapping.yml`        | Exported and manual links, and approvals of new rows. This is what the output uses |
| `.cache/candidates/`              | Search results. They can be deleted and searched for again                         |

Some messages call the mapping file the *mapping sidecar*.

An entity that has an entry in the mapping file cannot be renamed, even if the entry has no links. Ask a project maintainer to move or remove the entry first.

## Mapping Precedence

A link in the mapping file replaces the ID that the row already has. Manual links are used first, then links from reconciliation, then imported links. Draft links are not used. Rows without a link keep the ID from the source.

## Materialized Entity Edits

If you edit the public ID of a row in a [materialized entity](#materialized-entities), the link in the mapping file is updated when you save, and a link is added for a new ID. Saving rows that you have not changed keeps their links, including a manual link to another ID. Because a manual link is used before the ID in the row, the output can then have a different ID than the grid shows.

## Use a Project Identity Override

Some projects already have trusted SEAD IDs for their existing rows, and the remaining rows are simply new. With an identity override you do not have to review each new row: a row with an ID refers to that record, and a row without one gets its ID from SIMS, the SEAD identity service. SIMS may find that the record already exists and return its ID instead of a new one.

1. Open the **Metadata** tab. The project must have a saved target model.
2. Under **Identity strategy overrides**, choose the entity and click **Add**. The strategy is filled in for you.
3. Click **Save Metadata** and run validation.

The list has only entities that are normally reconciled. Every row needs a complete and unique business key, also the rows that have an ID.

Saving is refused if the entity has approvals for new rows, aliases in the mapping file, or groups without an accepted record. Remove these first. The rules are in the [Configuration Guide](CONFIGURATION_GUIDE.md#metadata-section).

# 9. Execute and Export

## What Execute Does

**Execute** processes the whole saved project and writes the resulting tables to files or to a database. It does not send anything to SEAD; that is what [Dispatch](#10-dispatch) is for.

## Run an Export

1. Save your changes and run a complete data validation.
2. Click **Execute** in the project header.
3. Select the format and name, and check the options.
4. Run it, and click **Download result file** when it has finished.

Output files are also stored in the project's `outputs/` folder, with the date and time in the name.

## Common Output Types

| Output                | Key        | Result                                                                                               |
|-----------------------|------------|------------------------------------------------------------------------------------------------------|
| ZIP with CSV files    | `zipcsv`   | One file to download, with a CSV file for each entity                                                |
| Excel                 | `xlsx`     | One workbook with a sheet for each entity                                                            |
| Excel with formatting | `openpyxl` | The same, with coloured columns                                                                      |
| Folder with CSV files | `csv`      | Stays on the server and cannot be downloaded from the dialog                                         |
| Database              | `db`       | **Replaces** tables that have the same names as the entities. Needs database settings in the project |

## Execution Options

| Option                          | Default | Purpose                                                                                              |
|---------------------------------|---------|------------------------------------------------------------------------------------------------------|
| Run validation before execution | On      | Checks the project settings first and stops if they have errors. It does not replace data validation |
| Apply translations              | Off     | Changes column names with the translations configured in the project                                 |
| Drop foreign key columns        | Off     | Leaves the link columns out of the output                                                            |

If the project defines [output expectations](CONFIGURATION_GUIDE.md#output-expectations), such as an expected number of sites, and the result does not meet them, no output is written. The dialog lists what differs.

# 10. Dispatch

## Execute vs. Dispatch

| Action       | Where                  | Result                                                                   |
|--------------|------------------------|--------------------------------------------------------------------------|
| **Execute**  | Project header         | Excel, CSV or database tables for you to use                             |
| **Dispatch** | Project → **Dispatch** | A SEAD Change Request: SQL files that add the data to SEAD when deployed |

Dispatch uses the saved project directly. You do not need to run Execute first. Both need **Execute** access to the project.

## Create a SEAD Change Request

1. Check that the project meets the [requirements](#sead-change-request-requirements).
2. Open the **Dispatch** tab and select **SEAD Change Request** as the workflow.
3. Fill in the form. Point at a field to see what it is for.
   - **Submission Name** identifies the submission. Use a new name for each new delivery.
   - **Dispatch Timestamp** has the form `YYYY-MM-DD HH:MM:SS`, for example `2026-12-21 14:30:00`. Keep the same value when you rerun a submission.
   - **Deploy Output** decides how the SQL is written. See [Choose a Deploy Output](#choose-a-deploy-output).
4. Click **Validate** and correct the errors. Errors are grouped by entity, and errors that differ only in the row number are shown once. Validate creates no IDs in SIMS, the SEAD identity service.
5. Click **Dry run** and inspect the result.
6. Click **Dispatch**. The result shows where the files are.

The Change Request is not part of SEAD until someone deploys it.

### Dry Run

A dry run creates the complete Change Request without contacting SIMS. Use it to inspect the SQL before permanent IDs are created, to see how many new records each entity would get, or to prepare a project whose entity types are not yet enabled in SIMS.

The result shows the number of new records for each entity, the checks that were not made, and the folder with the files. The folder is `output/dry-runs/` in the project folder on the server. Ask your administrator if you cannot open it.

- Dispatch can still fail after a successful dry run, because SIMS can reject the data.
- Records that SIMS knows from an earlier delivery are also counted as new, unless they have an approved ID.
- New records have temporary negative IDs, so the Change Request from a dry run cannot be deployed.

### If Dispatch Fails

Nothing is published when Dispatch fails. What to do depends on how far it came:

- **Before the IDs were confirmed:** the requested IDs are rejected in SIMS. Correct the error and run **Dispatch** again.
- **After the IDs were confirmed:** the IDs stay in SIMS. Run **Dispatch** again for the same submission, and the same rows get the same IDs.
- **The message says that a Binding Set could not be rejected:** a Binding Set is the group of IDs requested in one run. Ask your administrator to reject the one named in the message before you run Dispatch again.

The result shows a SIMS scope and a run ID. Include both when you report a problem.

### Choose a Deploy Output

| Deploy Output                           | Use it when                                                                                                                                           |
|-----------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Inline SQL Insert Package** (default) | All new rows get their IDs from SIMS or the source                                                                                                    |
| **COPY CSV Bundle**                     | The same, but the data is in CSV files beside the SQL                                                                                                 |
| **Inline Staging SQL Package**          | The delivery adds rows that get their IDs from the database, such as `analysis_entity` or `abundance`. The other two stop with an error for such rows |

**Inline Staging SQL Package** must be set up by your administrator. It cannot add new `value_type` rows.

## SEAD Change Request Requirements

1. **A registered provider and schema** in the **Metadata** tab.
2. **A `data_provider` entity** of the type **Fixed Values**, with the public ID `data_provider_id`, the business key `data_provider_code` and exactly one row. The ID and code must match a data provider that exists in SEAD.
3. **Business keys for every entity that gets IDs from SIMS.** They must be filled in and unique in the delivery.
4. **A connection to the target database**, which your administrator sets up.

Do not create entities named `submission` or `submission_state` when the target model has a `submission` entity. Dispatch creates those tables itself and refuses a project that has them.

**Projects with the same provider and schema must use the same business keys, in the same order.** SIMS stores the keys the first time and refuses a run with other keys. Change the keys back, or ask your administrator for a new provider schema if the new keys are right. Administrators find the procedure under [Provider-Scope Key Contract Conflicts](OPERATIONS.md#provider-scope-key-contract-conflicts).

**Entities and columns that the target model does not have** are left out of the Change Request, so you can keep helper tables and columns in the project. Validate lists them in warnings. Read the list, because a misspelled name ends up there too. The run stops if nothing except `data_provider` is in the target model.

**Rows that only refer to an existing SEAD record** do not need values in the required columns. New rows and changed records do.

# 11. Advanced Features

## Dependencies Graph

The **Graph** tab shows the entities and how they depend on each other. Use it to understand an unfamiliar project, to find a circular dependency (shown as an alert), or to keep track of what is left to do.

- **Click** an entity to see its YAML and notes.
- **Double-click** it to open the editor, or **Ctrl+double-click** to open the editor's YAML tab.
- **Right-click** it to preview, duplicate or delete it, to write a note, or to mark it as done, ongoing or ignored.

The toolbar has filters for task status, several layouts, colours by type or status, and a choice of what to show. With the **Custom** layout you can drag the entities and save their positions. The graph can also be exported as a PNG image.

## Schema Explorer

Use **Schema Explorer** to find table and column names before you create an SQL entity. Select a data source and a table to see its columns, keys and some rows. It works with PostgreSQL, MS Access and SQLite.

## Query Tester

Use **Query Tester** to try an SQL query before you put it in an entity. Select a data source, write the query and press `Ctrl+Enter`. Only `SELECT` queries are allowed. The result has at most 10,000 rows, and a query that takes more than 30 seconds is stopped.

## Backups

Each time the project file is saved, the previous version is stored as a backup.

1. Click **Backups** in the project header.
2. Click the version you want. **It is restored at once, without a question.** The current version is backed up first, so you can go back.

A backup contains only the project file. Restoring does not change source files, reconciliation decisions or the mapping file.

## Materialized Entities

Materializing an entity runs it once and stores the rows, so that it becomes a fixed entity. Use it when:

- you want rows that stay the same while you reconcile them
- the source is slow, or will not be available later
- you need to edit rows by hand that came from a query or a file

To do it, open the entity and click **Materialize**. All entities that it depends on must be fixed or materialized first.

A materialized entity has the **Materialized** badge. **It no longer follows its source**: changes in the file or database are not seen until you click **Unmaterialize**, which brings back the original settings. If other materialized entities depend on it, you are asked whether to unmaterialize them too. The stored rows stay in the project's `materialized/` folder, including edits you have made.

## Foreign Keys

Use a foreign key to link two entities. It links each row in one entity to a row in the other, for example each sample to its site.

1. Open the entity that should have the link, such as `sample`, and go to the **Foreign Keys** tab.
2. Add a foreign key and select the **Target Entity**, such as `site`.
3. Select the **Local Keys** in this entity and the **Remote Keys** in the target. They are paired by position: the first with the first, the second with the second. Check the **Key Pair Preview**.
4. Select the **Join Type**. `left` keeps rows without a match and `inner` removes them.
5. Click **Test Join** to see how many rows match. It tests the key and join settings in the form against the saved data of both entities, and saves nothing.
6. Click **Save**.

The entity gets a column with the target's public ID name, such as `site_id`. It holds the target row's `system_id`, not a SEAD ID. The right ID is filled in when you dispatch.

**Constraints** let you say what you expect, such as that many samples belong to one site or that every sample must have a site. Validation then reports rows that do not fit. See [Foreign Key Constraints](CONFIGURATION_GUIDE.md#foreign-key-constraints).

**Smart Suggestions** proposes links based on column names. You can turn it on or off in **Settings**.

## Direct Target IDs

Use **Direct target IDs** on the **Basic** tab when the source already has the SEAD ID of a related record, for example a `method_id`. Select the relationships that this applies to, and make sure that the entity has the ID column. Validation reports a missing column, and **Open column settings** in the message takes you to the setting.

The ID is used as it is when you dispatch. No link to another entity is created in the project. A relationship that already has a foreign key cannot be selected until you remove the foreign key.

The setting is shown only when the project has a target model with direct links for the entity. Values listed under **Preserved value sources** cannot be changed here; use the YAML tab. The rules are under [`foreign_key_value_sources`](CONFIGURATION_GUIDE.md#foreign_key_value_sources).

# 12. YAML Editing

Everything in the forms is stored as YAML text. Edit the text when you need to change many things at once, or to use settings that the forms do not have. The [Configuration Guide](CONFIGURATION_GUIDE.md) describes every field.

| To edit                        | Go to                                                                              |
|--------------------------------|------------------------------------------------------------------------------------|
| One entity                     | The entity's **YAML** tab                                                          |
| The whole project              | The project's **YAML** tab                                                         |
| The project's own target model | **Target Model** in the project's **YAML** tab. Shared target models are read-only |
| Reconciliation specifications  | The **Reconcile** tab, then **YAML**                                               |

The editor marks syntax errors while you type. **Save YAML** stores the project file and runs validation. **Reload** reads the file again, without your unsaved changes.

**Download Docs** in the **YAML** tab gives you a description of the target model as HTML, Markdown or Excel.

# 13. Troubleshooting

## Project Will Not Save

- **The message says that the project was modified by another user:** see [Concurrent Editing](#concurrent-editing).
- **The message is about the YAML:** correct the line it names. Wrong indentation is a common cause.
- **The save button is disabled:** nothing has changed, or a required field is empty or invalid.

## Entity Preview Shows No Data

1. Check the source: file, sheet and cell range, or data source and query. Test a query in **Query Tester**.
2. Remove the filters one at a time. You do not have to save between the previews.
3. Look for an inner join under **Foreign Keys**. It removes rows without a match.
4. Preview the entities that this one depends on.

## Validation Fails

Correct the errors from **Run YAML Validation** first, then run data validation again. One wrong setting can cause many errors in the data.

## Error Includes a Correlation ID

The `Correlation ID` helps your administrator find the error in the server logs. Send the full message, what you were doing, and when it happened.

## Change Request Stops Because a Link Is Missing

A change request stops before it writes any output when a submitted row has no usable link to a related record. A typical example is a new location row with no location type.

Shape Shifter links a row to a related record in two steps. It looks the related record up among the rows in your submission, and it writes the target system's ID for that record into the link column. The link fails when either step has nothing to work with.

The message wording is technical. Use it to identify the cause and who can resolve it:

| If the message mentions                                | The cause is                                                                        | Resolved by                            |
|--------------------------------------------------------|-------------------------------------------------------------------------------------|----------------------------------------|
| a missing link column, or a missing link               | The project does not connect the two entities, so the link column is never produced | The project owner                      |
| a missing value                                        | A cell in the source data is empty                                                  | The data provider                      |
| a value that is unresolved, or that could not be found | The value does not match any row in the related data                                | The data provider                      |
| a related entity that could not be found               | The related data was not part of this submission                                    | The project owner or the data provider |

To resolve it:

1. Read the entity, column, and related entity names in the message. They name the link that failed.
2. Check that the related rows are present in the submission.
3. Check that the link values are filled in and spelled the same way as the related rows.
4. If the link column is missing from the submission entirely, ask the project owner to connect the two entities.
5. Re-run validation after fixing the source data. Correcting values does not need a project change.

Some submissions do not need link values at all. When every row matches a record that already exists in the target system, Shape Shifter inserts nothing and does not require the link. This is why the same project can report a link error for one submission and accept another.

For the rule that decides when a link is required, see [TARGET_MODEL_GUIDE.md](TARGET_MODEL_GUIDE.md).

## Execute Succeeds but Output Looks Wrong

| Problem                       | Check                                                                             |
|-------------------------------|-----------------------------------------------------------------------------------|
| Too many rows                 | Foreign keys that match several rows. Use **Test Join** or **Troubleshoot link**  |
| Too few rows                  | Filters, inner joins and **Drop Duplicates**                                      |
| A filter has no effect        | A filter that fails is skipped. See [Check the Result](#check-the-result)         |
| IDs are missing               | Whether the decisions were exported with **Export to Mapping**                    |
| Old values                    | Whether the entity is materialized                                                |
| Unexpected or missing columns | **Apply translations** and **Drop foreign key columns** in the **Execute** dialog |

## Need to Undo Changes?

Restore an earlier version with [Backups](#backups).

# 14. FAQ

## Should I use Graph or Entities to edit?

Both open the same editor. **Entities** is quicker when you know which entity you want. **Graph** shows what else is affected.

## Why is `system_id` read-only?

Other entities use it to link to the row, so changing it would break the links. It is not an ID in SEAD.

## Why is the SEAD ID I accepted not in the output?

An accepted record is used only after **Export to Mapping**. See [Reconciliation Workflow](#reconciliation-workflow).

## What does the Materialized badge mean?

The entity uses stored rows and does not read its source. See [Materialized Entities](#materialized-entities).

## What does the External badge mean?

The values of the entity are stored in a separate file instead of in the project file. You edit them in the same way.

## Can I paste spreadsheet data into a fixed entity?

Yes. Select a cell in the grid and paste. See [Edit a Fixed Entity](#edit-a-fixed-entity).

## Where do I upload source files?

In the project's **Files** tab. See [Manage Source Files](#manage-source-files).

## Where do shared database connections come from?

Someone with permission to manage shared sources adds them on the **Data Sources** page. You then connect them to your project in the project's **Data Sources** tab.

# 15. Additional Documentation

| Document                                              | Read it for                                          |
|-------------------------------------------------------|------------------------------------------------------|
| [Configuration Guide](CONFIGURATION_GUIDE.md)         | All YAML settings, with examples                     |
| [Reconciliation Guide](other/RECONCILIATION_GUIDE.md) | Matching, grouping, export and reconciliation errors |
| [Target Model Guide](TARGET_MODEL_GUIDE.md)           | Target models and conformance                        |
| [Glossary](GLOSSARY.md)                               | Terms                                                |
| [Changelog](../CHANGELOG.md)                          | All changes in each version                          |

**What's New** in the sidebar describes the most important changes in each release. Developers and administrators should start with [DEVELOPMENT.md](DEVELOPMENT.md) and [OPERATIONS.md](OPERATIONS.md).
