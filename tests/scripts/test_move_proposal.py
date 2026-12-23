"""Tests for the script bundled with the move-proposal skill. Each test uses its own Git repository."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT: Path = Path(__file__).resolve().parents[2] / ".agents/skills/move-proposal/scripts/move_proposal.py"

INDEX = """# Index

## Open Proposals

| Proposal | Status | Scope |
|---|---|---|
| [Topic](TOPIC.md) | Proposed | Do the thing. |
| [Other](OTHER.md) | Proposed | Do another thing. |

## Future Proposals

| Proposal | Topic |
|---|---|
| [Later](future/LATER.md) | Later work. |

## On Hold

| Record | Status | Topic |
|---|---|---|

Footer.
"""

TOPIC = """# Topic

## Status

- Proposed change
- Scope: the thing
- Goal: do it

## Summary

See [other](OTHER.md#part), [guide](../GUIDE.md), [self](TOPIC.md), [web](https://example.org) and `docs/proposals/TOPIC.md`.

```
[example](OTHER.md)
```
"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def move(repo: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, input=stdin, capture_output=True, text=True, check=False)


@pytest.fixture(name="repo")
def repo_fixture(tmp_path: Path) -> Path:
    files = {
        "docs/GUIDE.md": "See [topic](proposals/TOPIC.md#status) and `proposals/TOPIC.md`, not proposals/TOPIC.md.bak.\n",
        "docs/proposals/README.md": INDEX,
        "docs/proposals/TOPIC.md": TOPIC,
        "docs/proposals/OTHER.md": "# Other\n\n[topic](TOPIC.md)\n",
        "docs/proposals/future/LATER.md": "# Later\n\n[topic](../TOPIC.md) [gone](../GONE.md)\n",
        "tool.py": 'PATH = "docs/proposals/TOPIC.md"\n',
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.org")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "core.hooksPath", "/dev/null")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "start")
    return tmp_path


def test_preview_changes_nothing(repo: Path) -> None:
    result = move(repo, "TOPIC", "done")

    assert result.returncode == 0, result.stderr
    assert "- Proposed change" in result.stdout
    assert "tool.py:1" in result.stdout
    assert git(repo, "status", "--porcelain") == ""


def test_done_moves_repairs_links_and_commits(repo: Path) -> None:
    result = move(repo, "TOPIC", "done", "--apply", "--status-stdin", stdin="- **Implemented** in `x`.\n- Validation: tests passed.\n")

    assert result.returncode == 0, result.stderr
    text = (repo / "docs/proposals/done/TOPIC.md").read_text(encoding="utf-8")
    assert "- **Implemented** in `x`.\n- Scope: the thing\n- Goal: do it\n- Validation: tests passed.\n\n## Summary" in text
    assert "[other](../OTHER.md#part), [guide](../../GUIDE.md), [self](TOPIC.md)" in text
    assert "`docs/proposals/done/TOPIC.md`" in text
    assert "```\n[example](OTHER.md)\n```" in text
    guide = (repo / "docs/GUIDE.md").read_text(encoding="utf-8")
    assert guide == "See [topic](proposals/done/TOPIC.md#status) and `proposals/done/TOPIC.md`, not proposals/TOPIC.md.bak.\n"
    assert "[topic](../done/TOPIC.md) [gone](../GONE.md)" in (repo / "docs/proposals/future/LATER.md").read_text(encoding="utf-8")
    assert "Topic](" not in (repo / "docs/proposals/README.md").read_text(encoding="utf-8")
    assert "docs/proposals/TOPIC.md" in (repo / "tool.py").read_text(encoding="utf-8")
    assert git(repo, "status", "--porcelain") == ""
    assert git(repo, "log", "-1", "--format=%s").strip() == "chore: moved TOPIC to done"


@pytest.mark.parametrize(
    ("destination", "row"),
    [
        ("future", "| [Later](future/LATER.md) | Later work. |\n| [Topic](future/TOPIC.md) | Do the thing. |\n"),
        ("onhold", "|---|---|---|\n| [Topic](onhold/TOPIC.md) | On hold; no time | Do the thing. |\n\nFooter."),
        ("subfolder", "| [Topic](TOPIC/TOPIC.md) | Proposed | Do the thing. |\n| [Other]"),
    ],
)
def test_index_row_follows_destination(repo: Path, destination: str, row: str) -> None:
    status = ["--status-stdin"] if destination == "onhold" else []

    result = move(repo, "TOPIC.md", destination, "--apply", *status, stdin="- On hold; no time\n")

    assert result.returncode == 0, result.stderr
    index = (repo / "docs/proposals/README.md").read_text(encoding="utf-8")
    assert row in index
    assert index.count("[Topic]") == 1


def test_archive_is_the_top_level_folder_and_can_be_left_again(repo: Path) -> None:
    assert move(repo, "TOPIC", "docs/proposals/PARENT/TOPIC.md", "--apply").returncode == 0

    result = move(repo, "TOPIC", "archive", "--apply", "--status-stdin", stdin="- Archived; superseded\n")

    assert result.returncode == 0, result.stderr
    assert "- Archived; superseded\n- Scope: the thing" in (repo / "docs/proposals/archive/TOPIC.md").read_text(encoding="utf-8")
    assert "[Topic]" not in (repo / "docs/proposals/README.md").read_text(encoding="utf-8")
    assert git(repo, "log", "-1", "--format=%s").strip() == "chore: moved TOPIC to archive"
    assert "already in docs/proposals/archive" in move(repo, "TOPIC", "archive").stderr

    assert move(repo, "TOPIC", "done", "--apply").returncode == 0
    assert (repo / "docs/proposals/done/TOPIC.md").exists()


@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("onhold", "| [Topic](./onhold/TOPIC.md) | On hold; no time | Do the thing. |\n"),
        ("done", "|---|---|---|\n| [Other]"),
    ],
)
def test_index_with_one_table_and_no_status_sections(repo: Path, destination: str, expected: str) -> None:
    index = repo / "docs/proposals/README.md"
    index.write_text(INDEX.split("## Future")[0].replace("(TOPIC.md)", "(./TOPIC.md)"), encoding="utf-8")
    git(repo, "commit", "-q", "-am", "index")

    result = move(repo, "TOPIC", destination, "--apply", "--status-stdin", stdin="- On hold; no time\n")

    assert result.returncode == 0, result.stderr
    assert expected in index.read_text(encoding="utf-8")


