# arbodat-taxa: actions needed to generate a SEAD change request

Reviewed 2026-12-20 against `dev` (`c739e8b9`) and a disposable copy of SEAD staging v1.26.0. Updated the same day, after production got Shape Shifter v2.14.0 and its target models. Apart from the version number, the A1 fix is the only change to the application, ingester or target models between the reviewed commit and v2.14.0, so the findings below still apply. The project was checked again later the same day, after `taxa_tree_author` was built from `helper_taxa_to_author`. That check used the code in `dev` with the A2 fix. Updated again in the evening with the result of a dry run (F2) and the live file of 20:21. Section C was extended 2026-12-21 with read-only checks in SEAD staging.

`arbodat-taxa` is a taxa-only project (no sample data). `rebecka-arbodat-2` depends on the taxa it adds.

## Status

Part of the [Arbodat proposal](ENABLE_ARBODAT_PROJECTS.md) since 2026-12-29. The backfill (gate 6, 2026-12-27) and gate 7 (2026-12-29) have passed since this review was written, so the notes below about waiting for them no longer apply. "Gate 8" now means that proposal.

- **The live project cannot generate a change request yet.** The project changes in D are in place since 2026-12-20 20:53. What stops it now is the two genera called `indet.` (C3), and after that 127 rows without a SEAD ID or an approval (E5).
- **A reworked copy can.** Its SQL deployed cleanly and was rolled back with `inline_insert` and `copy_csv`: 82 species, 17 genera, 1 family, 1 order and 10 authors.
- **`inline_staging` failed** on a software bug (A1). The fix is in production with v2.14.0; its SQL is now generated (2026-12-20, with stand-ins), but has not been deployed.
- **The species, genus, family, order and author links work.** Each species with an author in the helper gets the right author.
- **Keys are decided (C6):** `family_name`, `genus_name`, and `pcode` for species.
- **Data errors are left as they are,** until a specialist has answered the questions in C. Do not correct them in the project or the workbooks before that.
- **A draft with these keys is ready:** `tmp/arbodat_taxa_names/`. It has the project changes in D, but no data corrections. Structural and target model validation pass. Data validation fails with one error, which is meant to stay for now: two new genera are both called `indet.` (C3).
- **The draft is now in the live project and the test copy** (2026-12-20: `shapeshifter.yml` 20:47, workbook 20:53). Both give the validation result above, so the project changes in D are done.
- **The draft can produce a complete change request** once C3 is answered and its 127 rows are linked or approved. Shown with a dry run and simulated decisions (F2).
- **Next:** the specialist answers the questions in C.
- **Server:** both target models are in place (E6), and v2.16.0 with the A2 and A4 fixes and the dry run is deployed (E8).

Files:

- Live project: `shapeshifter.yml` in the production project folder `projects/arbodat-taxa/`
- Draft with the decided keys: `tmp/arbodat_taxa_names/` (`shapeshifter.yml` and both workbooks), identical to the live project
- Earlier reworked copy: `tmp/arbodat_taxa_draft/` (`shapeshifter.yml`, `taxa.xlsx`, `model.yml`, `build_draft.py`)

`model.yml` is a re-serialized copy of the repo model, so edit the repo model by hand (B) instead of copying it over. `build_draft.py` records how the sheets in `taxa.xlsx` were derived; it expects the scratch folder layout and a SEAD database, so it needs adjusting before a rerun.

Suggested order: the questions in C (specialist) → E5 → the backfill (gate 6) → F → G. The dry run in F2 does not need the backfill. A1, A2, A4, B, D, E1–E4 and E6–E8 are done.

## A. Software

- [x] **A1. Write NumPy floats as plain numbers in SQL.** Fixed 2026-12-20 in [sql_rendering.py](../../../ingesters/sead_change_request/sql_rendering.py); merged into `dev` in #1010, released in v2.14.0 and deployed.
  - `render_literal` wrote `np.float64(2.0)`, so deployment failed with `schema "np" does not exist`.
  - It affected `inline_staging`, and in `inline_insert` and `copy_csv` any SQL statement built from a row whose columns are all numeric. The `copy_csv` data files were not affected.
  - Verified: new tests failed before the fix and pass after it, the staging and deploy guard tests pass on a disposable database, and `make test` passes (6572 passed, 63 skipped).
