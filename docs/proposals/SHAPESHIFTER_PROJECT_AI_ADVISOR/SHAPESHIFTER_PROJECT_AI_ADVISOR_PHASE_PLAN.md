# AI Project Advisor — Phase Plan

**Date:** November 8, 2026\
**Revised:** December 31, 2026\
**Status:** Delivery plan; Phase 2 is in progress, and the Advisor backend has not started\
**Source:** [AI Project Advisor proposal](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md), revised December 31, 2026\
**Repository baseline:** `staging` commit `6be3d1090f0fbf2ed972dcd20fa05a6b88b971e1`

## Summary

Phases 1–3 deliver a deployable MVP for explaining and recommending changes. Establish input provenance, claim-support rules, provider disclosure, and reviewed evaluation scenarios; use Pydantic AI for the pilot and build the MVP. It can ship once the Phase 3 backend and user-evaluation gates pass for the supported deployment. Phases 4–7 are post-MVP: investigation, the generated-experiment decision, proposal generation, and approved apply do not block MVP release.

This plan groups the proposal's nine delivery steps into seven phases. The evaluation runner and pilot harness verification share Phase 2. The MVP backend and frontend share Phase 3, with backend acceptance required before user evaluation.

## Problem

Project authors need explanations grounded in the configuration and data actually checked. Existing validation and foreign-key diagnostics provide useful inputs, but lack the unified provenance, claim controls, provider policies, and enforceable execution budgets required for the Advisor.

## Scope

Cover the proposal's full delivery sequence, starting with `S1`/`S2` × `G1`/`G4` using `E1` and authorized `E2`. Extend to evidence-backed verify/review, development-environment handoff through MCP, controlled experiments where justified, validated proposals, and approved apply.

Exclude general shell or IDE-agent access, silent project changes, identity allocation, undocumented SEAD policy, staffing, and release dates. Exact commands, implementation files, test cases, and task tracking belong in phase task plans.

## Current Position

- The revised proposal records the staging review and defines `P-AC-1` through `P-AC-16`. The Phase 2 evaluation runner and spike exist; no production Advisor backend is claimed by this plan.
- Preview and data validation already execute the pipeline. Data-validation results expose mode and per-entity status, but not input provenance or individual check outcomes. On `dev`, the four MVP validation paths read the saved project. A target-model request can return a valid result even when conformance was skipped because no model was configured.
- Integrity inspection, link baseline reproduction, retained link snapshots, and alternative-key trials are reuse candidates. Their existing output caps and projected merge budgets do not establish full-operation time, memory, or concurrency guarantees.
- General project normalization writes shared caches. Investigation must use an isolated path or disable those writes.
- Pydantic AI is selected for the pilot. Its synthetic provider runs produced typed responses, but the reviewed output did not pass the frozen quality rubric; see the [decision record](./foundation/PHASE_2_HARNESS_DECISION.md). Generated-code compatibility and isolation are a separate later decision.

## Phase Plan

### Phase 1: Grounding contracts and reviewed scenarios

**Goal**

Define the contracts and evaluation standard needed to implement the MVP without inventing project facts or overstating results.

**Focus**

- Confirm deployment inputs and reusable diagnostics against the recorded baseline.
- Define execution-time provenance for the four saved-project validation paths, including inputs actually loaded and requested checks, outcomes, and findings per check and entity. Define saved/editor input compatibility, citation identity, claim-support rules, and context-size behavior.
- Curate the initial versioned knowledge pack and define external-source provenance and refresh handling.
- Define provider-specific disclosure and record retention; select the approved university-network provider to test and the governed Advisor store.
- Freeze maintainer-reviewed MVP scenarios, accepted alternatives, evidence requirements, repeated-run counts, and pass thresholds before implementation.

**Depends On**

- The revised source proposal and access to its relevant configuration, target-model, and SEAD/SIMS sources.
- `@roger-mahler` will approve fixture expectations and evaluation thresholds as the designated maintainer, acting on behalf of Phil Buckland.

**Outputs**

