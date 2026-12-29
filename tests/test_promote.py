"""Tests for scripts/workflow/promote.sh. The GitHub CLI and the scripts it calls are replaced by stand-ins.

Shape Shifter and SEAD Authority Service keep identical copies of this file.
"""

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
# A made-up name: the script reads the repository from the origin remote.
REPOSITORY = "example-org/example-repo"
ORIGIN_URL = f"git@github.com:{REPOSITORY}"
STAGING_HEAD = "abc1234def5678abc1234def5678abc1234def56"
SCRIPT = "scripts/workflow/promote.sh"
# Scripts it calls, which have their own tests. Each stand-in records how it was called.
STUBS = {
    "scripts/ci/verify_promotion_provenance.sh": "provenance",
    "scripts/workflow/merge_main_back.sh": "back-merge",
    "scripts/workflow/update_pr_descriptions.py": "unused",
    ".venv/bin/python": "description",
}

FAKE_GH = """
import json, os, sys
from pathlib import Path

state = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text(encoding="utf-8"))
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a", encoding="utf-8") as log:
    log.write("gh " + " ".join(args) + "\\n")


def option(name):
    return args[args.index(name) + 1]


if args[:2] == ["auth", "token"]:
    print("test-token")
elif args[:2] == ["repo", "view"]:
    print(state["repository"])
elif args[:2] == ["pr", "create"]:
    print(f"https://github.com/{state['repository']}/pull/7")
elif args[:2] == ["pr", "view"] and "state" in option("--json"):
    print("\\t".join(["OPEN", state["base"], state["head"], state["draft"], state["head_oid"]]))
elif args[:2] == ["pr", "view"] and option("--json") == "body":
    print(state["body"])
elif args[:2] == ["pr", "view"] and option("--json") == "mergeCommit":
    print("merge-commit-oid")
elif args[:2] == ["pr", "checks"]:
    sys.exit(state["checks_exit"])
elif args[:2] == ["run", "list"]:
    print("4242")
elif args[:2] == ["run", "watch"]:
    sys.exit(state["release_exit"])
"""


@dataclass
class Sandbox:
    """A clone holding the promotion script, with a record of every command it ran."""

    work: Path
    state_path: Path
    log: Path
    env: dict[str, str]

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        command = ["bash", str(self.work / SCRIPT), *args]
        return subprocess.run(command, cwd=self.work, env=self.env, capture_output=True, text=True, check=False)

    def pull_request(self, **values: Any) -> None:
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.state_path.write_text(json.dumps(state | values), encoding="utf-8")

    def calls(self, prefix: str) -> list[str]:
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        return [line for line in lines if line.startswith(prefix)]


def _executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture(name="sandbox")
def sandbox_fixture(tmp_path: Path) -> Sandbox:
    origin, work, log = tmp_path / "origin.git", tmp_path / "work", tmp_path / "calls.log"
    _executable(tmp_path / "bin/gh", f"#!{sys.executable}\n{FAKE_GH}")
    _executable(tmp_path / "bin/sleep", "#!/bin/sh\nexit 0\n")
    config = tmp_path / "gitconfig"
    config.write_text(f'[user]\nname = Test\nemail = t@example.org\n[url "{origin}"]\ninsteadOf = {ORIGIN_URL}\n', encoding="utf-8")
    state_path = tmp_path / "gh.json"
    state = {"base": "main", "head": "staging", "draft": "false", "head_oid": STAGING_HEAD, "checks_exit": 0, "release_exit": 0}
    state["repository"] = REPOSITORY
    state_path.write_text(json.dumps(state | {"body": "Tested staging at abc1234."}), encoding="utf-8")
    # BASH_ENV can reset PATH, which would bypass the stand-ins. Without a token or configuration, a real
    # `gh` cannot sign in.
    inherited = {name: value for name, value in os.environ.items() if name not in {"BASH_ENV", "GH_TOKEN", "GITHUB_TOKEN"}}
    env = inherited | {
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GH_CONFIG_DIR": str(tmp_path / "gh-config"),
        "GIT_CONFIG_GLOBAL": str(config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "FAKE_GH_STATE": str(state_path),
        "CALL_LOG": str(log),
    }

    def git(*args: str) -> None:
        subprocess.run(["git", *args], env=env, check=True, capture_output=True)

    git("init", "--quiet", "--bare", "--initial-branch=main", str(origin))
    git("clone", "--quiet", ORIGIN_URL, str(work))
    git("-C", str(work), "commit", "--quiet", "--allow-empty", "-m", "initial")
    git("-C", str(work), "push", "--quiet", "origin", "HEAD:main", "HEAD:dev", "HEAD:staging")
    (work / SCRIPT).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO_ROOT / SCRIPT, work / SCRIPT)
    for stub, name in STUBS.items():
        _executable(work / stub, f'#!/bin/sh\necho "{name} $*" >> "$CALL_LOG"\n')
    return Sandbox(work, state_path, log, env)


@pytest.mark.parametrize(
    ("target", "source", "bases"),
    [("staging", "dev", "--base origin/staging --base origin/main"), ("main", "staging", "--base origin/main")],
)
def test_prepare_uses_the_route_for_the_target(sandbox: Sandbox, target: str, source: str, bases: str) -> None:
    result = sandbox.run(target, "prepare")

    assert result.returncode == 0, result.stderr
    assert sandbox.calls("provenance") == [f"provenance {bases} --head origin/{source}"]
    assert f"--draft --base {target} --head {source}" in sandbox.calls("gh pr create")[0]
    assert sandbox.calls("description")[0].endswith("7 --update-promotion")


def test_merge_into_main_waits_for_the_release_then_merges_back_into_dev(sandbox: Sandbox) -> None:
    result = sandbox.run("main", "merge", "7")

    assert result.returncode == 0, result.stderr
    assert f"--merge --match-head-commit {STAGING_HEAD}" in sandbox.calls("gh pr merge")[0]
    assert sandbox.calls("gh run list")[0].split("--commit ")[1].startswith("merge-commit-oid")
    ordered = [line.split()[:3] for line in sandbox.calls("") if line.startswith(("gh pr merge", "gh run watch", "back-merge"))]
    assert ordered == [["gh", "pr", "merge"], ["gh", "run", "watch"], ["back-merge", "dev"]]


def test_merge_into_staging_does_not_merge_back(sandbox: Sandbox) -> None:
    sandbox.pull_request(base="staging", head="dev", body="Not tested.")

    result = sandbox.run("staging", "merge", "7")

    assert result.returncode == 0, result.stderr
    assert len(sandbox.calls("gh pr merge")) == 1
    assert not sandbox.calls("back-merge")


def test_failed_release_is_not_merged_back(sandbox: Sandbox) -> None:
    sandbox.pull_request(release_exit=1)

    result = sandbox.run("main", "merge", "7")

    assert result.returncode != 0
    assert "merge_main_back.sh dev" in result.stderr
    assert not sandbox.calls("back-merge")


@pytest.mark.parametrize(
    "problem",
    [
        {"body": "Tested staging at 9999999."},
        {"checks_exit": 1},
        {"draft": "true"},
        {"base": "staging", "head": "dev"},
        {"repository": "someone/fork"},
    ],
    ids=["staging commit not named", "checks failed", "still a draft", "other route", "gh uses another repository"],
)
def test_merge_into_main_is_refused(sandbox: Sandbox, problem: dict[str, Any]) -> None:
    sandbox.pull_request(**problem)

    result = sandbox.run("main", "merge", "7")

    assert result.returncode != 0
    assert not sandbox.calls("gh pr merge")
