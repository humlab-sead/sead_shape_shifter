# Reconciliation Label Grouping — Phase 4 Task Plan: SIMS Same-Batch Reference

## Phase Summary

**Goal:** A SIMS resolution request can name another request in the same batch as the identity it shares. SIMS then binds the group to one tracked identity, reuses an identity that the bound members already share, and rejects the batch when members are bound to different identities.

**Readiness:** Validated.

**Sources:** [proposal](RECONCILIATION_LABEL_GROUPING.md), [phase plan, Phase 4](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-4-sims-same-batch-reference). Source criteria: `P-AC-7`, `P-AC-8`, `P-AC-11`.

**Repositories:** most work is in the Authority Service (`sead_authority_service`), the service that implements SIMS. A small client-model change is in Shape Shifter. The phase plan placed this task plan in the Authority Service repository. It is kept beside the phase plan instead, so the links between the topic's documents keep working. Authority Service paths below are relative to that repository.

**Constraints and dependencies:**

- No dependency on Phases 1 to 3.
- Batches without the new field must behave, and replay, exactly as before.
- Keep the existing `approved_aggregate_id` binding, the run-key replay, the conflict checks for bound source identities, and the single-transaction rollback.
- No database schema change: children use the existing `manual` binding method.

**Acceptance criteria:**

1. `PH4-AC-1` (from `P-AC-7`) A batch with a new group binds every member to one tracked identity and mints only one ID.
2. `PH4-AC-2` (from `P-AC-8`) When bound members share one identity, the remaining members are bound to it and nothing is minted.
3. `PH4-AC-3` (from `P-AC-8`) When members are bound to different identities, or a member has an unresolved proposed binding, the whole batch is rejected and the affected source keys are named.
4. `PH4-AC-4` (from `P-AC-11`) Batches without same-batch references behave as before.

## Repository Findings