Reviewed contracts, initial knowledge-pack content, frozen MVP fixtures, evaluation policy, provider/store decisions, and a deployment-specific reuse inventory. No production Advisor behavior is delivered.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-2`, `P-AC-5`, `P-AC-6`, `P-AC-14`) Contracts distinguish saved/editor inputs, changed references, unknown provenance, and partial/sample coverage. They define how to record check outcomes and attributable findings, when deterministic checks can assign stronger support labels, and how truncation limits claims.
- `PH1-AC-2` (from `P-AC-4`, `P-AC-12`, `P-AC-13`) Disclosure, governed storage, retention, and export handling are defined for the selected provider; unresolved categories are withheld.
- `PH1-AC-3` (from `P-AC-1`, `P-AC-2`, `P-AC-3`, `P-AC-6`, `P-AC-11`) Reviewed fixtures cover the four MVP scope/goal cells, clarification, omitted checks, partial runs, incompatible inputs, and overbroad claims citing real results. Fixtures define acceptable alternatives, claim-level evidence, repeat-run counts, and pass thresholds. Skill runs provide comparison data; maintainer-reviewed findings determine correctness.
- `PH1-AC-4` (from `P-AC-9`, `P-AC-16`) The inventory identifies compatible existing diagnostics, missing controls, the selected spike provider, and assumptions needing deployment verification.

**Validation Milestones**

- `VM-1` Contract and fixture review accepts all four phase criteria (`PH1-AC-1`, `PH1-AC-2`, `PH1-AC-3`, `PH1-AC-4`) and records unresolved decisions with their required resolution points.

**Task-Plan Handoff**

Use the proposal's Planning Handoff as fixed input. Scope the task plan to contracts, curation, and fixtures; do not implement the Advisor or its tool loop. Source questions 1–4 and 10 must be resolved here for the MVP; exact-replay retention can be completed before Phase 4.

**Readiness**

Ready for a task plan. Provider, provenance, and storage choices will be made during this phase.

### Phase 2: Minimal evaluation runner and framework spike

**Goal**

Establish reproducible evaluation and record Pydantic AI provider verification for the pilot.

**Focus**

- Build and exercise the minimal runner against the frozen scenarios.
- Use preassembled synthetic context to verify Pydantic AI with the approved university-network provider, including typed answers and clarifications, application rejection of unknown citations, failure handling, and provider limits.
- Retain the completed direct SDK comparison as supporting evidence, not a harness-selection gate. Record model-quality failures and review limits for Phase 3.
- Defer production tool integration, MCP compatibility, LangGraph evaluation, and generated-code isolation until after the MVP.

**Depends On**

- Phase 1 contracts, fixtures, thresholds, provider policy, and selected provider configurations.

**Outputs**

A versioned evaluation runner, recorded synthetic runs, and a documented provisional Pydantic AI decision.

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-11`) The runner uses pinned fixture versions, scores accepted alternatives consistently, records repeated results and skill-run provenance, and detects deliberate contract violations.
- `PH2-AC-2` (from `P-AC-16`) Pydantic AI synthetic runs record typed answers and clarifications and application-layer rejection of out-of-allow-list citations with the selected university-network provider. The report records provider support, failure handling, known limits, and the provisional Pydantic AI decision.
- `PH2-AC-3` (from `P-AC-4`, `P-AC-12`) Spike runs use approved synthetic input, obey disclosure policy, make provider calls only to the approved university-network endpoint without external fallback, and do not mutate project state.

**Validation Milestones**

- `VM-2` Runner verification and the pilot harness report cover `PH2-AC-1`, `PH2-AC-2`, and `PH2-AC-3`. The recorded synthetic response-quality failures do not block backend implementation; they remain open for `VM-3`. Complete the remaining Phase 2 disclosure and mutation review before frontend user evaluation.

**Task-Plan Handoff**

Use reviewed fixtures, the selected Pydantic AI harness, and the recorded synthetic results. Retain framework and provider versions and observed limitations. MCP and a direct SDK comparison are not harness-selection gates for the MVP.

**Readiness**

Ready for a task plan. Phase 1's `VM-1` accepted the provider selection and evaluation and disclosure policies; see the [Phase 1 task plan](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md). Pydantic AI is selected for the pilot. Verify the served model, context window, and tokenizer before each applicable model call; retain the attestation and same-ID replacement limits in the decision record.

### Phase 3: Explanation MVP and user evaluation

**Goal**

Deliver usable, grounded explain/recommend chat without investigation tools or project changes.

**Focus**

