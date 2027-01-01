# Target Model Specification Guide

## Overview

A **target model specification** is a YAML file that describes what a destination system, such as the SEAD Clearinghouse, expects a Shape Shifter project to provide. It lists the kinds of records (entities) a project may or must include, their columns, how they link to one another, and any naming rules.

The accepted fields and values are defined by the Pydantic models in `src/target_model/models.py`. Use this guide for an overview and [TARGET_MODEL_SCHEMA_REFERENCE.md](TARGET_MODEL_SCHEMA_REFERENCE.md) for the complete field-by-field reference, including defaults.

When a project refers to a target model, Shape Shifter can check whether the project's entity definitions include the required record types, fields, and links. This is called **conformance validation**. It can catch configuration problems before the project processes or sends data.

Target models are optional. Projects without a `target_model` reference continue to work as before.

---

## Quick Start

1. Choose a target model file or create one. Shape Shifter includes `resources/target_models/sead_standard_model.yml` as a starting point.
2. In your project YAML, add a `target_model` entry under `metadata`:

```yaml
metadata:
  type: 'shapeshifter-project'
  name: "Dendrochronology Import"
  target_model: "@load: resources/target_models/sead_standard_model.yml"
```

3. Open the project in the editor. On the **Validate** tab, select **Check Conformance**.
4. Open the **Conformance** panel to see any issues.

---

## File Location

The bundled SEAD model is at `resources/target_models/sead_standard_model.yml`. You can store custom models elsewhere. Refer to them with a path relative to the project file or with the full file path.

Recommended layout for project-specific specs:

```
target_models/
  specs/
    sead_standard_model.yml           ← bundled SEAD superset spec
    my_museum.yml         ← custom target model
```

---

## Referencing a Target Model from a Project

Use the `metadata.target_model` field. The value may be either a file reference or an inline definition.

**File reference (recommended):**
```yaml
metadata:
  type: 'shapeshifter-project'
  target_model: "@load: resources/target_models/sead_standard_model.yml"
```

**Inline definition (for small custom models):**
```yaml
metadata:
  type: 'shapeshifter-project'
  target_model:
    model:
      name: "Custom Museum"
      version: "1.0.0"
    entities:
      artifact:
        role: fact
        required: true
        public_id: artifact_id
        columns:
          accession_number:
            required: true
            type: string
            nullable: false
    naming:
      public_id_suffix: "_id"
```

The project workspace's Metadata Editor shows a **Target Model** dropdown with uploaded YAML files in `@load:` format. You can also enter a path directly.

---

## Target Model File Format

Shape Shifter checks each target model file against a defined schema. It reports unknown fields instead of silently ignoring them.

For the full generated reference of accepted sections, keys, defaults, and enum values, see [TARGET_MODEL_SCHEMA_REFERENCE.md](TARGET_MODEL_SCHEMA_REFERENCE.md).

### Top-Level Structure

```yaml
model:
  name: string          # Human-readable model name (required)
  version: string       # Semantic version, e.g. "2.0.0" (required)
  description: string   # Optional description

entities:               # Map of entity name → entity spec
  <entity_name>:
    ...

naming:                 # Optional naming convention rules
  public_id_suffix: string

constraints:            # Optional global constraint list
  - type: string
```

---

### `model` Block

```yaml
model:
  name: "SEAD Clearinghouse"
  version: "2.0.0"
  description: "SEAD archaeological research data model"
```

| Field         | Required | Description                                       |
|---------------|----------|---------------------------------------------------|
| `name`        | Yes      | Display name of the target system                 |
| `version`     | Yes      | Version of *this spec file* (semantic versioning) |
| `description` | No       | Free-text description shown in tooling            |

---

### `entities` Block

Each key is an entity name and must match an entity in the project. The value is an **entity spec**: the requirements for that entity.

```yaml
entities:
  site:
    role: lookup
    required: true
    description: "Archaeological site"
    domains: [core, spatial]
    target_table: tbl_sites
    public_id: site_id
    identity_tracking: reconciled
    reconciliation: reconcile-fuzzy
    columns:
      site_name:
        required: true
        type: string
        nullable: true
    unique_sets:
      - [site_name]
    foreign_keys:
      - entity: location
        required: true
        via: site_location
```

#### Entity Spec Fields

