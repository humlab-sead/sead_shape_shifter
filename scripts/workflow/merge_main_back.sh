#!/usr/bin/env bash
# Shape Shifter and SEAD Authority Service keep identical copies of this file.
set -euo pipefail

readonly released_branch="main"
readonly -a all_targets=("staging" "dev")
# The files a release commits to main in any repository that uses this script, as glob patterns.
# Keep in step with the @semantic-release/git assets in each .releaserc.json.
readonly -a release_files=(
  "CHANGELOG.md" "pyproject.toml" "uv.lock" "backend/app/__init__.py" "docs/whats-new/v*.md" "docs/whats-new/PENDING.md"
)
# How long GitHub has to register the checks of a new pull request before we merge without waiting.
readonly check_registration_seconds=120
readonly check_registration_interval_seconds=10
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly script_dir
repository_root="$(cd -- "${script_dir}/../.." && pwd)"
readonly repository_root
dry_run=0
# Set by check_environment() from the origin remote.
repository=""
cd -- "$repository_root"

usage() {
  cat <<'EOF'
Merge main back into staging and dev through pull requests, after a release.

Usage:
  scripts/workflow/merge_main_back.sh [--dry-run] [staging] [dev]

With no branch named, merges into staging and then dev. For each branch it:
  1. Skips the branch when it already contains main, or when no file would change.
  2. Stops on a merge conflict, or when the merge would change a file that the release
     does not commit (CHANGELOG.md, pyproject.toml). Merge those by hand.
  3. Creates the merge commit without checking anything out, pushes it to
     chore/merge-main-back-into-<branch>-v<version> and opens a pull request.
  4. Waits for the pull request checks, if there are any, then merges with a merge
     commit and deletes the pushed branch.
  5. Fast-forwards your local branch, unless it is checked out or has its own commits.

Options:
  --dry-run    Show what would be merged. Pushes nothing and opens no pull request.
  -h, --help   Show this help.
EOF
}

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

check_environment() {
  require_command git
  require_command gh

  gh auth status --hostname github.com >/dev/null 2>&1 || die "Authenticate with 'gh auth login' first."

  local origin_url
  origin_url="$(git config --get remote.origin.url)" || die "Git remote 'origin' is required."
  [[ "$origin_url" =~ github\.com[:/]([^/]+/[^/]+)$ ]] \
    || die "Git remote 'origin' must point to a GitHub repository; found ${origin_url}."
  repository="${BASH_REMATCH[1]%.git}"

  # The description and provenance scripts let gh pick the repository, so it has to pick this one.
  local actual_repository
  actual_repository="$(gh repo view --json nameWithOwner --jq .nameWithOwner)" \
    || die "Could not determine the current GitHub repository."
  [[ "$actual_repository" == "$repository" ]] \
    || die "The GitHub CLI uses ${actual_repository}, but origin is ${repository}. Run: gh repo set-default ${repository}"
}

fetch_branches() {
  local -a depth=()
  if [[ "$(git rev-parse --is-shallow-repository)" == "true" ]]; then
    depth=(--unshallow)
  fi
  # --no-tags: the schema-staging tag moves, and a fetch that meets the moved tag fails.
  git fetch --quiet --prune --no-tags "${depth[@]}" origin || die "Could not fetch from origin."

  local branch
  for branch in "$released_branch" "${all_targets[@]}"; do
    git show-ref --verify --quiet "refs/remotes/origin/${branch}" || die "Remote branch origin/${branch} was not found."
  done
}

is_release_file() {
  local pattern
  for pattern in "${release_files[@]}"; do
    # shellcheck disable=SC2053 # The release list holds glob patterns.
    [[ "$1" == $pattern ]] && return 0
  done
  return 1
}

sync_local_branch() {
  local target="$1"
  git show-ref --verify --quiet "refs/heads/${target}" || return 0
  [[ "$(git rev-parse "refs/heads/${target}")" != "$(git rev-parse "refs/remotes/origin/${target}")" ]] || return 0

  if git worktree list --porcelain | grep -x "branch refs/heads/${target}" >/dev/null; then
    printf 'Local %s is checked out and was not changed. Update it with: git pull --ff-only\n' "$target"
  elif git merge-base --is-ancestor "refs/heads/${target}" "refs/remotes/origin/${target}"; then
    git fetch --quiet --no-tags . "refs/remotes/origin/${target}:refs/heads/${target}"
    printf 'Fast-forwarded local %s.\n' "$target"
  else
    printf 'Local %s has commits that are not on origin and was not changed.\n' "$target"
  fi
}

wait_for_checks() {
  local number="$1" url="$2" count elapsed=0
  while (( elapsed < check_registration_seconds )); do
    sleep "$check_registration_interval_seconds"
    elapsed=$(( elapsed + check_registration_interval_seconds ))
    count="$(gh pr view "$number" --repo "$repository" --json statusCheckRollup --jq '.statusCheckRollup | length')" \
      || die "Could not read the checks of ${url}. It is left open."
    if [[ "$count" != "0" ]]; then
      gh pr checks "$number" --repo "$repository" --watch --fail-fast || die "Checks did not pass; ${url} is left open."
      return 0
    fi
  done
  printf 'No checks registered for %s after %s seconds; merging without waiting.\n' "$url" "$check_registration_seconds"
}

