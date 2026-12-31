# Confirm Change Request Identities After Dispatch Checks

## Status

- **Implemented** (feature deployed and policy applied; stated by user).

- Scope: the order of steps in a Change Request run, and one SIMS policy setting; delivered in one phase
- Goal: confirm identities only when the package is ready, without a second review
- Related: [arbodat-taxa review, Q3](../../ENABLE_ARBODAT_PROJECTS/ARBODAT_TAXA_REVIEW.md#other-open-questions) and [new classifier rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md), which depends on this change

## Summary

Dispatch confirms the SIMS Binding Set itself, after all checks have passed and the package has been written. If anything fails before that, it rejects the set. Validate always rejects its set. Reconciliation in Shape Shifter becomes the only review.

No SIMS code changes and no new storage are needed. If a run fails after confirmation, the next Dispatch gets the same IDs back.

## Problem

A Binding Set can be confirmed in two ways today, and neither fits a Change Request:

- **Automatically by SIMS** (`auto_confirm: true`): the set is confirmed before Shape Shifter's collision checks, rendering, and file writes. A later failure leaves confirmed identities without a package. Validate also confirms identities.
- **By hand** (`auto_confirm: false`): the run stops, someone calls the SIMS confirm endpoint, and the user runs Dispatch again. This is a second approval of rows already approved in reconciliation.

## Scope

- Confirm at the end of Dispatch, and reject on failure.
- Reject the set at the end of Validate.
- Set `auto_confirm: false` in the SIMS policy for the types that have it on.

## Non-Goals

- Identifying or authorizing callers of the SIMS endpoints.
- Persistent run records, resuming an interrupted run, or a recovery screen.
- Changes to re-submission handling or reconciliation.
- Tracking deployment of the Change Request.

## Current Behavior

- SIMS confirms a set during resolve only when every entity type in the batch has `auto_confirm: true`. The policy has it on for `sample_group`, `sample`, `dataset`, `submission`, and `site`.
- Shape Shifter blocks every row assigned by a set that is not confirmed, so the remaining checks cannot use the new IDs.
- SIMS already has confirm and reject endpoints, and the Shape Shifter client can call both. SIMS rejects only a proposed set.
- When a source row already has a confirmed binding, a new run gets the same ID. If that ID is not yet in SEAD, the row is still inserted.

## Proposed Design

### One review

Reconciliation is the only review, for every entity type in the batch, including shared types such as `method`. Dispatch confirms what was approved there and does not ask again.

### Dispatch

1. Resolve identities. SIMS returns a proposed set.
2. Use the proposed IDs in all checks, as if the set were confirmed.
3. Render the package and write it to the run folder under a temporary name.
4. Confirm the set, and record the change-request name if there is one.
5. Rename the package to its final name and report success.

If step 2 or 3 fails, or the confirm call fails, Shape Shifter rejects the set, deletes the run folder, and reports the failure. If SIMS has already confirmed the set, for example because only the response was lost, it refuses the rejection and the set stays confirmed.

A set that SIMS returns as already confirmed is used as it is today.

### Validate

Validate runs the same checks with the proposed IDs, then rejects the set, whether or not the checks pass. Dry run does not change.

### Failures that leave something behind

| What happened | What is left | What the user does |
|---|---|---|
| Failure after confirmation | Confirmed identities, no package | Dispatch again; the same rows get the same IDs |
| Shape Shifter stops, or the reject call fails, before confirmation | A proposed set | The next run for the same rows stops and names the set. Reject it in SIMS by hand, as today, then run again |

### SIMS policy

Set `auto_confirm: false` for the five types above. Deploy the Shape Shifter change first; with the old version, these types would need confirmation by hand.

## Alternatives Considered

- **Turn on `auto_confirm` for all types:** no code change, but identities are confirmed before the checks, and by Validate.
- **Persistent run records and automatic recovery:** would clean up after an interrupted run. The two cases above are rare and already have a simple way out.

## Risks And Tradeoffs

- `auto_confirm` applies to every client of the SIMS instance. Any other client that relies on it must confirm its own sets.
- Rejected sets leave gaps in the allocated IDs, now also after every Validate that allocates new IDs.

## Testing And Validation

- Ingester tests: success, a failure at each step, a lost confirm response, and a failed reject.
- One run against a disposable SIMS database: Validate, a failed Dispatch, a failure after confirmation, then a successful Dispatch.

## Acceptance Criteria

- `P-AC-1` Dispatch with approved reconciliation decisions produces a package in one run, without confirmation by hand.
- `P-AC-2` SIMS confirms the set only after all checks have passed and the package files have been written.
- `P-AC-3` A failure before confirmation rejects the set and leaves no package. If the reject fails, the message names the set.
- `P-AC-4` After a failure following confirmation, a new Dispatch of the same rows gets the same IDs and produces a package.
- `P-AC-5` Validate confirms no identities and leaves no proposed set, unless the reject fails; the message then names the set.

## Final Recommendation

Confirm at the end of Dispatch, reject on failure and after Validate, and turn off `auto_confirm`. Add recovery support later only if interrupted runs become a practical problem.