**Repository basis:** Authority Service branch `dev` at `c9172c5`; Shape Shifter branch `dev` at `83499b23`. Planned 2026-12-04. The Authority Service has uncommitted proposal documents that do not affect this phase. Shape Shifter has the uncommitted Phase 1 task plan only.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/identity/models.py::ResolutionRequest` | Fields `entity_type`, `primary_signal`, `additional_signals`, `approved_aggregate_id`, with `extra="forbid"`. | Add the reference field here. An older service rejects the field with 422, so Shape Shifter must check a capability before sending it (Phase 6). |
| `src/identity/service.py::IdentityService.resolve_batch` | Within one transaction: takes the run lock, checks contracts, replays a stored result on the same fingerprint, then calls `resolve_identity` per request and `bind` once. Persists the result for replay. | Validate the references and pass them to `bind`. |
| `src/identity/service.py::_request_fingerprint` | Hashes `request.model_dump(mode="json")` for every request. | A new field with value `None` would change the fingerprint of every stored run, so a retried run after the upgrade would conflict. The fingerprint must leave the field out when it is `None`. |
| `src/identity/service.py::IdentityService.bind`, `_reuse_confirmed_bindings`, `_bind_single` | `_reuse_confirmed_bindings` raises `IdentityBindingConflict` for an unresolved proposed binding (naming the source identity UUID), and turns a stale `new` outcome into `matched` when a confirmed binding exists. `_bind_single` mints for `new` (if policy allows) and binds `matched` with a method from `_infer_method_from_match`. | Add a group step after `_reuse_confirmed_bindings`: compare the members' identities, then bind children after their parent is minted. |
| `src/identity/service.py::IdentityService.resolve_and_bind` | Second caller of `resolve_identity` and `bind`, without replay. | It must reject requests that use references, because it does not run the group step. |
| `src/identity/types.py::BindingMethod`, `schema/sql/identity/007_bindings.sql` | Methods include `manual`, which the database check constraint allows. `binding_repo.create` accepts `provenance`. | Children use `MANUAL`, with provenance naming the parent's source identity. |
| `src/api/identity_router.py::resolve`, `_require_supported_operation` | Maps `IdentityBatchConflict` and `IdentityBindingConflict` to 409. The operation check uses `bind_existing` when `approved_aggregate_id` is set, otherwise `allocate_new`, and returns 422. | Map invalid references to 422. A child is checked with its parent's operation. |
| `src/identity/policy.py::CAPABILITY_VERSION` (`"1.0"`), `EntityCapability`, `src/api/identity_router.py::CapabilitiesResponse` | Capabilities are listed per entity type, with a version. | Add a top-level `shared_identity_requests: bool` and bump the version to `"1.1"`, so Phase 6 can detect support. |
| `tests/identity/test_service.py`, `tests/identity/test_api.py`, `tests/identity/test_capabilities.py`, `tests/identity/test_service_integration.py` | Unit tests use mocked repositories. Integration tests need a live database and are skipped unless `SIMS_INTEGRATION_DB` is set. | Add unit and API tests, and integration tests for the database rules. |
| Shape Shifter `backend/app/models/sims.py::ResolutionRequest`, `CapabilitiesResponse`; `backend/tests/test_sims_client.py` | Client models mirror the service. The client does not check the capability version. | Add the optional field and the capability flag to the client models. |

## Scope

**In scope:**

- A request field `shares_identity_with` and its validation.
- Group binding in `bind`, called from `resolve_batch`.
- An unchanged fingerprint for requests without the field.
- A capability flag and version.
- The Shape Shifter client models.
- Tests and the identity README.

**Out of scope:**

- Sending references from the change request ingester (Phase 6).
- Groups in `resolve_and_bind`, which rejects references.
- Changes to the database schema, identity policy, or the binding-set lifecycle.
- Moving or correcting existing bindings.

**Affected components:** Authority Service identity models, service, router, policy and capabilities, tests, and `src/identity/README.md`. Shape Shifter SIMS client models and their test.

## Work Breakdown

### Area 1: Request Field, Validation And Fingerprint

**Objective:** The service accepts a valid reference, rejects an invalid one with 422, and fingerprints batches without references exactly as before.

**Affected code:** `src/identity/models.py`, `src/identity/service.py`, `src/api/identity_router.py`, `tests/identity/test_models.py`, `tests/identity/test_service.py`, `tests/identity/test_api.py`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Add the reference field.
  * **Target:** `src/identity/models.py::ResolutionRequest`.
  * **Current → required:** No reference → `shares_identity_with: int | None = Field(default=None, ge=0, ...)`. The value is the zero-based position, in the same batch, of the request whose identity this request shares.
  * **Validation:** `V-1`.
* [x] `T1.2` **Change:** Validate references across a batch.
  * **Target:** `src/identity/service.py`, new function `validate_shared_identity_references(requests) -> None` and new exception `InvalidSharedIdentityReference(ValueError)`.
  * **Implementation:** Raise when a reference:
    * is outside the batch, or points to the request itself;
    * points to a request that itself has a reference (two levels only);
    * points to a request with a different `entity_type`;
    * is on a request that also sets `approved_aggregate_id`.

    Each message names the request position and its `primary_signal.identity_value`.
  * **Validation:** `V-1`.
* [x] `T1.3` **Change:** Call the validation and map it to 422.
  * **Target:** `IdentityService.resolve_batch` (before the run lock); `IdentityService.resolve_and_bind` (reject any request whose `shares_identity_with` is not `None`, with `InvalidSharedIdentityReference`); `src/api/identity_router.py::resolve` (`except InvalidSharedIdentityReference` → 422).
  * **Implementation:** In `resolve`, run `_require_supported_operation` for a child using its parent's `approved_aggregate_id`, so the child needs the same operation as its parent.
  * **Validation:** `V-1`, `V-2`.
* [x] `T1.4` **Change:** Keep fingerprints of batches without references unchanged.
  * **Target:** `src/identity/service.py::_request_fingerprint`.
  * **Current → required:** Every field is hashed → the `shares_identity_with` key is dropped from a request's dump when its value is `None`.
  * **Validation:** `V-1`. A test computes the expected hash with the pre-change algorithm for a request without the field (a dump without the key), and asserts it equals `_request_fingerprint`.
* [x] `T1.5` **Change:** Add unit and API tests.
  * **Target:**
    * `tests/identity/test_models.py`: a negative position is rejected.
    * `tests/identity/test_service.py`, new class `TestSharedIdentityReferenceValidation`, one test per rejection rule in `T1.2`, plus the fingerprint test from `T1.4`, plus `resolve_and_bind` rejecting a reference.
    * `tests/identity/test_api.py`: `test_resolve_rejects_invalid_shared_identity_reference` (422), and `test_resolve_checks_child_operation_with_parent_operation` (422 when the parent's operation is unsupported).
  * **Validation:** `V-1`, `V-2`.

**Completion evidence:** `V-1` and `V-2` pass.

### Area 2: Group Binding

**Objective:** `bind` applies the proposal's three binding cases to each group within the existing transaction.

**Affected code:** `src/identity/service.py::IdentityService.resolve_batch`, `bind`, `_bind_single` (unchanged), new helper `_bind_shared_identity_groups`; `tests/identity/test_service.py`; `tests/identity/test_service_integration.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Pass references and keys to `bind`.
  * **Target:** `IdentityService.bind` signature, and `resolve_batch`.
  * **Current → required:** `bind(submission_uuid, outcomes, created_by, approved_aggregate_ids)` → add `shared_identity_refs: list[int | None] | None = None` and `source_keys: list[str] | None = None`, both the same length as `outcomes` (`ValueError` otherwise). `resolve_batch` passes each request's `shares_identity_with`, and its `primary_signal.identity_value` as the key. `resolve_and_bind` passes neither.
  * **Validation:** `V-1`.
