# Advisor deployment, disclosure, and records

**Status:** Provider and record policies approved; `VM-1` accepted by `@roger-mahler` on December 31, 2026.  
**Reviewed:** December 31, 2026. Runtime Advisor behavior is not implemented.

## Deployment inventory

The operator supplied the environment labels and image details. Read-only inspection of each running container confirmed its image name, image ID, state, and revision label. The checkout contains both commits. The five validation and provider-binding source files compared for this inventory are identical between each commit and checkout `67caf22c7590089abf5bd55ec9f314744ac49a54`. This does not establish that a particular project, input, or endpoint was exercised.

| Environment | Running image; image ID | Revision label | Verification and limit |
|---|---|---|---|
| Staging | `localhost/shape-shifter:dev`; `3ab8c370e80f5f05fc569effaaf957830768cb1e0107b8202aa781bfa95ce12c` | `807257318f7d69f4eb718a9bf55c210d287104f7` | Container inspection: running. Operator reports healthy and ref `v2.19.0`; tags alone are not a revision. |
| Production | `localhost/shape-shifter:staging`; `3c4bb621ac9a4f4dd16544cb0b8284294e86062b075e2c2a7dcb254fe0e58bc0` | `584111f61bf1aa641f1071e24ed24bcb4605b828` | Container inspection: running. Operator reports healthy and ref `v2.20.0`; tags alone are not a revision. |

| Input or operation | Supported read path and access | Identifier and status in both deployments |
|---|---|---|
| Project, entity, data, and target-model validation | The four saved-project routes use `require_project(Action.READ)`. All four route definitions exist in both labeled revisions. | **Source verified**, not exercised against either deployment. Existing results have no run/input identifiers or check outcomes. No route validates unsaved editor YAML. |
| Saved project and editor snapshot | Authorized saved-project load; the editor has its own unsaved state. | **Unverified per project**. A locator is not a content version. The proposed recorder must identify each actual load and distinguish the editor snapshot. |
| Target model and referenced files | Mapper resolves authorized project/shared references; conformance loads the resolved model. | **Unverified per project**. Record the content/version actually read or `unknown`; missing configuration is not a successful conformance check. |
| Provider registry and project binding | Registry read and project binding validation are separate. A project grant does not itself grant access to every shared source. | **Unverified per deployment and project**. Record registry snapshot and bound pair only after an authorized read; registry membership alone is not authorization. |
| Materialized `source_state` | Read from an authorized saved project when present. | **Unverified per project**. Record the source-state identity actually read; do not infer availability from a configured entity. |
| Mapping sidecar | Mapper and mapping manager read the sidecar where applicable. | **Unverified per project**. Record availability and the sidecar's content version when available; an empty parsed catalog does not prove a sidecar was present. |
| Source data and cached normalization | Data-validation fetch strategy or shared preview/normalization service. | **Unverified per run**. A current filename, timestamp, or project digest alone does not identify data or a cached result. |

No deployed project or data was read for this inventory. Neither deployment can rely on any particular `E2` input until an authorized read establishes it and its identity; otherwise the MVP must mark it unknown, unavailable, or withheld as appropriate.

## Diagnostic reuse for Phase 4

The existing routes require project-read authorization; the underlying services do not independently establish a caller's permission. Their outputs are not Advisor artifacts and do not establish complete-operation execution limits.

| Operation | Input and output | Scope, cache, and current controls | Reuse decision |
|---|---|---|---|
| [Integrity inspection](../../../../backend/app/services/integrity_troubleshooter_service.py) | Saved project, issue type, local entity, warning metadata, optional selected value; returns reproduction status, unmatched values, and selected rows. | Resolves one saved FK, normalizes a clone into a fresh table store rather than shared caches. Its owner/project-scoped context has a default 15-minute lifetime. The output can include all unmatched values and all rows for one value. | Candidate for one integrity warning. Add service-level authorization, provenance, disclosure, bounded output and full-operation time/memory/query/cancellation/concurrency controls before Advisor use. |
| [Link baseline](../../../../backend/app/services/link_baseline_service.py) | Saved project, warning type, entity, and recorded link metadata; returns reproduction status, counts, and retained full link inputs when reproduced. | Replays one link pass using a cloned project and private table store. Upstream normalization occurs before retained-input and projected-merge budget checks. | Candidate for reproducing an eligible warning, not a general pipeline probe. Add input identity, artifacts and full-operation controls; estimates are admission checks, not guarantees. |
| [Key trial](../../../../backend/app/services/link_trial_service.py) | A reproduced baseline and alternative key pairs, join and null settings; returns counts, diagnostics or an explicit incomplete/failed result. | Operates on retained inputs, with projected memory and estimated output-row checks. It does not normalize or replace the saved project. | Candidate for comparing one retained link. Add caller/project checks in the authoritative Advisor service, disclosure and artifacts, cancellation, and limits across concurrent work. Do not treat the estimates as hard limits. |
| [Link context store](../../../../backend/app/services/link_experiment_context_store.py) | Retains a baseline snapshot under an opaque context ID. | Process-local, fixed 15-minute default TTL; lookup and close compare owner and project locator. Expiry or restart removes retained inputs. The route first checks project access. | Reuse only as temporary trial input. It is not a governed Advisor store or durable replay. Reauthorize the project at each Advisor operation and report expired/unavailable inputs. |

