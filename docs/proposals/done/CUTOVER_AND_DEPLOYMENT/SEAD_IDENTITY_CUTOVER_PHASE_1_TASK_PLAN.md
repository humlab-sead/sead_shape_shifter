# Task Plan: Cutover Phase 1 — Decisions

## Phase Summary

**Phase:** Phase 1: Decisions, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-1-decisions).

**Goal:** Record the decisions that later phases need, with an owner for each gate.

**Readiness:** Validated. The phase plan marks phase 1 ready. The plan writes no code. The names of gate owners and deciders, and the answers, are what this phase produces. They are not inputs that must be known before it starts.

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), [backfill](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) (`BF`, approved), [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) (`LC`), [project checklist](PROJECT_PROVIDER_SCOPE_CUTOVER.md) (`PS`).

**Constraints:**

- Every answer is recorded with who decided it and the date.
- Each answer goes into the proposal that raised the question, so the proposals stay the decision documents. The decision register below links to them and tracks status. This location is chosen by this plan; the phase plan does not set one.
- Repository facts in the findings are for the person deciding. They are not decisions.
- If a fact in Repository Findings no longer holds when a task runs, stop and report it. Do not choose an answer on the decider's behalf.

**Acceptance criteria:**

1. [x] `PH1-AC-1` (from `CUT P-AC-1`) Every gate has a named owner, recorded with the date.
2. [x] `PH1-AC-2` (from `CUT P-AC-1`) Each Focus item has a recorded answer, or a recorded phase by which it will be answered that is no later than the phase that needs it.

## Repository Findings

**Repository basis:** planned on 2026-12-17. Provider codes, the registry and #484 and #485 were rechecked on 2026-12-18. `sead_change_control` v1.25.0 was released later that day.

- `sead_shape_shifter`: branch `sims-cutover-and-deployment` at `89b0b1f4`. The working tree was clean.
- `sead_change_control`: branch `dev` at `7d9ff0f`, latest tag `v1.24.0`. Two unrelated local changes were not considered.
- `sead_authority_service`: branch `dev` at `78f97d2`.

No database or host was inspected. Facts about staging, production and the host come from the phase plan's Current Position and are not rechecked here. The one later check, of the SIMS scope list on 2026-12-18, is recorded under `T2.2`.