merge_back() {
  local target="$1"
  local base="origin/${target}"
  local source_commit
  source_commit="$(git rev-parse "origin/${released_branch}")"

  if git merge-base --is-ancestor "$source_commit" "$base"; then
    printf '%s already contains %s; nothing to merge.\n' "$target" "$released_branch"
    (( dry_run )) || sync_local_branch "$target"
    return 0
  fi

  local existing_pr branch_prefix="chore/merge-main-back-into-${target}-"
  existing_pr="$(gh pr list \
    --repo "$repository" \
    --state open \
    --base "$target" \
    --json headRefName,url \
    --jq "[.[] | select(.headRefName | startswith(\"${branch_prefix}\"))][0].url // empty")" \
    || die "Could not list the open pull requests into ${target}."
  [[ -z "$existing_pr" ]] || die "A merge-back pull request into ${target} is already open: ${existing_pr}"

  local tree
  tree="$(git merge-tree --write-tree "$base" "$source_commit")" \
    || die "Merge conflict between ${released_branch} and ${target}; merge by hand.
${tree}"

  local changed path file_list=""
  local -a unexpected=()
  changed="$(git diff --name-only "$base" "$tree")"
  while IFS= read -r path; do
    [[ -n "$path" ]] || continue
    is_release_file "$path" || unexpected+=("$path")
    file_list+="- \`${path}\`"$'\n'
  done <<< "$changed"
  file_list="${file_list%$'\n'}"
  if [[ -z "$changed" ]]; then
    printf 'Merging %s into %s would change no files; nothing to merge.\n' "$released_branch" "$target"
    return 0
  fi
  (( ${#unexpected[@]} == 0 )) \
    || die "Merging ${released_branch} into ${target} would change files that the release does not commit: ${unexpected[*]}. Review and merge them by hand."

  local version
  version="$(git show "${source_commit}:pyproject.toml" | sed -n 's/^version = "\(.*\)"$/\1/p' | sed -n 1p)"
  [[ -n "$version" ]] || die "No version found in pyproject.toml on ${released_branch}."

  local branch="${branch_prefix}v${version}"
  printf 'Merging %s (v%s) into %s. Files changed:\n%s\n' "$released_branch" "$version" "$target" "$file_list"

  if (( dry_run )); then
    printf 'Dry run: would push %s and open a pull request into %s.\n' "$branch" "$target"
    return 0
  fi

  local existing_branch
  existing_branch="$(git ls-remote --heads origin "$branch")" || die "Could not read the branches on origin."
  [[ -z "$existing_branch" ]] || die "Branch ${branch} already exists on origin; delete it or open its pull request by hand."

  local commit
  commit="$(git commit-tree "$tree" -p "$base" -p "$source_commit" -m "chore: merge main back into ${target}")" \
    || die "Could not create the merge commit."
  git push --quiet origin "${commit}:refs/heads/${branch}" || die "Could not push ${branch}."

  local url
  url="$(gh pr create \
    --repo "$repository" \
    --base "$target" \
    --head "$branch" \
    --title "chore: merge main back into ${target}" \
    --body-file - <<EOF
## Summary

Merges \`${released_branch}\` at v${version} back into \`${target}\`, bringing over the release and promotion commits.

Files changed:

${file_list}

## User-facing release note

None - no user-visible change.

## Upgrade notes

None - no user action required.

## Validation

No tests run. The merge script checked that the merge changes only files that the release commits.
EOF
  )" || die "Pushed ${branch}, but could not open the pull request."

  local number="${url##*/}"
  [[ "$number" =~ ^[1-9][0-9]*$ ]] || die "Unexpected pull request address: ${url}"

  wait_for_checks "$number" "$url"
  gh pr merge "$number" --repo "$repository" --merge --delete-branch --match-head-commit "$commit" \
    || die "Could not merge ${url}. It is left open."

  fetch_branches
  git merge-base --is-ancestor "$source_commit" "$base" \
    || die "Merged ${url}, but ${base} does not contain ${released_branch}."
  printf 'Merged %s into %s: %s\n' "$released_branch" "$target" "$url"
  sync_local_branch "$target"
}

main() {
  local -a targets=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -h | --help)
        usage
        return 0
        ;;
      --dry-run) dry_run=1 ;;
      staging | dev) targets+=("$1") ;;
      *)
        usage >&2
        die "Unknown argument: $1"
        ;;
    esac
    shift
  done
  [[ ${#targets[@]} -gt 0 ]] || targets=("${all_targets[@]}")

  check_environment
  fetch_branches

  local target
  for target in "${targets[@]}"; do
    merge_back "$target"
  done
}

main "$@"
