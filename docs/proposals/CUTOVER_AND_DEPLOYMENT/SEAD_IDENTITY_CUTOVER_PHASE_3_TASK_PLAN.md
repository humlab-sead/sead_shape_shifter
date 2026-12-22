# Task Plan: Cutover Phase 3 — Software, Shape Shifter Part

## Phase Summary

**Phase:** Phase 3: Software, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-3-software). The phase plan asks for one task plan per repository. This one covers `sead_shape_shifter`.

**Goal:** Release the Shape Shifter changes that the backfill and the identity lifecycle need, checked on a disposable database.

**Readiness:** Validated. The phase plan marks phase 3 ready, and the decisions used here (`D8` to `D12`) are recorded. Areas 1 to 4 can start now. Only `T5.3` waits for the Authority Service part of the phase; see [Needed from the Authority Service](#needed-from-the-authority-service).

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (`BF`), [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) (`LC`). The guards in Area 3 are also described in [#929](https://github.com/humlab-sead/sead_shape_shifter/issues/929).

**Constraints:**

- SIMS is the only issuer of IDs and UUIDs for tracked rows. Shape Shifter writes the values SIMS returns and generates none.
- A UUID supplied by a project is not adopted (`D9`). The SIMS value replaces it.
- SIMS does not read SEAD. Missing rows are caught in SEAD when a change request is deployed.
- The target model decides entity names.
- Write only to disposable databases on `127.0.0.1`. `sead_staging` on port 9033 may be read with the read-only role, never written.
- Ask the user before creating containers, taking a database dump, merging pull requests, promoting or releasing.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria covered here:**

1. [x] `PH3-AC-3` (from `BF P-AC-7`) An accepted link to a row with ID `0` binds through SIMS and Shape Shifter. *(Shared with the Authority Service.)*
2. [x] `PH3-AC-4` (from `LC P-AC-2`) New tracked rows carry the SIMS `tracked_identity_uuid` in every deploy strategy.
3. [x] `PH3-AC-5` (from `LC P-AC-3`) A generated change request fails to deploy when a row it updates or refers to is missing, in every deploy strategy.
4. [x] `PH3-AC-6` (from `LC P-AC-6`) A generated change request that inserts datasets and submissions deploys on a database built from empty at v1.24.0 or later.
5. [x] `PH3-AC-7` (from `LC P-AC-5`) A second delivery links by approved ID to a row created by the first, with no step in between. *(Shared with the Authority Service.)*
6. [x] `PH3-AC-8` (from `LC P-AC-7`) A deployed generated change request leaves one `tbl_submission_tracked_entities` row for each tracked row it added, with the same UUID, in every deploy strategy.

The Authority Service task plan covers `PH3-AC-1`, `-2`, `-9`, `-10` and `-11`: the backfill, the coverage check and the identity policy check. See the [Authority Service task plan](SEAD_IDENTITY_CUTOVER_PHASE_3_AUTHORITY_SERVICE_TASK_PLAN.md). Gate 3 passes only when both plans are done.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_shape_shifter`: `dd575262` on `dev`, latest release v2.13.1. No uncommitted code changes.
- `sead_authority_service`: `72449a9` on `dev`, v2.1.0. Read only where the two services meet.
- `sead_staging`: read with the read-only role. It has 165 Sqitch changes, including `@2026.12`.

### Target model

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/target_model/models.py::EntitySpec` | It has no `public_uuid`. Unknown keys are refused (`extra="forbid"`). | Add the property (`D10`). Software released before this change refuses a model file that uses it, so deployment order matters. See Risks. |
| `tbl_tracked_entity_types` on `sead_staging`, compared with `resources/target_models/` | 71 rows. Entity and table names match the standard model. Every UUID column is the entity's `public_id` with `_id` replaced by `_uuid`, with no exceptions. | `T1.3` can fill in all 71 values by rule. `abundance_element_group` is tracked but has no table, so it gets none. |
| `docs/sead/columns.csv` | It predates v1.26.0: 17 of the 71 tables have a UUID column there, two under their old names. | Refresh it first (`T1.1`). |
| `sead_standard_model.yml`, `sead_taxa_tree_model.yml` | Five tracked entities declare their UUID under `columns`: `data_provider`, `submission`, `rdb_system`, `ecocode_system` and `taxonomic_order_system`. The last three also use it as a unique set. `rdb_system_uuid` is `required`. | A required UUID column stops a run before SIMS is called, because the value does not exist yet. Treat the UUID column like `public_id`: not listed under `columns`. |
| `docs/sead/columns.csv`, the six columns in #929 | Still no foreign key on any of them. On `sead_staging`, no row in any of the six refers to a missing row. Only `chronology.relative_age_type_id` is also a foreign key in the target model. | The guard needs to know what the other five refer to. Declare it in the model (`T1.2`). |

### Generated change requests

| Evidence | Finding | Planning implication |
|---|---|---|
| `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch` | Already returns `tracked_identity_uuid` for each outcome. In the Authority Service, `IdentityService.bind` sets it for new identities too. | No change in the adapter. |
| `orchestration.py::orchestrate_identity_assignments`, `contracts.py::IdentityAssignment`, `ResolvedIdentityTable` | The UUID is dropped here. Only `target_id` is kept. | Carry it through to the package (`T2.1`, `T2.2`). |
| `submission_tables.py::build_submission_source_bundle` | Generates `submission_uuid` with `uuid4()`. | Remove it (`T2.3`). |
| `sql_builder.py::_render_update_statement` | A bare `UPDATE … WHERE`. `inline_insert` and `copy_csv` both use it. | Add a guard (`T3.1`). |
| `planning.py::staging_scope_errors` | `inline_staging` refuses existing-row updates during planning. | No update guard is needed there. Keep the refusal. |
| `direct_fk_validation.py::validate_direct_foreign_keys` | Checks declared target IDs when the change request is generated, not when it is deployed. | Keep it. The new guards run at deployment. |
| `package_builder.py`, `result_builders.py`, `binding_set_rejection.py` | `direct_fk_diagnostics` shows how a fault found after SIMS is reported, and how it causes a proposed Binding Set to be rejected. | Follow the same pattern for tracked rows (`T2.2`). |
| `tbl_submission_tracked_entities` on `sead_staging` | `submission_id` and `tracked_entity_type_id` are `NOT NULL` with foreign keys. `entity_uuid` is unique. The primary key has a sequence. | Every recorded row needs a submission. |
| `sead_taxa_tree_model.yml`, used by the deployed `arbodat-taxa` | It has no `submission` entity. | Its tracked rows cannot be recorded. `T2.2` stops such a run before SIMS is called. See Risks. |

### ID `0`

Five tables on `sead_staging` have a row with ID `0`: `tbl_projects`, `tbl_project_stages`, `tbl_project_types`, `tbl_record_types` and `tbl_value_types`.

The proposals name only the SIMS client model. The code refuses `0` along the whole path from a reviewer's choice to SIMS, so changing the client model alone would not meet `PH3-AC-3`: no accepted link to ID `0` could ever reach it. `T4.1` and `T4.2` list every place.

### Tests

| Evidence | Finding | Planning implication |
|---|---|---|
| `backend/tests/ingesters/test_sead_change_request_submission_sims_integration.py` | One of the two disposable-database tests that had not been run (`980cb8d8`). Read, not run. It cannot pass as written: its SIMS double has no `resolve_batch`, it gives no trusted project context, and it expects provider row 1 to be absent, which is now `bugscep`. | Rewrite it (`T5.1`). |
| `test_sead_change_request_inline_staging.py::test_sims_assigned_id_is_inserted_into_table_without_sequence` | The other one. It creates its own small schema. | Update the schema and run it (`T3.4`, `V-6`). |
| `backend/tests/ingesters/` | Many tests insert tracked rows with a small target model that has no `public_uuid` and no `submission`, and with SIMS doubles that return no UUID. | Update the tests through one shared helper (`T2.4`). Do not relax the rules to keep old tests passing. |
| `scripts/verify_sims_identity_candidates.sh` in `sead_authority_service` | Dumps a SEAD database, restores it in a disposable container and installs the identity schema. The container name, port and dump file can be set. The read-only role can read every table and sequence on `sead_staging`. | Reuse it for `V-7` and `V-8`. |

### Change requests that rely on defaults

The phase focus includes changing any change request that relies on ID or UUID defaults. In `sead_change_control`, on branch `fix/deploy-staging-dump-route`, no Sqitch plan has an active change after `@2026.12`. Earlier changes run before S drops the defaults. Nothing needs changing today; a change request added before phase 5 must be checked.

### Needed from the Authority Service

| Change | Where it is today | Needed for |
|---|---|---|
| Accept `approved_aggregate_id = 0` | `src/identity/models.py::ResolutionRequest` (`gt=0`) | `V-8`, `PH3-AC-3` |
| Accept ID `0` in record URIs, candidate verification, record lists and record details | `src/record_identifiers.py::parse_record_uri`, `src/api/model.py::CandidateVerificationResult` and `RecordItem`, the `target_id` check in `src/api/router.py` | `V-8`, `PH3-AC-3`. Not named in the phase plan; add it to the Authority Service plan. |
| Bind an approved ID whose identity is not `invalidated` | `src/identity/service.py::_lock_materialized_approved_identity`; [#110](https://github.com/humlab-sead/sead_authority_service/issues/110) | `V-8`, `PH3-AC-7` |
| Backfill procedure | Does not exist | `V-8`, to register existing rows and set up allocators |

In the other direction, the Authority Service generates its entity set from the target model, so it needs `public_uuid` from `T1.3`. Merge Area 1 first.

## Scope

**In scope:**

- `public_uuid` and `reference_entity` in the target model, and a refreshed schema reference
- SIMS UUIDs in new tracked rows
- deployment guards, and the record of which submission added each tracked row
- ID `0` from a reviewer's choice to the SIMS request
- tests on disposable databases, documentation and the release

**Out of scope:**

- the backfill, coverage check, identity policy and policy check, which belong to the Authority Service plan
- dropping UUID defaults, which is phase 5
- adopting UUIDs from a source (`D9`) and tools for manual allocation (`D8`)
- project changes: entity names, the taxa changes ([#977](https://github.com/humlab-sead/sead_shape_shifter/issues/977)) and the provider row conflict ([#830](https://github.com/humlab-sead/sead_shape_shifter/issues/830)), which are phase 8
- adding foreign keys to SEAD, or new foreign keys to the target model
- updating the running service and its copy of the target model files, which phase 7 depends on

**Affected:** `src/target_model/`, `src/reconciliation/`, `ingesters/sead_change_request/`, the SIMS, reconciliation and mapping models and services in `backend/app/`, the reconciliation views in `frontend/`, both target model files and their generated references.

**Must keep working:** rows matched to existing SEAD rows are referenced and not inserted; grouped rows share their parent's identity; child rows get their IDs from SEAD sequences; generated SQL does not touch sequences of tracked tables; negative IDs are refused; the provider row ID must be positive.

## Work Breakdown

### Area 1: Declare UUID columns and unchecked references in the target model

**Objective:** The target model names the UUID column of every tracked table and what each unconstrained column refers to, and both are checked against the SEAD schema.

**Affected code:** `docs/sead/columns.csv`, `docs/sead/SCHEMA.md`, `src/target_model/models.py`, `src/target_model/spec_validator.py`, `resources/target_models/*.yml`, `docs/TARGET_MODEL_GUIDE.md`, generated files, `tests/target_model/`.

**Dependencies:** none.

**Tasks:**

* [x] `T1.1` **Change:** Refresh the SEAD schema reference.
  * **Target:** `docs/sead/columns.csv`, `docs/sead/SCHEMA.md`.
  * **Current → required:** before v1.26.0 → v1.26.0, with the new UUID columns and the two new tables.
  * **Implementation:** Run `SEAD_HOST=127.0.0.1 SEAD_PORT=9033 SEAD_USER=sead_ro SEAD_DBNAME=sead_staging make sead-schema`.
  * **Constraints:** Review the diff. It should show UUID columns, the two renames (`property_type_uuid`, `qualifier_symbol_uuid`), `tbl_submission_tracked_entities` and `tbl_tracked_entity_types`. Stop and report any other change that affects a modelled table.
  * **Validation:** `V-5`.
* [x] `T1.2` **Change:** Add two properties to the target model format.
  * **Target:** `src/target_model/models.py::EntitySpec` and `ColumnSpec`; `src/target_model/spec_validator.py::TargetModelSpecValidator`.
  * **Implementation:**
    1. `EntitySpec.public_uuid: str | None`. The target column that holds the SIMS UUID.
    2. `ColumnSpec.reference_entity: str | None`. The entity whose target ID the column holds, for a column without a foreign key in SEAD.
    3. Validator errors:
       * `INVALID_PUBLIC_UUID_SUFFIX`: the name does not end with `_uuid`.
       * `PUBLIC_UUID_ON_UNTRACKED_ENTITY`: the effective identity is neither `tracked` nor `reconciled`.
       * `PUBLIC_UUID_DECLARED_AS_COLUMN`: the name is also listed under `columns`.
       * `UNKNOWN_REFERENCE_ENTITY`: the entity does not exist, or has no `target_table` or `public_id`.
    4. Run `make generate-schemas` and `make generate-target-model-schema-reference`. Describe both properties in `docs/TARGET_MODEL_GUIDE.md`.
  * **Constraints:** Both are optional, so other target models stay valid. Do not report a missing `public_uuid` here; `T2.2` does that when a run needs it.
  * **Validation:** `V-1`, `V-5`. Cases in `tests/target_model/test_models.py` and `test_spec_validator.py`: both properties parse and round-trip, and each error code has one failing and one passing case.
* [x] `T1.3` **Change:** Fill in both target models.
  * **Target:** `resources/target_models/sead_standard_model.yml`, `resources/target_models/sead_taxa_tree_model.yml`.
  * **Implementation:**
    1. Add `public_uuid` below `public_id` on all 71 tracked entities with a table in the standard model, and on the 8 in the taxa model. The value is `public_id` with `_id` replaced by `_uuid`.
    2. Remove the five UUID columns listed in Repository Findings from `columns`, and the three unique sets that use them. Do the same for `taxonomic_order_system` in the taxa model. Leave the UUID columns of child entities, such as `synonym_uuid`.
    3. Add `reference_entity`:

       | Entity and column | `reference_entity` |
       |---|---|
       | `chronology.relative_age_type_id` | `relative_age_type` |
       | `contact.location_id` | `location` |
       | `dating_lab.country_id` | `location` |
       | `dendro_date.season_id` | `season` |
       | `site_preservation_status.assessment_author_contact_id` | `contact` |
       | `species_association.associated_taxon_id` (both models) | `taxa` |

    4. Raise the model versions from 2.11.5 to 2.12.0 and from 1.0.0 to 1.1.0.
  * **Constraints:** Do not change entity names, foreign keys or identity settings.
  * **Validation:** `V-1`.
* [x] `T1.4` **Change:** Check the models against the schema reference.
  * **Target:** `tests/target_model/test_sead_model_schema_reference.py` `NEW`.
  * **Implementation:** Read both model files and `docs/sead/columns.csv`. Assert that:
    1. every tracked or reconciled entity with a table has a `public_uuid` that exists in that table as a `uuid`, `NOT NULL` column
    2. every `reference_entity` column exists and has no foreign key in SEAD
    3. every foreign key in the model whose column exists in SEAD without a foreign key has a `reference_entity`, except `value_class` and `dataset`, whose foreign keys point to themselves
  * **Validation:** `V-1`. Assertion 1 must fail against the old `columns.csv`.

**Completion evidence:** `V-1` and `V-5` pass.

**Results, 2026-12-19,** on `76dde9f8` with the Area 1 changes, merged into `dev` in [#995](https://github.com/humlab-sead/sead_shape_shifter/pull/995), not released:

| Check | Result |
|---|---|
| `V-1` | Pass: 636 passed, 25 of them new |
| `V-5` | Pass |
| `make test` | 6520 passed, 42 skipped. The frontend test that uses `targetModelSchema.json` passed. |
| Lint, changed Python files | Black, isort, Ruff and pylint pass |
| `T1.4` against the old `columns.csv` | Assertion 1 fails for both models, as required |
| `public_uuid` against `sead_staging` | The 71 entity, table and column names in the standard model equal `tbl_tracked_entity_types` |

Deviation in `T1.1`: the refreshed reference has one change that the task does not list. `tbl_datasets.submission_id` is now `NOT NULL`, from [sead_change_control#503](https://github.com/humlab-sead/sead_change_control/pull/503), released in v1.25.0. The standard model already declares `dataset.submission_id` as required and not nullable, so nothing in this area changed because of it.

### Area 2: Write SIMS UUIDs into new tracked rows

**Objective:** Every new tracked row in a package has the UUID that SIMS issued. A run that cannot provide one fails with a clear message.

**Affected code:** in `ingesters/sead_change_request/`: `contracts.py`, `orchestration.py`, `identity_resolution.py`, `input_resolution.py`, `package_builder.py`, `submission_tables.py`, `preparation.py`, `result_builders.py`, `binding_set_rejection.py`, and `tracked_rows.py` `NEW`.

**Dependencies:** `T1.2`.

**Tasks:**

* [x] `T2.1` **Change:** Keep the UUID from the SIMS answer.
  * **Target:** `contracts.py::IdentityAssignment` and `ResolvedIdentityTable`; `orchestration.py::orchestrate_identity_assignments`; `identity_resolution.py::_resolve_table`; `input_resolution.py::_resolve_identity_assignment`.
  * **Implementation:**
    1. Add `tracked_identity_uuid: str | None` to `IdentityAssignment`. Set it from the outcome wherever the state becomes `NEWLY_ALLOCATED_ENTITY` through SIMS, including a `matched` outcome whose row is not yet in SEAD.
    2. If such an outcome has a target ID but no UUID, block the row with a note that names the entity and the target ID.
    3. Add a `tracked_identity_uuids` series to `ResolvedIdentityTable`, filled like `resolved_target_ids`.
    4. Accept an optional `tracked_identity_uuid` in the `identity_assignments` input. Refuse a value that is not a UUID.
  * **Validation:** `V-2`. Cases in `test_sead_change_request_orchestration.py`, `test_sead_change_request_identity_resolution.py` and `test_sead_change_request_input_resolution.py`: new outcome, matched but absent row, missing UUID, invalid input.
* [x] `T2.2` **Change:** Put the UUID in the package, and report rows that cannot be written correctly.
  * **Target:** `package_builder.py::build_change_request_package` and `build_staging_package`; `contracts.py::ChangeRequestPackage`; `tracked_rows.py` `NEW`; `preparation.py::prepare_change_request`; `result_builders.py`; `binding_set_rejection.py::confirming_cannot_fix`.
  * **Implementation:**
    1. A *tracked insert* is a packaged row in state `NEWLY_ALLOCATED_ENTITY` whose entity has effective identity `tracked` or `reconciled` and a `target_table`. Define this once, in `tracked_rows.py`.
    2. In both builders, write the SIMS UUID to the `public_uuid` column of each tracked insert, after curated values are applied. Add the column to that row's `row_column_presence` when it is used. An UPDATE never writes the column; exclude it in `sql_builder.py::update_assignment_columns` or its callers.
    3. Add `submission_id: int | None` to `ChangeRequestPackage`. Take it from the resolved target ID of the `submission` table. It is also set when the submission already exists in SEAD and is only referenced.
    4. Before SIMS is called, next to `known_required_value_diagnostics`, report each entity with rows planned `ALLOCATE` that has no `public_uuid`, and report a target model without a `submission` entity. The run then stops through `_stopped_before_sims_result`, and no IDs are used.
    5. After the package is built, report tracked inserts without a UUID, or without a submission ID in the package. Store the messages in a new `PreparationResult.tracked_row_diagnostics`. Handle it like `direct_fk_diagnostics` in validation, in `check_ingestion_preconditions` and in the decision to reject a Binding Set.
  * **Constraints:** Rows that only wait for a Binding Set to be confirmed are not in the package, so they must not produce these messages. Existing and child rows need no UUID.
  * **Validation:** `V-2`. Cases in `test_sead_change_request_package_builder.py` and `test_sead_change_request_ingester.py`: UUID written for both builders; a project-supplied UUID replaced; an update leaves the UUID out; no `public_uuid`, or no `submission` entity, stops before SIMS with no call made; an unconfirmed Binding Set gives only the pending confirmation report; an entity with a UUID still gets its curated values.
* [x] `T2.3` **Change:** Stop generating `submission_uuid`.
  * **Target:** `submission_tables.py::build_submission_source_bundle`.
  * **Current → required:** `str(uuid4())` → the column is left out, and `T2.2` adds the SIMS value.
  * **Validation:** `V-2`. Change the UUID assertion in `test_sead_change_request_submission_tables.py`, and assert the SIMS value in an ingester test.
* [x] `T2.4` **Change:** Update the existing tests.
  * **Target:** `backend/tests/ingesters/tracked_model_helpers.py` `NEW`, and the tests in `backend/tests/ingesters/` that insert tracked rows.
  * **Implementation:** The helper adds `public_uuid` and the submission entities to a small target model and gives fixed UUIDs to the SIMS doubles. Use it in the failing tests.
  * **Constraints:** Change the test data only. If a test fails for another reason, stop and find out why.
  * **Validation:** `V-2`.

**Completion evidence:** `V-2` passes, and `uuid4` is no longer used in `submission_tables.py`. The uses in `ingester.py` and `input_resolution.py` create run IDs and stay.

**Results, 2026-12-20,** on `7b009aff` with the Area 2 changes:

| Check | Result |
|---|---|
| `V-2` | Pass: 575 passed, 23 skipped (17 new tests) |
| `make test` | 6537 passed, 42 skipped |
| `make check-layer-imports` | Pass |
| Lint, changed Python files | Black, isort, Ruff and pylint pass |

Deviations:

- `T2.2`: the check before SIMS reports a missing `submission` entity only when tracked rows are planned for allocation, so a run that only updates or refers to rows still works with `sead_taxa_tree_model.yml`.
- `T2.4`: a model with a `submission` entity also makes the ingester require a trusted project context and a confirmed provider row, so the helper supplies both. It states that the submission already exists, so the tests that are not about the submission get no extra rows.
- `T2.4`: three tests in `backend/tests/services/test_project_ingester_service.py` also add tracked rows. `V-2` does not run them; `make test` found them. They use the same helper.
- `T2.4`: besides test data, some expectations changed. Expected SQL and payloads now include the UUID. The direct foreign key test without a lookup now expects "cannot verify", because a run that adds tracked rows always has a target connection. One test picks the `site` table by name instead of by position. One SIMS double now lists `submission` in its capabilities.

### Area 3: Guard deployments and record the added rows

**Objective:** A generated change request fails when a row it updates or refers to is missing, and records every tracked row it adds.

**Affected code:** `ingesters/sead_change_request/deploy_guards.py` `NEW`, `sql_builder.py`, `inline_staging_sql.py`, `README.md` and `DIAGRAMS.md` in the same folder.

**Dependencies:** `T1.2`, `T2.2`.

All three tasks add `DO` blocks. Put the SQL rendering in `deploy_guards.py` with one helper that picks a dollar-quote tag that does not occur in the block, because values from projects are part of the text.

**Tasks:**

* [x] `T3.1` **Change:** Fail when an update matches no row.
  * **Target:** `sql_builder.py::_render_update_statement`, used by `inline_insert` and `copy_csv`.
  * **Implementation:** Wrap the existing `UPDATE` in a block that runs it and raises an exception when `NOT FOUND`. The message names the table, the ID column and the ID.
  * **Constraints:** Keep the `UPDATE` text itself unchanged. `inline_staging` keeps refusing updates.
  * **Validation:** `V-2`, `V-6`. Update the exact-text assertions in `test_sead_change_request_sql_builder.py`. Add a value that contains `$$`.
* [x] `T3.2` **Change:** Fail when an unconstrained reference points to a missing row.
  * **Target:** all three strategies in `sql_builder.py`; `inline_staging_sql.py::render_inline_staging_deploy`.
  * **Implementation:**
    1. For each packaged entity and each column with `reference_entity`, emit one block after all inserts and updates and before `COMMIT`. It raises an exception that names the source table, the column and the first missing ID.
    2. `inline_insert` and `copy_csv`: check the distinct non-null values that the package writes. For an updated row, only columns that the update sets count.
    3. `inline_staging`: check the column in the entity's staging table, because its values may be resolved during deployment. Use the target schema for the referenced table.
  * **Constraints:** The check runs last, so a row may refer to a parent inserted by the same change request. Null references are allowed.
  * **Validation:** `V-2`, `V-6`.
* [x] `T3.3` **Change:** Record each tracked insert in `tbl_submission_tracked_entities`.
  * **Target:** the same three strategies, after `T3.2`'s blocks.
  * **Implementation:**
    1. Emit one block per entity with tracked inserts. Insert `submission_id`, `tracked_entity_type_id` and `entity_uuid`, looking up the type in `tbl_tracked_entity_types` by entity name.
    2. Compare the number of rows inserted with the number expected, and raise an exception that names the entity when they differ. This catches an entity type that the target database does not have.
    3. Leave out the primary key, so SEAD assigns it. `inline_staging` uses the target schema.
  * **Constraints:** Include the new submission row itself. Leave out existing rows, updates, grouped child labels, and rows of `child` and `derived` entities.
  * **Validation:** `V-2`, `V-6`, `V-7`.
* [x] `T3.4` **Change:** Test the SQL on a small disposable schema, and document it.
  * **Target:** `backend/tests/ingesters/test_sead_change_request_deploy_guards_postgres.py` `NEW`; the schema in `test_sead_change_request_inline_staging.py`; the model and schema in `test_sead_change_request_direct_fk_postgres.py`; `README.md`; `DIAGRAMS.md`.
  * **Implementation:** Create a schema with the two record tables, one tracked parent, one tracked table with an unconstrained reference, and one child table with a sequence. Run each case for every strategy that supports it; `copy_csv` needs `psql`. After a failure, assert that no table has a new row. Cases:
    1. An update of a missing row fails; an update of an existing row succeeds (`inline_insert`, `copy_csv`).
    2. A reference to a missing row fails.
    3. A reference to an existing row, to a row added by the same change request, and a null reference succeed.
    4. Each tracked insert has exactly one record with the same UUID. Child rows have none.
    5. An entity type missing from `tbl_tracked_entity_types` fails.
  * **Validation:** `V-6`. Cases 1 and 2 must fail on the code before `T3.1` and `T3.2`.

**Completion evidence:** `V-6` passes with no skipped tests.

**Results, 2026-12-20,** on `39a4d7eb` with the Area 3 changes:

| Check | Result |
|---|---|
| `V-6` | Pass: 31 passed, none skipped. The temporary container was removed afterwards. |
| `V-6` cases 1 and 2 on the code before this area | Fail, as required: all 5 tests of the two cases |
| `V-2` | Pass: 590 passed, 39 skipped (15 new tests and 16 more disposable-database tests) |
| `make test` | 6552 passed, 58 skipped |
| `make check-layer-imports` | Pass |
| Lint, changed Python files | Black, isort, Ruff and pylint pass |

Deviations:

- `T3.3`: tracked-row records are written only for entities that declare `public_uuid`. A run that adds tracked rows of an entity without one fails in preparation, so only the SQL builder's own tests reach that case. Rendering fails if a covered row has no UUID or the package has no submission ID.
- `T3.4`: child rows are added only in the `inline_staging` case, because the other strategies do not add rows that get their ID from a sequence.
- `T3.4`: the inline staging test tables also needed `tbl_datasets.submission_id`, which the ingester fills once the model has a `submission` entity. The direct foreign key test states that the provider row exists instead of reading it from the database.

### Area 4: Accept ID `0`

**Objective:** A reviewer can accept a row with ID `0`, and the link reaches SIMS.

**Affected code:** listed below.

**Dependencies:** none. Independent of Areas 1 to 3.

**Tasks:**

* [x] `T4.1` **Change:** Accept `0` in Core, the backend and the ingester.
  * **Target and change:** `gt=0` becomes `ge=0`, and `> 0` or `<= 0` becomes the matching test for a non-negative ID:

    | File | Place |
    |---|---|
    | `backend/app/models/sims.py` | `ResolutionRequest.approved_aggregate_id` |
    | `backend/app/models/reconciliation.py` | `CandidateVerificationResult.aggregate_id`, `ReconciliationRecord.target_id`, `ReconciliationRecordDetails.target_id` |
    | `backend/app/models/mapping.py` | `MappingLinkUpsertRequest.target_id` |
    | `backend/app/api/v1/endpoints/reconciliation.py` | `get_selection_record`, the `target_id` path parameter |
    | `backend/app/services/reconciliation/reference_validation.py` | `parse_record_uri` and its message |
    | `backend/app/services/reconciliation/service.py` | `_exact_identifier` and its messages |
    | `backend/app/services/project_ingester_service.py` | the `eligible_links` filter |
    | `src/reconciliation/mapping_model.py` | `Link.target_id` |
    | `ingesters/sead_change_request/input_resolution.py` | `_resolve_verified_reconciliation_links` and its message |

  * **Constraints:** Negative IDs, fractions and booleans stay refused. Do not change the provider row checks (`_positive_int_or_none` and `data_provider_id`) or the `system_id` checks. In `models/sims.py`, also change the example `taxa_tree_master` to `taxa`.
  * **Validation:** `V-2`, `V-3`. These tests now assert that `0` is refused; change them to accept `0` and refuse `-1`: `test_reconciliation_service.py` (`parse_record_uri`), `test_reconciliation_selection.py` (`id: 0`), `test_reconciliation_decisions_batch.py`, `test_reconciliation_export.py` and `test_mapping.py`. Add a run in `test_sead_change_request_ingester.py` where a verified link to ID `0` is sent to SIMS and a child row gets `0` as its foreign key.
* [x] `T4.2` **Change:** Accept `0` in the frontend.
  * **Target:** `frontend/src/utils/reconciliationReview.ts::targetIdFromCandidateId`; `frontend/src/components/reconciliation/ReconciliationDecisionPane.vue::isTargetId`; `frontend/src/stores/reconciliation.ts::isStagedDecision`; the manual link check and its message in `ReconciliationView.vue`; the two label expressions in `GroupUnderDialog.vue` that hide a target ID of `0`.
  * **Constraints:** An empty field is still an error, not `0`.
  * **Validation:** `V-4`. Add a case with `0` and one with a negative value to the tests for each changed file. The draft test in `stores/__tests__/reconciliation.test.ts` uses `target_id: 0` as an invalid value; use a negative one.

**Completion evidence:** `V-3` and `V-4` pass, and no check in the listed places refuses `0`.

**Results, 2026-12-20,** on `ffc11dfc` with the Area 4 changes:

| Check | Result |
|---|---|
| `V-1` | Pass: 636 passed |
| `V-2` | Pass: 591 passed, 39 skipped |
| `V-3` | Pass: 356 passed |
| `V-4` | Pass: 563 passed |
| `V-5` | Pass: all in sync |
| All frontend tests | 1511 passed |
| `make test` | 6554 passed, 58 skipped |
| Lint | Black, isort and Ruff pass. `eslint` passes. Pylint reports one older message in `tests/reconciliation/test_mapping_sidecar.py` |

Deviations:

- `T4.1`: `tests/reconciliation/test_mapping_sidecar.py` also asserted that `0` is refused, so it changed with the listed tests. Messages, docstrings and field descriptions that said "positive target ID" now say what is accepted.
- `T4.2`: the dialog that removes a saved entry in `ReconciliationView.vue` also hid target ID `0`, and now shows it.
- `T4.2`: `stores/__tests__/reconciliation.test.ts` had no draft test with `target_id: 0` as an invalid value. A new test covers a stored decision with `0` and with `-1`.

### Area 5: Check on a SEAD build, then release

**Objective:** Generated change requests deploy on a real SEAD build in every strategy, a second delivery links to the first, and the result is released.

**Affected code:** `backend/tests/ingesters/test_sead_change_request_submission_sims_integration.py`, `backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py` `NEW`, this plan and the cutover documents.

**Dependencies:** Areas 1 to 4. `T5.3` also needs the [Authority Service changes](#needed-from-the-authority-service), released or on a branch.

**Tasks:**

* [x] `T5.1` **Change:** Rewrite the submission deployment test for the current workflow.
  * **Target:** `test_sead_change_request_submission_sims_integration.py`.
  * **Implementation:**
    1. Load `resources/target_models/sead_standard_model.yml` instead of the small inline model.
    2. Give the SIMS double a `resolve_batch` that returns IDs above the highest existing ones, with UUIDs and a confirmed Binding Set. Supply a `TrustedProjectContext` with an existing provider row.
    3. Deliver one new sample, dataset and submission that refer to existing rows, selected by query instead of fixed IDs. For `inline_staging`, add one `analysis_entity`.
    4. Run `inline_insert`, `copy_csv` and `inline_staging`, each in a transaction that is rolled back. Assert the rows, their SIMS UUIDs, the records in `tbl_submission_tracked_entities`, and that the sequences of tracked tables are unchanged.
  * **Constraints:** Keep the check that the host is a loopback address, and skip when the variables are not set.
  * **Validation:** `V-7`.
* [x] `T5.2` **Change:** Prepare the disposable SEAD database and run `V-7`, with the user's approval.
  * **Target:** container `sead-cutover-phase3` on `127.0.0.1:55451`.
  * **Implementation:** Run from the `sead_authority_service` root. `sead_staging` was built from empty at v1.26.0, so a copy of it meets `PH3-AC-6`.

    ```bash
    export SIMS_VERIFY_CONTAINER=sead-cutover-phase3 SIMS_VERIFY_PORT=55451
    export SIMS_VERIFY_BACKUP="$HOME/.cache/sead-authority-service/sead_staging_cutover_phase3.dump"
    export SIMS_VERIFY_SOURCE_HOST=127.0.0.1 SIMS_VERIFY_SOURCE_PORT=9033
    export SIMS_VERIFY_SOURCE_DATABASE=sead_staging SIMS_VERIFY_SOURCE_USER=sead_ro
    scripts/verify_sims_identity_candidates.sh dump --yes
    scripts/verify_sims_identity_candidates.sh setup
    scripts/verify_sims_identity_candidates.sh credentials
    ```

  * **Constraints:** The separate dump file keeps the older `sead_staging.dump`, which other tests use. Choose another port if 55451 is taken. The dump may contain sensitive data; keep it outside the repositories.
  * **Validation:** `V-7`.
* [x] `T5.3` **Change:** Test two deliveries and a link to ID `0` against a local Authority Service.
  * **Target:** `test_sead_change_request_two_deliveries_sims_integration.py` `NEW`. Follow the setup and the guards against shared services in `test_sead_change_request_group_sims_integration.py`.
  * **Implementation:**
    1. On the `T5.2` database, run the Authority Service backfill, then start the service locally with both connections pointing at this database. Use a scratch policy file that allows `allocate_new` and `bind_existing` with `auto_confirm` for the types used.
    2. First delivery: add an approved new `site` and a submission, and deploy it.
    3. Second delivery, with no step in between: link to that site by approved ID and add a `sample_group` in it. Deploy it, and assert that the new row refers to the site from step 2.
    4. Accept the `record_type` row with ID `0` through a verified link, and assert that SIMS binds it and returns `0`.
    5. Invalidate an identity in the disposable database, link to it, and assert that SIMS refuses it.
  * **Constraints:** The test uses up IDs and leaves rows behind, so it must refuse any host that is not a loopback address. If the backfill is not ready, leave this task open; do not replace it with a test double.
  * **Validation:** `V-8`.
* [x] `T5.4` **Change:** Release, and record the result.
  * **Target:** a Shape Shifter release; the Baseline column in this plan; Current Position in the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md); Current Behavior in the lifecycle and backfill proposals where this phase changes it; [#929](https://github.com/humlab-sead/sead_shape_shifter/issues/929).
  * **Implementation:**
    1. Run `V-9`. Merge through pull requests into `dev`, with `Closes #929` in the commit that finishes Area 3. Promote to `staging` and `main` when the user asks.
    2. State in the pull request that deployment needs `sead_change_control` v1.26.0 in the target database, and that the new software must be running before the new target model files are copied to the server.
    3. Record the date, commit and result of each check. Do not mark gate 3 as passed in the cutover proposal until the Authority Service part has passed too.
    4. After the user agrees that nothing more is needed, remove the container with `scripts/verify_sims_identity_candidates.sh destroy --yes`, using the same environment variables, and delete the dump file from `T5.2`.
  * **Validation:** `V-9`, `V-10`.

**Completion evidence:** `V-7` and `V-8` pass with no skipped tests, and the release exists.

**Results, 2026-12-20,** on `279df090` with the Area 5 changes, and `sead_authority_service` at `cb47224`:

| Check | Result |
|---|---|
| `V-7` | Pass: 3 passed, none skipped, on the v1.26.0 build, with the unchanged standard model |
| `V-8` | Pass: 2 passed, none skipped. The service ran locally on a backfilled copy (269,524 identities, no findings). |
| `V-6` | Pass: 31 passed, none skipped. The temporary container was removed afterwards. |
| `V-2`, `V-3` | Pass: 598 passed, 43 skipped; 359 passed |
| `make test`, `check-layer-imports` | Pass: 6565 passed, 62 skipped |
| `V-9`, run at `299bd449` | `make test`: 6565 passed, 62 skipped. `make frontend-test`: 1511 passed. `make frontend-lint`: exit 0. `make lint`: **exit 2**, only for five pylint `C1803` messages in two test files that this phase did not change; its other checks pass. |
| [#1010](https://github.com/humlab-sead/sead_shape_shifter/pull/1010), after `V-9` | It fixes a fault that `V-7` did not catch: a NumPy number was written as `np.float64(2.0)` in the generated SQL. `make test`: 6572 passed, 63 skipped. The inline staging and deploy guard tests on a disposable database: 30 passed. `V-7` and `V-8` were not rerun. |
| `V-9`, rerun on 2026-12-21 | `make lint`: pass (Pylint 10/10 and all checks passed). `make test`: 6739 passed, 69 skipped, 2 warnings. `make frontend-lint`: exit 0. `make frontend-test`: 1559 passed across 100 files. |
| `V-10` | Pass: the release contains Areas 1 to 4, #929 is closed, and the documents in `T5.4` are updated to say that the release exists. |

**Release, 2026-12-20:** [v2.14.0](https://github.com/humlab-sead/sead_shape_shifter/releases/tag/v2.14.0), from the `staging` to `main` promotion [#1012](https://github.com/humlab-sead/sead_shape_shifter/pull/1012) (merge `fc8439f5`, release commit `153c2036`). The release workflow passed. The upgrade notes on #1012 state that deployment needs `sead_change_control` v1.26.0 and that the new software must run before the new target model files are copied. The user deployed it later that day: `shape-shifter.sead.se` reports 2.14.0, and its two shared target models are the released 2.12.0 and 1.1.0 (checked 2026-12-20).

The `sead-cutover-phase3` container, its data volume and `sead_staging_cutover_phase3.dump` were removed on 2026-12-20, as the user asked. This completes `T5.4`.

Deviations:

* `T5.2`: the existing `sead-cutover-phase3` database was used without a new dump. It has since been put in state S and backfilled for `V-8`, so `V-7` ran on that database.
* The first `V-7` run failed in all three strategies, before SIMS. Three faults that the plan did not cover stopped every saved project with the standard model. The user approved fixing them:
  1. The `data_provider` table that the ingester builds has no `data_provider_name`, which the model requires. Required columns are no longer checked for the `data_provider` and `submission_state` tables that the ingester builds, because no row is written for them. Present in v2.13.1.
  2. `dataset` and `value_class` have a foreign key to their own table, and the ingester read the row's own ID as that reference. The ingester now ignores such a foreign key. A link to another dataset needs a column of its own, which the model does not give it. Present in v2.13.1.
  3. A saved project could not give SIMS a business key for `submission`, and its required `data_provider` table was refused as a reserved name. The backend now uses `submission_name` as the key, and the ingester replaces a provider table that holds exactly the trusted provider row. A project that declares `submission` or `submission_state` entities is still refused.

## Validation And Testing

Baselines were run on 2026-12-19 at `dd575262`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Target model and Core tests | `uv run pytest tests/target_model tests/reconciliation tests/excel_bootstrap -q` | `PH3-AC-4`, `PH3-AC-5` | Pass | Pass: 611 passed |
| `V-2` | Ingester tests | `uv run pytest backend/tests/ingesters backend/tests/test_sims_client.py -q` | `PH3-AC-3`, `-4`, `-5`, `-8` | Pass; only disposable-database tests skipped | Pass: 558 passed, 23 skipped |
| `V-3` | Reconciliation and mapping tests | `uv run pytest backend/tests/services/test_reconciliation_service.py backend/tests/services/test_project_ingester_service.py backend/tests/api/v1/test_reconciliation_selection.py backend/tests/api/v1/test_reconciliation_decisions_batch.py backend/tests/api/v1/test_reconciliation_export.py backend/tests/api/v1/test_mapping.py -q` | `PH3-AC-3` | Pass | Pass: 355 passed |
| `V-4` | Frontend reconciliation tests | `cd frontend && pnpm vitest run src/stores/__tests__/reconciliation.test.ts src/utils src/components/reconciliation` | `PH3-AC-3` | Pass | Pass: 555 passed |
| `V-5` | Generated files and layer rule | `make check-schemas check-target-model-schema-reference sead-schema-check check-layer-imports` | Existing behavior, `PH3-AC-4` | All in sync | Pass |
| `V-6` | Guards and records on a small schema | `make pg-disposable-up`, then `eval "$(uv run python scripts/dev/spinup_disposable_postgres.py env)"`, then `uv run pytest -n 0 backend/tests/ingesters/test_sead_change_request_deploy_guards_postgres.py backend/tests/ingesters/test_sead_change_request_inline_staging.py backend/tests/ingesters/test_sead_change_request_direct_fk_postgres.py -q`, then `make pg-disposable-down` | `PH3-AC-5`, `PH3-AC-8` | Pass, none skipped | Not run: needs a container, which the user approves first |
| `V-7` | Three strategies on a copy of a v1.26.0 build | Set `SEAD_DISPOSABLE_POSTGRES_HOST`, `_PORT`, `_DB`, `_USER` and `_PASSWORD` from the `credentials` output in `T5.2`, then `uv run pytest -n 0 backend/tests/ingesters/test_sead_change_request_submission_sims_integration.py -q` | `PH3-AC-4`, `-6`, `-8` | Pass, none skipped | Not run: needs the container, and the current test cannot pass |
| `V-8` | Two deliveries, and a link to ID `0` | With the `T5.3` service running and the variables named in the test's docstring set: `uv run pytest -n 0 backend/tests/ingesters/test_sead_change_request_two_deliveries_sims_integration.py -q` | `PH3-AC-3`, `PH3-AC-7` | Pass, none skipped | Not run: needs the Authority Service changes |
| `V-9` | Full regression | `make lint`, `make test`, `make frontend-lint`, `make frontend-test` | Existing behavior | Pass | Not run: `make lint` reformats files; the affected tests are `V-1` to `V-5` |
| `V-10` | Release and records | Review: the release contains Areas 1 to 4, #929 is closed, and the documents in `T5.4` match the results | Phase output | Complete | Not run: future step |

Run `V-1` to `V-4` side by side; they do not depend on each other.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Refreshed schema reference | `docs/sead/columns.csv`, `docs/sead/SCHEMA.md` | `T1.1` | `V-5` |
| Target model format | `src/target_model/models.py`, `src/target_model/spec_validator.py`, `frontend/src/schemas/targetModelSchema.json`, `docs/TARGET_MODEL_SCHEMA_REFERENCE.md`, `docs/TARGET_MODEL_GUIDE.md` | `T1.2` | `V-1`, `V-5` |
| Target models 2.12.0 and 1.1.0 | `resources/target_models/` | `T1.3`, `T1.4` | `V-1` |
| SIMS UUIDs in packages | `ingesters/sead_change_request/`, with `tracked_rows.py` `NEW` | `T2.1`, `T2.2`, `T2.3` | `V-2` |
| Guards and records in generated SQL | `ingesters/sead_change_request/`, with `deploy_guards.py` `NEW` | `T3.1`, `T3.2`, `T3.3` | `V-6`, `V-7` |
| ID `0` | the files in `T4.1` and `T4.2` | `T4.1`, `T4.2` | `V-3`, `V-4`, `V-8` |
| Tests | the files in `T1.4`, `T2.4`, `T3.4`, `T5.1` and `T5.3`, with four `NEW` | `T1.4`, `T2.4`, `T3.4`, `T5.1`, `T5.3` | `V-1`, `V-2`, `V-6`, `V-7`, `V-8` |
| Ingester documentation | `README.md`, `DIAGRAMS.md` in `ingesters/sead_change_request/` | `T3.4` | Review |
| Disposable SEAD database | container `sead-cutover-phase3`, temporary | `T5.2` | `V-7` |
| Release and recorded results | Shape Shifter release, this plan, the cutover documents | `T5.4` | `V-9`, `V-10` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | [#995](https://github.com/humlab-sead/sead_shape_shifter/pull/995) is released in v2.14.0. The Authority Service `T1.2` can now use `public_uuid`. See the results under Area 1. |
| Area 2 | Done | `T1.2` | Released in v2.14.0. See the results under Area 2. |
| Area 3 | Done | `T1.2`, `T2.2` | Closes #929. Released in v2.14.0. See the results under Area 3. |
| Area 4 | Done | None | Released in v2.14.0. See the results under Area 4. |
| Area 5 | Done | Areas 1 to 4 | Released in v2.14.0. See the results under Area 5. |

## Definition Of Done

* [x] Each criterion covered here has a passing validation result recorded in this plan.
* [x] `V-1` to `V-8` have passing results; `V-6` to `V-8` ran without skipped tests.
* [x] `V-9` passes on the current worktree; its results are recorded under Area 5. `V-7` and `V-8` were not rerun after #1010.
* [x] The behavior listed under "Must keep working" still has passing tests.
* [x] Both target models, the JSON schema, the schema references and the documentation agree with the code.
* [x] All deliverables are complete and released.
* [x] Deviations from this plan are recorded under the task they belong to.
* [x] No open question affects the result.

## Risks And Open Questions

- **ID `0` is a larger change than the phase plan says.** It names only the SIMS client model in Shape Shifter. This plan includes the whole path because the criterion cannot be met otherwise, and the Authority Service needs matching changes. If accepting these rows is not wanted, the criterion itself must change.
- **Taxa-only deliveries stop.** The taxa model has no `submission` entity, and SEAD cannot record a tracked row without a submission. `arbodat-taxa` is already blocked by [#977](https://github.com/humlab-sead/sead_shape_shifter/issues/977). Phase 8 decides (`D16`) whether the taxa model gets a `submission` entity or step 6 gets an exception. A `submission` entity fits this plan without code changes. An exception would conflict with `LC P-AC-7` and need a change to `T2.2`.
- **Order on the server.** The running service reads its own copy of the target model files. Older software refuses files with `public_uuid`, and the new software refuses to add tracked rows with files that lack it. Deploy the software first, then the files, before phase 7.
- **Two columns could hold a local ID.** `contact.location_id` and `dendro_date.season_id` have the same name as the target ID of `location` and `season`, but the target model has no foreign key for them. If a project linked one of them to its own `location` or `season` entity, the local ID would be written without being translated, and the guard would accept it if a row with that number exists. The two deployed projects that use `season_id` have no such link. Changing the model here could break projects that supply SEAD IDs directly, so it is left as a follow-up.
- **Large deliveries.** The record blocks list every added UUID in the SQL file, also for `copy_csv`. The size and run time for a large delivery are not measured. Note them in `V-7`, and report if they cause a problem.
- **Staging may be rebuilt.** If `sead_staging` is replaced by a build without v1.26.0, `T1.1` and `T5.2` do not work. Check that `sead_model:20261219_DML_ADD_UUID_COLUMNS` is in `sqitch.changes` first.
