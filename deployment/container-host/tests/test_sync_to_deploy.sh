#!/usr/bin/env bash
# Regression test for where deployment/container-host/deploy/sync-to-deploy puts
# the data provider registry, and for when it refuses to change it.
#
# The test runs the real script and the real rsync against a temporary home
# directory. It replaces `sudo`, `getent`, `ssh` and `systemctl` with small fakes
# on PATH, so it needs no root access, no deployment user and no remote host. It
# checks, for a local and a remote target, that:
#   - the registry goes to container-data/shared/data-providers, without files that
#     are not in the repository, and not to container/resources;
#   - nothing else in the data directory changes;
#   - --dry-run changes nothing;
#   - another --remote-dir leaves the registry alone unless --data-dir is given;
#   - a missing shared directory gives a warning and is not created;
#   - removing a provider or schema that a project uses is refused before anything
#     changes, unless --force is given, while renaming a provider file is allowed.
#   - target models are copied only when the check in the container accepts them.
# It also checks that an unknown option is refused.
#
# Usage: bash deployment/container-host/tests/test_sync_to_deploy.sh
set -euo pipefail

g_test_dir="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
g_sync="$g_test_dir/../deploy/sync-to-deploy"
g_source="$(CDPATH='' cd -- "$g_test_dir/../../container/resources/data-providers" && pwd)"

g_models="$(CDPATH='' cd -- "$g_test_dir/../../../resources/target_models" && pwd)"

g_failures=0

# Runs a command and reports the label as passed or failed from its exit status.
check() {
  local label="$1"
  shift
  if "$@"; then
    printf 'ok: %s\n' "$label"
  else
    printf 'FAIL: %s\n' "$label" >&2
    g_failures=$((g_failures + 1))
  fi
}

absent() { [[ ! -e "$1" ]]; }
same_tree() { diff -r "$1" "$2" >/dev/null; }
output_has() { grep -Fq -- "$1" "$g_tmp/output"; }
# Compares the model names in a tar archive with the models in the repository.
same_models() { diff <(tar -tf "$1" | sort) <(cd "$g_models" && printf '%s\n' *.yml | sort) >/dev/null; }
lacks_output() { ! output_has "$1"; }

g_tmp="$(mktemp -d)"
trap 'rm -rf "$g_tmp"' EXIT
g_home="$g_tmp/home"
g_bin="$g_tmp/bin"
mkdir -p "$g_bin"

# Drops sudo's own options, skips ownership changes, and runs the command.
cat > "$g_bin/sudo" <<'FAKE'
#!/usr/bin/env bash
while [[ "${1:-}" == -* ]]; do
  if [[ "$1" == "-u" ]]; then shift 2; else shift; fi
done
case "$1" in
chown) exit 0 ;;
install)
  args=()
  while [[ $# -gt 0 ]]; do
    case "$1" in -o | -g) shift 2 ;; *) args+=("$1"); shift ;; esac
  done
  exec /usr/bin/install "${args[@]:1}"
  ;;
esac
exec "$@"
FAKE

# Runs the remote command locally. Accepts `user@host CMD` and `-l user host CMD`.
cat > "$g_bin/ssh" <<'FAKE'
#!/usr/bin/env bash
if [[ "$1" == "-l" ]]; then shift 2; fi
shift
exec bash -c "$*"
FAKE

