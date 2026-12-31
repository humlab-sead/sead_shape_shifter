#!/usr/bin/env bash
# Shape Shifter and SEAD Authority Service keep identical copies of this file.
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly script_dir
repository_root="$(cd -- "${script_dir}/../.." && pwd)"
readonly repository_root
readonly cli_path="scripts/workflow/promote.sh"
readonly description_script="${repository_root}/scripts/workflow/update_pr_descriptions.py"
readonly provenance_script="${repository_root}/scripts/ci/verify_promotion_provenance.sh"
readonly back_merge_script="${repository_root}/scripts/workflow/merge_main_back.sh"
readonly python="${repository_root}/.venv/bin/python"
# Set by main() from the target argument.
source_branch=""
target_branch=""
# Set by check_environment() from the origin remote.
repository=""
# Set by read_promotion() from the pull request.
is_draft=""
head_oid=""
cd -- "$repository_root"

usage() {
  cat <<'EOF'
Promote one branch into the next through a pull request.

Usage:
  scripts/workflow/promote.sh <target> prepare
  scripts/workflow/promote.sh <target> publish <pull-request-number>
  scripts/workflow/promote.sh <target> merge <pull-request-number>
  scripts/workflow/promote.sh main record-validation <pull-request-number> --commit <sha> --validation <text> [--validation <text> ...] [--dry-run]

Targets:
  staging             Promote dev into staging.
  main                Promote staging into main. Merging starts the release.

Commands:
  prepare             Verify provenance, create a draft promotion PR, and write its
                      description to the PR on GitHub. Review or edit it there.
  publish <number>    Verify provenance again and mark the PR ready for review.
                      Keeps the description as it is on GitHub.
  record-validation   Replace the main promotion PR's Validation section with the
                      tested staging commit and supplied check results. Does not
                      run checks or merge. Use --dry-run to preview the description.
  merge <number>      Merge the PR with a merge commit once its checks pass. For main,
                      the description must name the staging commit; after merging, the
                      command waits for the Release workflow and merges main back into dev.
  -h, --help          Show this help.
EOF
}

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

validate_pull_request_number() {
  [[ "$1" =~ ^[1-9][0-9]*$ ]] || die "Pull request number must be a positive integer."
}

check_environment() {
  require_command git
  require_command gh
  [[ -x "$python" ]] || die "Python environment not found at ${python}; set up the repository .venv first."
  [[ -f "$description_script" ]] || die "Description script not found: ${description_script}"
  [[ -x "$provenance_script" ]] || die "Provenance script is not executable: ${provenance_script}"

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
  if [[ "$(git rev-parse --is-shallow-repository)" == "true" ]]; then
    git fetch --unshallow origin
  else
    git fetch origin
  fi

  local branch
  for branch in "$source_branch" "$target_branch"; do
    git show-ref --verify --quiet "refs/remotes/origin/${branch}" || die "Remote branch origin/${branch} was not found."
  done
}

verify_provenance() {
  local token
  token="$(gh auth token)" || die "Could not read the GitHub CLI authentication token."
  [[ -n "$token" ]] || die "GitHub CLI returned an empty authentication token."

  # Commits already on main are not checked again: the release commit is pushed
  # straight there and has no pull request of its own.
  local -a bases=(--base "origin/${target_branch}")
  [[ "$target_branch" == "main" ]] || bases+=(--base origin/main)

  GH_TOKEN="$token" "$provenance_script" "${bases[@]}" --head "origin/${source_branch}"
}

# Read the pull request, and stop unless it is an open promotion into the target.
read_promotion() {
  local pull_request_number="$1"
  validate_pull_request_number "$pull_request_number"
  check_environment

  local metadata state base_branch head_branch
  metadata="$(gh pr view "$pull_request_number" \
    --repo "$repository" \
    --json state,baseRefName,headRefName,isDraft,headRefOid \
    --jq '[.state, .baseRefName, .headRefName, (.isDraft | tostring), .headRefOid] | @tsv')" \
    || die "Could not read pull request #${pull_request_number}."

  IFS=$'\t' read -r state base_branch head_branch is_draft head_oid <<< "$metadata"
  [[ "$state" == "OPEN" ]] || die "Pull request #${pull_request_number} is not open."
  [[ "$base_branch" == "$target_branch" && "$head_branch" == "$source_branch" ]] \
    || die "Pull request #${pull_request_number} is not a ${source_branch}-to-${target_branch} promotion."
}

