# SEAD Change Request Ingester

This package implements the `sead_change_request` ingester for Shape Shifter.

Its job is to take normalized submission tables, validate them against a target model, resolve the identity work needed for SEAD change requests, and emit a deploy artifact bundle that can be reviewed and executed outside Shape Shifter.

## Overview

This ingester produces deployable change-request artifacts rather than loading rows directly into the live SEAD database.

It does not load rows directly into a live SEAD database. Instead, it prepares a change package and renders that package as a bundle containing deploy SQL, placeholder revert and verify SQL, a manifest, and any payload sidecar files required by the selected deploy strategy.

The Shape Shifter ingester protocol still defines `validate()` and `ingest()`, but their file input is retired:

- `get_metadata()` reports no supported file formats
- `validate()` and `ingest()` return structured input failures before resolving a source, and a `Path` or `str` cannot select tables from `config.extra`
- normalized tables reach the workflow through the public `validate_tables()` and `ingest_tables()` methods
- the package also implements the optional `TableSourceIngester` protocol from `backend.app.ingesters`, so callers can discover table support with a runtime check

`validate_tables()` checks the source bundle, target model, submission context, identity workflow, and target-projection path without emitting a final bundle. `ingest_tables()` runs the same preparation path, then performs collision checks, builds the change package, renders a deploy artifact, and writes the bundle to the configured output folder. Both methods reuse the private `_validate_bundle()` and `_ingest_bundle()` methods after the input adapter runs.

The input adapter deep-copies each supplied DataFrame, sanitizes the copied column labels with `src.utility.sanitize_columns`, and keeps workflow-internal labels (`_`-prefixed or ending in `__existing`) unchanged. Entity names, values, dtypes, and timezone-aware values are preserved. `source_name` is diagnostic metadata only; it is never opened or resolved as a path.

The project-only composition helper and routes in `backend.app` are the operator entry point. They authorize a saved project with `project:execute` and pass its normalized tables through `validate_tables()` and `ingest_tables()`.

## Pipeline

The implementation follows this high-level flow:

```text
receive normalized tables in memory through validate_tables() or ingest_tables()
  -> copy each table and sanitize the copied column labels
  -> validate the resolved config inputs
  -> leave out tables whose entity is not in the target model
  -> plan each table against the target model
  -> orchestrate identity work via injected clients
  -> project PK/FK values
  -> run optional collision checks
  -> assemble the change package, without columns the target model does not list
  -> render the deploy artifact
  -> emit the artifact bundle
```

The shared workflow up to target projection lives in `prepare_change_request()` in [preparation.py](./preparation.py).
Helper result shaping for bundle validation and ingestion lives in [result_builders.py](./result_builders.py).

## Module Dependencies

At a package level, the dependency shape is intentionally simple:

- [contracts.py](./contracts.py) is the shared internal type layer used by most modules
- [ingester.py](./ingester.py) is the protocol adapter and top-level runtime entry point
- [preparation.py](./preparation.py) is the shared workflow hub for the reusable middle of the pipeline
- [__init__.py](./__init__.py) is the package export surface rather than a runtime workflow step

This diagram shows the main workflow-oriented module dependencies without drawing every shared-type import from [contracts.py](./contracts.py):

