from __future__ import annotations

import sys
import types
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

MODULE_SPEC = spec_from_file_location(
    "create_change_pr",
    Path(__file__).resolve().parents[2] / "workflow" / "create_change_pr.py",
)
if MODULE_SPEC is None or MODULE_SPEC.loader is None:
    raise RuntimeError("Could not load create_change_pr.py")
create_change_pr = module_from_spec(MODULE_SPEC)
sys.modules["create_change_pr"] = create_change_pr
MODULE_SPEC.loader.exec_module(create_change_pr)


def test_commit_subject_line_with_scope() -> None:
    assert create_change_pr.commit_subject_line("chore", "deps", "upgrade dev tooling") == "chore(deps): upgrade dev tooling"


def test_commit_subject_line_without_scope() -> None:
    assert create_change_pr.commit_subject_line("docs", None, "document promotion guard") == "docs: document promotion guard"


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("", "empty"),
        ("Upgrade tooling", "lowercase"),
        ("upgrade tooling.", "period"),
    ],
)
def test_commit_subject_line_rejects_invalid_subjects(subject: str, expected: str) -> None:
    with pytest.raises(create_change_pr.WorkflowError, match=expected):
        create_change_pr.commit_subject_line("chore", None, subject)


def test_commit_subject_line_rejects_long_line() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="limit is 72"):
        create_change_pr.commit_subject_line("chore", "deps", "x" * 80)


def test_validate_subject_line_accepts_a_composed_line() -> None:
    assert create_change_pr.validate_subject_line("feat(workflow): add change pull request script") == (
        "feat(workflow): add change pull request script"
    )


def test_validate_subject_line_accepts_a_breaking_change_marker() -> None:
    assert create_change_pr.validate_subject_line("feat(api)!: change validation response format")


def test_validate_subject_line_rejects_an_unknown_type() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="Unknown commit type"):
        create_change_pr.validate_subject_line("update(workflow): adjust the script")


def test_validate_subject_line_rejects_a_missing_type_prefix() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="not `<type>"):
        create_change_pr.validate_subject_line("add change pull request script")


def test_validate_subject_line_rejects_multiple_lines() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="single line"):
        create_change_pr.validate_subject_line("chore: one\nchore: two")


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("chore(deps): upgrade dev tooling", "chore(deps): upgrade dev tooling"),
        ("Here is the subject:\n\n`chore(deps): upgrade dev tooling`", "chore(deps): upgrade dev tooling"),
        ('"fix(loaders): reject blank entity keys"', "fix(loaders): reject blank entity keys"),
    ],
)
def test_parse_generated_subject_picks_the_commit_line(response: str, expected: str) -> None:
    assert create_change_pr.parse_generated_subject(response) == expected


def test_parse_generated_subject_raises_without_a_commit_line() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="Could not find"):
        create_change_pr.parse_generated_subject("I could not summarise these changes.")


def test_truncate_keeps_short_text() -> None:
    assert create_change_pr.truncate("abc", 10) == "abc"


def test_truncate_marks_a_cut() -> None:
    assert create_change_pr.truncate("x" * 20, 5).endswith("... truncated at 5 characters")


class StubRunner:
    """Return fixed porcelain output so the pending-path helpers can be tested."""

    def __init__(self, output: str) -> None:
        self.output = output

    def read_raw(self, command: list[str]) -> str:  # pylint: disable=unused-argument
        return self.output


def make_plan(files: list[str], output: str) -> create_change_pr.Plan:
    """Return a plan whose pending-file listing is driven by the stub output."""
    return create_change_pr.Plan(
        runner=StubRunner(output),  # type: ignore[arg-type]
        base="dev",
        branch="chore/test",
        message="chore: test",
        subject="chore: test",
        files=files,
    )


def test_ensure_no_new_changes_accepts_an_identical_listing() -> None:
    plan = make_plan(["a.txt"], " M a.txt\0")
    create_change_pr.ensure_no_new_changes(plan)


def test_ensure_no_new_changes_rejects_an_appearing_file() -> None:
    plan = make_plan(["a.txt"], " M a.txt\0?? b.txt\0")
    with pytest.raises(create_change_pr.WorkflowError, match="appeared: b.txt"):
        create_change_pr.ensure_no_new_changes(plan)


