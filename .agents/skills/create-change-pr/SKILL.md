---
name: create-change-pr
description: Commit pending work and merge it into dev through a pull request from dev or the current feature branch, using scripts/workflow/create_change_pr.py. Use when the user has local changes that must reach dev through review, or when a direct commit to dev would break later promotion to staging. Do not use for promotion pull requests (dev into staging or staging into main) or for reviewing pull requests.
---

# Create A Change Pull Request

Open and merge a pull request into `dev` from pending work or the current feature
branch. `scripts/workflow/create_change_pr.py` runs the mechanical steps; this
skill covers the decisions that the script cannot make for you.

## This Repository

- **Paths that need a pull request:** `scripts/`, `src/`, `backend/`, `frontend/`,
  `ingesters/`, `tests/`, and `.github/workflows/`. Every promotion pull request
  runs `scripts/ci/verify_promotion_provenance.sh`, which fails when a commit
  touching these paths reached `dev` without its own pull request. Use this
  workflow for them even when the change looks like maintenance.
- **Other paths**, such as `docs/`, can be committed directly on `dev` when that
  is what the user asked for.
- **Usual checks:** `uv run pylint -j 0 src tests backend ingesters` and
  `uv run pytest`. `--default-validation` records both as passed, so use it only
  after both passed in full.

The rest of this skill is the same in Shape Shifter and the Authority Service.
Keep the two copies in step when you change it.

## Before You Start

The script stops unless both of these are true, so check them first:

- **The checkout is on `dev` or the feature branch for the pull request.** On
  `dev`, the script creates a new branch and commits the pending paths to it. On
  a feature branch, it commits the pending paths to that branch and opens the
  pull request from it. When the branch already has commits ahead of `dev` and
  nothing is pending, omit `--path` and `--all` to open the pull request for
  those commits. `staging`, `main`, and a detached HEAD are refused.
- **Nothing is staged.** Unstage with `git restore --staged <path>`. This keeps
  the changes in the working tree.

## Steps

1. Read the working tree once, then choose the paths.
2. Choose the commit type and subject.
3. Decide whether to merge now. The script merges by default; pass `--no-merge`
   when the user wants to review the pull request first.
4. Run the script with `--dry-run`, and read the printed file list and pull
   request body.
5. Run it again without `--dry-run`, then report the pull request number.

```bash
uv run python scripts/workflow/create_change_pr.py \
  --type fix \
  --scope loaders \
  --subject "reject blank entity keys" \
  --path src/loaders \
  --path tests/loaders \
  --summary "Report an error when an entity key is blank instead of loading the row." \
  --validation "uv run pytest tests/loaders: all passed" \
  --closes 695 \
  --dry-run
```

Run the script with `--help` for the remaining options, such as drafting the
subject or description with Copilot.

## Choosing Paths

- Pass one `--path` per file or directory. Name a directory only when every
  pending file under it belongs to the change.
- Use `--all` instead only when every pending change is one logical commit. It
  stages the whole working tree.
- Leave unrelated modified files out, and mention them in the handoff.
- If the tree mixes two unrelated concerns, run the workflow twice.

## Choosing Type And Subject

- `feat`, `fix`: behavior changes that users or API callers can notice.
- `refactor`, `perf`, `style`: internal changes with no new behavior.
- `chore`: dependency, tooling, and lockfile maintenance. Code edits that exist
  only to satisfy an upgraded tool belong in the same commit.
- `test`, `docs`, `build`, `ci`: the test suite, documentation, packaging, and
  workflows.
- Write the subject in lowercase imperative mood with no trailing period. The
  full line, including `type(scope): `, must fit in 72 characters. The script
  rejects violations instead of rewriting them.

## Pull Request Body

The script writes the sections that `.github/pull_request_template.md` requires.

- `--summary` defaults to the commit subject. Pass a real summary for anything
  larger than a one-line change.
- Pass `--release-note` and `--upgrade-notes` only when the impact is known.
  Otherwise the script writes "not verified", which is better than a guess.
- Pass one `--validation` per check that you actually ran, with its result. The
  script records these lines and never runs the checks.

## Closing Issues

Pass one `--closes <number>` per issue that the change resolves completely. The
script writes the `Closes #<number>` lines in the pull request body and in the
commit message.

The issue stays open after the merge into `dev`. It closes when the commit
reaches `main`, the default branch, through promotion. Do not close it by hand
after the merge into `dev`, unless the user asks: an open issue shows that the
change is not released yet.

## Merge

- By default the script merges with a merge commit, matching repository history.
  GitHub's command line tool then switches to `dev`, pulls, and deletes the
  branch, so do not tell the user to switch again.
- With `--no-merge` or `--keep-branch`, the checkout stays on the new branch.
- If the merge fails, the script prints the pull request number and the command
  to retry. Do not rewrite history or force-push to recover.

## Limits

- Promotions (`dev` into `staging`, `staging` into `main`) use
  `.github/promotion_pr_template.md` and a separate pull request. The script
  refuses those base branches.
- Never commit credentials, `.env` files, or connection strings.
- Do not claim a merge or a passing check without the command output that shows
  it.