```mermaid
flowchart LR
  Input["input_resolution.py<br/>resolve_inputs()"] --> Plan["planning.py<br/>plan_bundle()"]
  Plan --> Prep["preparation.py<br/>prepare_change_request()"]
  Prep --> Work["identity_work.py<br/>build_identity_work_plan()"]
  Prep --> Orch["orchestration.py<br/>orchestrate_identity_assignments()"]
  Orch --> Resolve["identity_resolution.py<br/>resolve_planned_tables()"]
  Resolve --> Project["target_projection.py<br/>project_target_ids()"]
  Project --> Collisions["collision_checks.py<br/>check_projected_collisions()"]
  Project --> Package["package_builder.py<br/>build_change_request_package()"]
  Package --> Render["sql_builder.py<br/>build_deploy_artifact()"]
  Render --> Write["artifact_writer.py<br/>write_artifact_bundle()"]
  Prep --> Results["result_builders.py<br/>build_validation_result()<br/>check_ingestion_preconditions()"]
  Adapter["ingester.py<br/>protocol adapter"] --> Input
  Adapter --> Prep
  Adapter --> Results
  Adapter --> Collisions
  Adapter --> Package
  Adapter --> Render
  Adapter --> Write
  Types["contracts.py<br/>shared internal contracts"] -.-> Input
  Types -.-> Plan
  Types -.-> Prep
  Types -.-> Orch
  Types -.-> Resolve
  Types -.-> Project
  Types -.-> Results
  Types -.-> Collisions
  Types -.-> Package
  Types -.-> Render
  Types -.-> Write
  Exports["__init__.py<br/>package exports"] -.-> Adapter

  classDef runtime fill:#e7f4ea,stroke:#5b8a67,color:#1f3325;
  classDef support fill:#fff6d9,stroke:#c49a19,color:#3f3200;
  classDef foundation fill:#e8f0fb,stroke:#5b7da6,color:#1d3557;

  class Adapter,Input,Plan,Prep,Orch,Resolve,Project,Collisions,Package,Render,Write runtime;
  class Work,Results support;
  class Types,Exports foundation;
```

## Key Concepts

### Resolved Inputs

The public file methods keep their declared file arguments so the shared request and response models stay unchanged, but they reject retired file input. Normalized tables enter through `validate_tables()` and `ingest_tables()`, which accept a `Mapping[str, pd.DataFrame]` plus an optional diagnostic `source_name`.

Inside the package, those inputs are normalized into stable internal contracts defined in [contracts.py](./contracts.py), including:

- `SourceTableBundle`: normalized input tables plus source-level warnings
- `SubmissionContext`: submission metadata used to build the bundle name and SQL headers
- `PlannedTable`: source table plus planned row actions
- `IdentityAssignment` and `IdentityResolutionResult`: resolved per-row identity state
- `TargetProjectionResult`: output-ready tables with target-facing PK/FK values
- `ChangeRequestPackage`: rows selected for insertion into the final change request
- `DeployArtifact`: rendered SQL plus bundle metadata and sidecar files

### Submission Tables

When the target model has a `submission` entity, the ingester builds the `submission_state`, `data_provider`
and `submission` tables (`submission_tables.py`) and refuses source tables with those names. The one exception
is the project's fixed `data_provider` table: when it holds exactly the trusted provider ID and code, the built
table replaces it. No row is written for `submission_state` or `data_provider`, so their required columns are
not checked.

A foreign key from an entity to its own table, such as `dataset` to `dataset`, is ignored. Its column would be
the entity's own ID column, so the package has no column that can hold the reference.

### Preparation Workflow

`prepare_change_request()` exists to keep the shared workflow out of the protocol adapter.

It prepares:

- resolved inputs
- per-table planning output
- identity orchestration output
- resolved identity tables
- projected tables

Before any SIMS call, preparation checks required target values that are already known from row data or a Core link (`known_required_value_diagnostics()`). When one is missing, it stops there and returns the same diagnostics that the check after projection gives. Values that come from identity assignment, a target-ID lookup, `foreign_key_value_sources: public_id` or a conditional FK are checked later.

Both checks cover only rows that can be written: new rows, updates of existing rows, and blocked rows. A row that only refers to an existing SEAD row, or that shares the new ID of its parent in a reconciliation group, supplies an ID for links and may lack required values and foreign keys.

When SIMS returns a `proposed` or `confirmed` Binding Set, preparation uses the returned assignments directly in identity resolution and projection. Matched references and grouped rows use the same IDs they would use for a confirmed set. A set in another state, such as `rejected`, blocks the rows it assigned. Missing target IDs or SIMS UUIDs, an approved ID mismatch, and existing input or FK diagnostics still block the run.

Preparation never confirms a set. If an exception occurs after SIMS returned a proposed set, including when orchestration raises `BindingSetRunInterrupted`, preparation calls `reject_binding_set` once and adds the outcome to the exception as a note. The protocol entry points convert that exception into `ValidationResult.errors` or `IngestionResult.error_details`, including the note, so the operator sees the original failure and any reject outcome. A set whose state is unknown is not rejected.

After preparation returns, the project-only API entry point owns the remaining checks and side effects:

