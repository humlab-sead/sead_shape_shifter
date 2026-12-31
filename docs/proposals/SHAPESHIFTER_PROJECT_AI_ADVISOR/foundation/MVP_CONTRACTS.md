# Advisor MVP input and claim contracts

**Status:** Approved Phase 1 contract; existing APIs do not yet produce the proposed records.  
**Approved:** `@roger-mahler`, December 31, 2026, including the context budget and its fail-closed model-window and tokenizer checks.  
**Basis:** checkout `67caf22c7590089abf5bd55ec9f314744ac49a54`; [deployment and disclosure decisions](./DEPLOYMENT_AND_DISCLOSURE.md).

## Validation run record

Preserve the complete existing `ValidationResult`, including issue codes, counts, mode, run status, and entity statuses. Add a separate, application-managed record at execution time. A record is not a claim that the original inputs are retained for replay.

Each record contains `run_id`, timestamp, authorized project resource ID and saved/editor origin, application revision and check versions, original result, requested mode/checks/entities, actual mode and coverage, and an ordered list of input reads. Each read records its purpose, source, content or snapshot identifier, and `known`, `absent`, `unavailable`, `withheld`, or `unknown` state. Include saved YAML, resolved directives and their referenced files, target model, provider binding and registry, materialized state, mapping sidecar, source data, and cached normalization where relevant. A value is `absent` only after an authorized read established absence. Record distinct repeated loads separately, including failures; do not attach a digest computed after a run to inputs whose identity at execution was not established.

For each applicable entity and each check, record `completed`, `skipped`, `failed`, `not applicable`, or `unknown`, the reason where applicable, the actual input/read IDs, and attributable issue occurrence IDs or a recorded `no_issues` outcome. `completed` alone does not mean passed. Assign each validation issue a distinct occurrence ID within the run; retain its original stable issue code. A check may be reported as passed only when it completed and its recorded attributable outcome has no issues of the relevant kind. If attribution is unknown, the outcome is unknown, even when the overall result is valid.

| Saved route | Load and check points to instrument | Required limits |
|---|---|---|
| `POST /api/v1/projects/{name}/validate` | Authorized `ProjectService.load_project`; `ValidationService.validate_project` resolves directives, reads expectations sidecar, runs composite specifications and provider checks. | Capture the saved load, each referenced input and actual specification outcome. Provider registry and sidecar versions cannot be inferred from the result. |
| `POST /api/v1/projects/{name}/entities/{entity_name}/validate` | Authorized saved load; `ProjectMapper.to_core`; project validation then filters errors and warnings to the selected entity or global issues. | The returned result is entity-scoped; filtered-out findings are not passes for other entities. Record mapping and validation reads separately. |
| `POST /api/v1/projects/{name}/validate/data` | `ValidationService.validate_project_data` loads and structurally validates, maps to Core, then invokes the orchestrator and provider-row target check. `complete` reloads and maps through `FullDataFetchStrategy.prepare`; `sample` uses preview; `single_pass` uses shared normalization. | Capture both complete-mode project loads and their actual references. Record source and cached data identities at each fetch, not the current data state. The saved project may change between loads. |
| `POST /api/v1/projects/{name}/validate/target-model` | Service loads saved project; mapper resolves references; optional identity-override guard runs; `TargetModelValidator` runs only with a resolved model. | No configured target is a skipped conformance check even if the original result is valid. An invalid configured reference or a direct-FK requirement without a target is an error, not absence. |

Data validation treats an omitted `validators` parameter as all selectable checks, and an explicit empty string as no selectable checks. Checks outside that selection can still run. Record their actual outcome independently. A selected `non_empty_result` runs before the empty-frame return; on an empty frame, later checks such as `column_exists`, key, and FK checks do not run. An entity's completed status does not establish that they ran.

The current orchestrator treats an omitted **or empty** entity list as all entities, but the provider-row target lookup skips that lookup for an explicit empty list. Record the requested list and actual entities and checks separately; do not normalize the two selections into the same assertion. A `sample` result covers only its observed sample. A `single_pass` result can be partial, with failed entities and dependent entities skipped; neither those entities nor unproduced data passed. A `complete` request can still fail before checks or cover only selected entities.

## Manifest and compatibility

Each response manifest records the requested snapshot ID and origin, project resource ID, application/check versions, knowledge-pack ID and version, target-model identity, validation run IDs and compatibility decisions, authorized `E2` read IDs and availability, data/cached-input IDs, selection and truncation details, and timestamp. Never record secrets. A saved result is current only if its execution-time input identities and relevant coverage are known and match the requested saved snapshot and all relevant references, deployment inputs, and data. A changed `@include:`, `@load:`, target model, sidecar, provider registry, or data source invalidates that comparison even when raw YAML is unchanged.

