# Pending Release

This snapshot is separate from versioned release notes and must not be published as a release body.

- [PR #894](https://github.com/humlab-sead/sead_shape_shifter/pull/894) fix\(reconciliation\): allow absent optional source values (merged 2026-12-04).
  - User-facing release note:
    The reconciliation New decision dialog now allows saving when an optional target column has no source value.
- [PR #895](https://github.com/humlab-sead/sead_shape_shifter/pull/895) docs\(proposals\): add SIMS identity backfill and classifier proposals (merged 2026-12-04).
- [PR #893](https://github.com/humlab-sead/sead_shape_shifter/pull/893) docs\(proposals\): record label grouping phase 4 results (merged 2026-12-04).
  - User-facing release note:
    None. Planning documents only.
- [PR #896](https://github.com/humlab-sead/sead_shape_shifter/pull/896) docs\(proposals\): archive the excel bootstrap proposal and remove old copies (merged 2026-12-04).
- [PR #897](https://github.com/humlab-sead/sead_shape_shifter/pull/897) feat\(reconciliation\): accept reject in batch save, check submitted rows (merged 2026-12-05).
  - User-facing release note:
    The reconciliation batch save accepts Reject decisions and is no longer blocked by bad source rows outside the batch.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #898](https://github.com/humlab-sead/sead_shape_shifter/pull/898) docs\(proposals\): restructure the sead identity cutover proposals (merged 2026-12-05).
- [PR #899](https://github.com/humlab-sead/sead_shape_shifter/pull/899) feat\(reconciliation\): replace the review grid with a single review view (merged 2026-12-05).
  - User-facing release note:
    Reconciliation rows are now reviewed in one view with a decision pane, and decisions are saved in one batch. Fixes batch saves being refused with a missing source column error.
  - Upgrade notes:
    No migration or configuration change. Reconciliation decisions are now staged in the browser and written when saved.
- [PR #900](https://github.com/humlab-sead/sead_shape_shifter/pull/900) feat\(reconciliation\): remove the old review views (merged 2026-12-05).
  - User-facing release note:
    Reconciliation now has one view, opened with Reconcile & Review, for browsing rows, searching, deciding and saving. The separate Review workspace has been removed.
- [PR #905](https://github.com/humlab-sead/sead_shape_shifter/pull/905) feat\(reconciliation\): group variant labels under a parent row (merged 2026-12-05).
  - User-facing release note:
    Rows of classifier entities can be grouped under a parent row in Reconcile & Review; grouped rows take the parent's decision on export. New groups cannot be submitted in a change request yet. Change requests do not yet bind grouped rows under an accepted parent to the parent's ID in SIMS.
  - Upgrade notes:
    A reconciliation catalog with groups is saved as version 3.2 and a mapping sidecar with aliases as 2.2, which older releases reject. Back up project files before upgrading. Files without groups keep their versions.
- [PR #906](https://github.com/humlab-sead/sead_shape_shifter/pull/906) test\(reconciliation\): avoid false pylint no\-member errors on mocks (merged 2026-12-05).
  - User-facing release note:
    None. Test-only change.
- [PR #907](https://github.com/humlab-sead/sead_shape_shifter/pull/907) test\(mappers\): use a supported mapping sidecar version in fixtures (merged 2026-12-05).
  - User-facing release note:
    None. Test-only change.
- [PR #908](https://github.com/humlab-sead/sead_shape_shifter/pull/908) fix\(reconciliation\): protect staged decisions while a review save runs (merged 2026-12-05).
  - User-facing release note:
    Reconcile & Review: staging, noting or exporting while a save is running no longer causes false confirmation errors, submits unchecked rows, or offers to discard decisions that are being saved.
- [PR #909](https://github.com/humlab-sead/sead_shape_shifter/pull/909) feat\(ingester\): insert one row for a new reconciliation label group (merged 2026-12-05).
  - User-facing release note:
    A New reconciliation group now inserts one row in the SEAD change request, and every grouped label is bound to its ID in SIMS. Labels grouped under an accepted record are bound to that record.
  - Upgrade notes:
    A project target model must set a New group's classifier `reconciliation` to `reconcile-exact` or `reconcile-fuzzy`; the standard model's `lookup-only` classifier configuration blocks New allocation. SIMS must report `shared_identity_requests` and allow `allocate_new` for the entity type. The binding set must also be confirmed before the change request is generated.
- [PR #912](https://github.com/humlab-sead/sead_shape_shifter/pull/912) Simplify the reconciliation review view (merged 2026-12-05).
  - User-facing release note:
    The reconciliation view is less crowded: controls share one toolbar, statuses are filtered from a dropdown, candidates are shown in a sortable table, and column widths are remembered. Less frequent row actions are now under **More** in the decision pane, and **Export to Mapping** asks for confirmation.
- [PR #913](https://github.com/humlab-sead/sead_shape_shifter/pull/913) Add an Info tab to the reconciliation decision pane (merged 2026-12-06).
  - User-facing release note:
    The decision pane has an Info tab that shows a source row beside the matched SEAD record, including coordinates, national site identifier and place names, with the distance between the two positions. Saved and unsaved decisions are listed there instead of in the pane header.
  - Upgrade notes:
    Record values need an Authority Service that includes humlab-sead/sead_authority_service#90. Deploy it first or together with this change; until then the Info tab reports that record values are unavailable. No other action is needed.
- [PR #914](https://github.com/humlab-sead/sead_shape_shifter/pull/914) Move the Info tab proposal to done (merged 2026-12-06).
- [PR #915](https://github.com/humlab-sead/sead_shape_shifter/pull/915) feat\(reconciliation\): compare candidates below the table, tidy info tab (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #916](https://github.com/humlab-sead/sead_shape_shifter/pull/916) feat\(reconciliation\): open decision pane by row state, rename Current ID (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #917](https://github.com/humlab-sead/sead_shape_shifter/pull/917) feat\(reconciliation\): make the restored\-decisions notice closable (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #918](https://github.com/humlab-sead/sead_shape_shifter/pull/918) feat\(reconciliation\): move tab notes to an icon, show the key on Info (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #919](https://github.com/humlab-sead/sead_shape_shifter/pull/919) feat\(reconciliation\): show the Unsaved badge beside the header label (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #920](https://github.com/humlab-sead/sead_shape_shifter/pull/920) fix\(reconciliation\): reword the suggestions\-only note on the Search tab (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #921](https://github.com/humlab-sead/sead_shape_shifter/pull/921) feat\(reconciliation\): merge the Info tab tables into one (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #922](https://github.com/humlab-sead/sead_shape_shifter/pull/922) feat\(reconciliation\): show the Info status as chips above the table (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
- [PR #923](https://github.com/humlab-sead/sead_shape_shifter/pull/923) feat\(reconciliation\): let a selected row be the parent when grouping (merged 2026-12-06).
  - User-facing release note:
    User-visible impact not verified.
  - Upgrade notes:
    Upgrade impact not verified.
