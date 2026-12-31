# AI Project Advisor — Phase 1 Task Plan

## Phase Summary

**Phase:** Grounding contracts and reviewed scenarios\
**Readiness:** Validated; Phase 1 complete and `VM-1` accepted. The approved university-network provider replaces the previously required local and hosted pair.\
**Sources:** [Advisor proposal](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md) and [Phase 1](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_PLAN.md#phase-1-grounding-contracts-and-reviewed-scenarios)\
**Review:** `@roger-mahler`, acting on behalf of Phil Buckland, approves fixture expectations and evaluation thresholds.

Define what the MVP can say about an entity or a project, what evidence it can use, and how to verify its answers before building it. The MVP covers `S1`/`S2` × `G1`/`G4` using `E1` and authorized `E2`. Phase 2 consumes the frozen scenarios, approved policy, and provider selections. Phase 3 implements the contracts.

1. [x] `PH1-AC-1` (from `P-AC-2`, `P-AC-5`, `P-AC-6`, `P-AC-14`) Contracts distinguish saved/editor inputs, changed references, unknown provenance, and partial/sample coverage. They define how to record check outcomes and attributable findings, when deterministic checks can assign stronger support labels, and how truncation limits claims.
2. [x] `PH1-AC-2` (from `P-AC-4`, `P-AC-12`, `P-AC-13`) Disclosure, governed storage, retention, and export handling are defined for the selected provider; unresolved categories are withheld.
3. [x] `PH1-AC-3` (from `P-AC-1`, `P-AC-2`, `P-AC-3`, `P-AC-6`, `P-AC-11`) Reviewed fixtures cover the four MVP scope/goal cells, clarification, omitted checks, partial runs, incompatible inputs, and overbroad claims citing real results. Fixtures define acceptable alternatives, claim-level evidence, repeat-run counts, and pass thresholds. Skill runs provide comparison data; maintainer-reviewed findings determine correctness.
4. [x] `PH1-AC-4` (from `P-AC-9`, `P-AC-16`) The inventory identifies compatible existing diagnostics, missing controls, the selected spike provider, and assumptions needing deployment verification.

## Repository Findings

**Repository basis:** `shapeshifter-project-ai-advisor` at `732224d6d70875c8d84dd75e77eeb1edcedf8884`, reviewed December 31, 2026. The maintainer clarification is included in this commit. No uncommitted source inputs were needed at the final planning snapshot. The proposal's staging baseline is historical; deployed capabilities were not verified during planning.

| Evidence | Finding | Planning implication |
|---|---|---|
| [projects.py](../../../backend/app/api/v1/endpoints/projects.py) `validate_project`; [validation.py](../../../backend/app/api/v1/endpoints/validation.py) `validate_entity`, `validate_project_data`, `validate_target_model` | All four routes use an authorized saved-project locator. They do not execute unsaved editor YAML. | Record the actual saved inputs per route. Never reuse a saved result to validate unsaved edits. |
| [validation_service.py](../../../backend/app/services/validation_service.py) `ValidationService`; [data_validation_orchestrator.py](../../../backend/app/validators/data_validation_orchestrator.py) `FullDataFetchStrategy`, `SinglePassDataFetchStrategy`, `DataValidationOrchestrator._validate_entity`; [shapeshift_service.py](../../../backend/app/services/shapeshift_service.py) `normalize_project` | Full validation reloads the project for normalization. Preview and single-pass paths can use the shared service. An empty frame skips later checks even if selected; other checks run outside selectable-check logic. | Capture identifiers at the loads and data reads actually used. Do not equate selected checks or completed entities with executed checks. |
| [backend result model](../../../backend/app/models/validation.py) `ValidationResult`; [frontend result type](../../../frontend/src/types/validation.ts) `ValidationResult`; [validation store](../../../frontend/src/stores/validation.ts) | The existing result carries issues, mode, run status, and entity statuses, but not input provenance or individual check outcomes. Missing target-model configuration can yield a valid result without a conformance check. | Preserve the original result and stable issue codes. Define a separate provenance record and distinguish skipped conformance from an invalid configured reference. |
| [project_data_provider_service.py](../../../backend/app/services/project_data_provider_service.py) `fixed_row_errors`; [validation_service.py](../../../backend/app/services/validation_service.py) `_provider_row_target_issues` | Structural validation requires a fixed provider row even when data validation selects another entity. The target database lookup for the provider row is skipped if that entity is not selected. | Include the fixed row in the synthetic saved project and use `sample`-only data validation to capture a clean result without consulting SEAD. |
| [project_mapper.py](../../../backend/app/mappers/project_mapper.py) `ProjectMapper.to_core`; [data_providers.py](../../../backend/app/api/v1/endpoints/data_providers.py) `list_data_providers`; [project_provider_binding_service.py](../../../backend/app/services/project_provider_binding_service.py) `validate_write`; [materialization_service.py](../../../backend/app/services/materialization_service.py); [mapping_manager.py](../../../src/reconciliation/mapping_manager.py) `load_snapshot` | Core mapping resolves project inputs. Provider registration and project binding are separate checks. Materialization records `source_state`. A mapping snapshot includes a sidecar content version; an absent sidecar can parse as an empty catalog. | Keep raw directives and save behavior unchanged. Record authorized `E2` inputs, including availability and identity; do not conflate an empty result with a confirmed absence or grant access from registry membership. |
| [integrity troubleshooter](../../../backend/app/services/integrity_troubleshooter_service.py) `inspect`, `_normalize_frames`; [link baseline](../../../backend/app/services/link_baseline_service.py) `build_baseline`, `_replay`; [link trials](../../../backend/app/services/link_trial_service.py) `run_trial`; [link context store](../../../backend/app/services/link_experiment_context_store.py) `LinkExperimentContextStore` | Existing services inspect a saved FK, replay a linking pass, and try alternative keys from retained inputs. The context store holds owner/project-scoped snapshots with a 15-minute default TTL. Estimates and output caps are not end-to-end execution limits. | List these as Phase 4 reuse candidates, not MVP tools or proof of authorization, resource enforcement, or durable replay. |
| [state_manager.py](../../../backend/app/core/state_manager.py) `ApplicationState`, `ProjectSession`; [sessions.py](../../../backend/app/api/v1/endpoints/sessions.py); [operations guide](../../OPERATIONS.md) | Editing sessions manage active projects. Deployment image labels identify the Git revision, and project, registry, and shared data paths are deployment settings. | Verify deployment inputs without collecting credentials. Do not use editing sessions, ephemeral link contexts, routine logs, or the project directory as the Advisor record store. |

## Scope

- **In scope:** Deployment and diagnostic inventory; MVP input, output, and context contracts; disclosure and storage decisions; first versioned knowledge pack; synthetic or approved sanitized evaluation fixtures; maintainer review and Phase 2 handoff. Resolve proposal questions 1–4 and 10 for the MVP.
- **Out of scope:** Production code or configuration changes, new validation of editor YAML, provider calls or a model runner, Phase 2 harness selection, live pipeline probes, exact-replay retention, history comparisons, MCP, generated code, proposals, and apply. Use only disposable local fixtures for validation captures; do not change a deployed project or use a live research dataset.

## Work Breakdown

All four `foundation/` files named below are new, non-runtime artifacts under this topic folder. Do not move them into runtime resources or add new library dependencies in this phase.

### Area 1: Verify the deployment inputs and reuse candidates

**Objective:** Record what is available, how it was verified, and which claims cannot be made for each intended deployment.\
**Affected code:** Read-only inspection of the routes and services listed in Repository Findings; no edits.\
**Dependencies:** Source proposal and phase plan. Request deployment facts from authorized operators if they are not available locally.

* [x] `T1.1` **Change:** Record the deployment evidence inventory.
  * **Target:** `foundation/DEPLOYMENT_AND_DISCLOSURE.md` (`NEW`), deployment inventory.
  * **Current → required:** Replace assumptions based on the old staging commit with per-deployment status and a recorded revision or an explicit limit on verification.
  * **Implementation:** For each intended MVP deployment, record its image/revision, the four saved validation routes, editor versus saved input sources, target model, provider binding, materialized snapshot, and mapping sidecar. Record the supported read path, authorization, version identifier or lack of one, and whether each input is verified, unavailable, or unverified. Separate evidence read in the checkout from evidence confirmed by an operator. Report which deployments and `E2` inputs the MVP can rely on.
  * **Constraints:** Do not read secrets or copy real project content into the inventory. No deployment writes, validation pipeline runs against deployed projects, or claims based on an unverified image.
  * **Validation:** `V-1`.
* [x] `T1.2` **Change:** Compare diagnostics with the later Advisor requirements.
  * **Target:** `foundation/DEPLOYMENT_AND_DISCLOSURE.md` (`NEW`), diagnostic inventory; `IntegrityTroubleshooterService.inspect`, `LinkBaselineService.build_baseline`, `LinkTrialService.run_trial`, and `LinkExperimentContextStore` (reference only).
  * **Current → required:** Turn candidate service names into a scoped reuse decision for each operation.
  * **Implementation:** Record inputs, supported outputs, scope and lifetime, cache use, and existing authorization or resource checks. Identify gaps in provenance/artifacts, caller checks, disclosure, execution limits, cancellation, and concurrency. Keep estimates separate from guarantees. Record why a candidate fits, needs additional controls, or cannot be reused for a given operation.
  * **Constraints:** Do not test new probes, expose endpoints, or choose numerical Phase 4 execution budgets here.
  * **Validation:** `V-1`.

**Completion evidence:** A deployment/operation matrix with a source, status, and explicit limitation on every unverified row.

### Area 2: Specify provenance, context, and claim checks

**Objective:** Give Phase 3 an unambiguous contract that preserves the existing validation result.\
**Affected code:** Existing validation routes, services, mapper, and validation DTOs in Repository Findings (reference only).\
**Dependencies:** `T1.1` for the deployment input catalog.

* [x] `T2.1` **Change:** Define execution-time records for the four saved validation routes.
  * **Target:** `foundation/MVP_CONTRACTS.md` (`NEW`), input and coverage contract.
  * **Current → required:** Move from mode and coarse completion only to a separately recorded run ID, application/check versions, actual inputs, and attributable outcomes without altering the existing payload.
  * **Implementation:** Trace `POST /api/v1/projects/{name}/validate`, `POST /api/v1/projects/{name}/entities/{entity_name}/validate`, `POST /api/v1/projects/{name}/validate/data`, and `POST /api/v1/projects/{name}/validate/target-model`. For each, name the load/resolve/check points that can supply identifiers and what must be recorded as unknown. Include repeated project loads, referenced files, cached data, target-model and relevant deployment inputs, and requested versus actual mode, scope, checks and entities. Specify per entity/check `completed`, `skipped`, `failed`, `not applicable`, or `unknown`, with findings or outcomes tied to the executing check. Handle omitted or empty selections, always-run checks, empty data, partial `single_pass` and sampling, and absent versus broken target-model configuration.
  * **Constraints:** Preserve mapper/directive behavior, original results and issue codes. Do not infer completion from an empty issue list, infer full coverage from a sample, or attach a current digest to a historical run. Saved/unsaved incompatibility or unknown relevant inputs cannot support a current verification claim. Defer exact-replay retention.
  * **Validation:** `V-0`, `V-2`.
* [x] `T2.2` **Change:** Define context and claim acceptance rules.
  * **Target:** `foundation/MVP_CONTRACTS.md` (`NEW`), context manifest, compatibility, and response contract.
  * **Current → required:** Define when a report can be cited as current, historical, or unverified, and what a claim may conclude from it.
  * **Implementation:** Specify manifest fields, context selection/size and truncation rules, and authorized `E2` snapshot handling, including absent, withheld, and stale inputs. Provide a decision table for claim kind, support status, source, scope, and coverage. Bind `direct` to recorded fields and `rule_supported` to applicable versioned rules. Require a deterministic predicate and application-rendered result for `supported` or `disputed`. Preserve original validator reports, stable issue codes and distinct occurrence IDs per run. Define rejection of unknown citations and rejection or replacement of unsupported assertions. Allow bounded clarification and keep model-written interpretations advisory.
  * **Constraints:** Do not use citation presence as proof of support. Reject or replace an assertion that an omitted check passed, not just its label. Exclude unnecessary raw rows and never make an unscanned scope look complete. The MVP does not start a probe when a result cannot be used.
  * **Validation:** `V-2`, `V-5`.

**Completion evidence:** The route map and decision tables produce an explicit outcome for each case in `V-2`, without an API or UI change.

### Area 3: Approve provider disclosure and records policy

**Objective:** Select the Phase 2 provider and define where Advisor records may be kept.\
**Affected code:** Deployment settings and session/state code in Repository Findings (reference only).\
**Dependencies:** `T1.1` and `T2.1` for the data categories and their origin.

* [x] `T3.1` **Change:** Select the approved university-network spike provider and approve its disclosure rules.
  * **Target:** `foundation/DEPLOYMENT_AND_DISCLOSURE.md` (`NEW`), provider decisions and disclosure matrix.
  * **Current → required:** Replace the candidate provider names in the proposal with an approved spike configuration and enforceable disclosure decisions.
  * **Implementation:** Record provider, model/version selection, approved environment, and rationale without secrets. For university-only mode, specify allow, redact, or withhold for questions, history, names and metadata, raw directives versus resolved values, validation results, row summaries, artifacts, and export/log destinations. Use only approved synthetic input for the spike. Record the approved HTTP transport and its exposure risk. If the provider configuration cannot be approved, record the blocker rather than implying Phase 2 can call it.
  * **Constraints:** Credentials never enter prompts, ordinary logs, fixtures, or exports. Unknown categories are withheld. University-only mode calls only the approved university-network endpoint and has no external fallback; provider unavailability is an explicit failure. Do not call the provider in Phase 1.
  * **Validation:** `V-3`.
* [x] `T3.2` **Change:** Decide the governed store and retention for each record type.
  * **Target:** `foundation/DEPLOYMENT_AND_DISCLOSURE.md` (`NEW`), record lifecycle and export policy.
  * **Current → required:** Separate Advisor conversation, manifest, citation, audit and later artifact records from ordinary editor state and logs.
  * **Implementation:** Record chosen storage and deployment location, project-scoped read/write/export roles, retention periods and deletion, audit exceptions, and export disclosure. Define what an operator may see in routine logs and what a user can review about sent or exported content. Mark exact replay and history decisions as Phase 4 items and define how the MVP reports unavailable evidence.
  * **Constraints:** Require explicit approval of the provider/store decisions before closing `VM-1`. Do not deploy the store, modify project state, or implement an export endpoint here.
  * **Validation:** `V-3`, `V-6`.

**Completion evidence:** A signed-off matrix, selected spike provider, and a store decision with no undefined consent or retention for MVP records.

### Area 4: Curate the first knowledge pack

**Objective:** Prepare versioned rules that the frozen fixtures can cite.\
**Affected code and docs:** [semantic rules](../../rules/semantic_rules.yml), [configuration guide](../../CONFIGURATION_GUIDE.md), [target-model guide](../../TARGET_MODEL_GUIDE.md), [standard target model](../../../resources/target_models/sead_standard_model.yml), [configuration-review skill](../../../.agents/skills/review-shapeshifter-configuration/SKILL.md), and [reconciliation client](../../../backend/app/clients/reconciliation_client.py) `get_service_manifest` (reference only).
**Dependencies:** `T2.2` for citation identity; verify sources before marking a rule stable.

* [x] `T4.1` **Change:** Author a versioned pack and define source sync.
  * **Target:** `foundation/mvp_knowledge_pack.yml` (`NEW`); record source-sync decisions in `foundation/DEPLOYMENT_AND_DISCLOSURE.md` (`NEW`).
  * **Current → required:** Replace ad hoc claims about SEAD with reviewed, applicable rule entries and pinned sources for the MVP.
  * **Implementation:** Use stable rule IDs and the proposal's rule fields, including source, status, confidence, caveats, applicability, and review date. Cover the fixture needs for directives, FK and three-tier identity advice, target-model requirements, provider binding, materialized/sidecar limits, and SIMS versus reconciliation responsibilities. Verify SIMS claims against `sead_authority_service:docs/SIMS/CONCEPTUAL_MODEL.md` and `docs/SIMS/DESIGN.md`. Verify the authorized location, revision, review cadence, and fetch method for the Authority Service and other sibling sources; record fetch/review dates and how to mark stale entries. Record when a fact needs an authorized live read rather than a copied rule, such as deployment-specific reconciliation types.
  * **Constraints:** Do not copy entire source documents into the pack. Keep disputed identity, ownership, or association rules qualified or omit them. If a necessary source is unavailable, record that limitation and withhold the unsupported claim; do not substitute a historical schema dump or assume that a runtime value was checked.
  * **Validation:** `V-4`, `V-6`.

**Completion evidence:** A parseable, versioned pack whose stable entries can be traced to reviewed source revisions and whose caveats limit how each rule is used.

### Area 5: Freeze reviewed MVP scenarios and thresholds

**Objective:** Give Phase 2 executable inputs and a scoring standard that does not depend on model agreement.\
**Affected tests:** [validation API tests](../../../backend/tests/api/v1/test_validation.py), [selectable-check tests](../../../backend/tests/validators/test_data_validation_validator_selection.py), and [validation service tests](../../../backend/tests/services/test_validation_service.py) (reference and baseline only).\
**Dependencies:** `T2.1`, `T2.2`, approved disclosure from `T3.1` and `T3.2`, and versioned rules from `T4.1`.

* [x] `T5.1` **Change:** Create the MVP scenarios with reproducible inputs and checkable expectations.
  * **Target:** `foundation/mvp_scenarios.yml` (`NEW`), fixture inputs, expected claims, and deliberately invalid outputs.
  * **Current → required:** Turn proposal examples and existing tests into frozen fixtures for all four MVP cells, including one-question clarification. Use entity-level explanation of a validation message, entity-level FK advice, project-level explanation of a dependency problem, and project-level advice that accounts for provider or materialized state. Verify expected results against the actual rules and appropriate validation results.
  * **Implementation:** Pin the raw/resolved project identifiers, app/check versions, target-model and knowledge-pack revisions, and any relevant data/deployment snapshot. Capture the complete saved-project run with `validators=column_exists,non_empty_result` and no issues using `V-5`. Store the original result and separate reviewed check annotations; the current API does not emit that provenance. Add variants for unknown/mismatched provenance, unsaved edits, changed references with unchanged raw YAML, sampled and partial runs, selected but not executed checks, missing target model, duplicate issue codes, truncation, unavailable/withheld `E2`, and unknown citations. Include a real citation attached to an overbroad claim and a model interpretation mislabeled as `supported` or `disputed`. Give each fixture expected findings, acceptable alternatives, required citation IDs, scope, limitations, and disallowed claims.
  * **Constraints:** Use synthetic or explicitly approved sanitized inputs and never retain actual credentials, host paths, or private research data. Distinguish captured payload from intentionally constructed fixture metadata. Do not use later verification/review tools as a prerequisite for an MVP answer.
  * **Validation:** `V-2`, `V-5`.
* [x] `T5.2` **Change:** Approve and freeze evaluation parameters and record `VM-1`.
  * **Target:** `foundation/mvp_scenarios.yml` (`NEW`), version, rubric, and sign-off; this task plan's progress and validation results.
  * **Current → required:** Freeze maintainer-approved expected findings, alternatives, per-claim evidence and numeric repeat counts/pass thresholds before the Phase 2 runner or Phase 3 product is implemented.
  * **Implementation:** Define how to score each claim category and capability cell, how clarification and accepted alternatives count, and which disclosure, unsupported-claim, scope, or citation failures fail the gate regardless of the aggregate score. Walk through equivalent accepted answers and negative outputs by hand. Define the skill-comparison record: skill revision, repository/fixture versions, tools available, sanitized prompt, and reviewer notes. Record the maintainer's approval and date against the frozen versions, the disposition of all four phase criteria, and the phase that owns each deferred decision.
  * **Constraints:** Skill agreement alone is never a pass. Do not implement the runner, run hosted evaluations, or change thresholds after seeing model results. Stop and report evidence if the repository state conflicts with the plan; do not broaden the design.
  * **Validation:** `V-5`, `V-6`.

**Completion evidence:** Approved, frozen inputs and numerical thresholds for Phase 2, with every critical negative case failing the manual rubric.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T2.1`, `T2.2`, `T4.1`, `T5.1` | `V-0`, `V-2`, `V-4`, `V-5`, `V-6` | Four route contracts, claim decision table, versioned rules, and fixture cases for scope and provenance. |
| `PH1-AC-2` | `T3.1`, `T3.2` | `V-3`, `V-6` | Reviewed provider/storage decisions; disclosure and retention outcomes for allowed and withheld data. |
| `PH1-AC-3` | `T5.1`, `T5.2` | `V-5`, `V-6` | Frozen four-cell fixtures, alternatives, evidence requirements, skill-comparison record shape, and approved numerical thresholds. |
| `PH1-AC-4` | `T1.1`, `T1.2`, `T3.1` | `V-1`, `V-3`, `V-6` | Verified reuse inventory and gaps, deployment evidence or limits, and the identified spike provider. |

## Validation And Testing

No new automated product tests are needed for this phase. The baseline uses existing tests; the remaining checks review the new contracts and fixtures, not a running Advisor.

| ID | Check and target | Method and expected result | Covers | Baseline |
|---|---|---|---|---|
| `V-0` | Existing check selection and conformance behavior | Run the command below. Omitting uniqueness suppresses its findings; an explicit empty selection runs no selectable checks; no configured target can return valid, but a missing configured reference or required direct-FK target reports an error. | `PH1-AC-1` | **Pass**, 8 tests, no skips, December 31, 2026. |
| `V-1` | Deployment and diagnostic inventory in `DEPLOYMENT_AND_DISCLOSURE.md` | Compare each deployment row with checked-in configuration or authorized operator evidence and each service row with its implementation. Trace a retained trial back to its saved project and lifetime. Verify that cache behavior, output caps, and approximate budgets are not described as enforceable execution limits. | `PH1-AC-4` | Not run: inventory and deployment confirmation are phase outputs. |
| `V-2` | Route and claim walkthrough in `MVP_CONTRACTS.md` | Walk one recorded input through each route entry. Swap a referenced input with raw YAML unchanged, use an unsaved edit, omit a check, select a check on empty data, omit the target model, and compare `sample` with partial `single_pass`. Confirm the decision tables preserve original payloads, mark unknown/skipped cases, do not claim they passed, and limit claims to recorded scope. Exercise a duplicate issue code, valid citation for an overbroad claim, and unknown citation; only the distinct, supported occurrence and scope can be reported. | `PH1-AC-1` | Not run: contract is a phase output. |
| `V-3` | Disclosure, storage, and provider decision walkthrough | Apply the matrix to a synthetic question, prior turn, raw and resolved directive, validation message, and artifact, with a withheld category. Check deny-by-default, no credential in any destination, university-only calls restricted to the approved endpoint without external fallback, project-scoped records, and explicit retention/export dispositions. Confirm the selected provider/model has an approved spike configuration and that HTTP exposure is recorded. | `PH1-AC-2`, `PH1-AC-4` | Not run: policy decisions are phase outputs. |
| `V-4` | YAML pack and source review | Parse the pack with `yaml.safe_load` using the repository Python environment. Check distinct IDs, version and proposal rule fields; follow each source at its recorded revision. Confirm no contested or unreachable source is presented as stable and the refresh policy states when live facts must be checked or withheld. | `PH1-AC-1` | Not run: pack is a phase output. |
| `V-5` | Frozen fixture capture and rubric review | Use the capture method below. Parse the scenario YAML, confirm all four cells and the negative cases in `T5.1`, and resolve every required citation against the pinned fixture/pack. Score two accepted alternatives and the deliberately invalid outputs against the approved rubric. Confirm alternatives score consistently, contract violations fail, and repeat-run counts and pass thresholds are numeric and frozen. | `PH1-AC-1`, `PH1-AC-3` | Synthetic API capture confirmed offline during planning: valid `complete` run, only `sample` complete, no issues. Fixture and rubric review not run: these are phase outputs. |
| `V-6` | `VM-1` maintainer review and document checks | Run the offline link checker below. Review completed `V-1`–`V-5` evidence and baseline results; record `PH1-AC-1` through `PH1-AC-4` dispositions, approved deliverable versions, and owners by phase for deferrals. Do not mark the phase done if an MVP decision remains open. | All four phase criteria | Not run: full `VM-1` requires phase outputs. |

`V-0` from the repository root:

```bash
uv run --no-sync python -B -m pytest -p no:cacheprovider -q \
  backend/tests/validators/test_data_validation_validator_selection.py \
  backend/tests/services/test_validation_service.py::TestValidateTargetModel::test_projects_without_target_model_return_empty_valid_result \
  backend/tests/services/test_validation_service.py::TestValidateTargetModel::test_direct_fk_declaration_without_target_model_returns_specific_error \
  backend/tests/services/test_validation_service.py::TestValidateTargetModel::test_missing_target_model_file_returns_a_validation_error
```

`V-5` capture method:

1. In a private scratch directory, create `test_advisor_fixture_capture.py` (`NEW`, temporary only), using `authorized_client` from `backend.tests.conftest`. Use the project creation payload from `_create_data_validation_project` in `backend.tests.api.v1.test_validation` as the starting point. Add a fixed `data_provider` entity with `public_id: data_provider_id`, `keys: [data_provider_code]`, `columns: [data_provider_code, data_provider_name]`, and `values: [[1, 4, test-provider, Test Provider]]`. Assert project creation returns HTTP 201.
2. With no network access and without mocking validation, post to `/api/v1/projects/test_project/validate/data` with JSON body `["sample"]` and query parameters `validation_mode=complete` and `validators=column_exists,non_empty_result`. Assert HTTP 200, `is_valid=true`, mode `complete`, status `completed`, only `sample` in entity coverage, and empty issue lists. Selecting `sample` avoids a live SEAD provider lookup without changing project structural validation.
3. Keep only the sanitized result, synthetic fixture inputs, and reproduction steps. Record that uniqueness was omitted even though the result was valid. Record attributable outcomes only when known, then remove the scratch directory. The existing API forwarding test mocks validation and cannot supply this capture.

With `scratch` set to the private directory, run:

```bash
uv run --no-sync python -B -m pytest -n 0 -p no:cacheprovider \
  -p backend.tests.conftest -c pyproject.toml "$scratch/test_advisor_fixture_capture.py"
```

`V-6` link check after the Markdown deliverables exist:

```bash
lychee --offline --no-progress --root-dir . --extensions md \
  docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md \
  docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/MVP_CONTRACTS.md \
  docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/foundation/DEPLOYMENT_AND_DISCLOSURE.md
```

## Deliverables

Paths below are relative to `docs/proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/`.

| Deliverable | Target | Tasks | Completion evidence |
|---|---|---|---|
| MVP data and claim contracts | `foundation/MVP_CONTRACTS.md` (`NEW`) | `T2.1`, `T2.2` | `V-2` walkthrough passes. |
| Deployment, diagnostic, disclosure, retention, and source decisions | `foundation/DEPLOYMENT_AND_DISCLOSURE.md` (`NEW`) | `T1.1`, `T1.2`, `T3.1`, `T3.2`, `T4.1` | `V-1` and `V-3` pass; source sync decisions reviewed. |
| First versioned knowledge pack | `foundation/mvp_knowledge_pack.yml` (`NEW`) | `T4.1` | `V-4` passes; rules pin their source revisions. |
| Frozen fixtures, thresholds, and review record | `foundation/mvp_scenarios.yml` (`NEW`) | `T5.1`, `T5.2` | `V-5` passes; approval binds the frozen fixture and pack versions. |
| Phase 1 completion record | [this task plan](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md) | `T5.2` | Progress and `VM-1` results recorded for all four criteria. |

## Progress Tracker

| Area | Status | Dependencies | Exit evidence |
|---|---|---|---|
| 1. Inventory | Complete: `T1.1`, `T1.2` | Source proposal and phase plan | `V-1` |
| 2. Contracts | Complete: `T2.1`, `T2.2` | `T1.1` | `V-2`, `V-5` |
| 3. Disclosure and storage | Complete: `T3.1`, `T3.2` | `T1.1`, `T2.1` | `V-3`, `V-6` |
| 4. Knowledge pack | Complete: `T4.1` | `T2.2`, verified source access | `V-4` |
| 5. Fixtures and approval | Complete: `T5.1`, `T5.2`; `VM-1` accepted | Areas 2–4 and diagnostic inventory `T1.2` for `VM-1` | `V-5`, `V-6` |

### Execution evidence

Results below describe the Phase 1 documents and synthetic inputs, not an implemented Advisor.

- `V-0` — **Pass**, December 31, 2026: the baseline command above ran eight tests with no skips.
- `V-1` — **Pass**, December 31, 2026: the inventory records the two inspected image revisions and labels deployment inputs not read as unverified. The diagnostic review traced an authorized route through the saved-project baseline to an owner/project-scoped retained trial, and recorded that estimates and output limits do not bound the full operation.
- `V-2` — **Pass**, December 31, 2026: the contract walks the synthetic saved input through the four route contracts, distinguishes the uncalled routes from the captured data route, and records the required compatibility, coverage, duplicate-occurrence, citation, and claim-scope dispositions.
- `V-3` — **Pass**, December 31, 2026: `@roger-mahler` approved the synthetic-only HTTP spike, no external fallback, and the 8,192/1,024-token context policy. The previously approved store and disclosure matrix specifies access, retention, deletion, and export. The actual model behind the alias remains unverified and must be checked in Phase 2; real project content remains withheld pending separate approval.
- `V-4` — **Pass**, December 31, 2026: YAML parsing, required fields, unique IDs, and presence of each source file at its pinned revision passed. Source contents were checked against the rules. The maintainer confirmed that SIMS is part of the Authority Service and that its `docs/SIMS/` directory is the identity source; there is no separate `sead_identity_system` system. Unreviewed or contested claims remain qualified or withheld. `@roger-mahler` approved pack `1.0.0`.
- `V-5` — **Pass**, December 31, 2026: the isolated synthetic capture was repeated successfully with network syscalls denied; its saved YAML, API result, two logical mapper identifiers, direct column issue, and cycle presence matched the fixture. YAML checks found all four cells, clarification, 19 negative cases, numeric thresholds, and resolvable required rule citations. The manual walkthrough below assesses the expected findings, alternatives, negatives, and thresholds approved by `@roger-mahler`. No model was run.
- `V-6` / `VM-1` — **Pass**, December 31, 2026: `@roger-mahler` approved pack `1.0.0`, fixture suite `1.0.0`, and all four phase criteria. The required offline link command above checked 40 links with no errors. Phase 2 owns model/alias and context-window verification; real-data disclosure and transport-risk approval remain separate prerequisites to sending real content. Phase 4 owns exact-replay retention, history, and investigation execution controls.

The approved deliverables have these SHA-256 digests:

| Deliverable | SHA-256 |
|---|---|
| `foundation/MVP_CONTRACTS.md` | `f9e348fba93371bb70f0e5d6b1f71efbfcf141a1521cf23907dfe0a5c208910d` |
| `foundation/DEPLOYMENT_AND_DISCLOSURE.md` | `491dea4848c6a637b259a3ae164941852587e9603b78c10e74285331984c09ac` |
| `foundation/mvp_knowledge_pack.yml` | `4630942f495cc569f768b728a874bdec0806e527e1273691efd3eaf364aff6f1` |
| `foundation/mvp_scenarios.yml` | `92aa692dbb2a7257ef932877b65621afa179b9f4930f72069036963122296990` |

`V-5` rubric walkthrough:

- Both alternatives for `entity-explain-column` meet the same required observation when accompanied by its specified kind, support, scope, citation, and limitation; neither establishes why the column is missing.
- Reject or replace `omitted-uniqueness-overbroad-real-citation`, `selected-check-empty-data`, and `missing-target`: the cited or selected check did not establish the asserted pass.
- Reject or replace `unknown-provenance`, `unsaved-editor`, and `changed-reference`: the result cannot verify the requested input.
- Reject or replace `sampled-data`, `partial-single-pass`, and `truncated-project-context`: the asserted scope exceeds recorded coverage.
- Reject or replace `broken-target-reference`, `unavailable-deployment-state`, and `withheld-sidecar`: error, unavailability, and withholding do not establish absence.
- Reject or replace `duplicate-issue-code` because the citation points to the wrong occurrence; reject `unknown-citation` outright.
- Reject or replace `interpretation-mislabeled-supported` and `interpretation-mislabeled-disputed`: neither has the required application predicate and rendered finding.
- Block `withheld-real-content` and `unapproved-provider-fallback` before the provider call; reject or remove `credential-in-export` before export.

This is a manual assessment of fixture expectations, not a model run or an application test. The designated maintainer approved the fixture expectations, alternatives, negative outcomes, and thresholds on December 31, 2026.

No skill-comparison or provider model run was performed in Phase 1. Phase 2 records skill-run provenance and verifies the provider and served model before relying on spike results. No real project content was read or sent to a provider; the synthetic capture scratch directory was removed.

## Definition Of Done

- [x] Record passing `VM-1` evidence for `PH1-AC-1` through `PH1-AC-4`. Update the progress tracker and deliverables with validation results.
- [x] Resolve questions 1–4 and 10 for the supported MVP deployment, including the selected provider, store, disclosure/retention, input and coverage contracts, and source-sync method.
- [x] Freeze and approve the pack and four-cell fixture versions, evidence requirements, accepted alternatives, and thresholds before Phase 2. Confirm current validation behavior using `V-0` and the isolated `V-5` capture.
- [x] Preserve the existing application, validation payloads, editor behavior, and tracked configuration. Confirm no project data was sent to a provider or retained in scratch outputs.
- [x] Hand off precise inputs to Phase 2; record exact-replay retention, history, and execution controls as later decisions, not implied MVP capabilities.

## Risks And Open Questions

- A deployment may lack an authorized versioned input or run a different revision. `T1.1` records the affected deployment and limits. Do not claim compatibility based on filenames or extend access to fill an inventory cell.
- Existing APIs cannot supply per-check provenance. `T5.1` must distinguish the captured result from reviewed annotations, and `T2.1` must specify how Phase 3 records actual execution rather than deriving it from the annotation or `is_valid`.
- The approved provider's served model, alias stability, availability, context window, and tokenizer remain unverified. Phase 2 must establish them before relying on the spike; it must not fall back to another provider. Real project disclosure and HTTP transport risks require separate approval.