- **Validate** checks real SIMS capabilities, then uses a local stand-in for scope-contract registration and identity resolution. It uses placeholder IDs, wraps target sequence reservations, and runs the same preconditions, target collision checks, and in-memory deploy rendering as Dispatch. It does not create or reject a SIMS Binding Set, call `nextval`, reserve a run folder, write files, confirm a set, or associate a change request name. Its result says that SIMS identity reuse, business-key contract acceptance, batch acceptance, and Binding Set confirmation were not checked. Direct callers of `validate_tables()` provide their own `sims_client`.
- **Dispatch** stages the complete package under a temporary name, confirms a proposed set, optionally associates the change request name, and publishes the bundle by renaming it. A failure before known confirmation rejects the proposed set once, removes the run folder, and reports the original failure plus the reject outcome. A failure after known confirmation, including a lost confirm response where SIMS refuses rejection, never rejects the set and publishes no bundle.

The main ingester owns protocol-facing concerns such as converting failures into `ValidationResult` or `IngestionResult`, running collision checks, rendering deploy artifacts, and writing files to disk.

### Deploy Strategies

Deploy rendering is separated behind a strategy boundary in [sql_builder.py](./sql_builder.py).

Current strategies:

- `inline_insert`: renders inline `INSERT` statements into the deploy SQL
- `copy_csv`: renders payload sidecar files plus `\copy`-based deploy SQL
- `inline_staging`: stages rows in temporary tables, resolves local foreign keys, and inserts into a named target schema

The ingester resolves the requested strategy from `IngesterConfig.extra["deploy_strategy"]` and passes it into artifact rendering.
`inline_staging` also needs `extra["staging_target_schema"]`. For a saved project the backend sets it from `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA`; callers cannot set it in the request.
Its deploy SQL requires an ID sequence only on tables where the database assigns IDs; a table loaded with SIMS IDs may have none.

All three strategies apply one temporal rule. For a target column declared with type `date`, the rendered literal uses only the normalized calendar date. For a timezone-naive timestamp target, the literal keeps the normalized calendar and clock fields and drops timezone metadata without conversion. An explicitly timezone-aware target type such as `timestamp with time zone` or `timestamptz` fails with a clear `ValueError` before the artifact bundle is written.

### Tables And Columns Written

The target model decides which tables a change request contains. `resolve_inputs()` leaves out every source table whose entity is not in the target model, before planning and any SIMS call. Projects use such entities as intermediate steps. `validate_tables()` names them in one warning, and the manifest lists them under `skipped_entities`. The run stops with an error when entities are left out and nothing but the submission tables remains, because the project then has nothing to deliver.

The target model also decides which columns the deploy SQL and the CSV payload files contain. For each entity, the package builders keep:

- the columns listed under `columns`
- `public_id` and `public_uuid`
- the ID column of each foreign key, except a foreign key with `via`, which has no column in the entity's own table

Every other column is left out of the package, for inserts and updates and for all three strategies. Business keys, links and New-value overrides are read before the columns are left out, so a project can use an unlisted column in `keys` or in a join.

`validate_tables()` returns one warning for each entity with columns left out, and the manifest lists them under `skipped_columns`. Check the list for misspelled names: a misspelled optional column is skipped, while a missing required column is still an error. Columns of rows that only refer to existing SEAD records are not reported, because those rows are not written.

### Tracked Rows

A tracked row is a new row of an entity that the target model tracks and gives a target table. SEAD records each one with its UUID and the submission that added it.

SIMS is the only issuer of these UUIDs. The ingester writes the returned UUID into the column named by the entity's `public_uuid`, replacing any value the project supplied. It does not generate UUIDs.

A run that adds tracked rows fails before writing a bundle when:

- the entity has no `public_uuid` in the target model
- SIMS returned no UUID for a row
- the target model has no `submission` entity, or the run has no submission ID

### Project Identity Overrides

The backend may pass the ingester a project-effective target model that changes a reconciled entity to `tracked`/`allocate`. The override does not change the shared target-model file. A row with a supplied `public_id` remains a reference; a row without one is sent to SIMS for allocation without a reconciliation specification or New approval. SIMS may match an existing identity instead of issuing a new ID.

The usual business-key checks still run before identity work for every transformed row of the overridden entity, including rows with an existing `public_id`. Declared keys must be valid and unique. A missing component is allowed only when it is listed in `nullable_keys`; required components must be present, and a complete key cannot be missing.