prepare_promotion() {
  check_environment
  fetch_branches

  local existing_pr
  existing_pr="$(gh pr list \
    --repo "$repository" \
    --state open \
    --base "$target_branch" \
    --head "$source_branch" \
    --json number,url \
    --jq '.[0].url // empty')"
  [[ -z "$existing_pr" ]] || die "An open promotion PR already exists: ${existing_pr}"

  verify_provenance

  local pull_request_url
  pull_request_url="$(gh pr create \
    --repo "$repository" \
    --draft \
    --base "$target_branch" \
    --head "$source_branch" \
    --title "chore: promote ${source_branch} into ${target_branch}" \
    --body "<!-- promotion-pr -->")" || die "Could not create the draft promotion pull request."

  local pull_request_number="${pull_request_url##*/}"
  validate_pull_request_number "$pull_request_number"

  if ! "$python" "$description_script" "$pull_request_number" --update-promotion; then
    die "Created ${pull_request_url}, but could not write its description. Run: ${python} ${description_script} ${pull_request_number} --update-promotion"
  fi

  printf '\nCreated draft promotion PR: %s\n' "$pull_request_url"
  printf 'Review or edit its description on GitHub, then mark it ready with: %s %s publish %s\n' \
    "$cli_path" "$target_branch" "$pull_request_number"
}

publish_promotion() {
  local pull_request_number="$1"
  read_promotion "$pull_request_number"
  [[ "$is_draft" == "true" ]] || die "Pull request #${pull_request_number} is not a draft."

  fetch_branches
  verify_provenance

  gh pr ready "$pull_request_number" --repo "$repository" \
    || die "Could not mark PR #${pull_request_number} ready for review. Run: gh pr ready ${pull_request_number}"

  printf 'Marked PR #%s ready for review.\n' "$pull_request_number"
  if [[ "$target_branch" == "main" ]]; then
    printf 'Name the staging commit you tested (%s) in the Validation section.\n' "${head_oid:0:7}"
  fi
  printf 'After required reviews and checks pass, merge with: %s %s merge %s\n' "$cli_path" "$target_branch" "$pull_request_number"
}