| Evidence | Finding | Planning implication |
|---|---|---|
| [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) Status; [docs/proposals/README.md](../../README.md) | The cutover, lifecycle and project checklist proposals are "draft for review". The backfill proposal is approved. | `D1`–`D3` record approval in each Status line and its index row. |
| [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) "Proposed Design" gate table | The table has columns `Gate` and `Work`. There is no owner or result column. | `T1.1` adds owner and date columns. `CUT P-AC-1` also needs a result, which later phases fill in. |
| `sead_change_control`: `sead_model/deploy/20260830_DML_SUBMISSION_MODEL_MIGRATE.sql` | The migration inserts ten provider rows when `tbl_data_providers` is empty. Codes at v1.24.0: `bugscep`, `mal`, `ceramic_kfl`, `dendro_lund`, `sth_kfl`, `scilifelab`, `dendro_sth`, `dendro_guld`, `arbodat-pilot`, `afl_sth`. Changed on 2026-12-17, released in v1.25.0: row 11 is `afl_sth`, `sth_kfl` and row 16 are gone, and row 4 is `swedigarch`. | `D6`: decided 2026-12-18. `strucke` (row 17) and `skea` (row 18) were added on 2026-12-18 and released in v1.25.0. |
| `sead_change_control`: [sead_change_control#502](https://github.com/humlab-sead/sead_change_control/issues/502), [sead_change_control#503](https://github.com/humlab-sead/sead_change_control/pull/503) | In v1.24.0 the submission migration migrates no historical submissions. The fix is released in v1.25.0, and staging rebuilt on 2026-12-18 has the history. With it, `tbl_datasets.submission_id` is `NOT NULL`. | `D5`: S must include the fix. `D12`: also covers writers that insert datasets without a `submission_id`. |
| [deployment/container/resources/data-providers/](../../../../deployment/container/resources/data-providers/) | Registry codes: `afl_sth` (renamed from `afl` on 2026-12-17), `arbodat-pilot`, `bugscep`, `dendro_guld`, `dendro_lund`, `dendro_sth`, `mal`, `skea`, `strucke`, `swedigarch`. Every code has a migration row as of 2026-12-18. `archeobotany/arbodat-pilot` is listed under both `arbodat-pilot` and `swedigarch`. The Arbodat pilot uses `swedigarch` (decided 2026-12-18). | `D6`: decided 2026-12-18. |
| `gh issue view 484`, `gh issue view 485` (`sead_change_control`) | Both closed on 2026-12-18; v1.25.0 released the column comment correction for #485. | `D6`: nothing remains to decide about these issues. |
| `sead_change_control`: `sead_model/deploy/20260830_DDL_SUBMISSION_MODEL_REFACTOR.sql` | It keeps the legacy submission tables "for backward compatibility" and marks them deprecated. No compatibility view was found in the `sead_model` deploy scripts. | `D7`: decided 2026-12-18 as out of scope for the cutover; see [sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500). |
| `sead_change_control`: `isotope/sqitch.plan` | The three `20260101_DML_SUBMISSION_GLYKOU_*_COMMIT` changes and `20260901_DML_STRUCKE_PILOT_PROJECT_COMMIT` come after `@2026.10`. | No decision needed; phase 2 removes them (`PH2-AC-4`). |
| `sead_change_control`: `bin/deploy-staging` | Builds from a dump (default `./starting_point/sead_master_9_public.sql.gz`), then deploys each Sqitch project by tag. It skips tags that `sqitch status --show-tags` reports as already deployed. | `D14`: whether a dump of S taken partway through the plan carries the Sqitch registry, and so works with this script, is unchecked. |
| `sead_change_control`: `bin/commit-submission`, `bin/deploy-clearinghouse-commit`, `subsystem/deploy/20191217_DDL_CLEARINGHOUSE_SYSTEM.sql` | Clearinghouse commit tooling exists outside the Sqitch change requests. Whether it inserts tracked rows using ID or UUID defaults was not checked. | `D12`: a candidate writer for the decider to assess. |
| `sead_authority_service`: `config/identity_policy.yml` | 12 entity entries, including `taxa_tree_master`. The backfill proposal (checked 2026-12-04) counted 9. The user has stated that the host file differs from the repository. | `D15` must be decided against the host file, not the repository file. |
| `sead_authority_service`: `src/identity/policy.py`, `src/api/identity_router.py` | `accept_uuid` ("accept caller-supplied UUID") is loaded and reported, but no other module under `src/` reads it. | `D9`: the policy field exists, but nothing showed SIMS adopting a supplied UUID. |
| [ingesters/sead_change_request/submission_tables.py](../../../../ingesters/sead_change_request/submission_tables.py) | `submission_uuid` is set with `uuid4()`. | `D8`–`D10` concern this code; phase 3 changes it. |
| [ingesters/sead_change_request/package_builder.py](../../../../ingesters/sead_change_request/package_builder.py) | No reference to UUIDs. | `D10`: the builder has no UUID handling to extend yet. |
| [resources/target_models/sead_standard_model.yml](../../../../resources/target_models/sead_standard_model.yml) | Five columns are declared `type: uuid` (for example `submission_uuid`, `data_provider_uuid`). | `D10`: the target model can already declare UUID columns. This is one option; it is not decided. |
| [backend/app/models/sims.py](../../../../backend/app/models/sims.py) `approved_aggregate_id` | `gt=0`. | No decision needed; phase 3 changes it (`BF P-AC-7`). |

## Scope

**In scope:**

- approval of the cutover, lifecycle and project checklist proposals
- gate owners for gates 1 to 8
- answers, or a phase by which each will be answered, for every Focus item of phase 1
- the decisions that phases 4, 5, 7 and 8 list as blocking. The phase plan does not list them in phase 1 Focus, but phase 5 depends on phase 1 for one of them. Recording them here keeps phases from starting without them.
- recording phase 1 as passed

**Out of scope:**

- the work the decisions lead to: schema changes, provider rows, and software (phases 2 and 3)
- dates and release scheduling for later gates
- compatibility views for the old dataset submission tables, and removal of those tables ([sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500))
- changes to implementation, tests or configuration

**Affected documents:** the four proposals in this folder, [docs/proposals/README.md](../../README.md) and the [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md).

## Decision Register

Decider and date are filled in when each decision is made. "Needed by" is the earliest phase that waits for the answer. "Record in" is where the answer goes.

| ID | Decision | Needed by | Record in | Decider | Answer or answer-by phase | Date |
|---|---|---:|---|---|---|---|
| `D1` | Approve the cutover proposal | 1 | Cutover Status; index row | Roger Mähler | Approved | 2026-12-19 |
| `D2` | Approve the lifecycle proposal | 3 | Lifecycle Status; index row | Roger Mähler | Approved | 2026-12-19 |
| `D3` | Approve the project checklist proposal | 8 | Checklist Status; index row | Roger Mähler | Approved | 2026-12-19 |
| `D4` | Owner of each gate 1–8 | 1 | Cutover gate table | Roger Mähler | Roger Mähler owns all eight gates, by proxy | 2026-12-18 |
| `D5` | Which database is built as S | 2 | Cutover Open Questions | Roger Mähler | A build from empty of the change control release that phase 2 produces | 2026-12-18 |
| `D6` | Provider row and code for each project; how #484 and #485 are closed | 2 | Cutover Open Questions | Roger Mähler | Each registry code has a migration row with the same code; rows are listed under the cutover open question. The Arbodat pilot uses `swedigarch`, row 4. No provider scope existed in SIMS on 2026-12-18. #484 and #485 closed | 2026-12-18 |
| `D7` | Whether legacy compatibility views are required, and who owns them and their removal | 2 | Cutover Open Questions | Roger Mähler | Out of scope for the cutover; [sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500) | 2026-12-18 |
| `D8` | How a hand-written change request gets IDs and UUIDs from SIMS | 3 | Lifecycle Open Questions | Roger Mähler | Tools are deferred to a follow-up proposal, [sead_change_control#509](https://github.com/humlab-sead/sead_change_control/issues/509); until then the author calls the SIMS API | 2026-12-18 |
| `D9` | Whether SIMS adopts a UUID supplied by a source | 3 | Lifecycle Open Questions | Roger Mähler | Yes, but deferred to a follow-up proposal, [sead_authority_service#156](https://github.com/humlab-sead/sead_authority_service/issues/156) | 2026-12-18 |
| `D10` | How the change request builder learns about new UUID columns | 3 | Lifecycle Open Questions | Roger Mähler | From a `public_uuid` property on each tracked entity in the target model | 2026-12-18 |
| `D11` | Repository for the backfill procedure and coverage check | 3 | Backfill Planning Handoff | Roger Mähler | `sead_authority_service` | 2026-12-19 |
| `D12` | Writers outside change control, and consumers, that rely on the dropped defaults or are affected by new UUID columns | 3 | Cutover Open Questions | Roger Mähler | No writer outside change control is allowed; no consumer is affected by the new UUID columns; deviations are handled as bugs | 2026-12-19 |
| `D13` | How the freeze is enforced, and what the start state records | 4 | Cutover "Staging and production" | Roger Mähler | Enforced by the hold on data entry; the start state records, per environment, row count and highest ID of each tracked table and the last deployed change request | 2026-12-19 |
| `D14` | Whether a starting point taken partway through the plan works with the deploy scripts and the Sqitch registry | 5 | Cutover Open Questions | Roger Mähler | Checked in phase 2; the owner of gate 2 records the result | 2026-12-19 |
| `D15` | Which entity types and operations the identity policy enables | 7 | Cutover Open Questions | Roger Mähler | Both operations for all tracked types, except `sample_group`, `sample`, `dataset` and `submission`, which are create only | 2026-12-19 |
| `D16` | Projects, order and pairs; who approves; how step 6 applies to a taxa-only delivery (BugsCEP, the first two projects and the approver answered 2026-12-18) | 8 | Checklist Open Questions | Roger Mähler | Roger Mähler approves; later projects, their order and pairs, and the step 6 rule: answer by phase 8 | 2026-12-19 |

`D1`–`D6` and `D8`–`D15` cover the phase 1 Focus items, with approval split into three. `D7` comes from the cutover proposal's open questions, and `D16` from phase 8, which the phase plan allows to wait.

## Work Breakdown

### Area 1: Approvals and gate owners

**Objective:** The proposals have a recorded approval decision, and every gate has an owner.

**Affected documents:** [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) Status, gate table and the open question "Who owns each gate?"; [IDENTITY_LIFECYCLE_AFTER_CUTOVER.md](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) Status; [PROJECT_PROVIDER_SCOPE_CUTOVER.md](PROJECT_PROVIDER_SCOPE_CUTOVER.md) Status; [docs/proposals/README.md](../../README.md) rows for the three proposals.

**Dependencies:** none.

**Tasks:**

* [x] `T1.1` **Change:** Record an owner for each of the eight gates (`D4`).
  * **Target:** the gate table in "Proposed Design" of [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md).
  * **Current → required:** columns `Gate | Work` → `Gate | Work | Owner | Owner recorded | Result`. Each row gets a named owner and a date. `Result` stays empty until the gate passes. Remove the open question "Who owns each gate?".
  * **Constraints:** Use names the person approving the cutover supplies. Do not infer owners from commit history or from the authors of the proposals.
  * **Result:** 2026-12-18: Roger Mähler owns gates 1–8, by proxy.
  * **Validation:** `V-2`.
* [x] `T1.2` **Change:** Name a decider for each of `D1`–`D3` and `D5`–`D16` in the Decision Register.
  * **Target:** the Decision Register in this plan.
  * **Implementation:** The owner of gate 1 assigns the deciders. One person may decide several items.
  * **Result:** 2026-12-18: Roger Mähler decides all of them. No answers are recorded by this task.
  * **Validation:** `V-1`.
* [x] `T1.3` **Change:** Record the approval decision for the cutover (`D1`), lifecycle (`D2`) and project checklist (`D3`) proposals.
  * **Target:** the Status section of each proposal and its row in [docs/proposals/README.md](../../README.md).
  * **Implementation:** Follow the backfill proposal's form, "Approved YYYY-MM-DD by <name>; not implemented". If a proposal is not approved yet, record in the register the phase by which it must be: phase 1 for `D1`, 3 for `D2`, 8 for `D3`.
  * **Constraints:** Approving the lifecycle proposal requires an answer to its open questions (`D8`–`D10`), as its Planning Handoff says. Do `T3.1`–`T3.3` before or together with `D2`. A proposal changed by an answer is approved in its changed form.
  * **Result:** 2026-12-19: Roger Mähler approved the cutover (`D1`), lifecycle (`D2`) and project checklist (`D3`) proposals.
  * **Validation:** `V-1`, `V-3`.

**Completion evidence:** The gate table shows eight owners with dates. Every register row has a decider. `D1` is recorded as approved.

### Area 2: Decisions for SEAD prerequisites (phase 2)

**Objective:** `D5`–`D7` are answered, so phase 2 can be planned.

**Affected documents:** [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) Open Questions and Current Behavior.

**Dependencies:** `T1.2`.

**Tasks:**

* [x] `T2.1` **Change:** Record which database is built as S (`D5`).
  * **Target:** the cutover open question "Which database is built as S?".
  * **Implementation:** Replace the question with the answer, the decider and the date, in the form "Decided YYYY-MM-DD by <name>: …". If S is not a build from empty at v1.24.0 or later, say so: phase 2 then has to deploy the realignment and drop the ID defaults on it.
  * **Result:** 2026-12-18: S is built from empty, so phase 2 does not have to deploy the realignment or drop ID defaults on an existing database.
  * **Validation:** `V-1`.
* [x] `T2.2` **Change:** Record the provider row and code for each project in the registry (`D6`).
  * **Target:** the cutover open question "Which provider row and code does each project use?".
  * **Implementation:** For each other registry code (listed in Repository Findings), record the `data_provider_id` and `data_provider_code` it uses in `tbl_data_providers`, and which side changes: the registry file or the migration. Decided: `afl_sth`, row 11; `strucke`, row 17; `skea`, row 18. A registry code must never change after it is used (see [the registry README](../../../../deployment/container/resources/data-providers/README.md)), so check SIMS for an existing scope before renaming another one. #484 and #485 were closed on 2026-12-18. Projects that are not decided yet (`D16`) may get an answer-by phase of 2 at the latest.
  * **Result:** 2026-12-18: the rows are `bugscep` 1, `mal` 2, `swedigarch` 4, `dendro_lund` 10, `afl_sth` 11, `dendro_sth` 13, `dendro_guld` 14, `strucke` 17 and `skea` 18. No registry code or migration row has to change for this. `GET /identity/scopes` on the running Authority Service returned only `sead://admin`, `sead://migration` and `sead://reconciliation`: there is no scope under `provider://afl/` or `provider://arbodat-pilot/`, and none named `sead-change-request:*`.
  * **Validation:** `V-1`.
* [x] `T2.3` **Change:** Record whether legacy compatibility views are required and who owns them and their removal (`D7`).
  * **Target:** the cutover open question on compatibility views.
  * **Implementation:** Record either "not required" with the reason, the owner and the consumers that need the views, or that the question is out of scope for the cutover and where it is tracked. v1.24.0 has no such views, only retained legacy tables.
  * **Result:** 2026-12-18: out of scope for the cutover, tracked in [sead_change_control#500](https://github.com/humlab-sead/sead_change_control/issues/500).
  * **Validation:** `V-1`.

**Completion evidence:** The three cutover open questions are replaced by dated answers with deciders.

### Area 3: Decisions for software (phase 3)

**Objective:** `D8`–`D12` are answered, so phase 3 can be planned one repository at a time.

**Affected documents:** [IDENTITY_LIFECYCLE_AFTER_CUTOVER.md](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) Open Questions; [BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) Planning Handoff; [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) Open Questions.

**Dependencies:** `T1.2`.

**Tasks:**

* [x] `T3.1` **Change:** Record how a hand-written SEAD change request gets tracked IDs and UUIDs from SIMS (`D8`).
  * **Target:** the first lifecycle open question.
  * **Implementation:** Name the tool or procedure and its owner. If it is new software, name the repository, so phase 3 can include it.
  * **Result:** 2026-12-18: the tools are out of scope for the cutover, so phase 3 does not include them. [sead_change_control#509](https://github.com/humlab-sead/sead_change_control/issues/509) and `docs/proposals/SIMS_MANUAL_ALLOCATION_TOOLS.md` in `sead_change_control` propose a command-line tool in `sead_change_control` and administrative tools in `sead_authority_service`.
  * **Validation:** `V-1`.
* [x] `T3.2` **Change:** Record whether SIMS adopts a UUID that a source supplies (`D9`).
  * **Target:** the second lifecycle open question.
  * **Implementation:** If yes, add it to phase 3 Authority Service work: `accept_uuid` is in the policy but no code under `sead_authority_service/src/` acts on it. If no, record that callers' UUIDs are ignored for tracked entities.
  * **Result:** 2026-12-18: yes, but not in phase 3. [sead_authority_service#156](https://github.com/humlab-sead/sead_authority_service/issues/156) and `docs/proposals/future/SIMS_ADOPT_PROVIDER_UUIDS.md` in `sead_authority_service` describe the feature and what current work must preserve. It changes the "UUID intake" rule in `docs/SIMS/DESIGN.md`, which today says not to adopt a provider UUID.
  * **Validation:** `V-1`.
* [x] `T3.3` **Change:** Record how the change request builder learns about UUID columns (`D10`).
  * **Target:** the third lifecycle open question.
  * **Implementation:** Record the source, for example declaring `type: uuid` columns in [sead_standard_model.yml](../../../../resources/target_models/sead_standard_model.yml), and how the 54 new columns from phase 2 get there.
  * **Result:** 2026-12-18: a `public_uuid` property next to `public_id` in the target model, on each entity in the backfill entity set. It needs a change to the target model's Python definition, a check against the schema reference, and a change request builder that fails when a tracked entity has none. The entries for the new columns are added with or after the phase 2 release.
  * **Validation:** `V-1`.
* [x] `T3.4` **Change:** Record the repository for the backfill procedure and coverage check (`D11`).
  * **Target:** "Planning Handoff" in [BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md), as a confirmed decision with decider and date.
  * **Constraints:** The backfill is already approved. Record only the repository; do not change the design.
  * **Result:** 2026-12-19: `sead_authority_service`, decided by Roger Mähler.
  * **Validation:** `V-1`.
* [x] `T3.5` **Change:** Record the writers outside change control and the consumers that rely on the dropped ID or UUID defaults, or are affected by new UUID columns (`D12`).
  * **Target:** the last cutover open question.
  * **Implementation:** Record the list, or "none", with who checked. Candidates found in planning: the Clearinghouse commit tooling (`bin/commit-submission`, `bin/deploy-clearinghouse-commit`, and the Clearinghouse functions in `subsystem/deploy/`), SEAD views, and Clearinghouse functions over tracked tables. Mark each as "changes in phase 3" or "not affected".
  * **Result:** 2026-12-19: none, decided by Roger Mähler as a rule; see the cutover open question. The candidates found in planning were not inspected.
  * **Validation:** `V-1`.

**Completion evidence:** The three lifecycle open questions and the cutover writer question have dated answers. The backfill handoff names a repository.

### Area 4: Decisions for later phases (4, 5, 7, 8)

**Objective:** `D13`–`D16` each have an answer, or a recorded phase by which they will be answered.

**Affected documents:** [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md); [PROJECT_PROVIDER_SCOPE_CUTOVER.md](PROJECT_PROVIDER_SCOPE_CUTOVER.md) Open Questions.

**Dependencies:** `T1.2`.

**Tasks:**

* [x] `T4.1` **Change:** Record how the freeze is enforced and what its start state records (`D13`), or that it will be answered before phase 4 starts.
  * **Target:** "Staging and production" in [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md).
  * **Result:** 2026-12-19: decided by Roger Mähler; see "Staging and production" in the cutover proposal.
  * **Validation:** `V-1`.
* [x] `T4.2` **Change:** Record who checks, and by which phase, whether a starting point taken partway through the plan works with `bin/deploy-staging` and the Sqitch registry (`D14`). Record the answer if it is already known.
  * **Target:** the cutover open question on deploy scripts.
  * **Constraints:** The answer-by phase must be no later than 5. The check must happen before phase 5, because phase 5 cannot create S without it. A rehearsal during phase 2 is the earliest point.
  * **Result:** 2026-12-19: checked in phase 2 (`PH2-AC-8` in the phase plan). The answer is not known yet.
  * **Validation:** `V-1`.
* [x] `T4.3` **Change:** Record the entity types and operations to enable (`D15`), or an answer-by phase no later than 7.
  * **Target:** a new cutover open question, or an answer under gate 7.
  * **Implementation:** Name the identity policy file that is being compared: the host file, which differs from the repository. If the `taxa` rename (phase 3) affects the answer, say so.
  * **Result:** 2026-12-19: decided by Roger Mähler; see the cutover open questions. The repository file was compared; the host file was not read.
  * **Validation:** `V-1`.
* [x] `T4.4` **Change:** Record the project decisions (`D16`), or record that they are answered in phase 8.
  * **Target:** the Open Questions in [PROJECT_PROVIDER_SCOPE_CUTOVER.md](PROJECT_PROVIDER_SCOPE_CUTOVER.md).
  * **Constraints:** `T2.2` needs each enabled project's provider code by phase 2. Any project not named by then needs a provider row added later, through a change request.
  * **Result:** 2026-12-19: Roger Mähler confirmed as approver. Later projects, their order and pairs, and the step 6 rule for a taxa-only delivery, are answered in phase 8.
  * **Validation:** `V-1`.

**Completion evidence:** Each of `D13`–`D16` has an answer or a phase number no later than its "Needed by".

### Area 5: Review and pass gate 1

**Objective:** Gate 1 is recorded as passed, and the phase plan reflects the decisions.

**Affected documents:** [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) gate table; [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) Current Position and the Readiness of phases 2–8; this plan.

**Dependencies:** Areas 1–4.

**Tasks:**

* [x] `T5.1` **Change:** Review the register and the proposals against the phase 1 Focus list (`VM-1`).
  * **Target:** this plan and the documents in "Record in".
  * **Implementation:** Run `V-1` to `V-3`. Fix any gaps before passing the gate.
  * **Result:** 2026-12-19: all 16 rows have an answer or an answer-by phase in the document they name. Fixed during the review: the step 6 question for a taxa-only delivery had no register row and is now part of `D16`; the checklist did not name the phase that answers its two open questions.
  * **Validation:** `V-1`, `V-2`, `V-3`.
* [x] `T5.2` **Change:** Update the phase plan to match the decisions.
  * **Target:** "Current Position" and each phase's **Readiness** and **Task-Plan Handoff** "Blocking" line in [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md).
  * **Implementation:** Set a phase to "Ready for a task plan" only when all its blocking decisions are answered. Add `D13`–`D15` to phase 1 Focus, so the phase plan matches this plan.
  * **Result:** 2026-12-19: phase 2 is ready; phases 3, 4, 6 and 7 were already marked ready. Phase 5 waits for the starting point check in phase 2, and phase 8 for `D16`. The phase plan now also carries `public_uuid` (`D10`), the check of data that only production holds (`D5`), the `master_set_id` check (`D7`) and the v1.26.0 release.
  * **Validation:** `V-3`.
* [x] `T5.3` **Change:** Record gate 1 as passed.
  * **Target:** the gate 1 `Result` cell in [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md), and the Progress Tracker of this plan.
  * **Implementation:** Write "Passed YYYY-MM-DD, <owner>".
  * **Result:** 2026-12-19: recorded as passed by Roger Mähler.
  * **Validation:** `V-2`.

**Completion evidence:** The gate 1 result is recorded, and phases 2–8 show readiness that matches the register.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T1.1`, `T5.3` | `V-2` | The gate table has a named owner and date for gates 1–8, and a recorded result for gate 1 |
| `PH1-AC-2` | `T1.2`, `T1.3`, `T2.1`–`T2.3`, `T3.1`–`T3.5`, `T4.1`–`T4.4`, `T5.1`, `T5.2` | `V-1`, `V-3` | Every register row has a decider, a date, and an answer or an answer-by phase no later than "Needed by"; the answers are in the documents the register names |

## Validation And Testing

No automated tests apply. Phase 1 changes only documents.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Decision register against the phase 1 Focus list and later phases' blocking decisions (`VM-1`) | Manual: for each of `D1`–`D16`, open the "Record in" location and confirm the answer, decider and date. Where only a phase is recorded, confirm it is no later than "Needed by". Confirm each Focus bullet in the phase plan maps to at least one register row. | `PH1-AC-2` | All 16 rows complete; no Focus bullet without a row | Pass on 2026-12-19: all 16 rows complete, every Focus bullet has a row |
| `V-2` | Gate owners (`VM-1`) | Manual: read the gate table in [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md). Then `grep -n "TBD" docs/proposals/done/CUTOVER_AND_DEPLOYMENT/SEAD_IDENTITY_CUTOVER.md` | `PH1-AC-1` | Eight rows with owner and date; the gate 1 result is filled in; no `TBD` in the owner column | Pass on 2026-12-19: eight owners with dates, gate 1 result recorded, no `TBD` |
| `V-3` | Links in the changed documents | `lychee --offline --no-progress --root-dir . docs/proposals/done/CUTOVER_AND_DEPLOYMENT/*.md docs/proposals/README.md`. `make check-doc-links` does not scan `docs/proposals/`. | `PH1-AC-2` (documents readable and linked) | 0 errors | Pass on 2026-12-17: 81 OK, 0 errors, 26 excluded |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Gate owners and gate 1 result | [SEAD_IDENTITY_CUTOVER.md](SEAD_IDENTITY_CUTOVER.md) gate table | `T1.1`, `T5.3` | `V-2` passes |
| Approval records | Status of the cutover, lifecycle and checklist proposals; [docs/proposals/README.md](../../README.md) | `T1.3` | Status and index row agree |
| Answers for SEAD, software and later phases | Cutover and lifecycle Open Questions; "Staging and production" in the cutover proposal | `T2.1`–`T2.3`, `T3.1`–`T3.3`, `T3.5`, `T4.1`–`T4.3` | Dated answers with deciders |
| Backfill repository | Backfill "Planning Handoff" | `T3.4` | Repository named |
| Project decisions | Checklist Open Questions | `T4.4` | Answer or "phase 8" recorded |
| Updated phase plan | [SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md) | `T5.2` | Readiness matches the register |
| Completed register and tracker | This plan | `T1.2`, `T5.1`, `T5.3` | All rows and areas complete |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Approvals and gate owners | Done | None | `D4` decided and deciders named 2026-12-18; `D1`–`D3` approved 2026-12-19 |
| Area 2: SEAD decisions | Done | `T1.2` | `D5`–`D7` decided 2026-12-18 |
| Area 3: Software decisions | Done | `T1.2` | `D8`–`D10` decided 2026-12-18; `D11` and `D12` decided 2026-12-19 |
| Area 4: Later-phase decisions | Done | `T1.2` | `D13` and `D15` decided 2026-12-19; `D14` answered by phase 2, `D16` by phase 8 |
| Area 5: Review and pass gate 1 | Done | Areas 1–4 | Gate 1 passed 2026-12-19 |

## Definition Of Done

* [x] `PH1-AC-1` and `PH1-AC-2` have the evidence listed in Acceptance-Criteria Coverage.
* [x] All 16 register rows have a decider, a date, and an answer or an answer-by phase no later than the phase that needs it.
* [x] Every answer is in the document the register names. No answer is recorded only in this plan.
* [x] The proposal Status lines and [docs/proposals/README.md](../../README.md) agree.
* [x] The phase plan's Readiness lines match the register.
* [x] `V-3` reports 0 errors.
* [x] Gate 1 is recorded as passed, with owner and date.

## Risks And Open Questions

- **The follow-up proposals for `D8` and `D9` are not merged.** `SIMS_MANUAL_ALLOCATION_TOOLS.md` and `SIMS_ADOPT_PROVIDER_UUIDS.md` are on the branches `docs/propose-tools-for-manual-sims-identity` (`sead_change_control`) and `docs/defer-adopting-provider-supplied-uuids-in` (`sead_authority_service`), checked 2026-12-19. Nothing in the cutover depends on them.
- **Production was not compared with a build from empty (`D5`).** S is built from empty, and production is replaced by a copy of it. Rows that only production holds, for example from the Clearinghouse commit tooling or manual edits, would be lost. Compare the two before gate 5, and move any such data into change requests.
- **The host policy file differs from the repository file.** It was not read. `D15` covers all tracked types, so the answer does not depend on the difference, but phase 7 must update the host file.
