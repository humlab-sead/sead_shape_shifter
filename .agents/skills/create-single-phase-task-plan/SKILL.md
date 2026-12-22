---
name: create-single-phase-task-plan
description: Create a Shape Shifter task plan directly from an approved proposal that can be delivered in one phase. Use when explicitly asked to skip the separate phase plan.
disable-model-invocation: true
---

# Create a Single-Phase Task Plan

Turn one approved proposal into the task plan for its sole delivery phase. Write only the task plan. Leave implementation for `/implement-phase-task-plan`.

## Inputs

Use the proposal path and optional target from the request or conversation. Ask for the proposal only if it cannot be identified. Follow `AGENTS.md`, `.github/instructions/task-plan.instructions.md`, and `.github/instructions/proposal-document-structure.instructions.md`. Use the naming rule for a direct task plan. Preserve the path of an existing plan when asked to update it.

## Check eligibility

Read the proposal and any existing phase plan it links or has beside it. Proceed when the user confirms approval or the proposal records approval, the design and `P-AC-*` criteria are settled, and the change can be delivered and verified as one unit. Multiple steps or affected files can belong to that unit.

- If a phase plan already exists, use `/create-phase-task-plan` with that plan.
- If the proposal needs separately delivered milestones, a staged rollout, or sequenced cutover, report the reason and recommend `/create-phase-plan`.
- If a decision, acceptance criterion, or prerequisite is missing and changes what can be implemented or verified, identify it and stop. Keep the approved proposal intact.

## Write the task plan

1. Confirm the repository basis and inspect the affected entry points, callers, contracts, and tests. Follow the repository's Graphify rules where applicable. Expand the search only when a specific finding could change scope, compatibility, or verification.
2. In **Phase Summary**, link the approved proposal, record the basis for using a single delivery, and identify the plan as a **Direct single-phase task plan**. Record the goal, constraints, and prerequisites there. Assign the sole delivery's criteria stable `PH1-AC-*` IDs and map each to its source `P-AC-*`. Preserve the proposal's approved outcomes.
3. Follow the task-plan instructions for `T*` tasks, `V-*` checks, acceptance-criteria coverage, deliverables, and progress. Give the implementer exact file and symbol targets, concrete changes, relevant cases and expected results, and verified commands or executable manual checks. Run safe, proportionate baseline checks and record their actual outcomes or why they were skipped.
4. Mark the plan **Validated** only when the repository targets and acceptance mappings are verified, checks are executable, and no open decision can change the work. Otherwise use the repository's **Draft** or **Blocked** readiness state and identify the gap.
5. Write the task plan when authorized and return its path. If writing is unavailable, return the Markdown. The task plan itself is the input to `/implement-phase-task-plan`.