def test_ensure_no_new_changes_rejects_a_vanished_file() -> None:
    plan = make_plan(["a.txt", "b.txt"], " M a.txt\0")
    with pytest.raises(create_change_pr.WorkflowError, match="vanished: b.txt"):
        create_change_pr.ensure_no_new_changes(plan)


class RecordingRunner:
    """Record the change commands a plan would run."""

    def __init__(self, pending: str = "") -> None:
        self.pending = pending
        self.commands: list[list[str]] = []

    def read(self, command: list[str]) -> str:
        self.commands.append(["read", *command])
        return self.pending

    def read_raw(self, command: list[str]) -> str:
        return self.read(command)

    def change(self, command: list[str]) -> str:
        self.commands.append(list(command))
        return ""


def test_commit_description_draft_records_the_generated_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = tmp_path / "docs" / "whats-new" / "PRs" / "PR_643.txt"
    draft.parent.mkdir(parents=True)
    draft.write_text("title: t\ndescription:\nbody\n", encoding="utf-8")
    monkeypatch.setattr(create_change_pr, "REPO_ROOT", tmp_path)

    module = types.SimpleNamespace(draft_file_path=lambda number: draft)
    monkeypatch.setattr(create_change_pr, "load_description_module", lambda: module)

    runner = RecordingRunner(pending="?? docs/whats-new/PRs/PR_643.txt")
    plan = create_change_pr.Plan(
        runner=runner,  # type: ignore[arg-type]
        base="dev",
        branch="feat/x",
        message="feat: x",
        subject="feat: x",
    )
    create_change_pr.commit_description_draft(643, plan=plan)

    changes = [command for command in runner.commands if command[0] != "read"]
    assert changes == [
        ["git", "add", "--", "docs/whats-new/PRs/PR_643.txt"],
        ["git", "commit", "-m", "docs(whats-new): record the description for pull request #643"],
        ["git", "push"],
    ]


def test_commit_description_draft_skips_an_unchanged_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = tmp_path / "docs" / "whats-new" / "PRs" / "PR_643.txt"
    draft.parent.mkdir(parents=True)
    draft.write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(create_change_pr, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(create_change_pr, "load_description_module", lambda: types.SimpleNamespace(draft_file_path=lambda number: draft))

    runner = RecordingRunner(pending="")
    plan = create_change_pr.Plan(runner=runner, base="dev", branch="feat/x", message="feat: x", subject="feat: x")  # type: ignore[arg-type]
    create_change_pr.commit_description_draft(643, plan=plan)

    assert [command for command in runner.commands if command[0] != "read"] == []


def test_commit_description_draft_skips_a_missing_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = tmp_path / "docs" / "whats-new" / "PRs" / "PR_999.txt"
    monkeypatch.setattr(create_change_pr, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(create_change_pr, "load_description_module", lambda: types.SimpleNamespace(draft_file_path=lambda number: draft))

    runner = RecordingRunner()
    plan = create_change_pr.Plan(runner=runner, base="dev", branch="feat/x", message="feat: x", subject="feat: x")  # type: ignore[arg-type]
    create_change_pr.commit_description_draft(999, plan=plan)

    assert [command for command in runner.commands if command[0] != "read"] == []


def test_draft_commit_subject_stays_within_the_length_limit() -> None:
    line = create_change_pr.DRAFT_COMMIT_TEMPLATE.format(number=643)
    create_change_pr.validate_subject_line(line)


def test_shorten_subject_keeps_the_prefix_and_fits_the_limit() -> None:
    long_line = "feat(workflow): add script and skill for change pull requests with draft commit"
    shortened = create_change_pr.shorten_subject(long_line)
    assert len(shortened) <= create_change_pr.MAX_SUBJECT_LENGTH
    assert shortened.startswith("feat(workflow): ")
    create_change_pr.validate_subject_line(shortened)


def test_shorten_subject_drops_a_dangling_connector() -> None:
    shortened = create_change_pr.shorten_subject("feat(workflow): add script and skill for change pull requests with draft commit")
    assert not shortened.endswith(" with")


def test_shorten_subject_leaves_a_fitting_line_untouched() -> None:
    line = "chore: keep this line"
    assert create_change_pr.shorten_subject(line) == line


def test_shorten_subject_rejects_roomless_prefix() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="No room to shorten"):
        create_change_pr.shorten_subject("chore(" + "x" * 60 + "): describe the change")


def test_shorten_subject_rejects_a_non_conventional_line() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="not a Conventional Commit"):
        create_change_pr.shorten_subject("just some words that are too long to fit the limit here")


