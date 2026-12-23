---
name: create-change-pr-fast
description: Open or merge a Shape Shifter change PR into dev when the user has already run lint and tests manually. Use on an explicit fast-track request. Leave promotions and PR reviews to their own workflows.
---

# Create a Change Pull Request After Manual Validation

Use the user's validation results as given. Skip separate lint, test, build and setup commands. Leave commit hooks and GitHub checks enabled. Write the title and summary directly using `.github/pr-description-instructions.md`.

1. Check `git status --short --branch --untracked-files=all` once and inspect the intended diff. Start on `dev` or the intended feature branch with an empty index. Preserve unrelated staged work. On `dev`, check for unintended local commits ahead of `origin/dev`. On a feature branch, include its existing commits when checking the PR scope.
2. Run `python3 scripts/workflow/create_change_pr.py` from the repository root. For a new commit, pass `--type`, `--scope` and an imperative lowercase `--subject` with no trailing period. Keep the full title within 72 characters. Use one `--path` per intended file and leave credentials and unrelated work out. For a clean feature branch already ahead of `dev`, omit staging flags. Add a short `--summary` and one `--closes <number>` per fully resolved issue. Leave issues open until promotion to `main` unless the user asks otherwise.
3. Record only what the user confirmed for this change. Use `--validation "Lint and tests passed (reported by the author)"` if they confirmed both passed without naming the commands. Use `--default-validation` only if they confirmed the full `uv run pylint -j 0 src tests backend ingesters` and `uv run pytest` both passed. Omit validation claims when the outcome is unknown.
4. Run once for a clearly scoped new PR from `dev` with explicit file paths and no extra commits. Use `--dry-run` for feature branches or uncertain scope, review the plan, then remove the flag. The script merges by default. If it finds an existing PR, check the live description against the diff. Pass `--no-merge` for an open-only request or when that description needs updating first.

```bash
python3 scripts/workflow/create_change_pr.py \
  --type fix --scope loaders --subject "reject blank entity keys" \
  --path src/loaders/base_loader.py \
  --summary "Report an error when an entity key is blank." \
  --validation "Lint and tests passed (reported by the author)"
```

Report the PR number and actual state, the manual validation evidence, and any unrelated work left locally. If a hook changes the diff, ask whether the manual results cover the revised diff before claiming they do. If a commit, check or merge is blocked, report the blocker and preserve the existing branch and PR.