* [x] `T2.2` **Change:** Compare each group's existing identities.
  * **Target:** new `IdentityService._bind_shared_identity_groups`, called in `bind` after `_reuse_confirmed_bindings` and before the binding set is created.
  * **Implementation:**
    1. A group is a parent position and the positions that refer to it.
    2. Collect the `tracked_identity_uuid` of the group's members whose outcome is `matched`. Unresolved proposed bindings have already raised `IdentityBindingConflict`: first in `resolve_identity`, which has the request and can add `primary_signal.identity_value` to its message, and otherwise in `_reuse_confirmed_bindings`, which adds the key when `source_keys` is given. Change both messages to include the key.
    3. More than one identity: raise `IdentityBindingConflict`, naming the entity type and every member's source key.
    4. Exactly one identity: set every member's outcome to `matched`, with that `tracked_identity_uuid` and its `aggregate_id`. Read the aggregate ID with `tracked_identity_repo.get`, as `_reuse_confirmed_bindings` does.
    5. None: leave the parent `new` and mark its children for binding after the parent.
  * **Validation:** `V-1`, `V-3`.
* [x] `T2.3` **Change:** Bind children to their parent's identity.
  * **Target:** the binding loop in `IdentityService.bind`.
  * **Current → required:** Every outcome is bound by `_bind_single` in order → parents and ungrouped outcomes are bound first. Then each child of a group without an existing identity is bound to its parent's `tracked_identity_uuid` with `BindingMethod.MANUAL` and provenance `{"shared_with_source_identity": "<parent source identity UUID>"}`. The child's outcome takes the parent's `outcome`, `tracked_identity_uuid` and `aggregate_id`.
  * **Implementation:**
    * Children of a group that already has an identity are bound like any `matched` outcome, but with `MANUAL` and the same provenance.
    * If the parent is not bound because policy blocks allocation, its children are not bound either, matching today's behavior for a blocked `new` outcome.
    * Outcomes keep request order in the result.
    * Auto-confirm is unchanged.
  * **Constraints:** Everything runs inside the existing `get_connection()` transaction, so a conflict rolls back all writes, including the allocator.
  * **Validation:** `V-1`, `V-3`.
