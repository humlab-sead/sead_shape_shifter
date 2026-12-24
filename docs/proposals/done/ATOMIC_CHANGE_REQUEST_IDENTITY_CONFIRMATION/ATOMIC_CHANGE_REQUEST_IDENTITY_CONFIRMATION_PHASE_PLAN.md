# Phase Plan: Confirm Change Request Identities After Dispatch Checks

## Summary

Deliver the [identity confirmation proposal](./ATOMIC_CHANGE_REQUEST_IDENTITY_CONFIRMATION.md) in one phase: change Shape Shifter first, then turn off automatic confirmation for the five affected types in SIMS. Reconciliation remains the only review. Dispatch confirms the Binding Set once the package is ready; Validate checks the proposed IDs and rejects the set.

## Problem

Automatic confirmation commits IDs before Shape Shifter knows whether it can write a package, including during Validate. When automatic confirmation is off, a proposed set can stop Dispatch and require a second approval.

## Scope

This phase covers the Binding Set lifecycle in Dispatch and Validate, temporary package files, failure and retry behavior, and the SIMS policy change. It does not change dry run, reconciliation, resubmission rules, endpoint authorization, or Change Request deployment tracking. It adds no SIMS code, persistent run records, or recovery screen.

## Current Position

- The proposal is marked **Implemented**, but the checked-out sources still show the earlier behavior. [Preparation](../../../../ingesters/sead_change_request/preparation.py#L199) can report pending confirmation and rejects proposed sets on some failures. [Validate and Dispatch](../../../../ingesters/sead_change_request/ingester.py#L291) share preparation; Dispatch does not yet confirm a set after writing the package.
- The Authority Service's `config/identity_policy.yml` still sets `auto_confirm: true` for `sample_group`, `sample`, `dataset`, `submission`, and `site`. This is the repository baseline, not a check of deployed settings.
- The [SIMS client](../../../../backend/app/clients/sims_client.py#L148) already supports confirmation and rejection.

## Phase Plan

### Phase 1: Move confirmation to Dispatch and switch the SIMS policy

**Goal**

Produce a Change Request package in one Dispatch without confirming identities before its checks pass or during Validate.

**Focus**

1. Use proposed IDs in the same checks as confirmed IDs, including collision checks. Dispatch confirms after writing the temporary package; Validate rejects after its checks, whether they pass or fail.
2. Verify package cleanup and retry behavior, including when SIMS confirms a set but the response is lost. Preserve the existing path for sets already confirmed when returned by SIMS.
3. Verify both changes together against disposable SIMS. Deploy Shape Shifter before switching the five policy entries, then check the combined behavior in the cutover environment.

**Depends On**

- Reconciliation decisions already approved in Shape Shifter and the existing SIMS confirmation and rejection operations.
- Before applying the policy change, verify that any other client relying on auto-confirmation can confirm its own sets. The policy applies to the whole SIMS instance.

**Outputs**

- A Dispatch result that reports success only after publishing the final package, and a Validate result that leaves no newly confirmed identities.
- A deployed Shape Shifter version compatible with proposed sets before SIMS stops auto-confirming the five affected types.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-1`): An approved batch, including a shared type such as `method`, produces a final package in one Dispatch without manual confirmation.
- `PH1-AC-2` (from `P-AC-2`): All checks pass and all package files are written under a temporary name before Dispatch confirms a proposed set. Dispatch records the Change Request name when supplied, then renames the package and reports success. A set already confirmed by SIMS needs no new confirmation.
- `PH1-AC-3` (from `P-AC-3`): If a run fails before confirmation, it attempts to reject the proposed set, removes its run folder, and reports the original failure. If rejection fails, the result names the set. If an interruption leaves a proposed set behind, the next run for those rows stops and names it for manual rejection.
- `PH1-AC-4` (from `P-AC-4`): A failure after SIMS commits confirmation, including a lost confirm response, does not undo the confirmed set or publish a final package. Retrying Dispatch for the same rows reuses the same IDs and produces a package, including inserts for IDs not yet in SEAD.
- `PH1-AC-5` (from `P-AC-5`): Validate checks the proposed IDs and rejects the set on both passing and failing checks. It confirms nothing and publishes no package. If rejection fails, the result names the set.
- `PH1-AC-6` (from `P-AC-2`, `P-AC-5`): The five types use `auto_confirm: false` only after the updated Shape Shifter version is in place. A fresh batch containing only affected types returns a proposed set rather than auto-confirming during resolution.

**Validation Milestones**

- `VM-1` (`PH1-AC-1` to `PH1-AC-5`): Focused ingester tests verify call and file order, already-confirmed and dry-run behavior, failures at each step, cleanup, lost confirmation responses, failed rejection, and the diagnostic for a leftover set.
- `VM-2` (`PH1-AC-1` to `PH1-AC-6`): With the new policy in disposable SIMS, run Validate, a Dispatch that fails before confirmation, and a Dispatch that fails after confirmation followed by a successful retry. Check the Binding Set state, returned IDs, and package files. Include a batch containing only affected provider-owned types to verify that SIMS proposes the set and Dispatch can confirm it. At cutover, check that Shape Shifter is deployed first and all five policy entries are off.

**Task-Plan Handoff**

- Carry forward `P-AC-1` through `P-AC-5`. Keep the final package name unavailable until confirmation and any name association succeed. Report a failed confirm call as a failed Dispatch; if SIMS committed before the response was lost, it will refuse rejection.
- Keep the two recovery paths distinct: retry Dispatch for confirmed IDs; reject a leftover proposed set in SIMS before running again. Rejection can leave gaps in allocated IDs, including after Validate.

**Readiness**

Ready for a task plan. The other-client check is a prerequisite for applying the SIMS policy, not for planning the ingester change.

## Validation Strategy

Use focused tests to cover failures that are hard to reproduce reliably, then use disposable SIMS to check actual Binding Set transitions and ID reuse. Keep the current policy in place until the updated Shape Shifter version is deployed; switching it first would leave the old version waiting for manual confirmation.