def test_branch_name_for_slugifies_subject() -> None:
    branch = create_change_pr.branch_name_for("chore", "Upgrade dev tooling & adapt formatting")
    assert branch == "chore/upgrade-dev-tooling-adapt-formatting"


def test_branch_name_for_limits_word_count() -> None:
    assert create_change_pr.branch_name_for("fix", "one two three four five six seven") == "fix/one-two-three-four-five-six"


def test_branch_name_for_falls_back_when_subject_has_no_words() -> None:
    assert create_change_pr.branch_name_for("chore", "***") == "chore/change"


def test_render_body_keeps_required_headings_in_order() -> None:
    body = create_change_pr.render_body(
        summary="Upgraded the dev toolchain.",
        files=["uv.lock", "src/loaders/base_loader.py"],
        release_note="None - no user-visible change.",
        upgrade_notes="None - no user action required.",
        validation=["uv run pytest tests/specifications"],
    )
    headings = [line for line in body.splitlines() if line.startswith("## ")]
    assert headings == [
        "## Summary",
        "## User-facing release note",
        "## Upgrade notes",
        "## Validation",
    ]
    assert "- `uv.lock`" in body
    assert "- uv run pytest tests/specifications" in body


def test_render_body_uses_fallbacks_when_evidence_is_missing() -> None:
    body = create_change_pr.render_body(
        summary="Upgraded the dev toolchain.",
        files=[],
        release_note=create_change_pr.FALLBACK_RELEASE_NOTE,
        upgrade_notes=create_change_pr.FALLBACK_UPGRADE_NOTES,
        validation=[],
    )
    assert "- None recorded." in body
    assert f"- {create_change_pr.FALLBACK_VALIDATION}" in body
    assert "Closes #" not in body


def test_render_body_ends_the_summary_with_closing_references() -> None:
    body = create_change_pr.render_body(
        summary="Fixed the deferred link.",
        files=["src/normalizer.py"],
        release_note="None - no user-visible change.",
        upgrade_notes="None - no user action required.",
        validation=["pytest: all passed"],
        closing_issues=[695, 700],
    )
    summary_section = body.split("## Summary", 1)[1].split("## User-facing release note", 1)[0]
    assert summary_section.rstrip().endswith("Closes #695\nCloses #700")
    assert body.count("Closes #") == 2


def test_parse_closing_issues_accepts_plain_and_prefixed_numbers() -> None:
    assert create_change_pr.parse_closing_issues(["695", "#700", "695"]) == [695, 700]


def test_parse_closing_issues_returns_empty_without_values() -> None:
    assert create_change_pr.parse_closing_issues(None) == []


@pytest.mark.parametrize("value", ["abc", "#0", "695x", "", "Closes #695"])
def test_parse_closing_issues_rejects_anything_but_an_issue_number(value: str) -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="--closes expects"):
        create_change_pr.parse_closing_issues([value])


def test_commit_command_repeats_closing_references_in_the_commit_message() -> None:
    plan = make_plan([], "")
    plan.closing_issues = [695]

    assert create_change_pr.commit_command(plan) == ["git", "commit", "-m", "chore: test", "-m", "Closes #695"]


def test_commit_command_omits_a_body_without_closing_references() -> None:
    assert create_change_pr.commit_command(make_plan([], "")) == ["git", "commit", "-m", "chore: test"]


def test_ensure_specific_paths_rejects_empty_list() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="at least one --path"):
        create_change_pr.ensure_specific_paths([])


@pytest.mark.parametrize("path", [".", "./", "*", ":/"])
def test_ensure_specific_paths_rejects_blanket_paths(path: str) -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="blanket path"):
        create_change_pr.ensure_specific_paths([path])


def test_ensure_specific_paths_accepts_named_paths() -> None:
    create_change_pr.ensure_specific_paths(["uv.lock", "src/loaders"])


def test_resolve_paths_returns_named_paths() -> None:
    assert create_change_pr.resolve_paths(stage_all=False, paths=["uv.lock"]) == ["uv.lock"]


def test_resolve_paths_returns_empty_list_for_all() -> None:
    assert create_change_pr.resolve_paths(stage_all=True, paths=None) == []


def test_resolve_paths_rejects_all_with_a_named_path() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="either --path or --all"):
        create_change_pr.resolve_paths(stage_all=True, paths=["uv.lock"])


