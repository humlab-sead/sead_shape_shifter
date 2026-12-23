---
name: move-proposal
description: Move a proposal file or topic folder under docs/proposals to done/, future/, onhold/, archive/, or into its own subfolder, updating the index and relative links. Use when asked to move, archive, defer, shelve, or group a proposal. Do not use for creating, reviewing, or implementing proposals.
argument-hint: <proposal> to done|future|onhold|archive|subfolder [PR number, reason or other status facts]
context: fork
model: haiku
---

# Move A Proposal

The request, as the user typed it: "$ARGUMENTS"

It names a proposal and then a destination, sometimes followed by status facts. Proposal names are in capitals with underscores, so `SOME_TOPIC subfolder` is a complete request. If the quotes above are empty, use the user's message instead.

The bundled script does the move, the link repairs, the index row, the link check and the commit. Your part is to choose the arguments, write the status text, and report the result. Two script calls are normally enough. Do not search for links, edit files or run a link check yourself.

You may be running without the earlier conversation and without a way to ask questions. If the request does not identify the proposal or the destination, change nothing and reply with what is missing.

## 1. Preview

Run from the repository root:

```bash
python3 .agents/skills/move-proposal/scripts/move_proposal.py <SOURCE> <DESTINATION>
```

- `<SOURCE>` is a topic name or a path. Use a path exactly as given.
- `<DESTINATION>` is `done`, `future`, `onhold`, `archive`, `subfolder`, or a full path under `docs/proposals/`. A nested proposal stays under its parent, for example in `<PARENT>/done/`. The exception is `archive`, which always means `docs/proposals/archive/`; it is for proposals that will not be completed as written, such as superseded, merged or dropped ones. `subfolder` puts a standalone file into a new folder with the same name.

The preview changes nothing. It prints the planned move, the current status block, files that may belong to the proposal, and mentions of the old path that the script does not change. If the request names companion files, add each one with `--also <PATH>`. Do not add files that the request does not cover; name them in the report.

## 2. Apply

For `subfolder` and other path destinations, keep the status and run the same command with `--apply`.

For `done`, `future`, `onhold` and `archive`, give the new status on standard input:

```bash
python3 .agents/skills/move-proposal/scripts/move_proposal.py <SOURCE> <DESTINATION> --apply --status-stdin <<'EOF'
- **Implemented** (merged in [PR #<N>](https://github.com/<OWNER>/<REPO>/pull/<N>)).
- Validation: <what was checked>
EOF
```

The first item replaces the first item of the current status. Any other items are added at the end, and the existing Scope and Goal stay as they are.

| Destination | First item |
|---|---|
| `done` | `- **Implemented** (<branch and merged PR, when known>).` |
| `future` | `- Proposed future change` |
| `onhold` | `- On hold; <one-line reason>` |
| `archive` | `- Archived; <one-line reason, such as the proposal that replaces it>` |

- The first item replaces the old one, so carry over what is still true in it, such as branches, related pull requests and links to task plans. Copy links exactly as the preview shows them.
- If the current first item already says this, leave out `--status-stdin`.
- If other existing items would become wrong, use `--status-block-stdin` instead. It replaces the whole block, so repeat the items that are still true.
- If there is no status block, leave the status out and say so in the report.

The status is a lasting record, so write only facts from the request or the current status block. Leave out a PR, branch, validation result or reason that you do not have, and say in the report that it is missing. Do not search Git history, GitHub or the task plans for it. If the request names a PR, check once that it is merged: `gh pr view <N> --json state,headRefName,url`, and link the PR with the returned URL. If that check fails, write what the request says and mention it in the report. If the request says that only part was delivered, state what was delivered and what remains.

## 3. Report

Reply with the new path, the commit hash, the new status text, and anything left for the user: missing facts, companion files, and old-path mentions that the script did not change.

## If the script stops

An error before the move means that nothing was changed. Fix the argument or the status text and run it again. For staged changes, an unclear source or an existing destination, report the message and stop; do not unstage, delete or overwrite anything. If the commit fails, the move is staged; report the hook output and do not bypass the hook.

The user's uncommitted edits are safe: the script commits only its own changes and leaves the rest as they were. An untracked proposal is moved but not committed.
