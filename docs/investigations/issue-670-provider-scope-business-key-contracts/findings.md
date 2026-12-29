# Investigation findings: #670 Register provider-scope business-key contracts in SIMS

**Brief:** [humlab-sead/sead_shape_shifter#670](https://github.com/humlab-sead/sead_shape_shifter/issues/670)  
**Status:** Partially conclusive  
**Environment / baseline:** 2026-12-23; Shape Shifter `56bbfa63` (`dec-23rd-house-cleaning`); Authority Service `f8ee1ef`

## Executive summary

The implementation requested by #670 is no longer missing. The Shape Shifter client and SIMS contract endpoint, persistence, authorization, resolve-time enforcement, tests, and documentation are present. The relevant Shape Shifter PRs are merged, both implementation commits are ancestors of their repositories' `main` branches and latest release tags, and focused unit tests pass.

Issue #670 is nevertheless still open. Repository evidence does not establish whether the SIMS migration and caller configuration were applied to the deployed instance. This is the only material unresolved part of the issue's rollout requirement. Treat #670 as complete implementation work; confirm deployment separately before closing it if the issue is also being used as the rollout gate.

## Verified observations and reproduction

- GitHub reports #670 as **OPEN**, last updated 2026-11-05, with no comments.
- Shape Shifter PR #671 was merged on 2026-11-06 at 03:58 UTC; PR #672 was merged on 2026-11-06 at 05:06 UTC. Both describe registering ordered keys before identity work and stopping on contract conflict.
- Implementation commit `e1a7185` is an ancestor of Shape Shifter `main` and release `v2.18.0`. Authority Service commit `785aa04` is an ancestor of its `main` and release `v2.4.0`.
- The Authority Service has migration `012_scope_entity_contracts.sql`; its operations guide says to apply it before starting the Shape Shifter client registration flow and says no provider-contract backfill is needed.
- Shape Shifter forms the business-key identity value before contract registration, registers the contract before calling SIMS `resolve`, and stops the batch on registration failure. Project saves no longer lock business-key declarations or scan sibling projects.
- SIMS checks all requested entity types in `provider://` scopes before resolving. Its registration endpoint authorizes a configured caller, matching token, and allowed scope prefix. Internal `sead://` scopes are excluded from contract enforcement.
- Current docs warn that a deployed SIMS config predating the caller entry is not updated automatically and that an unset token keeps registration closed. No deployed service, database migration state, or live SIMS configuration was inspected.

## Evidence ledger

| ID | Observation or test | Source | Result | Assessment |
| --- | --- | --- | --- | --- |
| E1 | Issue state and update time | [Issue #670](https://github.com/humlab-sead/sead_shape_shifter/issues/670) | Open; updated 2026-11-05; no comments | Verified |
| E2 | Implementation and rollout notes in merged PRs | [PR #671](https://github.com/humlab-sead/sead_shape_shifter/pull/671), [PR #672](https://github.com/humlab-sead/sead_shape_shifter/pull/672) | Both merged; PR bodies describe the contract flow, conflicts, and SIMS deployment/configuration prerequisites | Verified |
| E3 | Registration precedes identity resolution; rejects are caught before `resolve` | [ingester_runtime.py](../../../backend/app/services/ingester_runtime.py#L214), [runtime tests](../../../backend/tests/ingesters/test_sead_change_request_runtime.py#L696) | Code and tests cover registration-before-resolve and stopping on a rejected contract | Verified |
| E4 | Business-key values are built before contract registration | [ingester_runtime.py](../../../backend/app/services/ingester_runtime.py#L422) | Invalid or missing declared key values fail while building the request, before the registration call | Verified |
| E5 | Save-time business-key locking and sibling-project scanning are removed | [project_service.py](../../../backend/app/services/project_service.py#L432), [project-service tests](../../../backend/tests/services/test_project_service_boundary.py#L335) | Save validation now checks provider binding; tests allow key changes on a bound project | Verified |
| E6 | Contract request, caller headers, and conflict response are implemented | [sims_client.py](../../../backend/app/clients/sims_client.py#L243), [SIMS request models](../../../backend/app/models/sims.py#L208) | Client posts the ordered contract and sends configured caller/token headers | Verified |
| E7 | SIMS stores contracts and checks conflicts before creating missing contracts | [service.py](../../../sead_authority_service/src/identity/service.py#L239), [migration 012](../../../sead_authority_service/schema/sql/identity/012_scope_entity_contracts.sql) | Existing contracts are compared in order; a conflict prevents contract creation for the batch | Verified |
| E8 | Provider-scope resolution requires a contract; internal scopes are exempt | [service.py](../../../sead_authority_service/src/identity/service.py#L323) | Resolve checks requested entity types for provider scopes and returns without checking internal scopes | Verified |
| E9 | Contract registration is restricted by caller, token, and scope prefix | [identity_router.py](../../../sead_authority_service/src/api/identity_router.py#L410), [contracts.py](../../../sead_authority_service/src/identity/contracts.py#L110) | Endpoint invokes the configured authorization policy; unauthorized registration returns 403 | Verified |
| E10 | Docs specify migration and caller configuration prerequisites | [SIMS operations](../../../sead_authority_service/docs/SIMS/OPERATIONS.md#L48), [Shape Shifter operations](../../../docs/OPERATIONS.md#L110) | Migration must precede client use; deployed caller config requires explicit update | Verified documentation; deployment state unverified |
| E11 | Feature is in the main branches and latest releases | Git ancestry checks for `e1a7185` → `v2.18.0` and `785aa04` → `v2.4.0` | Both checks succeeded; releases dated 2026-12-23 | Verified source/release ancestry; not proof of a particular deployment |

## Timeline or causal chain

1. #670 was created on 2026-11-05 and remained open at the time of this investigation.
2. Shape Shifter PR #671 merged on 2026-11-06, followed by PR #672 on the same day.
3. Authority Service commit `785aa04` added the contract feature on 2026-11-05. Shape Shifter commit `e1a7185` added its client integration on 2026-11-05.
4. Both feature commits are included in the latest release tags checked on 2026-12-23.

## Root-cause assessment

**Confirmed mechanism:** The requested feature was implemented after the issue was filed, but the issue was not closed. There is no remaining implementation gap in the checked code for the stated contract registration, authorization, conflict handling, or save behavior.

| Hypothesis | Supporting evidence | Contrary evidence / checks | Status |
| --- | --- | --- | --- |
| The requested feature is still unimplemented | Issue remains open | Both repositories contain the implementation; merged PRs, tests, docs, and release ancestry confirm it | Ruled out |
| A caller can register an arbitrary provider scope | Issue raised scope-authorization as a rollout concern | SIMS requires configured caller/token and checks allowed scope prefixes | Ruled out in code; deployed policy values unverified |
| The migration and caller settings are deployed | Release tags include the code | The repositories only document the required configuration; no live deployment or database was inspected | Unverified |

## Impact and extent

**Confirmed affected cases:** No missing implementation was found in the checked branches or release tags.

**Potential wider impact:** If a deployed SIMS instance lacks migration `012` or the matching caller/token configuration, Shape Shifter cannot register the contract. The documented behavior is fail-closed: a registration failure stops identity work. Whether any deployed environment currently has this condition is unknown.

## Remediation options

| Option | Benefits | Risks / compatibility | Prerequisites / validation |
| --- | --- | --- | --- |
| Close #670 as implemented | Keeps the issue list aligned with delivered code | Could lose visibility of an unfinished rollout gate | Confirm the target deployment has migration `012`, the endpoint, and matching caller/token/scope-prefix configuration |
| Keep #670 open only for rollout verification | Preserves a single tracking item until deployment is confirmed | Mixes completed code work with operational rollout | Record the target environment and verify migration and configuration; otherwise create a focused deployment follow-up |

**Recommended next step:** Treat the implementation request as complete. Verify the intended deployment's migration and caller configuration; then close #670 or replace its remaining scope with a deployment-specific follow-up.

**Prevention / regression detection:** Keep the existing contract tests and ensure deployment validation checks for migration `012` and the configured caller before enabling the Shape Shifter integration.

## Unresolved questions and blockers

- Has the target SIMS database applied `012_scope_entity_contracts.sql`?
- Is the `/identity/scope-contracts` endpoint running with the intended caller token and authorized provider-scope prefixes?
- Has the matching Shape Shifter caller/token configuration been deployed?

These are operational questions. They cannot be answered from the checked source, release tags, or docs alone.

## Verification record

- `rtk uv run pytest backend/tests/test_sims_client.py backend/tests/ingesters/test_sead_change_request_runtime.py backend/tests/services/test_project_service_boundary.py -q` — passed; output included two skipped tests.
- `cd /data/roger/source/sead_authority_service && rtk uv run pytest tests/identity/test_contracts.py tests/identity/test_scope_contracts_service.py tests/identity/test_scope_contracts_repository.py tests/identity/test_scope_contracts_api.py -q` — passed.
- `git merge-base --is-ancestor e1a718517b7f5560061d9323aca505a9e6f29798 v2.18.0` — exit 0.
- `git merge-base --is-ancestor 785aa04dfc21db4569d6beb004bae1996a0b439a v2.4.0` (Authority Service) — exit 0.
- Live SIMS integration tests were not run; the documented suite requires a helper-owned disposable database. No live deployment checks were run.

## References

- [Issue #670](https://github.com/humlab-sead/sead_shape_shifter/issues/670)
- [PR #671](https://github.com/humlab-sead/sead_shape_shifter/pull/671)
- [PR #672](https://github.com/humlab-sead/sead_shape_shifter/pull/672)
- [Shape Shifter operations: Set Up the SIMS Integration](../../../docs/OPERATIONS.md#L94)
- [Authority Service SIMS operations](../../../sead_authority_service/docs/SIMS/OPERATIONS.md#L48)
