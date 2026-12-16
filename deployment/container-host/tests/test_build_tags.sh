#!/usr/bin/env bash
# Regression test for the image tags that deployment/container/scripts/build.sh
# gives to a GitHub build.
#
# The test replaces `podman` and `git` with small fakes on PATH, so nothing is
# built or downloaded. The fake `podman` records the arguments of `podman build`,
# and the test reads the `-t` values from that record. It checks that:
#   - a release ref such as v2.11.0 is always tagged with its own version, even
#     when IMAGE_NAME names a different tag, so a later build under that tag does
#     not leave the release image without a name;
#   - the tag from IMAGE_NAME stays on the image, so `make up` still starts it;
#   - a branch ref keeps its existing tags and gets no version tag.
#
# Usage: bash deployment/container-host/tests/test_build_tags.sh
set -euo pipefail

g_test_dir="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
g_container_dir="$(CDPATH='' cd -- "$g_test_dir/../../../deployment/container" && pwd)"

g_failures=0
g_last_tags=""

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  g_failures=$((g_failures + 1))
}

pass() {
  printf 'ok: %s\n' "$*"
}

assert_has_tag() {
  local tag="$1" label="$2"
  if printf '%s\n' "$g_last_tags" | grep -Fxq -- "$tag"; then
    pass "$label"
  else
    fail "$label: tag '$tag' not found in: $(printf '%s' "$g_last_tags" | tr '\n' ' ')"
  fi
}

assert_lacks_tag() {
  local tag="$1" label="$2"
  if printf '%s\n' "$g_last_tags" | grep -Fxq -- "$tag"; then
    fail "$label: tag '$tag' should not be present in: $(printf '%s' "$g_last_tags" | tr '\n' ' ')"
  else
    pass "$label"
  fi
}

assert_tag_count() {
  local tag="$1" expected="$2" label="$3" actual
  actual="$(printf '%s\n' "$g_last_tags" | grep -Fxc -- "$tag" || true)"
  if [[ "$actual" == "$expected" ]]; then
    pass "$label"
  else
    fail "$label: expected '$tag' $expected time(s), found $actual"
  fi
}

g_tmp="$(mktemp -d)"
cleanup() { rm -rf "$g_tmp"; }
trap cleanup EXIT

g_home="$g_tmp/home"
g_bin="$g_tmp/bin"
g_record="$g_tmp/podman-build-args"
mkdir -p "$g_home/config" "$g_bin"

# `git ls-remote` answers with one commit for every ref, so a release tag and the
# main branch point at the same commit, as they do right after a release.
cat > "$g_bin/git" <<'EOF'
#!/usr/bin/env bash
if [ "${1:-}" = "ls-remote" ]; then
  printf '%s\trefs/mock\n' "4f4ab9f0c98dbe1837d513f3ed821345ce8386ec"
  exit 0
fi
exit 0
EOF

# `podman build` writes its arguments, one per line, to the record file. Other
# podman commands (image inspect) print nothing.
cat > "$g_bin/podman" <<'EOF'
#!/usr/bin/env bash
if [ "${1:-}" = "build" ]; then
  printf '%s\n' "$@" > "$PODMAN_RECORD"
fi
exit 0
EOF
chmod +x "$g_bin/git" "$g_bin/podman"

# Runs build.sh for a GitHub build and stores the image tags it passed to
# `podman build` in g_last_tags. $1 is the git ref, $2 is IMAGE_NAME (may be empty).
run_build() {
  local ref="$1" image="$2"
  rm -f "$g_record"
  (
    cd "$g_tmp"
    env -i HOME="$g_home" PATH="$g_bin:/usr/bin:/bin" PODMAN_RECORD="$g_record" \
      CONFIG_DIR="$g_home/config" GIT_REF="$ref" GIT_REPO="https://example.invalid/repo.git" \
      ${image:+IMAGE_NAME="$image"} \
      bash "$g_container_dir/scripts/build.sh" --git-ref "$ref" > "$g_tmp/build.log" 2>&1
  ) || { fail "build.sh failed for ref '$ref' and image '$image': $(tail -5 "$g_tmp/build.log")"; g_last_tags=""; return 0; }
  g_last_tags="$(awk '$0 == "-t" { getline; print }' "$g_record")"
}

# --- A release ref with a custom IMAGE_NAME tag (the reported case) -------------

run_build "v2.11.0" "shape-shifter:staging"
assert_has_tag "shape-shifter:staging" "release build keeps the IMAGE_NAME tag"
assert_has_tag "shape-shifter:v2.11.0" "release build is also tagged with its version"
assert_has_tag "shape-shifter:latest" "release equal to main still gets the latest tag"

# --- A release ref when IMAGE_NAME is not set (the template's placeholder tag) ---

run_build "v2.11.0" ""
assert_has_tag "shape-shifter:v2.11.0" "release build with the template IMAGE_NAME is tagged with its version"
assert_tag_count "shape-shifter:v2.11.0" 1 "the version tag is added once"

# --- A release ref when IMAGE_NAME already names the version ---------------------

run_build "v2.11.0" "shape-shifter:v2.11.0"
assert_tag_count "shape-shifter:v2.11.0" 1 "the version tag is not repeated when IMAGE_NAME already has it"

# --- A branch ref -----------------------------------------------------------------

run_build "dev" "shape-shifter:staging"
assert_has_tag "shape-shifter:staging" "branch build keeps the IMAGE_NAME tag"
assert_lacks_tag "shape-shifter:dev" "branch build is not given a version tag"

if [[ "$g_failures" -gt 0 ]]; then
  printf '%s check(s) failed\n' "$g_failures" >&2
  exit 1
fi
printf 'all build tag checks passed\n'