def test_resolve_paths_rejects_neither_mode() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="at least one --path"):
        create_change_pr.resolve_paths(stage_all=False, paths=None)


def test_compose_validation_uses_defaults_when_asked() -> None:
    lines = create_change_pr.compose_validation(defaults=True, custom=None)
    assert lines == [
        "uv run pylint -j 0 src tests backend ingesters: exit 0",
        "pytest: all passed",
    ]


def test_compose_validation_keeps_custom_lines_after_defaults() -> None:
    lines = create_change_pr.compose_validation(defaults=True, custom=["pytest tests/loaders: passed"])
    assert lines[:2] == list(create_change_pr.DEFAULT_VALIDATION_LINES)
    assert lines[2] == "pytest tests/loaders: passed"


def test_compose_validation_uses_only_custom_lines_without_the_flag() -> None:
    assert create_change_pr.compose_validation(defaults=False, custom=["pylint: exit 0"]) == ["pylint: exit 0"]


def test_compose_validation_falls_back_when_nothing_is_given() -> None:
    lines = create_change_pr.compose_validation(defaults=False, custom=None)
    assert lines == [create_change_pr.FALLBACK_VALIDATION]


def test_merge_followup_reports_gh_branch_switch() -> None:
    lines = create_change_pr.merge_followup(base="dev", branch="chore/deps", keep_branch=False)
    assert lines == ["gh switched to dev, pulled with --ff-only, and deleted chore/deps."]


def test_merge_followup_asks_for_switch_when_branch_is_kept() -> None:
    lines = create_change_pr.merge_followup(base="dev", branch="chore/deps", keep_branch=True)
    assert lines[0] == "Still on chore/deps; gh did not switch branches because --keep-branch was used."
    assert lines[1] == "Next: git switch dev && git pull --ff-only"


class ScriptedRunner:
    """Return scripted read output keyed by command and record every command."""

    def __init__(
        self,
        reads: dict[tuple[str, ...], str] | None = None,
        optional: dict[tuple[str, ...], str | None] | None = None,
    ) -> None:
        self.reads = reads or {}
        self.optional = optional or {}
        self.commands: list[list[str]] = []

    def read(self, command: list[str]) -> str:
        self.commands.append(["read", *command])
        return self.reads.get(tuple(command), "")

    def read_raw(self, command: list[str]) -> str:
        return self.read(command)

    def read_optional(self, command: list[str]) -> str | None:
        self.commands.append(["read?", *command])
        return self.optional.get(tuple(command))

    def change(self, command: list[str]) -> str:
        self.commands.append(list(command))
        return ""


def test_resolve_paths_allows_no_paths_when_not_required() -> None:
    assert create_change_pr.resolve_paths(stage_all=False, paths=None, require_paths=False) == []


def test_resolve_paths_rejects_blanket_paths_when_not_required() -> None:
    with pytest.raises(create_change_pr.WorkflowError, match="blanket path"):
        create_change_pr.resolve_paths(stage_all=False, paths=["."], require_paths=False)


def test_ensure_no_new_changes_skips_when_no_commit_is_planned() -> None:
    plan = make_plan([], "?? unrelated.txt\0")
    plan.commit_scope = False
    create_change_pr.ensure_no_new_changes(plan)


def test_resolve_base_ref_prefers_the_remote_tracking_branch() -> None:
    command = ("git", "rev-parse", "--verify", "--quiet", "origin/dev^{commit}")
    runner = ScriptedRunner(optional={command: "abc123\n"})
    assert create_change_pr.resolve_base_ref(runner, "dev") == "origin/dev"  # type: ignore[arg-type]


def test_resolve_base_ref_falls_back_to_the_local_branch() -> None:
    command = ("git", "rev-parse", "--verify", "--quiet", "dev^{commit}")
    runner = ScriptedRunner(optional={command: "abc123\n"})
    assert create_change_pr.resolve_base_ref(runner, "dev") == "dev"  # type: ignore[arg-type]


def test_resolve_base_ref_raises_when_missing() -> None:
    runner = ScriptedRunner()
    with pytest.raises(create_change_pr.WorkflowError, match="was not found"):
        create_change_pr.resolve_base_ref(runner, "dev")  # type: ignore[arg-type]


def test_commits_ahead_of_base_reads_the_count() -> None:
    runner = ScriptedRunner({("git", "rev-list", "--count", "origin/dev..HEAD"): "3"})
    assert create_change_pr.commits_ahead_of_base(runner, "origin/dev") == 3  # type: ignore[arg-type]


