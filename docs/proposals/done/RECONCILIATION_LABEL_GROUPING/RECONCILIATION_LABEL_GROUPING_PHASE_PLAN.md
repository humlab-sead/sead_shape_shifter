# Reconciliation Label Grouping — Phase Plan

Source: [Group Variant Labels And Curate New Entities During Reconciliation](RECONCILIATION_LABEL_GROUPING.md)

## Summary

Deliver the proposal in six phases. Phases 1 to 3 give reviewers curated New rows and make submissions safe to repeat, without groups; Phases 2 and 3 can be implemented in either order. Phase 4 adds the same-batch reference to SIMS in the Authority Service and can run in parallel with Phases 1 to 3. Phases 5 and 6 add groups, first in reconciliation and export, then in the change request.

The application works after each phase. Duplicate rows for variant labels stop after Phase 6.

## Problem

Variant labels for one classifier are reconciled as separate rows, so each label marked New becomes its own SEAD row. New rows also copy the source label as written, with no way to curate it.

## Scope

In scope: the proposal's first delivery, meaning file format versions, curated values, uniqueness checks, repeated submissions, the SIMS same-batch reference, grouping with **Group under…** and **Ungroup**, export of groups, and one inserted row per New group.

Out of scope: the proposal's later steps (drag and drop, suggestions from text rules, LLM suggestions), which are planned separately when selected, and the proposal's non-goals and follow-up.

## Current Position

Verified on `dev`:

- A New (`local-only`) decision carries no values. The change request inserts the normalized source row as it is.
- Export removes obsolete owned links and approvals, leaves a committed approval unchanged, and skips accepted keys that have a manual link.
- The mapping sidecar declares `version: "2.0"`. Its loader compares file contents for optimistic locking but does not check the format version, and unknown fields are dropped on save.
- The reconciliation service does not read the project's target model. The curation form, the classifier check and the uniqueness check all need it.
- The ingester receives each SIMS outcome, including whether SIMS minted or matched, but marks every New row with a returned ID as newly allocated. The collision check fails if that ID already exists in SEAD, and it checks target IDs only.
- SIMS processes a resolve batch as one unit, binds accepted links through `approved_aggregate_id`, and allows many source identities per tracked identity. It has no way for one request to share the identity of another request in the same batch.
- The ingester projects foreign keys through each row's resolved target ID, so rows that share an ID produce the same foreign key value.

Assumption: curation, grouping and the uniqueness check are available only for specifications whose project has a resolved target model. This follows from the proposal's decision to build the form and checks from the target model.

## Phase Plan

### Phase 1: File Format Versions

**Goal**

The reconciliation catalog and the mapping sidecar have format versions that the application checks on load.

**Focus**

- new format versions for both files
- rejecting a file whose version is newer than the application supports, without overwriting it
- writing the new version only when a file contains fields that need it

**Depends On**

- the proposal

**Outputs**

- format versions that Phases 2 and 5 use for curated values, groups and aliases

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-15`) A catalog or mapping sidecar with a newer format version than the application supports is rejected on load, with a message naming the file and version, and the file is left unchanged.
- `PH1-AC-2` (from `P-AC-11`) Catalogs and sidecars in the current versions load and save without format changes.

**Validation Milestones**

- `VM-1` Load and save tests for current-version files and for a file with a newer version cover `PH1-AC-1` and `PH1-AC-2`.

**Task-Plan Handoff**

- Source criteria: `P-AC-11`, `P-AC-15`.
- Ship before or with any change that writes the new fields.
- The existing optimistic-locking check on the sidecar must keep working.

**Readiness**

Ready for a task plan.

**Status**

Implemented 2026-12-04; see the [task plan](RECONCILIATION_LABEL_GROUPING_PHASE_1_TASK_PLAN.md#execution-record). Check deployed sidecars for a `version` other than `"2.0"` before release.

Deviation: Phase 1 adds only the version check. It adds no new format version and no conditional writing of one, because no new fields exist yet. Phase 2 adds the first new version with curated values. `PH1-AC-1` and `PH1-AC-2` are unaffected.

### Phase 2: Curated Values And Uniqueness

**Goal**

A reviewer can enter curated values when marking a row New, and the change request inserts them after checking the entity's unique sets.

**Focus**

- curated values stored on the New decision, and the curation form built from the target model
- checks with the existing target model rules, and the duplicate-name warnings
- confirmation before curated values are discarded when the New decision is replaced
- export of curated values with the approval, including rewriting a committed approval whose values changed
- the ingester applying curated values to the inserted row
- uniqueness checks: between New rows at export, and against existing SEAD rows at submission

**Depends On**

- Phase 1 format versions
- access to the project's target model from the reconciliation service

**Outputs**

- curated values on New decisions and approvals, which Phase 5 moves to group parents
- a uniqueness check on rows to be inserted, which Phase 6 applies to groups

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-4`) A reviewer can enter curated values when marking a row New; the form excludes the public ID, foreign keys and generated columns; values are checked with the target model rules; the inserted SEAD row contains them.
- `PH2-AC-2` (from `P-AC-5`) After curated values are edited and exported again, the mapping sidecar holds the new values.
- `PH2-AC-3` (from `P-AC-13`) Replacing a New decision that has curated values discards them only after the reviewer confirms, and the discarded values are shown.
- `PH2-AC-4` (from `P-AC-14`) Two New rows with the same unique-set values block export and the message names both keys; a row whose unique-set values match an existing SEAD row blocks submission. Composite unique sets are checked on all their columns.
- `PH2-AC-5` (from `P-AC-11`) A New row without curated values is inserted with its source values, as before.