Before saving and again before dispatch, the backend checks saved reconciliation state. A committed New approval, any mapping-sidecar alias, or a saved group whose parent is New or has no decision blocks the override. Accepted-parent groups remain usable through their accepted links; the ingester does not rewrite those links. For a new tracked insert, the target model still needs `public_uuid` and `submission`, and the normal runtime SIMS capability preflight can stop allocation.

### Deploy Checks And Records

The deploy SQL of all strategies checks what it writes and records it, in the same transaction. Each step is a `DO` block that raises an error, so a failure rolls back the whole change request. The code is in [deploy_guards.py](./deploy_guards.py).

| Step | Fails when | Strategies |
|---|---|---|
| Update of an existing row | the `UPDATE` matches no row | `inline_insert`, `copy_csv` |
| Reference check, after all inserts | a column with `reference_entity` holds an ID that no row has | all |
| Tracked-row record, after the reference checks | fewer rows were recorded than added, for example because the entity name is missing from `tbl_tracked_entity_types.entity_type` | all |

Reference checks cover only the columns the change request writes. Records go to `tbl_submission_tracked_entities`; child rows are not recorded. SIMS does not read SEAD, so these checks are where a missing row is found.

## Module Map By Workflow Step

### Foundation And Package Surface

- [contracts.py](./contracts.py): shared internal data structures, enums, bundle naming helpers, and the `PendingConfirmationReport` contract
- [__init__.py](./__init__.py): public package export surface for the main ingester-facing types and helper functions

### Step 1: Resolve Inputs

- [input_resolution.py](./input_resolution.py): resolves in-memory tables, rejects retired file input before reading `config.extra`, validates ingester config inputs, resolves the target model, submission context, fallback identity assignments, and deploy strategy

### Step 2: Plan Work

- [planning.py](./planning.py): plans per-row actions for each source table and assembles `PlannedBundle`
- [identity_work.py](./identity_work.py): groups planned rows into existing, allocation, reconciliation, and bridge work queues

### Step 3: Run The Shared Preparation Path

- [preparation.py](./preparation.py): shared workflow hub used by both private bundle methods
- [orchestration.py](./orchestration.py): thin orchestration over injected SIMS and reconciliation clients
- [identity_resolution.py](./identity_resolution.py): applies identity assignments back onto planned tables
- [tracked_rows.py](./tracked_rows.py): writes the SIMS UUIDs into new tracked rows and reports rows that cannot be recorded
- [target_projection.py](./target_projection.py): rewrites local working IDs into target-facing PK/FK values

### Step 4: Shape Validation And Precondition Results

- [result_builders.py](./result_builders.py): converts preparation output into `ValidationResult` or precondition failures for `IngestionResult`

### Step 5: Finish The Ingestion-Only Path

- [collision_checks.py](./collision_checks.py): optional target-side collision checks before package generation
- [package_builder.py](./package_builder.py): selects insertable rows and builds the in-memory change package
- [sql_builder.py](./sql_builder.py): renders deploy artifacts and strategy-specific payload metadata
- [inline_staging_sql.py](./inline_staging_sql.py): renders the SQL for the `inline_staging` strategy
- [deploy_guards.py](./deploy_guards.py): renders the update checks, reference checks and tracked-row records
- [artifact_writer.py](./artifact_writer.py): writes deploy, revert, verify, manifest, and payload files to disk

### Runtime Entry Point

- [ingester.py](./ingester.py): protocol adapter that rejects the retired file input, coordinates the bundle workflow, converts expected failures into protocol results, and invokes file emission

### Package Documentation

- [DIAGRAMS.md](./DIAGRAMS.md): sequence diagrams for the shared preparation, validation, and ingest flows

## Configuration And Injected Collaborators

The ingester uses `IngesterConfig.extra` for package-specific settings.

Common inputs include:

- `target_model`: required `TargetModel` or raw target-model payload
- `submission_context`: required submission metadata
- `tables` or `source_bundle`: in-memory input tables used by the private bundle methods; the retired public file methods never read them
- `identity_assignments`: optional fallback row assignments
- `deploy_strategy`: optional deploy renderer name or strategy instance
- `trusted_project_context`: required for the API path; the backend supplies it from the
  authorized saved project and the ingester must not take these values from caller input