record_validation_promotion() {
  local pull_request_number="$1"
  shift
  [[ "$target_branch" == "main" ]] || die "record-validation is only available for promotions into main."

  local commit="" dry_run=false
  local -a validation_lines=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --commit)
        [[ $# -ge 2 && "$2" != --* && -z "$commit" ]] || die "Provide --commit once with a staging commit."
        commit="${2,,}"
        shift 2
        ;;
      --validation)
        [[ $# -ge 2 && "$2" != --* ]] || die "Provide a result after each --validation."
        [[ "$2" =~ [^[:space:]] && "$2" != *$'\n'* && "$2" != *$'\r'* ]] \
          || die "Each --validation result must be a non-empty single line."
        validation_lines+=("$2")
        shift 2
        ;;
      --dry-run)
        dry_run=true
        shift
        ;;
      *) die "Unknown record-validation option: $1" ;;
    esac
  done
  [[ "$commit" =~ ^[0-9a-f]{7,40}$ ]] || die "Provide --commit as 7 to 40 hexadecimal characters."
  [[ ${#validation_lines[@]} -gt 0 ]] || die "Provide at least one --validation result."

  read_promotion "$pull_request_number"
  [[ "${head_oid:0:${#commit}}" == "$commit" ]] \
    || die "Commit ${commit} does not match the current staging commit ${head_oid}."

  local body updated_body current_head current_body
  body="$(gh pr view "$pull_request_number" --repo "$repository" --json body --template '{{.body}}' && printf '\034')" \
    || die "Could not read the description of PR #${pull_request_number}."
  body="${body%$'\034'}"
  updated_body="$(
    # The Python program is passed literally; its backticks are Markdown.
    # shellcheck disable=SC2016
    printf '%s' "$body" | "$python" -c '
import re
import sys

body = sys.stdin.buffer.read().decode("utf-8")
lines = body.splitlines(keepends=True)
headings = []
fence = None
in_comment = False
for index, line in enumerate(lines):
    content = line.rstrip("\r\n")
    marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)\Z", content)
    if fence:
        if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
            fence = None
        continue
    if marker and not in_comment:
        fence = marker[1]
        continue
    visible = ""
    while content:
        if in_comment:
            _, delimiter, content = content.partition("-->")
            if not delimiter:
                break
            in_comment = False
        else:
            before, delimiter, content = content.partition("<!--")
            visible += before
            if not delimiter:
                break
            in_comment = True
    content = visible
    heading = re.match(r"^ {0,3}(#{1,2})[ \t]+(.+?)[ \t]*\Z", content)
    if heading:
        title = re.sub(r"[ \t]+#+[ \t]*\Z", "", heading[2]).strip()
        headings.append((index, heading[1], title))

matches = [(index, level) for index, level, title in headings if level == "##" and title == "Validation"]
if len(matches) != 1:
    sys.exit("PR description must contain exactly one ## Validation heading.")
start = matches[0][0]
end = next((index for index, _, _ in headings if index > start), len(lines))
newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
header = lines[start] if lines[start].endswith("\n") else lines[start] + newline
section = header + newline + f"- Staging commit: `{sys.argv[1]}`" + newline
section += "".join(f"- {result}{newline}" for result in sys.argv[2:])
if end < len(lines):
    section += newline
sys.stdout.buffer.write(("".join(lines[:start]) + section + "".join(lines[end:])).encode("utf-8"))
' "$head_oid" "${validation_lines[@]}" && printf '\034'
  )" || die "Could not prepare the Validation section of PR #${pull_request_number}."
  updated_body="${updated_body%$'\034'}"

  current_head="$(gh pr view "$pull_request_number" --repo "$repository" --json headRefOid --jq .headRefOid)" \
    || die "Could not recheck the staging commit of PR #${pull_request_number}."
  [[ "$current_head" == "$head_oid" ]] || die "The staging commit changed; test the new commit and try again."
  if [[ "$dry_run" == "true" ]]; then
    printf '%s\n' "$updated_body"
    return
  fi

  current_body="$(gh pr view "$pull_request_number" --repo "$repository" --json body --template '{{.body}}' && printf '\034')" \
    || die "Could not recheck the description of PR #${pull_request_number}."
  current_body="${current_body%$'\034'}"
  [[ "$current_body" == "$body" ]] || die "The PR description changed; review it and try again."
  printf '%s' "$updated_body" | gh pr edit "$pull_request_number" --repo "$repository" --body-file - \
    || die "Could not update the description of PR #${pull_request_number}."
  current_head="$(gh pr view "$pull_request_number" --repo "$repository" --json headRefOid --jq .headRefOid)" \
    || die "The description was updated, but the staging commit could not be rechecked."
  [[ "$current_head" == "$head_oid" ]] \
    || die "The description was updated for ${head_oid}, but staging changed; test and record the new commit."
  printf 'Recorded validation for staging commit %s in PR #%s. No checks were run.\n' "$head_oid" "$pull_request_number"
}

# Wait for the release that the merge started, then bring its commit back to dev.
release_and_back_merge() {
  local pull_request_number="$1"
  local next_step="then run: ${back_merge_script} dev"

  local merge_commit run_id=""
  merge_commit="$(gh pr view "$pull_request_number" --repo "$repository" --json mergeCommit --jq .mergeCommit.oid)" \
    || die "Could not read the merge commit. Check the Release workflow, ${next_step}"

  # The run can take a few seconds to appear after the merge.
  for _ in {1..12}; do
    run_id="$(gh run list --repo "$repository" --workflow release.yml --commit "$merge_commit" \
      --json databaseId --jq '.[0].databaseId // empty')" || run_id=""
    [[ -z "$run_id" ]] || break
    sleep 5
  done
  [[ -n "$run_id" ]] || die "No Release run found for the merge. Check GitHub, ${next_step}"

  printf 'Waiting for the Release workflow...\n'
  gh run watch "$run_id" --repo "$repository" --exit-status >/dev/null \
    || die "The Release run did not succeed. Fix it, ${next_step}"

  "$back_merge_script" dev
}

merge_promotion() {
  local pull_request_number="$1"
  read_promotion "$pull_request_number"
  [[ "$is_draft" == "false" ]] || die "Pull request #${pull_request_number} is still a draft. Run the publish command first."

  # A release needs a record of what was tested. It also catches a staging branch that moved afterwards.
  if [[ "$target_branch" == "main" ]]; then
    local body
    body="$(gh pr view "$pull_request_number" --repo "$repository" --json body --jq .body)" \
      || die "Could not read the description of PR #${pull_request_number}."
    [[ "$body" == *"${head_oid:0:7}"* ]] \
      || die "PR #${pull_request_number} does not name the staging commit ${head_oid:0:7}. Record what you tested in its Validation section. If staging has moved, first refresh the description: ${python} ${description_script} ${pull_request_number} --update-promotion"
  fi

  gh pr checks "$pull_request_number" --repo "$repository" || die "Checks have not passed on PR #${pull_request_number}."
  gh pr merge "$pull_request_number" --repo "$repository" --merge --match-head-commit "$head_oid" \
    || die "Could not merge PR #${pull_request_number}."
  printf 'Merged PR #%s into %s.\n' "$pull_request_number" "$target_branch"

  if [[ "$target_branch" == "main" ]]; then
    release_and_back_merge "$pull_request_number"
  fi
}

main() {
  if [[ $# -eq 0 || "$1" == "-h" || "$1" == "--help" ]]; then
    usage
    return 0
  fi

  case "$1" in
    staging) source_branch="dev" ;;
    main) source_branch="staging" ;;
    *)
      usage >&2
      die "Unknown target: $1"
      ;;
  esac
  target_branch="$1"
  shift

  if [[ $# -eq 0 || "$1" == "-h" || "$1" == "--help" ]]; then
    usage
    return 0
  fi

  case "$1" in
    prepare)
      [[ $# -eq 1 ]] || die "The prepare command takes no arguments."
      prepare_promotion
      ;;
    publish | merge)
      [[ $# -eq 2 ]] || die "Usage: ${cli_path} ${target_branch} $1 <pull-request-number>"
      "$1_promotion" "$2"
      ;;
    record-validation)
      [[ $# -ge 2 ]] || die "Usage: ${cli_path} main record-validation <pull-request-number> --commit <sha> --validation <text>"
      shift
      record_validation_promotion "$@"
      ;;
    *)
      usage >&2
      die "Unknown command: $1"
      ;;
  esac
}

main "$@"
