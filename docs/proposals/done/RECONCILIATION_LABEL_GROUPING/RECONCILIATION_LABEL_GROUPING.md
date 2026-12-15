# Group Variant Labels And Curate New Entities During Reconciliation

## Status

- **Implemented** (branch `feat/submit-reconciliation-label-groups`; merged in [PR #909](https://github.com/humlab-sead/sead_shape_shifter/pull/909)).
- Scope: grouping and curation through reconciliation export and the SEAD change request; a New group creates one SEAD row and binds all label keys to its ID in SIMS, while children of accepted parents bind to the parent's target.
- Goal: create one curated SEAD row for one new entity, even when the source records it under several labels
- Validation: phase plans record passing Core, backend, and frontend suites, static checks, and opt-in local Authority Service end-to-end tests; the post-review planner and project-ingester suites and Python lint and format checks also passed.
- Remaining follow-up: drag-and-drop and suggested groups remain later work. New classifier rows still require a compatible project target model and SIMS allocation and binding-set settings.

## Summary

Let a reviewer place a reconciliation row under another row of the same specification, meaning "these labels name the same entity". The parent row holds the decision and the child rows follow it. When a reviewer marks a row or group as New, they also enter the values the new SEAD row will have, such as its name and description, instead of copying the source label as written.

The change request mints one SEAD ID for a new group. SIMS records every label's source key as pointing to that ID. The first delivery uses a **Group under…** action and a two-level display. Drag and drop and suggested groups are later steps that build on it.

## Problem

A source can contain many spellings, abbreviations, and alternative names for one concept. In the case that prompted this proposal, reconciling feature types produces more than 900 distinct recorded labels, and most are likely to be new feature types.

Reconciliation handles each distinct business key on its own:

- A reviewer cannot record that two labels mean the same thing.
- Each label marked New gets its own approval and its own allocated ID, so the change request inserts one row per label.
- The target model's unique set on `feature_type_name` does not catch this, because the variants are different strings.

For existing SEAD records the problem is smaller: the reviewer can accept the same target for each variant, and no new row is created. It is still repeated work. For new records it puts duplicate types into SEAD, where they are expensive to clean up after other data refers to them.

A second problem affects every New row, grouped or not: the new SEAD row takes its values from the source row as written. A reviewer cannot correct a misspelling, expand an abbreviation, or write a description that makes sense outside this dataset.

Both problems matter most for classifiers. SEAD uses classifiers to search and compare across datasets, so a classifier must be one row with a name and description that are not specific to one source.

## Scope

- Grouping rows within one reconciliation specification, before or after the parent has a decision.
- Entering curated values for a New row or group.
- Persisting groups and curated values, and carrying them through Export to Mapping.
- Minting one ID per new group and binding all of its source keys in SIMS.
- A two-level group display with **Group under…** and ungrouping.
- Later steps: drag and drop, and suggested groups from text rules and an LLM.

## Non-Goals

- Changing source data or source labels in the project.
- Storing variant labels as synonyms in SEAD. A data provider can keep the recorded text elsewhere, for example in sample descriptions.
- Grouping across specifications, entities, or projects.
- Hierarchies of types (broader and narrower concepts). A child is the same entity as its parent, not a subtype.
- Editing existing SEAD records. Curated values apply only to rows that the change request inserts.
- Merging rows in normalized output for other dispatchers, such as Excel or CSV.
- Changing how candidate search matches labels.
- Showing matches that SIMS already holds when a later import from the same provider is reconciled. This belongs in a follow-up proposal.

## Current Behavior

Verified on `dev` in the Shape Shifter and Authority Service code:

- Reconciliation decisions are addressed by encoded business key. A decision is `proposed`, `accepted`, `rejected`, or `local-only` (shown as New). No decision refers to another decision, and a New decision carries no values.
- Export to Mapping writes accepted decisions as links, and local-only decisions as approvals, to `shapeshifter.mapping.yml`. In the same save it removes links and approvals that the specification owns but no longer decides, and it checks the sidecar version. An approval that is already committed for the same owner is left unchanged. An accepted key that already has a manual link (a link without an owner) is skipped, and the manual link is kept.
- For a reconciled entity, the change request ingester allocates an ID for each row that has no public ID and whose key has a local-only approval. Rows without an approval are blocked. The inserted row uses the values from the normalized source row.
- The ingester projects foreign keys by looking up the parent row's `system_id` and using that row's resolved target ID. Several parent rows that resolve to the same target ID therefore produce the same foreign key value.
- When SIMS returns an ID for a New row, the ingester marks the row as newly allocated and inserts it, whether SIMS minted the ID now or matched an earlier binding. The collision check then reports an error if a row with that ID already exists in SEAD. It checks target IDs only, not the entity's `unique_sets`; its database interface can already check whether a row with given column values exists.
- Accepted links are sent to SIMS with `approved_aggregate_id`. SIMS binds that source identity to the existing tracked identity for the ID and refuses to allocate a replacement.
- SIMS processes a resolve batch as one unit. It rejects a request whose source identity is already bound to a different identity, or has an unresolved proposed binding.
- The SIMS schema allows many source identities to be bound to one tracked identity: a binding is unique only per binding set and source identity. A source identity can hold only one key of each type, so each label must be its own source identity.
- The target model records, for each column, its type, nullability, whether it is `generated`, and its `allowed_values`. Some classifiers have foreign keys in their unique sets; for example `colour` is unique on `[method_id, colour_name]`.
- The mapping sidecar declares `version: "2.0"`, but the loader does not check the version, and the models drop fields they do not know. A file written by a newer version can be loaded, and the next save then removes the newer fields.
- `replacements` in the project YAML can rewrite variant labels to one spelling before reconciliation.

## Proposed Design

### Grouping rule

- A group has one parent and one or more children. There are exactly two levels: a child cannot have children, and a parent cannot itself be a child.
- A child has no target or New decision of its own. It follows the parent, including later changes to the parent's decision.
- The parent can be undecided, accepted, or New. Grouping can therefore be done before reconciliation to reduce the number of rows to review.
- Moving a row that already has its own decision under a parent requires confirmation, and replaces that decision.
- An ungrouped child becomes undecided.
- A parent with children cannot be deleted or marked rejected until the children are ungrouped.
- To choose a different parent, the reviewer ungroups and regroups. There is no separate swap action. See [Curating a new entity](#curating-a-new-entity) for what happens to curated values.

### Which rows can be grouped

The change request inserts only the parent row of a New group, so any value that differs between members is lost. Grouping is therefore limited to rows that can share one inserted row:

- All members of a group must have equal values in every foreign-key column of the target entity. For `colour`, two labels with different `method_id` values cannot be grouped. The review view blocks such a group and names the differing column.
- Grouping is offered only for entities whose target model role is `classifier`.
- The review view warns, without blocking, when other mapped matching properties differ between members. Equal or similar labels do not by themselves establish identity.

### Curating a new entity

When the reviewer marks a row or group as New, the review view opens a form for the values of the new SEAD row. The reviewer is deciding that the entity is new at that moment, and has the source label, its group, and the search results for existing records in view, so this is the most efficient place to curate it.

- The form shows the target model columns of the entity, except the public ID, foreign keys, and `generated` columns. For `feature_type` these are `feature_type_name` and `feature_type_description`.
- Values are prefilled from the parent's source row. The reviewer can keep or edit them.
- Values are checked with the existing target model rules: required columns, nullability, type, and `allowed_values`.
- The review view warns when the curated name equals the name of an existing SEAD record, or of another New row in the same specification. Both usually mean the row should be accepted or grouped instead. These warnings are early guidance; the uniqueness check below is the rule.
- Rows with status New can be listed with their curated values in the existing grid, using its New status filter, for a final consistency check before export.

Curated values are stored on the parent's New decision. When that decision is replaced, for example because the parent is ungrouped or moved under another row, or the group is no longer New, the curated values are discarded. The review view asks for confirmation first and shows the values that will be discarded, so the reviewer can copy them. A reviewer who wants a different parent should therefore choose it before curating.

### Uniqueness of inserted rows

After grouping and curation, the rows the change request will insert must satisfy the entity's `unique_sets`, using the curated values:

- Two New rows or groups in the same specification with the same unique-set values block export, and the message names both keys. They should be grouped instead.
- During submission, the collision check also looks for an existing SEAD row with the same unique-set values, using the existing row-exists check. A match blocks the submission; the reviewer should accept that record instead.

The curated values replace the source values only in the inserted SEAD row. The recorded labels stay in the project's source data, reconciliation catalog, and mapping sidecar, so the same grouping and decisions can be reused when the provider sends new data.

### Persistence and export

- The reconciliation catalog stores a child as a decision that names its parent's business key, and stores curated values on the group's New decision.
- Export to Mapping translates a group according to the parent:

| Parent decision | Written to the mapping sidecar |
|---|---|
| Accepted | An ordinary link to the parent's target ID for each child |
| New | The parent's local-only approval with its curated values, and an alias entry for each child that names the parent's key |
| Undecided | Nothing; the children stay unresolved |

- Alias entries are a new section of the entity mapping, next to `links` and `local_only_approvals`, with the same owner and commit fields.
- Export extends its current rules instead of adding new ones. In the same save, with the same ownership and version checks, it:
  - removes aliases that the specification owns but no longer has, as it does today for links and approvals;
  - rewrites a committed approval when its curated values have changed, instead of leaving it unchanged.
- Every exported member of a group must resolve to the parent's target. A member's existing manual link is kept if it points to the parent's target ID. If it points to a different ID, or the parent is New, the whole group is rejected and the message names the key and the manual link. The reviewer removes the manual link or ungroups the member.
- Export is rejected for the whole group if a child's parent key is missing from the current source rows, or if the group breaks the rule in [Which rows can be grouped](#which-rows-can-be-grouped).

### File format versions

The reconciliation catalog and the mapping sidecar get new format versions for the new fields. In the same release, the loaders start rejecting a file whose version is newer than the application supports, instead of loading it and dropping unknown fields. Files in the current versions still load unchanged and are written in the new version only when they contain a group or curated values.

Projects are stored on the server, so all users move to the new version together. The remaining risk is a rollback to an older release after files have been written in the new format; such files must be restored from backup or the rollback avoided.

### SIMS binding

Every label's source key is sent to SIMS, in one resolve batch. Only one ID is minted for a new group.

- **Children of an accepted parent** are sent as accepted links with `approved_aggregate_id`, which SIMS already supports.
- **Children of a New parent** name the parent's resolution request in the same batch as the identity they share. This is the one new SIMS feature this proposal needs.

When some members are already bound in SIMS, for example after an earlier import or a retried submission, SIMS applies these rules:

| Existing bindings of the group's members | Result |
|---|---|
| None | Mint one identity and bind every member to it |
| All bound members share one identity | Bind the remaining members to that identity; mint nothing. See [Submission after an earlier attempt](#submission-after-an-earlier-attempt) for whether the row is inserted |
| Members are bound to different identities, or a member has an unresolved proposed binding | Reject the whole batch and name the affected source keys |

Regrouping in Shape Shifter never changes a binding that is already established. Correcting a wrong submitted group is a data correction in SEAD and SIMS, outside this proposal.

Until the follow-up on reusing SIMS matches is built, the reviewer sees a binding conflict only when the change request is submitted.

### ID allocation

Accepted groups need no ingester change, because every key has an ordinary link.

For a New group, the change request ingester:

1. Allocates an ID for the parent row only.
2. Resolves each child row to the same ID.
3. Inserts only the parent row, using the curated values where present and the parent's source values for other columns.

The existing foreign-key projection then gives every dependent row the shared ID, because each child row resolves to it. No foreign-key change is needed.

A child whose parent is absent or has no approval blocks the submission, in the same way as an unapproved New row does today.

### Submission after an earlier attempt

A New row or group can get an ID that SIMS bound in an earlier attempt. Whether its SEAD row must still be inserted depends on whether that earlier change request was deployed. Today the ingester inserts it in both cases, and the collision check then fails if the row exists.

The ingester distinguishes the two cases from the SIMS outcome and the target database:

| SIMS outcome | Row with that ID in SEAD | Result |
|---|---|---|
| New ID minted now | No | Insert the row with the curated values |
| New ID minted now | Yes | Block: SIMS and SEAD disagree, as today |
| Matched an earlier binding | No | Insert the row with the curated values; the earlier attempt was not deployed |
| Matched an earlier binding | Yes | Reference the existing row; do not insert it and do not apply curated values; report this in the result |

This applies to every New row, grouped or not. Changes to an existing SEAD row are outside this proposal.

Normalized tables keep one row per label, so reconciliation and previews still show every recorded label.

### Review view

The first delivery shows groups as parent rows with their child rows indented below them. The reviewer groups rows by selecting one or more and choosing **Group under…**, which offers a search over possible parents, including rows that already have a decision. Each child has an **Ungroup** action. Changes are staged and written by the view's **Save**, with other decisions.

**Group under…** works from the keyboard and handles hundreds of rows at once, which dragging does not.

The project uses AG Grid Community, which does not include AG Grid's Tree Data feature. How the two-level display is built is an implementation choice.

### Later steps

These build on the first delivery. They are not part of its acceptance criteria.

- **Drag and drop:** drag a row onto another row to group it.
- **Suggestions from text rules:** compare labels after normalizing case, whitespace, and punctuation, then by string similarity. Each suggestion proposes a group with a parent, which the reviewer accepts, edits, or discards.
- **LLM suggestions:** propose groups that text rules miss, such as abbreviations, translations, and alternative names, with a short reason for each. The LLM can also propose a name and description for a new group, to prefill the curation form. The intended server is the internally hosted OpenAI-compatible model server that the `REPO_SCRIPTS_DEFAULT_*` settings point to; source labels may be sent to it. Where this step runs is decided when the work is selected.

Suggestions follow the same grouping rules as manual groups, and no suggestion is saved without a reviewer's confirmation.

## Alternatives Considered

- **Curate in a separate step after reconciliation.** A grid of all New rows, edited like a fixed entity. Good for reviewing all new rows together, but the reviewer has to recall each decision's context, and the step is easy to skip. The New status filter covers the review need without a separate step.
- **Curate only a name and a description column.** The target model already describes each column's type, nullability, generated values, and allowed values, so building the form from it adds little and also covers classifiers with other columns.
- **Warn instead of blocking when foreign keys differ.** A warning lets a reviewer save a group whose inserted row drops a member's foreign key value. Blocking is simpler to reason about.
- **`replacements` in project YAML.** Works today and needs no new code. It is impractical for hundreds of labels, hides the review decision in configuration, and loses the recorded label unless it is copied to another column first. It remains a reasonable workaround.
- **Clean the source data.** Not always permitted, and has to be repeated for each new delivery.
- **Merge rows during normalization.** All dispatchers would see one row per group. It requires re-pointing every child foreign key in Core and removes labels from the data that reconciliation reads. Deferred until another dispatcher needs it.
- **Bind children in a second SIMS request after the parent is minted.** Uses the existing `approved_aggregate_id`, but needs two round trips and leaves the parent bound without its children if the second request fails, which then needs recovery work.
- **Group only rows with identical matching inputs** (backlog item R18 in [Reconciliation improvement backlog](../../RECONCILIATION_IMPROVEMENTS_BACKLOG.md)). R18 saves repeated clicks but does not cover different spellings and keeps one decision per key.
- **Automatic grouping above a similarity score.** Rejected: a wrong merge is harder to notice than a duplicate.

## Risks And Tradeoffs

- A wrong group assigns one type to data that belongs to two. After submission this requires a data correction in SEAD and SIMS. Review before export is the only safeguard.
- Curated values make SEAD differ from the source as written. This is intended for classifiers; the recorded labels stay in the project files and in SIMS.
- The catalog and mapping sidecar gain new fields and versions. Rolling back to a release without the version check would silently drop groups and curated values on the next save.
- Changing a New row to reference an existing row after a matched SIMS binding changes the ingester for all New rows, not only groups.
- The SIMS change has to be deployed before New groups can be submitted. Grouping under accepted parents and curation of ungrouped New rows do not depend on it.
- Binding conflicts are found only at submission until the follow-up on SIMS matches is built.
- LLM suggestions, when built, can be confidently wrong and vary between runs.

## Testing And Validation

- Grouping rules: two levels only, ungrouping, regrouping under another parent, deletion, and missing parent keys.
- Eligibility: a group whose members differ in a foreign-key column, for example `colour` rows with different `method_id` values, is blocked.
- Curation form: prefill, excluded columns, the existing target model checks, the duplicate-name warnings, and the confirmation before curated values are discarded.
- Uniqueness: two New groups with the same curated name are blocked; a curated name that matches an existing SEAD row blocks submission; a composite unique set such as `colour`'s is checked on all its columns.
- Manual links: a group member whose manual link points to another ID blocks export of the group.
- File formats: a file with a newer version is rejected; a current file loads and saves unchanged.
- Export: accepted, New, and undecided parents; edit curated values, export, reload, and export again; ungroup and re-export.
- Change request output for a New group: one inserted row with the curated values, and all dependent foreign keys carry its ID.
- SIMS: one binding set for a new group; each row of the existing-binding table; a retried batch.
- Each row of the table in [Submission after an earlier attempt](#submission-after-an-earlier-attempt), for a grouped and an ungrouped New row.
- Review view with about 1,000 rows, using **Group under…** on many rows at once.

## Acceptance Criteria

- `P-AC-1` A reviewer can group rows under a parent that is undecided, accepted, or New, and ungroup them; an ungrouped child is undecided, and the groups persist after reload.
- `P-AC-2` A group whose members differ in a foreign-key column of the target entity cannot be saved, and the message names the column.
- `P-AC-3` Children of an accepted parent export as links to the parent's target ID and are bound to that ID in SIMS.
- `P-AC-4` A reviewer can enter curated values when marking a row or group New, the values are checked with the target model rules, and the inserted SEAD row contains them.
- `P-AC-5` After curated values are edited and exported again, the mapping sidecar holds the new values; after a group is ungrouped and exported, its aliases are gone.
- `P-AC-6` A New group produces exactly one inserted target row, and foreign keys from all its labels refer to that row.
- `P-AC-7` SIMS binds every source key of a new group to one tracked identity and mints only one ID.
- `P-AC-8` When members are already bound to one identity, the remaining members are bound to it and nothing is minted; when they are bound to different identities, the whole batch is rejected and the affected keys are named.
- `P-AC-9` A submission repeated before the earlier one was deployed inserts the row once and mints no additional ID; a submission after it was deployed references the existing row, inserts nothing, and does not apply curated values.
- `P-AC-10` A broken group, such as a child whose parent key is missing, blocks export or submission and names the affected keys.
- `P-AC-11` Existing projects without groups or curated values behave as before, and their files load and save without format changes.
- `P-AC-12` Export of a group is rejected when a member has a manual link to a different target, and the message names the key.
- `P-AC-13` Replacing a parent's New decision discards its curated values only after the reviewer confirms, and the discarded values are shown.
- `P-AC-14` Rows to be inserted that share unique-set values, with each other or with an existing SEAD row, block export or submission and name the keys.
- `P-AC-15` A catalog or mapping sidecar with a newer format version than the application supports is rejected on load and is not overwritten.

## Planning Handoff

Confirmed decisions:

- Two levels; a child means the same entity as its parent.
- Groups and curated values are reconciliation decisions. Source data and normalized rows are not rewritten.
- Grouping is limited to classifiers, and members must agree on the entity's foreign-key columns.
- Curation happens when a reviewer marks a row or group New. The form is built from the target model, without the public ID, foreign keys, and generated columns.
- Curated values are stored on the parent's New decision and discarded, after confirmation, when that decision is replaced. An ungrouped child becomes undecided.
- Every group member must resolve to the parent's target; a conflicting manual link rejects the group.
- Inserted rows are checked against the entity's `unique_sets` after curation.
- A New row whose SIMS binding was matched references the existing SEAD row if it exists, and is inserted otherwise.
- New file format versions; newer versions are rejected on load.
- Variant labels are not stored in SEAD. They are kept in the project files and as SIMS source keys.
- Every source key is sent to SIMS in one batch; children of a New parent use a same-batch reference to it. Conflicting existing bindings reject the batch.
- The first delivery is **Group under…**, ungrouping, and a two-level display. Drag and drop and suggestions are later steps.

Preserve: addressing by business key, manual links that agree with the group, the explicit Export to Mapping step and its ownership and version checks, blocking of unapproved New rows, the existing `approved_aggregate_id` binding for accepted links, and the existing foreign-key projection.

No open questions block a phase plan.

## Recommended Delivery Order

1. File format versions and the version check, curated values for New rows, the uniqueness check, and the handling of submissions after an earlier attempt. Useful without groups.
2. Groups end to end: eligibility rules, persistence, export, SIMS binding, ID allocation, **Group under…**, and ungrouping. Requires the Authority Service change.
3. Later steps, each optional: drag and drop, suggestions from text rules, LLM suggestions.

Steps 1 and 2 solve the duplicate row problem. Step 3 reduces the review effort.

## Follow-Up

- A separate proposal should decide whether reconciliation of a later import shows matches that SIMS already holds for the provider scope, so earlier grouping and decisions are reused without a new review, and binding conflicts are found before submission.

## Final Recommendation

Add two-level grouping to reconciliation for classifiers, let reviewers curate a new entity when they mark it New, and mint one ID per new group with every source key bound to it in SIMS. Deliver curation and **Group under…** first, reusing the existing export, validation, and foreign-key projection; add drag and drop and suggestions afterwards.
