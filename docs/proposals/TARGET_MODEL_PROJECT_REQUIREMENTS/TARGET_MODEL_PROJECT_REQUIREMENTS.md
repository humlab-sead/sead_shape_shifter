# Target Model Project Requirements

## Status

- Proposed change request — draft for review
- Scope: decisions for project entity, link, and foreign-key value requirements; implementation is separate work
- Goal: make project requirements describe the rows and relationships a project supplies or resolves, and close the model rules the format cannot express today
- Related: [Target Model SEAD Backlog](../done/TARGET_MODEL_SEAD_BACKLOG.md) (model-to-SEAD gaps and model metadata decisions); [Target Model Coverage Review](TARGET_MODEL_COVERAGE_REVIEW.md) (2026-11-12 snapshot); [Report Target Model Coverage Against SEAD](../SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) (coverage CLI)
- Closed inputs: [archived target-model review](archive/TARGET_MODEL_REVIEW.md), [missing entity candidates](archive/TARGET_MODEL_MISSING_ENTITY_CANDIDATES.md), and [conditional FK candidates](archive/TARGET_MODEL_CONDITIONAL_CANDIDATES.md)
- Conditional bridge implementation and the dependent `site_location` model change are tracked in [#1099](https://github.com/humlab-sead/sead_shape_shifter/issues/1099).

## Summary

Keep target-model foreign keys as declarations of target database relationships. Define project requirements from the rows and relationships a project supplies or resolves: a project includes an entity when it supplies rows to reconcile or create, declares a link when it resolves a foreign key through local `system_id` values, and supplies foreign-key values for the rows selected for insertion.

Direct target IDs and conditional direct foreign keys already follow this contract. The remaining work is to support conditional foreign keys behind a bridge, apply the rule to `site`/`site_location`, give ID-valued foreign keys an explicit local column name, report project columns the model replaced, and record decisions for target-table defaults and schema resolution. Model-to-SEAD gaps and other model metadata decisions are tracked in the [Target Model SEAD Backlog](../done/TARGET_MODEL_SEAD_BACKLOG.md).

## Problem

The target model describes target tables, columns, and foreign keys. Project conformance checks whether project entities, links, and columns are declared. These serve different purposes, but current settings can make it unclear whether a project must represent a relationship that already exists in the target database.

For example, `site` is a required entity, `site_location` is a required bridge entity, and `site` declares a required foreign key to `location` via `site_location`. A project that only references existing SEAD `site_id` values must still include `site_location` and link it to `location`, repeating relationships that already exist. A project that creates site rows does need that relationship. The `location` → `location_type` foreign key shows the intended conditional pattern, but conditional foreign keys cannot declare `via`, so `site` → `location` cannot use it.

Other parts of the rule have no support today. A target-model foreign key names its local column by the target entity's `public_id`, so a database foreign key on a differently named column cannot be declared. A project that still declares the removed `site.site_type_id` column receives no conformance message naming its replacement. Two format questions also remain open: whether the model can state a target-table default, and how its unqualified `target_table` values resolve when the deployment exposes the same tables in `public` and `clearing_house`.

## Scope

- Define project entity, link, and foreign-key value requirements for target-model lookup, classifier, fact, and bridge entities.
- Decide how the requirements interact with direct target IDs, local `system_id` links, and conditional foreign keys, including the `location`, `site`/`site_location`, and `method`/`method_group` cases.
- Specify the remaining Shape Shifter changes: conditional foreign keys behind a bridge, a local column name for ID-valued foreign keys, a conformance message for replaced project columns, and decisions for target-table defaults and schema resolution. Implementation is outside this proposal.

## Non-Goals

- Aligning `resources/target_models/sead_standard_model.yml` with `docs/sead/columns.csv`: unmapped tables, column type and nullability differences, foreign-key defects, the conditional foreign-key pair list, entity metadata decisions, and the deployment-time ID generator audit. The [Target Model SEAD Backlog](../done/TARGET_MODEL_SEAD_BACKLOG.md) owns these.
- Reporting model coverage or adding the coverage CLI; the [coverage boundary proposal](../SEAD_TARGET_MODEL_COVERAGE_BOUNDARY/SEAD_TARGET_MODEL_COVERAGE_BOUNDARY.md) owns that.
- Changing target database tables, columns, or foreign-key constraints.
- Changing Core foreign-key links from local `system_id` values to target IDs, or extending direct target-ID value sources beyond the Change Request Ingester contract, including bridge foreign keys that use `via`.
- Modelling text-symbol references as target-model foreign keys. Target-model foreign keys describe links to a target entity's `public_id`.
- Provider-UUID identity policy (which provider keys stay stable across resubmissions, conflict precedence, and SIMS or Business Key representation) and sample resubmission identity. Both stay deferred as recorded in the archived review.

## Current Behavior

Verified against the tree on 2026-12-24; the `method` requirement was updated on 2026-12-30. Model counts and model-to-SEAD differences are in the [backlog](../done/TARGET_MODEL_SEAD_BACKLOG.md).

- Target-model entity `required: true` means every conforming project must include that entity. Foreign-key `required: true` means every conforming project must declare the project link, including the bridge path for a `via` foreign key. Column `required` controls whether a project must provide that column. These are project conformance requirements, not target database nullability or evidence that a row will be inserted. See the [Target Model Guide](../../TARGET_MODEL_GUIDE.md).
- The Change Request Ingester accepts `foreign_key_value_sources.<target>: public_id` for a supported direct foreign key. That exempts the lookup entity and Core link for that foreign key, and the ingester checks the supplied IDs against the target database. Core foreign-key links continue to use local `system_id` values, and `system_id` remains the default. See [Direct Target-Id Foreign Keys](../done/DIRECT_TARGET_ID_FOREIGN_KEYS/DIRECT_TARGET_ID_FOREIGN_KEYS.md).
- A `required_when` foreign key is checked after reconciliation in the Change Request Ingester, against rows selected for insertion. Project-only conformance does not evaluate it; the `CONDITIONAL_FK_AWAITING_RECONCILIATION` info message was removed in `00d58df2`. The [Target Model Guide](../../TARGET_MODEL_GUIDE.md) still says conformance reports the rule as awaiting reconciliation and needs updating.
- The current model sets `location.required: true`, `location_type.required: false`, and `location` → `location_type` conditional on new `location` rows. `site` is required, `site_location` is required, `site` → `location` is required via `site_location`, and `site` → `site_type` is optional via `site_site_type`. `method` and `method_group` are optional, the `method_group` foreign key is optional, and the `method_group_id` column is required.
- Project columns absent from the target model are not reported by conformance. The Change Request Ingester drops them from the package and reports a `skipped_columns` warning. Projects still declare `site.site_type_id`, for example [rebecka-arbodat-2/shapeshifter.yml](../../../data/projects/rebecka-arbodat-2/shapeshifter.yml).
- `ColumnSpec` has no `default` field. `ForeignKeySpec` has `entity`, `required`, `via`, and `required_when`; the local foreign-key column is always the target entity's `public_id`.
- Model `target_table` values are unqualified. The Change Request Ingester's `inline_staging` deploy strategy requires an explicit `staging_target_schema` and renders schema-qualified relations. The default direct deploy strategies render unqualified table names, relying on the connection's schema resolution.

## Proposed Design

### Separate target relationships from project requirements

Keep target-model foreign keys as declarations of target database relationships. Do not remove a foreign key because a project supplies a direct target ID or does not create the relationship rows; the target database foreign key keeps enforcing referential integrity on stored rows.

Treat project entity presence, project links, and foreign-key values as separate requirements:

- **Project entity:** a project includes an entity when it supplies rows to reconcile or create for that target entity, or when the model independently marks the entity `required: true` for every conforming project.
- **Project link:** a project declares a link when it resolves the foreign key through the local `system_id` path. A valid direct `public_id` declaration needs no lookup entity or Core link for that foreign key.
- **Foreign-key values:** a project supplies the values the target-model rules require for rows selected for insertion. A direct target ID must identify an existing target row and pass the target-database check.
- **Relationship or bridge rows:** a project includes a bridge entity when it creates or reconciles relationship rows. It need not include bridge rows merely to restate relationships that already exist between target rows.

Keep entity-level `required: true` independent of foreign keys. Use it only when every conforming project must include the entity, and do not infer project entity or link requirements from a target column's nullability or from the existence of a target database foreign key. Use `required_when` for requirements that apply only when rows will be inserted.

Keep one value source per entity and foreign key. A project that needs direct IDs for some source rows and local `system_id` links for other rows on the same foreign key uses separate project entities. The system does not infer the value source from row values or from the presence of a lookup entity. Per-row mixing is not part of this contract.

Apply the rules to the open cases:

- `location`: the mixed direct-ID and reconciliation question is answered by separate project entities. `location` → `location_type` stays conditional and `location_type` stays optional.
- `site` and `site_location`: keep `site` required in every conforming project, drop the project-wide `site_location` requirement, and make `site` → `location` conditional on new `site` rows. A project that only references existing sites needs neither `site_location` rows nor the bridge link. This change awaits #1099.
- `method` and `method_group`: `method_group` stays optional while `method_group_id` stays a required project column, so a project may supply a known group ID without declaring the group entity.

### Support conditional foreign keys behind a bridge

The implementation tracked in #1099 will allow `required_when` on a foreign key that declares `via`. The structural validator must accept the combination while still rejecting one foreign key that declares both `required` and `required_when`.

Once implemented, project-only conformance will not evaluate the condition. Validation after reconciliation will require the bridge entity and its link to the target only when reconciliation selects rows of the owning entity for insertion; rows that match existing records or are accepted as updates will not activate it. Issue #1099 also covers changing `site` → `location` to `required_when: {has_new_rows: site}` and setting `site_location.required` to `false`.

### Give ID-valued foreign keys an explicit local column

A target-model foreign key links a local column to the target entity's `public_id`. The local column is normally named after that `public_id`. Add an optional `column` to `ForeignKeySpec` for an ID-valued foreign key whose local column has a different name, defaulting to the target `public_id`. Use the declared column wherever foreign-key columns are derived: conformance, required-column checks, foreign-key projection, direct target-ID checks, and insert planning.

Keep target-model foreign keys ID-based. A source foreign key that references a text column, such as `analysis_*.qualifier`, `low_qualifier`, or `high_qualifier` to `tbl_value_qualifier_symbols.symbol`, is not a link to an entity's `public_id`; do not declare it as a target-model foreign key. The columns stay listed and the database constraint stays in force. The foreign-key audit must treat source foreign keys that do not reference the target table's `public_id` separately instead of reporting a missing entity foreign key.

A model foreign key without a database constraint stays allowed only with `reference_entity` on its column. `site_preservation_status` no longer declares a foreign key to `contact`; `assessment_author_contact_id` keeps `reference_entity: contact`. The remaining model declarations that need this work are tracked in backlog item TM-2.

### Report project columns the model replaced

Add conformance reporting for project columns that the target model does not list. Report `site.site_type_id` with a message that names `site_site_type` as the replacement. Report other absent project columns the same way so removed columns do not pass silently. The ingester's `skipped_columns` warning remains.

### Keep target-table defaults outside the model

Do not add a `default` field to `ColumnSpec`. Target defaults stay outside the target model, and a project provides every column marked `required`. This closes the archived `method.method_group_id` default question: `method_group_id` stays required and the optional `method_group` entity stays independent. `docs/sead/columns.csv` does not report defaults, so a copy in the model would drift.

### Resolve `target_table` against one explicit schema

Keep model `target_table` values unqualified. Every path that reads or writes target tables resolves them against one explicitly selected schema. `inline_staging` already requires `staging_target_schema` and renders qualified names. Direct deployment, audit, and lookup paths must select one schema through configuration or a pinned connection `search_path`, and fail or report ambiguity instead of resolving through an implicit search path.

## Alternatives Considered

- **Require every project to mirror all target relationships.** Rejected because projects would repeat existing target rows and relationships they do not create or reconcile.
- **Infer direct-ID mode from the values or absence of a lookup entity.** Rejected because adding or removing a project entity could silently change how foreign-key values are interpreted.
- **Use target database nullability and foreign keys as project inclusion rules.** Rejected because database constraints govern stored rows, while project conformance governs what a project declares and provides.
- **Let `required: true` mean "required only when rows are inserted".** Rejected because it would change the project-wide meaning of the field. Use `required_when` for insert-dependent requirements.
- **Keep `site` → `location` unconditional.** Rejected because a project that only references existing sites would still have to declare `site_location`.
- **Add a `default` field to `ColumnSpec`.** Rejected because the maintained schema reference does not report defaults, so the model would carry a separate, drifting copy.
- **Qualify `target_table` names in the model.** Rejected because the model stays schema-neutral and the deployment selects one schema; the schema reference is also schema-neutral and filters `public` when read.
- **Support text-key or alternate-reference-column foreign keys in the model.** Rejected because target-model foreign keys map ID links to a target `public_id`; text-symbol references remain column data and database constraints.

## Risks And Tradeoffs

- A direct target ID can be checked for existence but may still identify the wrong existing row. Project review must confirm that the supplied ID represents the intended target.
- An overly broad direct-ID exemption could hide another relationship or independent entity requirement. Apply the exception per foreign key and retain all other conformance checks.
- Conditional foreign keys are evaluated only after reconciliation; project-only conformance stays silent about whether the condition applies. A conditional bridge check depends on the Change Request Ingester running that check.
- Dropping the global `site_location` requirement and changing `site` → `location` changes project conformance results and pinned test baselines for existing projects.
- Adding a local column to `ForeignKeySpec` touches every code path that derives a foreign-key column name and the schema-reference tests.
- Leaving `target_table` unqualified keeps schema selection in deployment configuration; a wrong `search_path` still targets the wrong schema.
- New conformance messages for replaced project columns may surface existing projects that were previously migrated only by ingest warnings.
- Keeping `site.required: true` requires a project that only references existing sites to include a `site` entity.

## Testing And Validation

These checks apply to the separately tracked implementation work.

- Project conformance: a project that only references existing `site` rows needs neither `site_location` nor the bridge link; a project inserting `site` rows needs `site_location` and its link to `location` after reconciliation; a mix of existing and new rows follows the insert set.
- Structural validation: `required_when` with `via` is accepted; one foreign key declaring both `required` and `required_when` is rejected; direct conditional foreign keys keep their current behavior.
- Foreign-key local column: a model foreign key with a local `column` validates, and conformance, required-column checks, projection, direct-ID checks, and insert planning use that column. A foreign key without `column` keeps the target `public_id` default.
- Replaced columns: a project declaring `site.site_type_id` receives a conformance message that names `site_site_type`; other project columns absent from the model are reported.
- Schema resolution: `inline_staging` still requires `staging_target_schema`; an ambiguous or unqualified target resolution fails or resolves only through the explicit schema.
- Target defaults: `ColumnSpec` has no `default`; `method.method_group_id` remains required for projects.
- Run the target-model test suites, the conformance baselines, the ingester target projection tests, and `make lint`; update pinned baseline counts only for the intended conformance changes.

## Acceptance Criteria

- `P-AC-1` The target-model guidance distinguishes target database relationships from project entity, link, and foreign-key value requirements, and no longer states that project conformance reports conditional foreign keys as awaiting reconciliation.
- `P-AC-2` A project that only references existing `site` rows requires neither `site_location` nor a `site` → `location` link; a project that inserts `site` rows requires `site_location` and its link to `location` after reconciliation.
- `P-AC-3` `required_when` is accepted on a foreign key with `via`, and one foreign key declaring both `required` and `required_when` is still rejected. Validation after reconciliation applies the bridge condition only to rows selected for insertion.
- `P-AC-4` Each entity and foreign key keeps one value source. A project that needs both direct IDs and local `system_id` links on the same foreign key uses separate project entities, and the default `system_id` path and existing direct-ID behavior are unchanged.
- `P-AC-5` `ForeignKeySpec` supports an optional local `column` for ID-valued foreign keys; conformance, required-column checks, projection, direct-ID checks, and insert planning use it. No model foreign key names a column the owning table lacks; text-symbol references are not target-model foreign keys; `site_preservation_status` declares no foreign key to `contact`.
- `P-AC-6` A project that still declares `site.site_type_id` receives a conformance message naming `site_site_type`, and other project columns absent from the model are reported.
- `P-AC-7` `ColumnSpec` has no `default` field; `method.method_group_id` remains a required project column; target defaults stay outside the model.
- `P-AC-8` Model `target_table` values remain unqualified, and every path that reads or writes target tables resolves them against one explicitly selected schema without relying on an implicit search path.
- `P-AC-9` The `location`, `site`/`site_location`, and `method`/`method_group` cases follow the rules: `site_location` is optional and conditional on new `site` rows; `method_group` is optional while `method_group_id` is required; `location` uses separate project entities for mixed value sources.
- `P-AC-10` The standard model passes specification validation and the documented conformance tests after the rule-driven model changes, with only the intended conformance result changes.

## Planning Handoff

**Confirmed constraints**

- Target-model foreign keys describe target database relationships; Core foreign-key links use local `system_id` values.
- Direct target IDs require an explicit `foreign_key_value_sources.<target>: public_id` declaration and target-database existence checks; the exception applies only to that foreign key.
- Entity `required: true` is an independent project-wide requirement; `required_when` applies after reconciliation against rows selected for insertion.
- `site` remains independently required in every conforming project.
- One value source per entity and foreign key; direct-ID and `system_id` values are not mixed in one foreign-key column. Separate project entities are the supported mixed-mode representation.
- The proposed conditional foreign key can declare `via`; `site` → `location` becomes conditional and `site_location` becomes optional in #1099.
- Target-table defaults stay outside the model; model `target_table` names stay unqualified and deployment selects one schema.

**Expected validation**

- Project-only conformance distinguishes independent required entities, local links, valid direct-ID declarations, and absent-project-column messages.
- Post-reconciliation validation checks conditional direct and bridge requirements against rows selected for insertion.
- Change Request Ingester validation still rejects missing required foreign-key values and nonexistent direct target IDs.
- Model and format tests keep specification validation clean and the conformance baselines move only as intended.

**Open questions and where to resolve each**

| Question | Resolve by |
|---|---|
| Is the optional local `column` on `ForeignKeySpec` the accepted representation for `value_qualifier_symbol.cardinal_qualifier_id`, or should the foreign key stay outside the model? | Before applying backlog item TM-2 |

## Recommended Delivery Order

1. Support `required_when` on `via` foreign keys and apply the `site`/`site_location` setting changes.
2. Add the local column to `ForeignKeySpec`, then apply the model foreign-key fixes tracked in backlog item TM-2.
3. Add the replaced-column conformance message for `site.site_type_id` and other absent project columns.
4. Document the rules and update the target-model guide; confirm the default and schema-resolution behavior.

## Final Recommendation

Adopt project requirements based on the rows and relationships a project supplies or resolves, not on the full target-model graph. Support conditional foreign keys behind bridges, give ID-valued foreign keys an explicit local column, report project columns the model replaced, keep target defaults and schema selection outside the model, and track model-to-SEAD gaps in the [backlog](../done/TARGET_MODEL_SEAD_BACKLOG.md).