| Field                    | Required | Default | Description                                                                                                       |
|--------------------------|----------|---------|-------------------------------------------------------------------------------------------------------------------|
| `role`                   | No       | `null`  | Semantic role: `fact`, `lookup`, `classifier`, or `bridge`.                                                       |
| `required`               | No       | `false` | `true` means the project must include this entity.                                                                |
| `description`            | No       | `null`  | Human-readable description for tooling and documentation.                                                         |
| `domains`                | No       | `[]`    | Domain tags used to filter entities when generating project templates.                                            |
| `target_table`           | No       | `null`  | Physical table name in the target system (informational, e.g. `tbl_sites`).                                       |
| `public_id`              | No       | `null`  | Expected `public_id` value in the project entity.                                                                 |
| `public_uuid`            | No       | `null`  | Target column that holds the SIMS UUID, for a tracked or reconciled entity. See [UUID Column](#uuid-column).       |
| `public_id_generation`   | No       | `null`  | `database_sequence` reserves an ID from the target database for an explicitly non-tracked entity.                 |
| `columns`                | No       | `{}`    | Map of column name to column spec; conformance checks these against the project.                                  |
| `unique_sets`            | No       | `[]`    | Groups of columns declared unique for the target entity; each group is a separate uniqueness rule.               |
| `foreign_keys`           | No       | `[]`    | List of foreign-key specs.                                                                                        |
| `identity_tracking`      | No       | `null`  | Identity mode. When omitted, its effective value can be inferred from `role` or `aggregate_parent`.               |
| `reconciliation`         | No       | `null`  | Matching or allocation mode. When omitted, its effective value can be inferred from identity settings and `role`. |
| `aggregate_parent`       | No       | `null`  | Immediate parent entity name (the entity this one points to with a foreign key) when this entity inherits aggregate identity.                                                   |

The `Default` column shows what the schema uses when a field is omitted. The ingester may infer effective values for `identity_tracking` and `reconciliation` from `role` and `aggregate_parent`; see [Identity And Reconciliation Fields](#identity-and-reconciliation-fields). The target model's `unique_sets` declares target-side column groups that are expected to be unique. This is separate from a project's `keys`, which describe source-side business keys. A unique set does not direct SIMS or the ingester to match source records. A database sequence is an automatic counter that issues IDs. SIMS is the SEAD Identity Management System.

---

### Semantic Roles

The `role` field says what an entity represents. If identity settings are omitted, the SEAD Change Request Ingester uses the role to choose defaults. Any explicit `identity_tracking`, `reconciliation`, or `aggregate_parent` value takes precedence.

| Role         | Meaning                                                                                                                                       |
|--------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| `fact`       | A record that captures an observation, measurement, or event (for example, a sample or analysis result). Often linked to lookups or classifiers. |
| `lookup`     | A reference entity whose records provide reusable domain or contextual information to other entities (e.g., sites, locations, or methods). Records may be curated and controlled. |
| `classifier` | A reference entity whose records provide categories used to classify other entities (e.g., site types or sample types), often as a controlled vocabulary.                     |
| `bridge`     | An association entity connecting two or more entities in a many-to-many relationship.                                                         |

All four roles describe entities. They differ in what their records represent and how other entities use them. Controlledness alone does not determine the role: site records can be curated and still be lookups because they represent places; site types are classifiers because they categorize sites. If identity settings are omitted, the ingester defaults lookups to `reconcile-exact` (which may assign a new ID when no exact match is found) and classifiers to `lookup-only` (which uses existing matches only). Set `reconciliation` explicitly if that default does not match the target's policy.

---

### Column Specs

```yaml
columns:
  site_name:
    required: true
    type: string
    nullable: true
  latitude_dd:
    type: decimal
    nullable: true
  site_type_id:
    type: integer
    nullable: true
```

| Field      | Required | Description                                                                                          |
|------------|----------|------------------------------------------------------------------------------------------------------|
| `required` | No       | If `true`, the project entity must provide this column.                                               |
| `type`     | No       | A hint such as `string`, `integer`, `decimal`, `boolean`, or `date`; not checked in v1.                |
| `nullable` | No       | Whether the model allows `null` (no value); used by row validation and Change Request checks. It can be stricter than the database. |
| `description` | No    | Note shown to reviewers and in generated documentation or editor help.                               |
| `reference_entity` | No | Entity whose target ID the column holds, when the column has no foreign key in the target database. See [Columns Without A Foreign Key](#columns-without-a-foreign-key). |

Each group in `unique_sets` is a separate target-side uniqueness declaration. A group can contain one column, including a UUID column, or several columns. The structural validator checks that each listed column is declared. Membership in `unique_sets` does not set the column's `required` flag. The Change Request Ingester uses complete, non-null groups for bridge collision checks; the target-model validator does not prove that values are unique in the database or use these groups to match provider records. The `required` setting controls whether a project must declare a column, while `nullable` describes whether the target column may contain null.

Data validation checks null values in required, non-nullable columns on new rows. Reconciliation curation and Change Request preparation also use `nullable`; required foreign keys are checked separately. A nullable column can still be required in the project configuration. The standard model's deliberate differences from SEAD nullability are listed in the [target-model README](../resources/target_models/README.md#stricter-nullability-rules).

Shape Shifter treats a column as present if the project defines it directly or a relationship or transformation adds it. For example, a column is present when it appears as:
- an explicit entry in `columns` or `keys`
- an entry in `extra_columns`
- the `public_id` value
  - a column added by a foreign key (the related entity's `public_id`)
  - a column kept or created by an `unnest` transformation (`id_vars`, `var_name`, or `value_name`)

The SEAD Change Request Ingester writes only entities that are in the model, and only the columns that the model gives an entity: those under `columns`, the `public_id`, the `public_uuid`, and the ID column of each foreign key without `via`. Other project entities and columns are reported in warnings and not written. List every column of the target table that a project may supply, or its values never reach SEAD. `tests/target_model/test_sead_model_schema_reference.py` checks this for the SEAD models against `docs/sead/columns.csv`, with exceptions for columns intentionally left out, such as the database-generated `dendro_date.age_range`.

#### UUID Column

`public_uuid` names the column that holds the SIMS UUID of a row, such as `site_uuid` for `site`. Treat it like `public_id`: do not list it under `columns` or `unique_sets`, because a project does not supply its value.

The structural validator reports:

| Code | Reported when |
|------|---------------|
| `INVALID_PUBLIC_UUID_SUFFIX` | The name does not end with `_uuid`. |
| `PUBLIC_UUID_ON_UNTRACKED_ENTITY` | The entity's effective identity is neither `tracked` nor `reconciled`. |
| `PUBLIC_UUID_DECLARED_AS_COLUMN` | The same name is also listed under `columns`. |

A missing `public_uuid` is not reported. Child and derived entities have none. A UUID column of a child entity, such as `synonym_uuid`, is an ordinary column.

#### Columns Without A Foreign Key

Some target columns hold another row's ID although the database has no foreign key for them. `reference_entity` records what the column refers to:

```yaml
dendro_date:
  columns:
    season_id:
      type: integer
      nullable: true
      reference_entity: season
```

The named entity must exist in the model and declare `target_table` and `public_id`; otherwise the structural validator reports `UNKNOWN_REFERENCE_ENTITY`. `reference_entity` adds no foreign key, so it does not affect conformance, linking or insert order.

---

### Foreign Key Specs

A foreign key (FK) is a link from one entity to another.

```yaml
foreign_keys:
  - entity: location
    required: true
    via: site_location
  - entity: site_type
    required: false
```

| Field           | Required | Description                                                                             |
|-----------------|----------|-----------------------------------------------------------------------------------------|
| `entity`        | Yes      | Name of the entity this link points to                                                   |
| `required`      | No       | If `true`, the project must declare this link (default: `false`).                        |
| `via`           | No       | Bridge entity used for a many-to-many link, such as `site -> site_location -> location`. |
| `required_when` | No       | Requires this link only after reconciliation selects rows for insertion; see below.      |

Conformance checks that the project entity declares a link to each required target entity.

When `via` is present, conformance checks both parts of the path: the source entity must link to the bridge, and the bridge must link to the final target.

#### Conditional Foreign Keys

Use `required_when` when a link is needed only if the source entity receives new rows:

```yaml
entities:
  location:
    columns:
      location_type_id:
        type: integer
        nullable: false
    foreign_keys:
      - entity: location_type
        required_when:
          has_new_rows: location
  location_type:
    required: false
    public_id: location_type_id
```

`has_new_rows` must name the entity that declares the foreign key. The condition becomes true only when the final reconciliation result selects at least one row of that entity for insertion. Rows matched to existing records, rows accepted as updates, and blocked rows do not activate it. A submission whose locations all match existing locations therefore needs no `location_type_id` value, even when those rows looked new before reconciliation.

Project conformance cannot evaluate this rule, because it does not reconcile rows. It reports the rule as awaiting reconciliation instead of failing the project.

The SEAD Change Request Ingester evaluates the rule after reconciliation. When at least one row of the named entity is inserted:

- the project must contain the `location_type` entity and declare the link to it
- the FK column name comes from the target's `public_id`, so `location_type_id` above is `location_type.public_id`
- every inserted row needs a non-null `location_type_id` that resolves to a target ID; the ingester rejects the submission before it builds the change package

Because the column requirement applies only to inserted rows, omit unconditional `required: true` on both the lookup entity and the FK column when you use this rule. Keep `nullable: false` on the column to describe the destination constraint, and set the lookup entity to `required: false`; otherwise that entity stays required in every conforming project.

A conditional FK must be a direct link: it cannot also declare `required`, and it cannot use `via`.

#### Inserted-Row Link Errors

When the condition is active, each inserted row's link value must be translated before the row reaches the change request: the source value is replaced by the target system's ID for the record it points to. The messages call this translation *projection*.

Projection needs three things. Each missing one produces a different message.

| Need | Where it comes from |
|------|---------------------|
| A column to hold the target ID | The linked entity's `public_id` |
| The linked rows, present in the same submission | The linked entity's normalized table |
| A key that joins the two sides | The submission's own row numbering (`system_id`) |

The messages below use a `location` row that links to `location_type` through `location_type_id`.

| Message | Meaning | Where to look |
|---------|---------|---------------|
| `Entity 'location' cannot project conditional foreign key to 'location_type' because the target public_id is undefined` | The target model does not name the column that holds the location type ID, so there is no place to write the value. | The `location_type` entity is missing from the target model, or it declares no `public_id`. |
| `Entity 'location' is missing conditional FK column 'location_type_id' for 'location_type'` | The location rows have no `location_type_id` column. | The project does not link `location` to `location_type`, so the column is never produced. |
| `Entity 'location' has 1 missing conditional FK value(s) for 'location_type_id'` | A new location row has an empty link value. | A cell in the source data is blank. |
| `Entity 'location' cannot project conditional foreign key 'location_type_id' because resolved table 'location_type' is missing` | Location type rows were not part of this submission, so there is nothing to translate the values against. | The linked entity's table is absent from the submitted bundle. |
| `Entity 'location' cannot project conditional foreign key 'location_type_id' because resolved table 'location_type' has no system_id column` | The location type rows carry no row numbering, so they cannot be joined to the locations that point at them. | The linked table was not produced with Shape Shifter's row identity column. |
| `Entity 'location' has 1 unresolved conditional FK value(s) for 'location_type_id'` | A location points at a location type that is not among the submitted location type rows. | The value does not match any linked row, or the linked row is missing from the submission. |

These messages appear only while the condition is active. A submission whose locations all match existing records inserts nothing, so it receives none of them, even when the location type data is absent or incomplete.

An FK declared with `required: true` produces the same family of messages, with `required` in place of `conditional`. The difference is reach: `required` checks every row submitted for the entity, before reconciliation decides its outcome, while the conditional form checks only the rows that will be inserted. That difference is why the conditional rule is preferred when link values are needed only for new rows.

---

### Identity And Reconciliation Fields

These fields describe how records are identified: whether the ingester should match an existing record, assign a new ID, or use an ID inherited from a parent. SIMS performs identity operations according to its own entity configuration; the target model does not configure SIMS directly.

The SEAD Change Request Ingester uses the resolved `identity_tracking`, `reconciliation`, and `aggregate_parent` values to plan this work. Before it creates the change package, it checks whether SIMS supports the needed operations.

#### Pointing `aggregate_parent` At The Immediate Parent

`aggregate_parent` names the entity's **immediate** parent, that is, the entity it declares a foreign key to. It does not name the aggregate root.

The aggregate root is found by following the `aggregate_parent` links from child to parent until an entity with effective `identity_tracking: tracked` is reached. A tracked root does not set `aggregate_parent` itself.

For example, `analysis_boolean_value` sets `aggregate_parent: analysis_value`, and `analysis_value` sets `aggregate_parent: analysis_entity` (a tracked root). If `aggregate_parent` named the root directly, `analysis_boolean_value` would point at `analysis_entity` and the intermediate link through `analysis_value` would be lost.

To set the field: use the entity this entity's foreign key points to, and leave `aggregate_parent` unset on the tracked root. Validation reports `MISSING_AGGREGATE_PARENT_FOREIGN_KEY` when the named parent is not also a declared foreign-key target.

When it loads a target model, Shape Shifter checks that these settings work together:

- If omitted, a `fact` entity defaults to `identity_tracking: tracked` and `reconciliation: allocate`.
- `aggregate_parent` must name another entity in the same model.
- An entity with `aggregate_parent` must also declare a foreign key to that parent; this is what makes the named entity its immediate parent.
- `identity_tracking: child` requires an `aggregate_parent`.
- A `tracked` entity uses `reconciliation: allocate`.
- `public_id_generation: database_sequence` requires an explicit, non-tracked `identity_tracking` value. SIMS assigns IDs to tracked entities.
- A `derived` entity uses `reconciliation: derive`.
- A `child` entity must not declare a reconciliation strategy.
- A `reconciled` entity must use `reconcile-exact`, `reconcile-fuzzy`, `lookup-only`, or `lookup-extensible`.

| Field | Allowed values | Description |
|-------|----------------|-------------|
| `identity_tracking` | `tracked`, `reconciled`, `derived`, `child` | Says whether the entity gets its own tracked identity, is matched using business fields, takes an ID from related records, or inherits its parent's identity. |
| `reconciliation` | `allocate`, `reconcile-exact`, `reconcile-fuzzy`, `lookup-only`, `lookup-extensible`, `derive` | Says how incoming records are matched or how new IDs are assigned. |
| `aggregate_parent` | Entity name | Names the immediate parent entity (the entity this one has a foreign key to) whose identity this entity inherits. Follow the `aggregate_parent` links to reach the tracked root. |
| `public_id_generation` | `database_sequence` | Gets an ID from the target database when `identity_tracking` is explicitly set to a non-tracked value. |

### Project-Level Identity Overrides

A project can override one entity's effective shared-model strategy in `metadata.identity_overrides` without editing or copying the target-model file:

```yaml
metadata:
  identity_overrides:
    site:
      identity_tracking: tracked
      reconciliation: allocate
```

The first supported transition is from an effective `reconciled` strategy to `tracked`/`allocate`. The entity must exist in the loaded model and must not be an aggregate child or use `public_id_generation: database_sequence`. Removing the entry restores the shared-model defaults. A nonempty override requires a readable target model.

Under the override, a supplied `public_id` remains an existing reference, while a blank ID is sent to SIMS for allocation without a reconciliation specification or New approval. SIMS can match an existing identity instead of issuing a new ID. The project's declared business keys must be valid and unique for every transformed row, including rows with a supplied ID; existing `nullable_keys` rules still apply. New tracked inserts need a `public_uuid` column and a `submission` entity, and the runtime capability preflight still decides whether SIMS permits allocation. See [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) for the project metadata contract and [the ingester guide](../ingesters/sead_change_request/README.md) for dispatch checks.

---

### `naming` Block

```yaml
naming:
  public_id_suffix: "_id"
```

| Field              | Description                                                                                          |
|--------------------|------------------------------------------------------------------------------------------------------|
| `public_id_suffix` | Every `public_id` value in project entities must end with this string. The SEAD standard is `"_id"`. |

---

### `constraints` Block

```yaml
constraints:
  - type: no_circular_dependencies
```

| Field | Required | Description |
|-------|----------|-------------|
| `type` | Yes | Global rule name applied to the whole target model |

Constraints are named rules that apply to the whole target model. To add new settings for a constraint, first add them to the Pydantic schema.

When a target model declares `no_orphan_facts`, conformance checks that each fact entity in the project is linked, through foreign keys, to at least one lookup or classifier.

---

## Conformance Validation

### How It Works

When you select **Check Conformance** in the editor, Shape Shifter:

1. Loads the project and opens the referenced target model file, including when the reference uses `@load:`.
2. Reads the target model into the format used for checks.
3. Checks the model for mistakes, such as links to unknown entities or incompatible identity settings.
4. Checks the project against the target model's requirements.
5. Reports each issue with a code, an explanation, the affected entity and field, and a suggested fix.

Results appear in the **Conformance** panel on the **Validate** tab, separately from checks of project structure and data.

### Issue Codes

The severity is the default. A project can change it for most [validators](#validators).

| Code | Severity | Validator key | What it means |
|---|---|---|---|
| `MISSING_REQUIRED_ENTITY` | error | `required_entity` | The project lacks an entity marked `required: true` in the target model |
| `MISSING_INDUCED_REQUIRED_ENTITY` | error | `induced_requirements` | The project lacks an entity that a required link from another entity leads to |
| `MISSING_PUBLIC_ID` | error | `public_id` | The entity has no `public_id`, but the target model declares one |
| `UNEXPECTED_PUBLIC_ID` | error | `public_id` | The entity's `public_id` is not the one in the target model |
| `PUBLIC_ID_NAMING_VIOLATION` | error | `naming_convention` | The `public_id` does not end with `naming.public_id_suffix` |
| `MISSING_REQUIRED_COLUMN` | error | `required_columns` | The entity does not provide a required column |
| `APPEND_MISSING_REQUIRED_COLUMN` | error | `schema_aware_append` | An `append` item does not provide a required column |
| `MISSING_REQUIRED_FOREIGN_KEY_TARGET` | error | `foreign_key` | The entity has no link to a required entity |
| `MISSING_BRIDGE_ENTITY` | error | `foreign_key` | The project lacks the bridge entity named in `via` |
| `BRIDGE_MISSING_TARGET_FK` | error | `foreign_key` | The bridge entity has no link to the final target |
| `ORPHAN_FACT_ENTITY` | warning | `no_orphan_facts` | A fact entity is not linked to any lookup or classifier. An error if the constraint has `required: true` |
| `DIRECT_FK_...` | error | `foreign_key_value_source` | A `foreign_key_value_sources` entry cannot be used. See below |
| `DIRECT_FK_TARGET_CHECK_PENDING` | info | `direct_fk_pending_check` | The IDs will be looked up in the target database when a change request is made |
| `UNKNOWN_DISABLED_CONFORMANCE_RULE` | warning | | `disabled_rules` has an unknown validator key |
| `UNKNOWN_CONFORMANCE_SEVERITY_OVERRIDE` | warning | | `severity_overrides` has an unknown validator key |
| `INVALID_CONFORMANCE_SEVERITY_OVERRIDE` | warning | | `severity_overrides` has a severity other than `error`, `warning` or `info` |
| `INVALID_TARGET_MODEL` | error | | The target model does not have the right format |

| Code | What is wrong with the `foreign_key_value_sources` entry |
|---|---|
| `DIRECT_FK_VALUE_SOURCE_INVALID` | The value is not `public_id` or `system_id` |
| `DIRECT_FK_RELATIONSHIP_UNKNOWN` | The target model has no link from the entity to the target |
| `DIRECT_FK_VIA_UNSUPPORTED` | The link in the target model uses `via` |
| `DIRECT_FK_TARGET_PUBLIC_ID_MISSING`, `DIRECT_FK_TARGET_TABLE_MISSING` | The target lacks `public_id` or `target_table` in the target model |
| `DIRECT_FK_CORE_LINK_CONFLICT` | The entity also has a `foreign_keys` link to the target |
| `DIRECT_FK_OUTPUT_COLUMN_MISSING` | The entity does not have the ID column |

If the target model itself has mistakes, only those are reported, with codes of their own. The project is checked when they are corrected. Codes for a target model that cannot be read are in the [Configuration Guide](CONFIGURATION_GUIDE.md#structural-and-target-model-codes).

### Validators

All of these run by default. A project can turn off single validators with `options.validation.disabled_rules`, or change how serious their issues are with `options.validation.severity_overrides`. Both use the validator keys below. See [Conformance Rules](CONFIGURATION_GUIDE.md#conformance-rules-validation) in the Configuration Guide.

| Validator key              | What it checks                                                                                                    |
|----------------------------|-------------------------------------------------------------------------------------------------------------------|
| `required_entity`          | The project has every entity marked `required: true` in the target model.                                         |
| `public_id`                | Each entity has the `public_id` that the target model expects.                                                    |
| `foreign_key`              | The project declares every required link to another entity. With `via`, both parts of the path are checked.       |
| `required_columns`         | Each entity provides every required column, except generated columns.                                             |
| `naming_convention`        | Each `public_id` ends with the configured `naming.public_id_suffix`.                                              |
| `induced_requirements`     | When an entity is in the project, the entities that its required links lead to are there too.                     |
| `schema_aware_append`      | Each `append` item provides the required columns that the entity itself has.                                      |
| `no_orphan_facts`          | Each fact entity is linked to a lookup or classifier. Runs only when the target model declares `no_orphan_facts`. |
| `foreign_key_value_source` | Each `foreign_key_value_sources` entry fits a direct link in the target model.                                    |
| `direct_fk_pending_check`  | Lists the target IDs that will be looked up when a change request is made. Always information, never an error.    |

### Checking Conformance Without the UI

You can also check conformance from a terminal, without opening the editor. Run this from the repository root:

```bash
uv run python scripts/project/validate_project.py data/projects/my_project/shapeshifter.yml \
  --workflow conformance --output-format report
```

The script uses the target model set in the project's `metadata.target_model`. If that setting contains `${GLOBAL_TARGET_MODEL_DIR}`, the file is read from the target model folder configured for the backend on your computer, which can hold an older copy than the server. Without `--output-format report`, the script prints the issues as semicolon-separated rows.

The script checks the project structure first. If that gives errors, the conformance check is skipped, and you have to correct the errors before you can see any conformance issues. **Check Conformance** in the editor does not run the structural check first, so it can show conformance issues for such a project, as long as the project can be loaded.

Read the status under **Conformance** in the report, not only the exit code. The exit code is `1` if either check gives errors, but it is `0` when the conformance check is skipped because the project has no target model.

## Change Request Ingester MVP Field Usage

The SEAD Change Request Ingester uses some target-model fields to decide how to match records, assign IDs, link related records, check for duplicates, and build change-request files. Other Shape Shifter tools, such as conformance checks and project scaffold generation, may use fields differently.

| Field(s)                                                        | Effect in Change Request Ingester MVP                                                                                                                                                  |
|-----------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `identity_tracking`<br>`reconciliation`<br>`aggregate_parent`   | Drive identity planning and SIMS capability checks.                                                                                                                                    |
| `role`                                                          | Supplies defaults when explicit identity settings are absent.                                                                                                                          |
| `public_id_generation`<br>`target_table`<br>`public_id`         | Affect target ID reservation, key projection, collision checks, and emitted SQL.                                                                                                       |
| `foreign_keys`                                                  | Affect FK projection and required-FK checks. A `required_when` link is checked after reconciliation against inserted rows only. The ingester does not directly read `via`; bridge entities are handled as their own entities. |
| `columns`                                                       | Decides which project columns are written. See [Column Specs](#column-specs). |
| `columns.required`<br>`columns.nullable`<br>`columns.generated` | Required and nullable settings affect target-row checks; `generated` controls omission of generated values from inserts. Column `type` decides how date and time values are written. `description` is not used by the ingester. |
| `unique_sets`                                                   | Support collision checks for derived/bridge rows.                                                                                                                                      |
| Entity-level `required`                                         | Affects conformance, not ingester planning.                                                                                                                                            |
| `public_uuid`                                                   | Names the column that receives the SIMS UUID of a new tracked row.                                                                                                                     |
| `columns.reference_entity`                                      | Adds a check to the deploy SQL that the referenced rows exist.                                                                                                                         |
| `description`<br>`domains`                                     | Have no direct ingester effect. `domains` can still affect generated project scaffolds.                                                                                                |

---

## Reviewing the SEAD Superset Model

Use this checklist to review `resources/target_models/sead_standard_model.yml` beyond the Change Request Ingester MVP. Focus on these questions and record unrelated concerns separately.

1. **Entity roles:** Check whether each `role` (`fact`, `lookup`, `classifier`, or `bridge`) fits what the entity represents and how it relates to other entities. Recommend a role and explain why. If identity settings are omitted, the role can affect the ingester's defaults; explicit settings take precedence.
2. **Tables not used by the MVP:** Check whether each table exists in the target database and whether current projects or import workflows use it. A table's absence from the MVP does not mean it is obsolete. Recommend keeping it optional, requiring it in conforming projects, or postponing/removing it, and explain why. `required: true` means every conforming project must include the entity; it does not describe whether a database column allows empty values.
3. **Required links:** For each `foreign_keys` entry, ask whether every conforming project must declare the link. Check the target entity and any `via` bridge path. Set `required: true` only when every valid project must have the link; use `false` when valid projects may omit it. Conformance checks the link declared in the project, not a database constraint. The ingester also checks that required link columns and values are present in output rows.

For each recommendation, record the entity or table, its current and proposed settings, the reason or source, and any open domain question. Mark uncertain points as questions instead of guessing from names. Do not change the model until the decision is recorded.

## Generating a Project Scaffold from a Target Model

The template generator creates a starter project YAML file with the entities and columns listed in a target model:

```bash
python -m src.target_model.template_generator \
  --spec resources/target_models/sead_standard_model.yml \
  --output my_project_scaffold.yml

# Filter to a specific domain
python -m src.target_model.template_generator \
  --spec resources/target_models/sead_standard_model.yml \
  --domain core \
  --output core_entities.yml

# Include only specific entities
python -m src.target_model.template_generator \
  --spec resources/target_models/sead_standard_model.yml \
  --entities location,site,sample \
  --output minimal.yml
```

The generated file includes the identity fields and foreign keys from the target model. Add the source settings (`type`, `source`, `data_source`, and others) for each entity.

---

## Writing a Custom Target Model

### Minimal Example

```yaml
model:
  name: "My Museum System"
  version: "1.0.0"

entities:
  artifact:
    role: fact
    required: true
    public_id: artifact_id
    columns:
      accession_number:
        required: true
        type: string
        nullable: false
      collection_date:
        type: string
        nullable: true
    foreign_keys:
      - entity: collection
        required: true

  collection:
    role: lookup
    required: true
    public_id: collection_id
    columns:
      collection_name:
        required: true
        type: string
        nullable: false

naming:
  public_id_suffix: "_id"
```

### Tips

- Start with only the entities and columns you need to check. An entity may be absent from the project without causing an error unless the target model marks it `required: true`.
- Use `required: false` (or omit `required`) for optional/conditional entities that only appear in some project shapes.
- Set a column's `required: true` only when the project must provide it.
- Project conformance checks column presence, not row values. Data validation and Change Request preparation also use the `nullable` setting.
- Use `domains` tags to group entities so you can generate partial project scaffolds.

---

## SEAD Superset Spec (`sead_standard_model.yml`)

The bundled SEAD superset model at `resources/target_models/sead_standard_model.yml` currently defines 102 entities. It aims to cover nearly all shared SEAD tables; each Shape Shifter project can select the subset it needs.

Coverage is incomplete. In the filtered snapshot of the live database, 136 tables are in scope and 42 do not yet have a matching target-model entity. Work to decide and verify coverage is tracked in [Define And Verify The SEAD Target Model Coverage Boundary](proposals/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) and [#532](https://github.com/humlab-sead/sead_shape_shifter/issues/532).

| Domain       | Entities                                                                                                                                                                |
|--------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `core` | Shared context such as locations, sites, sample groups, samples, methods, datasets, analysis entities, and provenance lookups |
| `analysis` | Analysis results and related value types, notes, identifiers, categories, numbers, ranges, taxon counts, and dimensions linked to analysis entities |
| `spatial` | Locations, site-location links, dimensions, site properties, grid references, and coordinates for sites, samples, and sample groups |
| `sample-metadata` | Descriptions and related details for samples and sample groups, such as sampling context, horizons, notes, colours, dimensions, qualifiers, and references |
| `abundance` | Abundance records, shared property types, and related categories |
| `taxonomy` | Taxonomy records and related common names, synonyms, measured attributes, Red Data Book entries, and supporting tables |
| `dating` | Relative dating, chronology, dating labs, and uncertainty records |
| `provenance` | Projects, datasets, citations, contacts, and dataset-contact records |

The model uses `naming.public_id_suffix: "_id"`. It also enables `no_orphan_facts`, which checks that each fact entity in a project links to at least one lookup or classifier.

---

## Generating Documentation from a Target Model

Use `scripts/target_model/generate_target_model_docs.py` to create readable documentation from a target model YAML file. It supports four output formats:

| Format     | Best for                              | Output file   |
|------------|---------------------------------------|---------------|
| `html`     | Sharing or presenting the model       | `<stem>.html` |
| `excel`    | Reviewing the model or finding gaps   | `<stem>.xlsx` |
| `markdown` | Wikis and version-controlled guides   | `<stem>.md`   |
| `sims`     | Target-model reference for SIMS documentation; not a list of SIMS capabilities | `<stem>.sims.md` |

```bash
# Generate all formats (default)
python scripts/target_model/generate_target_model_docs.py resources/target_models/sead_standard_model.yml

# HTML only — recommended for sharing with archaeologists and data managers
python scripts/target_model/generate_target_model_docs.py resources/target_models/sead_standard_model.yml --format html

# Excel for gap-analysis workshops
python scripts/target_model/generate_target_model_docs.py resources/target_models/sead_standard_model.yml --format excel

# Target-model reference for Authority Service docs
python scripts/target_model/generate_target_model_docs.py resources/target_models/sead_standard_model.yml --format sims

# Custom output directory
python scripts/target_model/generate_target_model_docs.py my_model.yml --format all --output-dir /tmp/model-docs
```

Files are saved to `docs/generated/` by default. Run `python scripts/target_model/generate_target_model_docs.py --help` to see all options and format details.

---

## Related Documentation

- [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) — full project YAML reference, including the `metadata.target_model` field
- [TARGET_MODEL_SCHEMA_REFERENCE.md](TARGET_MODEL_SCHEMA_REFERENCE.md) — generated field-by-field schema reference derived from the Pydantic models
- [USER_GUIDE.md](USER_GUIDE.md) — editor UI guide, including the Check Conformance button and Conformance panel
- [docs/proposals/done/TARGET_MODEL_CONFORMANCE_ENHANCEMENTS.md](proposals/done/TARGET_MODEL_CONFORMANCE_ENHANCEMENTS.md) — closed consolidation record for the delivered conformance backlog and deferred follow-up
