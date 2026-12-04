# Reconciliation Label Grouping — Phase 1 Task Plan: File Format Versions

## Phase Summary

**Goal:** The reconciliation catalog and the mapping sidecar have format versions that the application checks on load, so a file written by a newer release is never loaded and then saved without its newer fields.

**Readiness:** Validated.

**Sources:** [proposal](RECONCILIATION_LABEL_GROUPING.md), [phase plan, Phase 1](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-1-file-format-versions). Source criteria: `P-AC-11`, `P-AC-15`.

**Constraints and dependencies:**

- No dependency on other phases. Ship before or with any change that writes new fields (Phases 2 and 5).
- Keep the sidecar's optimistic locking (`expected_version`, content hashes) unchanged.
- `src/` must not import from `backend/`; the backend translates the Core error.
- Current files load and save byte-for-byte as before.

**Acceptance criteria:**

1. `PH1-AC-1` (from `P-AC-15`) A catalog or mapping sidecar with a newer format version than the application supports is rejected on load, with a message naming the file and version, and the file is left unchanged.
2. `PH1-AC-2` (from `P-AC-11`) Catalogs and sidecars in the current versions load and save without format changes.

## Repository Findings

**Repository basis:** branch `dev` at `83499b23`, planned 2026-12-04, clean working tree.

| Evidence | Finding | Planning implication |
|---|---|---|
| `backend/app/services/reconciliation/mapping_manager.py::CATALOG_VERSION`, `EntityMappingManager._parse_catalog`, `save_catalog` | The catalog accepts only version `"3.0"`. Versions `"2.0"` and missing are treated as an old format and replaced by an empty catalog in memory. Any other version raises `ValidationError("Unsupported reconciliation catalog version ...")`, which the endpoint decorator returns as HTTP 400. `save_catalog` refuses to write any version other than `"3.0"`. | The catalog already meets `PH1-AC-1`, except that the message names the project, not the file. Only a test change is needed. |
| `backend/tests/services/test_reconciliation_service.py::TestReconciliationService::test_old_catalog_is_ignored_but_invalid_future_is_rejected` | Covers the `"4.0"` rejection, but checks that the file is unchanged only for the old-format case. | Extend the test to check the bytes after the `"4.0"` rejection. |
| `src/reconciliation/mapping_model.py::MappingCatalog.version` | `version: str = "2.0"`, with no check. Pydantic's default ignores unknown fields, so newer fields are dropped on load. | Add a supported-version check. |
| `src/reconciliation/mapping_manager.py::MappingManager._parse_catalog` | All sidecar loads (`load`, `load_snapshot`) parse through this method, which knows the file path. A missing file returns an empty `"2.0"` catalog. | Check the version here, before `MappingCatalog.model_validate`, so the error can name the file. |
| `git log -S'version: str = "' -- src/reconciliation/mapping_model.py` | The sidecar version has been `"2.0"` since it was introduced in `c2e95814`. No other version has been written. | The supported set for Phase 1 is `{"2.0"}`. |
| Callers of `MappingManager.load` / `load_snapshot`: `src/normalizer.py::ShapeShifter`, `backend/app/mappers/project_mapper.py`, `backend/app/services/mapping_service.py`, `fixed_entity_mapping_sync_service.py`, `fixed_entity_mapping_change_service.py`, `fixed_entity_mapping_retry_service.py`, `materialization_service.py`, `entity_values_service.py`, `project/entity_operations.py` | A malformed sidecar raises a non-domain exception, which reaches API callers as a generic HTTP 500. | Translate the new Core error to a backend `ValidationError` (HTTP 400) at a single point. |
| `backend/app/utils/error_handlers.py::handle_endpoint_errors` | Maps `DataIntegrityError` and `ValidationError` to 400 with `e.to_dict()`. Other exceptions get a generic message. | Add one `except` clause for the new Core error that raises the 400 response with its message. |
| `docs/DESIGN.md` "Mapping sidecar" section | Shows the file structure with `version: "2.0"`; it does not say the version is checked. | Add one sentence on the version check. |

## Scope

**In scope:**

- A supported-version check for the mapping sidecar in Core, with an error that names the file and version.
- Translating that error to HTTP 400 in endpoints that use `handle_endpoint_errors`.
- Tests for both files, and one sentence in `docs/DESIGN.md`.

