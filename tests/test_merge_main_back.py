"""Tests for scripts/workflow/merge_main_back.sh. Each test uses its own Git remote and a stand-in `gh` command.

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
SCRIPT: Path = REPO_ROOT / "scripts/workflow/merge_main_back.sh"
GUARD: Path = REPO_ROOT / "scripts/ci/verify_promotion_provenance.sh"
# A made-up name: the script reads the repository from the origin remote.
REPOSITORY = "example-org/example-repo"
ORIGIN_URL = f"git@github.com:{REPOSITORY}"
PR_URL = f"https://github.com/{REPOSITORY}/pull"

INITIAL = {
    "pyproject.toml": 'version = "2.3.0"\n',
    "CHANGELOG.md": "# 2.3.0\n",
    "backend/app/__init__.py": '__version__ = "2.3.0"\n',
    "app.py": "VALUE = 1\n",
}
RELEASE = {
    "pyproject.toml": 'version = "2.4.0"\n',
    "CHANGELOG.md": "# 2.4.0\n\n# 2.3.0\n",
    "backend/app/__init__.py": '__version__ = "2.4.0"\n',
    "docs/whats-new/v2.4.0.md": "# What's New in v2.4.0\n",
}

# Answers the `gh` calls the script makes. `pr merge` merges in the test remote the way GitHub does.
FAKE_GH = """
import json, os, subprocess, sys
from pathlib import Path

state_path = Path(os.environ["FAKE_GH_STATE"])
state = json.loads(state_path.read_text(encoding="utf-8"))
args = sys.argv[1:]


def option(name):
    return args[args.index(name) + 1]