**Validation Milestones**

- `VM-2` Reconciliation service and export tests cover storing, checking, discarding and re-exporting curated values (`PH2-AC-1` to `PH2-AC-3`).
- `VM-3` Change request tests with curated and uncurated New rows, and with duplicates within the batch and against a stubbed target database, cover `PH2-AC-1`, `PH2-AC-4` and `PH2-AC-5`.
- `VM-4` A frontend test of the curation form and the discard confirmation covers the user-visible part of `PH2-AC-1` and `PH2-AC-3`.

**Task-Plan Handoff**

- Source criteria: `P-AC-4`, `P-AC-5`, `P-AC-11`, `P-AC-13`, `P-AC-14`.
- Curated values apply only to inserted rows. They are prefilled from the source row and do not change normalized data.
- The name warnings are guidance; the unique-set check is the rule.
- The uniqueness check uses the collision checker's existing row-exists check.
- Without a resolved target model, curation is unavailable and New rows behave as today.
- If Phase 3 is implemented first, add a test that a New row referencing an existing SEAD row (Phase 3) receives no curated values.

**Readiness**

Ready for a task plan.

**Status**

Implemented on 2026-12-04. `PH2-AC-1` through `PH2-AC-5` have supporting implementation and validation results; see the [Phase 2 execution record](RECONCILIATION_LABEL_GROUPING_PHASE_2_TASK_PLAN.md#execution-record). Checks `V-1` through `V-6` pass.

### Phase 3: Submission After An Earlier Attempt

**Goal**

The change request decides from the SIMS outcome and the target database whether a New row is inserted or references an existing row.

**Focus**

- passing the SIMS outcome, minted or matched, to identity resolution
- referencing the existing row, without curated values, when SIMS matched and the row exists
- reporting that outcome in the result
- keeping the error when a freshly minted ID already exists in SEAD

**Depends On**

- None for implementation. A referenced row is left out of the change package, so no curated values can reach it. Whichever of Phase 2 or Phase 3 lands second adds the test that a referenced row receives no curated values.

**Outputs**

- row handling for repeated submissions that Phase 6 applies to groups

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-9`) A submission repeated before the earlier one was deployed inserts the row once and mints no additional ID.
- `PH3-AC-2` (from `P-AC-9`) A submission after the earlier one was deployed references the existing row, inserts nothing, does not apply curated values, and reports this in the result.
- `PH3-AC-3` (from `P-AC-11`) A freshly minted ID that already exists in SEAD still blocks the submission.

**Validation Milestones**

- `VM-5` Change request tests cover the four combinations of SIMS outcome and existing row, using a stubbed SIMS client and target database (`PH3-AC-1` to `PH3-AC-3`).

**Task-Plan Handoff**

- Source criterion: `P-AC-9`, `P-AC-11`.
- This changes behavior for every New row, not only groups.
- Changes to an existing SEAD row stay out of scope.

**Readiness**

Ready for a task plan.

**Status**

Implemented on 2026-12-04 in the current worktree. `PH3-AC-1` through `PH3-AC-3` have supporting implementation and validation results; see the [Phase 3 execution record](RECONCILIATION_LABEL_GROUPING_PHASE_3_TASK_PLAN.md#execution-record). Phase 2 curation changes are also present in the worktree, and the Phase 3 referenced-row test confirms curated values are not applied.

### Phase 4: SIMS Same-Batch Reference

**Goal**

A SIMS resolution request can name another request in the same batch as the identity it shares, and SIMS applies the proposal's binding rules to such groups.

**Focus**

- the request field and its validation in the Authority Service
- minting one identity per group, or reusing the one identity that bound members share
- rejecting the batch for different existing identities or unresolved proposed bindings
- the matching request model in the Shape Shifter SIMS client

**Depends On**

- the proposal; independent of Phases 1 to 3

**Outputs**

- a deployed Authority Service that Phase 6 can call

**Acceptance Criteria**

- `PH4-AC-1` (from `P-AC-7`) A batch with a new group binds every member to one tracked identity and mints only one ID.
- `PH4-AC-2` (from `P-AC-8`) When bound members share one identity, the remaining members are bound to it and nothing is minted.
- `PH4-AC-3` (from `P-AC-8`) When members are bound to different identities, or a member has an unresolved proposed binding, the whole batch is rejected and the affected source keys are named.
- `PH4-AC-4` (from `P-AC-11`) Batches without same-batch references behave as before.

**Validation Milestones**

- `VM-6` Authority Service tests against its identity database cover each binding case and a replayed batch (`PH4-AC-1` to `PH4-AC-4`).

**Task-Plan Handoff**

- Source criteria: `P-AC-7`, `P-AC-8`, `P-AC-11`.
- The task plan belongs in the Authority Service repository, with a small client-model change in Shape Shifter.
- Keep the existing `approved_aggregate_id` binding and the conflict checks for bound source identities.

**Readiness**

Ready for a task plan.

**Status**

Implemented, merged and deployed on 2026-12-04; see the [task plan execution record](RECONCILIATION_LABEL_GROUPING_PHASE_4_TASK_PLAN.md#execution-record). `PH4-AC-1` through `PH4-AC-4` have passing results, including the Authority Service database tests (37 passed, 1 skipped). The deployed Authority Service reports `shared_identity_requests: true`.

Deviations: the task plan is kept beside this phase plan, not in the Authority Service repository. A follow-up change also handles requests that resolve to one source identity as one group, so a binding set can hold fewer bindings than the batch has requests.

### Phase 5: Groups In Reconciliation And Export

**Goal**

A reviewer can group and ungroup classifier rows, and export writes groups to the mapping sidecar.

**Focus**

- a `groups` section on each specification that lists each parent's child keys, with the grouping rules
- the classifier check and the foreign-key check on group members
- **Group under…**, **Ungroup**, and a two-level display in the review view, with group changes staged and saved with other decisions
- curated values on the parent's New decision, using the Phase 2 discard confirmation
- export: links for children of an accepted parent, aliases for children of a New parent, alias removal, manual-link conflicts, and rejection of broken groups

**Depends On**

- Phase 1 format versions
- Phase 2 curated values

**Outputs**

- groups in the catalog and aliases in the mapping sidecar, which Phase 6 reads

**Acceptance Criteria**

- `PH5-AC-1` (from `P-AC-1`) A reviewer can group rows under a parent that is undecided, accepted or New, and ungroup them; an ungrouped child is undecided; groups persist after reload.
- `PH5-AC-2` (from `P-AC-2`) A group whose members differ in a foreign-key column of the target entity cannot be saved, and the message names the column. Grouping is not offered for entities whose role is not `classifier`.
- `PH5-AC-3` (from `P-AC-3`) Children of an accepted parent export as links to the parent's target ID.
- `PH5-AC-4` (from `P-AC-5`) After a group is ungrouped and exported, its aliases are gone.
- `PH5-AC-5` (from `P-AC-10`) Export rejects a group whose child's parent key is missing from the source rows, and names the keys.
- `PH5-AC-6` (from `P-AC-12`) Export rejects a group when a member has a manual link to a different target, or any manual link when the parent is New, and names the key.
- `PH5-AC-7` (from `P-AC-13`) Moving a New parent under another row, or ungrouping it, discards its curated values only after confirmation.

**Validation Milestones**

- `VM-7` Reconciliation service tests cover the grouping rules, eligibility checks and persistence (`PH5-AC-1`, `PH5-AC-2`, `PH5-AC-7`).
- `VM-8` Export tests cover accepted, New and undecided parents, ungroup and re-export, missing parents and manual-link conflicts (`PH5-AC-3` to `PH5-AC-6`).
- `VM-9` Frontend tests cover **Group under…** on many rows, **Ungroup**, the two-level display, and parent and child rows in the decision pane (`PH5-AC-1`, `PH5-AC-7`).
- `VM-10` A manual check with about 1,000 feature type rows confirms that **Group under…** remains usable (`PH5-AC-1`).

**Task-Plan Handoff**

- Source criteria: `P-AC-1`, `P-AC-2`, `P-AC-3`, `P-AC-5`, `P-AC-10`, `P-AC-12`, `P-AC-13`.
- Two levels only; there is no swap action.
- Grouping requires a resolved target model.
- How the two-level display is built in AG Grid Community is an implementation choice for the task plan.
- Aliases use the same owner and commit fields as links and approvals, and the same ownership and version checks.

**Readiness**

Ready for a task plan.

**Status**

Task plan validated on 2026-12-05 and re-planned the same day against the [single review view](../RECONCILIATION_SINGLE_REVIEW_VIEW/RECONCILIATION_SINGLE_REVIEW_VIEW.md); see the [Phase 5 task plan](RECONCILIATION_LABEL_GROUPING_PHASE_5_TASK_PLAN.md). Implemented on 2026-12-05, not yet merged; validation results are in the task plan's execution record.

During implementation one rule was added: a link written for a key that has an alias removes the alias, and the next export of that group rejects a manual link that conflicts with it.

Deviation: the proposal stores a child as a decision that names its parent's key. The task plan instead stores groups in a separate `groups` section of each specification, mapping each parent key to its child keys. A grouped row has no decision entry, and grouping a row drops its notes after a warning. Several write paths rebuild decisions and copy only some fields, and a child stored as a `proposed` entry would be removed by the empty-entry cleanup and rewritten by auto-reconcile. The grouping rules, the acceptance criteria and the aliases written to the mapping sidecar are unchanged.

### Phase 6: Groups In The Change Request

**Goal**

A New group produces one inserted SEAD row, and every label's source key is bound to its ID in SIMS.

**Focus**

- reading aliases from the mapping sidecar into the ingester's inputs
- one SIMS batch with same-batch references from children to the parent
- resolving child rows to the parent's ID and inserting only the parent row
- applying Phase 2 uniqueness and Phase 3 repeated-submission handling to groups
- blocking children whose parent is absent or unapproved

**Depends On**

- Phase 4 deployed in the Authority Service used for submission
- Phase 5 aliases in the mapping sidecar
- Phases 2 and 3

**Outputs**

- the complete first delivery of the proposal

**Acceptance Criteria**

- `PH6-AC-1` (from `P-AC-6`) A New group produces exactly one inserted target row, and foreign keys from all its labels refer to that row.
- `PH6-AC-2` (from `P-AC-7`) SIMS binds every source key of a New group to one tracked identity, and only one ID is minted.
- `PH6-AC-3` (from `P-AC-3`) Children of an accepted parent are bound in SIMS to the parent's target ID.
- `PH6-AC-4` (from `P-AC-8`) A binding conflict between group members rejects the submission and names the affected keys.
- `PH6-AC-5` (from `P-AC-9`) Repeating a group's submission before and after deployment follows the Phase 3 rules for the group's one row.
- `PH6-AC-6` (from `P-AC-10`) A child whose parent is absent or unapproved blocks the submission and names the keys.
- `PH6-AC-7` (from `P-AC-11`) Projects without groups produce the same change request as before.

**Validation Milestones**

- `VM-11` Change request tests with a stubbed SIMS client cover one inserted row, shared foreign keys, accepted children, broken groups and unchanged projects (`PH6-AC-1`, `PH6-AC-3`, `PH6-AC-6`, `PH6-AC-7`).
- `VM-12` An end-to-end run against a test Authority Service with the Phase 4 change covers binding, conflicts and repeated submissions for a group (`PH6-AC-2`, `PH6-AC-4`, `PH6-AC-5`).

**Task-Plan Handoff**

- Source criteria: `P-AC-3`, `P-AC-6` to `P-AC-11`.
- Reuse the existing foreign-key projection; do not add foreign-key handling for children.
- Normalized tables keep one row per label.

**Readiness**

Ready for a task plan once Phase 4 is deployed to a test Authority Service.

**Status**

Implemented on 2026-12-05, not yet merged; see the [Phase 6 task plan](RECONCILIATION_LABEL_GROUPING_PHASE_6_TASK_PLAN.md#execution-record). `VM-11` passed with stubs. `VM-12` passed against a local Authority Service with a disposable database and a test identity policy.

Releasing New groups for `feature_type` also depends on [Allow The Change Request To Insert New Classifier Rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md). On 2026-12-05 the instance on port 8024 reported `allocate_new: true` for `feature_type`, but still `auto_confirm: false`; that proposal's other requirements were not checked.

## Cross-Phase Rules

- Keep each phase shippable: an application without groups or curated values must behave as before after every phase.
- Ship the Phase 1 version check before or with any change that writes new fields.
- Curation, grouping and the uniqueness check require a resolved target model; without one, the feature is not offered and existing behavior applies.
- Release Phase 6 only after Phase 4 is deployed to the Authority Service that the deployment uses.
- Update the reconciliation user documentation in the phase that makes a feature visible to reviewers (Phases 2 and 5).

## Validation Strategy

- Unit and service tests for each phase's rules, as listed in its validation milestones.
- Change request tests with stubbed SIMS and target database for Phases 2, 3 and 6.
- Authority Service tests against its identity database for Phase 4.
- One end-to-end run with grouped feature type labels after Phase 6.
- Each phase passes the repository's existing test suites for the areas it changes.