**Out of scope:**

- New format versions. No new fields exist in Phase 1. Phase 2 adds the first new catalog and sidecar version together with curated values, and changes the catalog's single `CATALOG_VERSION` comparison to a supported set at that point.
- Changing how old-format (`"2.0"` or missing) catalogs are handled.
- Rejecting unknown fields in files of a supported version.
- Translating the error on routes that do not use `handle_endpoint_errors`; they keep today's generic 500.

**Affected components:** Core reconciliation models and sidecar manager (`src/reconciliation/`), the backend endpoint error decorator, and Core, backend and design documentation.

## Work Breakdown

### Area 1: Check The Mapping Sidecar Version In Core

**Objective:** Loading a sidecar with an unsupported version raises an error that names the file and version, and leaves the file unchanged.

**Affected code:** `src/reconciliation/mapping_model.py`, `src/reconciliation/mapping_manager.py`, `tests/reconciliation/test_mapping_sidecar.py`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Define the supported sidecar versions.
  * **Target:** `src/reconciliation/mapping_model.py`, new module constants `MAPPING_SIDECAR_VERSION = "2.0"` and `SUPPORTED_MAPPING_SIDECAR_VERSIONS = frozenset({"2.0"})`.
  * **Current → required:** The literal `"2.0"` is the default of `MappingCatalog.version` → the default uses `MAPPING_SIDECAR_VERSION`.
  * **Constraints:** The serialized output stays `version: '2.0'`.
  * **Validation:** `V-2`.
* [x] `T1.2` **Change:** Reject unsupported versions on load.
  * **Target:** `src/reconciliation/mapping_manager.py::MappingManager._parse_catalog`, and a new exception class `UnsupportedMappingVersionError(ValueError)` in the same module.
  * **Current → required:** Any `version` value is accepted → after `yaml.safe_load`, read `data.get("version", MAPPING_SIDECAR_VERSION)`. If the value is not in `SUPPORTED_MAPPING_SIDECAR_VERSIONS`, raise `UnsupportedMappingVersionError` with a message naming the sidecar path, the found version, and the supported versions.
  * **Implementation:** A missing `version` key is treated as `"2.0"`, matching today's model default. A non-string value, such as an unquoted `2.0`, is treated as unsupported. The check runs before `MappingCatalog.model_validate`. Nothing is cached when the error is raised.
  * **Constraints:** Do not change `load`, `load_snapshot` or `save`, the cache, or content hashing.
  * **Validation:** `V-1`.
* [x] `T1.3` **Change:** Add Core tests.
  * **Target:** `tests/reconciliation/test_mapping_sidecar.py`, new tests:
    * `test_mapping_manager_rejects_newer_sidecar_version_without_changing_file`: write a sidecar with `version: "3.0"`. Both `MappingManager().load(project_dir)` and `load_snapshot(project_dir)` raise `UnsupportedMappingVersionError`. The message contains the sidecar path and `'3.0'`, and the file bytes are unchanged.
    * `test_mapping_manager_rejects_non_string_sidecar_version`: `version: 2.0` (unquoted) raises the same error.
    * `test_mapping_manager_treats_missing_sidecar_version_as_current`: a sidecar without `version` loads with `catalog.version == "2.0"`.
  * **Validation:** `V-1`, `V-2`.

**Completion evidence:** `V-1` and `V-2` pass.

### Area 2: Report The Error From The API, And Test The Catalog

**Objective:** API callers get HTTP 400 with the Core message. The catalog test proves the rejected file is unchanged.