* [x] `T2.4` **Change:** Add service unit tests.
  * **Target:** `tests/identity/test_service.py`, new class `TestSharedIdentityGroups`, using the mocked repositories of the existing `bind` tests:
    * new group: one `mint` call; children bound with `MANUAL` to the parent's tracked identity; children get the parent's outcome and aggregate ID;
    * one bound member: no `mint`; unbound members bound to that identity;
    * members bound to different identities: `IdentityBindingConflict` naming both keys, and no binding set created;
    * proposed binding on a member: `IdentityBindingConflict` whose message includes the key;
    * policy blocks allocation: neither parent nor children bound;
    * a batch without references: the same calls as before.
  * **Validation:** `V-1`.
* [x] `T2.5` **Change:** Add integration tests against the identity database.
  * **Target:** `tests/identity/test_service_integration.py`, new tests using the existing `disposable_service` and `scope_name` fixtures:
    * `test_shared_identity_group_mints_one_identity`;
    * `test_shared_identity_group_reuses_existing_identity`;
    * `test_shared_identity_group_with_different_identities_rolls_back`, which also checks that the allocator did not advance (follow `test_failed_batch_rolls_back_without_advancing_allocator`);
    * `test_shared_identity_group_replays_same_run`.
  * **Validation:** `V-3`.

**Completion evidence:** `V-1` and `V-3` pass.

### Area 3: Capability, Client Models And Documentation

**Objective:** Callers can detect support. Shape Shifter's client can send the field, and the identity README describes it.

**Affected code:** `src/identity/policy.py::CAPABILITY_VERSION`, `src/api/identity_router.py::CapabilitiesResponse` and `get_capabilities`, `tests/identity/test_capabilities.py`, `src/identity/README.md`. Shape Shifter: `backend/app/models/sims.py`, `backend/tests/test_sims_client.py`.

**Dependencies:** Areas 1 and 2.

**Tasks:**

* [x] `T3.1` **Change:** Publish the capability.
  * **Target:** `CAPABILITY_VERSION` → `"1.1"`; `CapabilitiesResponse` gains `shared_identity_requests: bool`, set to `True` by `get_capabilities`.
  * **Validation:** `V-4`, by updating `test_capability_endpoint_returns_versioned_list` for the version and the flag.
* [x] `T3.2` **Change:** Update the Shape Shifter client models.
  * **Target:** Shape Shifter `backend/app/models/sims.py::ResolutionRequest` gains `shares_identity_with: int | None = Field(default=None, ge=0, ...)`; `CapabilitiesResponse` gains `shared_identity_requests: bool = False`.
  * **Constraints:** Requests without the field must serialize as today. `SimsClient.resolve` sends `request.model_dump(mode="json")`, which would include `shares_identity_with: null`, and an older service rejects that key under `extra="forbid"`. Drop the key from the serialized request when its value is `None`, for example with a model serializer on `ResolutionRequest`, and leave other fields unchanged.
  * **Validation:** `V-5`. In `backend/tests/test_sims_client.py`, add `test_resolve_request_without_shared_identity_omits_field` (the serialized request has no `shares_identity_with` key) and `test_capabilities_default_shared_identity_requests_false` (a response without the flag parses as `False`).
* [x] `T3.3` **Change:** Document the field.
  * **Target:** `src/identity/README.md`, next to the existing `approved_aggregate_id` description.
  * **Implementation:** Describe the field, the validation rules, the three binding cases, the `manual` method and provenance for children, and the capability flag.
  * **Validation:** `V-6`.