def git(*git_args):
    command = ["git", "--git-dir", state["origin"], *git_args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


if args[0] == "api":
    # The pull request of a merge-back commit is the merge-back itself.
    print("staging")
elif args[:2] == ["repo", "view"]:
    print(state["repository"])
elif args[:2] == ["pr", "list"]:
    print(state["open_pr_url"])
elif args[:2] == ["pr", "create"]:
    number = len(state["pull_requests"]) + 1
    pull = {"number": number, "base": option("--base"), "head": option("--head"), "title": option("--title")}
    state["pull_requests"].append(pull | {"body": sys.stdin.read(), "merged": False})
    print(f"https://github.com/{state['repository']}/pull/{number}")
elif args[:2] == ["pr", "view"]:
    counts = state.get("check_counts") or []
    if counts:
        count = counts.pop(0)
        state["check_counts"] = counts
        print(count)
    else:
        print(state["check_count"])
elif args[:2] == ["pr", "checks"]:
    sys.exit(state["checks_exit"])
elif args[:2] == ["pr", "merge"]:
    pull = state["pull_requests"][int(args[2]) - 1]
    head = git("rev-parse", pull["head"])
    if head != option("--match-head-commit"):
        sys.exit("head moved")
    base = git("rev-parse", pull["base"])
    message = f"Merge pull request #{pull['number']} from example-org/{pull['head']}"
    merge = git("commit-tree", head + "^{tree}", "-p", base, "-p", head, "-m", message)
    git("update-ref", "refs/heads/" + pull["base"], merge)
    if "--delete-branch" in args:
        git("update-ref", "-d", "refs/heads/" + pull["head"])
    pull |= {"base_sha": base, "head_sha": head}
    pull["merged"] = True
state_path.write_text(json.dumps(state))
"""


@dataclass
class Repo:
    """A clone, its bare remote and the state of the stand-in `gh` command."""

    work: Path
    origin: Path
    state_path: Path
    env: dict[str, str]

    def git(self, *args: str) -> str:
        command = ["git", "-C", str(self.work), *args]
        return subprocess.run(command, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def origin_git(self, *args: str) -> str:
        command = ["git", "--git-dir", str(self.origin), *args]
        return subprocess.run(command, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, branch: str, files: dict[str, str]) -> None:
        """Commit the files on a branch, push it and return to the branch that was checked out."""
        previous = self.git("branch", "--show-current")
        self.git("checkout", "--quiet", branch)
        for name, content in files.items():
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text(content, encoding="utf-8")
            self.git("add", name)
        self.git("commit", "--quiet", "-m", f"change on {branch}")
        self.git("push", "--quiet", "origin", branch)
        self.git("checkout", "--quiet", previous)

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        script = self.work / "scripts/workflow/merge_main_back.sh"
        script.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(SCRIPT, script)
        return subprocess.run(["bash", str(script), *args], cwd=self.work, env=self.env, capture_output=True, text=True, check=False)

    def state(self) -> dict[str, Any]:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def set_state(self, **values: Any) -> None:
        self.state_path.write_text(json.dumps(self.state() | values), encoding="utf-8")

    def refs(self) -> str:
        return self.origin_git("for-each-ref", "--format=%(refname) %(objectname)")

    def contains_main(self, branch: str) -> bool:
        return self.origin_git("rev-list", "--count", f"{branch}..main") == "0"


@pytest.fixture(name="repo")
def repo_fixture(tmp_path: Path) -> Repo:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}", encoding="utf-8")
    # The script pauses so GitHub can register checks; the stand-in has nothing to wait for.
    (bin_dir / "sleep").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    for command in bin_dir.iterdir():
        command.chmod(0o755)

    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    config = tmp_path / "gitconfig"
    config.write_text(f'[user]\nname = Test\nemail = test@example.org\n[url "{origin}"]\ninsteadOf = {ORIGIN_URL}\n', encoding="utf-8")
    state_path = tmp_path / "gh.json"
    state = {"origin": str(origin), "repository": REPOSITORY, "pull_requests": [], "open_pr_url": "", "check_count": 0, "checks_exit": 0}
    state_path.write_text(json.dumps(state), encoding="utf-8")
    # BASH_ENV can reset PATH, which would bypass the stand-in. Without a token or configuration, a real
    # `gh` cannot sign in, so no test can change a repository on GitHub.
    inherited = {name: value for name, value in os.environ.items() if name not in {"BASH_ENV", "GH_TOKEN", "GITHUB_TOKEN"}}
    env = inherited | {
        "GH_CONFIG_DIR": str(tmp_path / "gh-config"),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GIT_CONFIG_GLOBAL": str(config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "FAKE_GH_STATE": str(state_path),
    }

    subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", str(origin)], env=env, check=True)
    subprocess.run(["git", "clone", "--quiet", ORIGIN_URL, str(work)], env=env, check=True, capture_output=True)
    repo = Repo(work, origin, state_path, env)
    repo.git("checkout", "--quiet", "-b", "main")
    for name, content in INITIAL.items():
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(content, encoding="utf-8")
    repo.git("add", ".")
    repo.git("commit", "--quiet", "-m", "initial")
    repo.git("branch", "dev")
    repo.git("branch", "staging")
    repo.git("push", "--quiet", "origin", "main", "dev", "staging")
    # Leave neither target branch checked out.
    repo.git("checkout", "--quiet", "-b", "scratch")
    return repo


def test_merges_main_into_staging_and_dev_through_pull_requests(repo: Repo) -> None:
    repo.commit("main", RELEASE)

    result = repo.run()

    assert result.returncode == 0, result.stderr
    pulls = repo.state()["pull_requests"]
    assert [(pull["base"], pull["head"], pull["title"], pull["merged"]) for pull in pulls] == [
        ("staging", "chore/merge-main-back-into-staging-v2.4.0", "chore: merge main back into staging", True),
        ("dev", "chore/merge-main-back-into-dev-v2.4.0", "chore: merge main back into dev", True),
    ]
    assert "v2.4.0" in pulls[0]["body"]
    assert "- `CHANGELOG.md`" in pulls[0]["body"]
    for branch in ("staging", "dev"):
        assert repo.contains_main(branch)
        assert repo.git("rev-parse", branch) == repo.origin_git("rev-parse", branch)
    assert "merge-main-back" not in repo.refs()
    assert "refs/heads/main " in repo.refs()


def test_staging_merge_back_passes_the_promotion_guard(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    assert repo.run("staging").returncode == 0
    pull = repo.state()["pull_requests"][0]
    env = repo.env | {"GITHUB_REPOSITORY": REPOSITORY}

    def guard(base: str, head: str) -> subprocess.CompletedProcess[str]:
        # The arguments promotion-guard.yml passes: the base branch, main and the head.
        command = ["bash", str(GUARD), "--base", base, "--base", "origin/main", "--head", head]
        return subprocess.run(command, cwd=repo.work, env=env, capture_output=True, text=True, check=False)

    merge_back = guard(pull["base_sha"], pull["head_sha"])
    next_promotion = guard("origin/main", "origin/staging")

    assert merge_back.returncode == 0, merge_back.stdout
    assert next_promotion.returncode == 0, next_promotion.stdout


def test_merges_only_the_named_branch(repo: Repo) -> None:
    repo.commit("main", RELEASE)

    result = repo.run("dev")

    assert result.returncode == 0, result.stderr
    assert [pull["base"] for pull in repo.state()["pull_requests"]] == ["dev"]
    assert not repo.contains_main("staging")


def test_skips_a_branch_that_already_contains_main(repo: Repo) -> None:
    result = repo.run()

    assert result.returncode == 0, result.stderr
    assert repo.state()["pull_requests"] == []
    assert "staging already contains main" in result.stdout
    assert "dev already contains main" in result.stdout


def test_skips_a_merge_that_would_change_no_files(repo: Repo) -> None:
    # A promotion without a release leaves only a merge commit on main.
    repo.git("checkout", "--quiet", "main")
    repo.git("commit", "--quiet", "--allow-empty", "-m", "Merge pull request #1 from humlab-sead/staging")
    repo.git("push", "--quiet", "origin", "main")
    repo.git("checkout", "--quiet", "scratch")

    result = repo.run()

    assert result.returncode == 0, result.stderr
    assert repo.state()["pull_requests"] == []


def test_stops_when_main_changes_files_the_release_does_not_commit(repo: Repo) -> None:
    repo.commit("main", RELEASE | {"app.py": "VALUE = 2\n"})
    before = repo.refs()

    result = repo.run()

    assert result.returncode != 0
    assert "app.py" in result.stderr
    assert repo.state()["pull_requests"] == []
    assert repo.refs() == before


def test_stops_on_a_merge_conflict(repo: Repo) -> None:
    repo.commit("dev", {"CHANGELOG.md": "# unreleased\n"})
    repo.commit("main", RELEASE)
    before = repo.refs()

    result = repo.run("dev")

    assert result.returncode != 0
    assert "conflict" in result.stderr.lower()
    assert repo.state()["pull_requests"] == []
    assert repo.refs() == before


def test_dry_run_changes_nothing(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    remote_refs = repo.refs()
    local_dev = repo.git("rev-parse", "dev")

    result = repo.run("--dry-run")

    assert result.returncode == 0, result.stderr
    assert repo.state()["pull_requests"] == []
    assert repo.refs() == remote_refs
    assert repo.git("rev-parse", "dev") == local_dev
    assert "CHANGELOG.md" in result.stdout


def test_leaves_the_pull_request_open_when_checks_fail(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    repo.set_state(check_count=1, checks_exit=1)

    result = repo.run("dev")

    assert result.returncode != 0
    assert f"{PR_URL}/1" in result.stderr
    assert repo.state()["pull_requests"][0]["merged"] is False
    assert not repo.contains_main("dev")
    assert "chore/merge-main-back-into-dev-v2.4.0" in repo.refs()


def test_waits_for_checks_that_register_after_the_first_poll(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    repo.set_state(check_count=0, check_counts=[0, 0, 1], checks_exit=1)

    result = repo.run("dev")

    assert result.returncode != 0
    assert f"{PR_URL}/1" in result.stderr
    assert repo.state()["pull_requests"][0]["merged"] is False


def test_does_not_move_a_checked_out_local_branch(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    repo.git("checkout", "--quiet", "dev")
    local_dev = repo.git("rev-parse", "dev")

    result = repo.run("dev")

    assert result.returncode == 0, result.stderr
    assert repo.contains_main("dev")
    assert repo.git("rev-parse", "dev") == local_dev
    assert "git pull --ff-only" in result.stdout


def test_stops_when_a_merge_back_pull_request_is_already_open(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    repo.set_state(open_pr_url=f"{PR_URL}/7")
    before = repo.refs()

    result = repo.run("dev")

    assert result.returncode != 0
    assert f"{PR_URL}/7" in result.stderr
    assert repo.refs() == before


def test_stops_when_gh_uses_another_repository(repo: Repo) -> None:
    repo.commit("main", RELEASE)
    repo.set_state(repository="someone/fork")
    before = repo.refs()

    result = repo.run("dev")

    assert result.returncode != 0
    assert f"gh repo set-default {REPOSITORY}" in result.stderr
    assert repo.refs() == before


def test_accepts_every_file_the_release_commits(repo: Repo) -> None:
    plugins = json.loads((REPO_ROOT / ".releaserc.json").read_text(encoding="utf-8"))["plugins"]
    assets = next(options["assets"] for name, options in (p for p in plugins if isinstance(p, list)) if name == "@semantic-release/git")
    names = [asset.replace("*", "9.9.9") for asset in assets]
    repo.commit("main", {name: RELEASE.get(name, "released\n") for name in names})

    result = repo.run("--dry-run")

    assert result.returncode == 0, result.stderr