**Affected code:** `backend/app/utils/error_handlers.py`, `backend/tests/test_error_handlers.py`, `backend/tests/api/v1/test_mapping.py`, `backend/tests/services/test_reconciliation_service.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Translate the Core error to HTTP 400.
  * **Target:** `backend/app/utils/error_handlers.py::handle_endpoint_errors`.
  * **Current → required:** `UnsupportedMappingVersionError` falls through to the generic handler (500, generic message) → an `except UnsupportedMappingVersionError` clause, placed before the generic handlers, raises `HTTPException(status_code=400, detail=ValidationError(str(e)).to_dict())`, using `backend.app.exceptions.ValidationError`.
  * **Constraints:** Import from `src.reconciliation.mapping_manager` (absolute import; backend may import Core). Do not change other mappings.
  * **Validation:** `V-3`, `V-4`.
* [x] `T2.2` **Change:** Add backend tests.
  * **Target:**
    * `backend/tests/test_error_handlers.py`, new test `test_unsupported_mapping_version_returns_400`: a decorated function that raises `UnsupportedMappingVersionError("... version '3.0' ...")` produces `HTTPException` 400, and its detail message contains `'3.0'`.
    * `backend/tests/api/v1/test_mapping.py::TestMappingApi`, new test `test_get_entity_mapping_returns_400_for_newer_sidecar_version`: follows the setup of `test_get_entity_mapping_returns_local_only_approval`, writes a sidecar with `version: "3.0"`, and expects status 400 and an unchanged sidecar file.
  * **Validation:** `V-3`, `V-4`.
* [x] `T2.3` **Change:** Check that a rejected newer catalog is unchanged.
  * **Target:** `backend/tests/services/test_reconciliation_service.py::TestReconciliationService::test_old_catalog_is_ignored_but_invalid_future_is_rejected`.
  * **Current → required:** After the `"4.0"` rejection, the test does not check the file → assert `filename.read_bytes()` equals the bytes written before the call.
  * **Validation:** `V-5`.

**Completion evidence:** `V-3` to `V-5` pass.

### Area 3: Document The Version Check

**Objective:** The design documentation states that both files are rejected when their version is not supported.

**Affected code:** `docs/DESIGN.md`, "Mapping sidecar" section.

**Dependencies:** Areas 1 and 2.

**Tasks:**

* [x] `T3.1` **Change:** Add one sentence after the sidecar file structure example: the application refuses to load a sidecar whose `version` it does not support, and leaves the file unchanged. The same applies to the reconciliation catalog.
  * **Target:** `docs/DESIGN.md`.
  * **Constraints:** Follow "Sources to trust" in `.github/instructions/design.instructions.md`.
  * **Validation:** `V-6`.

**Completion evidence:** The sentence is present and `V-6` passes.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T1.2`, `T1.3`, `T2.1`, `T2.2`, `T2.3`, `T3.1` | `V-1`, `V-3`, `V-4`, `V-5` | Newer-version sidecar and catalog are rejected with file and version in the sidecar message, HTTP 400 from the API, and unchanged file bytes |
| `PH1-AC-2` | `T1.1`, `T1.3` | `V-2`, `V-5`, `V-7` | Current-version round trips and normalization tests pass unchanged |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | New Core rejection tests | `uv run pytest tests/reconciliation/test_mapping_sidecar.py -k "version"` | `PH1-AC-1` | New tests pass | Not run: tests do not exist yet |
| `V-2` | Core sidecar suite, including `test_mapping_manager_load_save_round_trip_preserves_catalog_fields` and `test_mapping_manager_load_returns_empty_catalog_when_file_is_absent` | `uv run pytest tests/reconciliation/test_mapping_sidecar.py` | `PH1-AC-2` | All pass | Pass: 31 passed |
| `V-3` | Error decorator tests | `uv run pytest backend/tests/test_error_handlers.py` | `PH1-AC-1` | All pass, including the new test | Pass: 18 passed |
| `V-4` | Mapping API tests | `uv run pytest backend/tests/api/v1/test_mapping.py` | `PH1-AC-1` | All pass, including the new test | Pass: 25 passed |
| `V-5` | Catalog version tests | `uv run pytest backend/tests/services/test_reconciliation_service.py -k old_catalog` | `PH1-AC-1`, `PH1-AC-2` | All pass with the added assertion | Pass: 3 passed |
| `V-6` | Documentation link check | `make check-doc-links` | Documentation | Documentation links are valid | Pass: "Documentation links are valid." |
| `V-7` | Normalization regression | `uv run pytest tests/process/test_shapeshifter.py` | `PH1-AC-2` | All pass | Pass: 59 passed |
| `V-8` | Lint, formatting and layer imports | `make tidy`, then `make lint-changed` and `make check-layer-imports` | All areas | No new findings | Not run: no changes yet |
| `V-9` | Broader regression | `uv run pytest tests/reconciliation backend/tests/services backend/tests/api/v1` | Existing behavior | No regressions | Not run: run after implementation |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Supported sidecar versions | `src/reconciliation/mapping_model.py` | `T1.1` | Constants present; default unchanged in output |
| Version check and error | `src/reconciliation/mapping_manager.py::MappingManager._parse_catalog`, `UnsupportedMappingVersionError` `NEW` | `T1.2` | `V-1` passes |
| Core tests | `tests/reconciliation/test_mapping_sidecar.py` | `T1.3` | `V-1`, `V-2` pass |
| API error translation | `backend/app/utils/error_handlers.py::handle_endpoint_errors` | `T2.1` | `V-3`, `V-4` pass |
| Backend tests | `backend/tests/test_error_handlers.py`, `backend/tests/api/v1/test_mapping.py`, `backend/tests/services/test_reconciliation_service.py` | `T2.2`, `T2.3` | `V-3` to `V-5` pass |
| Design note | `docs/DESIGN.md` | `T3.1` | `V-6` passes |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | `V-1`, `V-2` pass |
| Area 2 | Done | Area 1 | `V-3` to `V-5` pass; see the route note below |
| Area 3 | Done | Areas 1, 2 | `V-6` passes |