### Trusted Project Inputs

`trusted_project_context` carries five values the caller cannot set:

- `scope_name`: the registered `provider://<provider-code>/<provider-schema>` scope for the
  saved pair. SIMS requests use this value, so no `sead-change-request:<project>` fallback
  remains and a caller-supplied `sims_scope_name` is rejected.
- `data_provider_id`: the operator-reconciled SEAD provider ID from the project's single
  fixed `data_provider` row. Before any SIMS work, the ingester confirms the ID and the saved
  provider code identify one existing `tbl_data_providers` row. A missing target-database
  connection or an unmatched row blocks the run.
- `business_keys`: the ordered `EntityConfig.keys` per entity. For every project entity whose
  effective strategy is tracked, including an entity enabled by a project identity override,
  the transformed delivery must contain each required key value and the keys must be unique.
  The check includes rows with an existing `public_id`. A failure blocks the run before any
  SIMS identity request or bundle write.
  The backend adds `submission: [submission_name]`, because a project cannot supply that table.
  SIMS therefore treats a submission name that is used again in one provider scope as the same
  submission.
- `nullable_keys`: for each entity that declares it, the key columns that may hold a missing
  value. The context lists only entities with a declaration. A missing value in one of these
  columns passes the key check; a missing value in any other key column, or a row in which every
  key column is missing, still blocks the run. This list is not part of the SIMS contract.
- `provider_code` and `provider_schema`: the saved pair, used to reject a conflicting nested
  `submission_context`.

Declared keys become one deterministic SIMS business key serialized as
`[1, [[column, type, value], ...]]` in declared order. Entities without declared keys keep the
field-based identity value. Within the same provider-schema scope, matching declared keys resolve
to the same SIMS identity across runs, even when the run ID changes.

A missing value in a column declared in `nullable_keys` is serialized as `[column, "null", ""]`,
whatever kind of missing value it was (null, NaN, empty text, whitespace). The registered SIMS
contract stays the ordered key list, so SIMS needs no change. A row that still has a missing value
in a required target column, such as a required foreign key, is reported before any SIMS request
and the Change Request is not dispatched.

The context also carries committed reconciliation data from the mapping sidecar, after the backend
has checked it against the saved reconciliation specification. For grouped labels,
`verified_local_only_aliases` maps each entity's child keys to their parent key. An alias is
verified only when the saved group still places the child under that parent and the parent's
decision is New; otherwise the run stops and asks for a new export. A child of an accepted parent
has an ordinary link, verified against the parent's accepted target ID.

### Target Database Access

Validation and bundle generation use the target database only for read-only provider-row
confirmation and target-row collision checks. They do not write target rows, call `nextval`, or
consume target sequence values. A non-SIMS entity with a missing database-sequence public ID must
be pre-resolved; otherwise, preparation blocks it as unsupported.

Generated deployment SQL inserts SIMS-assigned IDs as literal values and does not touch the sequences
of those tables; tracked SEAD tables have none. The inline-staging strategy still takes IDs for new child
rows from the target sequence. Those statements run only when the downstream operator executes the
emitted artifact.

Optional injected collaborators include:

- `sims_client`: allocates entities, derives bridge rows, and manages Binding Set state
- `collision_checker`: confirms the fixed provider row and checks whether rendered rows would collide with target data

Reconciled rows are allocated only when the authorized project service supplies a committed local-only approval for the row's business key and the effective mode is `reconcile-exact` or `reconcile-fuzzy`. Other missing reconciled IDs are blocked without candidate selection.

When SIMS returns `matched` for a New row, the ingester checks whether the target ID exists in SEAD. If it exists, the ingester references the row without inserting it and lists it in the validation warnings and the returned ingest result's `deploy_artifact.metadata["referenced_existing_rows"]`. If it does not exist, the ingester inserts the row with the matched ID. A `new` outcome whose ID already exists still fails the collision check.

Grouped labels are submitted as follows:

- A child of a New parent is planned as `share_parent_identity`. It is sent in the same SIMS batch as
  its parent with `shares_identity_with`, resolves to the parent's target ID, and is not inserted.
  Only the parent row is inserted, with its curated values.