def test_index_with_a_list_keeps_the_entry_and_updates_its_status_words(repo: Path) -> None:
    index = repo / "docs/proposals/README.md"
    index.write_text(
        "# Index\n\n"
        "- [Topic](./TOPIC.md) — proposed feature; do the thing\n"
        "- [Other](./OTHER.md) — describes a long contract between two services; check it\n",
        encoding="utf-8",
    )
    git(repo, "commit", "-q", "-am", "index")

    assert move(repo, "TOPIC", "done", "--apply").returncode == 0
    assert move(repo, "OTHER", "archive", "--apply").returncode == 0

    text = index.read_text(encoding="utf-8")
    assert "- [Topic](./done/TOPIC.md) — done; do the thing\n" in text
    assert "- [Other](./archive/OTHER.md) — archived; describes a long contract between two services; check it\n" in text


def test_commit_goes_to_a_new_branch_only_when_the_named_branch_is_checked_out(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "dev")
    head = git(repo, "rev-parse", "dev")

    assert "new branch chore/move-topic-to-done" in move(repo, "TOPIC", "done", "--new-branch-on", "dev").stdout
    assert git(repo, "branch", "--show-current").strip() == "dev"

    result = move(repo, "TOPIC", "done", "--new-branch-on", "dev", "--apply")
    assert result.returncode == 0, result.stderr
    assert git(repo, "branch", "--show-current").strip() == "chore/move-topic-to-done"
    assert git(repo, "rev-parse", "dev") == head

    assert move(repo, "OTHER", "done", "--new-branch-on", "dev", "--apply").returncode == 0
    assert git(repo, "branch", "--show-current").strip() == "chore/move-topic-to-done"


def test_existing_branch_name_stops_the_move(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "dev")
    git(repo, "branch", "chore/move-topic-to-done")

    result = move(repo, "TOPIC", "done", "--new-branch-on", "dev", "--apply")

    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert git(repo, "status", "--porcelain") == ""