- [x] **A2. Write only the entities and columns that the target model has.** Fixed 2026-12-20 for [#829](https://github.com/humlab-sead/sead_shape_shifter/issues/829) (columns) and [#1021](https://github.com/humlab-sead/sead_shape_shifter/issues/1021) (entities). The same change stops the run from demanding required values for rows that already exist in SEAD (D11). Merged into `dev` in #1022, released in v2.15.0 and deployed (E7). Before, every column of a new row went into the SQL, and deployment failed when the table lacked one.
  - Columns that the model does not list are left out in all three strategies. Validation lists them in a warning, and the manifest under `skipped_columns`.
  - An unlisted column can still be used in `keys` and in joins.
  - The standard model lacked five real SEAD columns, which would now have been left out: `site.site_location_accuracy`, `dimension.dimension_description`, `property_type.property_scope`, `dating_uncertainty.description` and `geochronology.geochron_uuid`. They are added in standard model 2.12.2. Some live projects use the first two.
  - The server needs standard model 2.12.2 no later than this fix. It is installed (E6).
  - Entities that are not in the model, such as intermediate tables, used to stop the run. Now they are left out, named in a warning, and listed in the manifest under `skipped_entities`. The run stops only if no entity is in the model, not counting `data_provider`.
  - Checked with the current project files: `helper_taxa_to_author` is now only named in the warning.
- [ ] **A3. Write tables in foreign key order for `inline_insert` and `copy_csv`.** Not blocking; D7 works around it.
- [x] **A4. Return the right HTTP status when a project has repeated keys.** A dry run of the draft returned 404 ("not found") for the two `indet.` genera (C3), although the problem is in the data. The message itself is clear. The project routes for Validate, Dispatch and dry run all turned every `ValueError` into 404 ([ingesters.py](../../../backend/app/api/v1/endpoints/ingesters.py)).
  - Fixed 2026-12-20 and merged into `dev` in #1034, released in v2.16.0 and deployed (E8): data problems return 400, and only a missing ingester or project returns 404. Checked with a dry run of the draft.

## B. Target model

File: [sead_taxa_tree_model.yml](../../../resources/target_models/sead_taxa_tree_model.yml)

Done 2026-12-20 in version 1.2.0 and merged into `dev` (#1020). Installed in production (E6).

Checked 2026-12-20: change requests were generated from the reworked copy with all three deploy strategies, using stand-ins for the identity service and the database. `inline_insert` has the expected 111 new rows. Nothing was deployed, so F2 and F3 are still needed.

- [x] **B1. Add `submission`, `submission_state` and `data_provider`.** Copy them from [sead_standard_model.yml](../../../resources/target_models/sead_standard_model.yml), keeping only the foreign keys to `submission_state` and `data_provider`. Without `submission`, the run stops before the identity service.
  2026-12-20: Done in the target model. Also added `citation` as a lookup entity since `submission` references it via `biblio_id`.
  2026-12-20: Added `contact` as a lookup entity, since `data_provider` refers to it. It is `lookup-only`, as in the standard model, so a project cannot add contacts.
  2026-12-20: Removed nullable `location_id` from `contact` since the `location` entity is not included.
- [x] **B2. Set `reconciliation: reconcile-exact`** on `taxa_tree_order`, `taxa_tree_family`, `taxa_tree_genus`, `taxa_tree_author` and `taxa`. Otherwise new rows get no ID.
  2026-12-20: Done in the target model.
- [x] **B3. Make the author optional for new species.** Remove `required_when` from the `taxa` → `taxa_tree_author` foreign key. 50 of the 89 candidate species have no author.
  2026-12-20: Done in the target model.
- [x] **B4. Make genus unique on `[family_id, genus_name]`** instead of `[genus_name]`. SEAD already repeats genus names.
  2026-12-20: Done in the taxa model, and in the standard model (version 2.12.1).
- [x] **B5. Mark `submission` as `required: false`.** The ingester creates the submission row itself, so the project does not declare one, and the target model check fails while the model requires it. Generation with stand-ins works with this setting.
- [x] **B6. Bump the model version from 1.1.0 and run `make test`.** The reworked copy's `model.yml` also says 1.1.0, although it differs from the released 1.1.0.
  2026-12-20: Bumped to 1.2.0 and ran `make test`.
- [x] **B7. Bump the standard model version to 2.12.1** for the genus key change, and regenerate `entity_set.yml` in the Authority Service, which records the version. Done 2026-12-20; the model is merged into `dev` (#1020), and `entity_set.yml` was regenerated again for standard model 2.12.2 (A2). Only the version number changed. It is in [sead_authority_service#168](https://github.com/humlab-sead/sead_authority_service/pull/168), merged into `dev` 2026-12-21.

## C. Questions for the specialist

All items here except C6 are about the data and need a specialist. The data stays unchanged until they are answered. The notes say what was found in SEAD staging, not what to choose.

**Only C3 gives an error in validation.** The others would be written to SEAD as they are if the rows were approved as new, so do not approve new rows (E5) before they are answered.

- [ ] **C1. Are these eight "new" species the same as species already in SEAD?** SEAD has an `indet.` species under a genus with the family's name for each of them. If they are the same, which ID is right for APIAC? POACE was found later, so the earlier reworked copy adds it as new.
  - Dry run 2026-12-20: APIAC, ASTER, BRASS, CHENO, CYPER and SOLAN cannot be approved as new, because SEAD already has the same species name in the same genus. LABIA and POACE are **not** stopped as long as their genus is also new (C2), so they need a decision.

  | PCODE | Existing `taxon_id` |
  |-------|---------------------|
  | APIAC | 18059 **or** 39517  |
  | ASTER | 18092               |
  | BRASS | 18047               |
  | CHENO | 18166               |
  | CYPER | 18169               |
  | SOLAN | 18028               |
  | LABIA | 18020               |
  | POACE | 18009               |

  - **Eight more possible duplicates (2026-12-21).** These new species resemble taxa that SEAD has under another genus or with another spelling. The check for existing species compares exact names within the same genus, so it does not find them. POLAP, POPER, POLPE and Oryzm are matched as synonyms, which the specialist needs to confirm.

  | PCODE | In the project | Similar in SEAD | `taxon_id` |
  |-------|----------------|-----------------|------------|
  | HOLEP | Hordeum murinum ssp. leporinum | Hordeum murinum ssp leporinum (no full stop, same author) | 3963 |
  | POLCO | Polygonum convolvulus | Fallopia convolvulus (same author) | 4196 (without author: 18199) |
  | POLAP | Polygonum lapathifolium agg. | Persicaria lapathifolia | 4211 (without author: 18002) |
  | POPER | Polygonum persicaria | Persicaria maculosa | 4216 |
  | POLPE | Polygonum lapathifolium/persicaria | Persicaria lapathifolia/maculosa | 18186 (reverse order: 18135) |
  | Oryzm | Oryzopsis milliaceum | Piptatherum miliaceum | 4043 |
  | ECHSE | Setaria/Echinochloa indet. | Setaria/Echinochloa sp. | 39620 |
  | MEDTR | Medicago/Trifolium indet. | Medicago/Trifolium sp. | 18201 |

  - Of the two rows for APIAC, only 18059 is used in `tbl_abundances` (one row; 2026-12-21).

- [ ] **C2. Should these three new genera use existing ones?** SEAD has Setaria (865), Lamiaceae (9778) and Poaceae (9776). The sheet has Setaria (SEVEV) and Lamiaceae (LABIA) as new, and calls the genus for POACE `indet.`. A dry run stops if Setaria or Lamiaceae is approved as new, because SEAD already has them in the same families. It does not stop the genus for POACE, because the name differs.
- [ ] **C3. What should the new higher ranks be called?** The sheet has a new order `Gymnospermae`, with a family `indet.` and a genus `indet.` under it, and another new genus `indet.` in Poaceae (C2). The two genera have the same name, so `genus_name` is not unique and validation fails. `Gymnospermae` is also a wider group than an order; is it the right name there? SEAD has no genus or family called `indet.`; for an unidentified genus it uses the family name, such as `Apiaceae`. For material that is only identified as a plant or a cereal, it uses the same name for order, family and genus: `Planta` (17997) and `Cerealia` (17995) (2026-12-21). The names are keys, so this must be decided before the first run.
- [ ] **C4. Can extra spaces be removed?** There is a space after `Gymnospermae ` and `Bolboschoenus `, and before five species names: ` vulgare Nacktgerste` (HOVUN), ` cicera/sativus` (LACIS), ` convolvulus` (POLCO), ` crispus/dentatus` (Rucrden) and ` jujuba` (ZIJUJ). They would become part of the names in SEAD; the SQL from the dry run has `'Gymnospermae '` and `'Bolboschoenus '`.
- [ ] **C5. Are the ten new authors right?** SEAD has none of these names. The other seven authors the new species use exist there.
  - Joined with `/`, apparently from combined taxa such as `Medicago/Trifolium`: `L./L.`, `P. B./P. B.`, `L./L./L.`, `(L.) P. Beauv./(L.) P. Beauv.`, `L./Schrank`, `L./-/L.`, `-/L.`. Should they be added as authors with these names?
  - Single names: `Haller`, `(Rchb.) Palla`, `Zinn`. SEAD has `Haller f.`, `(L.) Palla` and `(C. C. Gmel.) Palla`, but no Zinn.
  - SEAD already has 240 other author names with `/` (2026-12-21). The three single names are used only by `sp.` rows (DIGI, SCHO, TARA), so they are not needed if C8 removes the authors from those rows.
- [x] **C6. Choose the business keys.** Decided 2026-12-20: `family_name` for families, `genus_name` for genera, `pcode` for species. `order_name` and `author_name` are kept for orders and authors.
  - The keys are registered with the identity service in the first run. Changing them later means a new provider schema.
  - No key may be blank or repeated, and this also applies to rows that already exist in SEAD. So existing families and genera need their names, and there can be only one row for each (D4).
  - `genus_name` is not unique yet, because two new genera are called `indet.` (C3).
  - SEAD has genera with the same name in different families. If a later delivery needs two of them, `genus_name` alone is not enough.
- [ ] **C7. Should species without an author be added without one?** 50 of the 89 new species have none. For 11 of them, the code is not in the author list at all: Polypo, ACAC, Rucrden, Fisyc, Cornilot, Glilot, Aelur, Ficus, Oryzm, Pelaplan, SCORP.
  - 33 of the 50 are `sp.` or `indet.`, and no plant taxon called `sp.`, `spp.` or `indet.` in SEAD has an author. The question mainly concerns the other 17, which have a species name of their own. In all, 1502 of the 5972 plant taxa in SEAD have no author (2026-12-21).
- [ ] **C8. Should `sp.` rows have an author?** Some do, for example `Digitaria sp.` with Haller and `Taraxacum sp.` with Zinn. Is that the author of the genus rather than of a species?
  - 12 of the 34 `sp.` rows have an author, and so do five `indet.` rows: ECHSE, HOSE, LAPIV, MEDTR and PANIC. SEAD has none for such plant taxa (C7), and it has no column for the author of a genus (2026-12-21).
- [ ] **C9. Are these spellings right?** `Aeluropus lithoralis` (Aelur), `Oryzopsis milliaceum` (Oryzm), `Persicaria lanigera/lapatifolia` (Pelaplan).
  - SEAD has neither Aeluropus nor Oryzopsis. It has Persicaria `lapathifolia`, but no `lanigera` (2026-12-21). For Oryzm, see also C1.
- [ ] **C10. Should these be added as species names as they are?**
  - German or descriptive terms, for example `vulgare 4-zeilig Nacktgerste` and eight other forms of `Hordeum vulgare`, `monococcum, 2-körnig`, `klein-früchtig` (VICKF) and `spec., "new-type"` (TRINT). SEAD has no species names with these German terms. It has `vulgare var nudum` (18025), which is naked barley and is already linked to HODVN, so HOVUN (`vulgare Nacktgerste`) may be close to it (2026-12-21).
  - Combined species, for example `aest. s.l./dur./turg./spelta` (TRASP) and `verticillata/viridis` (SEVEV).
  - `sp.` for most genera, but `indet.` for Polypogon (Polypo).
- [ ] **C11. Should these be added as genera?** `Panicoideae` is a subfamily. `Hordeum/Secale`, `Lathyrus/Pisum/Vicia`, `Lithospermum/Buglossoides` and `Medicago/Melilotus` are combinations; SEAD already has some like that, such as `Medicago/Trifolium`. It has 15 among the plants, but none of these four, and no subfamilies (2026-12-21).
- [ ] **C12. Are these existing SEAD links right?**
  - Two taxa are used for several codes: 17997 for ANGMO and INDET, and 39575 for CABIC, CARE and CATRI. This also matters for `rebecka-arbodat-2` (G1).
  - New species are placed under the genera `Polygonum` (`convolvulus`, `lapathifolium agg.`, `lapathifolium/persicaria`, `persicaria`) and `Persicaria` (`lanigera/lapatifolia`). Is the split intended? SEAD has species corresponding to the four under Polygonum in Persicaria and Fallopia instead (C1, 2026-12-21).
  - In SEAD staging, the genus Chaerophyllum (51) is in the family Chenopodiaceae, and Sambucus (9) is in Alismataceae. Both look wrong in SEAD itself. New species are added to both genera (CHAE, SAMB).
  - **The error in SEAD is systematic (2026-12-21).** All 58 genera with `genus_id` 1–58 have a `family_id` equal to their own ID, so most are in the wrong family: Acer (3) in Acoraceae, Allium (20) in Araliaceae, Daucus (58) in Cornaceae. The pattern stops at 59: genera 59–64 are all in Apiaceae (16). This has to be corrected in SEAD, not in the project (G4).

### Other open questions

These are not for the specialist.

- [x] **Q1. Should the provider's `contact_id` stay empty?** Yes, for this project (2026-12-20). It is empty in SEAD staging (D9). A later change may let the taxa model add contacts; `contact` is `lookup-only` there now (B1).
- [x] **Q2. When are the operations for the taxonomy types turned on** in the identity service? As soon as possible (2026-12-20), which depends on the [cutover](../done/CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER.md): the plan was gate 7, but they are on since 2026-12-21 (E3). They work only after the backfill at gate 6. `arbodat-taxa` is one of the two first projects.
- [x] **Q3. Should their binding sets be confirmed automatically?** Yes, by Dispatch and not by the identity service (2026-12-21). (E4) Reconciliation is the only review. [Confirm Change Request Identities After Dispatch Checks](../done/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION/ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION.md) describes the change. Until it is released, sets are confirmed by hand:
  - The first run stops with "Binding Set Confirmation Required" and shows the set's UUID. Shape Shifter has no button for it.
  - Someone calls `POST /identity/binding-sets/{uuid}/confirm` on the Authority Service, or `.../reject` to discard the set.
  - Rerun from the same open form. Reloading the page starts a new run.
  - Rehearse this if the first delivery comes before that release: only automatic confirmation has been tested with this data.
- [x] **Q4. When is a Shape Shifter version with the A2 fix released?** v2.15.0, released 2026-12-20 (#1027), and deployed the same day. (E7)
- [x] **Q5. Should the regenerated `entity_set.yml` be committed** in the Authority Service? Yes, in [sead_authority_service#168](https://github.com/humlab-sead/sead_authority_service/pull/168), merged into `dev` 2026-12-21. (B7) The running service does not read it. The cutover scripts do: identity backfill, coverage check and policy check. Only the recorded model version changed.

## D. Project

Checked against the live `shapeshifter.yml` in the production project folder `projects/arbodat-taxa/` of 2026-12-20 13:06. A `data_provider` row was added to the live file at 20:21, and its `contact_id` at 20:31 (D9); nothing else changed. The copy in `tests/test_data/projects/arbodat-taxa` has the same content, apart from two blank lines; its `data_provider` row is not committed yet. At 20:47 both files were replaced with the draft's `shapeshifter.yml`, so the project file now has the changes in D2, D4, D6 and D8. The draft's workbook followed at 20:53. The previous versions are in the live project's `backups` folder. The changes affect how the project reads and links the data, not the data itself.

- [x] **D1. Rename `taxa_tree_master` to `taxa`** with `public_id: taxon_id`.
- [x] **D2. Finish `taxa_tree_author`.** Done 2026-12-20 with the draft. Before that, `arbodat_taxa_auth` was already the helper `helper_taxa_to_author`, and `taxa_tree_author` takes its unique authors. This gave the right author for every species that has one in the helper. Two changes remained:
  - **Name the column `author_name`.** It was `taxaut`, which the target model does not list, so new authors would have been added without a name.
  - **Keep only the authors that the new species use.** The table had 1204 authors, all without an `author_id`. The run stopped until each one is linked to SEAD or approved as new. The 89 new species use 17 of them.

  Tested in a scratch copy; gives the 17 authors:

  ```yaml
  helper_new_species:
    type: openpyxl
    keys: []
    columns: [pcode]
    public_id: helper_new_species_id
    options:
      filename: merged_pilot_taxa_TO_shape_shifter_format.xlsx
      location: local
      sheet_name: new_species
  helper_taxa_to_author:
    # keep the existing settings and add:
    extra_columns:
      author_name: taxaut
    filters:
    - type: exists_in
      column: pcode
      other_entity: helper_new_species
      other_column: pcode
  taxa_tree_author:
    # keep the existing settings and change:
    keys: [author_name]
    columns: [author_name]
    drop_empty_rows: [author_name]
  ```

  The project now has this. `taxa` links to `taxa_tree_author` on `author_name`. Existing species then get no author in the project, which is fine because they are not written.
- [x] **D3. Load `genus_id` in a valid way.** No project change is needed: the live project's `extra_columns` copy of `sead_genus_id` to `genus_id` passes the structural check in v2.15.0 ([#1023](https://github.com/humlab-sead/sead_shape_shifter/issues/1023)), which is deployed. The draft renames the header in the workbook instead.
- [x] **D4. Use one row per family and genus, with names.** Done 2026-12-20 with the draft's `merged_pilot_taxa_TO_shape_shifter_format.xlsx`. Compared with the previous workbook, it fills in 180 empty cells in `genus_shape_shift` and `family_shape_shift` and renames the heading `sead_genus_id` to `genus_id`; no other value is changed or removed. Needed for the keys in C6. The sheets have one row per species code: 89 genus rows and 19 family rows. `family_name` was not loaded before (the range `A1:B20` stopped before it). Now:
  - `family_shape_shift` has all family names, and a new column `order_name` for the new family.
  - `genus_shape_shift` has all genus names, and a new column `family_name`. The names of existing rows are looked up in SEAD staging from the IDs in the sheet. Names of new rows are unchanged.
  - Repeated rows are removed only when ID, name and parent are all the same. This gives 9 families (1 new) and 64 genera (19 new), and keeps both `indet.` genera, so that the error in C3 stays visible. Do not use `drop_duplicates: [genus_name]`: it would merge the two without a warning.
- [x] **D5. Remove extra columns.** No longer needed (A2). Columns such as `PCODE`, `excel_id` and `sead_genus_id` can stay; they are not written to SEAD.
- [x] **D6. Link by name instead of `pcode`.** Done 2026-12-20 with the draft. With one row per genus and family (D4), these tables no longer have a `pcode` for each species. Genus now links to family on `family_name`, and family to order on `order_name`. Species get their genus name through the helper `helper_taxa_to_genus`, in the same way as their author, and link on both `genus_name` and `family_name`, so that each `indet.` species gets the right one. Checked: all 89 species get the right genus and author.
  - The warnings about `pcode` values missing from the two helpers are expected. They concern species that already exist in SEAD, and new species without an author. So is the one about families of existing genera that are not in the family sheet.
- [x] **D7. Add `depends_on`.** Not needed while the project declares these links as `foreign_keys`: the tables then come out with parents before children.
- [x] **D8. Set the keys from C6.** Done 2026-12-20 with the draft. All tables pass the ingester's key check except `taxa_tree_genus` (C3).

  | Entity | Keys |
  |--------|------|
  | `taxa_tree_order` | `order_name` |
  | `taxa_tree_family` | `family_name` |
  | `taxa_tree_genus` | `genus_name` |
  | `taxa_tree_author` | `author_name` |
  | `taxa` | `pcode` |

- [x] **D9. Add a fixed `data_provider` row.** Done 2026-12-20 in the live project and the test copy: ID 4, code `swedigarch`, with `data_provider_name` and an empty `contact_id`, as in SEAD staging. The backend accepts the row, and the target model check passes.
- [x] **D10. Remove entities that the target model does not have.** No longer needed (A2). `helper_taxa_to_author` can stay.
- [x] **D11. Give existing families their `order_id`.** No longer needed (A2). The 18 families already exist in SEAD and are not written, so the run no longer demands their `order_id` (checked with the current project files 2026-12-20). New families still need one. This also answers the note on `taxa_tree_family` in the project.
- [x] **D12. `record_type_id` on `taxa_tree_order`.** Nothing to do. The project's note asks for a foreign key in the target model, but the model already lists the column, so the value 2 is written as it is.

## E. Server setup

- [x] **E1. Release and deploy a Shape Shifter version with #1004–#1007 and the A1 fix.** v2.14.0, deployed 2026-12-20.
- [x] **E2. Copy the v2.14.0 target models to production.** Done 2026-12-20. Both files in `shared/target-models/` are identical to the release: standard model 2.12.0 and taxa model 1.1.0. The live project's `@load:` path points to the taxa model there.
- [x] **E3. Enable the operations for the five taxonomy types** in the identity service's [identity_policy.yml](https://github.com/humlab-sead/sead_authority_service/blob/dev/config/identity_policy.yml). The deployed copy was identical to the repo file on 2026-12-20, before the change below. A comment in the file said the types with both operations off, which includes the four `taxa_tree_*` types, would be turned on at the cutover, so agree the timing first.
  - **Repository file changed 2026-12-21,** merged into `dev` in [sead_authority_service#169](https://github.com/humlab-sead/sead_authority_service/pull/169) and released in [v2.3.0](https://github.com/humlab-sead/sead_authority_service/releases/tag/v2.3.0): the values in the table are set. `auto_confirm` is unchanged (E4).
  - **On the host since 2026-12-21 05:02,** earlier than the planned gate 7. Found the same day during the v2.3.0 deployment; Roger Mähler decided to keep it. The running service reports both operations on for all five types.
  - **They do not work yet.** Until the backfill (gate 6), SIMS has no ID allocators or existing identities for these types, so every request for them fails. After it, the service can issue real taxonomy IDs, also before gate 7. The project still delivers only at gate 8, after gate 7 has passed.
  - Checked on a disposable identity database: with allocators and existing identities in place, all five types allocate a new ID and bind an existing one, and the binding set stays `proposed`. Without them, both requests fail and nothing is written.

  | Type | `bind_existing` | `allocate_new` |
  |------|-----------------|----------------|
  | `taxa` | already on | turn on |
  | `taxa_tree_order`, `taxa_tree_family`, `taxa_tree_genus`, `taxa_tree_author` | turn on | turn on |

- [x] **E4. Decide on `auto_confirm`** for those types. Decided 2026-12-21: it stays off, as in the deployed policy, and Dispatch will confirm the binding set (the list of allocated IDs) itself. Until that is released, someone has to confirm the set and rerun (Q3).
- [ ] **E5. Set up reconciliation and approve every new row as "New"** after the questions in C are answered. The draft has 127 rows without a SEAD ID: 1 order, 1 family, 19 genera, 17 authors and 89 species. Seven of the authors already exist in SEAD by exact name (checked 2026-12-20) and need linking. How many of the rest are new depends on the answers in C. Species search is not enabled for `taxa_tree_master` in the Authority Service settings. From the code, a "New" approval does not need it.
- [x] **E6. Copy both target models to production again.** Done 2026-12-20. Both files in `shared/target-models/` are identical to the ones in `dev`: standard model 2.12.2 and taxa model 1.2.0.
- [x] **E7. Deploy v2.15.0.** Released and deployed 2026-12-20, with the A2 fix and #1023.
- [x] **E8. Deploy v2.16.0.** Released and deployed 2026-12-21, with the dry run (#1032, #1033) and the A4 fix (#1034). The target models did not change. The Dry run button has not been tried on the server yet.

## F. Final check

- [ ] **F1. Validate the project.**

  ```bash
  SHAPE_SHIFTER_GLOBAL_TARGET_MODEL_DIR="$PWD/resources/target_models" \
    uv run python scripts/project/validate_project.py <path> --workflow all --output-format report
  ```

  All three workflows must pass, and Conformance must not say "Skipped". If it does, the `@load:` path to the model did not resolve. The variable is needed in this checkout because `.env` points to `data/shared/target-models`, which has no taxa model.

  Live project of 20:53: Structural and Conformance pass. Data fails with one error, the two `indet.` genera (C3). Repeat this after C3 is answered. These checks do not look for missing IDs or approvals (E5).
- [ ] **F2. Generate the change request** through the application. v2.14.0 has the A1 fix, so `inline_staging` is no longer ruled out, but its SQL for this data has only been generated with stand-ins, not deployed. It also needs `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA=public` on the server, which is set (checked 2026-12-21). `inline_insert` and `copy_csv` are the tested choices.
  - **Do a dry run first.** The **Dry run** button in the Dispatch tab creates the change request with placeholder IDs, without contacting the identity service. It does not need E3 or E4, but it does need the approvals in E5. Its SQL cannot be deployed, so it does not replace F3. It is available on the server since v2.16.0 (E8).
  - Dry run of a copy of the live file of 20:21, with `inline_insert` and read-only lookups in SEAD staging (2026-12-20): it stops in validation and creates no SQL. 1314 rows have no SEAD ID and no approval: 1204 authors, 89 species, 19 genera, 1 family and 1 order. D2 reduces the authors to 17, which leaves the 127 rows in E5.
  - Dry runs of a copy of the draft, with the same settings (2026-12-20). Each run includes the changes from the runs before it. The decisions were made up for the test; they do not answer the questions in C.

    | Run | Change in the copy | Result |
    |-----|--------------------|--------|
    | 1 | None | Stopped: two genera called `indet.` (C3) |
    | 2 | One of the two renamed | Stopped: 127 rows without a SEAD ID or approval (E5) |
    | 3 | 7 authors linked, 120 rows approved as new | Stopped: 8 of the new rows already exist in SEAD (C1, C2) |
    | 4 | Those 8 and LABIA linked (APIAC to 18059) | **Change request created** |

  - The change request from run 4 adds 82 species, 17 genera, 10 authors, 1 family and 1 order, the same as the earlier reworked copy. Parents are written before children. The numbers change if POACE is linked too, or if C is answered differently.
- [ ] **F3. Deploy to a disposable SEAD copy** and check the number of new rows against E5, adjusted for the C decisions.

## G. Follow-ups

- [ ] **G1. `rebecka-arbodat-2`:** map its species to the new IDs and to the existing taxa chosen in C1. Note that two existing taxa are each listed under two codes (ANGMO and INDET → 17997; CABIC, CARE and CATRI → 39575). The fix for #830, which blocked it, is deployed with v2.14.0 (#1007), and the issue was closed 2026-12-29.
- [x] **G2. Update issue #977.** Done 2026-12-29: the issue now lists what is done and what remains. Most of the "missing" parents it listed already exist in SEAD.
- [x] **G3. Update [PROJECT_PROVIDER_SCOPE_CUTOVER.md](../done/CUTOVER_AND_DEPLOYMENT/PROJECT_PROVIDER_SCOPE_CUTOVER.md):** Done 2026-12-29, when the Arbodat proposal and the [checklist](../../PROJECT_DELIVERY_CHECKLIST.md) replaced it. The task was to close the open question about `submission` in the taxa model, and correct the overview table that marks both projects "Completed".
- [ ] **G4. Investigate the wrong families for genera 1–58 in SEAD** (C12). Only staging has been checked. Find out whether production has the same error and where it came from, and have a specialist confirm the right families before a change request corrects them.

## What was and was not tested

| Check | Result |
|-------|--------|
| Ingester on the reworked copy, `inline_insert` and `copy_csv` | Passed; deployed and rolled back |
| Same, `inline_staging` | Failed (A1). SQL generated since the fix, not deployed |
| Live project, 2026-12-20 13:06 version, against taxa model 1.2.0 (run from this checkout) | **Structural check failed** (D3); data and target model checks skipped |
| Live project, 2026-12-20 20:21 version, against taxa model 1.2.0 (run from this checkout) | Structural and data passed, with warnings for unmatched `pcode`. Target model check **failed with 1 error:** `data_provider` lacks `contact_id` (D9) |
| 20:31 version, with `contact_id` added (D9), same checks | All three checks passed, with warnings |
| 20:21 version, dry run through the backend and the Dispatch tab's route, local `dev` | Provider row accepted. **Stopped in validation:** 1314 rows without an ID or approval (F2). No SQL created |
| Draft, dry runs through the backend, local `dev` | Unchanged draft **stopped** on the two `indet.` genera (C3). With one renamed and simulated decisions: change request created with `inline_insert` (F2), not deployed |
| 20:47 version (the draft's `shapeshifter.yml` with the old workbook), same checks | Structural and target model checks passed. Data check **failed with 10 errors:** missing columns and names (D4) |
| 20:53 version (the draft's `shapeshifter.yml` and workbook), live project and test copy, same checks | Structural and target model checks passed. Data check failed with **one error:** the two `indet.` genera (C3) |
| 13:06 version, with D2, D3 and D4 fixed in a scratch copy | Structural and data passed, with the expected warnings for unmatched `pcode`. Target model check **failed with 1 error:** `data_provider` is missing (D9) |
| Draft with the decided keys and unchanged data, against taxa model 1.2.0 | Structural and target model checks passed. Data check **failed with 1 error:** two genera called `indet.` (C3) |
| Same, with C2 and C4 applied as a test (not kept) | All three checks passed, with expected warnings. Ingester: only approvals and new IDs were missing. No SQL generated |
| Earlier version of the live project against taxa model 1.1.0 | Structural and data passed, with warnings for unmatched `PCODE` joins. Target model check **failed with 1 error:** `taxa` is missing |
| Reworked copy, structural and data validation | Passed; one expected warning for empty `family_id` on existing genera |
| Reworked copy with its own `model.yml`, target model check | **Failed with 3 errors:** `data_provider` lacks `data_provider_name` and `contact_id`; `submission` is missing |
| Reworked copy with D9 columns added, against taxa model 1.2.0 | Target model check passed. SQL generated with all three deploy strategies, with stand-ins for the identity service and the database; not deployed |

Not tested: anything in the running production application, the reconciliation screens, manual links and "New" approvals (test scripts made the decisions), a dry run with `copy_csv` or `inline_staging`, and a real Dispatch through the backend.
