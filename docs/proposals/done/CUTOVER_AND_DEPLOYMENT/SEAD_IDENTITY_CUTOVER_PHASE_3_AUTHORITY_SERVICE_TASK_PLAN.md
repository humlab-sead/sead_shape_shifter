# Task Plan: Cutover Phase 3 — Software, Authority Service Part

## Phase Summary

**Phase:** Phase 3: Software, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-3-software). The phase plan asks for one task plan per repository. This one covers `sead_authority_service`; the [Shape Shifter part](SEAD_IDENTITY_CUTOVER_PHASE_3_TASK_PLAN.md) has its own.

**Goal:** Release the backfill, the coverage check, the identity policy check and the SIMS changes that the cutover needs, checked on disposable databases.

**Readiness:** Validated. The phase plan marks phase 3 ready, and the decisions used here (`D9`, `D11`, `D15`) are recorded. Area 3 can start now. `T1.2`, and the work that uses its file, needs `public_uuid` in the target model, which is Area 1 of the Shape Shifter plan.

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (`BF`), [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) (`LC`), and [sead_authority_service#110](https://github.com/humlab-sead/sead_authority_service/issues/110).

**Constraints:**

- All code is in `sead_authority_service`. Follow its `AGENTS.md`. Paths are relative to that repository unless they are links.
- The running service does not read SEAD for identity work. Only the backfill and coverage commands do, and the service never imports them.
- The backfill writes nothing to SEAD, and generates, changes or replaces no ID or UUID.
- Allocation never issues ID `0`. No foreign keys between the SEAD and identity schemas.
- The target model decides entity names.
- Write only to disposable databases on `127.0.0.1`. `sead_staging` on port 9033 may be read with the read-only role. Never connect to the real identity database in this phase.
- This repository and `sead_authority_service` are public. Do not write details about the real identity database server into either.
- Ask the user before creating containers, taking a database dump, merging pull requests, promoting or releasing.
- If the repository or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria covered here:**

1. [x] `PH3-AC-1` (from `BF P-AC-4`, `BF P-AC-8`, `BF P-AC-10`) On a disposable database, each precondition and conflict case leaves SIMS unchanged and names the entity type and ID.
2. [x] `PH3-AC-2` (from `BF P-AC-5`, `BF P-AC-6`, `LC P-AC-4`) A rerun without new rows changes nothing, a rerun with new rows adds only those, and the coverage check reports missing identities and UUID mismatches with entity type and ID, without failing on SIMS-only identities.
3. [x] `PH3-AC-3` (from `BF P-AC-7`) An accepted link to a row with ID `0` binds through SIMS and Shape Shifter. *(SIMS half here.)*
4. [x] `PH3-AC-7` (from `LC P-AC-5`) A second delivery links by approved ID to a row created by the first, with no step in between. *(SIMS half here.)*
5. [x] `PH3-AC-9` (from `LC P-AC-8`) The coverage check reports a recorded UUID that is missing from the table its entity type names.
6. [x] `PH3-AC-10` (from `LC P-AC-9`) The coverage check reports any difference between `tbl_tracked_entity_types` and the entity set.
7. [x] `PH3-AC-11` (from `CUT P-AC-6`) The identity policy check reports a name that is not a target model entity, a tracked type without an entry and a child type with an operation on, and passes on the released repository file.

The Shape Shifter plan covers `PH3-AC-4`, `-5`, `-6` and `-8`, and proves the shared `PH3-AC-3` and `PH3-AC-7` end to end in its `T5.3`. Gate 3 passes only when both plans are done.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_authority_service`: `72449a9` on `dev`, latest release v2.1.0. `origin/dev` is at `a4c388e`, which adds documentation only. No uncommitted changes.
- `sead_shape_shifter`: `9c8cad8d` on `dev`, for the target model and schema reference.
- `sead_staging`: read with the read-only role.

### SEAD

| Evidence | Finding | Planning implication |
|---|---|---|
| `tbl_tracked_entity_types` on `sead_staging` | 71 types. Each table has one `integer` primary key column. The 71 tables hold 269,524 rows, with no missing or shared UUID. | All rows fit in memory, so the comparison can be plain Python that is tested without a database. |
| UUID columns on `sead_staging` | All 71 still have a default. Phase 5 drops them. | A copy of staging is not in state S. The backfill must refuse it until it is prepared (`T2.4`). |
| Sequences in schema `public` | 100, each owned by a column, none on a tracked table. None is behind its data. 35 on empty tables return 2 next, not 1. | `BF P-AC-10` requires 1 for an empty table, so these also count as a failed precondition. |
| ID `0` | One row each in `tbl_projects`, `tbl_project_stages`, `tbl_project_types`, `tbl_record_types` and `tbl_value_types`. | All but `project` are offered for record selection, so reviewers can meet ID `0`. |
| `tbl_sites` | No ID in `4235–5531`. | The site precondition passes on staging and needs a constructed case. |

### SIMS

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/configuration/setup.py` | `get_connection()` and `get_identity_connection()` are separate pools with separate transactions. `AGENTS.md` forbids other connections. | Nest the two: the SEAD transaction outside, the identity transaction inside. The identity commit comes first, and the SEAD locks are released after it. |
| `config/config.yml`, `options:database` | One SEAD role. PostgreSQL lets a role take a `SHARE` lock only with write privileges on the table. | The backfill needs a SEAD role that can lock the tables. The coverage check needs only `SELECT`. |
| `src/identity/repository.py::TrackedIdentityRepository.mint` | Fails without an allocator row. Issues `next_internal_id`, which is always above 0 (`009_site_id_allocator.sql`). | Allocation already cannot issue `0`. The backfill must add an allocator for each type, also for empty tables. |
| `scripts/verify_sims_identity_candidates.sh bootstrap` | Covers `site`, `sample` and `dataset`, with random UUIDs. | Do not run it on a database used for the backfill: its UUIDs conflict with SEAD. Keep it, because existing tests use it. |
| `src/identity/service.py::_lock_materialized_approved_identity` | Refuses every state but `materialized`. Called from `bind` and from the replay in `resolve_batch`. | Change the one condition (`T3.1`). The lock and the transaction stay as they are. |
| `src/identity/models.py`, `src/record_identifiers.py`, `src/api/model.py`, `src/api/router.py` | ID `0` is refused in six places, from the record URI to the resolve request. | The phase plan names only the resolve request. All six are needed, see `T3.2`. |
| `config/identity_policy.yml` | 12 entries. `taxa_tree_master` is the only name that is not in the target model. 62 of the 71 types have no entry, counting `taxa`. | `T4.1` renames one entry and adds 61. |
| `accept_uuid` in the policy | Reported by `GET /identity/capabilities`, with no other effect. | Set it to `false` on new entries, so adopting UUIDs (`D9`) stays a later, explicit choice. |
| `deployment/container/Containerfile` | The image contains `src/` and `main.py`. `config/` is mounted from a fixed list of four files. | Put the commands and the entity set file under `src/`, so each release contains a matching pair. |
| `tests/identity/test_two_instances_integration.py` | Creates and drops its own databases on an empty disposable server, and starts the real service. | Reuse its helpers for the backfill tests. |

### Target model

The effective identity of an entity is declared, or follows from its role and `aggregate_parent`: see [effective_identity.py](../../../../src/target_model/effective_identity.py). Of the 138 entities, 72 are `tracked` or `reconciled`. One of them, `abundance_element_group`, has no table. The other 66 are child or derived entities.

## Scope

**In scope:**

- the generated entity set file
- the backfill, its preconditions and the allocators
- the coverage check
- the SIMS rule for approved IDs, and ID `0`
- the policy file, the policy check, tests, documentation and the release

**Out of scope:**

- creating state S, which is phase 5, and running the backfill on real databases, which is phase 6
- turning on operations for the new policy entries, and the policy file on the host, which are phase 7
- adopting UUIDs from a source (`D9`, [#156](https://github.com/humlab-sead/sead_authority_service/issues/156)) and tools for manual allocation (`D8`)
- reconciliation type names, such as `taxa_tree_master` in `config/entities.yml`; they are not SIMS entity types
- new identity schema migrations; none is needed

**Affected:** `src/identity/`, `src/api/`, `src/record_identifiers.py`, `src/scripts/`, `config/identity_policy.yml`, `Makefile`, `docs/` and `tests/`.

**Must keep working:** an approved ID that is missing or `invalidated` gives HTTP 409 and writes nothing; replay of a stored run; rejecting a proposed Binding Set; allocation for types that allow it today; negative, fractional and non-decimal IDs are refused.

## Work Breakdown

### Area 1: Generate the entity set

**Objective:** A committed file lists every tracked type with its table, ID column and UUID column, and one command shows whether it matches the target model and schema reference.

**Affected code:** `src/identity_backfill/` `NEW`, `src/scripts/generate_identity_entity_set.py` `NEW`, `Makefile`.

**Dependencies:** `T1.1` none. `T1.2` needs Area 1 of the Shape Shifter plan, merged or on a branch.

**Tasks:**

* [x] `T1.1` **Change:** Write the generator and the loader.
  * **Target:** `src/identity_backfill/__init__.py` `NEW`, `src/identity_backfill/entity_set.py` `NEW`, `src/scripts/generate_identity_entity_set.py` `NEW`, `Makefile`.
  * **Implementation:**
    1. File format:

       ```yaml
       target_model: {name: SEAD Clearinghouse Extended, version: 2.12.0}
       entities:
         - {entity_type: site, table_name: tbl_sites, id_column: site_id, uuid_column: site_uuid}
       without_table: [abundance_element_group]
       untracked: [abundance, sample_dimension]   # every child and derived entity
       ```

    2. The generator reads the target model and `columns.csv` by path, as `generate_reconciliation_inventory.py` does. It applies the identity defaults in Shape Shifter's `resolve_effective_identity`. The ID column is `public_id`; the UUID column is `public_uuid`.
    3. It fails and names the entity when a tracked entity with a table has no `public_uuid`, when the ID column is not the table's only primary key column, or when the UUID column is missing or is not a `NOT NULL` `uuid`.
    4. `--check` writes nothing and exits with status 1 and a diff when the committed file differs.
    5. Add `make generate-identity-entity-set` and `make check-identity-entity-set`. Reuse `TARGET_MODEL`, and add `SEAD_COLUMNS ?= ../sead_shape_shifter/docs/sead/columns.csv`.
    6. The loader returns frozen dataclasses and refuses a file with duplicate types or tables.
  * **Constraints:** Do not import Shape Shifter code. Sort the output, so the diff is stable.
  * **Validation:** `V-1`. `tests/identity/test_entity_set.py` `NEW`, with a small model and column file: each identity default, each failure in step 3, `--check` on an equal and a changed file, and duplicates.
* [x] `T1.2` **Change:** Generate and commit the file.
  * **Target:** `src/identity_backfill/entity_set.yml` `NEW`.
  * **Constraints:** Expect 71 entities, 1 without a table and 66 untracked. If the numbers differ, find out why before committing. Never edit the file by hand.
  * **Validation:** `V-1`, `V-4`. A test asserts that the 71 types match the rule that the UUID column is the ID column with `_id` replaced by `_uuid`.

**Completion evidence:** `V-4` passes.

**Results, 2026-12-19,** on `e6cab0f` with the Area 1 changes, merged into `dev` in [sead_authority_service#160](https://github.com/humlab-sead/sead_authority_service/pull/160). The inputs are target model 2.12.0 and the schema reference from `sead_shape_shifter` `4e77fdb1`.

| Check | Result |
|---|---|
| `V-1` | Pass: 346 passed, 75 skipped |
| `V-2` | Pass: 1174 passed, 19 skipped |
| `V-4` | Pass: no difference |
| Numbers in the file | 71 entities, 1 without a table and 66 untracked, as expected |
| Comparison with Shape Shifter | `resolve_effective_identity` gives the same tracked and untracked entities for all 138 |
| Comparison with `sead_staging` | The entity, table and UUID column names equal `tbl_tracked_entity_types` |
| Lint, changed files | Ruff, import check, black, isort and pylint pass |

Two details that the task does not state: the generator also refuses an entity whose settings give no identity, because it would belong in no list, and the loader also refuses a type that is in two of the three lists.

### Area 2: Backfill and coverage check

**Objective:** One command registers every SEAD row and sets up the allocators, or changes nothing. Another reports any difference between SEAD and SIMS.

**Affected code:** `src/identity_backfill/`, `src/scripts/backfill_identities.py` `NEW`, `src/scripts/check_identity_coverage.py` `NEW`.

**Dependencies:** `T1.2`. The unit tests can use a small entity set until then.

**Tasks:**

* [x] `T2.1` **Change:** Read the two databases.
  * **Target:** `src/identity_backfill/sead_state.py` `NEW`, `src/identity_backfill/sims_state.py` `NEW`.
  * **Implementation:**
    1. From SEAD, for each entity: the ID and UUID of every row, column defaults, and the last value issued by a sequence that the ID column owns. Also: each sequence in schema `public` owned by a table outside the set, with its next value and the highest value in its column; and the contents of `tbl_tracked_entity_types` and `tbl_submission_tracked_entities`.
    2. From SIMS: every tracked identity (type, ID, UUID, state), also of types outside the set, and every allocator.
    3. A missing table or column is returned as a finding, not raised as an error.
  * **Constraints:** Quote table and column names with `psycopg.sql`. Read through the two existing connection functions.
  * **Validation:** `V-5`.
* [x] `T2.2` **Change:** Compare them.
  * **Target:** `src/identity_backfill/checks.py` `NEW`. Functions without database access that take the data from `T2.1` and return findings.
  * **Implementation:** Each finding has a code, an entity type or table, up to 20 IDs and the total number.
    1. **Preconditions:**
       * a site ID in `4235–5531`
       * a missing table or UUID column
       * a missing UUID, or one shared by two rows in any tables of the set
       * a default on an ID or UUID column
       * a sequence outside the set whose next value is not above the highest ID, or is not 1 for an empty table
    2. **Conflicts** between a SEAD row and SIMS:
       * the ID has more than one identity
       * the identity has another UUID
       * the UUID belongs to another ID or type
       * the identity is `invalidated`
       * the identity is `allocated` or `pending_materialization`, also when the UUID is the same
    3. **Coverage:**
       * a missing table or UUID column
       * a row without exactly one identity
       * a UUID mismatch
       * an allocator that is missing or not above the highest ID in the table and in SIMS
       * a recorded `entity_uuid` that is not in the table its type names
       * a difference between `tbl_tracked_entity_types` and the entity set: a missing or extra type, or another table or column name
       * for information only: the number of SIMS identities without a SEAD row, for each type
  * **Constraints:** Coverage does not look at the lifecycle state (`LC`, Coverage check).
  * **Validation:** `V-1`. `tests/identity/test_backfill_checks.py` `NEW`: one failing and one passing case for each item, asserting the code, entity type and ID; ID `0`; an empty table.
* [x] `T2.3` **Change:** Add the two commands.
  * **Target:** `src/identity_backfill/backfill.py` `NEW`, `src/scripts/backfill_identities.py` `NEW`, `src/scripts/check_identity_coverage.py` `NEW`.
  * **Implementation:**
    1. Both commands call `setup_config_store()` and first print the host, port, database and user of both connections.
    2. **Backfill.** In a read-only SEAD transaction with a `lock_timeout` of 5 seconds, lock the tables of the set and the two record tables in `SHARE` mode. Then open the identity transaction and lock `internal_id_allocators` and `tracked_identities` in `SHARE ROW EXCLUSIVE` mode, in that order.
    3. Read, then stop when there is any precondition or conflict finding. Report all findings, not only the first.
    4. Insert an identity for each row that has none: the SEAD ID and UUID, state `materialized`, `materialized_at` set, `created_by` `sead-backfill`. Use `COPY`.
    5. For each type, set the allocator to one above the highest of the table IDs, the sequence value and the SIMS IDs, and at least 1. Add a missing allocator, raise a lower one, and leave the others untouched.
    6. Read SIMS again and run the coverage checks before the commit. Roll back on any finding that is not informational.
    7. Without `--execute`, do all of this and then roll back. Print the number of rows added and skipped for each type, and the run time.
    8. **Coverage.** Open both connections read-only. Read SEAD first, in one `REPEATABLE READ` transaction, then SIMS, so that a row deployed during the check is not reported by mistake.
    9. Exit status for both: 0 clean, 1 findings, 2 could not run.
  * **Constraints:** Add no endpoint. Nothing that `main.py` loads may import `src.identity_backfill`. After SIMS has allocated IDs that are deployed in SEAD, the backfill refuses to run; that is intended, because it is a one-time step.
  * **Validation:** `V-5`, `V-6`. `tests/identity/test_backfill_checks.py` also imports `main` in a new process and asserts that `src.identity_backfill` is not loaded.
* [x] `T2.4` **Change:** Test both commands on disposable databases.
  * **Target:** `tests/identity/test_backfill_integration.py` `NEW`, `tests/identity/sql/make_state_s.sql` `NEW`.
  * **Implementation:**
    1. Build a SEAD database from `entity_set.yml`: the 71 tables, the two record tables, and one child table with a sequence. Install the identity schema with `schema/build_identity_sql.sh` in a second database. Reuse `psql`, `service_env` and `start_service` from `test_two_instances_integration.py`, with the same skip rule.
    2. `make_state_s.sql` takes the table and column names from `tbl_tracked_entity_types`. It drops the ID and UUID defaults and resets each sequence outside the set. It is for disposable databases only.
    3. Cases:
       * A first run registers every row, with equal IDs and UUIDs, including ID `0`, and adds 71 allocators. Coverage is clean.
       * A rerun leaves every identity and allocator row unchanged. After one added SEAD row, it adds only that one.
       * A run without `--execute` changes nothing.
       * Each precondition and each conflict gives exit status 1, names the type and ID (the table and sequence for a sequence), and leaves the contents of all identity tables unchanged.
       * Two faults in different types are both reported.
       * Allocators below, equal to and above the highest ID; a sequence value above the highest ID.
       * A SIMS-only identity is reported, and coverage still exits with 0.
       * Coverage reports a deleted identity, a changed UUID, a recorded UUID that is not in its table, and a missing, extra and changed row in `tbl_tracked_entity_types`.
       * A second session cannot insert into a SEAD table while the backfill runs, and a role with only `SELECT` can run the coverage check.
       * After the run, the real service with a scratch policy file binds `record_type` ID `0` and allocates a new `site` ID above all existing ones.
  * **Constraints:** Refuse a host that is not a loopback address.
  * **Validation:** `V-5`.

**Completion evidence:** `V-5` passes with no skipped tests, and the results of `V-6` are recorded.

**Results, 2026-12-19,** on `1b189bc` with the Area 2 changes, merged into `dev` in [sead_authority_service#161](https://github.com/humlab-sead/sead_authority_service/pull/161):

| Check | Result |
|---|---|
| `V-1` | Pass: 391 passed, 107 skipped. The 32 extra skips are the new database tests. |
| `V-2` | Pass: 1174 passed, 19 skipped |
| `V-4` | Pass: no difference |
| `V-5` | Pass: 32 passed, none skipped, on a temporary `postgis/postgis:18-3.6` container that was removed afterwards |
| `V-6` | Not run: it is part of `T5.2` |
| Lint, changed files | Ruff, import check, black, isort and pylint pass |
| Reader and preconditions on `sead_staging`, read-only | 269,524 rows and 71 entity types. The only findings are 71 column defaults and 35 sequences of empty tables, as in Repository Findings. |

Details that the tasks do not state:

- The coverage check does not read sequences, so a role with only `SELECT` on the tables can run it.
- A row without a UUID is a coverage mismatch, because its identity has one.
- Two tests are added to `T2.4`: a coverage finding after the inserts rolls the backfill back, and a lock on a SEAD table gives exit status 2 after the lock timeout.

Changes after the review of the pull request, with four more tests in `T2.4`:

- The backfill commits only if the SEAD transaction, which holds the table locks, is still alive. A SEAD failure after the commit is reported as committed, with exit status 0 and a request to run the coverage check.
- The idle transaction timeout is off on the SEAD connection.
- The wait for the identity table locks is limited to 5 seconds, because the SEAD tables are locked during it.

The SEAD locks last only as long as the connection, so they do not replace the write freeze of phase 4.

`PH3-AC-1`, `-2` and `-10` also need `V-6`.

### Area 3: Change the SIMS rules for approved IDs

**Objective:** SIMS binds an approved ID in every state but `invalidated`, and accepts ID `0` from lookup to binding.

**Affected code:** `src/identity/service.py`, `src/identity/models.py`, `src/record_identifiers.py`, `src/api/model.py`, `src/api/router.py`.

**Dependencies:** none.

**Tasks:**

* [x] `T3.1` **Change:** Refuse only `invalidated` identities.
  * **Target:** `src/identity/service.py::_lock_materialized_approved_identity`, renamed to `_lock_approved_identity`, and its two callers.
  * **Current → required:** any state but `materialized` is refused → only `invalidated` is. The message is `Approved <type> aggregate ID <id> is invalidated and cannot be bound`.
  * **Constraints:** Keep the row lock, the transaction, HTTP 409, and the checks on replay and on reused bindings. Do not change any lifecycle state.
  * **Validation:** `V-1`, `V-7`. Change `test_bind_rejects_nonmaterialized_approved_identity` and the replay test in `tests/identity/test_service.py`: `allocated` and `pending_materialization` bind, `invalidated` is refused. Do the same in `test_approved_id_states_replay_and_confirmed_binding` in `test_reconciliation_contract_integration.py`, and add a case there: one run allocates an ID, and a second run with another source key binds it by approved ID and gets the same UUID.
* [x] `T3.2` **Change:** Accept ID `0`.
  * **Target and change:**

    | File | Place | Change |
    |---|---|---|
    | `src/identity/models.py` | `ResolutionRequest.approved_aggregate_id` | `ge=0` |
    | `src/api/model.py` | `CandidateVerificationResult.aggregate_id`, `RecordItem.target_id` | `ge=0` |
    | `src/record_identifiers.py` | `parse_record_uri`, `within_postgres_integer` | accept `0` |
    | `src/api/router.py` | `_parse_record_target_id` | `0` and `000` give 0; the message says "non-negative integer" |

  * **Constraints:** Compare with `None`, never by truth value. Update docstrings that say "positive". In `models.py`, change the example `taxa_tree_master` to `taxa`.
  * **Validation:** `V-1`, `V-2`. Five tests assert that `0` is refused: `test_resolve_rejects_nonpositive_approved_aggregate_id` in `tests/identity/test_api.py`, `test_invalid_candidate_uris_are_rejected` in `tests/api/test_candidate_verification.py`, and, in `tests/api/test_record_selection.py`, the target ID test and the two tests of invalid URIs. Change them to accept `0` and refuse `-1`. Add one test each for verifying a candidate with ID `0` and reading its details.

**Completion evidence:** `V-1`, `V-2` and `V-7` pass.

**Results, 2026-12-19,** on `72449a9` with the Area 3 changes, merged into `dev` in [sead_authority_service#159](https://github.com/humlab-sead/sead_authority_service/pull/159):

| Check | Result |
|---|---|
| `V-1` | Pass: 316 passed, 75 skipped. The extra skip is the new database test. |
| `V-2` | Pass: 1174 passed, 19 skipped |
| `V-7` | 46 passed, 1 failed, 1 skipped. The five tests for approved IDs passed. Unchanged `72449a9` has the same failure, `test_phase1_record_selection_read_only` (`feature_type` reported as unsupported), and the same skip (no `sample_group` allocator). |
| Lint, changed files | Ruff, import check, black, isort and pylint pass |

The helper database already held site identities. A new `bootstrap site` run stopped, because the database has SIMS site IDs that are not in SEAD, and rolled back.

Additions to `T3.2`, approved by Roger Mähler on 2026-12-19, for two places that the plan did not name:

- `src/suggest.py` kept a suggestion only when `entity_id` was true, so `GET /suggest/entity` left out a row with ID `0`. It now compares with `None`, with a test in `tests/test_suggest.py`.
- `docs/OPERATIONS.md` now says that a `target_id` must be a non-negative decimal value.

Changes after the review of the pull request:

- `approved_aggregate_id` refuses `true` and `false`. Pydantic read them as the IDs `1` and `0`, so `false` reached the identity for ID `0` once `0` was accepted.
- The paragraph on approved IDs in `docs/SIMS/DESIGN.md`, part of `T5.1`, is updated in this change. The rest of `T5.1` is not done.

### Area 4: Complete and check the identity policy

**Objective:** The policy file has an entry for every tracked type under its target model name, and a command checks the file or the running service.

**Affected code:** `config/identity_policy.yml`, `src/identity_backfill/policy_check.py` `NEW`, `src/scripts/check_identity_policy.py` `NEW`.

**Dependencies:** `T1.2`.

**Tasks:**

* [x] `T4.1` **Change:** Update the policy file.
  * **Target:** `config/identity_policy.yml`.
  * **Implementation:**
    1. Rename `taxa_tree_master` to `taxa`. Keep its settings.
    2. Add the 61 missing types with both operations off, `auto_confirm: false` and `accept_uuid: false`. Use `shared_metadata` for the reconciled types and `provider_owned` for `submission_task`.
    3. Correct the header comment about names: they are target model entity names.
  * **Constraints:** Do not change operations on existing entries. Phase 7 does that (`D15`).
  * **Validation:** `V-1`, `V-8`. Update the `taxa_tree_master` assertions in `test_policy.py`, `test_capabilities.py` and `test_service_integration.py`. Add a test that the resolve endpoint refuses an added type with HTTP 422.
* [x] `T4.2` **Change:** Add the policy check.
  * **Target:** `src/identity_backfill/policy_check.py` `NEW`, `src/scripts/check_identity_policy.py` `NEW`.
  * **Implementation:**
    1. Read the policy from `--policy-file`, with the repository file as the default, or from `--url`, which calls `GET /identity/capabilities`.
    2. Report a name that is not in the entity set file, a type in `entities` without an entry, and an untracked type with an operation on. `abundance_element_group` needs no entry.
    3. With `--cutover-operations`, also report each tracked type whose operations differ from `D15`: both on, except `sample_group`, `sample`, `dataset` and `submission`, which only allocate. Phase 7 uses this option (`PH7-AC-3`).
    4. Use the same exit status as in `T2.3`.
  * **Validation:** `V-1`, `V-8`. `tests/identity/test_policy_check.py` `NEW`: one wrong file for each finding, the repository file passes, the same result from the capabilities response, and `--cutover-operations` reports the repository file but passes on a file that follows `D15`.

**Completion evidence:** `V-8` passes.

**Results, 2026-12-19,** on `828d9a9` with the Area 4 changes, merged into `dev` in [sead_authority_service#162](https://github.com/humlab-sead/sead_authority_service/pull/162):

| Check | Result |
|---|---|
| `V-1` | Pass: 417 passed, 107 skipped |
| `V-2` | Pass: 1174 passed, 19 skipped |
| `V-4` | Pass: no difference |
| `V-7` | 46 passed, 1 failed, 1 skipped on the helper database: the same counts, failing test and skip as in Area 3 |
| `V-8` | Pass: exit status 0 for the repository file, and for `--url` against the identity routes over HTTP. `--cutover-operations` reports the repository file with exit status 1. |
| Policy file | The 12 earlier entries are unchanged apart from the rename. 61 added: 60 `shared_metadata` and `submission_task`. |
| Lint | Ruff and the import check pass. Black, isort and pylint pass on the changed files. |

Details that the tasks do not state:

- `--cutover-operations` compares the tracked types that have a table and an entry. A missing entry is reported once, as missing.
- The test client in `test_capabilities.py` passed the `MagicMock` class as a dependency override, so the resolve endpoint could not be called with it. It now passes a factory.

`PH3-AC-11` stays open until the repository file is released in `T5.3`.

### Area 5: Document, check at full size and release

**Objective:** The commands are documented, proved on a full copy of SEAD, and released.

**Affected code:** documentation, and no new code.

**Dependencies:** Areas 1 to 4.

**Tasks:**

* [x] `T5.1` **Change:** Update the documentation.
  * **Target:**
    * `docs/SIMS/OPERATIONS.md`: a section on the backfill and coverage check, with the roles they need, the trial run, the exit status and what each finding means. Replace "Refreshing the Legacy Policy from Shape Shifter" with the generator and the policy check, and correct the policy tables.
    * `docs/SIMS/DESIGN.md`: the paragraph on approved IDs.
    * `docs/proposals/RECONCILIATION_IDENTITY_CONTRACT/RECONCILIATION_IDENTITY_CONTRACT.md`: Status, Current Behavior, and "one positive decimal aggregate ID", which becomes non-negative.
    * `docs/TESTING.md`: the new integration test.
  * **Validation:** `V-9`.
* [x] `T5.2` **Change:** Run the backfill on a full copy of SEAD, with the user's approval.
  * **Target:** container `sead-cutover-phase3` on `127.0.0.1:55451`, the same one as in `T5.2` of the Shape Shifter plan. Reuse it if it exists.
  * **Implementation:**
    1. Create the container if needed:

       ```bash
       export SIMS_VERIFY_CONTAINER=sead-cutover-phase3 SIMS_VERIFY_PORT=55451
       export SIMS_VERIFY_BACKUP="$HOME/.cache/sead-authority-service/sead_staging_cutover_phase3.dump"
       export SIMS_VERIFY_SOURCE_HOST=127.0.0.1 SIMS_VERIFY_SOURCE_PORT=9033
       export SIMS_VERIFY_SOURCE_DATABASE=sead_staging SIMS_VERIFY_SOURCE_USER=sead_ro
       scripts/verify_sims_identity_candidates.sh dump --yes
       scripts/verify_sims_identity_candidates.sh setup
       ```

    2. Do the steps in `V-6`.
  * **Constraints:** Do not run `bootstrap` on it. Set all ten `SEAD_AUTHORITY_OPTIONS_*` database variables and `ENV_FILE=/dev/null`, so that a local `.env` file cannot supply another database. Check the printed targets before using `--execute`. Keep the dump outside the repositories.
  * **Validation:** `V-6`.
* [x] `T5.3` **Change:** Release, and record the result.
  * **Target:** an Authority Service release; the Baseline column in this plan; Current Position in the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md); Current Behavior in the backfill and lifecycle proposals; #110.
  * **Implementation:**
    1. Run `V-3`. Merge through pull requests into `dev`, with `Closes #110` in the commit for `T3.1`. Promote to `staging` and `main` when the user asks.
    2. State in the pull request that the policy file on the host is not changed by a release, and that a project that sends `taxa_tree_master` is refused once the new file is in use.
    3. Tell whoever does `T5.3` in the Shape Shifter plan that it can start. It needs `make_state_s.sql` and the backfill on its database first.
    4. Record the date, commit and result of each check. Mark gate 3 as passed only when both plans are done.
    5. Remove the container and the dump file when neither plan needs them and the user agrees.
  * **Validation:** `V-3`, `V-9`.

**Completion evidence:** `V-6` has passed and the release exists.

**Results, 2026-12-19,** on `d5c7a2f` with the `T5.1` documentation changes, merged into `dev` in [sead_authority_service#163](https://github.com/humlab-sead/sead_authority_service/pull/163). `T5.3` was done on 2026-12-20; see below.

| Check | Result |
|---|---|
| `V-1`, `V-2` | Not rerun. Area 5 changes no code; the Area 4 results are for the same code. |
| `V-3` | Pass: Ruff, import check, black, isort and pylint. Black and isort ran in check mode in place of `make lint`, which reformats files. |
| `V-4` | Pass: no difference |
| `V-6` step 2 | Exit status 1: 71 column defaults and 35 sequences of empty tables. Nothing written. |
| `V-6` step 4 | Exit status 0, and `tracked_identities` still empty |
| `V-6` step 5 | 269,524 identities, one for each row in the 71 tables, and 71 allocators, in 5.8 s. Five rows have ID `0`. |
| `V-6` steps 6 and 7 | The rerun added nothing. Coverage exits with 0 and no findings. |
| `V-9` | Not run on this date: it needed the release |

Deviations from `T5.2`:

- `setup` failed on a dump of the current `sead_staging`: 66 trigram indexes on SEAD tables use a function in the `authority` schema, which the dump leaves out. They were left out of the restore into a temporary database, which was dumped to the planned file name. `setup` then created all of them when it installed `authority`. `scripts/verify_sims_identity_candidates.sh` is unchanged, so a new `dump` still fails at `setup`. This also affects `T5.2` of the Shape Shifter plan.
- The commands need `CONFIG_FILE=config/config.yml` when `ENV_FILE=/dev/null`.
- The container was recreated after `V-6`, so it is in its state after `setup`, with no identities. It and the dump file are kept.

**Release, 2026-12-20.** [v2.2.0](https://github.com/humlab-sead/sead_authority_service/releases/tag/v2.2.0) is released, with `authority.sql` and `sead_identity.sql`. `dev` went to `staging` in [sead_authority_service#164](https://github.com/humlab-sead/sead_authority_service/pull/164) and to `main` in [sead_authority_service#165](https://github.com/humlab-sead/sead_authority_service/pull/165). `authority-service.sead.se` was updated to it on 2026-12-20: the service is alive, the running policy passes the policy check, and `site` match readiness reports ready.

| Check | Result |
|---|---|
| `staging` workflows on `b246985` | Pass: tests, Ruff, image build and staging schema files |
| Release workflow on `482ebd36` | Pass: tests, Ruff, release and image build |
| `V-3` | Not rerun in full. The released code is that of the 2026-12-19 run. |
| `V-9` | Pass: the release contains Areas 1 to 4, #110 is closed, and the released policy file passes the policy check (`PH3-AC-11`). The documents were updated after the release to say that it exists. |

The upgrade warning about the host policy file and `taxa_tree_master` is in [sead_authority_service#162](https://github.com/humlab-sead/sead_authority_service/pull/162). The container and the dump file were kept at the release. The `sead-cutover-phase3` container, its data volume and `sead_staging_cutover_phase3.dump` were removed on 2026-12-20, as the user asked. Gate 3 is not marked as passed.

**`V-7`, 2026-12-20,** with the changes of [sead_authority_service#167](https://github.com/humlab-sead/sead_authority_service/pull/167), merged into `dev`: 48 passed, none failed or skipped. The earlier failure and skip had causes in the tests and the helper database, not in the released code: the test session did not register the classifiers, the helper database had an `authority` schema from before `label_ambiguous`, and nothing created the `sample_group` allocator. The schema was installed again in the helper database, and `docs/DEVELOPMENT.md` now says how.

Outside the files that `T5.1` names, the row for the reconciliation contract proposal in the proposals index now says that it is implemented. The documented database roles of the backfill and coverage check were also tried on the container, with only those grants.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH3-AC-1` | `T2.1`, `T2.2`, `T2.3`, `T2.4`, `T5.2` | `V-1`, `V-5`, `V-6` | Each case exits with 1, names the type and ID, and leaves the identity tables unchanged |
| `PH3-AC-2` | `T1.1`, `T1.2`, `T2.1`, `T2.2`, `T2.3`, `T2.4`, `T5.2` | `V-1`, `V-4`, `V-5`, `V-6` | Reruns change nothing or add only new rows; coverage names what is missing or differs |
| `PH3-AC-3` | `T3.2`, `T2.4` | `V-1`, `V-2`, `V-5` | The service binds `record_type` ID `0`. The Shape Shifter half is its `V-8`. |
| `PH3-AC-7` | `T3.1` | `V-1`, `V-7` | A second run binds an ID that the first allocated. The Shape Shifter half is its `V-8`. |
| `PH3-AC-9` | `T2.1`, `T2.2`, `T2.4` | `V-1`, `V-5` | The recorded UUID is reported with its type |
| `PH3-AC-10` | `T1.2`, `T2.1`, `T2.2`, `T2.4` | `V-1`, `V-5`, `V-6` | Missing, extra and changed rows are reported; none on a v1.26.0 build |
| `PH3-AC-11` | `T1.2`, `T4.1`, `T4.2` | `V-1`, `V-8` | Wrong files are reported; the repository file passes |

`V-5` and `V-6` cover `VM-4` of the phase plan, `V-7` is the SIMS half of `VM-6`, and `V-8` covers `VM-15`. `T5.1` and `T5.3` cover no criterion by themselves; `V-9` checks them.

## Validation And Testing

Run from the `sead_authority_service` root. Baselines were run on 2026-12-19 at `72449a9`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Identity tests | `uv run pytest -o addopts='' -q tests/identity` | All criteria | Pass; only database tests skipped | Pass: 313 passed, 74 skipped |
| `V-2` | Other tests | `uv run pytest -o addopts='' -q tests --ignore=tests/identity --ignore=tests/integration` | `PH3-AC-3`, existing behavior | Pass | Pass: 1169 passed, 19 skipped |
| `V-3` | Code quality | `uv run ruff check src tests`, `uv run python scripts/check_imports.py`, `make lint` | Existing behavior | Pass | Pass for the first two. `make lint` not run: it reformats files |
| `V-4` | Entity set is current | `make check-identity-entity-set` | `PH3-AC-2`, `PH3-AC-10` | No difference | Not run: the command is new |
| `V-5` | Backfill and coverage on small databases | The commands below | `PH3-AC-1`, `-2`, `-3`, `-9`, `-10` | Pass, none skipped | Not run: the tests are new |
| `V-6` | Backfill at full size | The steps below | `PH3-AC-1`, `-2`, `-10` | As described in each step | Not run: needs a container, which the user approves first |
| `V-7` | Approved IDs on a real identity schema | On the helper database from `docs/DEVELOPMENT.md` (port 55432, after `bootstrap site`), with its connection variables set: `SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_reconciliation_contract_integration.py tests/identity/test_service_integration.py` | `PH3-AC-7` | Pass, with the tests for approved IDs not skipped | Not run: needs a container |
| `V-8` | Policy check | `uv run python -m src.scripts.check_identity_policy`, and the wrong files in `test_policy_check.py` | `PH3-AC-11` | Exit status 0 for the repository file | Not run: the command is new |
| `V-9` | Release and records | Review: the release contains Areas 1 to 4, #110 is closed, and the documents in `T5.1` and `T5.3` match the code and results | Phase output | Complete | Pass, 2026-12-20 |

`V-1` and `V-2` do not depend on each other; run them side by side.

**`V-5`:**

```bash
podman run --rm -d --name sead-identity-backfill -e POSTGRES_HOST_AUTH_METHOD=trust \
    -p 127.0.0.1:55440:5432 docker.io/postgis/postgis:18-3.6
IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres \
    uv run pytest -o addopts='' -q tests/identity/test_backfill_integration.py
podman stop sead-identity-backfill
```

**`V-6`,** on the `T5.2` container. Set `PG*` from `scripts/verify_sims_identity_candidates.sh credentials`, and point the SEAD connection at `sead_staging` and the identity connection at `sead_identity_phase3`.

1. Run `createdb sead_identity_phase3` and `schema/build_identity_sql.sh | psql -X -d sead_identity_phase3`.
2. Run `uv run python -m src.scripts.backfill_identities`. It exits with 1 and names the UUID defaults and the sequences of empty tables.
3. Run `psql -X -v ON_ERROR_STOP=1 -d sead_staging -f tests/identity/sql/make_state_s.sql`.
4. Run the backfill without `--execute`. It exits with 0, and `tracked_identities` is still empty.
5. Run it with `--execute`. The number of identities equals the number of rows in the 71 tables. Record the run time.
6. Run it with `--execute` again. It adds nothing.
7. Run `uv run python -m src.scripts.check_identity_coverage`. It exits with 0.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Entity set and generator | `src/identity_backfill/entity_set.yml` `NEW`, `src/identity_backfill/entity_set.py` `NEW`, `src/scripts/generate_identity_entity_set.py` `NEW`, `Makefile` | `T1.1`, `T1.2` | `V-4` |
| Backfill | `src/identity_backfill/` `NEW`, `src/scripts/backfill_identities.py` `NEW` | `T2.1`, `T2.2`, `T2.3` | `V-5`, `V-6` |
| Coverage check | `src/identity_backfill/checks.py` `NEW`, `src/scripts/check_identity_coverage.py` `NEW` | `T2.1`, `T2.2`, `T2.3` | `V-5`, `V-6` |
| Rules for approved IDs and ID `0` | the files in `T3.1` and `T3.2` | `T3.1`, `T3.2` | `V-1`, `V-2`, `V-7` |
| Policy file and check | `config/identity_policy.yml`, `src/identity_backfill/policy_check.py` `NEW`, `src/scripts/check_identity_policy.py` `NEW` | `T4.1`, `T4.2` | `V-8` |
| Tests | in `tests/identity/`: `test_entity_set.py`, `test_backfill_checks.py`, `test_backfill_integration.py`, `test_policy_check.py` and `sql/make_state_s.sql`, all `NEW`, and the changed tests in `T3.1`, `T3.2` and `T4.1` | `T1.1`, `T2.2`, `T2.4`, `T3.1`, `T3.2`, `T4.1`, `T4.2` | `V-1`, `V-2`, `V-5`, `V-7` |
| Documentation | the files in `T5.1` | `T5.1` | `V-9` |
| Full-size run | container `sead-cutover-phase3`, temporary | `T5.2` | `V-6` |
| Release and recorded results | Authority Service release, this plan, the cutover documents | `T5.3` | `V-9` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | `T1.2`: Shape Shifter plan, Area 1 | [sead_authority_service#160](https://github.com/humlab-sead/sead_authority_service/pull/160) is released in v2.2.0. See the results under Area 1. |
| Area 2 | Done | `T1.2` | [sead_authority_service#161](https://github.com/humlab-sead/sead_authority_service/pull/161) is released in v2.2.0. `V-6` runs in `T5.2`. See the results under Area 2. |
| Area 3 | Done | None | [sead_authority_service#159](https://github.com/humlab-sead/sead_authority_service/pull/159) is released in v2.2.0. It names #110. See the results under Area 3. |
| Area 4 | Done | `T1.2` | [sead_authority_service#162](https://github.com/humlab-sead/sead_authority_service/pull/162) is released in v2.2.0. See the results under Area 4. |
| Area 5 | Done | Areas 1 to 4 | Released in [v2.2.0](https://github.com/humlab-sead/sead_authority_service/releases/tag/v2.2.0). The Shape Shifter `T5.3` can start. The container and dump file were removed on 2026-12-20. |

## Definition Of Done

* [x] Each criterion covered here has a passing validation result recorded in this plan.
* [x] `V-1` to `V-9` pass, and no test written for this plan was skipped.
* [x] The behavior listed under "Must keep working" still has passing tests.
* [x] The entity set, the policy file and the documentation agree with the target model version that the entity set names.
* [x] All deliverables are complete and released.
* [x] Deviations from this plan are recorded under the task they belong to.
* [x] No open question affects the result.

## Risks And Open Questions

- **ID `0` is a larger change than the phase plan says.** It names only the resolve request. Candidate checks and record lookups also refuse `0`, so a reviewer could not accept such a row. The Shape Shifter plan has the same note.
- **Empty tables block the backfill.** On staging, 35 sequences of empty tables return 2 next. `BF P-AC-10` requires 1. Phase 5 already plans the reset; if it is skipped, the backfill refuses to run.
- **The backfill needs a stronger SEAD role than the service.** It must be able to lock 73 tables. Phase 6 needs that role on the database that holds S.
- **The set follows the target model version.** If an entity is added after `T1.2`, the file is out of date. `V-4` shows it, and phase 6 checks it again before the real run (`PH6-AC-5`).
- **`submission_task` needs a person to confirm it.** Its new entry has `auto_confirm: false`, unlike the other provider-owned types. `D15` decides only its operations. Operations stay off until phase 7, so this can be changed before then.
- **Links to rows that were never deployed.** After `T3.1`, SIMS accepts an `allocated` ID. The guards in generated change requests ([#929](https://github.com/humlab-sead/sead_shape_shifter/issues/929)) catch a missing row. They must be released before real deliveries start, which the gate order ensures.
