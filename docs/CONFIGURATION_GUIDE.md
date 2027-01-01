# Shape Shifter Configuration Guide

This is the reference for `shapeshifter.yml`, the file that describes a Shape Shifter project, and for the expectations file beside it. It says what each setting does, what happens when it is left out, and which mistakes stop a run.

Other guides cover the rest:

| For | Read |
|---|---|
| Working in the editor, step by step | [User Guide](USER_GUIDE.md) |
| Writing or choosing a target model | [Target Model Guide](TARGET_MODEL_GUIDE.md) |
| Bringing an older project up to date | [Upgrade a project configuration](PROJECT_CONFIGURATION_UPGRADE_GUIDE.md) |
| Ingester settings under `options.ingesters` | [Ingester Configuration](other/INGESTER_CONFIGURATION.md) |
| Passwords, server settings and allowed variables | [Operations Guide](OPERATIONS.md) |
| Adding loaders, filters, formula functions or validation rules | [Developer Guide](DEVELOPMENT.md) |

## Project File Structure

A project file has three sections:

| Section | Required | Contents |
|---|---|---|
| `metadata` | Yes | What the project is. `metadata.type` must be `shapeshifter-project` |
| `entities` | Yes | One entry for each table. The entry's name is the table's name |
| `options` | No | Database connections and settings that apply to the whole project |

This project reads sites from a CSV file and links each site to a location:

```yaml
metadata:
  type: shapeshifter-project
  name: field-survey

entities:
  location:
    type: fixed
    public_id: location_id
    keys: [location_name]
    columns: [location_name]
    values:
      - [Norway]
      - [Sweden]

  site:
    type: csv
    public_id: site_id
    keys: [site_code]
    columns: [site_code, site_name, country]
    options:
      filename: sites.csv
      location: local
    foreign_keys:
      - entity: location
        local_keys: [country]
        remote_keys: [location_name]
        how: left
        constraints:
          cardinality: many_to_one
```

### Files in the Project Folder