- The parent follows the insert-or-reference rule above, and its children follow the parent.
- A child of an accepted parent is bound to the parent's target ID with `approved_aggregate_id`.
- A child whose parent is absent or has no New approval blocks the run, and the error names the keys.
- SIMS capabilities must report `shared_identity_requests: true`, and `allocate_new` for the entity
  type, before a child of a New parent is sent.

## Artifact Output

The ingester writes each bundle into an exclusive run folder under `IngesterConfig.output_folder`:

```text
<output_folder>/<YYYYMMDDTHHMMSSZ>_<sha256(run_id)>/.<bundle_name>.<temporary-id>.tmp/  staged bundle
<output_folder>/<YYYYMMDDTHHMMSSZ>_<sha256(run_id)>/<bundle_name>/                    published bundle
```

The run folder combines the UTC start time with the SHA-256 digest of the effective `run_id`, so a raw
caller-supplied run ID never becomes a path component. The folder is reserved exclusively before SIMS
identity or Binding Set calls; a repeated run identity under the same clock fails before any file or SIMS
side effect.

Dispatch writes the complete bundle to a temporary sibling of the final directory, using the canonical
bundle name for all SQL files, sidecar paths, and manifest content. It confirms a proposed Binding Set and
then associates the Change Request name when one is supplied. Only after both succeed does it publish the
bundle by renaming the staging directory to `<bundle_name>`. A pre-existing final directory is rejected
instead of replaced. The bundle directory contains:

- `deploy/<bundle_name>.sql`
- `revert/<bundle_name>.sql`
- `verify/<bundle_name>.sql`
- `manifest.json`
- any strategy-specific bundle files such as `deploy/<bundle_name>/*.gz`

The exact payload shape depends on the selected deploy strategy.

A failure before confirmation removes the run folder the invocation reserved, including any temporary
bundle, and reports a cleanup error instead of ignoring it. A failure after confirmation also removes the
run folder and publishes no final bundle, but leaves the confirmed IDs in SIMS. A later Dispatch for the
same rows gets the same IDs back; if an ID is not yet in SEAD, the row is inserted.

A Dispatch that fails before confirmation can leave allocated ID gaps. If the process stops before the
reject call succeeds, the proposed set remains. A later run for the same rows then stops with the SIMS
`409` conflict, whose message names the leftover Binding Set. Reject that set in SIMS by hand, then run
again with a new `run_id`.

The `metadata` and `metadata_artifact` sections both record the effective `scope_name` and
`run_id` used for the run. The ingest response returns the same two values plus the published bundle
directory in `output_path`, so an operator can match an emitted bundle to the SIMS scope, run, and
on-disk location that produced it.

The client keeps one run ID in its Pinia ingester store for the next action. Validate and Dispatch each
consume that ID when sent, so the next action uses a fresh ID after success, a structured failure, or a
lost response. Changing the normalized submission name, route project, timestamp, datatype, or identifier
also starts a new attempt; a page reload starts a new attempt.
Dry run does not consume the ID because SIMS never sees it. Other API callers may omit `run_id`; the server
then creates the effective ID before SIMS resolution and output reservation.

SIMS stores the data it received for a run ID. It answers `409` when the same ID returns with other
data, for example because the project or its source data changed after validation, and when the
Binding Set of that run was rejected. It also answers `409` when an approved ID cannot be bound. The
validation and ingest responses then have `run_id_conflict: true`. The UI does not retry automatically;
it shows the conflict, including the leftover Binding Set UUID when present. Rows that SIMS already knows
keep their IDs, because it matches them by business key. Other API callers must send a new run ID
themselves.

## Dry Run

A dry run creates a complete Change Request without contacting SIMS. Use it to inspect the Change Request and
the SIMS requests before any identity is created, also when the entity types are not enabled in SIMS yet.
The operator starts it with **Dry run** in the project's Dispatch tab, or with
`POST /api/v1/ingesters/sead_change_request/from-project/dry-run`.

The backend runs this ingester as for Dispatch, with two replaced collaborators from
`backend/app/services/change_request_dry_run.py`:

- **SIMS stand-in.** The real `SimsClient` and SIMS adapter build the requests. An HTTP transport inside the
  process answers and records them instead of sending them. It allows every entity type in the target model,
  accepts the business keys, confirms the Binding Set, and returns an approved existing ID unchanged. It stops
  the run on a request it does not know.
