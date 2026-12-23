# Project Guide - Shape Shifter

## Overview

This comprehensive guide describes the YAML configuration format used by the Shape Shifter data transformation framework. Shape Shifter is a general-purpose system for harmonizing input data from diverse sources (spreadsheets, databases, fixed values) into a target schema through declarative configuration.

This guide consolidates all configuration documentation including:
- **Entity Project**: Structure, properties, and relationship definitions
- **Foreign Key Constraints**: Comprehensive validation and data quality enforcement  
- **Append Project**: Union/concatenation of multiple data sources
- **Project Validation**: Specification-based validation system
- **Complete Examples**: Real-world configuration patterns and best practices

## Architecture

The normalization system follows a multi-phase pipeline:

1. **Extract**: Extract subsets from source data (spreadsheet, SQL, fixed values)
2. **Link**: Establish foreign key relationships between entities
3. **Unnest**: Transform wide-format data to long-format (melt operation)
4. **Translate**: Map column names to target schema
5. **Store**: Write to target format (Excel, CSV, database)

### Key Components

- **ProcessState**: Handles topological sorting and dependency resolution
- **ShapeShifter**: Orchestrates the normalization pipeline
- **ShapeShiftProject**: Project model for all entities and their relationships
- **SubsetService**: Extracts data subsets with column selection and transformations

---

## Project File Structure

A configuration file consists of three main sections. The existence of value 'shapeshifter-project' in `metadata.type` identifies the file as a Shapeshifter project file.

```yaml
metadata:          # metadata definitions (required)
  type: 'shapeshifter-project'  #         (required)
  ...

entities:          # Entity definitions   (required)
  entity_name:
    # Entity configuration

options:           # Global options (optional)
  translations:    # Column name translations
  data_sources:    # named data sources associated to this project
  fixed_entity_types:  # Project-level fixed-entity type conventions (optional)
  mappings:        # (Legacy) Remote entity mappings — use shapeshifter.mapping.yml sidecar instead
```

A project folder can also contain fixed-name sidecar files beside `shapeshifter.yml`:

- `shapeshifter.mapping.yml` — remote entity mappings for reconciliation.
- `shapeshifter.tasks.yml` — entity progress tracking and flags.
- `shapeshifter.expectations.yml` — output expectations checked on full runs; see [Output Expectations](#output-expectations).

---

## Metadata Section

The metadata section identifies the file as a Shape Shifter project and provides descriptive information about the configuration.

### Structure

```yaml
metadata:                             # Metadata definitions (required)
  type: 'shapeshifter-project'        # Project file tag (required)
  name: string                        # Human-readable project name (optional)
  description: string                 # Detailed project description (optional)
  version: string                     # Semantic version (e.g., "1.0.0") (optional)
  data_provider_code: string          # Registered provider code (required for new projects)
  provider_schema: string              # Registered schema code for that provider (required for new projects)
  default_entity: string              # Default entity for `data` entities (optional)
  target_model: string | dict         # Target model spec reference (optional)
  identity_overrides: mapping         # Per-entity identity strategy overrides (optional)
```

### Fields

#### Required
- **type**: Must be `"shapeshifter-project"` to identify the file as a Shape Shifter configuration

#### Optional
- **name**: A human-readable name for the project (if omitted, derived from filename)
- **description**: Detailed description of what this configuration does (supports multi-line strings using `|`)
- **version**: Semantic version string (e.g., "1.0.0", "2.1.3") for tracking configuration changes
- **data_provider_code** and **provider_schema**: A complete pair from the reviewed local provider registry. New projects require both values, and project validation reports missing, partial, blank, or unregistered values on the metadata fields. Once assigned, application saves cannot change or remove either value. Existing checked-in projects may remain unbound until the Phase 4 migration; assigning one requires both registered values. Business-key declarations (`entities.*.keys`) remain editable on a bound project; SIMS enforces the ordered key contract for the provider scope before identity work.
- **default_entity**: Reference to an existing entity used as the default source for `data` type entities
- **target_model**: Reference to a target model specification. Accepted as a `@load:` directive pointing to a YAML file (`"@load: resources/target_models/sead_standard_model.yml"`) or as an inline mapping. When present, the **Check Conformance** button in the editor validates the project entities against the spec. See [TARGET_MODEL_GUIDE.md](TARGET_MODEL_GUIDE.md) for the workflow and [TARGET_MODEL_SCHEMA_REFERENCE.md](TARGET_MODEL_SCHEMA_REFERENCE.md) for the generated field-level schema reference.
- **identity_overrides**: Optional mapping from target-model entity names to the paired `identity_tracking: tracked` and `reconciliation: allocate` values. It supports only an entity whose effective shared-model strategy is `reconciled`; the entity must not be an aggregate child or require a database-sequence ID. A nonempty override requires a readable target model. Removing an entry restores the shared-model strategy, and the shared target-model file is never changed.

  ```yaml
  metadata:
    target_model: "@load: resources/target_models/sead_standard_model.yml"
    identity_overrides:
      site:
        identity_tracking: tracked
        reconciliation: allocate
  ```

  A nonblank `public_id` remains a reference to that ID. A blank `public_id` is sent to SIMS for allocation without a reconciliation specification or per-row New approval; SIMS may match an existing identity instead of issuing a new ID. Every transformed row must have valid, unique declared business keys, including rows with a supplied `public_id`. The existing `nullable_keys` rules apply: nullable components may be missing, but required components must be present. New tracked inserts still require `public_uuid` and a `submission` entity in the target model, and the runtime SIMS capability check still applies. Committed New approvals, sidecar aliases, and saved groups with a New or undecided parent must be resolved or removed before the override can be saved or used.

Provider and schema values are separate codes. A provider can register more than one schema. For example, the `afl_sth` registry record contains these pairs:

```yaml
metadata:
  type: shapeshifter-project
  data_provider_code: afl_sth
  provider_schema: isotope/glykou
```

```yaml
metadata:
  type: shapeshifter-project
  data_provider_code: afl_sth
  provider_schema: osteology/jan_stora
```

Choose a pair from the project creation dialog. An existing unbound project can receive its first pair in the Metadata tab. After the first successful assignment, both codes are shown as fixed values. Editing project YAML directly does not bypass the save rule and requires repository review.

### Examples

**Minimal Metadata:**
```yaml
metadata:
  type: 'shapeshifter-project'
```

**Full Metadata:**
```yaml
metadata:
  type: 'shapeshifter-project'
  name: "Archaeological Site Data Import"
  description: |
    Imports archaeological site data from multiple sources.
    Transforms data to match SEAD Clearinghouse schema.
  version: "2.1.0"
  data_provider_code: swedigarch
  provider_schema: archeobotany/arbodat-pilot
  default_entity: sample_data
  target_model: "@load: resources/target_models/sead_standard_model.yml"
  identity_overrides:
    site:
      identity_tracking: tracked
      reconciliation: allocate
```

## Entity Section

Each entity represents a table/dataset to be extracted and processed. Entities are processed in dependency order using topological sorting.

### Basic Entity Structure

```yml
entities:
  entity_name:
    # Identity & Keys
    public_id: string                       # Target system primary key name
    keys: [string, ...]                     # Natural (business) key columns
    
    # Data Selection
    source: string | null                   # Data: source entity or null for default source
    type: \"data\" | \"fixed\" | \"sql\"    # Data source type  (required)
    columns: [string, ...]                  # Columns to extract
    column_types: {string: string}          # Optional fixed-entity type declarations
    
    # Data quality
    drop_empty_rows: bool | [string, ...] | {string: [any, ...]}  # Empty row handling
    functional_dependency_check: bool       # Check functional dependency when dropping columns
    check_column_names: bool                # Validate column names match (SQL sources)
    
    # Filtering
    filters: [...]                          # Post-load data filters
    
    # Value Transformations
    replacements: {string: any}             # Value replacement rules (mapping/legacy/rule-list)
    
    # Relationships
    foreign_keys: [...]                     # Foreign key definitions
      ....
    depends_on: [string, ...]               # Dependency list
  
    # Transformations
    unnest: {...}                           # Unnesting configuration
    extra_columns: {...}                    # Additional columns to add
    drop_duplicates: bool | [string, ...]   # Duplicate handling
    
    # Data Sources
    data_source: string               # Named data source (for SQL)
    values: string | [...]            # Fixed values or SQL query
```

---

## Property Reference

### Identity Properties

Shape Shifter implements a three-tier identity system to support flexible data transformation and integration:

1. **system_id**: Standardized local auto-incrementing ID (always "system_id")
2. **keys**: Business/natural keys from source data
3. **public_id**: Target system primary key name (defines FK column names)

This architecture separates concerns between:
- **Local scope**: `system_id` for internal processing (1, 2, 3...)  
- **Business logic**: `keys` for entity identification in source data
- **Global scope**: `public_id` for target system integration and FK relationships

**Core link rule**: Core FK links use local `system_id` values. Their FK columns contain the referenced entity's local `system_id`, not an external ID. When an ID from the source is used for reconciliation, it can still be configured as a business key and mapped through the mapping sidecar (`shapeshifter.mapping.yml`).

The SEAD change-request ingester also supports a project-specific direct target-ID value for an eligible target-model FK. This changes only the FK value written to the change-request package; it does not create a Core link or change Core FK values.

#### `system_id` (Auto-Managed)
- **Type**: `string` (always "system_id")
- **Required**: Automatically managed by system
- **Description**: Standardized name for auto-incrementing integer IDs (1, 2, 3...). This column is always added automatically during data loading and is used for internal processing. When data is exported, this column is renamed based on the entity's `public_id` setting.
- **Import Rule**: By default, non-fixed entities (`sql`, `csv`, `xlsx`, `openpyxl`, `entity`) should omit `system_id` and let Shape Shifter generate it. Structural validation warns when a non-fixed entity lists `system_id` in `columns`; runtime preserves supplied values, but currently does not check them for positive, unique integer values. Use source-supplied IDs only when they are intentional and stable. Fixed entities have separate checks for explicit `system_id` values.
- **Behavior**:
  - Added automatically by all loaders (SQL, fixed, file)
  - When generated, numbered sequentially starting from 1
  - Column name is always "system_id" during processing
  - Renamed to `public_id` value during export/dispatch
  - Read-only in UI (cannot be edited)
  - **Fixed Entity Preservation**: For `type: fixed` entities, existing `system_id` values in the `values` array are **preserved** across edits. Only null values are filled with sequential IDs starting from max(existing) + 1. This ensures FK relationship stability when rows are added, deleted, or reordered.
- **Fixed Entity System ID Requirements**:
  - Must be positive integers (error if ≤ 0)
  - Must be unique (error if duplicates)
  - No null values allowed (error if null)
  - Validation: `FixedEntitySystemIdSpecification`
- **Example**: Not configured directly - automatically managed

#### `public_id`
- **Type**: `string`
- **Required**: **Yes** (error if missing for fixed entities, warning for others)
- **Description**: Serves dual purpose in the identity system:
  1. **Column Name**: Specifies the target system's PK column name (e.g., "location_id" in SEAD schema)
  2. **Column Values**: Holds mapped external IDs from the mapping sidecar (local business key → SEAD ID)
  
  Additionally, `public_id` determines FK column names in child entities to avoid `system_id` collision.
- **Import Rule**: Unlike `system_id`, `public_id` may be source-backed when the source actually provides that identifier. If the source does not provide it, the column is still part of the target schema and may be added or populated later in the pipeline.
  
- **FK Linking Process**:
  ```
  Parent (location):
    system_id: [1, 2, 3]           ← Local sequential
    location_name: ["Norway", ...]  ← Business key
    location_id: [162, 205, ...]    ← SEAD IDs from mapping sidecar
                 ↑ public_id column
  
  Child (site) after FK link:
    system_id: [1, 2, 3]           ← Local sequential
    location_name: ["Norway", ...]  ← Join key
    location_id: [1, 2, ...]        ← FK = parent's system_id values!
                 ↑ FK column name from parent's public_id
  ```
  
- **Example**:
  ```yaml
  public_id: site_id
  ```
- **Foreign Key Naming Convention**:
  When establishing foreign key relationships, the FK column in the child table is named after the parent entity's `public_id`:
  ```yaml
  # Parent entity
  site:
    public_id: site_id
    keys: ["site_code"]
  
  # Child entity - FK column will be named "site_id" (from parent's public_id)
  sample:
    public_id: sample_id
    keys: ["sample_code"]
    foreign_keys:
      - entity: site
        remote_keys: ["site_code"]
        local_keys: ["sample_site_code"]
        # Result: FK column named "site_id" containing parent's system_id values
  ```
- **Validation Rules**:
  - **Existence**: Error if missing (required for proper integration)
  - **Type**: Must be `string` (error if not)
  - **Naming Convention**: Error if doesn't end with `_id` suffix
  - **Uniqueness**: Each entity should have unique public_id (suggested validation)
- **Common Issues**:
  - Missing `public_id` prevents proper export and FK relationships
  - Not following `_id` naming convention violates schema expectations
  - Duplicate `public_id` names across entities causes confusion
- **Backward Compatibility**:
  Configurations using the deprecated `surrogate_id` field will automatically migrate to `public_id`:
  ```yaml
  # Old format (deprecated but still works)
  surrogate_id: site_id
  
  # Automatically migrated to:
  public_id: site_id
  ```

#### `foreign_key_value_sources`

Use this entity-level map when a source already contains an existing target ID for a direct target-model FK. The target model still defines the relationship and its requirements; the project declares how its source values are represented.

```yaml
metadata:
  target_model: "@load: resources/target_models/sead_standard_model.yml"

entities:
  location:
    columns: [location_type_id, location_name]
    foreign_key_value_sources:
      location_type: public_id
```

Here, `location.location_type_id` contains existing SEAD `location_type_id` values. The project does not add a Core `foreign_keys` link to `location_type` for this declaration.

- An omitted entry, or an explicit `system_id` entry, keeps the normal local-link behavior.
- `public_id` is valid only for a direct target-model FK without `via`. The referenced target entity must define `public_id` and `target_table`, and the source entity must output that target column. A Core `foreign_keys` link to the same target conflicts with `public_id` mode.
- The change-request ingester checks each packaged non-null value against the target table's integer public-ID column during both validation and ingestion. The check is read-only and mandatory; if the database lookup is unavailable or the ID is absent, the package fails. IDs for rows created by the same package must continue to use local `system_id` links.
- Missing values follow the target-model FK rules, including `required`, `required_when`, and `nullable`. Rows excluded from the package do not need a direct-ID lookup.
- The package manifest lists direct-ID FKs under `direct_target_id_foreign_keys`. Supplied FK values do not become mapping-sidecar links.

In the entity editor, open the **Basic** tab and use **Direct target IDs** to set these entries without editing YAML. The control is shown only when the target model declares a direct foreign key for the entity.

- Selecting a target writes `foreign_key_value_sources.<target>: public_id`; clearing it removes only that entry. The control never creates a project `foreign_keys` link or dependency, and it lists every direct target-model FK the target model declares, whether or not the source currently outputs the ID column.
- A choice whose target already has a project `foreign_keys` link is disabled until that link is removed. With no target model configured, the control stays disabled.
- Entries set to `system_id`, targets the model does not declare, and unrecognized values stay visible under **Preserved value sources** with an explanation; changing or removing them requires YAML editing.
- When the source does not output the target ID column, validation reports `DIRECT_FK_OUTPUT_COLUMN_MISSING` naming the entity and the column, and the expanded issue offers **Open column settings** to open the entity's column fields.

The declaration is not a shared target-model setting and does not waive a target entity's independent `required: true` project requirement.

#### `surrogate_id` (Deprecated - Use `public_id`)
- **Status**: **DEPRECATED** - Use `public_id` instead
- **Type**: `string`
- **Required**: No (automatically migrates to `public_id`)
- **Description**: Legacy field name for primary key configuration. When present, values are automatically migrated to `public_id` during project loading.
- **Migration**: 
  ```yaml
  # Before (old config)
  entities:
    my_entity:
      surrogate_id: entity_id
  
  # After (recommended)
  entities:
    my_entity:
      public_id: entity_id
  ```
- **Note**: Both fields are accepted for backward compatibility, but `public_id` takes precedence if both are present.

#### `keys`
- **Type**: `list[string]`
- **Required**: Yes (field must exist, but can be empty list)
- **Description**: Natural/business key columns that uniquely identify rows in the source data. Used for duplicate detection and foreign key relationships. These are the "real world" identifiers from your source system (e.g., sample codes, site names).
- **Order matters for SIMS**: A SEAD Change Request run registers this ordered list as the provider-scope business-key contract before identity work. Two projects that share a provider scope must declare the same key names in the same order; SIMS rejects a different list or order and the run stops without sending identity work.
- **Example**:
  ```yaml
  keys: ["ProjektNr", "Befu"]
  ```
- **Validation Rules**:
  - **Existence**: Error if field is missing
  - **Type**: Must be `list[string]` (error if not)
  - **Empty Keys**: Warning if empty list `[]`
  - **String Items**: Each item must be a string (error if not)
  - **Column Existence**: Keys should exist in `columns` or be generated fields (suggested validation)
- **Common Issues**:
  - Empty keys prevent proper duplicate detection
  - Keys not matching actual columns cause linking failures
- **Key values must be present and unique**: Every key column needs a value in every row, and each key combination may appear only once. The one exception is a column listed in [`nullable_keys`](#nullable_keys). A value is missing when it is null, NaN, empty, or only whitespace. Zero and `"0"` are present values. The check runs after `drop_empty_rows`, so a row that `drop_empty_rows` removes is not checked.
  - **Bound project** (`metadata` has both `data_provider_code` and `provider_schema`): a missing or repeated key value is an error. Normalization stops with a message that names the entity, the column, the number of rows and the first row. Data validation reports a missing value as an error `MISSING_KEY_VALUE`. The editor preview and data validation still show every row.
  - **Unbound project**: normalization only logs a repeated key, and a missing key value is reported as a warning (`MISSING_KEY_VALUE` in data validation).
  - **Any project**: data validation reports repeated keys as the error `NON_UNIQUE_KEYS`.
  - **Inline fixed rows**: structural validation checks the key columns in `values` with the same rule, as an error for a bound project and a warning for an unbound one. The managed `system_id` and `public_id` columns are not checked, because `public_id` is filled in later.
  - **Saving a fixed entity** compares its rows with the mapping sidecar by key, so a missing key value also stops the save.
  - **Change Request dispatch** applies the same rule and also rejects key types it cannot serialize, such as a datetime without a timezone.
- **Fixing a missing key value**: fill in the source value, choose keys that are always populated, or declare the column in [`nullable_keys`](#nullable_keys) when the provider really has no value. Do not replace nulls with a placeholder in the query: the check then passes, and the placeholder is copied into any column that reads the key. Changing `keys` of a bound project is an identity change; see the provider binding notes above.
- **Links on keys**: when a foreign key joins on keys that are guaranteed to be present, `null_keys_equal` is not needed. Keep it only for join keys that can really be null.

#### `nullable_keys`
- **Type**: `list[string]`
- **Required**: No (default: empty list)
- **Description**: Business key columns that may hold a missing value. Use it when the provider has rows with no value in a key column and the row must still be identified by its other key columns. The missing values stay `NULL` in the data; nothing is written in their place.
- **Example**:
  ```yaml
  keys: [sample_name, material, species]
  nullable_keys: [material, species]
  ```
- **Validation Rules** (structural validation; every error names the entity and the field `nullable_keys`):
  - A listed column that is not in `keys` is an error.
  - A list that covers every column in `keys` is an error. At least one key column must always have a value.
  - A fixed entity cannot declare `nullable_keys`. Fixed entities keep their own key rules.
  - The value must be a list of strings. An empty list is valid.
- **What changes for a declared column**:
  - **Normalization** accepts a missing value in a provider-bound project. Every kind of missing value (null, NaN, empty text, whitespace-only text) counts as one value, and is written as `NULL`. Two rows that differ only in the kind of missing value are repeated rows, and normalization, `NON_UNIQUE_KEYS` in data validation and the Change Request key check all report them. A row in which every key column is missing is an error.
  - **Data validation** reports one `MISSING_KEY_VALUE` warning for each declared column, with the number of missing values. A missing value in an undeclared key column is still an error in a bound project.
  - **Business ID**: the missing value becomes the part `[column, "null", ""]`. The IDs of rows without a missing key value do not change. The list in `nullable_keys` is not part of the SIMS contract, which stays the ordered `keys` list.
  - **Links**: a foreign key that joins on a declared column needs `constraints: {allow_null_keys: true}`; see [`allow_null_keys`](#allow_null_keys).
  - **Output expectations**: `distinct_key_count` counts a row with a missing value in a declared column, with the missing value as one key value.
- **Do not use a placeholder**: Do not write a text such as `unknown` or `<missing>` in place of a missing value. The text becomes a real value in the data, in the business ID and in SEAD.
- **Parent entities**: when a separate entity is built from a column that can be empty, do not declare the column nullable on that parent. Remove the empty row with `drop_empty_rows`, and let the child's link stay empty:
  ```yaml
  entities:
    abundance_element:
      type: entity
      source: raw
      columns: [element_name]
      keys: [element_name]
      public_id: abundance_element_id
      drop_empty_rows: [element_name]      # no parent row for a missing element
    abundance:
      type: entity
      source: raw
      columns: [sample_name, element_name, count]
      keys: [sample_name, element_name]
      nullable_keys: [element_name]
      public_id: abundance_id
      foreign_keys:
        - entity: abundance_element
          local_keys: [element_name]
          remote_keys: [element_name]
          how: left
          constraints:
            allow_null_keys: true          # abundance_element_id stays NULL for these rows
  ```
- **Limit at dispatch**: `nullable_keys` lets a row with a missing key value be identified. It does not make the target column optional. If the missing value ends up in a target column that is not nullable, such as a required foreign key (`taxon_id`), the Change Request reports it before SIMS is called and the whole Change Request is not dispatched until the values are supplied or the rows are removed.

---

#### Three-Tier Identity System: Complete Example

```yaml
entities:
  # Parent entity with natural key
  site:
    type: sql
    data_source: my_database
    query: SELECT * FROM sites
    public_id: site_id           # Target PK name
    keys: ["site_code"]          # Business key from source
    columns:
      - site_code
      - site_name
      - location
  
  # Child entity referencing parent
  sample:
    type: sql
    data_source: my_database
    query: SELECT * FROM samples
    public_id: sample_id          # Target PK name
    keys: ["sample_code"]         # Business key from source
    columns:
      - sample_code
      - sample_name
      - parent_site_code
    foreign_keys:
      - entity: site
        remote_keys: ["site_code"]     # Match parent's business key
        local_keys: ["parent_site_code"] # Local column with parent's business key
        # Result: Creates FK column "site_id" (from parent's public_id)
        #         containing parent's system_id values (1, 2, 3...)
```

**Processing Flow**:
1. **Load**: `site` loaded with `system_id=1,2,3...` and `site_code` from source
2. **Link**: `sample` FK created:
   - Column name: `site_id` (from parent's `public_id`)
   - Column values: Parent's `system_id` (matched via `keys`)
3. **Export**: 
   - `site`: `system_id` column renamed to `site_id`
   - `sample`: `system_id` renamed to `sample_id`, FK `site_id` preserved

**Critical Architectural Principle**: 
- **All relationships use local `system_id` values** - FK columns contain parent's `system_id` (1, 2, 3...), never external IDs
- **FK column naming**: Child FK column = parent's `public_id` (avoids `system_id` collision)
- **SEAD ID mapping**: Applied separately via the mapping sidecar (`shapeshifter.mapping.yml`) as a decoration step
- **Local domain integrity**: All processing happens with sequential integer references

---

#### FK Pattern: Pre-existing External IDs

**Problem**: Sometimes an entity already contains FK values from the external target system (e.g., SEAD IDs hardcoded in a fixed entity). How should you configure the FK when the child already has the parent's external IDs?

**Solution**: Separate the external ID (business key) from the local FK reference by using a different column name for the external ID.

**Example Scenario**:
```yaml
# Parent entity loaded from SEAD database
method_group:
  type: sql
  public_id: method_group_id
  keys: [method_group_id]        # SEAD IDs are the business keys
  columns: [group_name, description]
  data_source: sead
  query: select "method_group_id", "group_name", "description" from tbl_method_groups
  # Result: system_id=[1, 2, 3], method_group_id=[17, 23, 45]

# Child entity with pre-existing SEAD IDs (WRONG approach)
method:
  type: fixed
  public_id: method_id
  columns: [method_id, method_name, method_group_id]
  values:
    - [105, "Altitude", 17]      # 17 is SEAD method_group_id
    - [76, "Local grid", 23]     # 23 is SEAD method_group_id
  foreign_keys:
    - entity: method_group
      local_keys: [method_group_id]
      remote_keys: [method_group_id]
      # ❌ PROBLEM: method_group_id contains SEAD IDs (17, 23)
      # but FK linking expects to add a column with system_id values (1, 2, 3)
      # This causes name collision!

# Child entity with pre-existing SEAD IDs (CORRECT approach)
method:
  type: fixed
  public_id: method_id
  columns: [method_id, method_name, sead_method_group_id]  # ← Renamed!
  values:
    - [105, "Altitude", 17]      # 17 is SEAD method_group_id
    - [76, "Local grid", 23]     # 23 is SEAD method_group_id
  foreign_keys:
    - entity: method_group
      local_keys: [sead_method_group_id]   # ← Join on business key
      remote_keys: [method_group_id]       # ← Parent's business key
      # ✅ Result: FK adds new column "method_group_id" with system_id values
      # Final columns: [..., sead_method_group_id, method_group_id]
      # sead_method_group_id: [17, 23]     ← Preserved external IDs
      # method_group_id: [1, 2]             ← Local FK references
```

**Key Points**:
1. **Rename the pre-existing column** to distinguish it from the FK column that will be added (e.g., `method_group_id` → `sead_method_group_id`)
2. **Join on business keys**: Use `local_keys: [sead_method_group_id]` and `remote_keys: [method_group_id]` to join on the external IDs
3. **FK linking adds new column**: The FK process will add a new column named `method_group_id` (from parent's `public_id`) containing parent's `system_id` values
4. **Both columns preserved**: You maintain both the external ID (for reference/debugging) and the local FK reference (for processing)

**When to use this pattern**:
- ✅ Fixed entities with hardcoded references to external systems (SEAD, taxonomy databases, etc.)
- ✅ When you need to preserve external IDs for reconciliation or debugging
- ✅ When the external ID is part of the entity's definition (not derived from processing)

**When NOT to use this pattern**:
- ❌ For normal FK relationships where the child doesn't pre-contain parent references
- ❌ When the FK values will be populated during processing (use standard FK linking without pre-existing column)

---

### Data Source Properties

#### `source`
- **Type**: `string | null`
- **Required**: No (defaults to root survey data)
- **Description**: Specifies which entity's output should be used as input. `null` or omitted means use the root source data.
- **Example**:
  ```yaml
  # Use output from 'method' entity as source
  source: method
  
  # Use root survey data (default)
  source: null
  ```
- **Validation Rules**:
  - **Type**: Must be `string` or `null`
  - **Context-Dependent**:
    - **When `type: fixed`**: Should be empty/null (warning if set, value ignored)
    - **When `type: sql`**: Should be empty/null (warning if set, value ignored)
    - **When `type: entity`**: Can reference another entity name
  - **Entity Existence**: If string, must reference an existing entity in the project (error if not)
  - **Circular Dependencies**: Source entity must not create circular dependency chain (error)
- **Common Issues**:
  - Referencing non-existent entities
  - Creating circular dependencies through source chains
- **Suggested Additional Validation**:
  - Warn if source entity is processed after current entity in dependency order
  - Validate that source entity produces compatible output columns
#### `type`
- **Type**: `"entity" | "fixed" | "sql" | "merged"`
- **Required**: No (defaults to `"entity"`)
- **Description**: 
  - `"entity"`: Extract from source data (spreadsheet or another entity)
  - `"fixed"`: Use fixed/hardcoded values defined in `values`
  - `"sql"`: Execute SQL query against a data source (requires `data_source` and `query`). Use `data_source: "@internal"` to query already-processed Shape Shifter entities via the built-in DuckDB engine.
  - `"merged"`: Merge multiple source entities into a single parent entity with branch tracking (requires `branches`)
- **Requirements by Type**:
  - `type: fixed` → requires `values` (list of lists)
  - `type: sql` → requires `data_source` and `query`
  - `type: entity` → uses `source` (defaults to root data if omitted)
  - `type: merged` → requires `branches` (list of branch configurations)
- **Example**:
  ```yaml
  # Fixed lookup table
  type: fixed
  values:
    - ["value1", "desc1"]
    - ["value2", "desc2"]
  
  # SQL query against external database
  type: sql
  data_source: sead
  query: |
    select id, name
    from tbl_dimensions
  
  # SQL query over already-processed entities (built-in DuckDB engine)
  type: sql
  data_source: "@internal"
  depends_on: [site, sample]
  query: |
    SELECT s.site_name, COUNT(sa.system_id) AS sample_count
    FROM site s
    JOIN sample sa ON sa.site_id = s.system_id
    GROUP BY s.site_name
  ```
- **Validation Rules**:
  - **Type**: Must be one of `"entity"`, `"fixed"`, `"sql"`, or `"merged"` if provided
  - **Default**: Defaults to `"entity"` if omitted
  - **Context-Dependent Requirements**:
    - **When `type: fixed`**:
      - `values` field is required (error if missing)
      - `values` must be non-empty (error if empty)
      - `columns` field is required (error if missing)
      - `source` should be empty (warning if set)
      - `data_source` should be empty (warning if set)
      - `query` should be empty (warning if set)
    - **When `type: sql`**:
      - `data_source` is required (error if missing)
      - `query` is required (error if missing)
      - If `data_source` is not `"@internal"`, it must exist in `options.data_sources` (error if not)
      - `source` should be empty (warning if set)
      - `values` should be empty (warning if set)
    - **When `type: sql` with `data_source: "@internal"`**:
      - `query` is executed against the in-memory DuckDB workspace (already-processed entities)
      - `depends_on` should list all entities referenced in the query
      - No entry in `options.data_sources` is required
    - **When `type: entity`**:
      - Can use `source` field to reference another entity
      - Should not have `values`, `data_source`, or `query` (warning if present)
    - **When `type: merged`**:
      - `branches` field is required (error if missing)
      - `branches` must be non-empty list (error if empty)
      - `public_id` is required (error if missing)
      - `source` should be empty (warning if set)
      - `values` should be empty (warning if set)
      - `data_source` should be empty (warning if set)
      - `query` should be empty (warning if set)
      - `columns` should be empty (warning if set)
- **Common Issues**:
  - Missing required fields for entity type
  - Conflicting fields (e.g., both `values` and `query`)
- **Suggested Additional Validation**:
  - Validate SQL query syntax for `type: sql` entities
  - Check that fixed values structure matches columns count

#### `data_source`
- **Type**: `string`
- **Required**: Yes when `type: sql`; No for other types
- **Description**: Name of the data source connection defined in `options.data_sources`. The data source specifies database connection parameters (host, database, credentials, driver, etc.).
- **Example**:
  ```yaml
  data_source: sead  # Must be defined in options.data_sources
  ```
- **Validation Rules**:
  - **Existence in Options**: Must exist in `options.data_sources` configuration (error if not)
  - **Type**: Must be a non-empty `string`
  - **Context-Dependent**:
    - **When `type: sql`**: Required (error if missing)
    - **When `type: fixed`**: Should be empty (warning if set)
    - **When `type: entity`**: Should be empty (warning if set)
  - **Append Configurations**: Also validated for each append item with `type: sql`
- **Common Issues**:
  - Typos in data source name
  - Referencing data source before it's defined in options
  - Missing data source configuration in `options.data_sources`
- **Suggested Additional Validation**:
  - Test database connection during validation
  - Warn if data source credentials are missing environment variables
  ```

#### `query`
- **Type**: `string`
- **Required**: Yes when `type: sql`; No for other types
- **Description**: SQL query string to execute against the data source. Typically uses multi-line format with `|` or `>` for readability.
- **Example**:
  ```yaml
  type: sql
  data_source: arbodat_data
  query: |
    select column1, column2
    from table_name
    where condition = true
  ```
- **Validation Rules**:
  - **Type**: Must be a non-empty `string`
  - **Context-Dependent**:
    - **When `type: sql`**: Required (error if missing)
    - **When `type: fixed`**: Should be empty (warning if set)
    - **When `type: entity`**: Should be empty (warning if set)
  - **Non-Empty**: Must contain actual SQL text (error if empty)
  - **Append Configurations**: Also validated for append items with `type: sql`
- **Common Issues**:
  - Empty query string
  - SQL syntax errors (not detected until execution)
  - Query column count/names not matching entity configuration
- **Suggested Additional Validation**:
  - Basic SQL syntax validation
  - Dry-run query to verify column names and count
  - Validate query doesn't contain dangerous operations (DROP, DELETE without WHERE, etc.)

#### `values`
- **Type**: `list[list[any]]` or `list[any]` (for single-column tables)
- **Required**: Yes when `type: fixed`; No for other types
- **Description**: 2D array of fixed values for lookup tables. Each inner list represents a row of data. For fixed entities, value typing is enforced at load, validation, and save time.
- **Example**:
  ```yaml
  # Multi-column fixed values
  values:
    - ["value1", "desc1", 1]
    - ["value2", "desc2", 2]
  
  # Single-column fixed values (automatically wrapped)
  values: ["value1", "value2", "value3"]
  ```
- **Validation Rules**:
  - **Context-Dependent**:
    - **When `type: fixed`**: Required (error if missing), must be non-empty (error if empty)
    - **When `type: sql`**: Should be empty (warning if set)
    - **When `type: entity`**: Should be empty (warning if set)
  - **Type**: Must be a `list` (error if not)
  - **Non-Empty**: Must contain at least one value/row (error if empty)
  - **Structure Validation**:
    - **Multi-column**: Each row must be a list with length matching `columns` count (error if mismatch)
    - **Single-column**: If values are primitives (not lists), `columns` must have exactly 1 item (error if not)
  - **Consistency**: All rows should have the same number of columns (error if inconsistent)
  - **Fixed-Entity Type Rules**:
    - Columns ending with `_id` default to integer semantics when `type: fixed`
    - Empty string values in fixed entities normalize to `null`
    - Coercible integer strings such as `"53"` normalize in memory to `53` during project load
    - Whole-number floats such as `53.0` normalize to `53`. Saved data files can hold IDs this way, because an integer column with empty cells is stored as floats. Floats such as `53.5` are rejected
    - Invalid non-empty `_id` values such as `"53.0"`, `"abc"`, or booleans are rejected rather than coerced to `null`
    - Successful load-time normalizations are surfaced in the UI and are only written back to YAML on explicit save
  - **Append Configurations**: Also validated for append items with `type: fixed`
- **Common Issues**:
  - Column/row count mismatch
  - Empty values list
  - Mixed row structures (some lists, some primitives)
  - Missing `columns` configuration
  - String values in `_id` columns causing load-time normalization warnings
- **Suggested Additional Validation**:
  - Warn if values contain duplicate rows (when keys are defined)
  - Validate data types match expected column types
- **Example**:
  ```yaml
  type: fixed
  public_id: contact_type_id
  columns: ["contact_type_name", "description", "sead_contact_group_id"]
  values:
    - ["Type A", "Description A", 17]
    - ["Type B", "Description B", "18"]  # normalized in memory on load; persisted on explicit save
  ```

#### `column_types`
- **Type**: `dict[string, string]`
- **Required**: No
- **Description**: Optional explicit type declarations for `type: fixed` entities. When present, declared types override both project-level fixed-entity conventions and the built-in `_id` inference. This is useful for non-`_id` fixed columns that should be validated as `int`, `float`, `bool`, or `date` instead of the default undeclared behavior.
- **Allowed Values**: `int`, `string`, `float`, `bool`, `date`
- **Example**:
  ```yaml
  type: fixed
  public_id: method_id
  columns: ["label", "rank", "created_at", "is_active"]
  column_types:
    rank: int
    created_at: date
    is_active: bool
  values:
    - ["Sampling", 1, "2026-05-19", true]
    - ["Collecting", "2", "2026-05-20", "false"]
  ```
- **Validation Rules**:
  - Applies only to `type: fixed` entities
  - Keys must match declared columns (error if unknown column is listed)
  - Values must use the allowlist above (error on unsupported types such as `integer`)
  - Precedence is explicit: `column_types` first, then `options.fixed_entity_types.conventions`, then built-in `_id -> int`, then no inferred type for other undeclared columns
- **Common Issues**:
  - Declaring a column name that is not present in `columns`
  - Using unsupported type names such as `integer` instead of `int`
  - Forgetting that declared types affect both load-time coercion and save-time validation

#### `branches`
- **Type**: `list[BranchConfig]`
- **Required**: Yes when `type: merged`; Should be empty for other types
- **Description**: Defines the branch configurations for a merged entity. Each branch represents a source entity whose data will be merged into the parent entity with branch tracking. The merged entity will contain all rows from all branches, with an additional discriminator column indicating which branch each row came from, plus sparse foreign key columns for each branch's source entity.

- **Branch Configuration Structure**:
  ```yaml
  branches:
    - name: string           # Branch identifier (required, must be unique within entity)
      source: string         # Source entity name (required, must exist)
      keys: list[string]     # Business keys for deduplication (optional, defaults to [])
  ```

- **Example**:
  ```yaml
  # Merged parent entity combining dendro and ceramics analysis entities
  analysis_entity:
    type: merged
    public_id: analysis_entity_id
    branches:
      - name: dendro
        source: dendro_analysis
        keys: [sample_name]
      - name: ceramics
        source: ceramics_analysis
        keys: [sample_name]
  ```

- **Processing Behavior**:
  1. **Branch Discriminator**: Adds a column named `{entity}_branch` (e.g., `analysis_entity_branch`) with values matching branch names ("dendro", "ceramics")
  2. **Foreign Key Propagation**: For each branch, adds a sparse FK column named after the source entity's `public_id` (e.g., `dendro_id`, `ceramics_id`)
  3. **Data Merging**: Concatenates all branch source data into a single table with branch tracking
  4. **Null Handling**: Each row only populates the FK column for its branch; other branch FK columns are NULL (using pandas Int64 nullable type)

- **Validation Rules**:
  - **Required Fields**: Each branch must have `name` and `source` (error if missing)
  - **Branch Names**: Must be unique within the entity (error if duplicate)
  - **Source Existence**: Each `source` must reference an existing entity in the project (error if not found)
  - **Source Public ID**: Each source entity must have `public_id` defined (error if missing)
  - **Type Check**: `type` must be `"merged"` when `branches` is defined (error otherwise)
  - **Mutual Exclusion**: Cannot combine `branches` with `values`, `data_source`, `query`, or `source` (error)

- **Use Cases**:
  - **Parent Entities**: Merge multiple analysis types (dendro, pollen, ceramics) into a unified `analysis_entity` with branch tracking
  - **Heterogeneous Data**: Combine entities with different column sets but shared identity (sample analysis from different labs)
  - **Branch-Specific FKs**: Maintain relationships to different source entities based on data origin

- **Common Patterns**:
  ```yaml
  # Pattern 1: Analysis entities with different methods
  analysis_entity:
    type: merged
    public_id: analysis_entity_id
    branches:
      - name: abundance
        source: abundance_analysis
        keys: [sample_id]
      - name: dating
        source: dating_analysis
        keys: []
  
  # Pattern 2: Mixed data sources (fixed + entity)
  location:
    type: merged
    public_id: location_id
    branches:
      - name: field_data
        source: field_locations    # From spreadsheet
        keys: [location_code]
      - name: database
        source: sead_locations     # From SQL query
        keys: [sead_location_id]
  ```

- **Example Output Structure**:
  ```yaml
  # Input configuration
  analysis_entity:
    type: merged
    public_id: analysis_entity_id
    branches:
      - name: dendro
        source: dendro            # dendro.public_id = "dendro_id"
      - name: ceramics
        source: ceramics          # ceramics.public_id = "ceramics_id"
  
  # Resulting DataFrame columns:
  # - system_id: 1, 2, 3, 4...                    (local sequential)
  # - analysis_entity_id: 1, 2, 3, 4...          (public_id column)
  # - analysis_entity_branch: "dendro", "dendro", "ceramics", "ceramics"...
  # - dendro_id: 1, 2, NULL, NULL...              (sparse FK, Int64 nullable)
  # - ceramics_id: NULL, NULL, 1, 2...            (sparse FK, Int64 nullable)
  # - [other columns from sources...]
  ```

- **Common Issues**:
  - Missing `public_id` on source entities (required for FK column naming)
  - Duplicate branch names (must be unique)
  - Circular dependencies (branch source cannot depend on merged entity)
  - Conflicting column names from different branches (later branches overwrite)

- **Best Practices**:
  - Use descriptive branch names that indicate data origin ("field_survey", "lab_analysis")
  - Ensure source entities have compatible schemas (or handle column conflicts explicitly)
  - Always define `public_id` on merged entities (required for FK relationships)
  - Use `keys` for deduplication when branch sources may have duplicates
  - Document the meaning of each branch in entity comments

---

### Column Selection Properties

### Canonical Pattern: Derived Values With `extra_columns`

Use `extra_columns` as the default place for lightweight derived values.

This is the canonical mechanism for four common cases:

- **Direct copy**: Rename or preserve an existing column under a new name
- **Constant**: Add the same literal value to every row
- **Interpolation**: Build a text value from one or more columns using `{column_name}` placeholders
- **Formula**: Apply a small transformation with the DSL syntax that starts with `=`

#### Which Mechanism Should I Use?

- **Copy** when you just need another column name for an existing value
- **Constant** when every row should receive the same value, `null`, number, or boolean
- **Interpolation** when you are assembling a label, synthetic identifier, or display string from several columns
- **Formula** when interpolation is not enough and you need a small expression such as `upper(...)`, `trim(...)`, `substr(...)`, `coalesce(...)`, `map_value(...)`, `replace(...)`, `regex_replace(...)`, `regex_extract(...)`, `split_part(...)`, `concat_ws(...)`, or `to_decimal(...)`

Quick examples:

- **Copy**: `feature_type_name: "BefuTyp"`
- **Constant**: `dataset_type_id: 4`
- **Interpolation**: `sample_label: "{trench}-{context}-{sample_id}"`
- **Formula**: `clean_name: "=trim(upper(taxon_name))"`

In practice, `extra_columns` should be the first thing you reach for when the value belongs to the current entity and can be expressed from columns already flowing through the pipeline. If the problem is really about linking entities, reshaping rows, or choosing a different source, use the corresponding relationship or transformation feature instead.

**Canonical Example:**

```yaml
entities:
  sample:
    type: data
    table: tbl_sample
    columns: [sample_id, trench, context, taxon_name, analyst_name]
    extra_columns:
      # Direct copy
      source_sample_id: "sample_id"

      # Constant
      record_type: "botanical_sample"

      # Interpolation
      sample_label: "{trench}-{context}-{sample_id}"

      # Formula
      analyst_display: "=coalesce(analyst_name, concat('Unknown analyst for sample ', sample_id))"
```

**Example: Interpolation-Heavy Synthetic Labels**

Use interpolation when the main job is to assemble readable text from columns that already exist.

```yaml
entities:
  context_sample:
    type: data
    table: tbl_context_samples
    columns: [site_code, trench, context, sample_id, fraction]
    extra_columns:
      sample_label: "{site_code}-{trench}-{context}-{sample_id}"
      fraction_label: "{sample_id}:{fraction}"
      import_note: "Imported sample {sample_id} from context {context} in trench {trench}"
```

This is usually easier to read and maintain than a formula when you only need string assembly.

**Example: Formula-Heavy Lightweight Cleanup**

Use a formula when you need a small transformation step rather than plain text assembly.

```yaml
entities:
  taxa:
    type: data
    table: tbl_taxa
    columns: [taxon_name, taxon_author, preferred_name, specimen_code]
    extra_columns:
      normalized_taxon_name: "=trim(upper(taxon_name))"
      display_name: "=coalesce(preferred_name, concat(trim(taxon_name), ' ', trim(taxon_author)))"
      specimen_prefix: "=substr(specimen_code, 0, 3)"
```

This is the right fit when the derived value depends on cleanup, fallback handling, or small string operations.

**Example: Exact Categorical Mappings**

Use `map_value` to map whole input values to typed literals. It does not replace substrings.

```yaml
entities:
  sample:
    type: data
    table: tbl_sample
    columns: [sample_type]
    extra_columns:
      sample_type_id: "=map_value(sample_type, 'artificial', 1, 'natural', 2)"
      sample_type_id_with_fallback: "=map_value(sample_type, 'artificial', 1, 'natural', 2, 0)"
```

Provide one or more key/value pairs. Mapping keys, mapped values, and an optional final fallback must be literals; mapped values and fallbacks keep their types. Append the fallback after the last complete pair. Calls without a fallback have an odd number of total arguments; calls with a fallback have an even number. Null inputs pass through as null. An unmapped non-null input raises an evaluation error unless a fallback is supplied. Null mapping keys are not allowed.

When the result is used for a foreign-key link, the existing FK linker still creates and validates that relationship. `map_value` only produces the value used by the link.

**Authoring Notes:**

- Interpolation is usually the best fit for synthetic labels and identifiers because the YAML stays easy to read.
- Formula expressions are better for small transformations than for large business rules.
- To store a literal string that must start with `=`, escape it as `==value`.
- Interpolated values are null-safe and may be re-evaluated later if referenced columns appear after linking or unnesting.
- Formula expressions are evaluated from the columns available at evaluation time, so referenced columns must already exist when the formula runs.

#### `columns`
- **Type**: `list[string] | string`
- **Required**: Recommended (error if missing for most entity types)
- **Description**: List of columns to extract from the source. Can also reference other entity properties using `@value:` syntax.
- **Example**:
  ```yaml
  # Explicit list
  columns: ["ArchDat", "ArchDat_Beschreibung"]
  
  # Reference another entity's keys
  columns: "@value: entities.site.keys"
  ```
- **Validation Rules**:
  - **Existence**: Error if field is missing (for most entities)
  - **Type**: Must be `list[string]` or a `string` (for `@value:` references) (error if not)
  - **String Items**: Each item in list must be a string (error if not)
  - **Context-Dependent**:
    - **When `type: fixed`**: Required (error if missing)
    - **When `type: sql`**: Recommended (warning if missing)
    - **When `type: entity`**: Recommended (warning if missing)
  - **Reference Resolution**: If using `@value:` syntax, the referenced path must exist (error if not)
  - **Fixed Values**: For `type: fixed`, column count must match values row width (error if mismatch)
- **Common Issues**:
  - Missing columns configuration
  - Column names not matching source data
  - Incorrect `@value:` reference paths
  - Mismatch between columns and values for fixed entities
- **Suggested Additional Validation**:
  - Warn if columns reference non-existent source columns (for data/SQL types)
  - Validate column name uniqueness
  - Check for reserved column names (surrogate_id, etc.)

#### `extra_columns`
- **Type**: `dict[string, string | Any]`
- **Required**: No
- **Description**: Additional columns to add to the entity. This is the canonical derived-value mechanism for entity-level copies, constants, interpolated strings, and lightweight formulas. Keys are new column names. Values can be:
  - A source column name (string) - copies that column
  - An interpolated string using `{column_name}` placeholders - derives a value from one or more columns
  - A formula expression starting with `=` - evaluates a DSL expression for string transformations
  - Any other value - creates a constant column with that value
  - Applies to any entity type, not only SQL-backed entities
- **Example**:
  ```yaml
  extra_columns:
    # Copy BefuTyp column to new column
    feature_type_name: "BefuTyp"
    # Build a derived string from multiple source columns
    analysis_entity_value: "{PCODE}|{Fraktion}|{cf}|{RTyp}|{Zust}"
    # DSL formula for uppercase initials
    initials: "=concat(upper(substr(first_name, 0, 1)), upper(substr(last_name, 0, 1)))"
    # DSL formula with coalesce for null handling
    display_name: "=coalesce(preferred_name, concat(first_name, ' ', last_name))"
    # Replace a sentinel value used as missing marker
    status_clean: "=replace(status, 'N/A', '')"
    # Extract a numeric code embedded in a source ID string (e.g. 'SITE-042' → '042')
    site_code: "=regex_extract(site_id, '[0-9]+')"
    # Extract a named capture group to pull a prefix
    country_code: "=regex_extract(location_key, '^([A-Z]{2})', 1)"
    # Extract a named capture group by name instead of index
    site_code_named: "=regex_extract(site_id, 'SITE-(?P<num>[0-9]+)', 'num')"
    # Read the 3rd comma-separated field, trimmed
    field_3: "=trim(split_part(composite_key, ',', 3))"
    # Join optional parts with a separator, skipping nulls
    tag_list: "=concat_ws(',', tag_a, tag_b, tag_c)"
    # Strip a case-insensitive word with one regex call
    lab_id_clean: "=regex_replace(lab_id, '(?i)okänd', '')"
    # Convert a float measurement column to Decimal with 4 decimal places
    latitude_decimal: "=to_decimal(latitude, 4)"
    # Create constant null column
    feature_type_description: null
    # Create constant value column
    dataset_type_id: 4
  ```
- **Filling `public_id` From a Source Column**: An extra column may have the name of the entity's `public_id`. Use this when the source holds the target system's ID under another name:
  ```yaml
  taxa_tree_genus:
    type: openpyxl
    public_id: genus_id
    columns: [sead_genus_id, genus_name]
    extra_columns:
      genus_id: sead_genus_id
  ```
  A row with an ID refers to an existing record in the target system. A row without one is new. A committed link in the mapping sidecar replaces the copied ID. Structural validation reports an error when:
  - `columns` also lists the `public_id`
  - the entity has type `fixed` or `merged`, or has `append`
  - the entity has `unnest` and `id_vars` does not list the `public_id`
  - the `public_id` is also `system_id`, or the unnest `var_name` or `value_name`
  - the value is a constant
  - the value is plain text that does not name a column read from the source, for example a misspelled name, another extra column, or a column added by a foreign key or by unnest
  - the entity has `unnest` and the formula or `{column}` text needs a column that does not exist before unnest, such as an unnest output or a foreign key column

  If the entity lists no `columns`, the name of the source column cannot be checked, and validation gives a warning. Another extra column or an unnest output is still an error.
- **DSL Formula Syntax** (formula expressions starting with `=`):
  - **Grammar**: `=function(arg1, arg2, ...)` where args can be column names, literals, or nested function calls
  - **Escaping**: Use `==literal` to store a string constant that must start with `=`; it is unescaped to `=literal`
  - **Available Functions**:
    - `concat(...)` - Concatenate arguments as strings (null-safe, treats nulls as empty strings)
    - `upper(str)` - Convert to uppercase
    - `lower(str)` - Convert to lowercase
    - `trim(str)` - Remove leading/trailing whitespace
    - `substr(str, start, length)` - Extract substring (0-indexed)
    - `coalesce(...)` - Return first non-null value
    - `replace(str, old, new)` - Replace all occurrences of substring `old` with `new` (literal, not regex)
    - `regex_replace(str, pattern, replacement)` - Replace all matches of regex `pattern` with `replacement`; a null `replacement` deletes the matches
    - `regex_extract(str, pattern[, group])` - Extract first regex match; `group` selects capture group by integer index (default 0 = full match) or by name for `(?P<name>...)` groups; returns null when no match
    - `split_part(str, separator, n)` - Return the 1-based `n`-th field of `str` split on the literal `separator`; out-of-range indexes return null; fields are not trimmed, so wrap in `trim()` when needed
    - `concat_ws(separator, ...)` - Join non-null arguments with the literal `separator`; null arguments are skipped (unlike `concat`, which renders them as empty strings); returns null when all arguments are null
    - `to_decimal(value[, precision])` - Convert a numeric value (float, int, str, Decimal) or null to `Decimal` rounded to `precision` decimal places (default 10)
    - `to_int(value)` - Convert value to int; null/NaN pass through as null
    - `to_float(value)` - Convert value to float; null/NaN pass through as null
    - `to_str(value)` - Convert value to string; null/NaN pass through as null
    - `to_date(value[, format])` - Parse string to `date` using `format` (default `%Y-%m-%d`); null/NaN pass through as null
  - **Literals**: String literals (`"text"` or `'text'`), integers (`42`, `-10`), booleans (`true`, `false`), null (`null`)
  - **Security**: No arbitrary code execution - only whitelisted functions, bounded complexity (max depth 20, max 500 nodes)
  - **Type Handling**: All functions operate on pandas Series for vectorized evaluation
  - **Implementation**: See `src/transforms/dsl.py` for parser and evaluator
- **Validation Rules**:
  - **Type**: Must be `dict` if provided (error if not)
  - **Keys**: Must be valid Python identifiers / column names (suggested validation)
  - **Values**: Can be any type (string for column reference, interpolated string, formula, or literal value)
  - **Formula Syntax**: Formulas starting with `=` must follow DSL grammar (parse errors reported with line/column)
  - **Formula Validation**: Referenced columns must exist at evaluation time, functions must be whitelisted
- **Common Issues**:
  - Duplicate column names (conflicts with existing columns)
  - Referenced source columns don't exist
  - Interpolated strings reference columns that are not yet available until later pipeline stages
  - Invalid column name characters
  - Formula syntax errors (missing parentheses, unknown functions, etc.)
- **Suggested Additional Validation**:
  - Error if extra_column name conflicts with existing columns or keys
  - Warn if referenced source column doesn't exist
  - Warn if interpolated placeholders reference missing columns that can never be resolved
  - Validate column names follow naming conventions
  - Parse and validate formula syntax when `extra_columns` are evaluated during extraction, preview, or normalization

- **Notes**:
  - Interpolated strings are null-safe: null values are converted to empty strings during interpolation
  - Formula expressions are null-safe: string functions propagate nulls, `coalesce` selects first non-null
  - Interpolated `extra_columns` may be deferred and re-evaluated later if referenced columns are added by foreign-key linking or unnesting
  - Formula expressions are evaluated after data extraction, so referenced columns must exist in source or be added earlier

---

### Data Quality Properties

#### `drop_duplicates`
- **Type**: `bool | list[string] | string | dict`
- **Required**: No (defaults to `false`)
- **Description**: Controls duplicate row removal. Can be specified as:
  - `true`: Drop all duplicate rows
  - `false`: Keep all rows
  - `list[string]`: Drop duplicates based on specified columns
  - `string` with `@value:`: Reference another entity's keys
  - `dict`: Complex configuration with columns and optional functional dependency settings
- **Dict Format**: The dict format allows grouping duplicate removal with functional dependency validation settings:
  ```yaml
  drop_duplicates:
    columns: [col1, col2]                          # Columns to check for duplicates
    check_functional_dependency: true              # (Optional, defaults to true)
    strict_functional_dependency: false            # (Optional, defaults to true)
  ```
- **Example**:
  ```yaml
  # Drop all duplicates
  drop_duplicates: true
  
  # Drop duplicates based on keys
  drop_duplicates: ["ProjektNr", "Befu"]
  
  # Reference another entity's keys
  drop_duplicates: "@value: entities.site.keys"
  
  # Dict format with functional dependency settings
  drop_duplicates:
    columns: ["id"]
    check_functional_dependency: true
    strict_functional_dependency: false
  ```
- **Functional Dependency Settings** (when using dict format):
  - `check_functional_dependency`: Whether to validate functional dependencies during duplicate removal
  - `strict_functional_dependency`: Whether to raise error (true) or warning (false) if FD validation fails
- **Precedence**: Top-level `check_functional_dependency` and `strict_functional_dependency` properties take precedence over those specified in the `drop_duplicates` dict
- **Validation Rules**:
  - **Type**: Must be `bool`, `str`, `list[string]`, or `dict` (error if not)
  - **List Items**: If list, all items must be strings (error if not)
  - **Dict Columns**: If dict, `columns` key is required and must be `bool`, `string`, or `list[string]`
  - **Column Existence**: If list or dict columns, should exist in entity's columns/keys (suggested validation)
  - **Reference Resolution**: If `@value:` string, referenced path must exist
- **Common Issues**:
  - Columns in list don't exist in entity
  - Invalid `@value:` reference
  - Dict missing required `columns` key
- **Suggested Additional Validation**:
  - Warn if drop_duplicates columns don't include all key columns
  - Validate referenced columns exist before runtime

#### `drop_empty_rows`
- **Type**: `bool | list[string] | dict[string, list[any]]`
- **Required**: No (defaults to `false`)
- **Description**: Controls empty row removal. Empty values include `NaN`, `None`, empty strings (`""`), and strings containing only whitespace:
  - `true`: Drop rows where all columns are empty or whitespace-only
  - `false`: Keep all rows
  - `list[string]`: Drop rows where all specified columns are empty or whitespace-only
  - `dict[string, list[any]]`: Drop rows where specified columns contain the given values. Keys are column names, values are lists of values to treat as empty for that column (e.g., `[null, ""]`)
- **Stage**: For an entity with unnesting, a list or mapping subset runs after unnest and before the second foreign-key link when all selected columns are present. An enabled `true` setting, or a list or mapping whose columns are not all present at that point, runs during final cleanup after linking and post-unnest filters. This allows configured empty rows to be removed before strict foreign-key null validation when the cleanup columns are available. The business key check runs after `drop_empty_rows`, so a removed row is not checked for missing or repeated keys.
- **Note**: When `treat_empty_strings_as_na` is enabled (the default), empty and whitespace-only strings in the checked columns are treated as `pd.NA`. In dict format, this applies in addition to the explicitly listed empty values. If a direct Core caller disables this option, these strings are not automatically treated as empty; values listed in a dict mapping still are.
- **Example**:
  ```yaml
  # Drop completely empty rows (including rows with only empty or whitespace-only strings)
  drop_empty_rows: true
  
  # Drop rows where specific columns are all empty or whitespace-only
  drop_empty_rows: ["name", "description"]
  
  # Drop rows where specific columns contain custom "empty" values
  drop_empty_rows:
    abundance_property_value: [null, ""]
    status: [null, "", "unknown", "N/A"]
  ```
- **Validation Rules**:
  - **Type**: Must be `bool`, `list[string]`, or `dict` (error if not)
  - **List Items**: If list, all items must be strings
  - **Dict Structure**: If dict, keys must be column names, values must be lists
  - **Column Existence**: Columns should exist in entity's data (suggested validation)
- **Common Issues**:
  - Specified columns don't exist in entity
  - Dictionary format with non-list values
- **Suggested Additional Validation**:
  - Warn if specified columns don't exist
  - Validate empty value types match column data types

#### `check_column_names`
- **Type**: `bool`
- **Required**: No (defaults to `true`)
- **Description**: For SQL data sources, controls whether to validate column names match the configuration:
  - `true`: Validates that SQL result columns exactly match the configured `keys` and `columns`. Raises error on mismatch.
  - `false`: Only validates that the number of columns matches. Automatically renames SQL columns to match configuration.
- **Use Case**: Set to `false` when SQL column names don't match target schema but have the same structure (e.g., in `append` configurations)
- **Example**:
  ```yaml
  contact:
    type: sql
    columns: ["contact_name", "contact_type"]
    check_column_names: false  # SQL returns different column names
    query: |
      select [BotBest], "BotBest" from [Befunde]
  ```
- **Validation Rules**:
  - **Type**: Must be `bool` if provided
  - **Context**: Only applies to `type: sql` entities (ignored for other types)
  - **Default Behavior**: Defaults to `true` (strict column name matching)
- **Common Issues**:
  - SQL query returns different column names than configured
  - Column order mismatch when `check_column_names: false`
- **Suggested Additional Validation**:
  - Warn if set to `false` for non-SQL entities
  - Validate column count matches even when names don't

#### `filters`
- **Type**: `list[dict]`
- **Required**: No
- **Description**: List of filters that keep or remove rows. Filters run after data extraction unless a later `stage` is set. Filters in the same stage run in the order listed and can reference other entities. See [Data Filters](#data-filters).
- **Available Filters**:
  - `exists_in`: Keep only rows where a column value exists in another entity's column
  - `query`: Keep only rows that match a pandas query expression
- **Example**:
  ```yaml
  filters:
    - type: exists_in
      column: "PCODE"              # Local column to filter
      other_entity: "helper_pcodes"      # Entity to check against
      other_column: "PCODE"        # Column in other entity (optional, defaults to same name)
      drop_duplicates: ["PCODE"]  # Optional: drop duplicates after filtering
    - type: query
      query: "PCODE != 'TEST'"     # Rows that match are kept
  ```
- **Validation Rules**:
  - **Type**: Must be `list` if provided
  - **Filter Items**: Each item must be a `dict` with required fields
  - **Filter Type**: Each filter must specify a valid `type` field
  - **exists_in Filter Requirements**:
    - `column`: Required, must be string referencing local column
    - `other_entity`: Required, must reference existing entity
    - `other_column`: Optional string (defaults to same as `column`)
    - `entity` and `remote_column` are not read; validation reports them as errors. Use `other_entity` and `other_column`.
- **Common Issues**:
  - Referenced entity doesn't exist
  - Column doesn't exist in current or other entity
  - Filter type not supported
- **Suggested Additional Validation**:
  - Validate filter type is supported
  - Check that referenced entities exist
  - Warn if filtering removes all rows
  - Validate column existence before runtime

#### `replacements`
- **Type**: `dict[string, any]`
- **Required**: No
- **Description**: Defines value replacement mappings for specified columns. Each key is a column name, and each value is a dictionary mapping old values to new values. This is useful for normalizing data values, converting codes to standardized formats, or correcting inconsistent data.
- **Use Cases**:
  - Converting coordinate system names to EPSG codes
  - Standardizing status codes or category names
  - Mapping legacy identifiers to new ones
  - Correcting typos or inconsistent values in source data
- **Application Order**: Replacements are applied after column extraction and after duplicate/empty-row handling in the subsetting step.
- **Supported Forms**:
  - **Mapping**: `{old: new, ...}` (fast exact match)
  - **Legacy blank-out + forward fill**: scalar/list/set/tuple → treat as values to blank out, then forward-fill
  - **Advanced ordered rules**: `list[dict]` (regex, normalization, explicit fill policies)
- **Advanced rule operators** (via `match:`):
  - Positive: `equals`, `contains`, `startswith`, `endswith`, `in`, `regex`, `regex_sub`
  - Negated (optional): `not_equals`, `not_contains`, `not_startswith`, `not_endswith`, `not_in`, `not_regex`
- **Type coercion** (optional): `coerce: string|int|float`
  - Most useful for `equals`, `in`, and `map` when source columns are strings like `"1"` but config uses numeric keys.
  - If `normalize:` is provided, matching is performed in normalized string space (numeric `coerce` is ignored).
- **Note**: Values not matched by any replacement remain unchanged.
- **Example**:
  ```yaml
  site:
    columns: ["site_name", "coordinate_system"]
    replacements:
      coordinate_system:
        "DHDN Gauss-Krüger Zone 3": "EPSG:31467"
        "RGF93 Lambert 93": "EPSG:2154"
        "CH1903/Swiss grid": "EPSG:21781"
  
  # Multiple columns can be replaced
  sample:
    columns: ["status", "type"]
    replacements:
      status:
        "old": "legacy"
        "new": "current"
      type:
        "A": "Type_A"
        "B": "Type_B"

  # Legacy blank-out + forward-fill (useful for "pad"-style inputs)
  sample:
    replacements:
      status: ["drop", "deleted"]

  # Advanced ordered rules
  site:
    replacements:
      coordinate_system:
        - match: regex
          from: "^dhdn\\s+zone\\s+3$"
          to: "EPSG:31467"
          flags: [ignorecase]
          normalize: [collapse_ws, lower]
          report_replaced: true
          report_unmatched: true
          report_top: 10
        - map:
            "RGF93 Lambert 93": "EPSG:2154"
          normalize: [strip]
        - match: regex_sub
          from: "\\bZone\\s+(\\d+)\\b"
          to: "Z\\1"
        # If `to` is null, matching cells are set to NA
        - match: regex_sub
          from: "^N/A$"
          to: null
      status:
        - blank_out: ["drop"]
          fill: none          # forward | backward | none | {constant: "UNKNOWN"}
          report_replaced: true

  # Replace whole cell if it contains a substring
  sample:
    replacements:
      note:
        - match: contains
          from: "foo"
          to: "HAS_FOO"
          flags: [ignorecase]

  # Starts/ends-with operators
  sample:
    replacements:
      filename:
        - match: endswith
          from: ".txt"
          to: "TEXT_FILE"
          flags: [ignorecase]

  # Set-membership ("in") with optional coercion
  sample:
    replacements:
      status_code:
        - match: in
          from: [1, 2, 3]
          to: "KNOWN"
          coerce: int
  
  # Replacements can reference external project files
  site:
    replacements:
      coordinate_system: "@value: replacements.site.KoordSys"
  ```
- **Validation Rules**:
  - **Type**: Must be `dict` if provided
  - **Structure**: Keys must be column names (strings)
  - **Mapping form**: column value must be a dict mapping old values to new values
  - **Legacy blank-out form**: column value can be a scalar or sequence of values to blank out (then forward-fill)
  - **Rule list form**: column value can be a list of dict rules (ordered)
  - **Column Existence**: Column names should exist in entity (suggested validation)
- **Common Issues**:
  - Replacement column doesn't exist in entity
  - Invalid dict structure
  - Circular replacements
- **Suggested Additional Validation**:
  - Warn if replacement column doesn't exist
  - Validate replacement values match column data types
  - Check for unmapped values (suggested warning)
  - Use `report_unmatched: true` for rule-list replacements to log common unmatched values
- **See**: Filters section below for detailed filter documentation

---

### Relationship Properties

#### `depends_on`
- **Type**: `list[string]`
- **Required**: Yes (field must exist, but can be empty list)
- **Description**: List of entity names that must be processed before this entity. Used for topological sorting to ensure correct processing order.
- **Example**:
  ```yaml
  # Process site and feature_type before this entity
  depends_on: ["site", "feature_type"]
  
  # No dependencies (root entity)
  depends_on: []
  ```
- **Validation Rules**:
  - **Existence**: Field must exist (error if missing)
  - **Type**: Must be `list[string]` (warning if not)
  - **Entity Existence**: Each referenced entity must exist in project (error if not)
  - **Circular Dependencies**: Must not create circular dependency chains (error if detected)
  - **Source Entity**: If `source` field is set, that entity is implicitly a dependency
  - **Foreign Key Entities**: Entities referenced in foreign_keys are implicit dependencies
- **Common Issues**:
  - Referencing non-existent entities
  - Creating circular dependencies
  - Missing implicit dependencies (source, foreign keys)
  - Incomplete dependency list
- **Suggested Additional Validation**:
  - Warn if explicit dependencies don't match implicit ones
  - Validate dependency order resolves correctly
  - Check for redundant dependencies

#### `foreign_keys`
- **Type**: `list[ForeignKeyConfig]`
- **Required**: No
- **Description**: List of foreign key relationships to establish. Each foreign key links this entity to another entity.
- **See**: Foreign Key Project section below

---

### Foreign Key Project

Foreign keys establish relationships between entities by linking local keys to remote keys.

#### Basic Foreign Key Structure

```yaml
foreign_keys:
  - entity: string                  # Remote entity name (required)
    local_keys: [string, ...]       # Local columns to match (required)
    remote_keys: [string, ...]      # Remote columns to match (required)
    how: "inner" | "left" | ...     # Join type (optional)
    extra_columns: {...}            # Extra columns to bring (optional)
    drop_remote_id: bool            # Drop remote ID after linking (optional)
    defer_dependency: bool          # ⚠️ Defer hard dependency (advanced, default: false)
    constraints: {...}              # Validation constraints (optional)
```

#### Foreign Key Properties

##### `entity`
- **Type**: `string`
- **Required**: Yes
- **Description**: Name of the remote entity to link to
- **Example**:
  ```yaml
  entity: site
  ```
- **Validation Rules**:
  - **Existence**: Required field (error if missing)
  - **Type**: Must be a non-empty `string`
  - **Entity Exists**: Must reference an existing entity in project (error if not)
  - **Dependency**: Remote entity should be in `depends_on` list (suggested validation)
- **Common Issues**:
  - Typo in entity name
  - Referencing entity not yet defined
  - Missing from depends_on list
- **Suggested Additional Validation**:
  - Error if entity creates circular dependency
  - Warn if remote entity doesn't have surrogate_id

##### `local_keys`
- **Type**: `list[string] | string`
- **Required**: Yes (except for cross joins where it should be empty)
- **Description**: Column names in the local entity to match against remote keys. Can use `@value:` to reference another entity's keys.
- **Example**:
  ```yaml
  local_keys: ["ProjektNr"]
  # Or reference another entity
  local_keys: "@value: entities.site.keys"
  ```
- **Validation Rules**:
  - **Existence**: Required for non-cross joins (error if missing)
  - **Type**: Must be `list[string]` or `string` (for `@value:` reference) (error if not)
  - **Context-Dependent**:
    - **When `how: cross`**: Should be empty/null (error if provided)
    - **When `how` is not cross**: Required and must be non-empty (error if missing)
  - **Key Count**: Must have same length as `remote_keys` (error if mismatch)
  - **Column Existence**: Each key must exist in local entity's columns, keys, or unnest_columns (error if not)
  - **Reference Resolution**: If `@value:` string, referenced path must exist
- **Common Issues**:
  - Missing keys for non-cross joins
  - Providing keys for cross joins
  - Key count mismatch with remote_keys
  - Referencing non-existent columns
- **Suggested Additional Validation**:
  - Warn if keys are not in entity's key list
  - Validate keys exist before runtime

##### `remote_keys`
- **Type**: `list[string] | string`
- **Required**: Yes (except for cross joins where it should be empty)
- **Description**: Column names in the remote entity to match against local keys. Must have same length as `local_keys`.
- **Example**:
  ```yaml
  remote_keys: ["ProjektNr"]
  ```
- **Validation Rules**:
  - **Existence**: Required for non-cross joins (error if missing)
  - **Type**: Must be `list[string]` or `string` (for `@value:` reference) (error if not)
  - **Context-Dependent**:
    - **When `how: cross`**: Should be empty/null (error if provided)
    - **When `how` is not cross**: Required and must be non-empty (error if missing)
  - **Key Count**: Must have same length as `local_keys` (error if mismatch)
  - **Column Existence**: Each key must exist in remote entity's columns (error if not)
- **Common Issues**:
  - Missing keys for non-cross joins
  - Providing keys for cross joins
  - Key count mismatch with local_keys
  - Referencing non-existent remote columns
- **Suggested Additional Validation**:
  - Warn if keys are not in remote entity's key list
  - Validate keys exist in remote entity before runtime

##### `how`
- **Type**: `"inner" | "left" | "right" | "outer" | "cross"`
- **Required**: No (defaults to `"inner"`)
- **Description**: Type of join operation (follows pandas merge semantics):
  - `inner`: Keep only matching rows (default)
  - `left`: Keep all left rows, add nulls for non-matches
  - `right`: Keep all right rows
  - `outer`: Keep all rows from both
  - `cross`: Cartesian product (no keys needed)
- **Example**:
  ```yaml
  how: left
  ```
- **Validation Rules**:
  - **Type**: Must be one of `"inner"`, `"left"`, `"right"`, `"outer"`, `"cross"`
  - **Default**: Defaults to `"inner"` if not specified
  - **Cross Join Logic**: When `how: cross`, local_keys and remote_keys must be empty/null
- **Common Issues**:
  - Invalid join type string
  - Using keys with cross joins
  - Not using keys with non-cross joins
- **Suggested Additional Validation**:
  - Warn about data loss with inner joins
  - Suggest constraints based on join type

##### `extra_columns`
- **Type**: `dict[string, string]` | `list[string]` | `string`
- **Required**: No
- **Description**: Additional columns to bring from the remote entity. Format is `{"local_name": "remote_column_name"}`.
- **Example**:
  ```yaml
  extra_columns:
    taxa_name: "Taxon"
    taxa_author: "Autor"
  ```
- **Validation Rules**:
  - **Type**: Must be `dict`, `list`, or `string` if provided (error if not)
  - **Column Existence**: Referenced remote columns must exist in remote entity (suggested validation)
  - **Name Conflicts**: Local column names should not conflict with existing columns (suggested validation)
- **Common Issues**:
  - Referenced remote columns don't exist
  - Local names conflict with existing columns
  - Invalid data structure
- **Suggested Additional Validation**:
  - Validate remote columns exist
  - Warn about column name conflicts
  - Check for duplicate column mappings

##### `drop_remote_id`
- **Type**: `bool`
- **Required**: No (defaults to `false`)
- **Description**: If `true`, drops the remote surrogate ID column after linking (useful when only extra columns are needed).
- **Example**:
  ```yaml
  drop_remote_id: true
  ```
- **Validation Rules**:
  - **Type**: Must be `bool` if provided
  - **Default**: Defaults to `false`
- **Common Issues**:
  - Dropping ID when it's needed later
  - Not dropping ID when only using extra_columns
- **Suggested Additional Validation**:
  - Warn if dropping ID that's referenced elsewhere
  - Suggest dropping when only extra_columns are used

##### `defer_dependency`
- **Type**: `bool`
- **Required**: No (defaults to `false`)
- **Description**: **⚠️ Advanced Feature - Use with Caution**
  
  When `true`, the foreign key target is NOT treated as a hard dependency during topological sorting. This allows circular references between entities where:
  - Entity A has a FK to Entity B
  - Entity B appends from Entity A (or has another dependency on A)
  
  The FK will be linked in a **final linking pass** after all entities are processed, using the existing deferred FK infrastructure.

  **Important**: This is an **explicit opt-in** feature. The default (`false`) maintains safe, strict dependency checking and prevents circular references.

- **Use Cases**:
  - **Symmetric Branch Pattern**: Entity `analysis_entity` defined as empty fixed entity that appends from `abundance`, while `abundance` has FK to `analysis_entity`
  - **Complex Entity Hierarchies**: Three or more entities with circular FK dependencies
  - **Forward FK References**: Entity A needs to reference Entity B before B is fully materialized

- **Example**:
  ```yaml
  # Entity with forward FK reference
  abundance:
    type: fixed
    keys: ["abundance_id"]
    values: [[1, 1], [2, 2]]
    foreign_keys:
      - entity: analysis_entity      # FK to entity defined later
        local_keys: ["analysis_entity_id"]
        remote_keys: ["analysis_entity_id"]
        defer_dependency: true        # ⚠️ Allow circular reference
  
  # Entity that appends from abundance
  analysis_entity:
    type: fixed
    keys: ["analysis_entity_id"]
    values: []
    append:
      - source: abundance             # Depends on abundance
        columns: ["analysis_entity_id"]
  ```

- **⚠️ Warnings**:
  - **Data Integrity Risk**: FK validation happens AFTER initial processing, so invalid FK values may not be caught until final linking pass
  - **Processing Order**: Entity processing order becomes less predictable
  - **Debugging Complexity**: Circular dependencies can make error diagnosis harder
  - **Use Sparingly**: Only enable when absolutely necessary (e.g., ArboDat symmetric branch pattern)

- **Validation Rules**:
  - **Type**: Must be `bool` if provided
  - **Default**: Defaults to `false` (safe, backward compatible)
  - **Final Linking**: Deferred FKs are retried up to 5 times in convergence loop after all entities processed

- **Common Issues**:
  - **Unconverged Links**: If final linking pass doesn't resolve all deferred FKs after 5 attempts, warnings are logged
  - **Missing Targets**: If FK target entity is never created, FK remains unresolved
  - **Performance**: Final linking pass adds processing overhead (minimal for most cases)

- **Debugging**:
  - Check logs for "Starting final linking pass" and "Final linking pass successful"
  - If unresolved deferred links persist: "Entities still with unresolved deferred links: {...}"
  - Verify both entities in circular relationship are actually created

- **Best Practices**:
  - **Document Why**: Add comment explaining why `defer_dependency: true` is needed
  - **Minimize Scope**: Only defer the minimum FKs needed to break the cycle
  - **Test Thoroughly**: Verify final linking resolves all deferred FKs in your test suite
  - **Alternative Patterns**: Consider restructuring entities to avoid circular dependencies if possible

##### `constraints`
- **Type**: `ForeignKeyConstraints`
- **Required**: No
- **Description**: Validation constraints for the foreign key relationship. See Foreign Key Constraints section below.

---

### Foreign Key Constraints

Constraints validate foreign key relationships during the linking phase. They help ensure data integrity and catch configuration errors.

#### Constraint Structure

```yaml
foreign_keys:
  - entity: remote_entity
    # ... other FK config ...
    constraints:
      # Cardinality
      cardinality: "one_to_one" | "many_to_one" | "one_to_many" | "many_to_many"
      
      # Match Requirements
      allow_unmatched_left: bool
      allow_unmatched_right: bool
      
      # Key Uniqueness
      require_unique_left: bool
      require_unique_right: bool
      allow_null_keys: bool
      null_keys_equal: bool
      
      # Row Count
      allow_row_decrease: bool
```

Structural validation requires `constraints` to be a mapping. It checks constraint names and value types, and reports unknown fields in the
foreign key configuration with the entity name and foreign key index. Supported cardinality values are `one_to_one`, `many_to_one`,
`one_to_many`, and `many_to_many`; the other constraint values must be booleans.

Validation checks only the entity's active `foreign_keys` configuration. It does not inspect or modify foreign keys saved in `materialized.source_state`. Those settings are validated when they are restored to the active entity configuration.

#### Cardinality Constraints

##### `cardinality`
- **Type**: `"one_to_one" | "many_to_one" | "one_to_many" | "many_to_many"`
- **Description**: Defines the expected relationship type
- **Validation**:
  - `one_to_one`: Both sides must have unique keys
  - `many_to_one`: Right side must have unique keys
  - `one_to_many`: Left side must have unique keys
  - `many_to_many`: No uniqueness requirements
- **Example**:
  ```yaml
  constraints:
    cardinality: many_to_one
  ```

#### Match Constraints

##### `allow_unmatched_left`
- **Type**: `bool`
- **Description**: Whether to allow rows in the left (local) table with no match in the right (remote) table
- **Example**:
  ```yaml
  constraints:
    allow_unmatched_left: true
  ```

##### `allow_unmatched_right`
- **Type**: `bool`
- **Description**: Whether to allow rows in the right (remote) table with no match in the left (local) table
- **Example**:
  ```yaml
  constraints:
    allow_unmatched_right: false
  ```

#### Uniqueness Constraints

##### `require_unique_left`
- **Type**: `bool`
- **Description**: If `true`, the local key columns must be unique (no duplicates)
- **Example**:
  ```yaml
  constraints:
    require_unique_left: true
  ```

##### `require_unique_right`
- **Type**: `bool`
- **Description**: If `true`, the remote key columns must be unique (no duplicates)
- **Example**:
  ```yaml
  constraints:
    require_unique_right: true
  ```

##### `allow_null_keys`
- **Type**: `bool`
- **Default**: `false`
- **Description**: Explicitly control whether missing values in foreign key key columns are tolerated
- **Behavior**:
  - `false`: Strict override. Raise on missing key parts before merge.
  - `true`: Tolerate missing key parts explicitly; a null key on one side does not match a null key on the other.
  - omitted: Use the runtime default for the join shape. For lookup-style `left` joins on alternative keys, missing local key parts are treated as unresolved links rather than hard errors.
- **Example**:
  ```yaml
  constraints:
    allow_null_keys: true
  ```

##### `null_keys_equal`
- **Type**: `bool`
- **Default**: `false`
- **Description**: Explicitly allow null key parts and treat nulls in corresponding key positions as equal during linking.
- **Behavior**:
  - `true`: Null key parts are not rejected, and matching nulls can link. Other parts of a composite key must still match.
  - `false` or omitted: Preserve existing behavior, including `allow_null_keys: true` allowing nulls without matching null keys across the two sides.
  - `true` takes precedence over `allow_null_keys`.
- **Example**:
  ```yaml
  constraints:
    null_keys_equal: true
  ```

#### Row Count Constraints

##### `allow_row_decrease`
- **Type**: `bool`
- **Description**: Whether to allow the row count to decrease after merge
- **Example**:
  ```yaml
  constraints:
    allow_row_decrease: false
  ```

---

### Foreign Key Constraints

Foreign key constraints provide robust validation and data quality enforcement during relationship linking. Constraints ensure that foreign key relationships meet specified requirements and help catch data quality issues early.

#### Overview

Constraints are optional but highly recommended for production configurations. They provide:
- **Data validation**: Enforce cardinality, uniqueness, and match requirements
- **Quality monitoring**: Detect and report data quality issues
- **Documentation**: Make relationship expectations explicit
- **Safe changes**: Enable gradual constraint adoption without breaking existing configs

#### Constraint Project Structure

```yaml
foreign_keys:
  - entity: remote_entity
    local_keys: [key1]
    remote_keys: [key1]
    how: left
    constraints:
      # Cardinality constraints
      cardinality: one_to_one | many_to_one | one_to_many | many_to_many
      
      # Match requirements
      allow_unmatched_left: false    # Require all local rows to match
      allow_unmatched_right: true    # Allow unmatched remote rows
      
      # Data quality constraints  
      require_unique_left: false     # Require unique local keys
      require_unique_right: true     # Require unique remote keys
      allow_null_keys: false         # Allow null foreign keys
      
      # Row validation
      allow_row_decrease: false      # Check for row count changes
```

#### Constraint Types

##### Cardinality Constraints

Specifies the expected relationship cardinality between entities:

**`one_to_one`**
- Each local row matches exactly one remote row
- Each remote row matched by at most one local row
- Implies: `require_unique_left: true`, `require_unique_right: true`
- Use case: Employee to employee details, site to location

```yaml
# Example: Employee has one set of details
foreign_keys:
  - entity: employee_details
    local_keys: [employee_id]
    remote_keys: [employee_id]
    how: inner
    constraints:
      cardinality: one_to_one
      allow_unmatched_left: false  # Every employee must have details
```

**`many_to_one`** (Most common)
- Multiple local rows can reference the same remote row
- Each local row matches exactly one remote row
- Implies: `require_unique_right: true`, `require_unique_left: false`
- Use case: Samples to sample types, features to sites

```yaml
# Example: Many samples reference one sample type
foreign_keys:
  - entity: sample_type
    local_keys: [sample_type_id]
    remote_keys: [sample_type_id]
    how: inner
    constraints:
      cardinality: many_to_one
      allow_unmatched_left: false  # Every sample must have a type
```

**`one_to_many`**
- Each local row can be matched by multiple remote rows (row expansion)
- Each remote row matches at most one local row
- Implies: `require_unique_left: true`, `require_unique_right: false`
- Use case: Orders to order items, sites to site observations

```yaml
# Example: One order has many items (expansion OK)
foreign_keys:
  - entity: order_items  
    local_keys: [order_id]
    remote_keys: [order_id]
    how: left
    constraints:
      cardinality: one_to_many
      allow_row_decrease: false  # Don't allow losing orders
```

**`many_to_many`**
- Multiple local rows can match multiple remote rows
- No uniqueness constraints
- Implies: `require_unique_left: false`, `require_unique_right: false`
- Use case: Students to courses (junction tables)

```yaml
# Example: Many students in many courses
foreign_keys:
  - entity: courses
    local_keys: [course_id]
    remote_keys: [course_id]
    how: inner
    constraints:
      cardinality: many_to_many
```

##### Match Requirements

Control whether unmatched rows are allowed after the join:

**`allow_unmatched_left`**
- **Type**: `bool`
- **Default**: Inferred from `how` and `cardinality`
- **Description**: Allow local rows with no match in remote entity
  - `false`: All local rows must match remote rows (enforces referential integrity)
  - `true`: Local rows can have unmatched foreign keys (warning only)
- **Use with**: `how: inner` or `how: left`
- **Common patterns**:
  - `false` for required relationships (every sample must have a type)
  - `true` for optional relationships (site may have optional location)

```yaml
# Strict: Every sample MUST reference a valid sample type
foreign_keys:
  - entity: sample_type
    local_keys: [type_code]
    remote_keys: [type_code]
    how: inner  # Use inner join
    constraints:
      allow_unmatched_left: false  # Enforce match requirement
      
# Lenient: Samples can have unknown types (with warning)
foreign_keys:
  - entity: sample_type
    local_keys: [type_code]
    remote_keys: [type_code]
    how: left  # Use left join to keep unmatched
    constraints:
      allow_unmatched_left: true  # Allow but warn about unmatched
```

**`allow_unmatched_right`**
- **Type**: `bool`
- **Default**: `true`
- **Description**: Allow remote rows that aren't referenced by any local row
  - `false`: All remote rows must be used by at least one local row
  - `true`: Remote lookup tables can have unused entries
- **Common pattern**: Usually `true` for lookup tables

**Error Example**:
```
ForeignKeyConstraintViolation: Feature linking violation:
- Entity 'feature' linking to 'feature_type'
- 5 local rows have no match in remote entity
- Unmatched values in 'type_code': ['Unknown', 'Legacy', ...]
- Set allow_unmatched_left: true to allow this
```

##### Data Quality Constraints

Enforce uniqueness and null-handling requirements:

**`require_unique_left`**
- **Type**: `bool`
- **Default**: Inferred from `cardinality`
- **Description**: Require local foreign key values to be unique
  - `false`: Multiple local rows can have the same foreign key (many-to-one OK)
  - `true`: Each local row must have a unique foreign key (one-to-one required)
- **Use case**: Enforce one-to-one relationships, detect duplicate keys

```yaml
# Each employee should have unique ID
foreign_keys:
  - entity: employee_details
    local_keys: [employee_id]
    remote_keys: [employee_id]
    how: inner
    constraints:
      require_unique_left: true  # Catch duplicate employees
```

**`require_unique_right`**
- **Type**: `bool`
- **Default**: Inferred from `cardinality`
- **Description**: Require remote entity keys to be unique
  - `false`: Remote entity can have duplicate keys (unusual)
  - `true`: Remote entity must have unique keys (standard for lookup tables)
- **Use case**: Validate integrity of lookup tables and reference data

```yaml
# Sample types should have unique codes
foreign_keys:
  - entity: sample_type
    local_keys: [type_code]
    remote_keys: [type_code]
    how: left
    constraints:
      require_unique_right: true  # Detect duplicate type codes
```

**`allow_null_keys`**
- **Type**: `bool`
- **Default**: `false`
- **Description**: Explicitly control whether missing key parts are tolerated in foreign key columns
  - `false`: Raise error if the foreign key contains missing key parts
  - `true`: Allow missing foreign key parts explicitly; a null key on one side does not match a null key on the other
  - omitted: Use the runtime default for the join shape
- **Lookup-style `left` join default**: When omitted on a lookup-style `left` join that resolves a remote identity from alternative keys, missing local key parts are treated as unresolved links. The row is kept, the FK stays empty, and a missing key on one side does not match a missing key on the other.
- **Interaction**: When `false` + `allow_unmatched_left: false`, ensures all rows have valid non-null foreign keys
- **Use case**: Enforce mandatory relationships, detect missing reference data, or preserve an explicit strict override

```yaml
# Every sample MUST have a non-null type
foreign_keys:
  - entity: sample_type
    local_keys: [type_id]
    remote_keys: [type_id]
    how: inner
    constraints:
      allow_null_keys: false          # No null types allowed
      allow_unmatched_left: false     # And type must exist
```

**`null_keys_equal`**
- **Type**: `bool`
- **Default**: `false`
- **Behavior**: When `true`, null key parts are allowed and matching nulls are treated as equal. For composite keys, all non-null parts must also match.
- **Precedence**: `true` takes precedence over `allow_null_keys`, including an explicit `allow_null_keys: false`.
- **Compatibility**: Omitted or `false` preserves current behavior. In particular, `allow_null_keys: true` continues to allow nulls without matching null keys across the two sides.

```yaml
foreign_keys:
  - entity: site
    local_keys: [Fustel, EVNr]
    remote_keys: [Fustel, EVNr]
    constraints:
      null_keys_equal: true
```

##### Lookup-Style `left` Join Default

If a foreign key uses a `left` join and alternative business keys to resolve a remote identity, omitting `allow_null_keys` uses the lookup-style default:

1. missing local key parts do not raise by default,
2. a missing key on one side does not match a missing key on the other,
3. the local row is preserved,
4. the resolved foreign key remains empty.

```yaml
site:
  depends_on: [location]
  foreign_keys:
    - entity: location
      local_keys: [country_code, location_name]
      remote_keys: [country_code, location_name]
      how: left
      constraints:
        cardinality: many_to_one
        require_unique_right: true
```

If a row in `site` has `location_name: null`, Shape Shifter keeps the row and leaves the resolved `location_id` empty instead of treating the missing key part as a successful match.

##### Row Validation Constraints

**`allow_row_decrease`**
- **Type**: `bool`
- **Default**: `true`
- **Description**: Allow the entity's row count to decrease after this foreign key link
  - `false`: Raise error if join reduces row count (data loss detection)
  - `true`: Allow row decrease (normal for inner joins)
- **Use case**: Catch accidental filtering from inner joins, validate one-to-many expansions
- **Common pattern**: Set to `false` for left joins to detect unexpected data loss

```yaml
# Linking site to location should not lose sites
foreign_keys:
  - entity: location
    local_keys: [location_id]
    remote_keys: [location_id]
    how: left  # Keep all sites
    constraints:
      allow_row_decrease: false  # Error if we lose sites
      
# Inner join is expected to filter rows
foreign_keys:
  - entity: valid_types
    local_keys: [type_code]
    remote_keys: [type_code]
    how: inner  # Intentionally filter to valid types
    constraints:
      allow_row_decrease: true  # This is expected
```

#### Constraint Combinations and Patterns

##### Strict Many-to-One (Most Common)

Every local row must reference exactly one remote row from a lookup table:

```yaml
sample:
  depends_on: [sample_type]
  foreign_keys:
    - entity: sample_type
      local_keys: [type_code]
      remote_keys: [type_code]
      how: inner
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false  # Every sample must have type
        allow_null_keys: false       # Type cannot be null
        require_unique_right: true   # Types must be unique (implied by cardinality)
```

##### Optional Reference with Quality Monitoring

Allow unmatched foreign keys but warn about them:

```yaml
site:
  depends_on: [location]
  foreign_keys:
    - entity: location
      local_keys: [location_id]
      remote_keys: [location_id]
      how: left
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: true   # Sites can lack location
        require_unique_right: true   # But valid locations must be unique
```

**Result**: Sites without matching locations are kept with a warning showing which location_ids were not found. For lookup-style `left` joins on alternative keys, omitting `allow_null_keys` also keeps rows with missing key parts unresolved by default.

##### Strict One-to-One Relationship

Each local row must match exactly one remote row, and vice versa:

```yaml
employee:
  depends_on: [employee_details]
  foreign_keys:
    - entity: employee_details
      local_keys: [employee_id]
      remote_keys: [employee_id]
      how: inner
      constraints:
        cardinality: one_to_one
        allow_unmatched_left: false   # Every employee must have details
        require_unique_left: true     # Each employee appears once (implied)
        require_unique_right: true    # Each detail set appears once (implied)
```

##### Controlled One-to-Many Expansion

Allow row expansion but ensure we don't lose base records:

```yaml
order:
  depends_on: [order_items]
  foreign_keys:
    - entity: order_items
      local_keys: [order_id]
      remote_keys: [order_id]
      how: left
      constraints:
        cardinality: one_to_many
        allow_row_decrease: false     # Don't lose any orders
        allow_unmatched_left: true    # Orders without items OK
```

##### Complex Multi-Constraint Validation

Combine multiple constraints for robust validation:

```yaml
sample_analysis:
  depends_on: [sample, analysis_method, lab]
  foreign_keys:
    # Required: sample must exist
    - entity: sample
      local_keys: [sample_id]
      remote_keys: [sample_id]
      how: inner
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false
        allow_null_keys: false
        
    # Required: method must exist  
    - entity: analysis_method
      local_keys: [method_code]
      remote_keys: [method_code]
      how: inner
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false
        require_unique_right: true
        
    # Optional: lab reference (with monitoring)
    - entity: lab
      local_keys: [lab_id]
      remote_keys: [lab_id]
      how: left
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: true  # Warn if lab unknown
        allow_null_keys: true       # NULL lab is OK
```

#### Gradual Constraint Adoption

Start without constraints, then add them incrementally:

**Phase 1: No Constraints (Initial Setup)**
```yaml
sample:
  foreign_keys:
    - entity: sample_type
      local_keys: [type_code]
      remote_keys: [type_code]
      how: left  # Permissive join
```

**Phase 2: Add Quality Monitoring**
```yaml
sample:
  foreign_keys:
    - entity: sample_type
      local_keys: [type_code]
      remote_keys: [type_code]
      how: left
      constraints:
        require_unique_right: true  # Detect duplicate types
        allow_unmatched_left: true  # Warn about unmatched
```

**Phase 3: Enforce Data Quality**
```yaml
sample:
  foreign_keys:
    - entity: sample_type
      local_keys: [type_code]
      remote_keys: [type_code]
      how: inner  # Stricter join
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false  # Now require matches
        allow_null_keys: false       # And no nulls
```

#### Error Messages and Debugging

Constraint violations provide detailed diagnostic information:

**Cardinality Violation:**
```
ForeignKeyConstraintViolation: Employee-to-details cardinality violation:
- Expected: one_to_one
- Found: 3 employees with multiple detail records
- Duplicate employee_ids: [101, 205, 387]
- This violates the unique left key requirement
```

**Match Requirement Violation:**
```
ForeignKeyConstraintViolation: Sample linking violation:
- Entity 'sample' linking to 'sample_type'
- 12 local rows have no match in remote entity
- Unmatched type_codes: ['UNKN', 'OLD_TYPE', 'TEMP']
- Set allow_unmatched_left: true to allow (with warning)
```

**Null Key Violation:**
```
ForeignKeyConstraintViolation: Sample foreign key validation failed:
- 5 rows have NULL values in foreign key column 'type_id'
- Set allow_null_keys: true to tolerate missing join keys explicitly
- For lookup-style left joins, omit allow_null_keys to keep unresolved rows by default
```

**Row Decrease Violation:**
```
ForeignKeyConstraintViolation: Row count decreased unexpectedly:
- Entity: site  
- Before: 150 rows
- After: 142 rows
- Lost: 8 rows during foreign key link to 'location'
- Set allow_row_decrease: true if this is intended
```

#### Best Practices

1. **Start with cardinality**: Define expected relationship type first
2. **Use strict constraints in production**: Catch data issues early
3. **Allow flexibility during development**: Use permissive settings initially
4. **Monitor warnings**: Review unmatched row warnings even with permissive settings
5. **Document expectations**: Constraints serve as inline documentation
6. **Test incrementally**: Add one constraint at a time to isolate issues
7. **Validate lookup tables**: Always set `require_unique_right: true` for reference data

#### Performance Considerations

Constraints add minimal overhead:
- **Validation timing**: After merge, before next processing stage
- **Memory impact**: Negligible (uses merge indicator columns)
- **Processing time**: ~1-5% increase for most datasets
- **Trade-off**: Small performance cost for significant data quality benefit

---

### Unnest Project

Unnesting transforms wide-format data to long-format using pandas' `melt` operation. This is useful for normalizing attribute-value pairs.

#### Unnest Structure

```yaml
unnest:
  id_vars: [string, ...]        # Columns to keep as identifiers
  value_vars: [string, ...]     # Columns to melt into rows
  var_name: string              # Name for variable column
  value_name: string            # Name for value column
```

#### Unnest Properties

##### `id_vars`
- **Type**: `list[string]` | `string` (for `@value:` reference)
- **Required**: No (defaults to empty list, but recommended)
- **Description**: Columns to use as identifier variables (kept unchanged)
- **Example**:
  ```yaml
  id_vars: ["ProjektNr", "Befu"]
  
  # Reference another entity's keys
  id_vars: "@value: entities.sample.keys"
  ```
- **Validation Rules**:
  - **Type**: Must be `list[string]` or `string` (for `@value:`) (warning if not)
  - **Column Existence**: Columns should exist in entity (suggested validation)
  - **Reference Resolution**: If `@value:` string, referenced path must exist
- **Common Issues**:
  - ID columns don't exist in source data
  - Empty id_vars causes all rows to have same identifier
- **Suggested Additional Validation**:
  - Warn if id_vars is empty
  - Validate columns exist before unnesting

##### `value_vars`
- **Type**: `list[string]` | `string` (for `@value:` reference)
- **Required**: Yes (error if missing when unnest is configured)
- **Description**: Columns to unpivot/melt into rows
- **Example**:
  ```yaml
  value_vars: ["ArchAusg", "ArchBear", "BotBear", "Aut", "BotBest"]
  
  # Reference from another config
  value_vars: "@value: entities.contact_type.contact_types"
  ```
- **Validation Rules**:
  - **Existence**: Required when unnest is configured (error if missing)
  - **Type**: Must be `list[string]` or `string` (for `@value:`) (error if not)
  - **Non-Empty**: Must contain at least one column (error if empty)
  - **String Items**: Each item must be a string (error if not)
  - **Column Existence**: Columns should exist in entity (suggested validation)
  - **No Overlap**: Must not overlap with id_vars (error if it does)
- **Common Issues**:
  - Missing value_vars
  - Value columns don't exist in source
  - Overlap with id_vars (rejected; overlapping columns are kept as identifiers and are not melted)
- **Suggested Additional Validation**:
  - Validate columns exist before unnesting

##### `var_name`
- **Type**: `string`
- **Required**: Yes (error if missing when unnest is configured)
- **Description**: Name of the new column that will contain the original column names
- **Example**:
  ```yaml
  var_name: contact_type
  ```
- **Validation Rules**:
  - **Existence**: Required when unnest is configured (error if missing)
  - **Type**: Must be a non-empty `string` (error if not)
  - **Name Conflict**: Should not conflict with existing column names (suggested validation)
- **Common Issues**:
  - Missing var_name
  - Empty string
  - Conflicts with existing columns
- **Suggested Additional Validation**:
  - Validate unique column name
  - Follow naming conventions

##### `value_name`
- **Type**: `string`
- **Required**: Yes (error if missing when unnest is configured)
- **Description**: Name of the new column that will contain the values
- **Example**:
  ```yaml
  value_name: contact_name
  ```
- **Validation Rules**:
  - **Existence**: Required when unnest is configured (error if missing)
  - **Type**: Must be a non-empty `string` (error if not)
  - **Name Conflict**: Should not conflict with existing column names including var_name (suggested validation)
- **Common Issues**:
  - Missing value_name
  - Empty string
  - Same name as var_name
  - Conflicts with existing columns
- **Suggested Additional Validation**:
  - Validate unique column name
  - Error if same as var_name
  - Follow naming conventions

#### Unnest Example

**Before unnesting:**
```
| site_id | KoordX | KoordY | KoordZ |
|---------|--------|--------|--------|
| 1       | 100    | 200    | 50     |
| 2       | 150    | 250    | 75     |
```

**Project:**
```yaml
unnest:
  id_vars: ["site_id"]
  value_vars: ["KoordX", "KoordY", "KoordZ"]
  var_name: coordinate_type
  value_name: coordinate_value
```

**After unnesting:**
```
| site_id | coordinate_type | coordinate_value |
|---------|----------------|------------------|
| 1       | KoordX         | 100              |
| 1       | KoordY         | 200              |
| 1       | KoordZ         | 50               |
| 2       | KoordX         | 150              |
| 2       | KoordY         | 250              |
| 2       | KoordZ         | 75               |
```

---

## Options Section

The `options` section contains global configuration for translations, data sources, and other project-wide behaviors.

### Loaded Text Trimming

Set `trim_strings: true` to remove leading and trailing whitespace from loaded text values. The default is `false`. An entity-level value overrides the project option; when both are omitted, trimming stays off.

```yaml
options:
  trim_strings: true

entities:
  site:
    trim_strings: false # override the project setting for this entity
```

Trimming applies to values returned by loaders before later processing. Directly loaded append items use their parent entity's effective setting. A reference to an already processed entity is not trimmed again, and values created by later transforms are unchanged. SQL queries run before trimming, so trimming does not change their joins or conditions.

Nonempty text containing only whitespace becomes null. Existing empty strings, nulls, non-text values, and spaces inside text stay unchanged.

The feature keeps exact mapping-key lookup. A fixed-row save with trimming enabled stores a new link under the trimmed key, matching the value normalization uses. Existing padded mapping entries are not rewritten and may no longer match; this setting does not add a whitespace-variant fallback or migrate mapping files. Trimming can also change business-key identity inputs and matching against existing SIMS identities. Reviewing or migrating existing mappings, identities, or SEAD data is separate cutover work and is not part of this feature.

### Fixed Entity Type Conventions

```yaml
options:
  fixed_entity_types:
    conventions:
      - pattern: "*_id"
        type: int
      - pattern: "*_uuid"
        type: string
      - pattern: "abundance"
        type: int
```

Project-level fixed-entity type conventions define reusable default types for fixed-entity columns.

- Applies only to `type: fixed` entities
- Matching uses glob-style column-name patterns
- Rules are evaluated in order
- First match wins
- Allowed type values are `int`, `string`, `float`, `bool`, and `date`

Precedence is:

1. `entity.column_types[column]`
2. first matching `options.fixed_entity_types.conventions` rule
3. built-in `_id -> int` fallback
4. otherwise no inferred type for undeclared non-`_id` columns

Runtime behavior is strict only when a type is explicitly active through `column_types`, a matching project convention, or the built-in `_id` fallback. Undeclared non-`_id` columns continue to preserve incoming scalar values.

**Validation Rules**:

- `fixed_entity_types` must be a mapping when present
- `conventions` must be a list
- Each convention entry must define a non-empty `pattern`
- Each convention entry must define a supported `type`
- Invalid convention definitions fail project validation

**Common Issues**:

- Using unsupported type names such as `integer` instead of `int`
- Assuming conventions replace per-entity `column_types` rather than acting as defaults
- Expecting conventions to affect non-fixed entities

### Output Expectations

Output expectations are declared in `shapeshifter.expectations.yml` in the project folder beside `shapeshifter.yml`. There is one expectations file per project. The file contains a top-level `expectations` list; unknown top-level keys fail validation. Values are read as written, without `@include`, `@load`, `@value`, or environment variable resolution.

If the file is missing, no checks run and no error or warning is reported. Removing the file from the project folder deliberately disables the checks without changing `shapeshifter.yml`. The retired `options.output_expectations` key is an error that names `shapeshifter.expectations.yml`; it is not used as a fallback. A project that exists only in memory (`in-memory-config.yml`) never probes the working directory for a sidecar.

These declarations are validated as project configuration before dispatcher execution or project-table ingestion, even when optional pre-run validation is disabled. Project validation reports the same declaration errors without evaluating output.

During a full dispatcher run, Shape Shifter reads and parses the sidecar once, validates those declarations, and measures each configured expectation against the complete normalized output before optional foreign-key removal or column translation. A failed check is an execution validation failure: the run reports every result, writes no dispatcher output, and the CLI exits unsuccessfully. Full execution API responses include `output_expectation_results` on success and on failure; that status stays separate from optional pre-run `validation_passed`.

Full project-table ingestion evaluates the same checks against the same pre-translation output and behaves the same way: it reports every result in `output_expectation_results`, ingests no tables when a check fails or when an entity is incomplete, and keeps those results on downstream ingestion failures. A project-table ingestion dry run shares ingestion preparation and reports the same `output_expectation_results`. Declaration errors stay distinct from execution mismatches, and a passing check does not make downstream writes atomic. Validation-only requests, previews, samples, entity materialization, and partial-entity runs do not evaluate output expectations.

```yaml
# shapeshifter.expectations.yml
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
    column: Projekt
    groups:
      "19_0013":
        min: 1
      "19_0014":
        min: 1
```

Each expectation must have a unique, non-empty `name`, a configured `entity`, and one supported `metric`:

- `row_count` counts all rows in the entity output.
- `distinct_key_count` counts distinct combinations of the entity's configured business keys and requires at least one key. A row with a null in a key column is not counted, unless the column is listed in [`nullable_keys`](#nullable_keys): there a missing value is part of the key, and every kind of missing value counts as one value.
- `grouped_row_count` checks the count for each explicitly named value in `groups`. Its `column` must be a configured pre-translation output column; for an unnested entity, the column must survive unnesting or be generated afterward.

Grouped values must be JSON scalars: strings, booleans, finite numbers, or `null`. YAML timestamps and binary values, as well as `NaN` and `Infinity`, fail structural validation. Quote date-like values when they are intended to be strings.

For `row_count` and `distinct_key_count`, use exactly one of `equals`, `min`, or `max`, or use both `min` and `max` for an inclusive range. Group entries use the same comparison forms. Limits must be non-negative integers, and a range's `min` must not exceed its `max`. Unsupported metrics, fields, entities, columns, or comparison shapes fail structural validation.

### Translation Project

```yaml
options:
  translations:
    filename: string      # Path to translation file
    delimiter: string     # Delimiter character (default: "\t")
```

Translation files map source column names to target schema column names. Format is typically TSV with columns:
- `arbodat_field`: Source column name
- `english_column_name`: Target column name

**Example:**
```yaml
options:
  translations:
    filename: translations.tsv
    delimiter: "\t"
```

### Data Sources Project

```yaml
options:
  data_sources:
    source_name:
      driver: "postgres" | "ucanaccess"
      options:
        host: string
        port: int
        dbname: string
        username: string
        # ... driver-specific options
```

Data sources define database connections for SQL-type entities.

#### PostgreSQL Data Source

```yaml
options:
  data_sources:
    sead:
      driver: postgres
      options:
        host: ${SEAD_HOST}
        port: ${SEAD_PORT}
        dbname: ${SEAD_DBNAME}
        username: ${SEAD_USER}
```

Environment variables are supported using `${VAR_NAME}` syntax.

#### MS Access Data Source

```yaml
options:
  data_sources:
    arbodat_lookup:
      driver: ucanaccess
      options:
        path: /path/to/database.accdb
```

#### DuckDB Internal Workspace

Entities with `type: duckdb` do not require a `data_source` entry. They query Shape Shifter's own in-memory entity store using [DuckDB](https://duckdb.org/). All entities that have already been processed and stored are available as SQL views named after the entity.

```yaml
entities:
  site_summary:
    type: duckdb
    depends_on: [site, sample]
    query: |
      SELECT s.site_name, COUNT(sa.system_id) AS sample_count
      FROM site s
      JOIN sample sa ON sa.site_id = s.system_id
      GROUP BY s.site_name
    public_id: site_summary_id
    keys: [site_name]
    columns: [site_name, sample_count]
```

**Key points**:
- The entity must come after its dependencies in the processing order. Use `depends_on` to declare them explicitly.
- All FK values in the queried entities are local `system_id` values (integers), not external IDs.
- No `data_source` entry is needed; the loader is selected automatically by `type: duckdb`.
- The alternative keys `internal` and `shape_store` also select this loader (e.g. for use in `data_source` entries when needed).

---

## Special Syntax

### `@value:` Reference Syntax

The `@value:` syntax allows referencing other configuration values dynamically.

**Format:**
```yaml
@value: entities.entity_name.property
```

**Examples:**
```yaml
# Reference another entity's keys
keys: "@value: entities.site.keys"

# Reference another entity's columns
columns: "@value: entities.contact_type.contact_types"

# Use in foreign key configuration
local_keys: "@value: entities.feature.keys"
remote_keys: "@value: entities.feature.keys"
```

**Benefits:**
- DRY (Don't Repeat Yourself) principle
- Single source of truth
- Automatic updates when referenced values change

### `@include:` Include Syntax

The `@include:` syntax allows splitting configuration across multiple files. This directive resolves recursively directives and references in the loaded data.  

**Format:**
```yaml
@include: filename.yml
```

**Example:**
```yaml
options:
  data_sources:
    sead: "@include: sead-options.yml"
    arbodat_lookup: "@include: arbodat-lookup-options.yml"

# Mapping sidecar is auto-loaded from shapeshifter.mapping.yml; no @include needed
```

### Where Files May Be Read From

In the web application, a project can read data only from:

- its own project folder, and
- the shared data folder.

This covers CSV, Excel, SQLite and Access files, however the path is set: entity
options, `append` items, project data sources, or values supplied by directives.
`@include:` and `@load:` may also read from the shared data source and target
model folders. Symlinks and `..` are followed before the check, and URLs are not
accepted as file paths. A refused path gives the error
`File path is outside the allowed folders`, or, for a directive,
`Directive file path is outside the approved data roots`.

The command-line tool does not apply these limits.

### `@load:` Load Syntax

The `@load:` syntax loads external data files (e.g. for translations) without resolving directives or references.

**Format:**
```yaml
@load: path.to.property
```
`path.to.property` must refer to a valid path in the raw input data. References to data introduced later during resolution, such as included or loaded data, are not currently supported.

**Example:**
```yaml
translation: "@load: options.translations"
```

---

## Append Project (Union/Concatenation)

The `append` feature allows combining data from multiple sources (fixed tables, SQL queries, other entities) into a single entity through row concatenation. This is useful for:
- Augmenting data tables with additional rows from different sources
- Unioning multiple spreadsheets or database tables
- Combining fixed lookup values with dynamic database content
- Building comprehensive datasets from heterogeneous sources

### Overview

The `append` property is added to entitys and specifies a list of additional data sources to concatenate with the primary entity data. Each append source can have its own configuration for data extraction, column selection, and data quality operations.

### Basic Append Structure

```yaml
entity_name:
  # Primary entity
  type: entity | sql | fixed | csv | xlsx | openpyxl
  columns: [...]
  # ... other properties ...
  
  # Append additional sources
  append:
    - type: fixed | sql | entity | csv | xlsx | openpyxl
      # Source-specific configuration
      # Inherits selected properties from parent entity
```

### Append Source Types

#### Fixed Value Append

Add fixed/hardcoded rows to the entity:

```yaml
sample_type:
  type: sql
  data_source: sead
  query: |
    SELECT type_id, type_name, description
    FROM sample_types
  columns: [type_id, type_name, description]
  
  append:
    - type: fixed
      values:
        - [999, "Unknown", "Unknown sample type"]
        - [1000, "Not Specified", "Type not specified"]
```

**Properties for `type: fixed`:**
- `type`: Must be `"fixed"`
- `values`: 2D array of values (list of lists)
- `columns`: Optional, inherits from parent if not specified
- Inherits: `drop_duplicates`, `drop_empty_rows`, `replacements`, `filters`

#### SQL Query Append

Append rows from a SQL query:

```yaml
contact:
  type: sql
  data_source: main_db
  query: |
    SELECT contact_id, name, email
    FROM active_contacts
  columns: [contact_id, name, email]
  
  append:
    - type: sql
      data_source: archive_db
      query: |
        SELECT contact_id, name, email  
        FROM archived_contacts
```

**Properties for `type: sql`:**
- `type`: Must be `"sql"`
- `data_source`: Required, data source name (can differ from parent)
- `query`: Required, SQL query string
- `columns`: Optional, inherits from parent if not specified
- `check_column_names`: Optional, defaults to parent's value
- Inherits: `drop_duplicates`, `drop_empty_rows`, `replacements`, `filters`

#### Data Source Append

Append rows extracted from another entity or data source:

```yaml
measurement:
  type: entity
  source: survey_2023
  columns: [measurement_id, value, unit]
  
  append:
    - type: entity
      source: survey_2024  # Different source entity
      columns: [measurement_id, value, unit]
```

**Properties for `type: entity`:**
- `type`: Must be `"entity"` (or omit for shorthand)
- `source`: Required, entity name to extract from
- `columns`: Optional, inherits from parent if not specified
- Inherits: `drop_duplicates`, `drop_empty_rows`, `replacements`, `filters`

**Source Append Shorthand**: When using `type: entity`, you can omit `type` and specify only `source`:

```yaml
measurement:
  source: survey_2023  # Shorthand for type: entity, source: survey_2023
  columns: [measurement_id, value, unit]
  
  append:
    - source: survey_2024  # Shorthand form
      # Equivalent to: type: entity, source: survey_2024
```

**Union Pattern** (fixed parent with source append):
```yaml
analysis_entity:
  type: fixed       # Parent defines structure only
  values: []        # No data in parent
  columns: [id, name, type]
  
  append:
    - source: method        # Fetch from method entity's processed data
    - source: sample_type   # Fetch from sample_type entity's processed data
    # These append sources do NOT inherit type: fixed or values: []
```

This pattern allows defining shared configuration (columns, keys, foreign keys, constraints) on the parent entity while actual data comes from child entities. The parent acts as a union schema definition.

**Important**: Source-based append (with `source` specified) NEVER inherits loader-driving properties (`type`, `values`, `query`, `data_source`, `sql`) from the parent, even if the parent has them. This prevents conflicts where inherited loader properties would override the `source` directive.

### Property Inheritance

Append sources inherit certain properties from their parent entity to ensure consistent processing:

#### Inherited Properties
These properties are automatically inherited unless explicitly overridden:

- `columns`: Column names (if not specified in append source)
- `drop_duplicates`: Duplicate removal settings
- `drop_empty_rows`: Empty row removal settings
- `replacements`: Value replacement mappings
- `filters`: Post-load data filters
- `check_column_names`: Column name validation (for SQL sources)
- `extra_columns`: The whole mapping, unless the append item supplies its own mapping (including `{}`)

**Example - Inherited columns:**
```yaml
sample_type:
  columns: [type_code, type_name]
  drop_duplicates: true
  
  append:
    - type: fixed
      # Inherits columns: [type_code, type_name]
      # Inherits drop_duplicates: true
      values:
        - ["UNKN", "Unknown"]
```

#### Non-Inherited Properties
These properties are specific to the parent entity and are NOT inherited:

- `surrogate_id`: Surrogate key generation (applied after concatenation)
- `keys`: Natural keys (validated after concatenation)
- `foreign_keys`: Foreign key relationships (established after concatenation)
- `unnest`: Unnesting/melting operations (applied after concatenation)
- `depends_on`: Processing dependencies
- `source`: Data source (append sources specify their own)
- `type`: Entity type (append sources must specify their own)

**Source-Based Append Loader Blocking**: When an append configuration includes `source` (referencing another entity), the following loader-driving properties are ALSO blocked from inheritance to prevent conflicts:

- `type`: Loader type (sql, fixed, csv, etc.)
- `values`: Fixed data rows
- `query`: SQL query
- `data_source`: Database connection
- `sql`: Alternative SQL specification

This behavior ensures that source-based append fetches data from the referenced entity's `table_store` rather than executing a new data load. Safe properties like `drop_duplicates`, `filters`, and `columns` continue to inherit normally.

For a source-based append, a field already present in the source entity takes precedence over a same-named **inherited** `extra_columns` expression, even if the append item does not list the field in `columns`. A null in a present source field stays null; if the source has no such field, the inherited expression creates it. An explicit append-level `extra_columns` mapping overrides the source field instead. Setting `extra_columns: {}` disables inheritance; to retain a source field in that case, list it in the append item's `columns`. Fixed and SQL append items retain their existing extra-column behavior.

### Column Name Handling

#### Exact Column Match (Default)

By default, `check_column_names: true` enforces that SQL query results have columns matching the configuration exactly:

```yaml
contact:
  type: sql
  columns: [contact_name, contact_type]
  check_column_names: true  # Default
  query: |
    SELECT contact_name, contact_type
    FROM contacts
```

**Requirement**: SQL must return columns named exactly `contact_name` and `contact_type`.

#### Flexible Column Names

Set `check_column_names: false` to allow SQL queries with different column names. The system will:
1. Validate the number of columns matches
2. Automatically rename SQL columns to match the configuration

```yaml
contact:
  type: sql
  columns: [contact_name, contact_type]
  check_column_names: false  # Allow different SQL column names
  
  append:
    - type: sql
      data_source: external_db
      check_column_names: false  # Inherited from parent
      query: |
        SELECT name, type  # Different column names OK
        FROM external_contacts
```

**Result**: SQL columns `[name, type]` are automatically renamed to `[contact_name, contact_type]`.

**Use Cases**:
- Unioning tables with different column names but same structure
- Extracting from legacy databases with non-standard naming
- Combining data from multiple sources with varying schemas

### Complete Append Examples

#### Example 1: Union of Multiple Fixed Tables

Combine several fixed lookup tables into one entity:

```yaml
cultural_group:
  type: fixed
  columns: [cultural_group_id, cultural_group]
  keys: [cultural_group]
  surrogate_id: cultural_group_id
  drop_duplicates: true
  
  values:
    - [null, "Neolithic"]
    - [null, "Bronze Age"]
  
  append:
    - type: fixed
      values:
        - [null, "Iron Age"]
        - [null, "Roman"]
        
    - type: fixed
      values:
        - [null, "Medieval"]
        - [null, "Modern"]
```

**Processing**:
1. Load primary values (2 rows)
2. Append first fixed source (2 rows)
3. Append second fixed source (2 rows)
4. Remove duplicates if configured
5. Generate surrogate IDs (all 6 rows)

**Result**: 6 cultural groups with generated IDs 1-6.

#### Example 2: Spreadsheet + SQL + Fixed Data

Combine data from survey spreadsheet, database, and fixed values:

```yaml
sample:
  type: entity
  source: survey_data
  columns: [sample_id, sample_name, type_code, depth]
  drop_duplicates: [sample_id]
  
  append:
    # Add samples from previous survey in database
    - type: sql
      data_source: archive_db
      query: |
        SELECT sample_id, sample_name, type_code, depth
        FROM historical_samples
        WHERE survey_year = 2022
    
    # Add control samples
    - type: fixed
      values:
        - ["CTRL001", "Control Sample 1", "CONTROL", null]
        - ["CTRL002", "Control Sample 2", "CONTROL", null]
```

**Result**: Combined dataset with samples from:
- Current survey spreadsheet
- 2022 archived samples (from database)
- 2 fixed control samples

#### Example 3: Multiple Spreadsheet Sources

Union data from several Excel/CSV files:

```yaml
observation:
  type: entity
  source: site_a_observations
  columns: [obs_id, site_id, date, value]
  
  append:
    - type: entity
      source: site_b_observations
      # Inherits columns from parent
      
    - type: entity
      source: site_c_observations
```

**Requirements**:
- `site_a_observations`, `site_b_observations`, `site_c_observations` must be defined as separate entities
- All must provide columns: `[obs_id, site_id, date, value]`

#### Example 4: SQL Append with Column Name Mismatch

Union tables with different column names:

```yaml
contact:
  type: sql
  data_source: main_db
  columns: [contact_name, contact_type]
  check_column_names: false  # Allow column name flexibility
  query: |
    SELECT [Name] as contact_name, 
           [Type] as contact_type
    FROM MainContacts
  
  append:
    - type: sql
      data_source: main_db
      check_column_names: false  # Inherited  
      query: |
        SELECT [BotBest], [BotBest]  # Column names don't match
        FROM FieldSurvey              # But structure is compatible
        
    - type: sql
      data_source: archive_db
      query: |
        SELECT name_field, type_field  # Different names again
        FROM LegacyContacts
```

**Behavior**:
- Each SQL query can have different column names
- System validates column COUNT matches (2 columns expected)
- Automatically renames all to `[contact_name, contact_type]`
- All rows concatenated with consistent column names

### Validation Requirements

The system validates append configurations to ensure data compatibility:

#### Column Compatibility

1. **Column Count**: All append sources must have the same number of columns as the parent entity
2. **Column Names**: 
   - With `check_column_names: true`: SQL column names must match exactly
   - With `check_column_names: false`: Only count is validated, names are auto-renamed

```yaml
# VALID: Same column count
parent:
  columns: [a, b, c]
  append:
    - type: fixed
      values: [[1, 2, 3]]  # 3 values = 3 columns ✓

# INVALID: Column count mismatch  
parent:
  columns: [a, b, c]
  append:
    - type: fixed
      values: [[1, 2]]  # 2 values ≠ 3 columns ✗
```

#### Type Compatibility

Data types should be compatible across sources to avoid pandas concatenation errors:

```yaml
# VALID: Compatible types
sample_type:
  type: sql
  columns: [type_id, type_name]
  query: "SELECT type_id::int, type_name::text FROM types"
  
  append:
    - type: fixed
      values:
        - [999, "Unknown"]  # int, string - compatible

# RISKY: Type mismatch may cause issues
sample_type:
  columns: [type_id, type_name]
  append:
    - type: fixed
      values:
        - ["ABC", 123]  # string, int - swapped types!
```

#### Dependency Satisfaction

If append sources reference other entities via `source`, those entities must:
1. Exist in the configuration
2. Be included in `depends_on` list

```yaml
measurement:
  depends_on: [survey_2023, survey_2024]  # Required!
  type: entity
  source: survey_2023
  
  append:
    - type: entity
      source: survey_2024  # Must be in depends_on
```

### Processing Logic

Append sources are processed in the following order:

1. **Extract Primary**: Load data for the primary entity
2. **Extract Append Sources**: Load each append source sequentially
3. **Apply Inherited Properties**: Apply inherited `replacements`, `filters` to each source
4. **Concatenate**: Combine all dataframes using pandas concat (vertical stack)
5. **Apply Post-Concat Properties**: Apply `drop_duplicates`, `drop_empty_rows` to combined data
6. **Generate Surrogate IDs**: If configured, generate IDs across all rows
7. **Establish Foreign Keys**: Link to other entities using combined data
8. **Apply Unnest**: If configured, transform wide to long format

**Important**: Append happens early in the pipeline, before foreign key establishment and unnest operations.

### Advanced Patterns

#### Conditional Appending

While the configuration doesn't support conditional logic directly, you can achieve similar results using SQL filters:

```yaml
sample:
  type: sql
  query: |
    SELECT * FROM samples
    WHERE status = 'active'
  
  append:
    - type: sql
      query: |
        SELECT * FROM samples  
        WHERE status = 'archived'
        AND archive_year >= 2020  # Conditional filter
```

#### Incremental Data Loading

Append allows building datasets incrementally:

```yaml
observation:
  type: entity
  source: base_observations
  
  append:
    - type: sql
      data_source: updates_db
      query: |
        SELECT * FROM new_observations
        WHERE created_date > '2024-01-01'
```

#### Multi-Source Lookups

Build comprehensive lookup tables from multiple authoritative sources:

```yaml
location:
  type: sql
  data_source: gis_db
  query: "SELECT location_id, name, coords FROM gis_locations"
  
  append:
    - type: sql
      data_source: field_db
      query: "SELECT location_id, name, coords FROM field_locations"
      
    - type: fixed
      values:
        - [99999, "Unknown Location", null]
```

### Comparison with Alternatives

The `append` approach was chosen over other design alternatives:

| Feature | Append (Selected) | Separate Parent Entity | Union SQL | Multiple Root Sources |
|---------|------------------|---------------------|-----------|---------------------|
| Backward Compatible | ✓ | ✗ | ✗ | ✗ |
| Simple Syntax | ✓ | ✗ | ~ | ~ |
| Property Inheritance | ✓ | ✗ | ✗ | ~ |
| Multiple Source Types | ✓ | ✓ | ✗ | ✓ |
| SQL + Fixed Mix | ✓ | ✓ | ✗ | ✓ |
| Intuitive Semantics | ✓ | ~ | ✓ | ~ |

**Key Advantages**:
- **Backward Compatible**: Existing configs work without changes
- **Property Inheritance**: Automatic inheritance of data quality settings
- **Mixed Sources**: Combine SQL, fixed values, and data entities seamlessly
- **Clear Semantics**: "Append" clearly indicates vertical concatenation

### Best Practices

1. **Use Consistent Schemas**: Ensure all append sources have compatible column types
2. **Set** `drop_duplicates`: Recommended when appending from multiple sources
3. **Validate Dependencies**: Include all referenced entities in `depends_on`
4. **Use** `check_column_names: false` **Carefully**: Only when column name mismatch is intentional
5. **Document Sources**: Add comments explaining what each append source provides
6. **Test Incrementally**: Add append sources one at a time to isolate issues
7. **Consider Performance**: Many append sources can impact processing time

### Troubleshooting

**Column Count Mismatch**:
```
Error: Append source has 3 columns but parent entity expects 2
```
**Solution**: Ensure all append sources have matching column counts.

**Column Name Validation Error** (when `check_column_names: true`):
```
Error: SQL columns [name, type] don't match expected [contact_name, contact_type]
```
**Solution**: Either rename SQL columns or set `check_column_names: false`.

**Type Incompatibility**:
```
Error: Cannot concatenate dataframes - incompatible types in column 'id'
```
**Solution**: Ensure compatible data types across all sources (e.g., all integers or all strings).

**Circular Dependency**:
```
Error: Circular dependency detected involving entities: [A, B, C]
```
**Solution**: Review `depends_on` declarations. Append sources that reference other entities via `source` create dependencies.

---

## Complete Entity Examples

### Simple Lookup Table

```yaml
archaeological_period:
  surrogate_id: archaeological_period_id
  keys: ["ArchDat", "ArchDat_Beschreibung"]
  columns: ["ArchDat", "ArchDat_Beschreibung"]
  drop_duplicates: "@value: entities.archaeological_period.keys"
  depends_on: []
```

### Fixed Lookup Table

```yaml
contact_type:
  source: null
  type: fixed
  public_id: contact_type_id
  columns: ["contact_type_name", "description", "arbodat_code"]
  column_types:
    arbodat_code: string
  values:
    - ["Archaeologist", "Name of scientist responsible", "ArchBear"]
    - ["Botanist", "Name of botanist responsible", "BotBear"]
    - ["Author(s)", "Publication authors", "Aut"]
```

### SQL-Based Entity

```yaml
identification_level:
  data_source: sead
  surrogate_id: identification_level_id
  type: sql
  columns: ["identification_level_id", "identification_level_abbrev", "identification_level_name"]
  drop_duplicates: false
  values: |
    sql: 
    select identification_level_id, identification_level_abbrev, identification_level_name
    from public.tbl_identification_levels
  depends_on: []
```

### Merged Entity with Branch Tracking

```yaml
# Branch source entities
dendro_analysis:
  type: entity
  public_id: dendro_id
  keys: [sample_name]
  columns: [sample_name, dendro_date, tree_species]
  source: dendro_data_sheet

ceramics_analysis:
  type: entity
  public_id: ceramics_id
  keys: [sample_name]
  columns: [sample_name, ceramic_type, pottery_period]
  source: ceramics_data_sheet

# Merged parent entity combining both analysis types
analysis_entity:
  type: merged
  public_id: analysis_entity_id
  branches:
    - name: dendro
      source: dendro_analysis
      keys: [sample_name]
    - name: ceramics
      source: ceramics_analysis
      keys: [sample_name]
  # Processing creates:
  # - analysis_entity_branch: "dendro" | "ceramics" (discriminator)
  # - dendro_id: foreign key to dendro_analysis (sparse, NULL for ceramics rows)
  # - ceramics_id: foreign key to ceramics_analysis (sparse, NULL for dendro rows)
  # - Merged data from both sources with branch tracking
```

### Entity with Foreign Keys

```yaml
feature:
  surrogate_id: feature_id
  keys: ["ProjektNr", "Befu"]
  columns: ["ProjektNr", "Fustel", "Befu", "BefuTyp"]
  drop_duplicates: true
  foreign_keys:
    - entity: site
      local_keys: "@value: entities.site.keys"
      remote_keys: "@value: entities.site.keys"
      how: inner
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false
    - entity: feature_type
      local_keys: "@value: entities.feature_type.keys"
      remote_keys: "@value: entities.feature_type.keys"
  depends_on: ["site", "feature_type"]
```

### Entity with Unnesting

```yaml
contact:
  surrogate_id: contact_id
  keys: []
  columns: "@value: entities.contact_type.contact_types"
  unnest:
    id_vars: []
    value_vars: "@value: entities.contact_type.contact_types"
    var_name: contact_type
    value_name: contact_name
  foreign_keys:
    - entity: contact_type
      local_keys: ["contact_type"]
      remote_keys: ["arbodat_code"]
  drop_duplicates: ["contact_type", "contact_name"]
  depends_on: ["contact_type"]
```

### Complex Entity with Multiple Features

```yaml
sample:
  surrogate_id: sample_id
  keys: ["ProjektNr", "Befu", "ProbNr"]
  columns: ["ProjektNr", "Befu", "ProbNr", "Probeart", "SampleType"]
  extra_columns:
    sample_name: "ProbNr"
    alt_ref_num: null
    sample_group_id: null
  drop_duplicates: true
  drop_empty_rows: ["ProbNr"]
  foreign_keys:
    - entity: feature
      local_keys: ["ProjektNr", "Befu"]
      remote_keys: ["ProjektNr", "Befu"]
      how: inner
      constraints:
        cardinality: many_to_one
        allow_unmatched_left: false
        allow_null_keys: false
    - entity: sample_group
      local_keys: ["ProjektNr", "Befu"]
      remote_keys: ["ProjektNr", "Befu"]
    - entity: sample_type
      local_keys: ["Probeart"]
      remote_keys: ["sample_type_code"]
      extra_columns:
        sample_type_description: "description"
  depends_on: ["feature", "sample_group", "sample_type"]
```

---

## Processing Order

The system processes entities in dependency order using topological sorting:

1. **Identify Root Entities**: Entities with `depends_on: []`
2. **Topological Sort**: Process entities only after their dependencies
3. **Circular Dependency Detection**: Errors if circular dependencies exist
4. **Deferred Linking**: If dependencies aren't ready, linking is deferred

**Example Processing Order:**
```
1. site_type_group (no dependencies)
2. site_type (depends_on: [site_type_group])
3. site (depends_on: [site_type])
4. feature (depends_on: [site])
5. sample (depends_on: [feature])
```

---

## Project Validation

The Shape Shifter configuration system includes comprehensive validation using the **Specification Pattern**. Validation catches configuration errors early, before processing begins, providing clear error messages and warnings to help troubleshoot issues.

### Validation Usage

#### Command-Line Validation

Validate a configuration file before running normalization:

```bash
python validate_config.py path/to/config.yml
```

**Output Example:**
```
Project Validation Results:
=================================

✓ EntityExistsSpecification: All referenced entities exist
✓ CircularDependencySpecification: No circular dependencies detected  
✗ SqlDataSpecification: SQL entities missing required fields
  ERROR: Entity 'location' (type: sql) missing required field 'data_source'
  ERROR: Entity 'site' (type: sql) missing required field 'query'
⚠ SurrogateIdSpecification: Surrogate ID naming issues  
  WARNING: Entity 'sample': Surrogate ID 'sample_identifier' should end with '_id'

Validation failed with 2 errors and 1 warnings.
```

#### Programmatic Validation

Validate configurations in code:

```python
from src.model import ShapeShiftProject
from src.specifications import CompositeConfigSpecification

# Load configuration
config = ShapeShiftProject.from_file("config.yml")

# Validate
validator = CompositeConfigSpecification()
is_valid = validator.is_satisfied_by(config)

# Check results
if is_valid:
    print("Project is valid")
else:
    for error in validator.errors:
        print(f"ERROR: {error}")
    for warning in validator.warnings:
        print(f"WARNING: {warning}")
```

#### Integration with Normalizer

Validation is automatically run when initializing the normalizer:

```python
from src.normalizer import ShapeShifter

# Validation happens during initialization
normalizer = ShapeShifter("config.yml")
# If validation fails, initialization raises an exception
```

### Validation Specifications

The system includes 9 validation specifications that check different aspects of the configuration:

#### 1. EntityExistsSpecification

**Purpose**: Ensures all entity references point to existing entities.

**Validates**:
- Entity names in `foreign_keys.entity`
- Entity names in `depends_on` lists
- Entity names in `source` properties
- Entity names in `append[].source` properties
- Entity names in filters (e.g., `exists_in.other_entity`)

**Error Examples**:
```
ERROR: Entity 'sample' references non-existent entity 'sample_type' in foreign_keys
ERROR: Entity 'feature' lists non-existent dependency 'location'
ERROR: Entity 'measurement' uses non-existent source 'sensor_data'
ERROR: Filter in entity 'sample' references non-existent entity 'valid_samples'
```

**Why It Matters**: Missing entity references cause runtime failures. Catching them during validation prevents pipeline crashes.

#### 2. CircularDependencySpecification

**Purpose**: Detects circular dependencies in entity processing order.

**Validates**:
- Direct dependencies declared in `depends_on`
- Implicit dependencies from `source` properties
- Implicit dependencies from `foreign_keys`
- Implicit dependencies from `append[].source`

**Detection**: Uses topological sorting to identify cycles.

**Error Examples**:
```
ERROR: Circular dependency detected: sample → sample_type → lookup → sample
ERROR: Circular dependency in dependency chain: A → B → C → A
```

**Why It Matters**: Circular dependencies make topological sorting impossible, preventing the pipeline from determining processing order.

**Resolution**: Review `depends_on` and `source` references to break the cycle. Consider:
- Using a different entity as the data source
- Restructuring entities to remove cyclic relationships
- Using append sources instead of direct dependencies

#### 3. RequiredFieldsSpecification

**Purpose**: Validates that entities have required fields based on their configuration.

**Validates**:
- Entities with `source` have `depends_on` including that source
- Foreign key configs have `entity`, `local_keys`, `remote_keys`
- Unnest configs have `var_name` and `value_name`
- Append configs have `type` and type-specific required fields

**Error Examples**:
```
ERROR: Entity 'sample' uses source 'survey' but 'survey' not in depends_on
ERROR: Foreign key in entity 'feature' missing required field 'entity'
ERROR: Foreign key in entity 'feature' missing required field 'local_keys'
ERROR: Unnest config in entity 'contact' missing required field 'var_name'
ERROR: Append source in entity 'sample' missing required field 'type'
```

**Why It Matters**: Missing required fields cause runtime errors. Early detection saves debugging time.

#### 4. SqlDataSpecification

**Purpose**: Validates SQL-type entities have required database query configuration.

**Validates**:
- Entities with `type: sql` have `data_source` field
- Entities with `type: sql` have `query` field
- Append sources with `type: sql` have these fields

**Error Examples**:
```
ERROR: Entity 'location' (type: sql) missing required field 'data_source'
ERROR: Entity 'site' (type: sql) missing required field 'query'
ERROR: Append source in entity 'sample' (type: sql) missing 'query'
```

**Why It Matters**: SQL entities cannot execute without a data source connection and query. Validation ensures these are specified before attempting database connections.

#### 5. DataSourceExistsSpecification

**Purpose**: Validates that all referenced data sources are defined in `options.data_sources`.

**Validates**:
- `data_source` references in SQL-type entities
- `data_source` references in SQL-type append sources

**Error Examples**:
```
ERROR: Entity 'location' references non-existent data source 'gis_db'
ERROR: Available data sources: ['sead', 'arbodat']
ERROR: Append source in entity 'sample' references non-existent data source 'external_db'
```

**Why It Matters**: Referencing non-existent data sources causes connection failures. Validation helps catch typos and configuration errors.

#### 6. ForeignKeySpecification

**Purpose**: Validates foreign key configurations are well-formed.

**Validates**:
- Required fields: `entity`, `local_keys`, `remote_keys`
- `local_keys` and `remote_keys` have matching lengths
- `local_keys` and `remote_keys` are non-empty lists
- Referenced entity exists (delegates to EntityExistsSpecification)
- Constraint configurations if present

**Error Examples**:
```
ERROR: Foreign key in entity 'sample' missing required field 'entity'
ERROR: Foreign key in entity 'feature' has mismatched key lengths:
       local_keys (2): ['feature_id', 'site_id']
       remote_keys (1): ['feature_id']
ERROR: Foreign key in entity 'sample' has empty local_keys list
ERROR: Foreign key constraint in entity 'sample' has invalid cardinality 'one_to_few'
       Valid values: one_to_one, many_to_one, one_to_many, many_to_many
```

**Why It Matters**: Malformed foreign key configs cause merge failures. Validation ensures relationship definitions are correct before attempting joins.

#### 7. UnnestSpecification

**Purpose**: Validates unnest (melt) configurations are well-formed.

**Validates**:
- Required fields: `var_name`, `value_name`
- Optional fields have correct types if present: `id_vars`, `value_vars`

**Error Examples**:
```
ERROR: Unnest config in entity 'contact' missing required field 'var_name'
ERROR: Unnest config in entity 'coordinate' missing required field 'value_name'
ERROR: Unnest config in entity 'measurement' has invalid type for 'id_vars' (expected list)
```

**Why It Matters**: Unnest operations require specific field names for the transformation. Missing these causes pandas melt failures.

#### 8. SurrogateIdSpecification

**Purpose**: Validates surrogate ID naming conventions and uniqueness.

**Validates**:
- Surrogate IDs end with `_id` suffix (convention)
- No duplicate surrogate IDs across entities
- Surrogate ID doesn't conflict with column names (optional check)

**Error Examples**:
```
WARNING: Entity 'sample': Surrogate ID 'sample_identifier' should end with '_id'
WARNING: Recommended: 'sample_id'

ERROR: Duplicate surrogate ID 'entity_id' used by entities: ['sample', 'feature']

WARNING: Entity 'sample': Surrogate ID 'sample_id' conflicts with column name 'sample_id'
```

**Why It Matters**: 
- **Convention**: `_id` suffix makes IDs easily identifiable
- **Uniqueness**: Duplicate IDs can cause ambiguous references
- **Conflicts**: Column name conflicts can cause overwriting issues

**Note**: Naming warnings are non-fatal but indicate potential issues.

#### 9. AppendProjectSpecification

**Purpose**: Validates append/union configurations are well-formed.

**Validates**:
- Each append source has `type` field
- Type-specific required fields:
  - `type: fixed` requires `values`
  - `type: sql` requires `data_source` and `query`
  - `type: entity` requires `source`
- `values` for fixed sources is a list of lists (2D array)
- Referenced entities in `source` exist
- Referenced data sources exist

**Error Examples**:
```
ERROR: Append source in entity 'sample_type' missing required field 'type'
ERROR: Append source in entity 'contact' (type: fixed) missing 'values'
ERROR: Append source in entity 'measurement' (type: sql) missing 'data_source'
ERROR: Append source in entity 'observation' (type: entity) missing 'source'
ERROR: Append source in entity 'lookup' has invalid values format (expected list of lists)
ERROR: Append source in entity 'sample' (type: entity) references non-existent entity 'calibration'
```

**Why It Matters**: Append operations fail if sources are misconfigured. Validation ensures all append sources have proper type-specific configuration before attempting concatenation.

### Error vs. Warning

**Errors**: Project issues that will cause processing to fail
- **Action**: Must be fixed before running normalization
- **Examples**: Missing required fields, non-existent references, circular dependencies

**Warnings**: Issues that may indicate problems but won't cause immediate failure
- **Action**: Review and address if appropriate
- **Examples**: Naming convention violations, potential ambiguities

### Validation Output Format

Validation results include:
- **Specification name**: Which validation rule was checked
- **Status**: Pass (✓), Warning (⚠), or Error (✗)
- **Messages**: Detailed error/warning messages with context
- **Entity names**: Which entities have issues
- **Suggested fixes**: When possible, hints for resolution

### Custom Specifications

You can add custom validation specifications by:

1. **Create a new specification class** inheriting from `ConfigSpecification`:

```python
from src.specifications import ConfigSpecification

class MyCustomSpecification(ConfigSpecification):
    def is_satisfied_by(self, config: ShapeShiftProject) -> bool:
        # Your validation logic
        for entity_name, entity in config.entities.items():
            if self._has_issue(entity):
                self.add_error(f"Entity '{entity_name}' has issue: ...")
        
        return len(self.errors) == 0
```

2. **Register it with CompositeConfigSpecification**:

```python
class CompositeConfigSpecification(ConfigSpecification):
    def __init__(self):
        self.specs = [
            # ... existing specs ...
            MyCustomSpecification(),
        ]
```

3. **Run validation**:

The new specification will automatically run with all other validations.

### Validation Best Practices

1. **Validate Early**: Run validation before starting normalization
2. **Fix Errors First**: Address errors before warnings
3. **Review Warnings**: Warnings often indicate real issues
4. **Incremental Fixes**: Fix one issue at a time and re-validate
5. **Use Descriptive Names**: Follow naming conventions to avoid warnings
6. **Document Complex Configs**: Add comments explaining unusual configurations
7. **Test After Changes**: Re-run validation after modifying configs

### Integration Points

Validation is integrated at several points:

1. **CLI Validation Tool** (`validate_config.py`): Standalone validation before processing
2. **Normalizer Initialization**: Automatic validation when creating normalizer instance
3. **Project Loading**: Optional validation during `ShapeShiftProject.from_yaml()`
4. **Test Suite**: Validation tests ensure specifications work correctly

This comprehensive validation system helps catch configuration errors early, provides clear diagnostics, and makes the configuration format more robust and user-friendly.

---

## Best Practices

### 1. Entity Organization

- **Group related entities** together in the YAML file
- **Use comments** to separate logical sections
- **Document complex logic** with inline comments

### 2. Dependency Management

- **Minimize dependencies** to simplify processing
- **Declare all dependencies explicitly** in `depends_on`
- **Avoid circular dependencies** - they will cause errors

### 3. Key Design

- **Use natural keys** where possible for better readability
- **Always define surrogate_id** for join operations
- **Keep key columns consistent** across related entities

### 4. Foreign Key Design

- **Use constraints** to validate data quality
- **Prefer inner joins** unless outer joins are explicitly needed
- **Document relationship cardinality** in comments or constraints

### 5. Data Quality

- **Enable drop_duplicates** for lookup tables
- **Use drop_empty_rows** to clean sparse data
- **Add validation constraints** to foreign keys

### 6. Project Maintainability

- **Use `@value:` references** to avoid duplication
- **Split large configs** using `@include:`
- **Move data to seperate files** using `@load:`
- **Keep data sources** in separate files
- **Version control** your project files

### 7. Performance

- **Limit column selection** to only needed columns
- **Drop unnecessary foreign key columns** with `drop_remote_id`
- **Process large entities early** to catch errors faster

---

## Data Filters

Filters provide staged data filtering capabilities. By default, filters run after data extraction and before foreign key linking and unnesting, but they can also be deferred to later execution stages.

### Filter Project

Filters are configured in the `filters` property of an entity as a list of filter definitions:

```yaml
entity_name:
  filters:
    - type: filter_type
      stage: extract  # Optional: extract | after_link | after_unnest
      # filter-specific parameters
```

### Filter Stages

Each filter may optionally declare a `stage`.

- `extract`: Runs immediately after extraction. This is the default if `stage` is omitted.
- `after_link`: Runs after the first foreign key link pass and deferred `extra_columns` re-evaluation.
- `after_unnest`: Runs after unnesting, relinking, and deferred `extra_columns` re-evaluation.

Use later stages when a filter depends on columns that do not exist immediately after extraction.

Examples:

```yaml
measurements:
  columns: [sample_id, ph, loi, conductivity]
  unnest:
    id_vars: [sample_id]
    value_vars: [ph, loi, conductivity]
    var_name: value_name
    value_name: value
  filters:
    - type: query
      stage: after_unnest
      query: "value_name in ['ph', 'loi']"
```

### Available Filter Types

#### `query` Filter

Keeps the rows that match a [pandas query](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.query.html) expression. To exclude rows, negate the condition.

**Parameters**:
- `type`: `"query"` (required)
- `query`: Pandas query expression (required)
- `stage`: Optional execution stage (`extract`, `after_link`, or `after_unnest`)

```yaml
sample:
  columns: [sample_name, site_code, status]
  filters:
    - type: query
      query: "status != 'rejected'"
    - type: query
      query: "site_code not in ['TEST', 'DUMMY']"
    - type: query
      query: "sample_name.notna()"
```

**Text matching**: always pass `na=False` to `str.contains`, `str.startswith` and `str.endswith`. Without it, a missing value in the column makes the filter fail, and a [failed filter](#filter-errors) keeps all rows. With `na=False`, missing values count as no match, so a negated condition keeps them.

```yaml
sample:
  columns: [sample_name]
  filters:
    - type: query
      query: "not sample_name.str.contains('test', case=False, na=False)"
```

A `query` filter with a missing or empty `query` value logs a warning and keeps all rows.

#### `exists_in` Filter

Keeps only rows where a column's value exists in another entity's column. This is useful for filtering data based on values in a reference table.

**Parameters**:
- `type`: `"exists_in"` (required)
- `stage`: Optional execution stage (`extract`, `after_link`, or `after_unnest`)
- `column`: Local column name to filter (required)
- `other_entity`: Name of entity to check values against (required)
- `other_column`: Column name in other entity (optional, defaults to same as `column`)
- `drop_duplicates`: Optional columns to drop duplicates on after filtering, as a list or comma-separated text

**Example 1: Basic filtering**
```yaml
taxa:
  columns: ["PCODE", "BNam", "Name_E"]
  filters:
    - type: exists_in
      column: "PCODE"
      other_entity: "helper_pcodes"  # Reference entity with valid codes
      other_column: "PCODE"
```

**Example 2: With deduplication**
```yaml
taxa:
  columns: ["PCODE", "BNam", "Name_E"]
  filters:
    - type: exists_in
      column: "PCODE"
      other_entity: "abundance"
      drop_duplicates: ["PCODE"]  # Drop duplicate taxa after filtering
```

**Use Cases**:
- Filter lookup tables to only include values actually used in the data
- Remove orphaned records before establishing foreign keys
- Reduce data size by filtering based on dependent entities

**Execution Order**:
1. Filter is applied at the configured stage
2. If `stage` is omitted, it runs at `extract`
3. Filters can reference entities that appear earlier in dependency order
4. Later stages are useful when filtering on columns added by linking or unnesting

### Filter Errors

A filter that fails while running does **not** stop the run. Shape Shifter logs an error and continues with the rows that filter received, so the output can contain rows you meant to remove. This happens when, for example:

- a `query` has invalid syntax or names a column that does not exist
- an `exists_in` filter lacks `column` or `other_entity`
- `other_entity` has not been processed, or `column` or `other_column` does not exist

An unknown filter `type` or an invalid `stage` stops processing of the entity with an error. A filter without a `type` is skipped with a warning.

Check the row count after adding or changing a filter.

**Validation Notes**:
- Shape Shifter validates filter stage values
- `exists_in` filters validate explicit column references against the selected stage
- `query` filters are checked by running the expression on an empty table with the stage's columns. Invalid syntax and unavailable columns are errors. The column check is skipped for entities that do not declare their source columns.

### Custom Filter Development

To add new filter types:

1. Create a filter class in `src/transforms/filter.py`
2. Register with `@Filters.register(key="filter_type")`
3. Implement `apply(df, filter_cfg, data_store)` method

Example:
```python
@Filters.register(key="my_filter")
class MyFilter:
    def apply(self, df: pd.DataFrame, filter_cfg: dict, data_store: TableStore) -> pd.DataFrame:
        # Filter logic here
        return filtered_df
```

---

## Troubleshooting

### Common Issues

#### Circular Dependencies
**Error**: `Circular dependencies detected`
**Solution**: Review `depends_on` declarations and break the cycle

#### Missing Columns
**Error**: `Column 'X' not found in DataFrame`
**Solution**: Verify column names match source data exactly (case-sensitive)

#### Unmet Dependencies
**Error**: `Entity has unmet dependencies: ['entity_name']`
**Solution**: Add missing entity to `depends_on` list

#### Foreign Key Constraint Violations
**Error**: `ForeignKeyConstraintViolation: cardinality mismatch`
**Solution**: Review constraint settings and verify data matches expectations

#### Unnesting Issues
**Error**: `Invalid unnest configuration`
**Solution**: Ensure `var_name` and `value_name` are both specified

### Debugging Tips

1. **Enable detailed logging**: Set log level to DEBUG
2. **Process entities incrementally**: Comment out entities to isolate issues
3. **Validate configuration**: Run `validate_config.py` before processing
4. **Check data shapes**: Use log_shapes to inspect row counts
5. **Review processing order**: Check log for entity processing sequence

---

## Related Documentation

This guide consolidates the following previously separate documents:
- **constraint_examples.py**: Constraint usage examples (now in Foreign Key Constraints section)
- **FOREIGN_KEY_CONSTRAINTS.md**: Constraint documentation (now in Foreign Key Constraints section)
- **UNION_CONFIGURATION_OPTIONS.md**: Append/union configuration (now in Append Project section)
- **config_validation.md**: Validation specifications (now in Project Validation section)

**Additional Resources:**
- **[USER_GUIDE.md](USER_GUIDE.md)**: Complete user guide for Shape Shifter
- **[DEVELOPMENT.md](DEVELOPMENT.md)**: Development and architecture documentation
- **[README.md](README.md)**: Documentation index and navigation

---

## Appendix: Project Schema Summary

```yaml
# Root Structure
entities: dict[string, EntityConfig]
options:
  translations: TranslationConfig
  data_sources: dict[string, DataSourceConfig]
  mappings: dict[string, any]  # Legacy; use shapeshifter.mapping.yml sidecar

# EntityConfig
EntityConfig:
  # Identity
  surrogate_id?: string
  public_id?: string
  keys?: list[string]
  
  # Source
  source?: string | null
  type?: "entity" | "fixed" | "sql" | "merged"
  data_source?: string
  values?: string | list[list]
  
  # Merged Entity Configuration
  branches?: list[BranchConfig]
  
  # Columns
  columns?: list[string] | string
  extra_columns?: dict[string, string | any]
  
  # Quality
  drop_duplicates?: bool | list[string] | string
  drop_empty_rows?: bool | list[string] | dict[string, list[any]]
  check_column_names?: bool
  
  # Filtering
  filters?: list[FilterConfig]
  
  # Value Transformations
  replacements?: dict[string, dict[any, any]]
  
  # Relationships
  depends_on: list[string]
  foreign_keys?: list[ForeignKeyConfig]
  
  # Transformations
  unnest?: UnnestConfig

# BranchConfig (for merged entities)
BranchConfig:
  name: string              # Branch identifier (required)
  source: string            # Source entity name (required)
  keys?: list[string]       # Business keys for deduplication (optional)---

## Validation Rules Summary

This section provides a comprehensive overview of all validation rules implemented in the `src.specifications` module. These rules serve as requirements for the implementation.

### Project-Level Validations

#### IsProjectSpecification
- **Purpose**: Validates project metadata section
- **Rules**:
  - Metadata section must exist (error)
  - `metadata.type` must equal `"shapeshifter-project"` (error)

#### CircularDependencySpecification  
- **Purpose**: Detects circular dependencies in entity graph
- **Rules**:
  - No circular dependency chains allowed (error)
  - Builds dependency graph from `depends_on` and `source` fields
  - Uses DFS to detect cycles

#### DataSourceExistsSpecification
- **Purpose**: Validates data source references
- **Rules**:
  - Entity `data_source` must exist in `options.data_sources` (error)
  - Append item `data_source` must exist in `options.data_sources` (error)

### Entity-Level Validations

#### EntityFieldsSpecification
- **Purpose**: Validates required fields based on entity type
- **Context-Dependent Rules**:
  - **All entity types**:
    - `keys` field must exist (error), must be list[string] (error)
    - `columns` field must exist (error), must be list[string] (error)
  - **When `type: fixed`**:
    - `surrogate_id` must exist (error)
    - `values` must exist (error) and be non-empty (error)
  - **When `type: sql`**:
    - `data_source` must exist and be non-empty string (error)
    - `query` must exist and be non-empty string (error)

#### MergedEntityFieldsSpecification
- **Purpose**: Validates merged entity configuration
- **Applies When**: `type: merged`
- **Rules**:
  - **Required fields**:
    - `public_id` must exist (error code: `MERGED_PUBLIC_ID_REQUIRED`)
    - `branches` must exist (error code: `MERGED_BRANCHES_REQUIRED`)
    - `branches` must be non-empty list (error code: `MERGED_BRANCHES_EMPTY`)
  - **Branch validation**:
    - Each branch must have `name` field (error code: `MERGED_BRANCH_NAME_REQUIRED`)
    - Each branch must have `source` field (error code: `MERGED_BRANCH_SOURCE_REQUIRED`)
    - Branch names must be unique (error code: `MERGED_BRANCH_NAME_DUPLICATE`)
    - Branch `source` must reference existing entity (error code: `MERGED_BRANCH_SOURCE_NOT_FOUND`)
    - Source entity must have `public_id` defined (error code: `MERGED_BRANCH_SOURCE_MISSING_PUBLIC_ID`)
  - **Conflicting fields** (warnings):
    - `source` should be empty (conflicts with branches)
    - `values` should be empty (conflicts with merged type)
    - `data_source` should be empty (conflicts with merged type)
    - `query` should be empty (conflicts with merged type)
    - `columns` should be empty (derived from branches)
- **Error Codes**:
  - `MERGED_PUBLIC_ID_REQUIRED`: Merged entities require public_id for FK column naming
  - `MERGED_BRANCHES_REQUIRED`: Merged entities require branches configuration
  - `MERGED_BRANCHES_EMPTY`: Branches list cannot be empty
  - `MERGED_BRANCH_NAME_REQUIRED`: Each branch must have a name
  - `MERGED_BRANCH_SOURCE_REQUIRED`: Each branch must reference a source entity
  - `MERGED_BRANCH_NAME_DUPLICATE`: Branch names must be unique within entity
  - `MERGED_BRANCH_SOURCE_NOT_FOUND`: Branch source entity does not exist
  - `MERGED_BRANCH_SOURCE_MISSING_PUBLIC_ID`: Branch source entity must have public_id defined

#### FixedDataSpecification
- **Purpose**: Validates fixed entity data structure
- **Rules**:
  - `values` must be non-empty list (error)
  - `columns` must be non-empty list of strings (error)
  - **Structure validation**:
    - If single-column: `columns` length must be 1 (error)
    - If multi-column: each row length must match `columns` length (error)
    - All rows must be lists or all primitives (error for mixed)
  - **Conflicting fields**:
    - `source`, `data_source`, `query` should be empty (warning)

#### UnnestSpecification
- **Purpose**: Validates unnest configuration
- **Rules**:
  - `value_vars` must exist (error) and be list[string] (error)
  - `var_name` must exist (error) and be non-empty string (error)
  - `value_name` must exist (error) and be non-empty string (error)
  - `id_vars` should exist (warning) and be list[string] if provided

#### DropDuplicatesSpecification
- **Purpose**: Validates drop_duplicates configuration
- **Rules**:
  - Must be type bool, str, or list if provided (error)
  - If list, all items must be strings (error via is_string_list validator)

#### ForeignKeySpecification
- **Purpose**: Validates foreign key configuration
- **Rules**:
  - Each FK must have `entity` field (error)
  - Each FK must have `local_keys` and `remote_keys` (error)  
  - `local_keys` and `remote_keys` must be list[string] (error)
  - `local_keys` and `remote_keys` must have same length (error)
  - If `extra_columns` provided, must be str, list, or dict (error)

#### SurrogateIdSpecification
- **Purpose**: Validates surrogate ID configuration
- **Rules**:
  - `surrogate_id` should exist (warning)
  - If exists, must be string type (error)
  - Should end with `_id` (warning)

#### AppendSpecification  
- **Purpose**: Validates append configuration
- **Rules**:
  - `append_mode` must be 'all' or 'distinct' if provided (error)
  - Each append item must specify either `type` OR `source` (error), not both (error)
  - **When append `type: fixed`**:
    - `values` must exist (error) and be list type (error)
    - Empty values triggers warning
  - **When append `type: sql`**:
    - `query` must exist (error) and be string type (error)
  - **When append `source` provided**:
    - Must be string type (error)
    - Must reference existing entity (error)
    - `columns` should exist (warning)

#### FixedEntitySystemIdSpecification
- **Purpose**: Validates `system_id` integrity for fixed entities
- **Rules**:
  - Applies only to `type: fixed` entities
  - If `system_id` column exists in `values`:
    - **No null values**: All `system_id` values must be present (error code: `SYSTEM_ID_NULL_VALUES`)
    - **Positive integers only**: All values must be positive integers > 0 (error code: `SYSTEM_ID_INVALID_VALUE` or `SYSTEM_ID_INVALID_TYPE`)
    - **Uniqueness**: All `system_id` values must be unique (error code: `SYSTEM_ID_DUPLICATE_VALUES`)
- **Error Codes**:
  - `SYSTEM_ID_NULL_VALUES`: system_id column contains null/NaN values
  - `SYSTEM_ID_INVALID_VALUE`: system_id value is ≤ 0
  - `SYSTEM_ID_INVALID_TYPE`: system_id value is not a valid integer
  - `SYSTEM_ID_DUPLICATE_VALUES`: system_id column contains duplicate values
- **Purpose**: Critical for FK relationship stability - prevents broken relationships when rows are added, deleted, or reordered
- **Note**: If `system_id` column is not present in values, it will be auto-generated during loading (not an error)

#### DependsOnSpecification
- **Purpose**: Validates dependency declarations
- **Rules**:
  - `depends_on` should be list[string] (warning)
  - Each dependency must reference existing entity (error)

#### EntityReferencesExistSpecification
- **Purpose**: Validates all entity references exist
- **Rules**:
  - `source` entity must exist if provided (error)
  - Each `depends_on` entity must exist (error)
  - Each foreign key `entity` must exist (error)

### Foreign Key Runtime Validations

#### ForeignKeyConfigSpecification
- **Purpose**: Validates FK configuration is resolvable
- **Rules**:
  - **Cross joins**:
    - `local_keys` and `remote_keys` must be empty (error)
  - **Non-cross joins**:
    - `local_keys` and `remote_keys` must be non-empty (error)
    - Key counts must match (error)
  - **Key existence**:
    - Local keys must exist in local entity's columns/keys/unnest_columns (error)
    - Remote keys must exist in remote entity's columns (error)

#### ForeignKeyDataSpecification
- **Purpose**: Validates FK keys exist in actual data
- **Rules**:
  - Local DataFrame must exist (assertion error)
  - Remote DataFrame must exist (assertion error)
  - Config validation must pass first
  - **Missing local keys**:
    - If all missing keys are in unnest_columns: defer validation
    - Otherwise: error
  - **Pending unnest fields**:
    - If unnest_columns not yet in data: defer validation
  - **Missing remote keys**: error

### Field-Level Validators

#### exists
- **Purpose**: Field path must exist in configuration
- **Implementation**: Uses `dotexists()` to check path
- **Fails with**: Error if path not found

#### is_empty
- **Purpose**: Field must be empty (None, "", [], {})
- **Implementation**: Checks value in (None, "", [], {})
- **Fails with**: Error if non-empty value

#### is_string_list
- **Purpose**: Field must be list of strings
- **Implementation**: isinstance(value, list) and all isinstance(item, str)
- **Special case**: Returns True for "@value:" references
- **Fails with**: Error if not list or contains non-string items

#### not_empty_string
- **Purpose**: Field must be non-empty string with content
- **Implementation**: isinstance(value, str) and bool(value.strip())
- **Fails with**: Error if not string or empty/whitespace-only

#### not_empty
- **Purpose**: Field must have truthy value
- **Implementation**: bool(value)
- **Fails with**: Error if falsy (None, False, 0, "", [], {})

#### of_type
- **Purpose**: Field must match one of expected types
- **Requires**: `expected_types` kwarg as tuple
- **Implementation**: isinstance(value, expected_types)
- **Fails with**: Error listing expected type names

#### is_existing_entity
- **Purpose**: Field value must be existing entity name
- **Implementation**: value in project_cfg["entities"]
- **Fails with**: Error if entity doesn't exist

#### ends_with_id
- **Purpose**: Field must end with "_id" suffix
- **Implementation**: isinstance(value, str) and value.endswith("_id")
- **Fails with**: Warning if doesn't end with "_id"

#### is_of_categorical_values
- **Purpose**: Field must be one of allowed categorical values
- **Requires**: `categories` kwarg as list
- **Implementation**: value in categories
- **Fails with**: Error if value not in categories

### Suggested Additional Validations

The following validations are recommended but not yet implemented:

1. **Column Existence Validation**:
   - Validate that columns in `keys`, `columns`, `extra_columns` exist in source data
   - Check before runtime to catch misconfigurations early

2. **Surrogate ID Uniqueness**:
   - Ensure each entity has unique `surrogate_id` across project
   - Prevent ID collisions in final output

3. **Naming Convention Validation**:
   - Enforce snake_case for entity names
   - Validate column names don't contain spaces or special characters
   - Check for SQL reserved words in column names

4. **Dependency Completeness**:
   - Warn if `depends_on` doesn't include implicit dependencies (from `source`, `foreign_keys`)
   - Validate dependency order resolves correctly

5. **Foreign Key Column Types**:
   - Warn if local/remote key column types don't match
   - Suggest type conversions when needed

6. **Unused Entity Detection**:
   - Warn about entities not used in dependencies or foreign keys
   - Help identify orphaned configurations

7. **SQL Query Validation**:
   - Basic SQL syntax checking for `type: sql` entities
   - Validate query doesn't contain dangerous operations (DROP, DELETE without WHERE)
   - Dry-run query to verify column count and names

8. **Circular Reference in @value**:
   - Detect circular references in `@value:` directives
   - Prevent infinite loops during config resolution

9. **Replacement Coverage**:
   - Warn if replacement column doesn't exist in entity
   - Report unmapped values after replacements applied

10. **Filter Validation**:
    - Validate filter type is supported
    - Check referenced entities and columns exist
    - Warn if filter removes all rows

11. **Append Compatibility**:
    - Validate appended data has compatible column structure
    - Warn about column type mismatches between primary and append sources

12. **Unnest Column Overlap**:
    - Error if `value_vars` contains columns from `id_vars`
    - Prevent ambiguous unnest configurations

---

## Type Schema Definitions

````
FilterConfig:
  type: string
  # ... filter-specific parameters

# ForeignKeyConfig
ForeignKeyConfig:
  entity: string
  local_keys: list[string] | string
  remote_keys: list[string] | string
  how?: "inner" | "left" | "right" | "outer" | "cross"
  extra_columns?: dict[string, string]
  drop_remote_id?: bool
  constraints?: ForeignKeyConstraints

# ForeignKeyConstraints
ForeignKeyConstraints:
  cardinality?: "one_to_one" | "many_to_one" | "one_to_many" | "many_to_many"
  allow_unmatched_left?: bool
  allow_unmatched_right?: bool
  require_unique_left?: bool
  require_unique_right?: bool
  allow_null_keys?: bool
  null_keys_equal?: bool
  allow_row_decrease?: bool

# UnnestConfig
UnnestConfig:
  id_vars?: list[string]
  value_vars?: list[string]
  var_name: string
  value_name: string

# DataSourceConfig
DataSourceConfig:
  driver: "postgres" | "ucanaccess"
  options: dict[string, any]

# TranslationConfig
TranslationConfig:
  filename: string
  delimiter?: string
```
# Environment Variable Resolution in Data Sources

## Overview

The Shape Shifter data source system now supports automatic resolution of environment variables when testing connections. This allows you to store sensitive configuration (like database credentials) in environment variables rather than hardcoding them.

## How It Works

### In Project Files (Core System)

When loading configurations through the core system (e.g., `arbodat-database.yml`), environment variables are automatically resolved by the `src.configuration` framework.

Example from `sead-options.yml`:
```yaml
driver: postgres
options:
  host: ${SEAD_HOST}
  port: ${SEAD_PORT}
  dbname: ${SEAD_DBNAME}
  username: ${SEAD_USER}
```

### In API/Backend (Data Source Testing)

When testing data source connections via the API, the `DataSourceService` now automatically resolves environment variables before attempting the connection.

**Before Resolution:**
```json
{
  "name": "sead",
  "driver": "postgresql",
  "options": {
    "host": "${SEAD_HOST}",
    "port": "${SEAD_PORT}",
    "database": "${SEAD_DBNAME}",
    "username": "${SEAD_USER}"
  }
}
```

**After Resolution (automatic):**
```json
{
  "name": "sead",
  "driver": "postgresql",
  "options": {
    "host": "localhost",
    "port": "5432",
    "database": "sead_production",
    "username": "sead_user"
  }
}
```

## Password Management with .pgpass

For PostgreSQL connections, the recommended approach is to use `.pgpass` file for password management rather than storing passwords in configuration or environment variables.

Host, user and database names may hold only these characters, otherwise the connection is refused with `Invalid database connection value`:

| Value | Allowed |
|---|---|
| Host | `A-Z a-z 0-9 . _ -` (no IPv6 address or socket path) |
| User and database | `A-Z a-z 0-9 . _ $ -` |
| Port | A whole number from 1 to 65535 |

### Setting up .pgpass

1. Create `~/.pgpass` file:
   ```bash
   touch ~/.pgpass
   chmod 600 ~/.pgpass
   ```

2. Add connection credentials (one per line):
   ```
   hostname:port:database:username:password
   ```

   Example:
   ```
   localhost:5432:sead_production:sead_user:mypassword123
   localhost:5432:*:postgres:adminpassword
   ```

3. PostgreSQL will automatically use `.pgpass` when no password is provided in the connection

### Benefits

- **Security**: Passwords never appear in project files or environment variables
- **Convenience**: No need to pass passwords in connection strings
- **Standard**: `.pgpass` is the PostgreSQL-recommended approach
- **Multi-environment**: Different passwords for different databases in one file

## API Usage

### Testing Connection with Environment Variables

When creating or testing a data source via the API, you can use environment variable references:

```typescript
// Frontend API call
const dataSource = {
  name: 'production_db',
  driver: 'postgresql',
  options: {
    host: '${DB_HOST}',
    port: '${DB_PORT}',
    database: '${DB_NAME}',
    username: '${DB_USER}'
    // No password - will use .pgpass
  }
};

// Test connection
const result = await api.testConnection(dataSource);
// Environment variables are resolved automatically before testing
```

### Setting Environment Variables

**In shell:**
```bash
export SEAD_HOST=localhost
export SEAD_PORT=5432
export SEAD_DBNAME=sead_production
export SEAD_USER=sead_user
```

**In .env file (development):**
```env
SEAD_HOST=localhost
SEAD_PORT=5432
SEAD_DBNAME=sead_production
SEAD_USER=sead_user
```

**In systemd service (production):**
```ini
[Service]
Environment="SEAD_HOST=prod-db.example.com"
Environment="SEAD_PORT=5432"
Environment="SEAD_DBNAME=sead_production"
Environment="SEAD_USER=sead_user"
```

## Implementation Details

### Architecture: Layer-Based Resolution

The system follows a **clean separation of concerns** where environment variable resolution happens **exclusively in the mapper layer** when converting between API and Core entities.

#### Layer Responsibilities

| Layer | Responsibility | Environment Variables |
|-------|---------------|----------------------|
| **API Models** (`backend/app/models/`) | Data transfer, validation | Raw, unresolved (`${VAR}`) |
| **Services** (`backend/app/services/`) | Business logic | Works with raw API entities |
| **Mapper** (`backend/app/mappers/`) | Translation + **Resolution** | **Resolves here** |
| **Core** (`src/`) | Processing, execution | Always resolved |

#### Why This Approach?

1. **Single Responsibility**: The `DataSourceMapper.to_core_config()` method is the **only** place that resolves environment variables
2. **Clear Boundaries**: API layer = raw config, Core layer = resolved config
3. **No Redundancy**: Services never need to remember to call `resolve_config_env_vars()`
4. **Type Safety**: Core entities are guaranteed to be fully resolved
5. **Easier Testing**: Mock the mapper for tests that need unresolved configs

### Mapper Layer

The `DataSourceMapper` class handles the boundary between API and Core layers:

```python
from backend.app.mappers.data_source_mapper import DataSourceMapper
from backend.app.models.data_source import DataSourceConfig as ApiConfig
from src.model import DataSourceConfig as CoreConfig

class DataSourceMapper:
    @staticmethod
    def to_core_config(api_config: ApiConfig) -> CoreConfig:
        """Map API config to Core config.
        
        IMPORTANT: This method resolves environment variables during mapping.
        API entities remain "raw" with ${ENV_VAR} syntax, but core entities
        are always fully resolved and ready for use.
        """
        # Resolution happens here at the API/Core boundary
        api_config = api_config.resolve_config_env_vars()
        
        # Map to core format with resolved values
        return CoreConfig(
            name=api_config.name,
            cfg={
                "driver": api_config.driver,
                "options": {...}  # Fully resolved
            }
        )
```

### Service Layer

Services work with **raw API entities** and rely on the mapper for resolution:

```python
# SchemaIntrospectionService example
class SchemaIntrospectionService:
    async def get_tables(self, data_source_name: str) -> list[TableMetadata]:
        # Get raw API config (with ${ENV_VARS})
        api_config = self.data_source_service.get_data_source(data_source_name)
        
        # Mapper handles resolution when creating core config
        core_config = DataSourceMapper.to_core_config(api_config)
        
        # Core loader receives fully resolved config
        loader = DataLoaders.get(core_config.driver)(core_config)
        return await loader.get_tables()
```

**Important:** Environment variables are **preserved in API entities** and only resolved when mapping to Core:

- `list_data_sources()` - Returns API configs **with unresolved env vars** (e.g., `${SEAD_HOST}`) for UI display/editing
- `get_data_source(name)` - Returns API config **with unresolved env vars** for editing
- `test_connection(config)` - Mapper resolves env vars **when creating core config** for testing
- `get_tables(name)` - Mapper resolves env vars **when creating loader** for introspection

This approach allows users to:
1. **See and edit** the environment variable references in the UI (e.g., `${SEAD_HOST}`)
2. **Test connections** with actual resolved values from the environment
3. **Keep configuration portable** across environments

### Resolution Rules

1. Environment variable syntax: `${VAR_NAME}`
2. If variable exists: Replaces with actual value
3. If variable doesn't exist: Replaces with empty string
4. Nested dictionaries: Resolved recursively (e.g., in `options`)
5. Non-string values: Passed through unchanged

### Example Code

```python
from backend.app.services.data_source_service import DataSourceService
from backend.app.models.data_source import DataSourceConfig
from backend.app.mappers.data_source_mapper import DataSourceMapper

# Create API config with env var references (stays raw)
api_config = DataSourceConfig(
    name="my_db",
    driver="postgresql",
    options={
        "host": "${DB_HOST}",
        "port": "${DB_PORT}",
        "database": "${DB_NAME}",
        "username": "${DB_USER}",
    }
)

# API config remains raw throughout the service layer
service = DataSourceService(config_store)

# Mapper resolves env vars when converting to core config
core_config = DataSourceMapper.to_core_config(api_config)
# Now core_config has resolved values: host="localhost", etc.

# Test connection using core config
result = await service.test_connection(api_config)
# Internally, test_connection uses mapper to get resolved core config
```