def test_unrelated_uncommitted_edits_stay_out_of_the_commit(repo: Path) -> None:
    index = repo / "docs/proposals/README.md"
    index.write_text(INDEX.replace("Do another thing.", "My draft edit."), encoding="utf-8")
    topic = repo / "docs/proposals/TOPIC.md"
    topic.write_text(TOPIC + "\nMy draft paragraph.\n", encoding="utf-8")
    (repo / "docs/proposals/NOTES.md").write_text("[topic](TOPIC.md)\n", encoding="utf-8")

    result = move(repo, "TOPIC", "done", "--apply")

    assert result.returncode == 0, result.stderr
    committed = git(repo, "show", "HEAD:docs/proposals/README.md") + git(repo, "show", "HEAD:docs/proposals/done/TOPIC.md")
    assert "My draft" not in committed
    assert "](TOPIC.md) | Proposed" not in committed
    assert "My draft edit." in index.read_text(encoding="utf-8")
    assert "My draft paragraph." in (repo / "docs/proposals/done/TOPIC.md").read_text(encoding="utf-8")
    assert (repo / "docs/proposals/NOTES.md").read_text(encoding="utf-8") == "[topic](done/TOPIC.md)\n"
    assert sorted(git(repo, "status", "--porcelain").splitlines()) == [
        " M docs/proposals/README.md",
        " M docs/proposals/done/TOPIC.md",
        "?? docs/proposals/NOTES.md",
    ]


def test_untracked_proposal_is_moved_but_not_committed(repo: Path) -> None:
    (repo / "docs/proposals/NEW.md").write_text("# New\n\n[other](OTHER.md)\n", encoding="utf-8")
    head = git(repo, "rev-parse", "HEAD")

    result = move(repo, "NEW", "subfolder", "--apply")

    assert result.returncode == 0, result.stderr
    assert "[other](../OTHER.md)" in (repo / "docs/proposals/NEW/NEW.md").read_text(encoding="utf-8")
    assert git(repo, "rev-parse", "HEAD") == head


def test_folder_with_companion_file_and_link_outside_the_repository(repo: Path) -> None:
    (repo / "docs/proposals/TOPIC_PLAN.md").write_text("[topic](TOPIC.md) [sibling](../../../sibling/x.md)\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "plan")

    assert "TOPIC_PLAN.md" in move(repo, "TOPIC", "subfolder").stdout
    result = move(repo, "TOPIC", "subfolder", "--also", "TOPIC_PLAN.md", "--apply")

    assert result.returncode == 0, result.stderr
    plan = (repo / "docs/proposals/TOPIC/TOPIC_PLAN.md").read_text(encoding="utf-8")
    assert plan == "[topic](TOPIC.md) [sibling](../../../../sibling/x.md)\n"

    assert move(repo, "TOPIC", "done", "--apply").returncode == 0
    assert (repo / "docs/proposals/done/TOPIC/TOPIC_PLAN.md").exists()


@pytest.mark.parametrize(
    ("args", "stdin", "message"),
    [
        (["MISSING", "done"], "", "no proposal named"),
        (["TOPIC", "somewhere"], "", "unknown destination"),
        (["TOPIC", "docs/elsewhere/TOPIC.md"], "", "must be under docs/proposals"),
        (["TOPIC", "docs/proposals/OTHER.md"], "", "already exists"),
        (["LATER", "future"], "", "already in future"),
        (["TOPIC", "done", "--status-stdin"], "- Done, see [plan](NO_PLAN.md)\n", "would be broken"),
        (["OTHER", "done", "--status-stdin"], "- Done\n", "no '## Status' section"),
        (["TOPIC", "done", "--status-stdin"], "", "status text is empty"),
    ],
)
def test_problems_stop_the_move_before_any_change(repo: Path, args: list[str], stdin: str, message: str) -> None:
    result = move(repo, *args, "--apply", stdin=stdin)

    assert result.returncode == 1
    assert message in result.stdout + result.stderr
    assert git(repo, "status", "--porcelain") == ""


def test_staged_changes_stop_the_move(repo: Path) -> None:
    (repo / "tool.py").write_text("PATH = 1\n", encoding="utf-8")
    git(repo, "add", "tool.py")

    result = move(repo, "TOPIC", "done", "--apply")

    assert result.returncode == 1
    assert "staged changes" in result.stderr
    assert (repo / "docs/proposals/TOPIC.md").exists()