def test_files_changed_on_branch_lists_paths() -> None:
    runner = ScriptedRunner({("git", "diff", "--name-only", "origin/dev...HEAD"): "a.py\nb.py\n"})
    assert create_change_pr.files_changed_on_branch(runner, "origin/dev") == ["a.py", "b.py"]  # type: ignore[arg-type]


def test_find_open_pull_request_returns_a_number() -> None:
    command = (
        "gh",
        "pr",
        "list",
        "--head",
        "feat/x",
        "--base",
        "dev",
        "--state",
        "open",
        "--limit",
        "1",
        "--json",
        "number",
        "--jq",
        ".[0].number",
    )
    runner = ScriptedRunner({command: "123"})
    assert create_change_pr.find_open_pull_request(runner, base="dev", branch="feat/x") == 123  # type: ignore[arg-type]


def test_find_open_pull_request_returns_none_without_a_pull_request() -> None:
    runner = ScriptedRunner()
    assert create_change_pr.find_open_pull_request(runner, base="dev", branch="feat/x") is None  # type: ignore[arg-type]


def test_resolve_pull_request_title_uses_a_plain_subject() -> None:
    args = create_change_pr.parse_args(["--subject", "Fix pending feature"])
    runner = ScriptedRunner()
    assert create_change_pr.resolve_pull_request_title(args, runner, branch="feat/x") == "Fix pending feature"  # type: ignore[arg-type]


def test_resolve_pull_request_title_composes_a_typed_subject() -> None:
    args = create_change_pr.parse_args(["--type", "fix", "--scope", "api", "--subject", "reject blank keys"])
    runner = ScriptedRunner()
    assert create_change_pr.resolve_pull_request_title(args, runner, branch="feat/x") == "fix(api): reject blank keys"  # type: ignore[arg-type]


def test_resolve_pull_request_title_falls_back_to_the_latest_commit() -> None:
    args = create_change_pr.parse_args([])
    runner = ScriptedRunner({("git", "log", "-1", "--format=%s"): "feat(workflow): existing work"})
    assert create_change_pr.resolve_pull_request_title(args, runner, branch="feat/x") == "feat(workflow): existing work"  # type: ignore[arg-type]


def test_resolve_pull_request_title_raises_without_subject_or_commit() -> None:
    args = create_change_pr.parse_args([])
    runner = ScriptedRunner()
    with pytest.raises(create_change_pr.WorkflowError, match="Pass --subject"):
        create_change_pr.resolve_pull_request_title(args, runner, branch="feat/x")  # type: ignore[arg-type]


def test_resolve_pull_request_title_rejects_generate_subject_without_pending_changes() -> None:
    args = create_change_pr.parse_args(["--generate-subject"])
    runner = ScriptedRunner()
    with pytest.raises(create_change_pr.WorkflowError, match="--generate-subject needs pending changes"):
        create_change_pr.resolve_pull_request_title(args, runner, branch="feat/x")  # type: ignore[arg-type]


def test_execute_on_a_feature_branch_pushes_existing_commits_without_creating_one() -> None:
    runner = RecordingRunner()
    plan = create_change_pr.Plan(
        runner=runner,  # type: ignore[arg-type]
        base="dev",
        branch="feat/x",
        message="",
        subject="feat: existing work",
        create_branch=False,
        commit_scope=False,
        existing_pr=42,
        merge=False,
    )

    assert create_change_pr.execute(plan) == 0
    changes = [command for command in runner.commands if command[0] != "read"]
    assert changes == [["git", "push", "-u", "origin", "feat/x"]]


def test_execute_on_a_feature_branch_commits_pending_files() -> None:
    runner = RecordingRunner(pending=" M src/a.py")
    plan = create_change_pr.Plan(
        runner=runner,  # type: ignore[arg-type]
        base="dev",
        branch="feat/x",
        message="fix: change a",
        subject="fix: change a",
        files=["src/a.py"],
        paths=["src/a.py"],
        create_branch=False,
        existing_pr=42,
        merge=False,
    )

    assert create_change_pr.execute(plan) == 0
    changes = [command for command in runner.commands if command[0] != "read"]
    assert changes == [
        ["git", "add", "--", "src/a.py"],
        ["git", "commit", "-m", "fix: change a"],
        ["git", "push", "-u", "origin", "feat/x"],
    ]