| Situation | Classification and permitted use |
|---|---|
| All relevant execution-time identities match the requested saved snapshot; required check and scope are recorded | `current`: cite the result only within that check, entity, data, and mode coverage. |
| A relevant input differs, or the requested editor snapshot has unsaved changes | `historical` or `incompatible`: show the original saved report with its limits; it does not validate the current snapshot. |
| Run predates provenance, or a relevant input or check outcome is unknown | `unverified`: explain the original report, but do not claim current verification or a passed check. |
| Authorized read establishes an input is absent | `absent`: describe that specific absence; absence is not an empty successful result. |
| Read is denied, withheld, unavailable, or stale | Preserve the distinct state; do not infer absence, content, or current compatibility. |

The MVP does not run validation on editor YAML or start an investigation probe to refresh evidence. It may ask one focused clarification when missing input could resolve the question; otherwise it returns a limited answer or explicit inability to answer.

## Context selection and truncation

Use the requested entity and its direct relationships for `S1`; use project-level dependency and validation summaries for `S2`. Select the question, scope, applicable rules, directly relevant issue occurrences and their coverage first; include authorized provider/materialized/sidecar facts only when relevant. Exclude raw rows unless a separately approved policy and the question require a bounded summary.

For the first fixture version, cap input at 8,192 model tokens and reserve at least 1,024 tokens for output. Use the smaller of that input cap and the verified model window minus the output reserve. If the model window or tokenizer cannot be established, or mandatory question, scope, and coverage information cannot fit, do not call the model; report the limit. The actual provider window remains unverified. Record the tokenizer/version, budget, selection order, omitted categories and IDs, and whether text or results were truncated. Omitted or truncated context cannot support a complete-scope claim. A citation is allowed only if its actual source was included in the selected context or rendered directly by the application.

## Claim and citation acceptance

The application constructs the allowed citation set from selected, authorized inputs. Validation occurrence citations include the unchanged issue code, entity, run ID and distinct occurrence ID. An unknown citation rejects the response; a known citation is not by itself proof of support.

| Kind / status | Source and deterministic condition | Accepted scope |
|---|---|---|
| `observation` / `direct` | Application constructs or binds the exact recorded field and value. | No wider than the recorded field, run, input compatibility, and coverage. Historical observations remain historical. |
| `curated_rule` / `rule_supported` | Bind to an applicable versioned rule with its status and caveats; do not upgrade provisional or stale rules. | Only the rule's established applicability and cited input. |
| `hypothesis` / `unverified` | Model interpretation is tentative and cites relevant available material. | State the missing facts and covered scope; never render as a checked observation. |
| `conclusion` / `supported` or `disputed` | An application-defined deterministic predicate examines compatible evidence for this exact claim and scope; application code assigns the status and renders the result from structured output or a fixed template. | Only the predicate's actual inputs and coverage. Preserve any original report separately. |
| `conclusion` / `unverified` or `inconclusive` | Model-written interpretation is advisory and cites relevant supplied material. | State the actual scope and limitations; do not imply the model performed a check. |

Reject invalid kind/status/source combinations and claims whose structured scope exceeds recorded coverage. Reject or replace an assertion that an omitted, skipped, unknown, or unexecuted check passed; relabeling the same assertion is insufficient. Similarly reject or replace a whole-project claim based on one entity or a full-data claim based on a sample. The application renders check outcomes from recorded coverage, not model text. Reviewed scenarios assess whether advisory free text overstates even valid citations.

## Walkthrough cases

Using the synthetic saved input in `mvp_scenarios.yml`, the route walkthrough is:

| Route | Recorded or constructed input | Contract outcome |
|---|---|---|
| Project structural | Construct a request for the captured saved YAML; this route was not called in the capture. | Record the actual saved load, directive/sidecar reads, and specification outcomes. Do not invent a result for the unrun route. |
| Entity structural | Construct a request for `sample` from that saved YAML; this route was not called in the capture. | Record the mapper and structural validation reads, and limit returned findings to `sample` and global issues. Other entities have no inferred outcome. |
| Data | The captured `complete` request selected `sample`, `column_exists`, and `non_empty_result`. Two mapper returns had matching logical synthetic input identifiers. | Preserve the captured result and separate traced annotations. Uniqueness and the provider target lookup were skipped; no other entity passed by implication. |
| Target model | Construct a request for that saved YAML, which declares no target model; this route was not called in the capture. | If the authorized load confirms no target model and no direct-FK requirement, record conformance as skipped. Do not invent a route result. |

| Input | Required disposition |
|---|---|
| Changed reference, unchanged YAML; unsaved editor edit; unknown old provenance | No current verification from the saved report. Show it as historical/incompatible or unverified. |
| Omitted uniqueness; selected column check with an empty frame | `skipped`/unknown respectively; never say either passed. |
| No configured target model; configured missing file | Conformance skipped for the first; retain the load error for the second. |
| Sample; partial single-pass | Limit claims to the observed sample or completed entity/check coverage; show failures and skips. |
| Duplicate issue codes | Preserve both original codes and issue distinct occurrence citations; a finding cites the occurrence it actually describes. |
| Real citation attached to an overbroad claim | Citation existence passes, but the assertion is rejected or replaced with the recorded limit. |
| Unknown citation; model-written interpretation labeled `supported` | Reject the unknown citation; reject or replace the unearned label and assertion unless an application predicate independently establishes and renders it. |