A retained trial is reached through the [link troubleshooter service](../../../../backend/app/services/link_troubleshooter_service.py): an authorized route opens a context, the baseline loads and resolves the saved project, and the trial reads that owner's retained baseline before applying alternative keys. Closing or expiry cannot guarantee termination of a computation that already holds the snapshot.

## Provider and disclosure

The operator approved an OpenAI-compatible university-network endpoint using plain HTTP and the `default` model alias. The operator identifies the model as `Mistral-5-Nano-Preview`; the alias selects the first model returned by the service. Phase 1 made no provider call, so the actual model, version, endpoint availability, and alias stability remain **unverified**. Phase 2 must verify and record the served model/version before relying on the spike result. No credential or endpoint address is recorded here.

On December 31, 2026, `@roger-mahler` approved sending synthetic fixture content over this HTTP connection for the spike. University-only mode sends provider requests only to the approved university endpoint; it has no external-provider fallback. An unavailable or unapproved endpoint causes an explicit failure. This mode is not offline. Plain HTTP leaves request and response content visible to network observers. Approval to use the endpoint for synthetic input is not approval to send real project content; real-data disclosure and transport risks require separate approval.

| Category | Synthetic spike to approved endpoint | Real project content | Routine logs and export |
|---|---|---|---|
| Question and prior turns | Allow explicitly synthetic text. | Withhold until approved. | Logs: metadata only. Export: session owner must explicitly select permitted content. |
| Project, entity, column names and metadata | Allow synthetic names and metadata. | Withhold until approved. | No content in routine logs; export is filtered and previewed. |
| Raw directives | Allow synthetic directives after secret screening. | Withhold until approved. | Never log raw directives; export only approved, screened content. |
| Resolved values | Allow only synthetic, non-secret values needed for a scenario. | Withhold unless explicitly approved. | Never log resolved values; export only approved, screened content. |
| Validation results and row summaries | Allow synthetic results and necessary synthetic summaries. | Withhold until approved; raw rows are not needed by default. | Logs contain no messages or values; export only approved, screened content. |
| Artifacts and later tool output | No investigation artifacts in this spike. Allow only synthetic fixture material needed for evaluation. | Withhold until separately approved. | Do not put artifact contents in routine logs; export only under its reviewed disclosure policy. |
| Credentials, tokens, passwords, connection strings | Withhold from prompts and fixture content. | Withhold. | Never include in logs, exports, or stored content. Provider authentication is configured separately. |

Unknown categories are withheld. The user must be able to inspect what was sent or exported; filtering applies again before export. A project authorization check is required independently of this matrix.

## Governed records and export

The maintainer approved the following MVP policy on December 31, 2026. It is a design decision, not a deployed store.

- Use a separate SQLite database at `<DATA_DIR>/advisor/records.sqlite3` on each deployment's private persistent data volume, outside project directories and separate from the authorization database. Verify the actual mount and permissions before deployment; this path does not exist by implication. Restrict operating-system access to the application service account and authorized backup operators. Do not use editing sessions, link contexts, routine logs, or project files as the store.
- Bind each conversation, manifest, citation, and later artifact to its server-owned project resource and session creator. The creator may read, write, delete, or export the session only while currently authorized for project read. Other project users do not automatically receive session contents. Operating-system administrators and backup operators have infrastructure access; application authorization alone cannot prevent that access.
- Delete session content on the creator's request or after 30 days of inactivity. Retain only minimal audit metadata for 90 days; it must not contain prompts, project content, credentials, or artifact contents. Expire backups containing deleted content within 30 days of deletion. A legal hold or longer retention requires a separately approved exception, recorded without exposing content.
- Exports are explicit, session-owner actions. Show the selected content and disclosure decisions before export, reapply the relevant filter, and record the export event without copying the exported content into routine logs. Investigation export implementation and artifact retention details remain Phase 4 work; unavailable evidence is reported as unavailable, not reconstructed.

## Knowledge sources and refresh

The source-access approach was approved by the maintainer on December 31, 2026: a maintainer or build job may use a read-only identity scoped to the authorized source repository, pin the revision, and submit reviewed pack changes. The MVP Advisor receives the reviewed pack, not repository credentials or general repository access. Review sources before release and at least quarterly; mark entries stale and withhold affected advice until reviewed.

| Source | Reviewed revision and access | Limit |
|---|---|---|
| Shape Shifter source, guides, semantic rules, and standard target model | Checkout `67caf22c7590089abf5bd55ec9f314744ac49a54`, reviewed December 31, 2026. Pack entries name their source files. | A checked-in standard model is not proof of the active deployment model. |
| SIMS identity documents in `sead_authority_service/docs/SIMS/` | The maintainer confirmed this is the identity source. The sibling checkout was read at revision `4e2fd3df3c0fcc484eb8df9a1913196503c74ee5` and reviewed December 31, 2026. Future fetches use the repository-scoped read-only access above. | SIMS is part of the Authority Service, not a separate system. Generic allocation is a target design, not an implemented deployment capability; do not infer unresolved ownership or association rules. |
| Reconciliation service types | Use an authorized fresh read of the service manifest when the capability is implemented. | The client caches manifests by default and logs the response body at debug level; bypass the cache and enforce disclosure before reuse. An unavailable or unauthorized manifest means unknown. |

Exact-replay retention and validation history are Phase 4 decisions. Phase 2 must not call an unapproved provider or treat an unverified model alias as a pinned model.