**Completion evidence:** `V-4` to `V-6` pass.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH4-AC-1` | `T1.1` to `T1.3`, `T2.1` to `T2.5` | `V-1`, `V-3` | One `mint` and one tracked identity for a new group in unit and database tests |
| `PH4-AC-2` | `T2.2`, `T2.4`, `T2.5` | `V-1`, `V-3` | No `mint`; remaining members bound to the shared identity |
| `PH4-AC-3` | `T2.2`, `T2.4`, `T2.5` | `V-1`, `V-3` | 409 with all affected keys; rollback, including the allocator, in the database test |
| `PH4-AC-4` | `T1.4`, `T2.4`, `T3.2` | `V-1`, `V-2`, `V-5`, `V-7` | Unchanged fingerprint and calls; existing suites pass; client omits the field |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline | Execution result |
|---|---|---|---|---|---|---|
| `V-1` | Identity unit tests (Authority Service) | `uv run pytest tests/identity/test_models.py tests/identity/test_service.py` | `PH4-AC-1` to `PH4-AC-4` | All pass, including the new tests | Pass, as part of `V-7` | Pass on 2026-12-04 at Authority Service `4486eff`: included in the `V-7` run |
| `V-2` | Identity API tests (Authority Service) | `uv run pytest tests/identity/test_api.py` | `PH4-AC-4`, validation errors | All pass | Pass, as part of `V-7` | Pass on 2026-12-04 at `4486eff`: included in the `V-7` run |
| `V-3` | Identity database tests (Authority Service) | `SIMS_INTEGRATION_DB=1 uv run pytest -m identity -m integration tests/identity/test_service_integration.py`, against a database with `schema/sql/identity/*.sql` applied, as the file's docstring describes | `PH4-AC-1` to `PH4-AC-3` | All pass | Not run: `SIMS_INTEGRATION_DB` is not set in the planning environment | Pass on 2026-12-04 at `4486eff`: 37 passed, 1 skipped. The skip is the `sample_group` test, because the helper cannot initialize that allocator. Run as `SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q -rs tests/identity/test_service_integration.py` after initializing the `sample`, `dataset` and `analysis_entity` allocators; `site` was already initialized |
| `V-4` | Capability tests (Authority Service) | `uv run pytest tests/identity/test_capabilities.py` | Capability flag | All pass | Pass, as part of `V-7` | Pass on 2026-12-04 at `4486eff`: included in the `V-7` run |
| `V-5` | SIMS client tests (Shape Shifter) | `uv run pytest backend/tests/test_sims_client.py` | `PH4-AC-4` | All pass | Pass: 3 passed | Pass on 2026-12-04: 6 passed |
| `V-6` | README review | Read `src/identity/README.md` and compare it with `T2.2` and `T2.3` | Documentation | The field and all three binding cases are described | Not run: no change yet | Pass: reviewed; documents validation, all binding cases, child method/provenance, and capability |
| `V-7` | Identity regression (Authority Service) | `uv run pytest tests/identity` | `PH4-AC-4` | No regressions | Pass: 247 passed, 45 skipped (database tests) | Pass on 2026-12-04 at `4486eff`: 278 passed, 50 skipped (database tests) |
| `V-8` | Lint and format | Authority Service: `make tidy` and `make lint`. Shape Shifter: `make tidy` and `make lint-changed` | All areas | No new findings | Not run: no changes yet | Pass on 2026-12-04, checked without the make targets, which rewrite files. Authority Service, on the branch of pull request #89: Black, isort, Ruff and Pylint pass. Shape Shifter: Black, isort and Pylint pass for the two Phase 4 files |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Request field | `src/identity/models.py::ResolutionRequest` | `T1.1` | `V-1` |
| Reference validation | `src/identity/service.py::validate_shared_identity_references` `NEW`, `InvalidSharedIdentityReference` `NEW` | `T1.2`, `T1.3` | `V-1`, `V-2` |
| Fingerprint compatibility | `src/identity/service.py::_request_fingerprint` | `T1.4` | `V-1` |
| Group binding | `src/identity/service.py::IdentityService.bind`, `_bind_shared_identity_groups` `NEW`, `resolve_batch` | `T2.1` to `T2.3` | `V-1`, `V-3` |
| Tests | `tests/identity/test_models.py`, `test_service.py`, `test_api.py`, `test_service_integration.py`, `test_capabilities.py` | `T1.5`, `T2.4`, `T2.5`, `T3.1` | `V-1` to `V-4` |
| Capability | `src/identity/policy.py::CAPABILITY_VERSION`, `src/api/identity_router.py::CapabilitiesResponse` | `T3.1` | `V-4` |
| Client models | Shape Shifter `backend/app/models/sims.py`, `backend/tests/test_sims_client.py` | `T3.2` | `V-5` |
| Documentation | `src/identity/README.md` | `T3.3` | `V-6` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | `T1.1`–`T1.5`; `V-1` and `V-2` passed |
| Area 2 | Done | Area 1 | `T2.1`–`T2.5`; `V-1` and `V-3` passed |
| Area 3 | Done | Areas 1, 2 | `T3.1`–`T3.3`; `V-4`–`V-6` passed |

**Acceptance-criteria evidence**

| Criterion | Implementation | Validation evidence | Current status |
|---|---|---|---|
| `PH4-AC-1` | Implemented | `V-1` and `V-3` passed | Met |
| `PH4-AC-2` | Implemented | `V-1` and `V-3` passed | Met |
| `PH4-AC-3` | Implemented | `V-1`, `V-2` and `V-3` passed | Met |
| `PH4-AC-4` | Implemented | `V-1`, `V-2`, `V-3`, `V-5` and `V-7` passed | Met |

## Execution Record

**Merged:** Authority Service pull request #82 and Shape Shifter pull request #889. Both repositories have promoted the changes to `staging`.

**Follow-up changes in the Authority Service, after #82:**

- #85: requests without `shares_identity_with` that resolve to one source identity, including parents of different groups, are handled as one group. SIMS allocates at most one identity for them, and the binding set holds one binding per source identity. This goes beyond `T2.2` and `T2.3`. Phase 6 must not assume one binding per request.
- #86: invalid-reference errors from `resolve_and_bind` name the source key.
- #87: guards for typed test fixtures.

**Disposable database helper:** `scripts/verify_sims_identity_candidates.sh` waited for process 1 in the container to be `postgres`. That never happens when the container uses the host PID namespace, so `start` failed. The check now runs `pg_isready` over TCP (Authority Service pull request #89, merged into `dev` on 2026-12-04).

**Deployment check:** On 2026-12-04, `GET http://127.0.0.1:8024/identity/capabilities` on `humlabsead.srv.its.umu.se` returned version `1.1` and `shared_identity_requests: true`. The instance runs under the `authority-service.sead.se` account. Its `authority` schema is empty and not yet used in production, so it serves as the test environment for now. The `test-authority-service.sead.se` instance is not set up.

## Definition Of Done

* [x] `PH4-AC-1` to `PH4-AC-4` have passing evidence, including the database tests (`V-3`).
* [x] All tasks and deliverables are complete.
* [x] `V-7` and `V-8` pass in both repositories.
* [x] Batches without references replay stored runs from before the change (`T1.4`). Shown by the `T1.4` fingerprint test and the replay tests in `V-3`; no replay across the two service versions was run.
* [x] The Authority Service change is merged and deployed to a test environment that Phase 6 can use. See the deployment check in the execution record.
* [x] The phase plan's Phase 4 status is updated.
* [x] If repository state conflicts with this plan, stop and report the evidence instead of changing the design. No conflict was found.

## Risks And Open Questions

- **Older services reject the field.** `ResolutionRequest` forbids unknown fields, so a Shape Shifter build that sends `shares_identity_with` to an older service gets 422. Phase 6 must check `shared_identity_requests` in the capabilities before sending references, and the client must omit the field when it is `None` (`T3.2`).
- **Stored replay records.** Fingerprints change for any batch whose dump gains a key, so `T1.4` is required. A run stored before the change must replay unchanged afterwards.
- **Binding method.** Children are recorded as `manual`, because a reviewer grouped them. A separate method value would need a schema change and was not chosen.
- **Changelog:** resolved. `semantic-release` generates the Authority Service `CHANGELOG.md`, so no manual entry is needed.