- Record provenance and check outcomes as the four saved-project validation paths run, without changing their original results. Assemble `E1` and authorized `E2` and use the recorded inputs and coverage to limit claims.
- Implement deterministic claim-support checks, citations, redaction, and bounded clarification. Show free-text interpretations separately as advisory.
- Integrate Pydantic AI and governed conversation/audit records. Review the Phase 2 scope-check and clarification judgments and resolve the missing limitation before backend acceptance.
- Pass backend scenarios before frontend user evaluation. Then provide navigation to cited inputs, original validation results, historical/stale labels, and context completeness.
- Record user-evaluation findings and the MVP release decision. Keep investigation tools and configuration changes unavailable.

**Depends On**

- Phase 1 contracts, knowledge pack and policies, the Phase 2 runner and Pydantic AI decision, and the governed-store decision. Backend development may begin while the remaining `VM-2` disclosure and mutation review is completed.
- Before implementing provenance, resolve how the four validation paths capture actual inputs and check outcomes, as required by source question 3.
- Before frontend implementation: decide the MVP UI placement, response/streaming behavior, citation navigation, and stale-context presentation.

**Outputs**

The explanation MVP, passing backend evaluation, and recorded user-evaluation results with a release decision. No post-MVP capability is required.

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-1`, `P-AC-3`, `P-AC-11`) All four MVP scope/goal cells and bounded clarification satisfy the predeclared quality thresholds without project configuration changes.
- `PH3-AC-2` (from `P-AC-5`, `P-AC-6`, `P-AC-14`) The four saved-project validation paths record actual inputs, including repeated loads and cached inputs, and requested checks, actual outcomes, and attributable findings per entity and check. Only a completed check with a recorded passing outcome counts as passed; conformance without a configured model is skipped. Unknown or mismatched inputs and unsaved editor changes cannot be verified from saved results. Context records authorized deployment snapshots when present and reports validation coverage, truncation, and other limits.
- `PH3-AC-3` (from `P-AC-2`, `P-AC-6`) Direct observations bind to recorded fields and rule-supported claims bind to applicable versioned rules. Only application-checked and rendered findings can be `supported` or `disputed`; model-written interpretations remain advisory. Unknown citations are rejected. Invalid claim combinations and assertions beyond recorded coverage are rejected or replaced with what is known, not merely relabeled. Preserve original validation results, stable issue codes, and distinct citations for duplicate occurrences.
- `PH3-AC-4` (from `P-AC-4`, `P-AC-12`) Questions, history, records, and logs obey disclosure/retention rules and project access controls. University-only mode calls only the approved university-network provider, with no external fallback; project state remains unchanged.
- `PH3-AC-5` (from `P-AC-1`, `P-AC-2`, `P-AC-3`, `P-AC-6`, `P-AC-14`) The UI exposes clarification, citations, support and scope, original reports, and historical or incomplete context. Explain and recommend work end to end using the supported deployment's provider, disclosure policy, and governed store, with investigation and project changes unavailable.

**Validation Milestones**

- `VM-3` Backend contract and model evaluations pass `PH3-AC-1`, `PH3-AC-2`, `PH3-AC-3`, and `PH3-AC-4` before frontend user evaluation. The remaining `VM-2` review must also be complete.
- `VM-4` End-to-end user evaluation passes `PH3-AC-5` and confirms the backend guarantees remain visible. Record the disposition of user findings; unresolved findings that prevent safe or useful advice block MVP release and Phase 4.

**Task-Plan Handoff**

Use Phase 1's provenance decisions for the project structural, entity structural, data, and target-model conformance paths. Preserve mapper/directive rules and existing validator payloads. Review the Phase 2 exact-string scope check and AI-only clarification judgments against the frozen requirements; resolve the missing limitation without weakening the approved quality or safety criteria. Do not send real project content until the separate disclosure and transport-risk decisions are approved. The MVP does not validate unsaved YAML or silently rerun stale checks. Resolve the MVP portion of source question 11 before frontend work; investigation artifact display belongs in Phase 4.

**Readiness**

Backend planning and implementation may proceed with the Phase 1 inputs, the runner, and the Pydantic AI decision; they do not depend on passing model-quality scores. A repository-verified Phase 3 task plan must establish the implementation details. The frontend decision blocks frontend implementation, not backend work; `VM-2` and `VM-3` must pass before frontend user evaluation.

### Phase 4: Bounded investigations, MCP, and handoff

**Goal**

Enable evidence-backed verify/review through authorized source reads and approved host probes.

**Focus**

- Reuse compatible integrity/link diagnostics, retained snapshots, and key trials; add source retrieval, bounded differential operations, and cross-entity scans as supported operations.
- Select and prove enforceable limits across loading, upstream normalization, trials, serialization, and simultaneous requests before enabling each Tier 2 probe.
- Expose the same authoritative services through in-process functions and an authenticated external MCP adapter.
- Verify that the Pydantic AI integration supports the investigation calls without duplicating an agent loop. Reconsider the harness if a concrete problem warrants it; consider LangGraph only if investigations need graph orchestration or durable workflow state.
- Persist artifacts and export investigation packets. Enable history comparisons only when authorized snapshots have sufficient provenance; otherwise state the limitation.

**Depends On**

- Phase 3 user-evaluation gate and passing regression suite.
- Before exposing the affected tools: decide the execution mechanism and numerical budgets, input retention and exact-replay policy, and supported MCP deployments, clients, and authentication.

**Outputs**

Individually gated Tier 1/2 tools, external MCP access for supported deployments, provenance-bound artifacts, and governed session export. Unsupported probes and history comparisons remain disabled.

**Acceptance Criteria**

- `PH4-AC-1` (from `P-AC-7`, `P-AC-8`, `P-AC-11`) Supported source reads, probes, differential runs, and scans return scoped artifacts with actual inputs, limitations, and replay status. Evaluations cover false positives, wider defects, and causes ruled out; entity-only results never become unscanned project-wide conclusions.
- `PH4-AC-2` (from `P-AC-4`, `P-AC-9`, `P-AC-12`) Both adapters use the same services with per-call caller/project checks, disclosure filtering, artifacts, and mutation protection. Reused diagnostics pass these controls; replacements have a recorded rationale. Shared pipeline caches are disabled or isolated.
- `PH4-AC-3` (from `P-AC-10`, `P-AC-12`) Each enabled Tier 2 probe demonstrates full-operation time, memory, query, row, output, concurrency, and per-question limits, including termination, applicable query cancellation, and cleanup. Exhaustion reports remaining questions and offers explicit continuation.
- `PH4-AC-4` (from `P-AC-6`, `P-AC-7`, `P-AC-13`) Export contains the question, manifest, claims, citations, artifacts, conclusions, disclosure and retention handling, and reproduction limits. Expired or unretained snapshots and unavailable history are explicit and cannot support claims of exact replay or pre-existing failure.

**Validation Milestones**

- `VM-5` Fixture-based investigations and adapter comparisons pass `PH4-AC-1`, `PH4-AC-2`, and `PH4-AC-4`, including cross-project and prompt-injection cases and retained-input trial consistency.
- `VM-6` Execution-limit, cancellation, cleanup, and concurrency checks pass `PH4-AC-3` and mutation/cache checks in `PH4-AC-2` before each probe is enabled.

**Task-Plan Handoff**

Keep MCP transport separate from tool ownership; the embedded Advisor calls services in-process. Existing merge estimates are admission checks, not proof of hard limits. Resolve the applicable parts of source questions 3, 7, 8, and 11 before exposing the affected capabilities. Resolve question 9 before history comparisons; its absence must not block unrelated tools.

**Readiness**

Requires Phase 3 outputs. Tool-specific implementation plans require the decisions that affect their implementation or validation. Existing troubleshooters do not establish that the Advisor's limits and controls pass.

### Phase 5: Controlled-experiment decision and validation

**Goal**

Establish whether approved host tools suffice or isolated generated experiments are justified and compatible.

**Focus**

- Run the separate compatibility/isolation spike against a representative validator and its actual dependencies.
- Prefer approved-host-tool orchestration where it answers the required question. Record that outcome without introducing a generated-code runtime.
- If generated execution is selected, prove its restrictions, explicit input delivery, resource enforcement, and artifact behavior before enabling Tier 3.

**Depends On**

- Phase 4 approved operations, evaluation scenarios, artifacts, and execution controls.
- An experiment question that demonstrates the need to compare the two execution approaches.

**Outputs**

A documented host-tool-versus-isolated-runtime decision and compatibility results. Tier 3 is enabled only if selected and proven; a host-tool outcome completes this phase without generated execution.

**Acceptance Criteria**

- `PH5-AC-1` (from `P-AC-7`, `P-AC-9`, `P-AC-11`) The chosen approach reproduces a representative validator result with the required dependencies and records actual inputs, outputs, scope, and limitations. An unsupported interpreter subset is not accepted as application compatibility.
- `PH5-AC-2` (from `P-AC-4`, `P-AC-10`, `P-AC-12`) If generated execution is selected, checks demonstrate no direct filesystem, environment, database, or network access, bounded execution, approved explicit input delivery, and no prohibited mutations. If it is not selected, Tier 3 remains disabled.

**Validation Milestones**

- `VM-7` Compatibility comparison and, where selected, isolation/resource checks cover `PH5-AC-1` and `PH5-AC-2`. The recorded decision determines which capability is eligible for release.

**Task-Plan Handoff**

Resolve source question 6. This spike does not reopen the harness choice. Do not equate a host-tool decision with authorization for arbitrary generated code, or make Tier 3 mandatory for subsequent proposals.

**Readiness**

Requires Phase 4 outputs and selection of the representative experiment. The isolation mechanism is a spike output; production Tier 3 work requires the recorded decision and passing checks.

### Phase 6: Validated proposal generation

**Goal**

Produce reviewable, validator-checked configuration changes without applying them.

**Focus**

- Add `G5` using current compatible inputs and the application-managed proposal lifecycle.
- Store the exact diff and its digest, base/candidate digests, candidate validation version/results, provenance, and approval state.
- Show the stored diff and validation limits. Separate proposal drafting, review, and approval from the later apply operation.

**Depends On**

- Phases 4–5 investigation/evaluation gates and the recorded experiment decision; generated execution itself is not required when host tools were selected.
- A fixed proposal-state and approval-binding contract from the source proposal.

**Outputs**

Stored, inspectable proposals with validated candidates and approval records. Applying changes remains unavailable.

**Acceptance Criteria**

- `PH6-AC-1` (from `P-AC-11`, `P-AC-15`) Proposed candidates are checked before display, with the exact diff and its digest, base/candidate digests, validation results/version, and state recorded. Invalid candidates are not presented as validated proposals.
- `PH6-AC-2` (from `P-AC-2`, `P-AC-6`, `P-AC-12`, `P-AC-15`) The displayed proposal binds to its recorded inputs and candidate. Changed proposals or validation cannot retain approval for the old change; generating, inspecting, or approving a proposal does not apply it.

**Validation Milestones**

- `VM-8` Proposal and lifecycle evaluations cover `PH6-AC-1` and `PH6-AC-2`, including invalid candidates, changed digests/results, and preservation of original project state.

**Task-Plan Handoff**

Use application records for approval, independently of framework pause/deferred-tool signals. Preserve normal project validation and mapper rules. Do not introduce the apply endpoint in this phase.

**Readiness**

Requires Phases 4–5 outputs and a finalized proposal lifecycle contract; no automatic approval or application is assumed.

### Phase 7: Approved apply and recovery

**Goal**

Apply only the exact current, authorized, approved proposal and provide the agreed recovery path.

**Focus**

- Add `G6` as a deterministic application operation through the normal project update path.
- Recheck caller/project access, approval binding, stored diff, base and candidate digests, and validation freshness.
- Compare the expected base and commit the exact approved candidate in one conditional write, using concurrency control shared with ordinary project writers across deployed workers.
- Record the apply outcome and recovery details; block stale or changed proposals and require renewed review.

**Depends On**

- Phase 6 passing proposal/lifecycle evaluation.
- Decisions on shared write coordination, handling out-of-process writers, recovery, and approval validity, resolved before apply implementation.

**Outputs**

Explicitly approved apply with recorded results, stale-state rejection, and demonstrated recovery.

**Acceptance Criteria**

- `PH7-AC-1` (from `P-AC-12`, `P-AC-15`) Apply rechecks authorization, approved state, exact-change binding, and validation freshness. It commits only the stored candidate and only if the expected base still matches at commit, under shared concurrency control used by all supported project writers. Investigation permission or a framework signal cannot authorize apply.
- `PH7-AC-2` (from `P-AC-11`, `P-AC-15`) An editor save that commits after approval and before apply survives and makes the proposal stale, including when it races apply across workers. Changed, unauthorized, or approval-expired requests cannot apply. Failure and recovery cases preserve or restore the expected project state, with recorded outcomes.

**Validation Milestones**

- `VM-9` End-to-end approved-apply, stale rejection, concurrent ordinary writes, failure, and recovery evaluations cover `PH7-AC-1` and `PH7-AC-2`; earlier explanation/investigation guarantees pass regression checks.

**Task-Plan Handoff**

Resolve source question 12 before implementing apply. Cover ordinary editor and raw-YAML writes across workers; a process-local lock alone is insufficient. Keep recovery and approval records in application control.

**Readiness**

Requires Phase 6 outputs and the shared-write, out-of-process writer, recovery, and approval-validity decisions.

## Cross-Phase Rules

1. Preserve the proposal's scope/evidence separation and mapper/directive, validation-code, identity-authority, and provider-binding contracts. Unavailable evidence narrows claims.
2. Input provenance records what was actually checked. Later assembly never assigns current identifiers to unknown historical inputs; exact replay requires retained originals.
3. Application services own caller/project access, disclosure, resource limits, and records. In-process adapters and MCP share those guarantees; generated text cannot expand permissions.
4. Keep the validator's original report and execution coverage separate from Advisor interpretation. Citation existence does not prove semantic support.
5. Retain the existing editor and troubleshooters while adding the Advisor. Reused behavior needs parity checks and the additional controls before exposure; unsupported capabilities remain unavailable.
6. Promote each capability only after its relevant milestones pass. New phases add regression fixtures for delivered capabilities; they do not relax earlier thresholds.
7. Store Advisor records only under the agreed access/retention rules. Investigation never mutates project, source, provider, materialized, or shared runtime state. G6 is the sole later approved-change path in this plan.

## Validation Strategy

Use deterministic contract checks for provenance, coverage, support labels, citations, disclosure, and mutation protection. Freeze maintainer-reviewed scenarios and define repeat-run counts and pass thresholds before implementing each capability. Use repeated model runs to check explanation quality and claim support. Record skill comparison inputs and versions as supporting data. Require backend acceptance before user evaluation and full-operation control checks before probe exposure.

The source-criterion coverage below identifies the delivery gates; Phase 1 and Phase 2 define and verify supporting contracts and evaluation machinery, rather than claiming product completion.

| Source criteria | Delivery coverage |
|-----------------|-------------------|
| `P-AC-1`, `P-AC-3` | `PH3-AC-1`, `PH3-AC-5`; `VM-3`, `VM-4` |
| `P-AC-2` | `PH3-AC-3`, `PH3-AC-5`; `VM-3`, `VM-4`; maintained by `PH6-AC-2` |
| `P-AC-4`, `P-AC-5`, `P-AC-6`, `P-AC-14` | `PH3-AC-2`, `PH3-AC-3`, `PH3-AC-4`, `PH3-AC-5`; `VM-3`, `VM-4`; extended by `PH4-AC-2`, `PH4-AC-4` |
| `P-AC-7`, `P-AC-8`, `P-AC-9`, `P-AC-10` | `PH4-AC-1`, `PH4-AC-2`, `PH4-AC-3`, `PH4-AC-4`; `VM-5`, `VM-6`; `PH5-AC-1`, `PH5-AC-2`; `VM-7` records the experiment decision and any required isolation checks |
| `P-AC-11` | `PH1-AC-3`, `PH2-AC-1`, and phase-specific evaluations throughout `VM-1`–`VM-9` |
| `P-AC-12` | `PH3-AC-4`, `PH4-AC-2`, `PH4-AC-3`, `PH5-AC-2`, `PH6-AC-2`, `PH7-AC-1` |
| `P-AC-13` | `PH4-AC-4`; `VM-5` |
| `P-AC-15` | `PH6-AC-1`, `PH6-AC-2`, `PH7-AC-1`, `PH7-AC-2`; `VM-8`, `VM-9` |
| `P-AC-16` | `PH2-AC-2`, `PH2-AC-3`; `VM-2` |

At each exit, retain the phase-criterion-to-milestone results and update readiness before creating the next implementation task plan. If an integration, disclosure, or safety check fails, keep the affected capability disabled and record the required decision. Model-quality failures remain acceptance blockers, not a reason to stop backend development. Do not treat phase ordering as evidence that a gate has passed.