cat > "$g_bin/getent" <<FAKE
#!/usr/bin/env bash
echo "deploy:x:1:1::$g_home:/bin/bash"
FAKE
# Records the arguments and the models it receives, and exits with the status that the
# test wrote to podman-status.
cat > "$g_bin/podman" <<FAKE
#!/usr/bin/env bash
echo "\$*" > "$g_tmp/podman-args"
cat > "$g_tmp/podman-input"
status="\$(cat "$g_tmp/podman-status")"
if [[ "\$status" == 3 ]]; then echo "  - model: reason from the container"; fi
exit "\$status"
FAKE
echo 0 > "$g_tmp/podman-status"
printf '#!/usr/bin/env bash\nexit 0\n' > "$g_bin/systemctl"
# The remote branch looks up the numeric ID of the deployment user.
printf '#!/usr/bin/env bash\necho 1\n' > "$g_bin/id"
chmod +x "$g_bin"/*

# Creates a home with an old registry in both places and one unrelated shared file.
reset_home() {
  rm -rf "$g_home"
  mkdir -p "$g_home/container/resources/data-providers" "$g_home/container-data/shared/data-providers" \
    "$g_home/container-data/shared/data-sources"
  echo "code: old" > "$g_home/container/resources/data-providers/old.yml"
  echo "code: old" > "$g_home/container-data/shared/data-providers/old.yml"
  echo "keep" > "$g_home/container-data/shared/data-sources/source.yml"
}

# Runs bash with a fixed environment. A BASH_ENV file of the caller could reset
# PATH and put the real sudo and ssh back in front of the fakes.
fake_bash() {
  env -i HOME="$g_home" USER=tester PATH="$g_bin:/usr/bin:/bin" bash "$@"
}

# Stop before running the script if it would find the real commands.
for g_command in sudo ssh getent systemctl id podman; do
  if [[ "$(fake_bash -c "command -v $g_command")" != "$g_bin/$g_command" ]]; then
    echo "error: the fake '$g_command' is not used; not running sync-to-deploy." >&2
    exit 1
  fi
done

# Writes a project that uses provider code $2 and schema $3.
add_project() {
  mkdir -p "$g_home/container-data/projects/$1"
  printf 'metadata:\n  data_provider_code: %s\n  provider_schema: %s\n' "$2" "$3" \
    > "$g_home/container-data/projects/$1/shapeshifter.yml"
}

# Writes a provider file $1 with code $2 and schema $3 to the registry in use.
add_provider() {
  printf 'code: %s\nname: Test\nschemas:\n  - provider_schema: %s\n    scope_name: provider://%s/%s\n' "$2" "$3" "$2" "$3" \
    > "$g_registry/$1"
}

# Runs a sync that must be refused and must leave the home directory unchanged.
check_refused() {
  local label="$1"
  shift
  rm -rf "$g_tmp/before"
  cp -a "$g_home" "$g_tmp/before"
  if fake_bash "$g_sync" deploy "$@" > "$g_tmp/output" 2>&1; then
    check "$label: refused" false
  else
    check "$label: refused" true
  fi
  check "$label: nothing is changed" same_tree "$g_tmp/before" "$g_home"
}

run_sync() {
  if ! fake_bash "$g_sync" deploy "$@" > "$g_tmp/output" 2>&1; then
    printf 'FAIL: sync-to-deploy %s failed:\n' "$*" >&2
    cat "$g_tmp/output" >&2
    g_failures=$((g_failures + 1))
  fi
}

for g_mode in local remote; do
  g_host=()
  if [[ "$g_mode" == remote ]]; then g_host=(--deploy-host example.invalid --deploy-ssh-user admin); fi
  g_registry="$g_home/container-data/shared/data-providers"

  reset_home
  rm -rf "$g_tmp/before"
  cp -a "$g_home" "$g_tmp/before"
  run_sync "${g_host[@]}" --dry-run
  check "$g_mode: dry run changes nothing" same_tree "$g_tmp/before" "$g_home"
  check "$g_mode: dry run lists the registry file to delete" output_has "*deleting   old.yml"
  rm -rf "$g_tmp/before"

  run_sync "${g_host[@]}"
  check "$g_mode: registry equals the repository" same_tree "$g_source" "$g_registry"
  check "$g_mode: old copy is removed from container/" absent "$g_home/container/resources/data-providers"
  check "$g_mode: rest of the tree is synchronized" test -f "$g_home/container/podman-compose.yml"
  check "$g_mode: other shared data is kept" test -f "$g_home/container-data/shared/data-sources/source.yml"

  reset_home
  run_sync "${g_host[@]}" --remote-dir container-dev
  check "$g_mode: another --remote-dir leaves the registry alone" test -f "$g_registry/old.yml"
  check "$g_mode: another --remote-dir gets the tree" test -f "$g_home/container-dev/podman-compose.yml"

  reset_home
  add_provider old.yml gone bones/old
  add_project "group/my project" gone bones/old
  add_project other swedigarch archeobotany/arbodat-pilot
  check_refused "$g_mode: provider in use" "${g_host[@]}"
  check "$g_mode: provider in use: project is listed" output_has "project group/my project uses gone / bones/old"
  check "$g_mode: provider in use: other projects are not listed" lacks_output "project other"
  run_sync "${g_host[@]}" --dry-run
  check "$g_mode: dry run says the sync will be refused" output_has "this command will be refused"
  run_sync "${g_host[@]}" --force
  check "$g_mode: --force synchronizes the registry" same_tree "$g_source" "$g_registry"
  check "$g_mode: --force still lists the project" output_has "project group/my project uses gone"
  check "$g_mode: --force keeps the project" test -f "$g_home/container-data/projects/group/my project/shapeshifter.yml"

  reset_home
  add_provider old.yml swedigarch bones/removed
  add_project p1 swedigarch bones/removed
  check_refused "$g_mode: schema in use" "${g_host[@]}"

  reset_home
  add_provider Renamed.yml strucke radiocarbon/strucke-pilot
  rm "$g_registry/old.yml"
  add_project p1 strucke radiocarbon/strucke-pilot
  run_sync "${g_host[@]}"
  check "$g_mode: renaming a provider file in use is allowed" same_tree "$g_source" "$g_registry"

  reset_home
  add_provider old.yml gone bones/old
  add_project broken gone bones/old
  echo "a: [" > "$g_home/container-data/projects/broken/shapeshifter.yml"
  check_refused "$g_mode: unreadable project" "${g_host[@]}"

  reset_home
  g_host_models="$g_home/container-data/shared/target-models"
  mkdir -p "$g_host_models" "$g_home/config"
  cp "$g_models"/*.yml "$g_host_models/"
  echo "custom: true" > "$g_host_models/custom.yml"
  echo "CONTAINER_NAME=my-container" > "$g_home/config/deployment.env"
  rm -f "$g_tmp/podman-args"
  run_sync "${g_host[@]}"
  check "$g_mode: equal target models need no check in the container" absent "$g_tmp/podman-args"
  echo "# changed on the host" >> "$g_host_models/sead_standard_model.yml"
  rm "$g_host_models/sead_taxa_tree_model.yml"
  rm -rf "$g_tmp/before"
  cp -a "$g_host_models" "$g_tmp/before"

  echo 3 > "$g_tmp/podman-status"
  run_sync "${g_host[@]}"
  check "$g_mode: unreadable target models are not copied" same_tree "$g_tmp/before" "$g_host_models"
  check "$g_mode: unreadable target models: the reason is shown" output_has "reason from the container"
  check "$g_mode: the model check uses the configured container" grep -q '^exec -i my-container python -c' "$g_tmp/podman-args"
  check "$g_mode: the model check receives the models" same_models "$g_tmp/podman-input"

  echo 125 > "$g_tmp/podman-status"
  run_sync "${g_host[@]}"
  check "$g_mode: target models are not copied without a container" same_tree "$g_tmp/before" "$g_host_models"
  check "$g_mode: no container gives a warning" output_has "Is the container running?"

  echo 0 > "$g_tmp/podman-status"
  run_sync "${g_host[@]}" --dry-run
  check "$g_mode: dry run does not copy target models" same_tree "$g_tmp/before" "$g_host_models"
  check "$g_mode: dry run lists the target models" output_has "sead_standard_model.yml"
  run_sync "${g_host[@]}"
  check "$g_mode: readable target model is updated" cmp -s "$g_models/sead_standard_model.yml" "$g_host_models/sead_standard_model.yml"
  check "$g_mode: readable target model is added" cmp -s "$g_models/sead_taxa_tree_model.yml" "$g_host_models/sead_taxa_tree_model.yml"
  check "$g_mode: target model only on the host is kept" test -f "$g_host_models/custom.yml"
  check "$g_mode: only model files are copied" absent "$g_host_models/README.md"

  reset_home
  mkdir -p "$g_home/dev-data/shared"
  run_sync "${g_host[@]}" --remote-dir container-dev --data-dir dev-data
  check "$g_mode: relative --data-dir receives the registry" same_tree "$g_source" "$g_home/dev-data/shared/data-providers"

  mkdir -p "$g_tmp/abs-$g_mode/shared"
  run_sync "${g_host[@]}" --data-dir "$g_tmp/abs-$g_mode"
  check "$g_mode: absolute --data-dir receives the registry" same_tree "$g_source" "$g_tmp/abs-$g_mode/shared/data-providers"

  rm -rf "$g_home/container-data"
  run_sync "${g_host[@]}"
  check "$g_mode: missing shared directory gives a warning" output_has "warning: data provider registry not synchronized"
  check "$g_mode: missing shared directory is not created" absent "$g_home/container-data"
done

# Runs the check that the container runs, with the application code of this checkout.
g_repo="$(CDPATH='' cd -- "$g_test_dir/../../.." && pwd)"
check_models() {
  tar -C "$1" -chf - . | (cd "$g_repo" && PYTHONPATH="$g_repo" .venv/bin/python -c "$(<deployment/container-host/deploy/check_target_models.py)") \
    > "$g_tmp/output" 2>/dev/null
}
if [[ -x "$g_repo/.venv/bin/python" ]]; then
  mkdir "$g_tmp/models"
  cp "$g_models"/*.yml "$g_tmp/models/"
  check "model check accepts the models in the repository" check_models "$g_tmp/models"
  echo "unknown_field: 1" >> "$g_tmp/models/sead_taxa_tree_model.yml"
  g_status=0
  check_models "$g_tmp/models" || g_status=$?
  check "model check rejects an unknown field" test "$g_status" = 3
  check "model check names the field" output_has "unknown_field"
else
  echo "skipped: check_target_models.py needs the project environment (.venv)"
fi

reset_home
check_refused "unknown option" --dryrun

if (( g_failures )); then
  printf '%d check(s) failed.\n' "$g_failures" >&2
  exit 1
fi
echo "All sync-to-deploy checks passed."
