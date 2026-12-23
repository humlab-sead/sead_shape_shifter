---
name: create-change-pr
description: Open or merge a Shape Shifter change PR into dev from pending work or a feature branch. Use for code and workflow changes that need PR provenance. Promotions and PR reviews use separate workflows.
---

# Create a Change Pull Request

From the repository root, use `uv run python scripts/workflow/create_change_pr.py`. Follow `.github/instructions/github-workflow.instructions.md` and `.github/pr-description-instructions.md` for commit and PR wording.

Changes under `scripts/`, `src/`, `backend/`, `frontend/`, `ingesters/`, `tests/` or `.github/workflows/` need a PR into `dev` so they can be promoted. For other paths, a direct commit to `dev` is allowed when requested.

1. Check `git status --short --branch --untracked-files=all` and inspect the intended diff. The script requires an empty index and a checkout on `dev` or the intended feature branch. It rejects `staging`, `main` and detached HEAD. Use `git restore --staged -- <path>` for intended changes that need unstaging. If unrelated entries are staged, pause to preserve the user’s staging. Keep credentials, `.env` files and connection strings out of the commit.
   - On `dev`, the script branches from local `HEAD`. Check for unintended local commits ahead of `origin/dev`.
   - On a feature branch, review the whole branch diff against `dev`, including existing commits. For a clean branch already ahead of `dev`, omit staging flags. The latest commit subject becomes the default PR title.
2. Run the relevant checks. Record actual outcomes with one `--validation` per check. Use `--default-validation` only after both `uv run pylint -j 0 src tests backend ingesters` and the full `uv run pytest` pass. The script records validation results without running checks.
3. Preview with `--dry-run`. Check the files, title, PR body and merge choice. Repeat the command with `--dry-run` removed when the plan matches the request. The script merges with a merge commit by default. Pass `--no-merge` for an open-only request or when the user wants to review first.

```bash
uv run python scripts/workflow/create_change_pr.py \
  --type fix --scope loaders --subject "reject blank entity keys" \
  --path src/loaders/base_loader.py --path tests/loaders/test_csv_loader.py \
  --summary "Report an error when an entity key is blank." \
  --dry-run
```

- Pass `--path` for each intended file or directory. Use a directory only when all pending changes under it belong to the commit. Check the status output for the contents of untracked directories that the dry run lists as single entries. Reserve `--all` for a single change that owns the entire working tree.
- Use explicit titles and summaries. For a new commit, use a lowercase imperative subject with no trailing period and keep the full Conventional Commit title within 72 characters. Use `--release-note` and `--upgrade-notes` when the impact is known. See `--help` for optional flags.
- Add one `--closes <number>` per fully resolved issue. The script adds the reference to a new PR body and any new commit. On a committed branch or reused PR, check that the references are already present where needed. Leave issues open after the merge into `dev` unless the user asks to close them. They normally close on promotion to `main`.
- If a PR already exists, the script reuses it and leaves its description in place by default. Check the live description against the updated diff before merging. Use `--no-merge` if it needs an update first.
- The default merge deletes the feature branch and returns the checkout to `dev`. `--keep-branch` retains the branch after merging and `--no-merge` leaves the PR open. Check the actual branch before switching anything.
- If merge fails, inspect the existing PR and use the printed retry command when the blocker clears. Preserve history and avoid force-pushing during recovery. Use `.github/promotion_pr_template.md` for the separate promotion PR.
- Report the PR number, verified merge and validation results, current branch and any unrelated changes left locally.

Keep shared workflow guidance aligned with the Authority Service copy when changing it.
