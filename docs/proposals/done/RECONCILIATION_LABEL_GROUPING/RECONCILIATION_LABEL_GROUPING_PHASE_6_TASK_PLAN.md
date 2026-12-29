# Reconciliation Label Grouping — Phase 6 Task Plan: Groups In The Change Request

## Phase Summary

**Goal:** A New group produces one inserted SEAD row, and every label's source key is bound to its ID in SIMS. Children of an accepted parent are bound in SIMS to the parent's target ID.

**Readiness:** Validated. The phase plan's condition is met: Phase 4 is merged and deployed, and the instance under the `authority-service.sead.se` account reports `shared_identity_requests: true` (see the [Phase 4 execution record](RECONCILIATION_LABEL_GROUPING_PHASE_4_TASK_PLAN.md#execution-record)). Phase 5 is merged (pull request #905). No open decision changes the implementation. Releasing New groups for `feature_type` also depends on [Allow The Change Request To Insert New Classifier Rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md), which the phase plan does not list; see Risks. That dependency affects release, not this implementation or its validation.

**Sources:** [proposal](RECONCILIATION_LABEL_GROUPING.md#id-allocation), [phase plan, Phase 6](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-6-groups-in-the-change-request), and the task plans for [Phase 2](RECONCILIATION_LABEL_GROUPING_PHASE_2_TASK_PLAN.md) (curated values and the unique-set check), [Phase 3](RECONCILIATION_LABEL_GROUPING_PHASE_3_TASK_PLAN.md) (insert or reference after a matched SIMS outcome), [Phase 4](RECONCILIATION_LABEL_GROUPING_PHASE_4_TASK_PLAN.md) (`shares_identity_with`) and [Phase 5](RECONCILIATION_LABEL_GROUPING_PHASE_5_TASK_PLAN.md) (catalog `groups` and sidecar `aliases`). Source criteria: `P-AC-3`, `P-AC-6` to `P-AC-11`.

**Constraints and dependencies:**

- Reuse the existing foreign-key projection. Do not add foreign-key handling for children.
- Normalized tables keep one row per label. Core (`src/`) does not change.
- Every source key goes to SIMS in the one existing resolve batch. Children of a New parent use `shares_identity_with`; children of an accepted parent use `approved_aggregate_id`, as accepted links do today.
- Send `shares_identity_with` only after the capability check confirms `shared_identity_requests`. An older SIMS rejects the field with HTTP 422.
- Do not assume one SIMS binding per request. Authority Service #85 can merge requests that resolve to one source identity. The response still has one outcome per request, in request order.
- Projects without aliases or grouped links produce the same SIMS requests and change request as before (`P-AC-11`).
- `src/` must not import `backend.*`. The ingester imports only `src/` interfaces and the backend ingester protocol and registry.
- If verified repository state conflicts with this plan, stop and report the evidence. Do not choose a different design.

**Acceptance criteria:**

1. [x] `PH6-AC-1` (from `P-AC-6`) A New group produces exactly one inserted target row, and foreign keys from all its labels refer to that row.
2. [x] `PH6-AC-2` (from `P-AC-7`) SIMS binds every source key of a New group to one tracked identity, and only one ID is minted.
3. [x] `PH6-AC-3` (from `P-AC-3`) Children of an accepted parent are bound in SIMS to the parent's target ID.
4. [x] `PH6-AC-4` (from `P-AC-8`) A binding conflict between group members rejects the submission and names the affected keys.
5. [x] `PH6-AC-5` (from `P-AC-9`) Repeating a group's submission before and after deployment follows the Phase 3 rules for the group's one row.
6. [x] `PH6-AC-6` (from `P-AC-10`) A child whose parent is absent or unapproved blocks the submission and names the keys.
7. [x] `PH6-AC-7` (from `P-AC-11`) Projects without groups produce the same change request as before.

## Repository Findings

**Repository basis:** Shape Shifter `dev` at `5d39b7d0`, clean working tree, planned 2026-12-05. Authority Service `dev` at `659296c`, read only. The Graphify graph was current. Its results were checked against source.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/reconciliation/mapping_model.py::{Alias,EntityMapping.aliases,MappingCatalog.committed_aliases_by_entity}` | Phase 5 stores `aliases[child_key] = Alias(parent_key, owner, committed_at)`. A key cannot be an alias and also have a link or approval. `committed_aliases_by_entity` returns committed aliases. | The backend reads aliases with `committed_aliases_by_entity`. Core needs no change. |
| `backend/app/services/reconciliation/service.py::{_plan_group_export,_export_to_mapping_locked}` | A child of an accepted parent is exported as a `Link` with `source=RECONCILIATION`, the specification's `owner`, the parent's `target_id` and `verified_at` set. A child of a New parent is exported as an alias. | Accepted children reach the ingester as ordinary reconciliation links. |
| `backend/app/services/project_ingester_service.py::ProjectIngesterService._attach_local_only_approvals` | Verifies each reconciliation link by reading `resolution_set.get(encoded_key)` and requiring an `ACCEPTED` decision with the same target ID. A group child has no decision entry (`src/reconciliation/model.py::EntityResolutionSet`), so its link is skipped. Aliases are not read. An entity is processed only when it has committed links or approvals. | **Gap for `PH6-AC-3`:** a child of an accepted parent is referenced but never sent to SIMS. `docs/other/RECONCILIATION_GUIDE.md` (section 3.6) documents this. Verify a child link through `resolution_set.parent_of(key)` (`T1.2`). Add alias verification and include entities that have only aliases. |
| `ingesters/sead_change_request/preparation.py::_verified_reconciliation_link_targets`; `orchestration.py::orchestrate_identity_assignments` (`REFERENCE_EXISTING` branch) | A verified link on a row planned `REFERENCE_EXISTING` becomes a `SimsResolveItem` with `approved_aggregate_id`. Unverified links are referenced without SIMS work. | Once `T1.2` verifies child links, accepted children are bound through the existing path. Orchestration needs no change for them. |
| `ingesters/sead_change_request/contracts.py::TrustedProjectContext`; `input_resolution.py::{_resolve_trusted_project_context,_resolve_verified_reconciliation_links,_require_reconciliation_link_key_columns}`; `preparation.py::ResolvedInputs` | The trusted context holds approvals, verified approval owners and verified link target IDs. It accepts a typed object and a plain `dict`. `ResolvedInputs` copies approvals and key columns from it. | Add `verified_local_only_aliases` (child key → parent key) to both input paths, and `local_only_aliases` to `ResolvedInputs`. Follow the verified-links validation pattern. |
| `ingesters/sead_change_request/planning.py::plan_table` | A reconciled row without a public ID is planned `ALLOCATE` only when its encoded key has an approval and `reconciliation` is `reconcile-exact` or `reconcile-fuzzy`. Otherwise it is `BLOCK_RECONCILIATION`, with a reason in `blocked_row_reasons`. | A child of a New parent has no approval, so today it is blocked. Plan it with a new action that names its parent row (`T2.1`). Block it, naming both keys, when the parent is absent or unapproved (`PH6-AC-6`). |
| `ingesters/sead_change_request/contracts.py::{PlannedRowAction,PlannedTable,IdentityWorkPlan}`; `identity_work.py::build_identity_work_plan`; `result_builders.py::summarize_identity_work` | Each action maps to one `IdentityWorkPlan` dict keyed by entity. A second action that wrote into `allocation_rows` would overwrite the parent rows of the same entity. Only `identity_work.py`, `capability_preflight.py`, `orchestration.py` and `contracts.py::classify_submission_outcomes` match on `ALLOCATE`. | Add `PlannedRowAction.SHARE_PARENT_IDENTITY` with its own `group_child_rows` queue, rather than reusing `ALLOCATE`. |
| `ingesters/sead_change_request/contracts.py::SimsResolveItem`; `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch`; `backend/app/models/sims.py::{ResolutionRequest.shares_identity_with,CapabilitiesResponse.shared_identity_requests}` | Phase 4 added the client field. It is omitted from the JSON when `None`. The adapter builds `ResolutionRequest` without it. A SIMS HTTP error becomes `{"error": "SIMS rejected the batch (HTTP <status>): <body>"}`. | Add `shares_identity_with` to `SimsResolveItem` and pass it through (`T3.1`). The Authority Service conflict message names the source keys, so the existing error path covers `PH6-AC-4`. |
| `ingesters/sead_change_request/orchestration.py::orchestrate_identity_assignments` | Builds `sims_items` and `sims_targets` in one pass, sends one batch, then assigns each outcome in order: `approved_aggregate_id` rows become `RECONCILED_CLASSIFIER`; `ALLOCATE` rows follow the Phase 3 rule (`NEWLY_ALLOCATED_ENTITY`, or `EXISTING_ENTITY` after a matched outcome whose ID exists). All SIMS rows are added to `sims_assigned_rows` for the binding-set check. | Add children after the loop, so their parent positions are known. Assign each child after its parent, from the parent's assignment (`T3.2`). |
| Authority Service `src/identity/service.py::{validate_shared_identity_references,IdentityService._bind_shared_identity_groups}`; `src/api/identity_router.py::resolve` | A reference must point inside the batch, not to itself, to a request without its own reference, with the same `entity_type`, and the referring request must not set `approved_aggregate_id`. Invalid references are rejected with 422; conflicts between members' identities with 409. Children take the parent's outcome, tracked identity and aggregate ID. A child is checked with its parent's operation (`allocate_new`). | Children copy nothing but the reference. Apply the Phase 3 decision to the parent only. A child follows the parent's assignment. |
| `ingesters/sead_change_request/capability_preflight.py::{preflight_capabilities,has_sims_identity_operations,_required_sims_operations,CapabilitiesSource}` | Checks `allocate_new` for `ALLOCATE` rows and `bind_existing` for verified links. Reads only `version` and `entities`. | Require `allocate_new` and the top-level `shared_identity_requests` flag for `SHARE_PARENT_IDENTITY` rows. Read the flag with `getattr(..., False)`, so older capability objects fail closed (`T2.2`). |
| `ingesters/sead_change_request/target_projection.py::_build_remote_id_mapping`; `package_builder.py::{INSERTABLE_ROW_STATES,REFERENCE_ROW_STATES}`; `staging_eligibility.py::KNOWN_ROOT_STATES` | Foreign keys are projected from every row's resolved target ID, whatever its state. `EXISTING_ENTITY` rows are not inserted and their IDs are available to dependants, including in staging. | A child in `EXISTING_ENTITY` with the parent's ID gives dependants the shared ID without a projection change (`PH6-AC-1`). |
| `ingesters/sead_change_request/collision_checks.py::{check_projected_collisions,_check_approved_new_unique_sets}`; `package_builder.py::_apply_local_only_curation` | Target-ID collisions are checked only for inserted states. The Phase 2 unique-set check runs only for inserted rows whose key has an approval. Curated values apply only to rows with an approval. | Only the parent is inserted, checked and curated. A group whose curated parent matches an existing SEAD row is blocked by the existing check. No collision-check change is needed. |
| `ingesters/sead_change_request/contracts.py::classify_submission_outcomes` | Counts `ALLOCATE` rows in `EXISTING_ENTITY` as "New rows that reference existing SEAD rows". | Children use a different planned action, so they are not miscounted. Add a separate summary line for them (`T3.3`). |
| `ingesters/sead_change_request/ingester.py::{SeadChangeRequestIngester._prepare_resolved_inputs,_local_only_approval_errors}` | Passes approved keys to `plan_bundle`. The approval check already reports a parent approval with no current source row. | Pass the alias map to `plan_bundle`. Planning reports blocked children, so no separate alias check is needed in the ingester. |
| Authority Service `config/identity_policy.yml` | Every classifier (`feature_type`, `method`, `data_type`, `unit`, `taxa_tree_master`) has `allocate_new: false`. `feature_type` has `auto_confirm: false`. | Against a SIMS with this policy, capability preflight blocks every New classifier row, grouped or not. The end-to-end check (`V-12`) uses a local Authority Service with a test policy. See Risks. |
| Authority Service `scripts/verify_sims_identity_candidates.sh` (`setup`, `bootstrap`, `sql`, `credentials`); `src/identity/policy.py::_resolve_policy_path` (`IDENTITY_POLICY_FILE`); `src/configuration/setup.py` (`CONFIG_FILE`); `src/identity/contracts.py::ContractRegistrationPolicy` (`identity.contract_registration.callers`) | A disposable database holds a SEAD copy plus the identity schema. `bootstrap` creates allocators for `site`, `sample` and `dataset` only. The policy file and the config file can be replaced through environment variables. Contract registration needs a configured caller with a token and scope prefixes. | `V-12` can run without touching a shared instance. It needs a `feature_type` allocator row and a caller entry, set up as described there. |
| `backend/tests/ingesters/test_sead_change_request_submission_sims_integration.py` | An opt-in `@pytest.mark.integration` test that skips unless `SEAD_DISPOSABLE_POSTGRES_*` variables point to a loopback database. | `T4.2` follows this pattern and also requires a local SIMS URL. |
| `docs/other/RECONCILIATION_GUIDE.md` §3.6 ("Change requests do not bind grouped labels yet", "New groups cannot be submitted in a change request yet"); `frontend/src/components/reconciliation/reconciliationHelp.ts` (`quickTips`) | User documentation states the limits that this phase removes. No frontend test asserts the help text. | Update both (`T5.2`). |

## Scope

**In scope:**

- Carrying verified aliases, and verified links for children of accepted parents, from the mapping sidecar into the ingester's inputs.
- Planning children of New parents, and blocking children whose parent is absent, unapproved or already has a public ID.
- The capability check for shared identity requests.
- One SIMS batch with `shares_identity_with` from each child to its parent, and child rows resolved to the parent's ID.
- Phase 2 uniqueness and Phase 3 insert-or-reference applied to the group's one row.
- Ingester tests with stubs, one opt-in end-to-end test against a local Authority Service, the ingester README, the reconciliation guide and in-app help.

**Out of scope:**

- Changes to the Authority Service, its identity policy, or the deployed instance. Enabling `allocate_new` for classifiers belongs to [Allow The Change Request To Insert New Classifier Rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md).
- Reconciliation, export, catalog and sidecar formats (Phase 5).
- Correcting bindings that are already established, and grouping across specifications.
- Database-sequence entities, which do not use SIMS.
- Frontend behavior other than the help text.

**Affected components:** `backend/app/services/project_ingester_service.py`, `backend/app/services/ingester_runtime.py`, the change request ingester (`contracts.py`, `input_resolution.py`, `preparation.py`, `planning.py`, `identity_work.py`, `result_builders.py`, `capability_preflight.py`, `orchestration.py`, `ingester.py`, `README.md`), their tests, `docs/other/RECONCILIATION_GUIDE.md`, and `frontend/src/components/reconciliation/reconciliationHelp.ts`. No API route, API model, target model or file format changes.

## Work Breakdown

### Area 1: Carry Groups Into The Change Request Inputs

**Objective:** The ingester receives verified aliases, and the verified links of children under an accepted parent, through the trusted project context.

**Affected code:** `backend/app/services/project_ingester_service.py::ProjectIngesterService._attach_local_only_approvals`; `ingesters/sead_change_request/contracts.py::TrustedProjectContext`; `ingesters/sead_change_request/input_resolution.py::{_resolve_trusted_project_context,resolve_inputs,_resolve_verified_local_only_aliases (NEW)}`; `ingesters/sead_change_request/preparation.py::ResolvedInputs`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Add verified aliases to the trusted context and resolved inputs.
  * **Target:** `TrustedProjectContext.verified_local_only_aliases: dict[str, dict[str, str]]` (`NEW`, default empty; entity → child key → parent key). `ResolvedInputs.local_only_aliases: dict[str, dict[str, str]]` (`NEW`, default empty). `input_resolution.py::_resolve_verified_local_only_aliases(raw) -> dict[str, dict[str, str]]` (`NEW`).
  * **Current → required:** No alias data reaches the ingester → both trusted-context paths (typed object and `dict`) validate and keep the map, and `resolve_inputs` copies it into `ResolvedInputs.local_only_aliases`.
  * **Implementation:** Follow `_resolve_verified_reconciliation_links`: reject a non-mapping value, blank entity names, blank keys, a non-string parent key, and a child equal to its parent, each with `ReconciliationApprovalError` naming the entity and key. Drop empty entity maps. Apply `_require_reconciliation_link_key_columns` to the alias map as well. Require `mapping_project_name == project_name` when any alias exists, with the same message pattern as for verified links. Document the field in the `TrustedProjectContext` docstring.
  * **Constraints:** A context without the field resolves exactly as today.
  * **Validation:** `V-2`.
* [x] `T1.2` **Change:** Verify aliases and accepted child links in the backend.
  * **Target:** `ProjectIngesterService._attach_local_only_approvals`.
  * **Current → required:**
    * An entity is processed only when it has committed links or approvals → also when it has committed aliases (`mapping_catalog.committed_aliases_by_entity`).
    * A child link is never verified → a link whose key has no decision entry is verified when `resolution_set.parent_of(key)` returns a parent whose decision is `ACCEPTED` with the link's target ID.
    * Aliases are ignored → each committed alias is verified and added to `verified_local_only_aliases`.
  * **Implementation:** Load the reconciliation catalog when any alias exists, as for approvals. For each committed alias:
    1. `alias.owner.entity_name` must equal the entity, and the owner's specification must exist.
    2. `resolution_set.parent_of(child_key)` must equal `alias.parent_key`.
    3. The parent's decision must be `LOCAL_ONLY`.

    On any failure, collect one message per alias, naming the entity, the child key and the parent key, and ending "re-export the reconciliation group before submitting". Raise one `ProjectIngesterConfigurationError` with all messages, as approvals do. Do not require a committed approval for the parent here: planning blocks that case and names the keys (`T2.1`). Pass `verified_local_only_aliases` to `replace(trusted_context, ...)`.
  * **Constraints:** Keep every existing approval and link check unchanged. Links of keys that are neither decided nor grouped stay unverified, as today.
  * **Validation:** `V-3`.
* [x] `T1.3` **Change:** Add tests.
  * **Target:**
    * `backend/tests/services/test_project_ingester_service.py`, following `test_attach_local_only_approvals_rejects_stale_curated_values`. Use a catalog whose `feature_type` specification has a New parent `P` with child `C`, and an accepted parent `A` (target 42) with child `D`, plus a sidecar with `P`'s committed approval, a committed alias `C → P`, and committed links for `A` and `D` to 42. New tests:
      * `test_attach_local_only_approvals_verifies_group_aliases`: `verified_local_only_aliases == {"feature_type": {C: P}}`.
      * `test_attach_local_only_approvals_verifies_child_links_of_accepted_parent`: `verified_reconciliation_links["feature_type"]` contains `D: 42`.
      * `test_attach_local_only_approvals_rejects_alias_whose_group_changed`: the catalog no longer groups `C` under `P` → `ProjectIngesterConfigurationError` naming `C` and `P`.
      * `test_attach_local_only_approvals_rejects_alias_under_non_new_parent`: `P` is accepted in the catalog → error naming both keys.
      * `test_attach_local_only_approvals_skips_child_link_with_different_target`: `D`'s link points to 43 → `D` is not verified.
    * `backend/tests/ingesters/test_sead_change_request_input_resolution.py`: typed and `dict` contexts keep the alias map; invalid shapes are rejected; aliases without matching key columns, and aliases with a different mapping project, are rejected.
  * **Validation:** `V-2`, `V-3`.

**Completion evidence:** `V-2` and `V-3` pass, and existing tests in both files pass unchanged.

### Area 2: Plan Group Children And Check SIMS Support

**Objective:** Each child of an approved New parent is planned to share its parent row's identity. Children with an absent or unapproved parent are blocked with both keys named, and the capability check requires `shared_identity_requests`.

**Affected code:** `ingesters/sead_change_request/contracts.py::{PlannedRowAction,PlannedTable,IdentityWorkPlan}`; `planning.py::{plan_table,plan_bundle}`; `identity_work.py::build_identity_work_plan`; `result_builders.py::summarize_identity_work`; `ingester.py::SeadChangeRequestIngester._prepare_resolved_inputs`; `capability_preflight.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Plan children of New parents.
  * **Target:** `PlannedRowAction.SHARE_PARENT_IDENTITY = "share_parent_identity"` (`NEW`); `PlannedTable.group_parent_rows: dict[object, object]` (`NEW`, child row index → parent row index, default empty); `plan_table(..., alias_parent_keys: dict[str, str] | None = None)`; `plan_bundle(..., alias_parent_keys_by_entity: dict[str, dict[str, str]] | None = None)`; `SeadChangeRequestIngester._prepare_resolved_inputs` passes `inputs.local_only_aliases`.
  * **Current → required:** A child of a New parent has no approval and is planned `BLOCK_RECONCILIATION` with the generic reason → it is planned `SHARE_PARENT_IDENTITY` when its parent row is planned `ALLOCATE`.
  * **Implementation:** In the reconciled branch of `plan_table`, compute each row's encoded key first, then plan:
    1. A row whose key is not in `alias_parent_keys` keeps today's rules.
    2. A child row without a public ID:
       * `SHARE_PARENT_IDENTITY` with `group_parent_rows[row] = parent_row` when exactly one row has the parent key and that row is planned `ALLOCATE`;
       * otherwise `BLOCK_RECONCILIATION`, with one of these reasons:
         * `Grouped row '<child>' cannot be submitted: its parent '<parent>' has no current source row`;
         * `... its parent '<parent>' matches more than one source row`;
         * `... its parent '<parent>' has no committed New approval`;
         * `... its parent '<parent>' is not planned for a new ID` (for example, the parent has a public ID or its reconciliation mode does not allow allocation).
    3. A child row with a public ID: `BLOCK_RECONCILIATION` with reason `Grouped row '<child>' has its own public ID but is grouped under New parent '<parent>'`.

    The reasons reach the validation errors through the existing `BLOCK_RECONCILIATION` path in `orchestration.py`.
  * **Constraints:** With no aliases, `plan_table` returns the same actions, reasons and diagnostics as today. Tracked, derived and database-sequence entities are unchanged.
  * **Validation:** `V-1`.
* [x] `T2.2` **Change:** Give children their own work queue and summary count.
  * **Target:** `IdentityWorkPlan.group_child_rows` and `total_group_child_rows` (`NEW`); `build_identity_work_plan`; `summarize_identity_work`, which appends `, <n> group_child` to the queue line only when `n > 0`.
  * **Constraints:** The summary line is unchanged when there are no children.
  * **Validation:** `V-1`.
* [x] `T2.3` **Change:** Require shared identity support for children.
  * **Target:** `capability_preflight.py::{_required_sims_operations,preflight_capabilities,has_sims_identity_operations}`; `CapabilitiesSource` docstring.
  * **Current → required:** `SHARE_PARENT_IDENTITY` rows require nothing → they require `allocate_new` and the top-level flag. When `getattr(capabilities, "shared_identity_requests", False)` is not `True`, add `SIMS does not support shared identity requests ('shared_identity_requests'); grouped New rows of '<entity>' cannot be submitted`.
  * **Validation:** `V-4`.
* [x] `T2.4` **Change:** Add planning and preflight tests.
  * **Target:**
    * `backend/tests/ingesters/test_sead_change_request_planning.py`, new class `TestGroupChildPlanning`. Use a `feature_type`-like spec with `reconciliation="reconcile-exact"`, key column `feature_type_name`, rows `P`, `C1` and `C2`, an approval for `P`, and aliases `C1 → P`, `C2 → P`. Cases:
      * children planned `SHARE_PARENT_IDENTITY`, and `group_parent_rows` points to `P`'s row;
      * parent row missing;
      * parent without approval;
      * parent with a public ID;
      * child with a public ID;
      * parent key repeated in two rows.

      Each blocked case asserts the exact reason naming both keys. A no-alias case shows planning is unchanged.
    * `backend/tests/ingesters/test_sead_change_request_identity_work.py`: children land in `group_child_rows` without replacing the parent in `allocation_rows`.
    * `backend/tests/ingesters/test_sead_change_request_preflight.py`: a child row with `shared_identity_requests=True` passes; with the flag `False` or absent it is blocked with the message above; with `allocate_new=False` it is blocked for `allocate_new`.
  * **Validation:** `V-1`, `V-4`.

**Completion evidence:** `V-1` and `V-4` pass, and existing planning and preflight tests pass unchanged.

### Area 3: Send Shared Identity References And Resolve Children

**Objective:** Children go into the same SIMS batch with a reference to their parent's request, and each child resolves to its parent's target ID without being inserted.

**Affected code:** `ingesters/sead_change_request/contracts.py::{SimsResolveItem,classify_submission_outcomes}`; `backend/app/services/ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch`; `ingesters/sead_change_request/orchestration.py::orchestrate_identity_assignments`.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Pass the reference to SIMS.
  * **Target:** `SimsResolveItem.shares_identity_with: int | None = None` (`NEW`); `SeadChangeRequestSimsAdapter.resolve_batch` sets `ResolutionRequest(..., shares_identity_with=item.shares_identity_with)`.
  * **Constraints:** Items without a reference serialize as today, because the client model omits `None`.
  * **Validation:** `V-5`.
* [x] `T3.2` **Change:** Add children to the batch and assign them after their parent.
  * **Target:** `orchestrate_identity_assignments`.
  * **Current → required:** `SHARE_PARENT_IDENTITY` rows are not handled → they are sent with a reference and resolved to the parent's ID.
  * **Implementation:**
    1. In the main loop, collect `SHARE_PARENT_IDENTITY` rows in a list and continue. If `sims_client` is `None`, or `sequence_reservation_failed` is set, assign `BLOCKED_UNRESOLVED` with the same notes as for `ALLOCATE`.
    2. After the loop, map `(entity_name, row_index)` to its position in `sims_targets`. For each child, find the position of `(entity_name, planned_table.group_parent_rows[row_index])`.
       * No position (the parent was not sent): assign `BLOCKED_UNRESOLVED` with `Grouped row '<row>' of '<entity>' was not sent to SIMS because its parent row '<parent row>' was not sent`.
       * Otherwise append `SimsResolveItem(entity_name, row_payload, approved_aggregate_id=None, shares_identity_with=<parent position>)` and its target.
    3. In the outcome loop, handle an item with `shares_identity_with` after the existing branches. Children are processed after parents, because they come later in the batch. Read the parent's assignment:
       * parent assignment is `NEWLY_ALLOCATED_ENTITY` or `EXISTING_ENTITY`, and the child outcome's `target_id` equals the parent's: assign `EXISTING_ENTITY` with that target ID and no note;
       * parent assignment is anything else: assign `BLOCKED_UNRESOLVED` with `Grouped row '<row>' of '<entity>' is blocked because its parent row '<parent row>' is blocked`;
       * different or missing target ID: assign `BLOCKED_UNRESOLVED` with `SIMS returned target ID <x> for grouped row '<row>' of '<entity>', not its parent's ID <y>`.

       Do not run the Phase 3 target-ID lookup for children, and do not add them to `referenced_existing_rows`. Append every child to `sims_assigned_rows`, so the binding-set check blocks it when the set is not `confirmed`.
    4. A batch error blocks every item, children included, with the SIMS message (existing behavior, `PH6-AC-4`).
  * **Constraints:** Batches without children are built and assigned exactly as today, item for item. Children carry no note, so a group of hundreds of labels does not add hundreds of warnings.
  * **Validation:** `V-6`.
* [x] `T3.3` **Change:** Report children in the outcome summary.
  * **Target:** `contracts.py::classify_submission_outcomes`.
  * **Current → required:** No line for children → count rows planned `SHARE_PARENT_IDENTITY` that resolve to `EXISTING_ENTITY` and add `1 grouped New row shares the ID of its parent row; it will not be inserted`, or the plural form with the count. Children do not count as "New rows that reference existing SEAD rows". Do not add "No existing-row references detected" when only children are present.
  * **Validation:** `V-1`.
* [x] `T3.4` **Change:** Add adapter, orchestration and summary tests.
  * **Target:**
    * `backend/tests/ingesters/test_sead_change_request_runtime.py`: `test_resolve_batch_sends_shared_identity_reference` (the serialized request for the second item has `"shares_identity_with": 0`), and `test_resolve_batch_without_references_omits_field` (no request has the key).
    * `backend/tests/ingesters/test_sead_change_request_orchestration.py`, new class `TestGroupChildOrchestration`. Extend `FakeSimsClient` so an item with `shares_identity_with` returns the referenced item's outcome. Cases:
      * a new group: one batch, children after the parent with the parent's position, parent `NEWLY_ALLOCATED_ENTITY`, children `EXISTING_ENTITY` with the same ID, `referenced_existing_rows == {}`;
      * matched parent with its row in SEAD: parent and children `EXISTING_ENTITY`, only the parent in `referenced_existing_rows`;
      * matched parent without a row: parent inserted, children `EXISTING_ENTITY`;
      * parent blocked by the binding set check (`binding_set_state="proposed"`): parent and children blocked;
      * child outcome with a different ID: child blocked with that message;
      * batch error: all rows blocked with the error text;
      * no children: the items sent equal those of the existing test `test_approved_reconciled_row_uses_new_allocation_without_candidate_binding`.
    * `backend/tests/ingesters/test_sead_change_request_planning.py` (classification): the children line is present and the "reference existing SEAD rows" line is absent.
  * **Validation:** `V-1`, `V-5`, `V-6`.

**Completion evidence:** `V-1`, `V-5` and `V-6` pass, and existing orchestration and runtime tests pass unchanged.

### Area 4: Prove Group Submissions Through The Ingester

**Objective:** Change requests for groups have the required result with stubbed collaborators (`VM-11`) and against a local Authority Service (`VM-12`).

**Affected code:** `backend/tests/ingesters/test_sead_change_request_ingester.py`; `backend/tests/ingesters/test_sead_change_request_group_sims_integration.py` (`NEW`).

**Dependencies:** Areas 1–3.

**Tasks:**

* [x] `T4.1` **Change:** Add ingester tests with stubs (`VM-11`).
  * **Target:** `backend/tests/ingesters/test_sead_change_request_ingester.py`, new class `TestGroupChangeRequests`.
  * **Fixture:** follow the Phase 3 class `TestSubmissionAfterEarlierAttempt`.
    * A `feature_type` classifier with `public_id="feature_type_id"`, `target_table="tbl_feature_types"`, `reconciliation="reconcile-exact"` and unique set `[feature_type_name]`.
    * A dependent `feature` entity with a required foreign key to `feature_type`.
    * Three `feature_type` rows `P`, `C1`, `C2`, each referenced by one `feature` row.
    * A trusted context built like `trusted_context_with_local_only_approval` for `P` (curated `feature_type_name`), plus `verified_local_only_aliases={"feature_type": {C1: P, C2: P}}`.
    * The extended `FakeSimsClient` from `T3.4`, and `FakeCollisionChecker`.

    If the fixture needs more columns to pass validation, add them and keep the asserted behavior.
  * **Tests:**
    * `test_new_group_inserts_one_row_and_shares_foreign_keys` (`PH6-AC-1`): success; the package has one `tbl_feature_types` insert, carrying the curated name; all three `feature` rows have the same `feature_type_id`; SIMS received one batch of three items with `shares_identity_with` set on the two children.
    * `test_accepted_group_children_bind_to_parent_target` (`PH6-AC-3`): links for parent `A` and child `D` to 42, both in `verified_reconciliation_links` → both items carry `approved_aggregate_id=42` in the one batch, and nothing is inserted.
    * `test_group_binding_conflict_blocks_and_names_keys` (`PH6-AC-4`): the fake returns `{"error": "SIMS rejected the batch (HTTP 409): ... 'C1' ... 'P' ..."}` → failure, and the details contain both key texts.
    * `test_group_repeated_before_deployment_inserts_parent_once` and `test_group_repeated_after_deployment_references_parent` (`PH6-AC-5`): `outcome="matched"`, without and with the ID in `FakeCollisionChecker.target_ids`. The first inserts only the parent; the second inserts nothing, does not apply curated values, lists only the parent in `metadata["referenced_existing_rows"]`, and still gives the `feature` rows the shared ID.
    * `test_group_child_with_missing_parent_blocks` and `test_group_child_with_unapproved_parent_blocks` (`PH6-AC-6`): validation fails, and an error contains both keys.
    * `test_new_group_curated_name_matching_existing_row_blocks`: `FakeCollisionChecker` reports the curated name as existing → the Phase 2 unique-set error names `P` only. Children are not checked as inserts.
    * `test_project_without_groups_is_unchanged` (`PH6-AC-7`): the fixture without aliases gives the same SIMS items, row states and deploy SQL as before the change. Compare with the existing approved-New test's expected output. No item has `shares_identity_with`.
  * **Validation:** `V-7`.
* [x] `T4.2` **Change:** Add an opt-in end-to-end test against a local Authority Service (`VM-12`).
  * **Target:** `backend/tests/ingesters/test_sead_change_request_group_sims_integration.py` (`NEW`), marked `@pytest.mark.integration` and `@pytest.mark.asyncio`.
  * **Implementation:**
    * **Skip rules:** skip unless `SEAD_DISPOSABLE_POSTGRES_HOST`, `_PORT`, `_DB` and `_USER` are set (as in `test_sead_change_request_submission_sims_integration.py`) and `SIMS_GROUP_E2E_SERVICE_URL`, `SIMS_GROUP_E2E_CONTRACT_CALLER`, `SIMS_GROUP_E2E_CONTRACT_TOKEN` and `SIMS_GROUP_E2E_SCOPE_PREFIX` are set. Fail unless both hosts are loopback addresses.
    * **Collaborators:** build `SeadChangeRequestSimsAdapter(SimsClient(url, contract_caller=..., contract_registration_token=...), business_keys={"feature_type": ("feature_type_name",)})` and `SeadChangeRequestTargetCollisionChecker` for the disposable database.
    * **Scope and labels:** each test uses the scope `<prefix><uuid4>` and labels with a `uuid4` suffix, so runs do not collide.
    * **Provider row:** read one existing `tbl_data_providers` row from the disposable database for the trusted context.
    * **Cleanup:** delete any `tbl_feature_types` rows that the test inserts, in `finally`.
  * **Tests:**
    * `test_new_group_binds_all_keys_to_one_minted_identity` (`PH6-AC-2`): the batch for `P`, `C1` and `C2` succeeds; the three SIMS outcomes have one `tracked_identity_uuid` and one target ID; `sead_identity.internal_id_allocators.next_internal_id` for `feature_type` grows by exactly 1.
    * `test_repeated_group_before_and_after_deployment` (`PH6-AC-5`): run the same group with a new run ID. Every outcome is `matched`, the allocator does not grow, and the parent is inserted. Then insert a `tbl_feature_types` row with that ID and run again: nothing is inserted, and the parent appears in `referenced_existing_rows`.
    * `test_group_members_bound_to_different_identities_are_rejected` (`PH6-AC-4`): submit group `P1` + `C`, then `P2` alone, then group `P2` + `C`. The last run fails, its details name the source keys of `C` and `P2`, and the allocator does not grow.
  * **Setup (in the module docstring and in `V-12`):**
    1. In the Authority Service, run `scripts/verify_sims_identity_candidates.sh setup` and `bootstrap all`. Use `dump --yes` first if there is no archive.
    2. Create the `feature_type` allocator with `scripts/verify_sims_identity_candidates.sh sql -`. Copy the `site` block of the script's bootstrap SQL, and use `feature_type`, `public.tbl_feature_types` and `feature_type_id`.
    3. Copy `config/identity_policy.yml` to a scratch file and set `feature_type` to `allocate_new: true` and `auto_confirm: true`.
    4. Copy `config/config.yml` to a scratch file and add `identity.contract_registration.callers` with one entry (`name`, `token`, `scope_prefixes` equal to `SIMS_GROUP_E2E_SCOPE_PREFIX`).
    5. Start the service with `CONFIG_FILE=<scratch config> IDENTITY_POLICY_FILE=<scratch policy>`, `SEAD_AUTHORITY_OPTIONS_DATABASE_*` from `verify_sims_identity_candidates.sh credentials`, and `make serve`. `GET /identity/capabilities` must report `version` `1.1`, `shared_identity_requests: true`, and `allocate_new: true` for `feature_type`.
  * **Constraints:** Never run it against `authority-service.sead.se` or another shared instance: minted IDs cannot be returned. The test must skip, not fail, when the variables are missing, so `make test` is unaffected.
  * **Validation:** `V-12`.

**Completion evidence:** `V-7` passes. `V-12` passes in a configured local environment, with results recorded in the execution record.

### Area 5: Document The Behavior

**Objective:** Operators and reviewers can read how groups are submitted, and the documentation no longer states the removed limits.

**Affected code:** `ingesters/sead_change_request/README.md`; `docs/other/RECONCILIATION_GUIDE.md`; `frontend/src/components/reconciliation/reconciliationHelp.ts`; the phase plan and this plan.

**Dependencies:** Areas 1–4.

**Tasks:**

* [x] `T5.1` **Change:** Describe groups in the ingester README.
  * **Target:** `ingesters/sead_change_request/README.md`. Under "Trusted Project Inputs", describe `verified_local_only_aliases`. After the Phase 3 paragraph in "Target Database Access", add a paragraph covering:
    * children of a New parent are planned `share_parent_identity`, sent in the same SIMS batch with `shares_identity_with`, resolved to the parent's ID, and not inserted;
    * the parent follows the Phase 3 insert-or-reference rule;
    * children of an accepted parent are bound with `approved_aggregate_id`;
    * a child with an absent or unapproved parent blocks the run;
    * SIMS must report `shared_identity_requests`.
  * **Validation:** `V-10`.
* [x] `T5.2` **Change:** Update the user documentation.
  * **Target:** `docs/other/RECONCILIATION_GUIDE.md` §3.6, the two paragraphs "Change requests do not bind grouped labels yet" and "New groups cannot be submitted in a change request yet". `reconciliationHelp.ts` `quickTips` entry "New groups cannot be submitted in a change request yet…".
  * **Implementation:** Replace the paragraphs with the current behavior:
    * a New group inserts one row, with the parent's curated values, and every grouped label's key is bound to its ID;
    * grouped rows under an accepted parent are bound to the parent's target;
    * a grouped row whose parent is missing or has no exported New approval blocks the change request;
    * SIMS must support shared identity requests and allow new IDs for the entity type.

    Replace the help tip with one sentence: "A New group inserts one row; every grouped label is bound to its ID."
  * **Validation:** `V-10`, `V-11`.
* [x] `T5.3` **Change:** Record completion.
  * **Target:** this plan (an execution record and the progress tracker), and the Phase 6 **Status** in [the phase plan](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-6-groups-in-the-change-request), with the implementation date, the result of `V-12`, and the release dependency on [Allow The Change Request To Insert New Classifier Rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md).
  * **Validation:** `V-10`.

**Completion evidence:** `V-10` and `V-11` pass, and the phase plan's Phase 6 status links to this plan's execution record.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH6-AC-1` | `T1.1`, `T1.2`, `T2.1`, `T3.1`, `T3.2`, `T4.1` | `V-1`, `V-6`, `V-7` | One `tbl_feature_types` insert for a three-label group; all dependent `feature` rows carry its ID |
| `PH6-AC-2` | `T3.1`, `T3.2`, `T2.3`, `T4.2` | `V-4`, `V-5`, `V-6`, `V-12` | One batch with references; against a local SIMS, one tracked identity and an allocator increase of 1 |
| `PH6-AC-3` | `T1.2`, `T1.3`, `T4.1` | `V-3`, `V-7` | Child links of an accepted parent are verified and sent with `approved_aggregate_id` |
| `PH6-AC-4` | `T3.2`, `T4.1`, `T4.2` | `V-6`, `V-7`, `V-12` | A SIMS 409 blocks every row and the details name the affected keys; the allocator does not grow |
| `PH6-AC-5` | `T3.2`, `T4.1`, `T4.2` | `V-6`, `V-7`, `V-12` | Matched outcomes insert the parent once before deployment and reference it after; children follow in both cases |
| `PH6-AC-6` | `T1.2`, `T2.1`, `T4.1` | `V-1`, `V-3`, `V-7` | Blocked children with errors naming the child and parent keys; a stale group stops with a re-export message |
| `PH6-AC-7` | `T1.1`, `T2.1`, `T2.2`, `T3.1`, `T3.2`, `T3.3`, `T4.1` | `V-1`, `V-5`, `V-6`, `V-7`, `V-8`, `V-9` | No-alias planning, SIMS items, summaries and deploy SQL are unchanged; existing suites pass |

## Validation And Testing

The repository's pytest `addopts` hide the summary line; add `-o addopts=""` to see pass counts.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Planning, work plan and outcome summary | `uv run pytest backend/tests/ingesters/test_sead_change_request_planning.py backend/tests/ingesters/test_sead_change_request_identity_work.py` | `PH6-AC-1`, `PH6-AC-6`, `PH6-AC-7` | All pass, including `T2.4` and `T3.4` tests | Pass: 40 and 3 passed |
| `V-2` | Trusted context input resolution | `uv run pytest backend/tests/ingesters/test_sead_change_request_input_resolution.py` | `PH6-AC-7`, input checks | All pass, including `T1.3` tests | Pass: 47 passed |
| `V-3` | Backend alias and child-link verification | `uv run pytest backend/tests/services/test_project_ingester_service.py` | `PH6-AC-3`, `PH6-AC-6` | All pass, including five new tests | Pass: 61 passed |
| `V-4` | Capability preflight | `uv run pytest backend/tests/ingesters/test_sead_change_request_preflight.py` | `PH6-AC-2` | All pass, including new tests | Pass: 16 passed |
| `V-5` | SIMS adapter and client | `uv run pytest backend/tests/ingesters/test_sead_change_request_runtime.py backend/tests/test_sims_client.py` | `PH6-AC-2`, `PH6-AC-7` | All pass | Pass: 29 passed, 2 skipped; 6 passed |
| `V-6` | Orchestration | `uv run pytest backend/tests/ingesters/test_sead_change_request_orchestration.py` | `PH6-AC-1`, `PH6-AC-2`, `PH6-AC-4`, `PH6-AC-5`, `PH6-AC-7` | All pass, including `TestGroupChildOrchestration` | Pass: 27 passed |
| `V-7` | Ingester with stubs (`VM-11`) | `uv run pytest backend/tests/ingesters/test_sead_change_request_ingester.py` | `PH6-AC-1`, `PH6-AC-3` to `PH6-AC-7` | All pass, including `TestGroupChangeRequests` | Pass: 113 passed |
| `V-8` | Ingester and service regression | `uv run pytest backend/tests/ingesters backend/tests/services/test_project_ingester_service.py backend/tests/test_sims_client.py` | `PH6-AC-7`, existing behavior | No regressions; `T4.2` tests skip without their variables | Pass: 490 passed, 18 skipped |
| `V-9` | Broader regression | `uv run pytest backend/tests/services backend/tests/api tests/reconciliation` | Existing behavior | No regressions | Pass: 1,931 passed, 3 skipped, 1 existing `datetime.utcnow()` deprecation warning. `test_link_troubleshooter.py` now passes, so it is no longer excluded |
| `V-10` | Lint, formatting, layer imports and documentation links | Black and isort checks on changed Python files (`uv run black --check <files>`, `uv run isort --check-only <files>`), `make check-layer-imports`, `make check-doc-links` | All areas | No new findings | Pass: layer imports ("No file in src/ imports backend.") and documentation links ("Documentation links are valid.") |
| `V-11` | Frontend reconciliation tests | `cd frontend && npx vitest run src/components/reconciliation` | Help text change | All pass | Pass: 190 tests in 11 files |
| `V-12` | End-to-end against a local Authority Service (`VM-12`) | After the setup in `T4.2`: `SEAD_DISPOSABLE_POSTGRES_HOST=... SIMS_GROUP_E2E_SERVICE_URL=... uv run pytest -o addopts="" -m integration backend/tests/ingesters/test_sead_change_request_group_sims_integration.py` | `PH6-AC-2`, `PH6-AC-4`, `PH6-AC-5` | Three tests pass, none skipped | Not run: the test does not exist yet and needs the local Authority Service setup |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Alias inputs | `contracts.py::TrustedProjectContext.verified_local_only_aliases` `NEW`, `preparation.py::ResolvedInputs.local_only_aliases` `NEW`, `input_resolution.py::_resolve_verified_local_only_aliases` `NEW` | `T1.1` | `V-2` |
| Backend verification | `backend/app/services/project_ingester_service.py::ProjectIngesterService._attach_local_only_approvals` | `T1.2` | `V-3` |
| Child planning | `contracts.py::{PlannedRowAction.SHARE_PARENT_IDENTITY,PlannedTable.group_parent_rows,IdentityWorkPlan.group_child_rows}` `NEW`, `planning.py::{plan_table,plan_bundle}`, `identity_work.py`, `result_builders.py::summarize_identity_work`, `ingester.py::_prepare_resolved_inputs` | `T2.1`, `T2.2` | `V-1` |
| Capability check | `capability_preflight.py` | `T2.3` | `V-4` |
| SIMS reference | `contracts.py::SimsResolveItem.shares_identity_with` `NEW`, `ingester_runtime.py::SeadChangeRequestSimsAdapter.resolve_batch` | `T3.1` | `V-5` |
| Child resolution | `orchestration.py::orchestrate_identity_assignments` | `T3.2` | `V-6` |
| Outcome summary | `contracts.py::classify_submission_outcomes` | `T3.3` | `V-1` |
| Tests | `test_project_ingester_service.py`, `test_sead_change_request_input_resolution.py`, `_planning.py`, `_identity_work.py`, `_preflight.py`, `_runtime.py`, `_orchestration.py`, `_ingester.py`, `test_sead_change_request_group_sims_integration.py` `NEW` | `T1.3`, `T2.4`, `T3.4`, `T4.1`, `T4.2` | `V-1` to `V-7`, `V-12` |
| Documentation | `ingesters/sead_change_request/README.md`, `docs/other/RECONCILIATION_GUIDE.md`, `frontend/src/components/reconciliation/reconciliationHelp.ts` | `T5.1`, `T5.2` | `V-10`, `V-11` |
| Status | This plan's execution record; Phase 6 **Status** in `RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md` | `T5.3` | `V-10` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | |
| Area 2 | Done | Area 1 | |
| Area 3 | Done | Area 2 | |
| Area 4 | Done | Areas 1–3 | `V-12` passed against a local Authority Service |
| Area 5 | Done | Areas 1–4 | |

## Definition Of Done

* [x] `PH6-AC-1` to `PH6-AC-7` have passing results for the validation IDs in the coverage table, including `V-12`.
* [x] All tasks and deliverables are complete.
* [x] `V-8` to `V-11` pass with no findings caused by this phase.
* [x] Projects without aliases or grouped links produce the same SIMS items and change request as before (`T4.1` `test_project_without_groups_is_unchanged`, `V-8`).
* [x] Phase 2 uniqueness and Phase 3 insert-or-reference apply to the group's one row (`T4.1`, `V-12`).
* [x] The ingester README, the reconciliation guide and the in-app help describe the behavior.
* [x] The execution record lists deviations, and the phase plan's Phase 6 status is updated, including the release dependency.
* [x] No unresolved question affects implementation, correctness or validation.

## Execution Record

Implemented on 2026-12-05 on `dev` at `5d39b7d0`, in the worktree, not committed.

### Validation results

| ID | Result |
|---|---|
| `V-1` | Pass: 55 tests. |
| `V-2` | Pass: 66 tests. |
| `V-3` | Pass: 66 tests. |
| `V-4` | Pass: 20 tests. |
| `V-5` | Pass: 31 passed, 2 skipped; 6 passed. |
| `V-6` | Pass: 35 tests. |
| `V-7` | Pass: 122 tests. |
| `V-8` | Pass: 549 passed, 21 skipped. The three `T4.2` tests are among the skipped. |
| `V-9` | Pass: 1,936 passed, 3 skipped, 1 warning. |
| `V-10` | Pass: Black and isort on the changed Python files, layer imports and documentation links. |
| `V-11` | Pass: 190 tests in 11 files. |
| `V-12` | Pass: 3 tests, none skipped. Run before a final Black formatting pass and a setup-note addition to the test's module docstring. |

### `V-12` environment

A new disposable database container, restored from the existing archive, and an Authority Service at `659296c` on `127.0.0.1`, with a scratch policy and scratch config. Both were removed afterwards. `GET /identity/capabilities` reported version `1.1`, `shared_identity_requests: true`, and `allocate_new: true` and `auto_confirm: true` for `feature_type`.

Differences from the `T4.2` setup steps:

- The container used the host PID namespace. Without it, `crun` could not mount `proc` on this host.
- `verify_sims_identity_candidates.sh setup` stopped while restoring the archive: indexes on `public` tables refer to the `authority` schema, which does not exist yet at that point. A scratch copy of the script continued past these errors (57 `CREATE INDEX` statements). The Authority Service script was not changed; it needs a separate fix.
- The service was started with `uvicorn` bound to `127.0.0.1` instead of `make serve`, which binds all interfaces.
- The disposable database had no `tbl_data_providers` row, so one was inserted. The test's module docstring now says so.

### Deviations

- **Missing New parent (`PH6-AC-6`).** The repository findings assumed that planning reports every blocked child. It does not when the parent has an exported approval and no source row: the existing approval check in `ingester.py::_local_only_approval_errors` stops the run first, and named only the parent. Agreed with the user during implementation: that message now also names the parent's grouped keys. Messages for projects without groups are unchanged.
- `_require_reconciliation_link_key_columns` was renamed to `_require_local_key_columns` and takes a description, so its message is correct for aliases.
- Without a SIMS client, a child is left unassigned, as an `ALLOCATE` row is, and identity resolution blocks it.
- `test_project_without_groups_is_unchanged` uses the fixture with only the approved row, because without aliases the other two rows are unapproved. It asserts the expected SIMS items and insert statements; no output from before the change was captured for comparison.

### Release state observed

On 2026-12-05, after the user enabled new allocations for `feature_type`, `GET http://127.0.0.1:8024/identity/capabilities` on `humlabsead.srv.its.umu.se` reported `shared_identity_requests: true`, and `allocate_new: true` and `auto_confirm: false` for `feature_type`. No change request was run against that instance, and the Authority Service repository's `config/identity_policy.yml` at `659296c` still has `allocate_new: false`.

[Allow The Change Request To Insert New Classifier Rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md) lists further requirements that were not checked here: a project target model that allows allocation for `feature_type`, SIMS identity data for `feature_type`, and a confirmed binding set. With `auto_confirm: false`, a batch with `feature_type` rows stays unconfirmed and blocks generation until it is confirmed.

## Risks And Open Questions

- **New classifier rows are not allowed by the deployed SIMS policy.** Every classifier, including `feature_type`, has `allocate_new: false`, and `feature_type` has `auto_confirm: false`. Until [Allow The Change Request To Insert New Classifier Rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md) is delivered, the capability check blocks New groups, and also ungrouped New classifier rows, against the deployed Authority Service. Accepted groups (`PH6-AC-3`) work today. This phase is validated with stubs and with a local Authority Service that uses a test policy (`V-12`). Recommended: add that proposal to the phase plan's Phase 6 **Depends On** for release when `T5.3` updates the status. That is not done in this plan, which changes no other document.
- **The end-to-end test mints IDs.** `V-12` advances the `feature_type` allocator in the disposable database only. It must never point at a shared instance. The skip rules require loopback hosts.
- **Accepted children before this phase.** Change requests made before this phase referenced children of accepted parents without binding them in SIMS. They are bound on the next submission, which sends them with `approved_aggregate_id`. If SIMS already holds a different binding for such a key, the batch is rejected with the key named, as for any accepted link.
- **Groups changed after export.** A catalog whose groups no longer match the exported aliases stops the run with a re-export message (`T1.2`). This matches how approvals with changed curated values are handled.
- **Large groups.** A group of hundreds of labels adds that many requests to one SIMS batch. Children carry no note, so the validation warnings do not grow with the group. No batch size limit was found in the client or the adapter.
- **Execution handoff:** if source, tests or the phase plan conflict with this plan, stop and report the evidence instead of choosing a different design.
