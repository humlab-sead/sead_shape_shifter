# Reconciliation Label Grouping — Phase 5 Task Plan

## Phase Summary

**Goal:** Let a reviewer group and ungroup classifier rows in reconciliation, and have Export to Mapping write each group to the mapping sidecar: links for children of an accepted parent, aliases for children of a New parent.

**Readiness:** Validated for implementation. Re-planned on 2026-12-05 against the single review view that replaced the Review workspace. Phases 1 and 2 are in `dev`: both files have format version checks, and curated values with the discard confirmation exist. It builds on the [single review view Phase 3](../RECONCILIATION_SINGLE_REVIEW_VIEW/RECONCILIATION_SINGLE_REVIEW_VIEW_PHASE_3_TASK_PLAN.md) changes, which must be in `dev` before work starts. This phase changes no SIMS request and no change request output. Phase 6 reads the aliases written here.

**Sources:** [Proposal](RECONCILIATION_LABEL_GROUPING.md), [Phase 5](RECONCILIATION_LABEL_GROUPING_PHASE_PLAN.md#phase-5-groups-in-reconciliation-and-export), and the [Phase 2 task plan](RECONCILIATION_LABEL_GROUPING_PHASE_2_TASK_PLAN.md), whose curation and discard rules this phase reuses.

**Constraints:** Two levels only, and no swap action. Grouping requires a resolved target model and an entity whose target-model `role` is `classifier`. Aliases use the same owner and commit fields as links and approvals, and the same ownership and sidecar version checks. Projects without groups keep their current file formats and behavior (`P-AC-11`).

1. [x] `PH5-AC-1` (`P-AC-1`): A reviewer can group rows under a parent that is undecided, accepted or New, and ungroup them. An ungrouped child is undecided. Groups persist after reload.
2. [x] `PH5-AC-2` (`P-AC-2`): A group whose members differ in a foreign-key column of the target entity cannot be saved, and the message names the column. Grouping is not offered for entities whose role is not `classifier`.
3. [x] `PH5-AC-3` (`P-AC-3`): Children of an accepted parent export as links to the parent's target ID.
4. [x] `PH5-AC-4` (`P-AC-5`): After a group is ungrouped and exported, its aliases are gone.
5. [x] `PH5-AC-5` (`P-AC-10`): Export rejects a group whose child's parent key is missing from the source rows, and names the keys.
6. [x] `PH5-AC-6` (`P-AC-12`): Export rejects a group when a member has a manual link to a different target, or any manual link when the parent is New, and names the key.
7. [x] `PH5-AC-7` (`P-AC-13`): Moving a New parent under another row, or ungrouping it, discards its curated values only after confirmation.

## Repository Findings

**Repository basis:** `dev` at `127af61d` plus the uncommitted single review view Phase 3 changes, inspected 2026-12-05. First planned on 2026-12-04 at `65863d0e`; since then the batch save accepts rejected drafts and checks only the submitted keys against the source rows, and the review view replaced the grid-only view and the Review workspace. Graphify results were checked against source.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/reconciliation/model.py::{ResolvedEntityPair,EntityResolutionSet}`; `backend/app/models/reconciliation.py::ResolvedEntityPair`; `backend/app/mappers/reconciliation_mapper.py::ReconciliationMapper` | A decision has no reference to another decision. `EntityResolutionSet.remove_empty_proposals` drops `proposed` entries without notes on every save. `update_mapping`, `save_decision_batch` and `auto_reconcile_entity` build a new `ResolvedEntityPair` and copy only some fields. Only `ReconciliationMapper` constructs `EntityResolutionSet` objects. | Store groups in a `groups` section of the specification, outside the decisions, so decision writes cannot drop them. A child has no decision entry and a parent needs none, so the empty-entry cleanup is unaffected. The mapper must carry `groups` both ways. |
| `backend/app/services/reconciliation/mapping_manager.py::{CATALOG_VERSION,CURATED_CATALOG_VERSION,SUPPORTED_CATALOG_VERSIONS,has_catalog_curated_values,validate_catalog_version,EntityMappingManager._parse_catalog,save_catalog}` | Catalog `3.0` and `3.1` are supported. Save writes `3.1` only when a curated map exists, and load rejects curated data under `3.0`. | Add `3.2` for groups and select the lowest version that can hold the file's fields. |
| `src/reconciliation/mapping_model.py::{MAPPING_SIDECAR_VERSION,CURATED_MAPPING_SIDECAR_VERSION,EntityMapping,LocalOnlyApproval,MappingCatalog.has_curated_values}`; `src/reconciliation/mapping_manager.py::{_raw_sidecar_has_curated_values,MappingManager._parse_catalog,save}` | Sidecar `2.0` and `2.1` are supported. The same conditional-version pattern is used, and the content hash is separate from the format version. | Add an `aliases` section and sidecar `2.2` with the same pattern. Keep the content-hash locking. |
| `backend/app/services/reconciliation/service.py::{update_mapping,save_decision_batch,delete_decision,mark_as_unmatched}` | Single writes and batch writes are separate. Both enforce the Phase 2 `expected_curated_values` confirmation under the project lock. The batch accepts `accepted`, `local-only` and `rejected` drafts, checks only the submitted keys against fresh source rows (missing, repeated, source error, changed `displayed_values`), and is all-or-nothing. | Add grouping and ungrouping as batch draft kinds, so staged group changes use the existing Save, row checks and confirmation. Block single writes that would break a group. |
| `backend/app/services/reconciliation/service.py::auto_reconcile_entity` | Candidate search skips non-`proposed` rows. For `proposed` rows with notes it writes a new `proposed` decision with only `notes`, and under the lock it replaces any saved `proposed` decision. | A child has no entry, so auto-reconcile would search it and count it as a proposed row. Skip child keys in the search and in the counts, and create no entries for them. |
| `backend/app/services/reconciliation/service.py::{replace_catalog,create_specification,delete_specification,_remove_owned_mapping_links_locked}` | Whole-catalog PUT and specification creation refuse to add, change or drop curated values. Deleting a specification removes its owned links and approvals from the sidecar. | Apply the same refusal to the `groups` section. Specification deletion must also remove owned aliases. |
| `backend/app/services/reconciliation/service.py::{ReconciliationExportPreflight,_prepare_export_to_mapping_locked,_validate_local_only_export_rows,_export_to_mapping_locked,export_to_mapping}` | Export verifies accepted candidates outside the lock, then re-reads the inputs and saves with an expected sidecar hash. It removes owned links not in `accepted`, skips accepted keys that have a manual link, and rejects a local-only key that has a protected link. Phase 2 loads fresh unmerged target rows for New rows and checks unique sets. | Extend preflight with groups. Child links reuse the parent's candidate verification. The "keep owned link" set must include children of accepted parents. Group rows are checked against the same fresh target rows. |
| `backend/app/services/reconciliation/service.py::{get_curation_options,_resolve_curation_target_model}`; `src/target_model/models.py::{EntitySpec.role,ForeignKeySpec.via}`; `src/reconciliation/curation.py::editable_columns` | The target model is resolved through `ProjectMapper.to_core()`. `EntitySpec.role` can be `classifier`. Direct foreign-key columns are the parent entities' `public_id` columns for foreign keys without `via`. | Reuse this resolution for grouping eligibility, and derive the foreign-key columns the same way as `editable_columns` excludes them. |
| `resources/target_models/sead_standard_model.yml::{feature_type,colour}` | Both are `role: classifier`. `colour` has a foreign key to `method`. | Use `colour` with different `method_id` values as the blocked case, and `feature_type` as the allowed case. |
| `backend/app/services/mapping_service.py` (key deletion and `protected_entry_reasons`); `backend/app/api/v1/endpoints/mapping.py::_to_entity_response`; `backend/app/models/mapping.py::MappingEntityResponse` | Deleting one key removes its link and approval. The mapping response lists links and approvals with a `protected` flag. | Treat an alias like an approval in deletion, protection and the response, so the grid can show it. |
| `frontend/src/components/reconciliation/{ReconciliationView,ReconciliationReview,ReconciliationGrid,ReconciliationDecisionPane}.vue` | One review view: `ReconciliationReview` holds the grid, the decision pane, the active row, **Save**, **Discard** and the conflict dialog. `ReconciliationView` asks to save or discard staged decisions before actions that use only saved decisions (`withoutStagedDrafts`). | Group changes are staged and saved by the same view. No second save button or banner. |
| `frontend/src/composables/useReviewDrafts.ts`; `frontend/src/utils/reconciliationDrafts.ts::{buildDecisionDrafts,saveSummaryText}`; `frontend/src/types/reconciliation.ts::StagedDecision`; `frontend/src/stores/reconciliation.ts::{isStagedDecision,isValidWorkspaceDraft,patchSavedDecisions}` | One staged decision per key, stored in the browser and restored after a reload. A staged entry with an unknown status makes the stored draft of the whole specification invalid. After a save the store patches the returned rows without reloading the preview. | Add `grouped` and `ungrouped` as staged decision kinds, accept them when restoring, and patch parent and child rows after a save. |
| `ReconciliationGrid.vue::{rowSelection,showActiveRow,defaultColDef,onCellKeyDown,gridData}`; AG Grid Community 32.3.9 | The selection is single-row and marks the active row. Space is suppressed, and Enter or Space on a cell activates the row. AG Grid Community has no Tree Data; it has `postSortRows` and `multiRow` selection. | Choosing many rows needs the selection for itself, so the active row gets its own row class. Space must select a row when grouping is offered. Build the two levels by ordering rows. |
| `ReconciliationReview.vue::{hasKey,nextIndex,previousIndex,decide}`; `ReconciliationDecisionPane.vue::{accept,openNew,reject,clearStaged}` | Movement skips rows without a key. The pane offers Accept, New, Reject, notes, Clear staged and Manual link for every keyed row. | Movement also skips child rows. The pane needs separate rules for parent and child rows. |
| `service.py::get_reconciliation_preview` | Candidates come from the candidate cache, not the catalog. A row with cached candidates and no decision has status `proposed`. | A child with cached candidates would show as `proposed`, so the preview must return no status for a child. |
| `backend/app/services/project_ingester_service.py::_attach_local_only_approvals`; `ingesters/sead_change_request/ingester.py::_local_only_approval_errors` | The change request reads links and committed approvals only. A New row without an approval blocks submission. | Not changed in this phase. Children of an accepted parent work through links. Children of a New parent have no approval and block submission until Phase 6. |

## Scope

- **In scope:** a `groups` section on each specification, with the grouping rules; catalog `3.2` and sidecar `2.2`; grouping and ungrouping through the batch save; the classifier and foreign-key checks; export of links and aliases, alias removal, manual-link conflicts and broken groups; the grid's **Group under…**, **Ungroup** and two-level display; the non-blocking warning for differing matching properties; parent and child rows in the review view's grid and decision pane; user documentation.
- **Out of scope:** The change request and SIMS binding of groups (Phase 6), drag and drop, suggested groups, a swap action, grouping across specifications, and changes to candidate search.
- **Affected:** Core reconciliation and sidecar models, backend reconciliation DTOs, mapper, service and mapping API, generated `frontend/src/schemas/reconciliationSchema.json`, the review view (grid, decision pane, staged drafts), store, API client and types, the reconciliation guide and in-app help.

**Fixed implementation choices (from the proposal and this plan's findings):**

- Groups are stored in a `groups` section of each specification, next to `mapping`: parent key → ordered list of child keys. Decision writes never change this section. A child's effective status is its parent's.
- **Deviation:** the proposal says the catalog "stores a child as a decision that names its parent's business key", and the phase plan's focus says "child decisions that name the parent's key". A separate section was chosen because three write paths rebuild decisions and copy only some fields, and a `proposed` child entry would be removed by the empty-entry cleanup and rewritten by auto-reconcile. The grouping rules and the exported result are unchanged.
- A child key has no decision entry. Grouping a row deletes its entry. Its notes are dropped after a warning, and curated values need the Phase 2 confirmation.
- A parent needs no decision entry. An undecided parent may have none, so rules check each parent key against current source rows, not catalog entries.
- **Ungroup** removes the key from its group. The row is then undecided, because it has no entry. When the last child is removed, the parent key is removed from `groups`.
- `PH5-AC-7` "ungrouping it" is read with the two-level rule: a parent with children cannot be moved under another row, and **Ungroup** is an action on a child. Ungrouping a group's children leaves the parent's New decision and curated values unchanged. Curated values are discarded when a New row (a former parent or an ungrouped row) is moved under another row. That move needs the Phase 2 confirmation.
- Moving a row that has its own decision or notes under a parent asks for confirmation in the **Group under…** dialog, which lists the decision and the notes to be removed. The server requires `expected_curated_values` only when curated values would be discarded, as in Phase 2. It does not require confirmation for notes.
- Group changes are staged like other decisions and written by the review view's **Save**. **Discard**, the browser draft and the unsaved count include them.
- Moving between rows (**Previous**, **Next**, Alt+arrows and the step after a staged decision) skips child rows, as it skips rows without a key. Clicking a child, or pressing Enter on it, opens it in the pane.
- A child whose staged ungroup is not saved yet cannot be decided, because each key has one staged entry.

## Work Breakdown

### Area 1: Store groups and aliases with conditional format versions

**Objective:** Each specification stores its groups in a `groups` section, the sidecar stores aliases, and files without groups or aliases keep their current versions.

**Dependencies:** None.

- [x] `T1.1` **Change:** Add a `groups` section to specifications and catalog version `3.2`.
  - **Target:** `src/reconciliation/model.py::EntityResolutionSet` (`groups`, plus `parent_of`, `group` and `ungroup`, all `NEW`); `backend/app/models/reconciliation.py::EntityResolutionSet.groups`; `backend/app/mappers/reconciliation_mapper.py::ReconciliationMapper::{entity_mapping_to_domain,entity_mapping_to_dto}`; `backend/app/services/reconciliation/mapping_manager.py::{GROUPED_CATALOG_VERSION (NEW),SUPPORTED_CATALOG_VERSIONS,has_catalog_groups (NEW),validate_catalog_version,EntityMappingManager._parse_catalog,save_catalog}`.
  - **Current → required:** A specification holds only its decisions in `mapping`. Add `groups: dict[str, list[str]]`, parent key → ordered child keys, empty by default and omitted from the file when empty. `EntityResolutionSet.__post_init__` and the DTO validator reject:
    - a blank key or an empty child list;
    - a parent listed as its own child;
    - a child listed twice, in one group or in two;
    - a child that is also a parent (two levels);
    - a child key that has a decision entry in `mapping`;
    - a parent whose decision is `rejected`.

    `parent_of(key)` reads a child → parent index built in `__post_init__`, and `group` and `ungroup` keep the index current. `EntityResolutionSet.add` rejects a decision for a child key and a `rejected` decision for a parent key. `remove_empty_proposals` does not touch `groups`.
  - **Implementation:** Supported catalog versions become `3.0`, `3.1` and `3.2`. On save, choose `3.2` if any specification has groups, otherwise `3.1` if any curated map exists, otherwise `3.0`. On load, reject `groups` under a version below `3.2` with a message naming the file and version, and keep rejecting newer versions. `validate_catalog_version` takes both flags so raw and structured PUT use the same rule. Run `make generate-schemas` to regenerate `frontend/src/schemas/reconciliationSchema.json`.
  - **Constraints:** Keep the Phase 1 rejection of unsupported versions, the old-format (`2.0`/missing) handling, atomic writes and the catalog cache. Decision fields do not change.
  - **Validation:** `V-1`: round trip of a `3.2` catalog with a group whose parent has no decision entry; a catalog without groups stays `3.0` or `3.1`; `groups` under `3.1` is rejected; each invalid group shape above is rejected; `remove_empty_proposals` leaves `groups` unchanged; `add` raises for a child key and for rejecting a parent.

- [x] `T1.2` **Change:** Add an `aliases` section and sidecar version `2.2`.
  - **Target:** `src/reconciliation/mapping_model.py::{GROUPED_MAPPING_SIDECAR_VERSION (NEW),SUPPORTED_MAPPING_SIDECAR_VERSIONS,Alias (NEW),EntityMapping.aliases,MappingCatalog.has_aliases (NEW)}`; `src/reconciliation/mapping_manager.py::{_raw_sidecar_has_aliases (NEW),MappingManager._parse_catalog,save}`.
  - **Current → required:** The sidecar has `links` and `local_only_approvals`. Add `aliases: dict[str, Alias]`, keyed by the child's encoded key, with `Alias(parent_key: str, owner: LinkOwner, committed_at: datetime | None)`. A key must not appear in both `aliases` and `links` or `local_only_approvals` of one entity, and `parent_key` must not equal the alias key; validate both in an `EntityMapping` model validator.
  - **Implementation:** Supported versions become `2.0`, `2.1` and `2.2`. On save, choose `2.2` when any alias exists, `2.1` when curated values exist, otherwise `2.0`. On load, reject aliases declared under a version below `2.2`. Add `MappingCatalog.committed_aliases_by_entity` (`NEW`) next to `committed_local_only_approvals_by_entity` for Phase 6.
  - **Constraints:** Keep the optimistic-locking content hash and the unsupported-version rejection.
  - **Validation:** `V-1`: alias round trip; files without aliases keep `2.0`/`2.1`; aliases under `2.1` rejected; duplicate key across sections rejected; a `2.2` sidecar loads in `MappingManager.load` for normalization unchanged.

- [x] `T1.3` **Change:** Add Core group helpers shared by save and export.
  - **Target:** `src/reconciliation/grouping.py` (`NEW`): `grouping_foreign_key_columns(entity_spec, target_model) -> list[str]`, `foreign_key_differences(rows_by_key, columns) -> list[str]`.
  - **Current → required:** No pure helper exists. `grouping_foreign_key_columns` returns the parent `public_id` columns of direct foreign keys (no `via`), the same columns `src/reconciliation/curation.py::editable_columns` excludes. `foreign_key_differences` compares those columns across member rows, treating missing and null as equal to each other and different from any value, and returns the differing column names in declared order.
  - **Constraints:** No I/O and no `backend` import (`make check-layer-imports`).
  - **Validation:** `V-1` with inline `colour`-like and `feature_type`-like specs.

**Completion evidence:** Both files round-trip groups and aliases, files without them keep their versions, and `V-1` passes.

### Area 2: Save groups with the grouping rules

**Objective:** The batch save groups and ungroups rows atomically, rejects groups that break the rules, and other writes cannot break or erase a group.

**Dependencies:** Area 1.

- [x] `T2.1` **Change:** Report grouping availability with the curation options.
  - **Target:** `backend/app/models/reconciliation.py::CurationOptionsResponse`; `backend/app/services/reconciliation/service.py::get_curation_options`; `frontend/src/types/reconciliation.ts::CurationOptionsResponse`.
  - **Current → required:** The response says only whether curation is available. Add `grouping_available: bool`, `grouping_unavailable_reason: str | None` and `group_foreign_key_columns: list[str]`. Grouping is available only when the target model resolves, the entity exists in it, and its `role` is `classifier`. The reason names which condition failed (for example "Grouping is available only for classifier entities; 'site' has role 'fact'").
  - **Constraints:** Same route (`GET .../curation-options`, `project:read`); no new route, so the route inventory does not change. An invalid configured model still returns the existing error.
  - **Validation:** `V-2`: classifier, non-classifier, no model.

- [x] `T2.2` **Change:** Add `grouped` and `ungrouped` drafts to the batch save.
  - **Target:** `backend/app/models/reconciliation.py::{DecisionDraft,SavedDecision,DecisionBatchCounts,SpecificationDecisionCounts}`; `backend/app/services/reconciliation/service.py::save_decision_batch`; `frontend/src/types/reconciliation.ts` (matching request and result types).
  - **Current → required:** `DecisionDraft.status` is `accepted`, `local-only` or `rejected`. Add `grouped` and `ungrouped`, both requiring `parent_key` and accepting no target, candidate, notes or curated values. `ungrouped` requires the key to be a current child of that parent. `SavedDecision` accepts both statuses, echoes `parent_key`, and reports `dropped_notes` (`NEW`, the notes removed with the row's entry, or `null`). `DecisionBatchCounts` gains `grouped` and `ungrouped`. `SpecificationDecisionCounts` gains `grouped`, the number of child keys; children have no entries, so the other counts do not include them.
  - **Implementation:** Before the lock, apply the batch's existing per-key source checks and `displayed_values` comparison to every `grouped` key and its `parent_key`. An `ungrouped` draft skips them, so a child or parent that left the source rows can still be ungrouped. For a batch containing `grouped` drafts, resolve the target model once and reject with `grouping_unavailable` when T2.1's conditions fail. Under the lock, apply all drafts to the latest catalog with `EntityResolutionSet.group`, `ungroup` and `add`, and check the result:
    1. A parent must not be a child and must not be rejected, by an earlier decision or by a draft in the same batch. A child must not be a parent of others.
    2. A draft for a key that becomes a parent must not also group that key.
    3. All members of each group that gains a child (parent, existing children and new children) must have equal values in `grouping_foreign_key_columns`, compared on the unmerged normalized target rows (`ResolvedSourceRows.target_rows`). On a difference, issue `foreign_key_mismatch` with `field` set to the column and a message naming the column and the keys. An existing member that is missing, repeated or has a source error cannot be compared; issue `group_member_unavailable` naming it.
    4. Grouping a key removes its decision entry. If the entry has curated values, apply the Phase 2 `expected_curated_values` check to that key. Notes need no server confirmation; return them in `dropped_notes`.
    5. A `grouped` draft for a current child of another parent is rejected: ungroup first.
  - **Constraints:** One draft per key and all-or-nothing, as today. Problems in rows outside the submitted keys and their changed groups are still ignored. Keep the protected-link check for `local-only` drafts. Do not change accepted reference validation.
  - **Validation:** `V-2`: group under undecided, accepted and New parents, including a parent with no decision entry; ungroup to undecided with no entry left; ungroup a child that is no longer in the source rows; reload; notes removed and returned in `dropped_notes`; `colour` rows with different `method_id` rejected with the column named and the catalog bytes unchanged; non-classifier rejected; two-level violations; a parent rejected in the same batch; `ungrouped` with the wrong `parent_key`; curated child without confirmation rejected and with confirmation accepted; stale confirmation rejected.

- [x] `T2.3` **Change:** Stop other writes from breaking or erasing groups.
  - **Target:** `ReconciliationService::{update_mapping,delete_decision,mark_as_unmatched,auto_reconcile_entity,replace_catalog,create_specification,_remove_owned_mapping_links_locked}`; `save_decision_batch` for `accepted`/`local-only`/`rejected` drafts.
  - **Current → required:**
    - `update_mapping` and `accepted`/`local-only`/`rejected` batch drafts reject a current child key ("ungroup this row first") and reject `rejected` for a key with children.
    - `delete_decision` rejects a parent key with children. A child key has no entry, so the existing not-found error applies.
    - `auto_reconcile_entity` does not search child keys, does not count them as proposed, and creates no entries for them. Under the lock it also skips keys that became children during the search.
    - `replace_catalog` and `create_specification` refuse to add, change or remove `groups`, like curated values in Phase 2.
    - `_remove_owned_mapping_links_locked` also removes owned aliases and returns their count; the `DomainException` messages and context in `replace_catalog` and `delete_specification` report it.
  - **Validation:** `V-2`: each rejection leaves catalog bytes unchanged; auto-reconcile keeps a child with and without notes; deleting a specification removes its aliases.

- [x] `T2.4` **Change:** Return groups with the preview rows.
  - **Target:** `backend/app/services/reconciliation/service.py::get_reconciliation_preview`; `frontend/src/types/reconciliation.ts::ReconciliationPreviewRow`.
  - **Current → required:** Add `parent_key` (the row's parent, or `null`) and `group_child_keys` (the row's children in saved order, empty for others) from the specification's `groups`. A child row has `status`, `target_id` and `candidate_id` set to `null`, even when the candidate cache holds candidates for it. Its candidates and errors are still returned. `group_child_keys` lists a child that is no longer in the source rows too.
  - **Validation:** `V-2`: parent and child fields; a child with cached candidates has no status; a missing child is still listed on its parent.

**Completion evidence:** `V-2` passes. Groups saved through the batch reload unchanged, and no other route can leave a child without a valid parent.

### Area 3: Export groups to the mapping sidecar

**Objective:** Export writes links for children of accepted parents and aliases for children of New parents, removes obsolete aliases, and rejects broken or conflicting groups before any write.

**Dependencies:** Areas 1 and 2.

- [x] `T3.1` **Change:** Collect groups in export preflight and check them.
  - **Target:** `backend/app/services/reconciliation/service.py::{ReconciliationExportPreflight,_prepare_export_to_mapping_locked,_validate_local_only_export_rows}`; `_validate_group_export_rows` (`NEW`) on `ReconciliationService`.
  - **Current → required:** Preflight records `accepted`, `local_only` and `exportable`. Add `groups: dict[str, list[str]]` (a copy of `resolution_set.groups`), `child_links: dict[str, int]` (child key → parent target ID, for accepted parents) and `aliases: dict[str, str]` (child key → parent key, for New parents).
  - **Implementation:**
    - Manual links, under the lock: for an accepted parent, a member (parent or child) with a manual link (`owner is None`) to a different target ID rejects the export with code `manual_link_conflict`, naming the key and the link's target ID. A manual link to the same target is kept and counted in `skipped_manual`. For a New parent, any manual link on a member rejects. Existing other-owner conflicts apply to children.
    - When an accepted parent has children, add the parent's candidate to `verification_items` even if the parent itself is skipped because of an agreeing manual link.
    - A parent that is `rejected` (possible only in a hand-edited file) rejects the group.
    - After the lock, `_validate_group_export_rows` loads fresh unmerged target rows once (shared with `_validate_local_only_export_rows` when both run). It rejects a child whose parent key does not identify exactly one current row (`missing_group_parent`, naming the child and parent keys), a missing or repeated child row, an entity that is no longer a classifier, and a foreign-key difference (T1.3).
    - Collect all issues and raise one `ValidationError` before any write.
  - **Constraints:** No awaits under the lock. Keep the existing re-check of catalog, project and sidecar bytes before saving.
  - **Validation:** `V-3`.

- [x] `T3.2` **Change:** Write child links and aliases, and remove obsolete ones.
  - **Target:** `ReconciliationService::_export_to_mapping_locked`; `backend/app/models/reconciliation.py::ExportToMappingResult`.
  - **Current → required:**
    - Owned links are kept for `accepted` keys and for keys in `child_links`; others are removed, as today.
    - Each child of an accepted parent gets a `Link` with the parent's `target_id`, `source=reconciliation`, the owner, `committed_at`, the parent's `verified_at`, `confidence=None` and `notes=None`. An identical committed link is left unchanged.
    - Each child of a New parent gets an `Alias` with the parent key, owner and `committed_at`. An identical committed alias is left unchanged. Owned aliases not in `aliases` are removed. Owned approvals of children are removed by the existing approval cleanup, because children are not `local_only`.
    - Children of an undecided parent get nothing, and their earlier owned links, approvals and aliases are removed.
    - `ExportToMappingResult` gains `exported_aliases`, `removed_aliases` and `exported_child_links`. The sidecar is saved when any count is nonzero.
  - **Constraints:** Ownership, the expected sidecar hash, and a re-export with no changes that writes nothing.
  - **Validation:** `V-3`.

- [x] `T3.3` **Change:** Treat aliases like approvals in the mapping API.
  - **Target:** `backend/app/services/mapping_service.py` (key deletion and `protected_entry_reasons`); `backend/app/models/mapping.py::{MappingAliasResponse (NEW),MappingEntityResponse.aliases}`; `backend/app/api/v1/endpoints/mapping.py::_to_entity_response`; `frontend/src/types/reconciliation.ts` (mapping entity type).
  - **Current → required:** Deleting a key removes its link and approval only. Also remove its alias, and report an owned alias as protected the same way as an owned approval. The entity response lists aliases with `parent_key`, owner, `committed_at` and `protected`.
  - **Validation:** `V-4`.

**Completion evidence:** `V-3` and `V-4` pass. Failed exports leave the sidecar bytes unchanged.

### Area 4: Group and ungroup in the review view

**Objective:** Reviewers can select many rows, choose **Group under…**, ungroup a child, save the changes with their other decisions, and see groups as parent rows with indented children.

**Dependencies:** Areas 2 and 3 (API shapes).

- [x] `T4.1` **Change:** Stage, store and save group changes with the other decisions.
  - **Target:** `frontend/src/utils/reconciliationGroups.ts` (`NEW`); `frontend/src/composables/useReviewDrafts.ts` (`stageGrouped`, `stageUngrouped`, both `NEW`); `frontend/src/utils/reconciliationDrafts.ts::{buildDecisionDrafts,saveSummaryText}`; `frontend/src/types/reconciliation.ts::{StagedDecision,DecisionDraftRequest,SavedDecision}`; `frontend/src/stores/reconciliation.ts::{isStagedDecision,patchSavedDecisions}`.
  - **Current → required:** `StagedDecision` covers accepted, New and rejected. Add `{ status: 'grouped', parent_key, expected_curated_values? }` and `{ status: 'ungrouped', parent_key }`.
  - **Implementation:**
    - `reconciliationGroups.ts` derives each key's saved parent, staged parent, saved and staged children, and whether the row can be selected for grouping or chosen as a parent, from the preview rows and row drafts. The grid, dialog, pane and movement use it, so they apply the same rules.
    - `stageGrouped(keys, parentKey)` replaces each key's staged decision, sets `expected_curated_values` as `stage` does, and writes the browser draft once for the whole selection. `stageUngrouped(key, parentKey)` also works for a child that has no preview row.
    - `buildDecisionDrafts` sends both kinds with `parent_key` and without notes. `saveSummaryText` adds the grouped and ungrouped counts and names the rows in `dropped_notes`.
    - After a save, `applySavedResult` removes the saved-decision baseline of grouped and ungrouped keys. `patchSavedDecisions` updates `parent_key` and `group_child_keys`; a grouped row loses its status, target, notes and curated values, and an ungrouped row is `proposed` when it has candidates and has no status otherwise.
  - **Constraints:** Stored drafts without group entries still restore. A rejected batch keeps every staged entry. The pre-save comparison of saved decisions stays as it is; the server checks group membership.
  - **Validation:** `V-5`.

- [x] `T4.2` **Change:** Show groups in two levels in the grid.
  - **Target:** `ReconciliationGrid.vue::{baseRows,gridRows,gridData,columnDefs,rowClassRules,stats,shownStatus,renderActions}`; `frontend/src/utils/reconciliationReview.ts::isHiddenWhenReviewed` or its caller.
  - **Current → required:** Rows follow preview order. Each child, saved or staged, directly follows its parent, and stays there after column sorting through `postSortRows`. A child has an indented label, a `row-group-child` class, the text "Grouped under <parent label>", and the parent's saved or staged status. A parent shows its child count. A staged group or ungroup has the unsaved mark; a row with a staged ungroup stays under its parent until saved. The status filter and the chip counts use the parent's status for its children. **Hide reviewed** hides a group only when the parent would be hidden and no member has a staged change or row error. The quick filter still matches single rows. The Clear button also appears for a row with a sidecar alias.
  - **Constraints:** Keep row virtualization and update only the grid rows that change when something is staged.
  - **Validation:** `V-5`.

- [x] `T4.3` **Change:** Select many rows and add **Group under…**.
  - **Target:** `frontend/src/components/reconciliation/GroupUnderDialog.vue` (`NEW`); `ReconciliationGrid.vue::{rowSelection,showActiveRow,defaultColDef,onRowClicked,onCellKeyDown}`; `ReconciliationReview.vue`.
  - **Current → required:**
    - The active row is marked with its own `row-active` class instead of the grid selection.
    - When `grouping_available` is true, the grid offers checkboxes (`multiRow` selection, header checkbox over the filtered rows). Rows without a unique key, rows with errors, children and parents cannot be selected. Space selects the focused row and Enter reviews it. A checkbox click does not change the active row. A **Group under…** button shows the number of selected rows. When grouping is unavailable there is no selection, Space and Enter behave as today, and the reason is shown.
    - `GroupUnderDialog` searches all preview rows of the specification by label and business key, shows each possible parent's status and target, and excludes the selected rows, children and rejected rows. It works from the keyboard (type, arrow keys, Enter).
    - If a selected row has a saved or staged decision or notes, the dialog lists those rows with what will be removed, warns that the notes are not kept, and asks for confirmation. Curated values are shown with the Phase 2 discard confirmation and sent as `expected_curated_values`.
    - The dialog warns, without blocking, when members differ in another mapped matching property (columns named in the specification's `property_mappings`). It blocks when `group_foreign_key_columns` differ, naming the column; the server check remains the rule.
    - Confirming stages the changes with `stageGrouped` and clears the selection.
  - **Constraints:** Alt shortcuts keep working. Keep the existing tests of selection, movement and keyboard behavior passing, changing only assertions that read the grid selection as the active row.
  - **Validation:** `V-5`, `V-7`.

- [x] `T4.4` **Change:** Apply group rules in the decision pane, movement and the Clear dialog.
  - **Target:** `ReconciliationDecisionPane.vue`; `ReconciliationReview.vue::{hasKey,nextIndex,previousIndex}`; `ReconciliationView.vue::{removeDecisionExists,removeSidecarExists,removeSidecarProtected}` and the Remove saved row data dialog.
  - **Current → required:**
    - A child row's pane shows "Grouped under <parent label>" with the parent's status. Accept, New, Reject, notes and their shortcuts are off. A saved child offers **Ungroup**; **Clear staged** removes a staged group or ungroup. A staged ungroup says to save before deciding the row.
    - A parent row's pane lists its children by key and label, marking a child that is no longer in the source rows, and offers **Ungroup** for each saved child. Reject is off while the row has saved or staged children.
    - Movement skips child rows, saved or staged.
    - The Remove saved row data dialog cannot clear the decision of a parent with children and says to ungroup them first. It treats a sidecar alias like an approval.
  - **Constraints:** Rows outside groups behave as before, and so does the Phase 2 New form. **Manual link** stays available for parent and child rows; export applies the manual-link rules.
  - **Validation:** `V-5`.

**Completion evidence:** `V-5` passes, and the manual check `V-7` confirms **Group under…** stays usable with about 1,000 rows.

### Area 5: Document grouping

**Dependencies:** Areas 1–4.

- [x] `T5.1` **Change:** Update [the reconciliation guide](../../../other/RECONCILIATION_GUIDE.md) and [in-app help](../../../../frontend/src/components/reconciliation/reconciliationHelp.ts). Explain when grouping is offered, selecting rows, **Group under…**, **Ungroup**, saving group changes, which rows movement skips, the two-level rule, the foreign-key rule, what export writes for each parent decision, manual-link conflicts, catalog `3.2` and sidecar `2.2`, and that a New group cannot be submitted in a change request until Phase 6 ships. Record Phase 5 progress and results in this plan and the phase plan only after implementation.
  - **Validation:** `V-6`; check the wording against the shipped controls and messages.

**Completion evidence:** The guide and help describe the shipped behavior, and `make check-doc-links` passes.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
|---|---|---|---|
| `PH5-AC-1` (`P-AC-1`) | `T1.1`, `T2.2`–`T2.4`, `T4.1`–`T4.4` | `V-1`, `V-2`, `V-5`, `V-7` | Groups under undecided, accepted and New parents reload unchanged; an ungrouped child is undecided; the grid shows two levels and stays usable with about 1,000 rows. |
| `PH5-AC-2` (`P-AC-2`) | `T1.3`, `T2.1`, `T2.2`, `T3.1`, `T4.3` | `V-1`, `V-2`, `V-3`, `V-5` | `colour` rows with different `method_id` are rejected with `method_id` named; non-classifier entities show no **Group under…**. |
| `PH5-AC-3` (`P-AC-3`) | `T3.1`, `T3.2` | `V-3` | Each child has an owned, verified link to the parent's target ID. |
| `PH5-AC-4` (`P-AC-5`) | `T1.2`, `T2.2`, `T3.2`, `T3.3` | `V-1`, `V-3`, `V-4` | After ungroup and export, the sidecar has no alias for the former child. |
| `PH5-AC-5` (`P-AC-10`) | `T3.1` | `V-3` | Export fails with both keys named, and the sidecar bytes are unchanged. |
| `PH5-AC-6` (`P-AC-12`) | `T3.1` | `V-3` | Export fails with the key and the manual link's target named; an agreeing manual link is kept. |
| `PH5-AC-7` (`P-AC-13`) | `T2.2`, `T4.1`, `T4.3` | `V-2`, `V-5` | Moving a curated New row under a parent is rejected without confirmation and shows the values; ungrouping children keeps the parent's values. |

## Validation And Testing

Baselines were run on 2026-12-05 from the repository root, with the single review view Phase 3 changes in the worktree. New and changed protected routes use `authorized_client`. The Authority Service is stubbed through the existing export fixtures.

| ID | Command or method | Cases and assertions | Baseline |
|---|---|---|---|
| `V-1` (`VM-7`) | `uv run --no-sync pytest -q -p no:cacheprovider tests/reconciliation/test_grouping.py tests/reconciliation/test_mapping_sidecar.py tests/reconciliation/test_curation.py backend/tests/services/test_reconciliation_catalog_loading.py backend/tests/mappers/test_reconciliation_mapper.py` | `test_grouping.py` (`NEW`): foreign-key columns for `colour`-like and `feature_type`-like specs, and missing vs null vs value. Existing files: the `T1.1` and `T1.2` cases, including unchanged bytes for files without groups. | Pass: 68 tests in the four existing files; `test_grouping.py` not run (new). |
| `V-2` (`VM-7`) | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/services/test_reconciliation_service.py backend/tests/api/v1/test_reconciliation_decisions.py backend/tests/api/v1/test_reconciliation_decisions_batch.py backend/tests/api/v1/test_reconciliation_specifications.py` | Temporary catalog and sidecar with stubbed preview rows and a project target model. The `T2.1`–`T2.3` cases, each failure comparing catalog bytes before and after. | Pass: 180 tests. |
| `V-3` (`VM-8`) | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/api/v1/test_reconciliation_export.py` | Accepted parent with two children (links, verified once); parent skipped for an agreeing manual link still exports child links; New parent (approval with curated values plus two aliases); undecided parent (nothing written, earlier child links removed); ungroup and re-export (alias removed); no-change re-export writes nothing; missing parent row; manual link to another target; manual link under a New parent; foreign-key difference. Failures compare sidecar bytes. | Pass: 48 tests together with the `V-4` files. |
| `V-4` | `uv run --no-sync pytest -q -p no:cacheprovider backend/tests/api/v1/test_mapping.py backend/tests/services/test_mapping_write_coordination.py` | Entity response lists aliases; deleting a key removes its alias; owned alias reported as protected. | Pass: see `V-3`. |
| `V-5` (`VM-9`) | `pnpm --dir frontend test:run src/components/reconciliation src/composables/__tests__/useReviewDrafts.test.ts src/utils/__tests__/reconciliationDrafts.test.ts src/utils/__tests__/reconciliationReview.test.ts src/utils/__tests__/reconciliationGroups.test.ts src/stores/__tests__/reconciliation.test.ts` | `reconciliationGroups.test.ts` (`NEW`): saved and staged parents and children, selectable rows, possible parents. Drafts and store: both new kinds are staged, restored after a remount, sent without notes and patched after a save; a rejected batch keeps them. `GroupUnderDialog.test.ts` (`NEW`): search and keyboard choice, excluded rows, confirmation list with the notes warning, curated discard values, local foreign-key block, property warning. Grid and review view, with the real AG Grid: 300 selected rows grouped and saved in one request; children follow parents after a sort; status filter and **Hide reviewed** keep groups whole; Space selects and Enter reviews; movement skips children; no selection when grouping is unavailable. Pane: child and parent rules, **Ungroup** including a child missing from the source rows, shortcuts off on a child. View: the Clear dialog on a parent and on a row with an alias. | Pass: 255 tests in 14 existing files in three consecutive runs. An earlier run failed one test in `ReconciliationDecisionPane.test.ts` that checks late search responses; the two new files are not run. |
| `V-6` | `make check-schemas`; `uv run --no-sync pytest -q -p no:cacheprovider tests/scripts/test_generate_schemas.py backend/tests/authorization/test_route_authentication.py`; `make check-layer-imports`; `pnpm --dir frontend exec vue-tsc --noEmit`; `pnpm --dir frontend test:run`; `pnpm --dir frontend lint`; `make check-doc-links`; `git diff --check` | Generated schema matches DTOs, with a schema assertion for `groups`; route inventory unchanged; all frontend tests pass; no layer, type, lint-error, link or whitespace errors. | Pass: schemas in sync, 150 schema and route tests, layer imports, `vue-tsc` and doc links. Full frontend run and lint: 1334 tests pass and 0 errors with 10 warnings in the single review view Phase 3 record; not rerun here. |
| `V-7` (`VM-10`) | Manual: `make backend-run` and `make frontend-run`. In a project whose target model marks `feature_type` as `classifier`, create a `feature_type` specification over about 1,000 source rows (a CSV source with generated labels is sufficient). In the review view, filter, select 200 or more rows, choose **Group under…**, pick a parent from the keyboard, select **Save**, and reload. | Dialog opens and search responds without noticeable delay; save completes in one request; after reload, children sit under the parent and the status filter keeps the group together. Record row count, selection size and observed times in the execution record. | Not run: requires the implemented feature. |

## Deliverables

| Deliverable | Targets | Tasks | Completion evidence |
|---|---|---|---|
| Group and alias storage | `src/reconciliation/{model,mapping_model,mapping_manager}.py`; `backend/app/models/reconciliation.py`; `backend/app/mappers/reconciliation_mapper.py`; `backend/app/services/reconciliation/mapping_manager.py`; `frontend/src/schemas/reconciliationSchema.json` (generated) | `T1.1`, `T1.2` | `V-1`, `V-6` |
| Group helpers | `src/reconciliation/grouping.py` (`NEW`) | `T1.3` | `V-1` |
| Group saves, write guards and preview | `backend/app/services/reconciliation/service.py`; `backend/app/models/reconciliation.py` | `T2.1`–`T2.4` | `V-2` |
| Group export | `backend/app/services/reconciliation/service.py`; `backend/app/models/reconciliation.py::ExportToMappingResult` | `T3.1`, `T3.2` | `V-3` |
| Mapping API aliases | `backend/app/services/mapping_service.py`; `backend/app/models/mapping.py`; `backend/app/api/v1/endpoints/mapping.py` | `T3.3` | `V-4` |
| Review view | `frontend/src/components/reconciliation/{ReconciliationReview,ReconciliationGrid,ReconciliationDecisionPane,ReconciliationView}.vue`; `frontend/src/components/reconciliation/GroupUnderDialog.vue` (`NEW`); `frontend/src/utils/reconciliationGroups.ts` (`NEW`); `frontend/src/utils/{reconciliationDrafts,reconciliationReview}.ts`; `frontend/src/composables/useReviewDrafts.ts`; `frontend/src/{api,stores,types}/reconciliation.ts` | `T4.1`–`T4.4` | `V-5`, `V-7` |
| Tests | `tests/reconciliation/test_grouping.py` (`NEW`); `frontend/src/components/reconciliation/__tests__/GroupUnderDialog.test.ts` (`NEW`); `frontend/src/utils/__tests__/reconciliationGroups.test.ts` (`NEW`); existing files in `V-1`–`V-5` | `T1.1`–`T4.4` | `V-1`–`V-6` pass |
| Documentation | `docs/other/RECONCILIATION_GUIDE.md`; `frontend/src/components/reconciliation/reconciliationHelp.ts`; this plan and the phase plan (progress and results) | `T5.1` | `V-6` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | `V-1` and `V-6` schema checks pass. |
| Area 2 | Done | Area 1 | `V-2` passes. |
| Area 3 | Done | Areas 1, 2 | `V-3` and `V-4` pass. |
| Area 4 | Done | Areas 2, 3; single review view Phase 3 in `dev` | `V-5` and `V-7` pass. |
| Area 5 | Done | Areas 1–4 | Guide and in-app help updated; `make check-doc-links` passes. |

## Definition Of Done

- [x] Each of `PH5-AC-1` to `PH5-AC-7` has passing results for the validation IDs listed in the coverage table.
- [x] `V-7` is recorded with row count, selection size and observed behavior.
- [x] Catalogs and sidecars without groups or aliases load and save unchanged (`P-AC-11`).
- [x] Accepted and New decisions outside groups, manual links, Phase 2 curation and export behave as before.
- [x] The generated schema, mapping API types, guide, in-app help and both plans match the implemented behavior.
- [x] Deviations are recorded in an execution record in this plan.

## Execution Record

Implemented on 2026-12-05 on `dev` at `19863816`, in the worktree, not committed.

### Validation results

| ID | Result |
|---|---|
| `V-1` | Pass: 110 tests. |
| `V-2` | Pass: 213 tests. |
| `V-3` | Pass: 34 tests. |
| `V-4` | Pass: 31 tests. |
| `V-5` | Pass: 286 tests in 16 files. |
| `V-6` | Pass: schemas in sync with a new assertion for `groups`; 151 schema and route tests; layer imports; `vue-tsc`; 1365 frontend tests in 93 files; doc links; `git diff --check`. Frontend lint, run without `--fix` for the final count: 0 errors, 7 warnings, all in files this phase does not change. |
| `V-7` | Pass: see below. |

Beyond the planned checks, the full Python suite (`tests` and `backend/tests`) gave 6153 passed, 37 skipped and 2 failed. Both failures are in `backend/tests/mappers/test_project_mapper_file_path_integration.py`, which writes a mapping sidecar with version `1`. They fail the same way on an unchanged checkout of `19863816`.

`make lint` stops at `ruff` on a line-length error in `backend/tests/ingesters/test_sead_change_request_sql_builder.py`. `make pylint` reports four `unidiomatic-typecheck` messages and one `use-implicit-booleaness-not-comparison` message on lines from commit `307e27f4`. The other `make lint` steps pass.

### `V-7` manual check

Run in headless Chromium against a separate backend, frontend and project folder. The project had a `fixed` `feature_type` entity with 1000 generated rows (not a CSV source) and the SEAD standard target model. The Authority Service was unreachable, which grouping does not need.

| Step | Observed |
|---|---|
| Open the review view | 0.9 s |
| Quick filter, then select all filtered rows | 272 rows; under 0.1 s |
| Open **Group under…** | 0.1 s; 728 possible parents, first 100 listed |
| Type the parent label | 0.05 s for 17 characters |
| Choose the parent with **Enter** | 0.2 s until staged |
| **Save** | 0.8 s; one request with 273 drafts (272 grouped, one New parent) |
| Reload | Children directly under the parent |
| **New** status filter, then sort by label | 273 rows, group kept together under both |

The check found that AG Grid placed the checkbox column after the pinned columns. The column is now pinned first, and a grid test covers it.

Remaining observation: in a 1700 px window the label column truncates the "Grouped under …" text. The full text is in the cell tooltip and the decision pane, and the column can be widened.

### Deviations and additions

- Groups are stored in a `groups` section of each specification, as planned above; the proposal and phase plan describe child decisions that name the parent.
- Decided during implementation: a link written for a key that has an alias (manual link, fixed-entity save or materialization) removes the alias. Without this rule the sidecar could not be loaded again. The next export rejects the group and names the manual link.
- `backend/app/api/v1/endpoints/reconciliation.py` changed although no task names it: both catalog PUT routes pass whether the catalog has groups to the version check.
- The mapping entry delete response gained `deleted_alias`.
- Export row validation was reorganized so that group checks and New-row checks load the target rows once.
- The checkbox column is pinned left (`selectionColumnDef`), and the label column is wider (260 px).
- The grouped row's label is indented, not its business key.
- Tests changed outside the files listed in `V-1` to `V-5`: `tests/scripts/test_generate_schemas.py` (the `groups` assertion) and `backend/tests/integration/test_feature_type_reconciliation_workflow.py` (its exact count assertion includes the new `grouped` field).
- One existing review view test now reads the `row-active` class instead of the grid selection.
- `frontend/src/components.d.ts` was regenerated and lists `GroupUnderDialog`.

## Risks And Open Questions

- **New groups cannot be submitted before Phase 6.** The change request does not read aliases, so a child of a New parent has no approval and blocks submission, as an unapproved New row does today. This keeps the application safe but means grouping under New parents is not useful for submission until Phase 6. State this in the guide (`T5.1`).
- **Rollback.** An older release rejects catalog `3.2` and sidecar `2.2`, by design. Back up project files before release.
- **Groups outside decisions.** Any code that builds an `EntityResolutionSet` must carry `groups`; today only `ReconciliationMapper` does. Any code that adds a decision for a key must respect `EntityResolutionSet.add`'s child check. If implementation finds another such place, stop and report it rather than changing the storage design.
- **Dropped notes.** Notes on a row that is grouped are removed after the warning and cannot be restored except from a backup of the catalog.
- **Deviation from the proposal and phase plan.** Both describe children as decisions naming their parent. Record the separate `groups` section as a deviation in the execution record and in the phase plan's Phase 5 status when the phase is implemented.
- **Grid order with filters and sorting.** Children are kept after their parent by ordering the rows and with `postSortRows`; the quick filter can still show a child without its parent. The child's "Grouped under" text names the parent in that case.
- **Selection no longer marks the active row.** Existing review-view and grid tests that read the grid selection must read the `row-active` class. If another behavior depends on the single-row selection, stop and report it.
- **Missing members.** A child that left the source rows blocks export of its group and further grouping under that parent. The parent's pane lists it so it can be ungrouped. If the parent left the source rows, each child offers **Ungroup**.
- **Execution handoff:** If source, tests or the phase plan conflict with this plan, stop and report the evidence instead of choosing a different design.