- **SEAD checker wrapper.** A lookup with only real values still goes to SEAD. A lookup that contains a
  placeholder ID is not sent; it counts as "not found" and is reported per table as skipped.

New identities get placeholder IDs that count down from `-1000000001`. An entity with
`public_id_generation: database_sequence` gets its ID from the same counter, so `nextval` is not called.

### Dry Run Files

Files are saved in the project folder, and `INGEST_OUTPUT_DIR` is not used:

```text
<project folder>/output/dry-runs/<YYYYMMDDTHHMMSSZ>/
  sims-requests.json     method, path, body and stand-in answer of every request; no headers
  identities.csv         entity, business key, ID and kind (new, existing or shared) per requested identity
  <run folder>/          the normal Change Request files
```

If the run fails after the first SIMS request, the two request files are kept. If it fails earlier, no
timestamp folder remains.

### Protection Against Deployment

Placeholder IDs must never reach SEAD. `config.extra["dry_run"]` sets `SubmissionContext.dry_run`, and
`sql_builder.py` then raises an error as the first statement after `BEGIN;` in the deploy file. PostgreSQL
rejects the rest of the transaction, so no row or sequence changes. `manifest.json` contains
`"dry_run": true`, and the API response contains no SQL.

### What A Dry Run Does Not Check

A successful dry run does not guarantee a successful Dispatch. It does not check whether SIMS has the entity
types enabled, accepts the business keys or the batch, already knows an identity, or needs the Binding Set to be
confirmed. Every row without an approved ID is shown as new, also when SIMS knows it from an earlier delivery.

## Retired File Input

The public protocol methods keep their signatures so the shared request and response models stay
unchanged, but they no longer accept file input.

- `validate(source)` returns `is_valid=False` with an input-retirement error
- `ingest(source, validate_first)` returns `success=False` with the same error for both values of `validate_first`
- `_resolve_source_bundle()` raises `SourceBundleError` for a `Path` or `str` before it reads `config.extra`, so a path-shaped source cannot select `source_bundle` or `tables`

No preparation, SIMS request, target-database call, or bundle write happens for a rejected file
call. Call `validate_tables()` or `ingest_tables()` with a `Mapping[str, pd.DataFrame]` when
normalized tables must be prepared. The private bundle methods remain for callers that already
hold a `SourceTableBundle`.

## Validation Vs Ingestion

The validation and ingestion paths remain separate.

- `validate_tables()` and `_validate_bundle()` report input-resolution failures, planning issues, blocked identity work, and projection problems as structured validation output
- `ingest_tables()` and `_ingest_bundle()` can optionally validate first, then continue into collision checks, package assembly, artifact rendering, and bundle emission

For project **Validate**, the backend checks live SIMS capabilities but sends scope-contract and
identity-resolution requests to a local stand-in. This prevents Validate from creating identities or
Binding Sets and gives database-sequence rows placeholder IDs without calling `nextval`. The result
states that Validate did not check whether SIMS would reuse an existing identity, accept the
business-key contract or batch, or require Binding Set confirmation. Validate writes no files.

**Dispatch** uses SIMS for identity resolution, then handles Binding Set confirmation and bundle
publication. The stand-in is also used by the separate dry-run endpoint, which saves the simulated
request details for inspection.

The retired public `validate()` and `ingest()` methods do no preparation at all; they return a
structured input failure immediately.

## Testing

The main unit and behavior tests for this package live in `backend/tests/ingesters/`.

Useful commands:

```bash
PYTHONPATH=.:backend pytest backend/tests/ingesters/test_sead_change_request_ingester.py -q
PYTHONPATH=.:backend pytest backend/tests/ingesters/test_sead_change_request_sql_builder.py -q
PYTHONPATH=.:backend pytest backend/tests/ingesters -q
```

## Current Scope

The current implementation prepares and emits change-request artifacts from normalized Shape Shifter output supplied in memory. `validate_tables()` and `ingest_tables()` are the supported entry points; the ingester does not read workbooks. The project-only composition helper and routes in `backend.app` are the operator-facing entry point, and they authorize the saved project with `project:execute`.

It is designed to keep business rules around planning, identity resolution, target projection, and deploy rendering explicit and testable, while leaving downstream execution of the generated artifacts outside this package.