## Definition Of Done

* [x] `PH1-AC-1` and `PH1-AC-2` have passing evidence from `V-1` to `V-5` and `V-7`.
* [x] All tasks and deliverables are complete.
* [x] `V-8` and `V-9` pass with no new findings.
* [x] A current sidecar and catalog round trip without changes (`V-2`, `V-5`).
* [x] `docs/DESIGN.md` describes the version check.
* [x] The phase plan's Phase 1 status is updated, and the deviation below is recorded there.
* [x] If repository state conflicts with this plan, stop and report the evidence instead of changing the design.

## Execution Record

Implemented 2026-12-04 on branch `dev` from `1570b405`. Uncommitted at the time of this record.

| ID | Result |
|---|---|
| `V-1` | Pass: 4 tests (3 new, 1 existing test that matches `-k version`) |
| `V-2` | Pass: 34 tests |
| `V-3` | Pass: 19 tests |
| `V-4` | Pass: 26 tests |
| `V-5` | Pass: 3 tests |
| `V-6` | Pass: "Documentation links are valid." |
| `V-7` | Pass: 59 tests |
| `V-8` | `make tidy` reformatted `backend/tests/api/v1/test_mapping.py` only. `make check-layer-imports` and `ruff check` on the changed files pass. `make lint-changed` exits non-zero on one pylint `C1803` finding at `tests/reconciliation/test_mapping_sidecar.py:372`, a line that predates this work (`0f881b44`). No new findings. |
| `V-9` | Pass: 1728 tests, 3 of them skipped, no failures or errors |

Before implementation, the new Core and error decorator tests failed on the missing `UnsupportedMappingVersionError`, and the new API test failed.

`PH1-AC-1` is supported by `V-1`, `V-3`, `V-4` and `V-5`. `PH1-AC-2` is supported by `V-2`, `V-5` and `V-7`.

**Route note:** `UnsupportedMappingVersionError` is a `ValueError`, as `T1.2` specifies. A route that catches `ValueError` inside `handle_endpoint_errors` handles it first. Read from the code, not tested: `update_entity_values` in `backend/app/api/v1/endpoints/entities.py` returns 422 with the message, and the `ValueError` clauses in `backend/app/api/v1/endpoints/preview.py` would report it as their own error type. The sidecar is not written in either case.

**Open before release:** check the deployed projects' sidecars for a `version` other than `"2.0"`. Not done; this checkout contains no sidecar files.

## Risks And Open Questions

- **Deviation from the phase plan:** the phase plan lists "new format versions for both files" and "writing the new version only when a file contains fields that need it" under Phase 1. No new fields exist yet, so a new version has nothing to describe. This plan adds only the check; Phase 2 adds the first new version with curated values. The Phase 1 acceptance criteria are unaffected.
- **Deployed sidecars with unexpected versions:** the repository has only ever written `"2.0"`, but a hand-edited deployed sidecar with another value would stop loading after this change. Before release, check the deployed projects' sidecars for a `version` other than `"2.0"`.
- **Routes without `handle_endpoint_errors`** still return a generic 500 for this error. This is acceptable for Phase 1, because the file is still left unchanged.