| File | Contents |
|---|---|
| `shapeshifter.yml` | The project, as described in this guide |
| `shapeshifter.expectations.yml` | Row counts that the output must have. See [Output Expectations](#output-expectations) |
| `shapeshifter.mapping.yml` | Links between rows and IDs in the target system, also called the mapping sidecar. Read automatically; do not include it from the project file |
| `shapeshifter.reconciliation.yml` | Reconciliation specifications and decisions |
| `shapeshifter.layout.yml`, `shapeshifter.tasks.yml` | Graph positions and task status in the editor. They do not affect the output |
| `materialized/` | Rows saved for [materialized entities](#materialized-entities-materialized) |

## Entity Settings at a Glance

Every setting that an entity can have:

| Setting | Use | Required |
|---|---|---|
| [`type`](#entity-types-type) | Where the rows come from | Yes |
| [`public_id`](#public_id) | Name of the ID column in the target system | For `fixed` and `merged`, and for an entity that others link to |
| [`keys`](#keys) | Columns that identify a row | Yes, may be `[]`. Not for `merged` |
| [`nullable_keys`](#nullable_keys) | Keys that may be empty | No |
| [`columns`](#columns) | Columns to read from the source | Yes, may be `[]`. Not for `merged` |
| [`source`](#rows-from-another-entity-type-entity) | The entity to read rows from | For `type: entity` |
| [`data_source`, `query`](#sql-queries-type-sql) | Database connection and SQL | For `type: sql` |
| [`options`](#csv-files-type-csv) | File name, sheet, delimiter and other file settings | For file types |
| [`values`](#fixed-values-type-fixed) | Rows written in the project file | For `type: fixed` |
| [`column_types`](#column_types) | Data types of fixed columns | No |
| [`branches`](#merged-entities-type-merged) | Entities to combine | For `type: merged` |
| [`extra_columns`](#extra_columns) | New columns: copies, constants, text and formulas | No |
| [`replacements`](#replace-values-replacements) | Change values in a column | No |
| [`filters`](#data-filters) | Keep some of the rows | No |
| [`drop_duplicates`](#remove-duplicate-rows-drop_duplicates) | Remove repeated rows | No |
| [`drop_empty_rows`](#remove-empty-rows-drop_empty_rows) | Remove rows without values | No |
| [`foreign_keys`](#foreign-keys-foreign_keys) | Links to other entities | No |
| [`foreign_key_value_sources`](#foreign_key_value_sources) | Mark columns that already hold target IDs | No |
| [`unnest`](#unnest) | Turn columns into rows | No |
| [`append`](#append-rows-append) | Add rows from other sources | No |
| [`depends_on`](#dependencies-between-entities-depends_on) | Entities that must be processed first | Only when a query reads other entities |
| [`trim_strings`](#loaded-text-trimming) | Trim text when it is loaded | No |
| [`check_column_names`, `auto_detect_columns`](#match-query-columns-check_column_names-auto_detect_columns) | How query results are matched to `columns` | No |
| [`materialized`](#materialized-entities-materialized) | Written by the editor for saved snapshots | No |

Structural validation does not report an unknown setting on an entity. A misspelled name has no effect, so check the spelling when a setting seems to be ignored.

## Processing Order

Shape Shifter processes one entity at a time. An entity waits until the entities that it [depends on](#dependencies-between-entities-depends_on) are finished; the order in the file does not matter.

For each entity:

1. Load the rows, trim text when [`trim_strings`](#loaded-text-trimming) is on, select the columns, add `extra_columns` whose inputs exist, and apply `replacements`.
2. Add rows from `append`, or combine the `branches` of a merged entity.
3. Apply `extract` filters, then `drop_duplicates`.
4. Link `foreign_keys`, add `extra_columns` that were waiting for link columns, and apply `after_link` filters.
5. Apply `unnest`, then try the remaining links and `extra_columns`, and apply `after_unnest` filters.
6. Apply `drop_empty_rows` and any `drop_duplicates` that needed columns from unnest. Then check the business keys.
7. Number the rows in `system_id`, add the `public_id` column, and fill in IDs from the mapping file.

When all entities are finished, Shape Shifter tries links with [`defer_dependency`](#break-a-dependency-cycle-defer_dependency) again, checks the [output expectations](#output-expectations), [translates column names](#column-name-translation-translation) if asked to, and writes the output.

For an entity with `unnest`, `drop_empty_rows` with named columns runs directly after unnest when all those columns exist. The empty rows are then gone before the next links are made.

## Metadata Section

```yaml
metadata:
  type: shapeshifter-project
  name: field-survey
  description: Sites and samples from the 2026 field survey
  version: "1.0.0"
  data_provider_code: afl_sth
  provider_schema: isotope/glykou
  target_model: "@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml"
```

| Field | Use |
|---|---|
| `type` | Must be `shapeshifter-project` |
| `name` | Project name. The editor uses the name of the project's folder instead, so changing this value does not rename the project |
| `description`, `version` | Information for readers. `version` defaults to `1.0.0` |
| `data_provider_code`, `provider_schema` | Who delivers the data and in which form. See below |
| `target_model` | The target model to check the project against: an `@load:` reference to a file, or the model itself as a mapping. Optional, but required for a SEAD change request. See the [Target Model Guide](TARGET_MODEL_GUIDE.md) |
| `identity_overrides` | Let SIMS allocate IDs for entities that are normally reconciled. See below |
| `default_entity` | The entity that the preview reads when a `type: entity` entity has no `source`. **Execute** does not use it, so set `source` on each entity instead |

### Data Provider and Schema (`data_provider_code`, `provider_schema`)

The two codes must be a registered pair. One provider can have several schemas; `afl_sth`, for example, has `isotope/glykou` and `osteology/jan_stora`. Choose the pair when you create the project. An older project without a pair can get one in the **Metadata** tab.

- New projects need both values. YAML validation in the editor reports a pair that is missing, incomplete, blank or not registered. The command-line validation does not check the registry.
- Once assigned, the pair cannot be changed or removed by saving in the editor. Changing it in the file needs a repository review.
- A project with a pair also needs a fixed entity named `data_provider` with `public_id: data_provider_id`, `keys: [data_provider_code]` and exactly one row. The row has the provider's SEAD ID and the same code as `metadata`. YAML validation in the editor checks it. See [SEAD Change Request Requirements](USER_GUIDE.md#sead-change-request-requirements).
- A project with a pair is called a *bound* project. Its [`keys`](#keys) are checked more strictly, and SIMS expects every project with the same pair to use the same keys in the same order.

### Identity Overrides (`identity_overrides`)

With an override, rows of a reconciled entity can be sent to SIMS for an ID without being reconciled first:

```yaml
metadata:
  target_model: "@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml"
  identity_overrides:
    site:
      identity_tracking: tracked
      reconciliation: allocate
```

- The two values are always used together. They are the only ones allowed.
- The entity must have the strategy `reconciled` in the target model. It must not be an aggregate child or need an ID from a database sequence. The target model must be readable.
- A row with a `public_id` still refers to that ID. A row without one is sent to SIMS, which can match an existing identity instead of issuing a new ID.
- Every row needs valid, unique business keys, including rows that have a `public_id`. [`nullable_keys`](#nullable_keys) applies as usual.
- New rows still need `public_uuid` and a `submission` entity in the target model, and the SIMS service must support the entity.
- Approvals of new rows, aliases and groups with a new or undecided parent in the mapping file must be resolved or removed before the override can be saved or used.

Remove the entry to return to the strategy in the target model. The target model file is never changed.

## Entity Types (`type`)

`type` says where an entity's rows come from. It is required, and there is no default.

| `type` | Rows come from | Needs |
|---|---|---|
| `entity` | Another entity in the project | `source` |
| `sql` | A query on a database, or on other entities | `data_source`, `query` |
| `csv`, `tsv` | A text file | `options.filename` |
| `xlsx`, `xls` | A whole sheet in an Excel file | `options.filename`, `options.sheet_name` |
| `openpyxl` | A sheet or a range of cells in an Excel file | `options.filename` |
| `fixed` | Rows in the project file | `public_id`, `columns`, `values` |
| `merged` | Several entities combined | `public_id`, `branches` |
| `duckdb` | A query on other entities, like `sql` with `@internal` | `query`, `depends_on` |

For a lookup table (a *classifier* in the target model), use `fixed` or `sql`.

The forms in the editor do not have `tsv`, `xls` or `duckdb`. Use `csv`, `xlsx`, and `sql` with `data_source: "@internal"` to keep an entity editable there.

### Rows from Another Entity (`type: entity`)

`source` names the entity to read from. Use this type to make several tables from one:

```yaml
site:
  type: entity
  source: survey
  public_id: site_id
  keys: [site_code]
  columns: [site_code, site_name]
  drop_duplicates: [site_code]
```

The source is processed first, so its links, extra columns and filters have been applied. Do not set `data_source` or `query` on this type; validation reports them as errors. Without a `source`, the run stops with `Unable to resolve source for entity`.

### SQL Queries (`type: sql`)

```yaml
sample:
  type: sql
  data_source: survey_db
  public_id: sample_id
  keys: [sample_code]
  columns: [sample_code, depth]
  query: |
    select sample_code, depth
    from tbl_samples
    where depth is not null
```

- `data_source` is the name of a connection under [`options.data_sources`](#data-sources-data_sources), or `"@internal"`.
- `query` must be one read-only `SELECT`. Other statements are refused with `Query contains prohibited operations`. SQL syntax is not checked until the query runs.

#### Match Query Columns (`check_column_names`, `auto_detect_columns`)

By default, the result must contain every column in `columns` that the query is meant to supply. Extra result columns are ignored. If `columns` is empty, all result columns are used. A missing column stops the run with `SQL query result for entity ... is missing configured query-backed columns`.

| Setting | Default | Change it to |
|---|---|---|
| `auto_detect_columns` | `true` | `false` to match by position: the result must have as many columns as `columns`, and they are renamed to those names in order |
| `check_column_names` | `true` | `false` to skip the check. Missing columns are then left out with a warning. It does not rename anything |

Giving the columns the right names in the query with `as` is safer than matching by position.

#### DuckDB Internal Workspace

With `data_source: "@internal"`, a query reads other entities in the project instead of a database. Each processed entity is a table with the entity's name:

```yaml
site_summary:
  type: sql
  data_source: "@internal"
  depends_on: [site, sample]
  public_id: site_summary_id
  keys: [site_name]
  columns: [site_name, sample_count]
  query: |
    select s.site_name, count(sa.system_id) as sample_count
    from site s
    join sample sa on sa.site_id = s.system_id
    group by s.site_name
```

- List every entity in the query under `depends_on`. Shape Shifter does not read the names from the SQL.
- Link columns hold local `system_id` values, so join `sample.site_id` to `site.system_id`.
- The query uses [DuckDB](https://duckdb.org/) SQL. No entry under `options.data_sources` is needed.
- Write the column names. The query tester in the editor refuses `select *` here.

`type: duckdb` without a `data_source` does the same, but the forms in the editor do not support it.

### CSV Files (`type: csv`)

```yaml
site:
  type: csv
  public_id: site_id
  keys: [site_code]
  columns: [site_code, site_name]
  options:
    filename: sites.csv
    location: local
    delimiter: ";"
```

| Option | Default | Use |
|---|---|---|
| `filename` | Required | The file to read. The names `file` and `path` are not read |
| `location` | See below | `local` for the project folder, `global` for the shared data folder |
| `delimiter` or `sep` | `,` | The character between columns. For a tab, also in `type: tsv`, write `"\t"` |
| `encoding` | `utf-8` | For example `latin-1` |
| `sanitize_header` | `true` | `false` keeps the column names as they are in the file |

Other options are passed on to the pandas function `read_csv`.

**Use the cleaned column names.** Headers in CSV and Excel files are changed to lowercase with underscores, and special characters are replaced or removed: `Site Code` becomes `site_code`, `2nd` becomes `col_2nd`, and an empty header becomes `unnamed_` and its position. Use these names in `columns`. A name that is not in the file is left out with a warning in the log, and data validation reports `COLUMN_NOT_FOUND`.

**File location.** In the editor, a file without `location` is looked for in the shared data folder. The command-line tool looks for `local` files in the project folder and reads all other names relative to the current directory. See [Where Files May Be Read From](#where-files-may-be-read-from).

The file settings can also come from a connection with the driver `csv` that is named in `data_source`. Its options are then used instead of the entity's `options`.

### Excel Files (`type: xlsx`, `type: openpyxl`)

Use `xlsx` for a whole sheet with one header row, and `openpyxl` when the table is only a part of the sheet:

```yaml
relative_ages:
  type: openpyxl
  public_id: relative_age_id
  keys: [abbreviation]
  columns: [abbreviation, relative_age_name]
  options:
    filename: ages.xlsx
    location: local
    sheet_name: Ages
    range: A3:F200
```

| Option | Type | Use |
|---|---|---|
| `filename`, `location` | Both | As for [CSV files](#csv-files-type-csv) |
| `sheet_name` | Both | The sheet to read. Required for `xlsx`. `openpyxl` reads the active sheet when it is left out |
| `range` | `openpyxl` | Cells (`A3:F200`) or whole columns (`A:F`) |
| `header` | `openpyxl` | `true` (default) uses the first row as names. `false` names the columns `c_1`, `c_2` and so on. A list gives the names, and the first row is skipped |
| `sanitize_header` | Both | `true` (default) cleans the column names as for CSV files. `false` keeps them as they are in the file |

### Fixed Values (`type: fixed`)

A fixed entity has its rows in the project file:

```yaml
contact_type:
  type: fixed
  public_id: contact_type_id
  keys: [contact_type_name]
  columns: [contact_type_name, description]
  values:
    - [Excavator, Led the excavation]
    - [Analyst, null]
```

Each row has one value for each name in `columns`, in the same order. The rows can also include the identity columns. Every row then has the order `system_id`, `public_id`, `columns`:

```yaml
  values:
    - [1, 17, Excavator, Led the excavation]
    - [2, 18, Analyst, null]
```

- List only data columns in `columns`. Older projects may also list `system_id` and the public ID there. That still works, and the editor removes them when the entity is saved.
- All rows must have the same length. A wrong length, a repeated column name and a key that is not a column are errors, and the run stops.
- With a single column, the rows can be plain values: `values: [Excavator, Analyst]`.
- `values` can come from a file: `values: "@load: contact_types.csv"`. Columns are then matched by name. See [`@load`](#load-data-files-load).
- `values: []` is allowed when [`append`](#append-rows-append) supplies the rows.
- `system_id` values must be whole numbers above zero, and each row needs its own. They are kept as they are, so links that use them stay valid. When the rows have none, they are numbered from 1.
- IDs in the rows are **not** kept when the entity also has `append`. All rows are then numbered again, and the public ID is empty.
- Do not set `source`, `data_source` or `query` on a fixed entity.

**Data types.** A column that ends with `_id` holds whole numbers. Empty text becomes `null`. When the editor loads a project, it changes `"53"` and `53.0` to `53` in memory and shows a message; the file changes the next time the entity is saved. Values such as `"53.0"`, `53.5`, `abc` and `true` are errors. The command-line tool does not convert text in the file, so there `"53"` is an error too. Other columns keep their values unless they have a declared type.

#### `column_types`

Declares the type of a fixed column. Allowed types are `int`, `string`, `float`, `bool` and `date`:

```yaml
method:
  type: fixed
  public_id: method_id
  keys: [label]
  columns: [label, rank, created_at, is_active]
  column_types:
    rank: int
    created_at: date
    is_active: bool
  values:
    - [Sampling, 1, "2026-05-19", true]
```

The type of a column is taken from `column_types`, then from the first matching [project convention](#fixed-entity-type-conventions-fixed_entity_types), and then from the `_id` rule. An unsupported type, such as `integer`, and a name that is not in `columns` are errors. So is a value that does not fit the type. The editor converts matching text, such as `"2"` to `int` or `"false"` to `bool`, when it loads the project. The setting applies only to fixed entities.

### Merged Entities (`type: merged`)

A merged entity combines the rows of several entities in one table. Use it when the target system has one table for things that you describe with different columns:

```yaml
analysis_entity:
  type: merged
  public_id: analysis_entity_id
  branches:
    - name: dendro
      source: dendro_analysis
    - name: ceramics
      source: ceramics_analysis
```

| Branch setting | Use |
|---|---|
| `name` | Required, in lowercase without spaces, and unique in the entity. Written to the discriminator column |
| `source` | Required. An existing entity |
| `keys` | Optional list of key columns. It does not remove duplicates |

The result has:

- all rows from all branches, in the order of the branches, with new `system_id` values
- a discriminator column named after the entity, here `analysis_entity_branch`, with the branch name
- one link column for each source, named after the source's `public_id`. It holds the source row's `system_id` and is empty for rows from other branches
- every column that any branch has. A column is empty for a branch without it
- the entity's own `public_id` column, which stays empty until IDs are added from the mapping file

Give each source a `public_id`. Without one, the link column is named after the source entity with `_id` at the end.

`keys` and `columns` are not required. When another entity links to the merged entity, list the columns that it joins on in `columns`; otherwise the link fails with `remote keys ... not found in remote entity`.

`append` is ignored on a merged entity. Add another branch instead. Leave out `source`, `data_source`, `query` and `values`.

### Materialized Entities (`materialized`)

When you click **Materialize** in the editor, the entity becomes a fixed entity with the rows from that moment. The editor writes this block:

```yaml
abundance_element:
  type: fixed
  values: "@load:materialized/abundance_element.parquet"
  materialized:
    enabled: true
    materialized_at: "2026-11-02T09:30:00"
    source_state:
      type: sql
      query: select ...
```

- `source_state` holds the settings that the entity had before. **Unmaterialize** brings them back, so do not edit or remove it.
- Changes in the original source are not seen while the entity is materialized.
- Small tables are stored under `values` in the project file. Larger ones are stored in the `materialized/` folder.
- Validation checks the active settings, not those in `source_state`.
- IDs from the mapping file are still added to a materialized entity. Look at both when you check its IDs.

## Identity Properties

An entity has three kinds of identifiers:

| Setting | What it is | Used in links |
|---|---|---|
| `system_id` | Row number inside the project: 1, 2, 3 … | Yes. Every link column holds the parent's `system_id` |
| `keys` | The source columns that identify a row, such as a site code | Often as the columns to join on |
| `public_id` | Name of the ID column in the target system, such as `site_id` | Gives the link column its name |

**A foreign key column has the parent's `public_id` as its name and the parent's `system_id` as its value.** This guide also calls it the *link column*. With these two entities, `sample` gets the column `site_id`:

```yaml
site:
  type: sql
  data_source: survey_db
  query: select site_code, site_name from tbl_sites
  public_id: site_id
  keys: [site_code]
  columns: [site_code, site_name]

sample:
  type: sql
  data_source: survey_db
  query: select sample_code, parent_site_code from tbl_samples
  public_id: sample_id
  keys: [sample_code]
  columns: [sample_code, parent_site_code]
  foreign_keys:
    - entity: site
      local_keys: [parent_site_code]
      remote_keys: [site_code]
      how: left
```

| `site.system_id` | `site.site_id` | `site.site_code` | | `sample.site_id` | `sample.parent_site_code` |
|---|---|---|---|---|---|
| 1 | 6745 | A12 | | 2 | B07 |
| 2 | 6810 | B07 | | 1 | A12 |

`site.site_id` holds the IDs in the target system. `sample.site_id` holds the row numbers of the sites. When the data is sent to SEAD, the row numbers are replaced with the right IDs.

### `system_id`

Shape Shifter adds this column and numbers the rows from 1. You do not configure it, and the editor does not let you change it.

- The numbers apply only inside the project. They can change between runs when the source changes.
- Do not list `system_id` in `columns`, except in older fixed entities. Validation warns when another entity type lists it. Values from the source are then kept, but nothing checks that they are unique.
- Exported files have both `system_id` and the `public_id` column.
- For IDs in fixed rows, see [Fixed Values](#fixed-values-type-fixed).

### `public_id`

The name of the entity's ID column in the target system, such as `site_id`. It is also the name of the foreign key column in entities that link to this one. It must end with `_id`.

The setting does two things:

1. It names the column that holds the target system's ID for each row. The column is empty until the IDs are supplied.
2. It names the foreign key column in every entity that links to this one. That column holds the `system_id` of this entity's rows, not the ID in the target system.

The IDs come from the mapping file (`shapeshifter.mapping.yml`), from the rows of a [fixed entity](#fixed-values-type-fixed), or from the source. If the source has them under another name, see [Fill `public_id` from a Source Column](#fill-public_id-from-a-source-column). A link in the mapping file replaces an ID that the row already has.

If `public_id` is missing, `fixed` and `merged` entities get an error and other types a warning. An entity without it cannot be linked to: the link is skipped, an error is written to the log, and the run continues.

### `keys`

The business keys: the columns that together identify a row in the source data.

```yaml
keys: [project_number, feature_number]
```

`keys` is required, but can be an empty list. It does not create columns. Each key must be in `columns` or be added by `extra_columns`, a foreign key or `unnest`; otherwise validation reports an error, and the run stops with `key column(s) ... are missing from processed output`.

**Every key needs a value in every row, and each combination may occur only once.** A value is missing when it is null, empty or only spaces. Zero counts as a value. The check runs after `drop_empty_rows`.

| Where | Missing key value | Repeated keys |
|---|---|---|
| Run, project with a [provider pair](#data-provider-and-schema-data_provider_code-provider_schema) | Stops with an error | Stops with an error |
| Run, project without a pair | Warning in the log | `DUPLICATE KEYS FOUND` in the log |
| Data validation, project with a pair | Error `MISSING_KEY_VALUE` | Error `NON_UNIQUE_KEYS` |
| Data validation, project without a pair | Warning `MISSING_KEY_VALUE` | Error `NON_UNIQUE_KEYS` |
| Saving a fixed entity | Stops the save | |
| SEAD change request | Stops the dispatch | Stops the dispatch |

To correct a missing value, do one of these:

- fill in the value in the source
- choose keys that always have a value
- list the column in [`nullable_keys`](#nullable_keys) if the provider really has no value

Do not write a placeholder such as `unknown`. It passes the check, but then becomes a real value in the output.

To correct repeated keys, add a column that separates the rows, or remove real duplicates with [`drop_duplicates`](#remove-duplicate-rows-drop_duplicates).

**Changing keys.** The keys of a project with a provider pair are registered in SIMS, with their order. You can save a change, but the next change request stops if SIMS has another list or order for the same pair.

### `nullable_keys`

Key columns that may have no value. Use it when the provider has rows that must be identified by their other keys:

```yaml
keys: [sample_name, material, species]
nullable_keys: [material, species]
```

Every listed column must also be in `keys`, and at least one key must be left out of the list. Fixed entities cannot use it.

For a listed column:

- A missing value is accepted and stays `NULL`. Data validation gives one `MISSING_KEY_VALUE` warning for the column. A row where every key is missing is still an error.
- All kinds of missing values count as the same value. Two rows that differ only in having null or empty text are repeated rows.
- Give a link that joins on the column `how: left` and `constraints: {allow_null_keys: true}`, so that rows without a value are kept with an empty link. See [Missing Keys](#missing-keys-allow_null_keys-null_keys_equal).
- The identity sent to SIMS has an empty part for the missing value. The identities of other rows do not change.

If you make a separate entity from a column that can be empty, remove the empty row there instead, and let the link stay empty:

```yaml
abundance_element:
  type: entity
  source: raw
  public_id: abundance_element_id
  keys: [element_name]
  columns: [element_name]
  drop_duplicates: true
  drop_empty_rows: [element_name]

abundance:
  type: entity
  source: raw
  public_id: abundance_id
  keys: [sample_name, element_name]
  nullable_keys: [element_name]
  columns: [sample_name, element_name, count]
  foreign_keys:
    - entity: abundance_element
      local_keys: [element_name]
      remote_keys: [element_name]
      how: left
      constraints:
        allow_null_keys: true
```

`nullable_keys` does not make the column optional in the target system. If the value ends up in a required column, such as `taxon_id`, the whole change request is stopped until the value is supplied or the row is removed.

### Link on External IDs from the Target System

Sometimes the source already has an external ID for a parent, that is, its ID in the target system. An example is SEAD's `method_group_id`. Give that column another name in both entities, and join on the new name:

```yaml
method_group:
  type: sql
  data_source: sead
  query: select method_group_id, group_name from tbl_method_groups
  public_id: method_group_id
  keys: [group_name]
  columns: [method_group_id, group_name]
  extra_columns:
    sead_method_group_id: method_group_id      # a copy to join on

method:
  type: fixed
  public_id: method_id
  keys: [method_name]
  columns: [method_name, sead_method_group_id] # not method_group_id
  values:
    - [Altitude, 17]
    - [Local grid, 23]
  foreign_keys:
    - entity: method_group
      local_keys: [sead_method_group_id]
      remote_keys: [sead_method_group_id]
      how: left
```

`method` gets a new column `method_group_id` with the parent's `system_id`, and keeps the SEAD ID in `sead_method_group_id`.

Two mistakes give wrong links. Validation reports them as warnings, and the run continues:

- **Joining on the parent's `public_id`** (`remote_keys: [method_group_id]`). During linking, that name stands for the parent's `system_id`. The value 17 is compared with the row numbers 1, 2, 3 …, so the link is empty or goes to the wrong row. The warning is `FK_REMOTE_PUBLIC_ID_JOIN`. If the child's values are in fact `system_id` values, the rows are right; write `remote_keys: [system_id]` to make that clear.
- **Using the parent's `public_id` as a column name in the child.** The child then seems to be linked already. The link is skipped, and the column keeps the SEAD IDs. The warning is `FK_PUBLIC_ID_LINK_SKIPPED`. It is given when `local_keys` and `remote_keys` both have that name.

If the ID only needs to be passed on to a change request, [`foreign_key_value_sources`](#foreign_key_value_sources) does it without a link.

### `foreign_key_value_sources`

Marks a column that already holds existing IDs from the target system. The IDs are written to the SEAD change request as they are:

```yaml
location:
  columns: [location_type_id, location_name]
  foreign_key_value_sources:
    location_type: public_id
```

Here, `location.location_type_id` holds existing SEAD IDs for `location_type`. In the editor, this is **Direct target IDs** on the **Basic** tab.

- The project needs a target model in which the entity has a direct foreign key to that target, without `via`. The target must have a `public_id` and a `target_table`.
- The entity must have the ID column. If not, validation reports `DIRECT_FK_OUTPUT_COLUMN_MISSING`.
- Do not also add a `foreign_keys` link to the same target. The two exclude each other.
- `system_id`, or leaving out the entry, means that the normal link is used.
- No link and no dependency are created in the project, and the IDs are not added to the mapping file.

When a change request is made, every ID is looked up in the target database. The run fails if an ID does not exist or the database cannot be reached. IDs of rows that the same change request creates cannot be used this way. Empty values follow the target model's rules for required links.

The setting does not replace an entity that the target model requires.

### `surrogate_id` (Old Name for `public_id`)

Older projects can have `surrogate_id` instead of `public_id`. Rename it. Processing reads only `public_id`, so an entity that has only `surrogate_id` can lose its ID column and its links, even where validation accepts the old name.

## Columns and Calculated Values

### `columns`

The columns to read from the source, as a list of names or an [`@value`](#reference-another-setting-value) reference:

```yaml
columns: [site_code, site_name]
```

- For CSV and Excel files, use the [cleaned column names](#csv-files-type-csv).
- Column names are case-sensitive. A column that the source does not have is left out with a warning in the log. For SQL, the run stops instead.
- Columns in `keys`, in `local_keys` and in `id_vars` are read even when they are not listed. List them anyway, because some validation checks look only at `columns`.
- Do not list columns that Shape Shifter adds, such as link columns.
- An empty list reads all columns from an SQL query, but none from a file.

### `extra_columns`

Adds columns. The name of the new column is on the left, and the value decides what it contains:

```yaml
sample:
  type: entity
  source: survey
  public_id: sample_id
  keys: [sample_code]
  columns: [sample_code, trench, context, taxon]
  extra_columns:
    original_code: sample_code                       # copy of a column
    dataset_type_id: 4                               # the same value in all rows
    record_type: botanical                           # the same text in all rows
    description: null                                # empty column
    label: "{trench}-{context}-{sample_code}"        # text made from columns
    clean_taxon: "=trim(upper(taxon))"               # formula
```

| Value | Result |
|---|---|
| A name of a source column | A copy of that column. Case is ignored |
| Other text | That text in every row. Text that is a number, such as `"53"`, becomes a number |
| A number, `true`, `false` or `null` | That value in every row |
| Text with `{column}` | The text with the values filled in. Missing values become empty text. Write `{{` and `}}` for real braces |
| Text that starts with `=` | The result of a [formula](#formula-functions-in-extra_columns) |
| Text that starts with `==` | The text with one `=` removed, not a formula |

**A misspelled column name becomes text.** `original_code: sampel_code` fills the column with the word `sampel_code`. Check new columns in the preview.

- A plain name copies only columns from the source. To use another extra column, a link column or a column from `unnest`, write `"{name}"` or a formula.
- Formulas and `{column}` text wait until the columns they use exist. Links and `unnest` can therefore supply them, and validation only gives a warning about it. If a column never appears, the extra column is left out, and validation reports an error.
- Extra columns are usually made before `replacements`, so a copy has the original value.
- The name must be new. Validation reports an error if the entity already has a column with that name.
- Extra columns can be used as `keys`, in `local_keys` and in `id_vars`.

### Fill `public_id` from a Source Column

If the source has the target system's ID under another name, add an extra column with the public ID's name:

```yaml
taxa_tree_genus:
  type: openpyxl
  public_id: genus_id
  keys: [genus_name]
  columns: [sead_genus_id, genus_name]
  extra_columns:
    genus_id: sead_genus_id
  options:
    filename: taxa.xlsx
    location: local
    sheet_name: Genera
```

A row with an ID refers to an existing record in the target system. A row without one is new. A link in the mapping file replaces the copied ID.

Validation reports an error when:

- `columns` also lists the `public_id`
- the entity is `fixed` or `merged`, or has `append`
- the value is a constant, or plain text that is not one of the entity's source columns. This includes misspelled names, other extra columns, and columns from a link or from `unnest`
- the entity has `unnest`, and `id_vars` does not list the `public_id`, or the value needs a column that does not exist before `unnest`
- the `public_id` has the same name as `system_id`, `var_name` or `value_name`

If `columns` is empty, the source column cannot be checked, and validation gives a warning.

### Formula Functions in `extra_columns`

A formula starts with `=` and has one function, which can contain others: `"=concat(upper(substr(first_name, 0, 1)), last_name)"`. Names without quotes are columns.

| Function | Result |
|---|---|
| `concat(a, b, ...)` | The values joined as text. Missing values become empty text |
| `concat_ws(separator, a, b, ...)` | The values joined with a separator. Missing values are left out |
| `coalesce(a, b, ...)` | The first value that is not missing |
| `upper(a)`, `lower(a)`, `trim(a)` | Uppercase, lowercase, or without spaces at the ends |
| `substr(a, start, length)` | Part of the text. The first character is 0 |
| `split_part(a, separator, n)` | Part number `n`, counted from 1. Missing if there is no such part |
| `replace(a, old, new)` | The text with every `old` replaced. Not a regular expression |
| `regex_replace(a, pattern, new)` | The text with every match replaced. `null` removes the matches |
| `regex_extract(a, pattern, group)` | The first match, or missing. `group` is optional: a number, or the name of a `(?P<name>...)` group |
| `map_value(a, from1, to1, ..., other)` | A value chosen by an exact match. See below |
| `to_int(a)`, `to_float(a)`, `to_str(a)` | The value as another type |
| `to_decimal(a, places)` | A decimal number, rounded to `places` (default 10) |
| `to_date(a, format)` | A date. The default format is `%Y-%m-%d` |

Fixed values can be text in single or double quotes, whole numbers, `true`, `false` and `null`. Decimal numbers such as `1.5` cannot be written in a formula. There are no operators such as `+`. Missing values stay missing, except in `concat`, `concat_ws` and `coalesce`. A value that cannot be converted, and an unknown function, stop the run.

```yaml
extra_columns:
  display_name: "=coalesce(preferred_name, concat(first_name, ' ', last_name))"
  site_number: "=regex_extract(site_ref, '[0-9]+')"
  third_part: "=trim(split_part(composite_key, ',', 3))"
  latitude_decimal: "=to_decimal(latitude, 4)"
```

**`map_value`** turns codes into other values:

```yaml
extra_columns:
  sample_type_id: "=map_value(sample_type, 'artificial', 1, 'natural', 2, 0)"
```

The pairs are a value to find and the value to use. They must be fixed values, and the result keeps its type. The last argument, here `0`, is used for values that match no pair. Without it, an unknown value stops the run with `map_value has no mapping for value`. Missing values stay missing. To change values in an existing column instead, use [`replacements`](#replace-values-replacements).

## Remove Duplicate Rows (`drop_duplicates`)

Keeps the first of several rows with the same values.

```yaml
drop_duplicates: true                  # all columns must be the same
drop_duplicates: [site_code, trench]   # these columns must be the same
drop_duplicates: "@value: entities.site.keys"
```

When columns are listed, Shape Shifter also checks that the removed rows have the same values in the *other* columns (a functional dependency check). If they differ, data would be lost, and the run stops with `values vary within keyset`. To correct it, add the differing column to the list, or leave it out of `columns`. You can also relax the check:

```yaml
drop_duplicates:
  columns: [site_code]
  check_functional_dependency: true      # false turns off the check
  strict_functional_dependency: false    # write an error to the log, but continue
```

Both settings are `true` by default. They can also be written directly on the entity, where they take precedence.

Columns that `unnest` creates can be listed. A column that never exists gives a warning, and no rows are removed.

## Remove Empty Rows (`drop_empty_rows`)

Removes rows without values. Null, empty text and text with only spaces count as empty.

```yaml
drop_empty_rows: true                  # all columns are empty
drop_empty_rows: [name, description]   # both of these are empty
drop_empty_rows:                       # both are empty or have one of the listed values
  abundance: [0]
  status: [unknown, N/A]
```

A row is removed only when **all** the listed columns are empty. If a listed column does not exist, a warning is written to the log and no rows are removed.

With a mapping, the listed values are also replaced with null in the rows that remain.

The setting runs near the end, after links and `unnest`, and before the key check. See [Processing Order](#processing-order) for entities with `unnest`.

## Replace Values (`replacements`)

Changes values in existing columns. Values that no rule matches stay as they are. A column that does not exist is skipped without a message.

To replace whole values, list the old and new values:

```yaml
replacements:
  coordinate_system:
    "DHDN Gauss-Krüger Zone 3": "EPSG:31467"
    "RGF93 Lambert 93": "EPSG:2154"
```

For other changes, give a list of rules. They run from top to bottom, and each rule sees the result of the one before:

```yaml
replacements:
  coordinate_system:
    - normalize: [strip, collapse_ws]        # clean the values
    - match: regex
      from: "^dhdn\\s+zone\\s+3$"
      to: "EPSG:31467"
      flags: [ignorecase]
    - match: in
      from: [unknown, N/A]
      to: null                               # make the value missing
    - map:
        "RGF93 Lambert 93": "EPSG:2154"
```

| `match` | Compares | Changes |
|---|---|---|
| `equals` (default) | The whole value | The whole value |
| `in` | The whole value with each item in `from` | The whole value |
| `contains`, `startswith`, `endswith` | A part of the value | The whole value |
| `regex` | A regular expression, from the start of the value | The whole value |
| `regex_sub` | A regular expression, anywhere | Only the part that matches. `to` can refer to a group: `"\\1"` |

Put `not_` first to reverse a match, as in `not_in`. This works for all except `regex_sub`.

| Other rule settings | Use |
|---|---|
| `map` | Several old and new values in one rule |
| `normalize` | `strip`, `lower`, `upper` or `collapse_ws`. With `match` or `map`, only the comparison uses the changed value. Alone, it changes the value |
| `coerce` | `string`, `int` or `float`. Compares as that type, for example when the source has `"1"` and the rule has `1` |
| `flags` | `ignorecase`, `multiline`, `dotall` |
| `blank_out` with `fill` | Empties the listed values and fills them from `forward` (default), `backward`, `{constant: X}` or `none` |
| `report_replaced`, `report_unmatched`, `report_top` | Write counts and unmatched values to the log |

**Filling down.** A plain list of values empties those cells and copies the value from the row above:

```yaml
replacements:
  trench: ["", "-"]
```

Filling covers *every* missing value in the column, not only the listed ones, so the order of the rows matters. Use `blank_out` with `fill: none` to empty the values without filling.

## Foreign Keys (`foreign_keys`)

A foreign key links each row to a row in another entity, called the parent. Shape Shifter compares `local_keys` in this entity with `remote_keys` in the parent, and adds a foreign key column with the parent's `public_id` as its name and the parent's `system_id` as its value.

```yaml
sample:
  foreign_keys:
    - entity: site
      local_keys: [project_number, site_ref]
      remote_keys: [project_number, site_code]
      how: left
      extra_columns:
        site_name: name
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false
```

| Setting | Default | Use |
|---|---|---|
| `entity` | Required | The parent. It needs a `public_id` |
| `local_keys` | Required, except for `how: cross` | Columns in this entity: from `columns`, `extra_columns`, an earlier link or `unnest` |
| `remote_keys` | Required, except for `how: cross` | Columns in the parent. The same number as `local_keys`, compared in order |
| `how` | `inner` | What happens to rows without a match. See [Join Type](#join-type-how) |
| `extra_columns` | None | Columns to copy from the parent, written as `new_name: parent_column` |
| `drop_remote_id` | `false` | `true` leaves out the link column. Works only together with `extra_columns` |
| `constraints` | None | What you expect of the link. See [Foreign Key Constraints](#foreign-key-constraints) |
| `defer_dependency` | `false` | Make the link last, to [break a dependency cycle](#break-a-dependency-cycle-defer_dependency) |

Both key lists can be [`@value`](#reference-another-setting-value) references, such as `"@value: entities.site.keys"`. A setting that is not in the table is an error.

**Rules to know:**

- **Each parent can be linked only once.** A second link to the same parent is skipped without a message, because the link column already exists. To link both an owner and a finder to `person`, make a second entity with `source: person` and another `public_id`, and link to that.
- Do not use the parent's `public_id` in `remote_keys` or as the name of a column in this entity. See [Link on External IDs](#link-on-external-ids-from-the-target-system).
- A parent column in `remote_keys` whose name does not exist in this entity is added to it.
- A link that cannot be made, for example because a column is missing, is skipped. An error is written to the log, and the run continues.
- `extra_columns` maps a new column name to the parent's column name. A list of names, or a single name, copies those columns under their own names. A parent column that does not exist is skipped with a warning.

## Join Type (`how`)

| `how` | Rows without a match in the parent | Parent rows without a match |
|---|---|---|
| `inner` (default) | **Removed**, with only a row count warning in the log | Not included |
| `left` | Kept, with an empty link | Not included |
| `right` | Removed | Added as new rows |
| `outer` | Kept, with an empty link | Added as new rows |
| `cross` | Every row is paired with every parent row | Every row is paired with every parent row |

Use `left` unless you want to remove rows. Write `how` in every link, so that the choice is visible.

A `cross` link has no keys. Leave out `local_keys` and `remote_keys`; validation reports an error when they have values. The result has more rows than the entity had, so `cardinality: many_to_one` stops the run.

## Foreign Key Constraints

Constraints say what you expect of a link. A broken constraint stops the run with a message that names both entities, such as `sample -> site: 3 unmatched left rows (allow_unmatched_left=False)`. Without `constraints`, nothing is checked. *Left* is the entity with the link, and *right* is the parent.

```yaml
constraints:
  cardinality: many_to_one
  allow_unmatched_left: false
  require_unique_right: true
```

| Constraint | Stops the run when |
|---|---|
| `cardinality` | The number of rows changes in a way that does not fit. See below |
| `allow_unmatched_left: false` | A row has no match in the parent. Needs `how: left` or `outer` |
| `allow_unmatched_right: false` | A parent row is not used by any row. Needs `how: right` or `outer` |
| `allow_row_decrease: false` | There are fewer rows after the link |
| `require_unique_left: true` | Two rows have the same local keys |
| `require_unique_right: true` | Two parent rows have the same remote keys |
| `allow_null_keys: false` | A local or remote key has no value |

A constraint that is left out is not checked, except `allow_null_keys`. An unknown constraint name or value is a validation error.

**`allow_unmatched_left: false` finds nothing with `how: inner`.** An inner join has already removed the unmatched rows. Use `how: left`, or `allow_row_decrease: false`.

### Cardinality (`cardinality`)

Compares the number of rows before and after the link:

| Value | Number of rows must | Example |
|---|---|---|
| `many_to_one` | Not increase | Many samples belong to one site |
| `one_to_one` | Stay the same | A site and its description |
| `one_to_many` | Not decrease | An order and its items |
| `many_to_many` | Not checked | |

Only the count is checked. `one_to_one` does not notice that two rows link to the same parent, and `many_to_one` does not notice that the parent has repeated keys as long as no row uses them. Add `require_unique_left` or `require_unique_right` to check that.

The usual cause of an increase is repeated keys in the parent. Each row is then copied once for each match.

### Missing Keys (`allow_null_keys`, `null_keys_equal`)

| Setting | A missing key value |
|---|---|
| `allow_null_keys: true` | Is accepted and matches nothing, not even another missing value. With `how: left`, the link is empty |
| `allow_null_keys: false` | Stops the run with `Null values found in local key ... (allow_null_keys=False)` |
| Both left out, `how: left` | Is accepted and matches nothing, unless `remote_keys` is the parent's `system_id` |
| Both left out, other join types | Stops the run if the link has any `constraints`. Without `constraints`, missing values in both entities **match each other** |
| `null_keys_equal: true` | Is accepted and matches a missing value in the same key column of the parent. Takes precedence over `allow_null_keys` |

Set `null_keys_equal` only when a missing value means the same thing in both entities.

### Common Combinations

Every sample must have a site:

```yaml
how: left
constraints:
  cardinality: many_to_one
  allow_unmatched_left: false
  allow_null_keys: false
  require_unique_right: true
```

The type is optional, but must not create extra rows:

```yaml
how: left
constraints:
  cardinality: many_to_one
  allow_null_keys: true
```

Keep only rows that have a match:

```yaml
how: inner
constraints:
  cardinality: many_to_one
  allow_row_decrease: true
```

<a id="unnest-project"></a>

## Unnest

`unnest` turns columns into rows. Use it when the source has one column for each measurement, and you need one row for each measurement.

```yaml
site_coordinate:
  type: entity
  source: survey
  public_id: site_coordinate_id
  keys: [site_code, coordinate_type]
  columns: [site_code, x, y, z]
  unnest:
    id_vars: [site_code]
    value_vars: [x, y, z]
    var_name: coordinate_type
    value_name: coordinate_value
  drop_empty_rows: [coordinate_value]
```

| `site_code` | `x` | `y` | `z` |
|---|---|---|---|
| A12 | 100 | 200 | 50 |

becomes

| `site_code` | `coordinate_type` | `coordinate_value` |
|---|---|---|
| A12 | x | 100 |
| A12 | y | 200 |
| A12 | z | 50 |

| Setting | Use |
|---|---|
| `id_vars` | Columns to repeat on every new row. Validation gives a warning when it is missing |
| `value_vars` | Columns to turn into rows. Required. `[]` uses all columns that are not in `id_vars` |
| `var_name` | Name of the new column with the old column names |
| `value_name` | Name of the new column with the values |

- Only `id_vars` and the two new columns remain. List everything you need later in `id_vars`, such as keys and columns for links.
- `id_vars` and `value_vars` can be extra columns or link columns. A column that does not exist stops the run.
- A column in both lists is kept as an identifier and not turned into a row, with a warning.
- `var_name` and `value_name` must be different, and must not be in `id_vars`.
- Empty cells also become rows. Remove them with `drop_empty_rows` on the value column.
- A link can use the new columns as `local_keys`. It is made after unnest. A filter on them needs `stage: after_unnest`.

## Append Rows (`append`)

`append` adds rows below the entity's own rows. Each item in the list is one source:

```yaml
site:
  type: entity
  source: survey
  public_id: site_id
  keys: [site_code]
  columns: [site_code, site_name]
  append:
    - source: archive_site                 # rows from another entity
    - type: fixed                          # rows written here
      values:
        - [X01, Unknown site]
    - type: sql                            # rows from a query
      data_source: survey_db
      query: select site_code, site_name from tbl_old_sites
  drop_duplicates: [site_code]
```

| Item | Needs | Notes |
|---|---|---|
| Another entity | `source` | Processed first. Do not write a `type` |
| Fixed rows | `type: fixed`, `values` | One value for each name in `columns`, without `system_id` or `public_id` |
| Query | `type: sql`, `query` | `data_source` can be left out when the entity itself has one |

Rows from a CSV or Excel file cannot be added directly. Make an entity for the file and add that as a `source`.

### Match Columns in `append` (`column_mapping`, `align_by_position`)

Columns are matched by name. Validation reports an error if the source entity lacks one of the entity's columns. When the names differ, use one of these on a `source` item, but not both:

```yaml
append:
  - source: archive_site
    columns: [code, place]
    column_mapping: {code: site_code, place: site_name}   # source column: column here
  - source: old_site
    columns: [nr, title]
    align_by_position: true                               # first to first, second to second
```

List the source's `columns` as well, so that a column with the same name in both does not get in the way. For a query, give the columns the right names with `as`, or set `auto_detect_columns: false` on the item to match by position.

Do not list columns that the entity does not have. They are added to the result.

### Settings That `append` Items Inherit

An item uses the entity's settings unless it has its own, for example `columns`, `keys`, `replacements` and `extra_columns`. An item can have its own `extra_columns` to mark where the rows come from:

```yaml
extra_columns:
  origin: survey
append:
  - source: archive_site
    extra_columns:
      origin: archive
```

- Not inherited: `foreign_keys`, `unnest`, `append` and `depends_on`. A `source` item does not inherit `type`, `values`, `query` or `data_source` either.
- Links, `unnest`, filters and the final `drop_duplicates` work on the complete table, after the rows have been added. `filters` inside an item are ignored.
- `append_mode: distinct` removes no rows, and validation gives a warning. Use [`drop_duplicates`](#remove-duplicate-rows-drop_duplicates) instead.
- IDs in the entity's own fixed rows are not kept. See [Fixed Values](#fixed-values-type-fixed).

## Data Filters

Filters keep some of an entity's rows and remove the rest. A row must pass all of them:

```yaml
filters:
  - type: query
    query: "status != 'rejected'"
  - type: exists_in
    column: site_code
    other_entity: site
```

### Filter with an Expression (`type: query`)

Keeps the rows that match a [pandas query](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.query.html) expression. To remove rows, write the condition for the rows to keep, or put `not` first:

```yaml
filters:
  - type: query
    query: "site_code not in ['TEST', 'DUMMY']"
  - type: query
    query: "sample_name.notna()"
  - type: query
    query: "not sample_name.str.contains('test', case=False, na=False)"
```

Always write `na=False` in `str.contains`, `str.startswith` and `str.endswith`. Without it, a missing value makes the filter fail, and all rows are kept. With it, a missing value counts as no match, so a condition with `not` keeps the row.

### Filter on Another Entity (`type: exists_in`)

Keeps the rows whose value also occurs in another entity:

```yaml
taxa:
  columns: [PCODE, BNam]
  filters:
    - type: exists_in
      column: PCODE
      other_entity: abundance
      other_column: taxon_code
      drop_duplicates: [PCODE]
```

| Setting | Use |
|---|---|
| `column` | Required. The column in this entity |
| `other_entity` | Required. The entity to compare with. It is processed first |
| `other_column` | The column in the other entity. Same name as `column` when left out |
| `drop_duplicates` | Columns to remove duplicates on after the filter |

### Filter Stage (`stage`)

A filter runs directly after the rows are loaded, unless it has a `stage`:

| `stage` | Runs | Use it for |
|---|---|---|
| `extract` (default) | Before links | Source columns, and extra columns made from them |
| `after_link` | After the first links | Link columns and columns copied from a parent |
| `after_unnest` | After `unnest` | The `var_name` and `value_name` columns |

```yaml
filters:
  - type: query
    stage: after_unnest
    query: "measurement in ['ph', 'loi']"
```

### Filter Errors

**A filter that fails is skipped, and its rows are kept.** The run continues, and the log says `Could not apply 'query' filter`. The output can then have rows that you meant to remove. Check the number of rows when you add or change a filter.

Common causes are a wrong column name, a column that does not exist at that stage, a missing `na=False`, and an `exists_in` filter without `column` or `other_entity`.

Validation tests each `query` on an empty table with the columns of its stage. It finds wrong syntax and unknown columns, but not a missing `na=False`. It does not check columns when the entity has no list of `columns`. An unknown filter `type` or `stage` is a validation error, and it stops the run.

## Dependencies Between Entities (`depends_on`)

Shape Shifter works out the order from the settings. An entity waits for:

- its `source`
- the parents in `foreign_keys`, except those with `defer_dependency`
- the `source` of each `append` item and each branch
- `other_entity` in filters

List other entities in `depends_on`. It is needed when a query reads entities with `data_source: "@internal"`:

```yaml
depends_on: [site, sample]
```

An entity that does not exist is an error. If entities wait for each other, the run stops with `Circular or unresolved dependencies detected` and names them. Validation finds cycles through `source` and `depends_on` before the run, but not cycles through foreign keys. To correct a cycle, remove one of the dependencies, or use [`defer_dependency`](#break-a-dependency-cycle-defer_dependency) on a link.

## Break a Dependency Cycle (`defer_dependency`)

A linked entity waits for its parent. If the parent also depends on the entity, neither can start, and the run stops with `Circular or unresolved dependencies detected`. Set `defer_dependency: true` on one of the links:

```yaml
abundance:
  foreign_keys:
    - entity: analysis_entity
      local_keys: [analysis_key]
      remote_keys: [analysis_key]
      how: left
      defer_dependency: true

analysis_entity:
  append:
    - source: abundance
```

The link is made when both entities are finished. If it still cannot be made, the log says `Entities with unresolved deferred links after normalization`, and the link column is missing. Use the setting only for a real cycle. It does not affect dependencies from `source`, `append`, `branches`, filters or `depends_on`.

## Options Section

`options` holds settings for the whole project:

| Option | Use |
|---|---|
| [`data_sources`](#data-sources-data_sources) | Database connections |
| [`trim_strings`](#loaded-text-trimming) | Trim text when it is loaded |
| [`fixed_entity_types`](#fixed-entity-type-conventions-fixed_entity_types) | Default types for columns in fixed entities |
| [`translation`](#column-name-translation-translation) | New column names in the output |
| [`validation`](#conformance-rules-validation) | Turn off conformance rules or change their severity |
| [`dispatch.database`](#database-output-dispatchdatabase) | Where the **Database** output writes |
| `ingesters` | Settings for ingesters. See [Ingester Configuration](other/INGESTER_CONFIGURATION.md) |

Older projects can also have `mappings`, `reconciliation`, `finally` and `layout` here. They no longer affect the output. IDs are now in `shapeshifter.mapping.yml`. Validation reports the old option `output_expectations` as an error; move its contents to the [expectations file](#output-expectations).

### Data Sources (`data_sources`)

Each connection has a name, which entities use in `data_source`, a `driver` and its `options`:

```yaml
options:
  data_sources:
    sead: "@include: ${GLOBAL_DATA_SOURCE_DIR}/sead-options.yml"   # a shared connection
    survey_db:
      driver: ucanaccess
      options:
        filename: ${GLOBAL_DATA_DIR}/survey.accdb
        ucanaccess_dir: lib/ucanaccess
```

| `driver` | For | Options |
|---|---|---|
| `postgres` or `postgresql` | PostgreSQL | `host` (default `localhost`), `port` (default 5432), `dbname`, `username` |
| `ucanaccess` or `access` | Microsoft Access: `.mdb`, `.accdb` | `filename` and `ucanaccess_dir`, the folder with the UCanAccess driver, normally `lib/ucanaccess`. Needs Java |
| `sqlite` | SQLite | `filename` |
| `csv` | CSV file | As for [CSV files](#csv-files-type-csv) |

A PostgreSQL connection file can look like this:

```yaml
driver: postgres
options:
  host: ${SEAD_HOST}
  port: ${SEAD_PORT}
  dbname: ${SEAD_DBNAME}
  username: ${SEAD_USER}
```

**Passwords.** Do not write a password in the project. It would not be used: the PostgreSQL password is read from the `.pgpass` file of the user who runs Shape Shifter. An administrator sets it up as described in [PostgreSQL Passwords](OPERATIONS.md#postgresql-passwords).

Host names can have letters, digits, `.`, `_` and `-`. User and database names can also have `$`. Other characters give the error `Invalid database connection value`.

For a variable such as `${SEAD_HOST}` that turns out empty, see [Environment Variables](#environment-variables).

### Loaded Text Trimming

`trim_strings: true` removes spaces at the start and end of text when it is loaded. It is off by default. An entity's own setting takes precedence over the project's:

```yaml
options:
  trim_strings: true

entities:
  site:
    trim_strings: false
```

- Text that has only spaces becomes null. Empty text, null, numbers and spaces inside text are not changed.
- Trimming is done once, when rows are loaded from a file, a query or fixed values. Values made later are not trimmed.
- SQL queries run before trimming, so joins and conditions in them see the original text.
- In `append`, fixed rows and query results follow the entity's setting. Rows from another entity are not trimmed again.

**Turning it on can change identities.** Business keys without the extra spaces no longer match links that the mapping file has for the old keys, or identities in SIMS. Existing links are not changed. Review them before you turn on trimming in a project that already has mappings.

### Fixed Entity Type Conventions (`fixed_entity_types`)

Default types for columns in all fixed entities:

```yaml
options:
  fixed_entity_types:
    conventions:
      - pattern: "*_uuid"
        type: string
      - pattern: "abundance*"
        type: int
```

`pattern` is a column name in which `*` stands for any text. The first rule that matches is used. Types are `int`, `string`, `float`, `bool` and `date`. An entity's [`column_types`](#column_types) takes precedence, and the built-in rule that `_id` columns are whole numbers comes last. An invalid rule is a validation error.

### Column Name Translation (`translation`)

Gives columns new names in the output. It is applied only when **Apply translations** is selected in **Execute**:

```yaml
options:
  translations:
    filename: translations.tsv
    delimiter: "\t"
  translation: "@load: options.translations"
```

`translation` must be a list of old and new names. Here it is loaded from a file with the columns `arbodat_field` (old name) and `english_column_name` (new name). `translations` only says where the file is; without `translation`, nothing is translated. A column keeps its name if the entity already has a column with the new name.

Translation is the last step before writing. Use the old names everywhere else in the project.

### Conformance Rules (`validation`)

Turns off conformance rules, or changes how serious they are:

```yaml
options:
  validation:
    disabled_rules: [no_orphan_facts]
    severity_overrides:
      naming_convention: info       # error, warning or info
```

Rules: `required_entity`, `required_columns`, `public_id`, `foreign_key`, `foreign_key_value_source`, `direct_fk_pending_check`, `naming_convention`, `induced_requirements`, `no_orphan_facts` and `schema_aware_append`. An unknown rule name or severity gives a warning. The severity of `direct_fk_pending_check` cannot be changed; it is always `info`. The option does not affect the other kinds of validation. See [Conformance Validation](TARGET_MODEL_GUIDE.md#conformance-validation).

### Database Output (`dispatch.database`)

The connection for the output type **Database**:

```yaml
options:
  dispatch:
    database:
      host: localhost
      port: 5432
      dbname: shape_output
      user: shape_writer
```

All four are required. The database is PostgreSQL, and the password comes from `.pgpass`. **Tables with the same names as the entities are replaced.** SEAD change requests do not use this setting.

## Output Expectations

Output expectations are checks on the number of rows in the finished output. Write them in `shapeshifter.expectations.yml`, beside `shapeshifter.yml`:

```yaml
expectations:
  - name: expected-site-count
    entity: site
    metric: row_count
    equals: 7
  - name: dataset-count-range
    entity: dataset
    metric: distinct_key_count
    min: 10
    max: 15
  - name: sites-by-project
    entity: site
    metric: grouped_row_count
    column: project_number
    groups:
      "19_0013":
        min: 1
      "19_0014":
        min: 1
```

Each expectation needs a unique `name`, an existing `entity` and a `metric`:

| `metric` | Counts |
|---|---|
| `row_count` | All rows |
| `distinct_key_count` | Different combinations of the entity's `keys`. A row without a value in a key is not counted, unless the key is in [`nullable_keys`](#nullable_keys) |
| `grouped_row_count` | Rows for each value listed in `groups`, in the given `column`. The column must exist in the output, before translation |

Compare with `equals`, `min` or `max`, or with `min` and `max` together. The limits are included in the range. They must be whole numbers that are not negative. Put values in `groups` that look like dates or numbers in quotes if they are text.

**When they are checked.** Expectations are checked when the whole project is run with **Execute** or ingested, after all entities are finished and before translation and removal of link columns. If one fails, every result is listed and no output is written. Previews, validation, samples and runs of single entities do not check them.

**Mistakes in the file.** An unknown field, entity, column or metric is a validation error and stops the run before it starts. Directives and `${VARIABLES}` do not work in this file. If the file does not exist, nothing is checked and nothing is reported.

## Directives

Directives are text values that reference something else: another setting, a file or an environment variable. They are kept as written when the project is saved, and replaced with the real values each time it is processed. Put them in quotes.

| Directive | Replaced with | Directives in the result |
|---|---|---|
| [`@value: path`](#reference-another-setting-value) | The value of another setting in the project | Replaced |
| [`@include: file`](#include-a-yaml-file-include) | The contents of a YAML file | Replaced |
| [`@load: file` or `@load: path`](#load-data-files-load) | The data in a file | Not replaced |
| [`${NAME}`](#environment-variables) | An environment variable | Not replaced |

`@include`, `@load` and `${NAME}` are replaced first, and `@value` last. An `@value` can therefore refer to included settings.

## Reference Another Setting (`@value`)

An `@value` reference gives the path of another setting in the project, such as the keys of an entity:

```yaml
sample_property:
  keys: "@value: entities.sample.keys"
  columns: "@value: entities.sample.keys + ['property_name', 'property_value']"

sample_note:
  columns:
    - "@value: entities.sample.keys"     # the names become part of this list
    - note
```

The path starts with `entities`, `options` or `metadata`. Lists can be joined with `+`. Single items in a list cannot be picked out.

If the path does not exist, an error is written to the log and the text stays as it is. This often shows up as a message about unknown columns whose names are single letters, or about the column `@value: ...`.

## Include a YAML File (`@include`)

Puts the contents of a YAML file in place of the value. Use it for connections that several projects share:

```yaml
options:
  data_sources:
    sead: "@include: ${GLOBAL_DATA_SOURCE_DIR}/sead-options.yml"
```

The path is relative to the file that has the directive. The file must contain a mapping, not a list. It can have its own directives. A missing file is an error.

## Load Data Files (`@load`)

Puts the data from a file in place of the value:

```yaml
contact_type:
  type: fixed
  public_id: contact_type_id
  keys: [contact_type_name]
  columns: [contact_type_name, description]
  values: "@load: contact_types.csv"
```

- JSON, YAML and Parquet files are recognized by their extension. All other files are read as comma-separated text, including `.tsv`. Excel files cannot be loaded; use an entity of type [`xlsx`](#excel-files-type-xlsx-type-openpyxl).
- CSV values are text, and the first row must have the column names. They are not cleaned as in CSV entities.
- For another delimiter, write the path of a setting that has `filename` and `delimiter`, as in [Column Name Translation](#column-name-translation-translation). That setting must be in the project file itself, not in an included file.
- The path is relative to the file that has the directive.

**If the file is not found**, the value becomes the file name as text, with a warning in the log. The error that follows is then about something else, for example that `values` must be a list. Check the path first.

## Environment Variables

`${NAME}` is replaced with the value of an environment variable. It can be a part of a text: `${GLOBAL_DATA_DIR}/survey.accdb`. Leave out the prefix `SHAPE_SHIFTER_` of server settings. A variable that is not set becomes empty text, without a message.

In the editor, only approved variables are replaced. All others become empty, also when they are set on the server:

| Variable | Contents |
|---|---|
| `GLOBAL_DATA_DIR` | Shared data folder |
| `GLOBAL_DATA_SOURCE_DIR` | Shared connection files |
| `GLOBAL_TARGET_MODEL_DIR` | Shared target models |
| `APPLICATION_ROOT` | The folder that other relative paths on the server start from |
| `SEAD_HOST`, `SEAD_PORT`, `SEAD_DBNAME`, `SEAD_USER` | The SEAD database |
| `BUGS_CEP_MDB_FILE` | The BugsCEP database file |

An administrator can approve more; see [Variables in Project Files](OPERATIONS.md#variables-in-project-files). The command-line tool replaces every variable that is set in its environment or in the file given with `--env-file`.

## Where Files May Be Read From

In the editor, a project can read data files only from its own folder and the shared data folder. This applies to CSV, Excel, SQLite and Access files, however the path is written. `@include` and `@load` can also read from the shared folders for connections and target models.

Symbolic links and `..` are followed before the check, and web addresses are not accepted. A refused path gives one of these errors:

- `File path is outside the allowed folders`
- `Directive file path is outside the approved data roots`

Move the file to the project folder or the shared folder. The command-line tool does not have these limits.

## Project Validation

| Validation | Checks | Does not check |
|---|---|---|
| YAML (structural) | Required settings, names of entities and columns, keys, links, filters, cycles through `source` and `depends_on`. In the editor also the provider pair | The data. Unknown settings on an entity, and cycles through foreign keys |
| Data | Processes the project, then checks columns, keys and links in the rows | That the values are right |
| Conformance | The settings against the [target model](TARGET_MODEL_GUIDE.md#conformance-validation) | The data |

An **error** must be corrected. A **warning** can be right for your project, so read it and decide. An exported file can still be wrong when validation passes, for example because a [filter failed](#filter-errors) or an inner join removed rows. Compare the number of rows with what you expect.

How to run validation in the editor is described in the [User Guide](USER_GUIDE.md#7-validation).

### Validate from the Command Line

```bash
uv run python scripts/project/validate_project.py data/projects/my-project/shapeshifter.yml \
  --workflow structural --output-format report
```

| Option | Use |
|---|---|
| `--workflow` | `structural`, `data`, `conformance` or `all` (default). The structural check always runs first. If it finds errors, the others are skipped |
| `--output-format` | `csv` (default) or `report`, which is easier to read |
| `--env-file` | File with environment variables. Default `.env` |
| `--ignore` | Codes to leave out, separated by commas |
| `--log-level` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

The exit code is `0` when no check found errors, `1` when a check found errors or the project could not be loaded, and `2` when the project file does not exist. Read the report as well: the exit code is also `0` when the conformance check was skipped because the project has no target model. The command does not check the provider pair.

### Data Validation Codes

| Code | Severity | Meaning |
|---|---|---|
| `COLUMN_NOT_FOUND` | Error | A name in `columns` is not in the data. For files, check the [cleaned column name](#csv-files-type-csv) |
| `BUSINESS_KEY_NOT_PRODUCED` | Error | A key is not a column of the entity |
| `MISSING_KEY_VALUE` | Error or warning | A key has no value in some rows. See [`keys`](#keys) |
| `NON_UNIQUE_KEYS` | Error | Several rows have the same key |
| `EXTRA_COLUMN_UNRESOLVED` | Error | A column used in `extra_columns` never appeared |
| `FK_LOCAL_COLUMN_MISSING` | Error | A column in `local_keys` is not in the data |
| `FK_DATA_INTEGRITY` | Warning | Some key values do not exist in the parent |
| `FK_ALL_NULL` | Warning | A column in `local_keys` has no values |
| `FK_REMOTE_EMPTY` | Warning | The parent has nothing to link to |
| `FK_TYPE_MISMATCH` | Warning | The two key columns have different types, such as text and number |
| `EMPTY_RESULT` | Warning | The entity has no rows |
| `PROJECT_DATA_PROVIDER_NOT_IN_TARGET` | Error | SEAD has no data provider with the ID and code in the `data_provider` entity |
| `PROJECT_DATA_PROVIDER_NOT_CHECKED` | Information or warning | The target database is not set up, or cannot be reached |
| `DATA_VALIDATION_NOT_RUN` | Error | The entity could not be processed, so its rows were not checked. The message gives the reason |

### Structural and Target Model Codes

Most structural messages have no code. These do:

| Code | Severity | Meaning |
|---|---|---|
| `SYSTEM_ID_NULL_VALUES`, `SYSTEM_ID_INVALID_TYPE`, `SYSTEM_ID_INVALID_VALUE`, `SYSTEM_ID_DUPLICATE_VALUES` | Error | `system_id` in fixed rows is missing, not a whole number, below 1 or repeated |
| `DUPLICATE_COLUMNS` | Error | A fixed entity lists a column twice |
| `KEY_OUTSIDE_FIXED_SCHEMA` | Error | A key of a fixed entity is not in `columns` |
| `FIXED_ENTITY_VALUE_NORMALIZED` | Warning | Fixed values were converted when the project was loaded, but the file still has the old ones. It is updated the next time you open and save the named entity |
| `FK_REMOTE_PUBLIC_ID_EMPTY` | Warning | `remote_keys` is the parent's `public_id`, which has no values. See [Link on External IDs](#link-on-external-ids-from-the-target-system) |
| `FK_REMOTE_PUBLIC_ID_JOIN` | Warning | `remote_keys` is the parent's `public_id`, but the join compares the parent's `system_id`. See [Link on External IDs](#link-on-external-ids-from-the-target-system) |
| `FK_PUBLIC_ID_LINK_SKIPPED` | Warning | `local_keys` and `remote_keys` are both the parent's `public_id`, so the link is skipped. See [Link on External IDs](#link-on-external-ids-from-the-target-system) |
| `CONFIG_INCLUDE_NOT_FOUND` | Error | A file in `@include` does not exist |
| `CONFIG_DIRECTIVE_REFUSED` | Error | A directive names a file [outside the allowed folders](#where-files-may-be-read-from), or cannot be replaced |
| `TARGET_MODEL_LOAD_FAILED`, `TARGET_MODEL_UNAVAILABLE` | Error | The target model in `metadata.target_model` cannot be read |
| `DIRECT_FK_TARGET_MODEL_REQUIRED`, `DIRECT_FK_TARGET_MODEL_UNAVAILABLE` | Error | [`foreign_key_value_sources`](#foreign_key_value_sources) is used without a readable target model |
| `DIRECT_FK_VALUE_SOURCE_INVALID` | Error | A value in `foreign_key_value_sources` is not `public_id` or `system_id` |
| `IDENTITY_OVERRIDE_STATE_CONFLICT` | Error | Saved reconciliation decisions conflict with an [identity override](#identity-overrides-identity_overrides) |

## Troubleshooting

| Problem or message | Usual cause | What to do |
|---|---|---|
| Rows disappear after a link | `how` is `inner`, or left out | Use `how: left`. See [Join Type](#join-type-how) |
| More rows after a link, or `many_to_one cardinality violated` | The parent has repeated keys | Remove duplicates in the parent, or join on more columns |
| `unmatched left rows (allow_unmatched_left=False)` | Key values that do not exist in the parent | Correct the values, or allow unmatched rows |
| A link column is missing | The parent has no `public_id`, a key column is missing, or the link is deferred | Look for `[linking]` in the log |
| A link column is empty | Different spelling, spaces or types in the keys, or `remote_keys` is the parent's `public_id` | Compare the values. Try [`trim_strings`](#loaded-text-trimming). See [Link on External IDs](#link-on-external-ids-from-the-target-system) |
| `DUPLICATE KEYS FOUND` or `NON_UNIQUE_KEYS` | `keys` does not identify a row, a link added rows, or `append` added the same row again | Add a key, or use [`drop_duplicates`](#remove-duplicate-rows-drop_duplicates) |
| `values vary within keyset` | Rows that are treated as duplicates have different values in other columns | See [`drop_duplicates`](#remove-duplicate-rows-drop_duplicates) |
| `Circular or unresolved dependencies detected` | Entities wait for each other, or for one that does not exist | See [`depends_on`](#dependencies-between-entities-depends_on) |
| A filter has no effect | The filter failed and was skipped | See [Filter Errors](#filter-errors) |
| A new column has the same text in every row | A misspelled column name in `extra_columns` | See [`extra_columns`](#extra_columns) |
| A column is missing from a CSV or Excel entity | The original header is used instead of the cleaned name | See [CSV Files](#csv-files-type-csv) |
| A setting has no effect | The name is misspelled | Compare with [Entity Settings at a Glance](#entity-settings-at-a-glance) |
