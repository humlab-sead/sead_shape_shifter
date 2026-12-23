from __future__ import annotations

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from subprocess import CompletedProcess

import pytest

MODULE_SPEC = spec_from_file_location(
    "update_pr_descriptions",
    Path(__file__).resolve().parents[2] / "workflow" / "update_pr_descriptions.py",
)
if MODULE_SPEC is None or MODULE_SPEC.loader is None:
    raise RuntimeError("Could not load update_pr_descriptions.py")
update_pr_descriptions = module_from_spec(MODULE_SPEC)
# The module defines dataclasses, which look the module up in sys.modules while building.
sys.modules["update_pr_descriptions"] = update_pr_descriptions
MODULE_SPEC.loader.exec_module(update_pr_descriptions)


VALID_BODY = """## Summary
Changed.

## User-facing release note
None.

## Upgrade notes
None - no user action required.

## Validation
Not verified: validation results unavailable."""


def make_draft(title: str = "Example PR title") -> dict[str, str]:
    return update_pr_descriptions.validate_draft({"title": title, "body": VALID_BODY})


def test_pr_specs_expand_inclusive_ranges_and_remove_duplicates() -> None:
    assert update_pr_descriptions.parse_pr_specs(["620-622", "622", "625"]) == [620, 621, 622, 625]


def test_parse_copilot_response_preserves_multiline_markdown_and_quotes() -> None:
    body = VALID_BODY.replace("Changed.", 'Changed "field" across\nmultiple lines.')
    response = f"Example PR title\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{body}"

    assert update_pr_descriptions.parse_copilot_response(response) == {"title": "Example PR title", "body": body}


def test_parse_copilot_response_adds_markdown_to_ordered_bare_section_labels() -> None:
    body = VALID_BODY.replace("## ", "")
    response = f"Example PR title\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{body}"

    assert update_pr_descriptions.parse_copilot_response(response) == make_draft()


@pytest.mark.parametrize("verbose", [False, True])
def test_generate_draft_logs_invalid_response_only_when_verbose(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    verbose: bool,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(update_pr_descriptions, "render_context", lambda context: "context")
    monkeypatch.setattr(
        update_pr_descriptions,
        "configure_copilot_environment",
        lambda model: ("test-model", {"COPILOT_PROVIDER_API_KEY": "test-key"}),
    )
    monkeypatch.setattr(update_pr_descriptions, "run_command", lambda *args, **kwargs: "malformed test-key response")

    with pytest.raises(ValueError, match="after the title"):
        update_pr_descriptions.generate_draft({}, None, verbose=verbose, attempts=1)

    logged = capsys.readouterr().err
    if verbose:
        assert "Raw Copilot response" in logged
        assert "malformed [REDACTED] response" in logged
        assert "test-key" not in logged
    else:
        assert logged == ""


def test_run_command_reports_empty_stdout_and_redacts_provider_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        update_pr_descriptions.subprocess,
        "run",
        lambda command, **kwargs: CompletedProcess(command, 0, stdout="", stderr="provider rejected test-key"),
    )

    with pytest.raises(update_pr_descriptions.CommandError) as error:
        update_pr_descriptions.run_command(
            ["copilot", "-p", "draft"],
            env={"COPILOT_PROVIDER_API_KEY": "test-key"},
            require_stdout=True,
        )

    assert "provider rejected [REDACTED]" in str(error.value)
    assert "test-key" not in str(error.value)


@pytest.mark.parametrize(
    ("requested_model", "expected_model"),
    [(None, "dotenv-model"), ("other-model", "other-model")],
)
def test_generate_draft_uses_configured_model_and_passes_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    requested_model: str | None,
    expected_model: str,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(update_pr_descriptions, "render_context", lambda context: "context")
    (tmp_path / ".env").write_text(
        "REPO_SCRIPTS_DEFAULT_MODEL=dotenv-model\n"
        "REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE=openai\n"
        "REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL=http://localhost:9000/v1\n"
        "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY=dotenv-secret\n",
        encoding="utf-8",
    )
    for key in (
        "COPILOT_PROVIDER_TYPE",
        "COPILOT_PROVIDER_BASE_URL",
        "COPILOT_PROVIDER_MODEL_ID",
        "COPILOT_PROVIDER_WIRE_MODEL",
        "REPO_SCRIPTS_DEFAULT_MODEL",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("COPILOT_PROVIDER_API_KEY", "configured-key")
    captured: dict[str, object] = {}

    def fake_run_command(
        command: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        require_stdout: bool = False,
    ) -> str:
        captured["command"] = command
        captured["environment"] = env
        captured["working_directory"] = cwd
        captured["require_stdout"] = require_stdout
        draft = make_draft()
        return f"{draft['title']}\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{draft['body']}"

    monkeypatch.setattr(update_pr_descriptions, "run_command", fake_run_command)

    update_pr_descriptions.generate_draft({}, requested_model)

    command = captured["command"]
    environment = captured["environment"]
    working_directory = captured["working_directory"]
    assert isinstance(command, list)
    assert command[command.index("--model") + 1] == expected_model
    assert command[command.index("--stream") + 1] == "off"
    assert command[command.index("--secret-env-vars") + 1] == "COPILOT_PROVIDER_API_KEY"
    assert captured["require_stdout"] is True
    assert isinstance(environment, dict)
    assert isinstance(working_directory, Path)
    assert working_directory.parent == tmp_path / "tmp"
    assert working_directory.name.startswith("pr-description-")
    assert not working_directory.exists()
    assert environment["COPILOT_PROVIDER_TYPE"] == "openai"
    assert environment["COPILOT_PROVIDER_BASE_URL"] == "http://localhost:9000/v1"
    assert environment["COPILOT_PROVIDER_MODEL_ID"] == expected_model
    assert environment["COPILOT_PROVIDER_WIRE_MODEL"] == expected_model
    assert environment["COPILOT_PROVIDER_API_KEY"] == "configured-key"


def test_configure_copilot_environment_reads_project_dotenv_defaults(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "REPO_ROOT", tmp_path)
    (tmp_path / ".env").write_text(
        "REPO_SCRIPTS_DEFAULT_MODEL=dotenv-model\n"
        "REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE=openai\n"
        "REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL=http://localhost:9000/v1\n"
        "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY=dotenv-secret\n",
        encoding="utf-8",
    )
    for key in (
        "COPILOT_PROVIDER_MODEL_ID",
        "COPILOT_PROVIDER_WIRE_MODEL",
        "COPILOT_PROVIDER_TYPE",
        "COPILOT_PROVIDER_BASE_URL",
        "COPILOT_PROVIDER_API_KEY",
        "REPO_SCRIPTS_DEFAULT_MODEL",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    model, environment = update_pr_descriptions.configure_copilot_environment(None)

    assert model == "dotenv-model"
    assert environment["COPILOT_PROVIDER_MODEL_ID"] == "dotenv-model"
    assert environment["COPILOT_PROVIDER_WIRE_MODEL"] == "dotenv-model"
    assert environment["COPILOT_PROVIDER_TYPE"] == "openai"
    assert environment["COPILOT_PROVIDER_BASE_URL"] == "http://localhost:9000/v1"
    assert environment["COPILOT_PROVIDER_API_KEY"] == "dotenv-secret"
    assert "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY" not in environment

    monkeypatch.setenv("REPO_SCRIPTS_DEFAULT_MODEL", "exported-model")
    monkeypatch.setenv("REPO_SCRIPTS_DEFAULT_PROVIDER_KEY", "exported-secret")
    exported_model, exported_environment = update_pr_descriptions.configure_copilot_environment(None)
    assert exported_model == "exported-model"
    assert exported_environment["COPILOT_PROVIDER_API_KEY"] == "exported-secret"


def test_configure_copilot_environment_fails_when_required_values_are_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "REPO_ROOT", tmp_path)
    for key in (
        "COPILOT_PROVIDER_MODEL_ID",
        "COPILOT_PROVIDER_TYPE",
        "COPILOT_PROVIDER_BASE_URL",
        "COPILOT_PROVIDER_API_KEY",
        "REPO_SCRIPTS_DEFAULT_MODEL",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL",
        "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(ValueError, match="Missing required Copilot configuration") as error:
        update_pr_descriptions.configure_copilot_environment(None)

    assert "REPO_SCRIPTS_DEFAULT_MODEL" in str(error.value)
    assert "REPO_SCRIPTS_DEFAULT_PROVIDER_TYPE" in str(error.value)
    assert "REPO_SCRIPTS_DEFAULT_PROVIDER_BASE_URL" in str(error.value)
    assert "REPO_SCRIPTS_DEFAULT_PROVIDER_KEY" in str(error.value)


def test_draft_file_format_round_trips_title_and_description() -> None:
    draft = make_draft("Title: with a colon")

    assert update_pr_descriptions.parse_draft_file(update_pr_descriptions.serialize_draft_file(draft)) == draft


def test_draft_mode_writes_files_without_publishing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    monkeypatch.setattr(update_pr_descriptions, "configure_copilot_environment", lambda model: ("test-model", {}))
    monkeypatch.setattr(update_pr_descriptions, "load_pr_context", lambda number, repo: {"metadata": {"number": number}})
    monkeypatch.setattr(update_pr_descriptions, "generate_draft", lambda context, model, *, verbose=False, attempts=2: make_draft())
    monkeypatch.setattr(update_pr_descriptions, "publish_draft", lambda *args: pytest.fail("draft mode published a PR"))
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--draft"])

    assert update_pr_descriptions.main() == 0
    assert update_pr_descriptions.parse_draft_file((tmp_path / "PR_627.txt").read_text(encoding="utf-8")) == make_draft()


def test_existing_draft_is_skipped_before_configuration_or_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(
        update_pr_descriptions,
        "configure_copilot_environment",
        lambda model: pytest.fail("Copilot configuration was checked despite the existing draft"),
    )
    monkeypatch.setattr(update_pr_descriptions, "load_pr_context", lambda *args: pytest.fail("existing PR was queried"))
    monkeypatch.setattr(update_pr_descriptions, "generate_draft", lambda *args: pytest.fail("existing draft was regenerated"))
    (tmp_path / "PR_627.txt").write_text(update_pr_descriptions.serialize_draft_file(make_draft()), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--draft"])

    assert update_pr_descriptions.main() == 0
    assert "Skipping PR #627 since it exists" in capsys.readouterr().err


def test_draft_batch_writes_successes_skips_existing_and_continues_after_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    monkeypatch.setattr(update_pr_descriptions, "configure_copilot_environment", lambda model: ("test-model", {}))
    existing_draft = make_draft("Keep this existing draft")
    (tmp_path / "PR_627.txt").write_text(update_pr_descriptions.serialize_draft_file(existing_draft), encoding="utf-8")
    queried: list[int] = []
    verbose_values: list[bool] = []

    def fake_load_pr_context(number: int, _repo: str | None) -> dict[str, dict[str, int]]:
        queried.append(number)
        return {"metadata": {"number": number}}

    def fake_generate_draft(
        context: dict[str, dict[str, int]], _model: str | None, *, verbose: bool = False, attempts: int = 2
    ) -> dict[str, str]:
        verbose_values.append(verbose)
        number = context["metadata"]["number"]
        if number == 628:
            raise ValueError("invalid Copilot response")
        return make_draft(f"Draft for PR #{number}")

    monkeypatch.setattr(update_pr_descriptions, "load_pr_context", fake_load_pr_context)
    monkeypatch.setattr(update_pr_descriptions, "generate_draft", fake_generate_draft)
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627-629", "--draft"])

    assert update_pr_descriptions.main() == 1

    assert queried == [628, 629]
    assert verbose_values == [False, False]
    assert update_pr_descriptions.parse_draft_file((tmp_path / "PR_627.txt").read_text(encoding="utf-8")) == existing_draft
    assert not (tmp_path / "PR_628.txt").exists()
    assert update_pr_descriptions.parse_draft_file((tmp_path / "PR_629.txt").read_text(encoding="utf-8")) == make_draft("Draft for PR #629")
    errors = capsys.readouterr().err
    assert "Skipping PR #627 since it exists" in errors
    assert "Failed PR #628: invalid Copilot response" in errors


def test_verbose_is_rejected_for_publish_mode(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--publish", "--verbose"])

    assert update_pr_descriptions.main() == 2
    assert "--verbose can only be used with --draft." in capsys.readouterr().err


def test_publish_reads_reviewed_files_without_generating(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = make_draft("Reviewed title")
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    (tmp_path / "PR_627.txt").write_text(update_pr_descriptions.serialize_draft_file(draft), encoding="utf-8")
    published: list[tuple[int, dict[str, str], str | None]] = []
    monkeypatch.setattr(update_pr_descriptions, "publish_draft", lambda number, body, repo: published.append((number, body, repo)))
    monkeypatch.setattr(
        update_pr_descriptions,
        "generate_draft",
        lambda *args: pytest.fail("publish mode regenerated a draft"),
    )
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--publish"])

    assert update_pr_descriptions.main() == 0
    assert published == [(627, draft, None)]


def test_publish_validates_every_file_before_updating_any_pr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    (tmp_path / "PR_627.txt").write_text(update_pr_descriptions.serialize_draft_file(make_draft()), encoding="utf-8")
    published: list[int] = []
    monkeypatch.setattr(update_pr_descriptions, "publish_draft", lambda number, draft, repo: published.append(number))
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627-628", "--publish"])

    assert update_pr_descriptions.main() == 1
    assert published == []


ORPHANED_BODY = VALID_BODY + """

## Detected orphaned commits

Commits pushed directly to the base branch after the previous merged pull request. Each
commit below reached the base branch without a pull request of its own.

- `abc1234` fix: direct commit (2026-10-27)"""


def make_orphaned(sha: str, committed_at: str = "2026-10-27T10:00:00Z", subject: str = "fix: direct commit"):
    committed = update_pr_descriptions.parse_github_timestamp(committed_at)
    assert committed is not None
    return update_pr_descriptions.OrphanedCommit(sha=sha, committed_at=committed, subject=subject)


def moment(value: str) -> object:
    """Parse a test timestamp for the git-log stand-ins."""
    parsed = update_pr_descriptions.parse_github_timestamp(value)
    assert parsed is not None
    return parsed


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("chore(release): 2.4.0 [skip ci]", "release-version-bump"),
        ("feat(release): add v2.5.0 release notes and update dependencies", "release-note-commit"),
        ("chore: updated graphify graph", "generated-graph"),
        ("fix(frontend): clarify fixed-value column header styling", None),
        ("feat(validation): make results easier to scan", None),
        ("test: separate reconciliation client integration tests", None),
    ],
)
def test_housekeeping_reason_recognises_generated_subjects(subject: str, expected: str | None) -> None:
    assert update_pr_descriptions.housekeeping_reason(subject, ["frontend/src/App.vue"]) == expected


def test_housekeeping_reason_filters_commits_inside_the_generated_graph() -> None:
    paths = ["graphify-out/graph.json", "graphify-out/GRAPH_REPORT.md"]

    assert update_pr_descriptions.housekeeping_reason("chore: refresh graph", paths) == "generated-graph"


def test_housekeeping_reason_filters_a_generated_subject_even_when_it_touches_a_test() -> None:
    # The graphify bot uses this subject consistently, so it stays housekeeping even when the
    # commit also regenerates a test file.
    paths = ["graphify-out/graph.json", "tests/test_generate_whats_new.py"]

    assert update_pr_descriptions.housekeeping_reason("chore: updated graphify graph", paths) == "generated-graph"


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (["docs/whats-new/v2.5.0.md"], "docs-only"),
        (["docs/proposals/EXAMPLE/EXAMPLE.md", "docs/proposals/EXAMPLE/PLAN.md"], "docs-only"),
        ([".github/pull_request_template.md"], "contributor-config"),
        ([".vscode/settings.json", "sead_shape_shifter.code-workspace"], "contributor-config"),
        (["frontend/src/components/EntityForm.vue"], None),
        ([".github/workflows/release.yml", "frontend/src/App.vue"], None),
        ([], None),
    ],
)
def test_housekeeping_reason_classifies_by_changed_paths(paths: list[str], expected: str | None) -> None:
    assert update_pr_descriptions.housekeeping_reason("chore: adjust configuration", paths) == expected


def test_paths_within_requires_at_least_one_path_and_a_full_match() -> None:
    paths_within = update_pr_descriptions.paths_within

    assert paths_within([], ["docs/"]) is False
    assert paths_within(["docs/a.md"], ["docs/"]) is True
    assert paths_within(["docs/a.md", "src/a.py"], ["docs/"]) is False
    assert paths_within(["docs"], ["docs/"]) is False
    assert paths_within(["sead_shape_shifter.code-workspace"], ["sead_shape_shifter.code-workspace"]) is True


def test_split_housekeeping_counts_filtered_reasons(monkeypatch: pytest.MonkeyPatch) -> None:
    changed = {
        "keep": ["frontend/src/App.vue"],
        "graph": ["graphify-out/graph.json"],
        "docs": ["docs/whats-new/v2.5.0.md"],
    }
    monkeypatch.setattr(update_pr_descriptions, "commit_changed_paths", lambda sha: changed[sha])
    commits = [
        make_orphaned("keep", subject="fix(frontend): show preview button"),
        make_orphaned("graph", subject="chore: updated graphify graph"),
        make_orphaned("docs", subject="chore: move proposal to done"),
    ]

    listed, excluded = update_pr_descriptions.split_housekeeping(commits)

    assert [commit.sha for commit in listed] == ["keep"]
    assert excluded == {"generated-graph": 1, "docs-only": 1}


def test_render_orphaned_section_is_empty_when_every_commit_is_filtered() -> None:
    assert update_pr_descriptions.render_orphaned_section([], {"release-version-bump": 2}) == ""


def test_render_orphaned_section_summarises_filtered_commits() -> None:
    section = update_pr_descriptions.render_orphaned_section(
        [make_orphaned("abc1234")],
        {"generated-graph": 5, "docs-only": 2},
    )

    assert "`abc1234` fix: direct commit (2026-10-27)" in section
    assert "Filtered 7 housekeeping commit(s): docs-only 2, generated-graph 5." in section


def test_render_orphaned_section_truncates_long_records(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "ORPHANED_COMMIT_LIMIT", 2)
    commits = [make_orphaned(f"abc{i:04d}") for i in range(5)]

    section = update_pr_descriptions.render_orphaned_section(commits)

    assert section.count("\n- ") == 3
    assert "3 further commit(s) are not listed." in section


def test_replace_orphaned_section_replaces_an_existing_record_instead_of_duplicating_it() -> None:
    replacement = "## Detected orphaned commits\n\n- `def5678` chore: newer commit (2026-10-28)"

    body = update_pr_descriptions.replace_orphaned_section(ORPHANED_BODY, replacement)

    assert body.count("## Detected orphaned commits") == 1
    assert "`def5678`" in body
    assert "`abc1234`" not in body
    assert body.startswith("## Summary")


def test_replace_orphaned_section_removes_the_record_when_none_is_supplied() -> None:
    assert update_pr_descriptions.replace_orphaned_section(ORPHANED_BODY, "") == VALID_BODY


def test_validate_draft_accepts_a_trailing_orphaned_commit_record() -> None:
    draft = update_pr_descriptions.validate_draft({"title": "Example PR title", "body": ORPHANED_BODY})

    assert draft["body"] == ORPHANED_BODY


def test_validate_draft_rejects_an_orphaned_record_before_the_required_sections() -> None:
    body = ORPHANED_BODY.replace(VALID_BODY, "").strip() + "\n\n" + VALID_BODY

    with pytest.raises(ValueError, match="supported heading sets"):
        update_pr_descriptions.validate_draft({"title": "Example PR title", "body": body})


def test_detect_orphaned_commits_windows_between_surrounding_pull_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_merged_pull_requests_into",
        lambda base_ref, repo: [
            {"number": 10, "mergedAt": "2026-10-27T10:00:00Z", "mergeCommit": {"oid": "previous-merge"}},
            {"number": 12, "mergedAt": "2026-10-28T12:00:00Z", "mergeCommit": {"oid": "own-merge"}},
            {"number": 13, "mergedAt": "2026-10-28T09:00:00Z", "mergeCommit": {"oid": "squashed-merge"}},
        ],
    )
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_first_parent_commits",
        lambda base_ref: [
            ("own-merge", moment("2026-10-28T12:00:00Z"), "Merge pull request #12 from x"),
            ("branch-merge-with-pr", moment("2026-10-28T11:30:00Z"), "Merge branch 'y' into dev"),
            ("pr-merge-subject", moment("2026-10-28T11:00:00Z"), "Merge pull request #13 from x"),
            ("direct-two", moment("2026-10-28T10:30:00Z"), "chore: second direct"),
            ("direct-one", moment("2026-10-28T10:00:00Z"), "fix: first direct"),
            ("squashed-merge", moment("2026-10-28T09:00:00Z"), "feat: squashed"),
            ("before-window", moment("2026-10-27T09:00:00Z"), "chore: older"),
        ],
    )
    monkeypatch.setattr(update_pr_descriptions, "resolve_repository_slug", lambda repo: "owner/repo")
    monkeypatch.setattr(
        update_pr_descriptions,
        "is_carried_by_merged_pull_request",
        lambda sha, repository: sha == "branch-merge-with-pr",
    )

    orphaned = update_pr_descriptions.detect_orphaned_commits({"number": 12, "baseRefName": "dev", "mergedAt": "2026-10-28T12:00:00Z"})

    assert [commit.sha for commit in orphaned] == ["direct-one", "direct-two"]


def test_detect_orphaned_commits_identifies_itself_by_merge_commit_without_a_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_merged_pull_requests_into",
        lambda base_ref, repo: [
            {"number": 10, "mergedAt": "2026-10-27T10:00:00Z", "mergeCommit": {"oid": "previous-merge"}},
            {"number": 12, "mergedAt": "2026-10-28T12:00:00Z", "mergeCommit": {"oid": "own-merge"}},
        ],
    )
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_first_parent_commits",
        lambda base_ref: [
            ("own-merge", moment("2026-10-28T12:00:00Z"), "Merge pull request #12 from x"),
            ("direct-one", moment("2026-10-28T10:00:00Z"), "fix: first direct"),
        ],
    )
    monkeypatch.setattr(update_pr_descriptions, "resolve_repository_slug", lambda repo: "owner/repo")
    monkeypatch.setattr(update_pr_descriptions, "is_carried_by_merged_pull_request", lambda sha, repository: False)

    orphaned = update_pr_descriptions.detect_orphaned_commits(
        {"baseRefName": "dev", "mergedAt": "2026-10-28T12:00:00Z", "mergeCommit": {"oid": "own-merge"}}
    )

    assert [commit.sha for commit in orphaned] == ["direct-one"]


def test_detect_orphaned_commits_needs_an_earlier_pull_request_for_a_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_merged_pull_requests_into",
        lambda base_ref, repo: [{"number": 12, "mergedAt": "2026-10-28T12:00:00Z", "mergeCommit": {"oid": "own-merge"}}],
    )
    monkeypatch.setattr(update_pr_descriptions, "list_first_parent_commits", lambda base_ref: pytest.fail("no window"))

    assert update_pr_descriptions.detect_orphaned_commits({"number": 12, "baseRefName": "dev"}) == []


def test_draft_include_orphaned_writes_the_filtered_section(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    monkeypatch.setattr(update_pr_descriptions, "configure_copilot_environment", lambda model: ("test-model", {}))
    monkeypatch.setattr(
        update_pr_descriptions,
        "load_pr_context",
        lambda number, repo: {"metadata": {"number": number, "baseRefName": "dev"}},
    )
    monkeypatch.setattr(update_pr_descriptions, "generate_draft", lambda *args, **kwargs: make_draft())
    monkeypatch.setattr(
        update_pr_descriptions,
        "detect_orphaned_commits",
        lambda metadata, repo: [
            make_orphaned("keep001", subject="fix(frontend): show preview button"),
            make_orphaned("graph01", subject="chore: updated graphify graph"),
        ],
    )
    changed = {"keep001": ["frontend/src/App.vue"], "graph01": ["graphify-out/graph.json"]}
    monkeypatch.setattr(update_pr_descriptions, "commit_changed_paths", lambda sha: changed[sha])
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "634", "--draft", "--include-orphaned"])

    assert update_pr_descriptions.main() == 0
    written = (tmp_path / "PR_634.txt").read_text(encoding="utf-8")
    assert "`keep001`" in written
    assert "`graph01`" not in written
    assert "Filtered 1 housekeeping commit(s): generated-graph 1." in written
    assert "2 orphaned commit(s) for PR #634: 1 listed, 1 filtered (generated-graph 1)." in capsys.readouterr().err


def test_show_all_orphaned_lists_filtered_commits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    monkeypatch.setattr(update_pr_descriptions, "configure_copilot_environment", lambda model: ("test-model", {}))
    monkeypatch.setattr(
        update_pr_descriptions,
        "load_pr_context",
        lambda number, repo: {"metadata": {"number": number, "baseRefName": "dev"}},
    )
    monkeypatch.setattr(update_pr_descriptions, "generate_draft", lambda *args, **kwargs: make_draft())
    monkeypatch.setattr(
        update_pr_descriptions,
        "detect_orphaned_commits",
        lambda metadata, repo: [make_orphaned("graph01", subject="chore: updated graphify graph")],
    )
    monkeypatch.setattr(update_pr_descriptions, "commit_changed_paths", lambda sha: ["graphify-out/graph.json"])
    monkeypatch.setattr(
        sys,
        "argv",
        ["update_pr_descriptions.py", "634", "--draft", "--include-orphaned", "--show-all-orphaned"],
    )

    assert update_pr_descriptions.main() == 0
    written = (tmp_path / "PR_634.txt").read_text(encoding="utf-8")
    assert "`graph01`" in written
    assert "Filtered" not in written


def test_include_orphaned_requires_draft_mode(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--publish", "--include-orphaned"])

    assert update_pr_descriptions.main() == 2
    assert "--include-orphaned can only be used with --draft or --update-promotion." in capsys.readouterr().err


def test_show_all_orphaned_requires_include_orphaned(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--draft", "--show-all-orphaned"])

    assert update_pr_descriptions.main() == 2
    assert "--show-all-orphaned requires --include-orphaned." in capsys.readouterr().err


def test_included_pull_requests_use_the_promotions_own_base_not_the_current_branch_tip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later promotion must not hide pull requests carried by an earlier one."""
    merged_into_source = [
        {"number": 626, "title": "Carried by this promotion", "mergedAt": "2026-10-29T17:59:16Z", "mergeCommit": {"oid": "carried"}},
        {"number": 634, "title": "Merged after this promotion", "mergedAt": "2026-11-01T09:54:32Z", "mergeCommit": {"oid": "later"}},
        {"number": 604, "title": "Already in the target", "mergedAt": "2026-10-24T21:31:12Z", "mergeCommit": {"oid": "already"}},
    ]
    monkeypatch.setattr(update_pr_descriptions, "run_command", lambda *args, **kwargs: json.dumps(merged_into_source))
    commits = {
        # The promotion's own base commit already contained the older pull request.
        "base-oid": {"already"},
        # The promotion's merge commit contained only one of the two newer pull requests.
        "promotion-merge": {"already", "carried"},
        # The current target branch now contains everything, including the later pull request.
        "origin/staging": {"already", "carried", "later"},
    }
    monkeypatch.setattr(update_pr_descriptions, "local_commit_set", lambda ref: commits.get(ref))
    metadata = {
        "number": 627,
        "headRefName": "dev",
        "baseRefName": "staging",
        "baseRefOid": "base-oid",
        "mergedAt": "2026-10-29T18:04:35Z",
        "mergeCommit": {"oid": "promotion-merge"},
    }

    included = update_pr_descriptions.list_included_pull_requests(metadata, None)

    assert [record["number"] for record in included] == [626]


def test_promotion_draft_lists_included_pull_requests_and_issue_references() -> None:
    metadata = {"headRefName": "dev", "baseRefName": "staging", "url": "https://github.com/owner/repo/pull/627"}
    included = [
        {"number": 626, "title": "Enhance cached value reference UX", "closingIssuesReferences": [{"number": 612}]},
        {"number": 621, "title": "Simplify route inventory", "closingIssuesReferences": [{"number": 610}]},
    ]

    draft = update_pr_descriptions.build_promotion_draft(metadata, included)

    assert draft["title"] == "chore: promote dev into staging"
    assert draft["body"].startswith(update_pr_descriptions.PROMOTION_MARKER)
    assert "- [#626](https://github.com/owner/repo/pull/626) Enhance cached value reference UX" in draft["body"]
    assert "- [#621](https://github.com/owner/repo/pull/621) Simplify route inventory" in draft["body"]
    assert "Closes #612\nCloses #610" in draft["body"]
    assert "Linked issues" not in draft["body"]
    included_section = draft["body"].split("## Included PRs", 1)[1].split("##", 1)[0]
    assert "#612" not in included_section
    assert "#610" not in included_section
    assert "## User-facing release note\n\nNone - no user-visible change." in draft["body"]


def test_collect_issue_numbers_reads_keywords_from_a_dev_pull_request_body() -> None:
    # GitHub records no closing reference for a pull request into `dev`, so the keyword in
    # the body is the only source for the issue the change resolves.
    included = [
        {
            "number": 733,
            "title": "Close resolved issues when a promotion reaches main",
            "closingIssuesReferences": [],
            "body": "## Summary\n\nCarried the closing references forward.\n\nCloses #732\n\n## Validation\n\n- pytest: all passed\n",
        }
    ]

    assert update_pr_descriptions.collect_issue_numbers(included) == [732]


def test_collect_issue_numbers_ignores_prose_that_mentions_a_keyword() -> None:
    included = [
        {
            "number": 697,
            "closingIssuesReferences": [],
            "body": "## Summary\n\nThe PR body states this fixes #695; the linked issue details were not available.\n",
        }
    ]

    assert update_pr_descriptions.collect_issue_numbers(included) == []


def test_collect_issue_numbers_merges_recorded_references_and_body_keywords() -> None:
    included = [
        {"number": 1, "closingIssuesReferences": [{"number": 5}], "body": "## Summary\n\nCloses #5, #6\n"},
        {"number": 2, "closingIssuesReferences": [], "body": "## Summary\n\nfixes: #7\n"},
    ]

    assert update_pr_descriptions.collect_issue_numbers(included) == [5, 6, 7]


def test_promotion_draft_lists_an_issue_resolved_by_an_included_body() -> None:
    metadata = {"headRefName": "dev", "baseRefName": "staging", "url": "https://github.com/owner/repo/pull/740"}
    included = [{"number": 733, "title": "Carried", "closingIssuesReferences": [], "body": "## Summary\n\nCloses #732\n"}]

    draft = update_pr_descriptions.build_promotion_draft(metadata, included)

    assert "\nCloses #732\n" in draft["body"]


def test_build_draft_uses_branch_history_for_promotions_without_a_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        update_pr_descriptions,
        "generate_draft",
        lambda *args, **kwargs: pytest.fail("promotion draft consulted a model"),
    )
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_included_pull_requests",
        lambda metadata, repo: [{"number": 626, "title": "Carried"}],
    )
    context = {"metadata": {"headRefName": "dev", "baseRefName": "staging", "url": "https://github.com/o/r/pull/9"}}

    draft = update_pr_descriptions.build_draft(context, None, repo=None)

    assert "#626" in draft["body"]


def test_included_prs_overrides_detection_for_a_promotion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_included_pull_requests",
        lambda metadata, repo: pytest.fail("detection ran despite --included-prs"),
    )
    monkeypatch.setattr(
        update_pr_descriptions,
        "fetch_pull_requests",
        lambda numbers, repo: [{"number": number, "title": ""} for number in numbers],
    )
    context = {"metadata": {"headRefName": "dev", "baseRefName": "staging", "url": "https://github.com/o/r/pull/9"}}

    draft = update_pr_descriptions.build_draft(context, None, included_prs=[621, 626])

    assert "#621" in draft["body"]
    assert "#626" in draft["body"]


def test_parse_included_prs_accepts_comma_separated_numbers_and_ranges() -> None:
    assert update_pr_descriptions.parse_included_prs("755, 758,760-762") == [755, 758, 760, 761, 762]


@pytest.mark.parametrize("value", ["", " , ", "755,abc", "755,,x"])
def test_parse_included_prs_rejects_invalid_values(value: str) -> None:
    with pytest.raises(ValueError, match="Invalid PR number or range"):
        update_pr_descriptions.parse_included_prs(value)


def test_included_prs_draft_lists_titles_and_closing_issues(monkeypatch: pytest.MonkeyPatch) -> None:
    records = {
        621: {"number": 621, "title": "Add first change", "body": "## Summary\n\nCloses #700\n", "closingIssuesReferences": []},
        626: {"number": 626, "title": "Add second change", "body": "", "closingIssuesReferences": [{"number": 701}]},
    }
    commands: list[list[str]] = []

    def fake_run_command(command: list[str], **_: object) -> str:
        commands.append(command)
        return json.dumps(records[int(command[3])])

    monkeypatch.setattr(update_pr_descriptions, "run_command", fake_run_command)
    context = {"metadata": {"headRefName": "staging", "baseRefName": "main", "url": "https://github.com/o/r/pull/9"}}

    draft = update_pr_descriptions.build_draft(context, None, repo="o/r", included_prs=[621, 626])

    assert "Add first change" in draft["body"]
    assert "Add second change" in draft["body"]
    assert "Closes #700" in draft["body"]
    assert "Closes #701" in draft["body"]
    assert all(command[:3] == ["gh", "pr", "view"] and command[-2:] == ["--repo", "o/r"] for command in commands)


def test_included_prs_draft_lists_unreadable_pull_request_by_number(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_run_command(command: list[str], **_: object) -> str:
        raise update_pr_descriptions.CommandError("not found")

    monkeypatch.setattr(update_pr_descriptions, "run_command", failing_run_command)
    context = {"metadata": {"headRefName": "staging", "baseRefName": "main", "url": "https://github.com/o/r/pull/9"}}

    draft = update_pr_descriptions.build_draft(context, None, included_prs=[621])

    assert "#621" in draft["body"]


def test_promotion_draft_accepts_a_trailing_orphaned_commit_record() -> None:
    metadata = {"headRefName": "dev", "baseRefName": "staging", "url": "https://github.com/owner/repo/pull/627"}
    draft = update_pr_descriptions.build_promotion_draft(metadata, [{"number": 626, "title": "Carried"}])

    with_orphaned = update_pr_descriptions.attach_detected_commits(
        draft,
        {"number": 627},
        None,
        True,
    )

    assert draft["body"] == update_pr_descriptions.replace_orphaned_section(with_orphaned["body"], "")


def test_included_prs_requires_draft_mode(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "627", "--publish", "--included-prs", "621"])

    assert update_pr_descriptions.main() == 2
    assert "--included-prs can only be used with --draft or --update-promotion." in capsys.readouterr().err


PROMOTION_METADATA = {
    "number": 802,
    "headRefName": "staging",
    "baseRefName": "main",
    "body": "<!-- promotion-pr -->\nDescription pending.",
    "url": "https://github.com/o/r/pull/802",
}


def test_update_promotion_writes_description_to_github_without_a_draft_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    published: list[tuple[int, dict[str, str]]] = []
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda command: f"/usr/bin/{command}")
    monkeypatch.setattr(update_pr_descriptions, "load_pr_context", lambda number, repo: {"metadata": dict(PROMOTION_METADATA)})
    monkeypatch.setattr(
        update_pr_descriptions,
        "fetch_pull_requests",
        lambda numbers, repo: [{"number": number, "title": f"Change {number}"} for number in numbers],
    )
    monkeypatch.setattr(update_pr_descriptions, "publish_draft", lambda number, draft, repo: published.append((number, draft)))
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "802", "--update-promotion", "--included-prs", "792,794"])

    assert update_pr_descriptions.main() == 0

    assert [number for number, _ in published] == [802]
    assert "Change 792" in published[0][1]["body"] and "Change 794" in published[0][1]["body"]
    assert not list(tmp_path.iterdir())
    assert "Updated the description of promotion PR #802 on GitHub." in capsys.readouterr().out


def test_update_promotion_refuses_a_change_pull_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda command: f"/usr/bin/{command}")
    monkeypatch.setattr(
        update_pr_descriptions,
        "load_pr_context",
        lambda number, repo: {"metadata": {"number": number, "headRefName": "fix/x", "baseRefName": "dev", "body": ""}},
    )
    monkeypatch.setattr(update_pr_descriptions, "publish_draft", lambda *args: pytest.fail("a change PR was published"))
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "799", "--update-promotion"])

    assert update_pr_descriptions.main() == 1

    assert "PR #799 is not a promotion PR" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


PREAMBLE_RESPONSE = """I have reviewed the full diff, metadata, and template. This is a feature PR
(feature-branch -> dev), not a promotion PR, and no CI results are available.

Migrate projects to a folder-based layout
<<<PR_DESCRIPTION_BODY>>>
""" + VALID_BODY


def test_parse_copilot_response_takes_the_last_line_when_the_model_narrates_first() -> None:
    draft = update_pr_descriptions.parse_copilot_response(PREAMBLE_RESPONSE)

    assert draft["title"] == "Migrate projects to a folder-based layout"


@pytest.mark.parametrize(
    ("preamble", "expected"),
    [
        ("Add a validation check", "Add a validation check"),
        ("Title: Add a validation check", "Add a validation check"),
        ("**Title:** Add a validation check", "Add a validation check"),
        ("## Title: Add a validation check", "Add a validation check"),
        ('"Add a validation check"', "Add a validation check"),
        ("`Add a validation check`", "Add a validation check"),
        ("**Add a validation check**", "Add a validation check"),
        ("Title: **Add a validation check**", "Add a validation check"),
    ],
)
def test_parse_copilot_response_normalises_labels_and_wrapping(preamble: str, expected: str) -> None:
    response = f"{preamble}\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"

    assert update_pr_descriptions.parse_copilot_response(response)["title"] == expected


def test_parse_copilot_response_reports_a_missing_separator_with_the_length() -> None:
    with pytest.raises(ValueError, match="without the separator"):
        update_pr_descriptions.parse_copilot_response("Only a title and no separator")


def test_parse_copilot_response_keeps_a_title_at_the_length_limit() -> None:
    title = "a" * update_pr_descriptions.TITLE_LENGTH_LIMIT
    response = f"{title}\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"

    assert update_pr_descriptions.parse_copilot_response(response)["title"] == title


@pytest.mark.parametrize(
    ("case", "title", "expected"),
    [
        ("empty", "", "Generated title is empty."),
        ("multiline", "First line\nSecond line", "spans 2 line(s) instead of one"),
        ("long", "a" * 72, "is 72 characters; the limit is 71"),
        ("period", "Add a validation check.", "ends with a period"),
        ("ok", "Add a validation check", None),
    ],
)
def test_describe_title_problem_names_the_single_failing_condition(case: str, title: str, expected: str | None) -> None:
    problem = update_pr_descriptions.describe_title_problem(title)

    if expected is None:
        assert problem is None
    else:
        assert problem is not None
        assert expected in problem, case


def test_validate_draft_raises_only_the_matching_title_problem() -> None:
    with pytest.raises(ValueError, match="is 72 characters"):
        update_pr_descriptions.validate_draft({"title": "a" * 72, "body": VALID_BODY})

    with pytest.raises(ValueError, match="ends with a period"):
        update_pr_descriptions.validate_draft({"title": "Add a check.", "body": VALID_BODY})


def test_validate_draft_names_unexpected_headings() -> None:
    body = VALID_BODY.replace("## Validation", "## Extra")

    with pytest.raises(ValueError, match="Found: ## Summary, ## User-facing release note, ## Upgrade notes, ## Extra"):
        update_pr_descriptions.validate_draft({"title": "Example PR title", "body": body})


def test_validate_draft_names_headings_without_content() -> None:
    body = VALID_BODY.replace("None - no user action required.", "")

    with pytest.raises(ValueError, match="has no content under: ## Upgrade notes"):
        update_pr_descriptions.validate_draft({"title": "Example PR title", "body": body})


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # No clause boundary: keep whole words only.
        (
            "Share target models across projects via shared/target-models directory and validate each reference",
            "Share target models across projects via shared/target-models directory",
        ),
        # " and " after a comma would leave a dangling list, so the word boundary is used.
        (
            "Add support for reading, writing, and validating whole project directories including metadata",
            "Add support for reading, writing, and validating whole project",
        ),
        # " and " after a complete clause is a good cut.
        (
            "Migrate projects to per-folder structure and split ProjectService into focused collaborators",
            "Migrate projects to per-folder structure",
        ),
        # A colon introduces an explanation, so cutting before it keeps the main clause.
        (
            "Refactor the validation pipeline: collect all issues first, then report them together",
            "Refactor the validation pipeline",
        ),
    ],
)
def test_shorten_title_cuts_at_a_readable_boundary(title: str, expected: str) -> None:
    assert update_pr_descriptions.shorten_title(title) == expected


def test_shorten_title_never_ends_mid_word_or_with_punctuation() -> None:
    title = "Add " + " ".join(["wordy"] * 30)

    shortened = update_pr_descriptions.shorten_title(title)

    assert len(shortened) <= update_pr_descriptions.TITLE_LENGTH_LIMIT
    assert shortened.endswith("wordy")
    assert not shortened.endswith((".", ",", ";", ":"))


def test_shorten_title_keeps_a_title_that_already_fits() -> None:
    assert update_pr_descriptions.shorten_title("Add a validation check") == "Add a validation check"


def test_repair_title_removes_trailing_punctuation_and_reports_it() -> None:
    title, notes = update_pr_descriptions.repair_title("Add a validation check.")

    assert title == "Add a validation check"
    assert any("trailing punctuation" in note for note in notes)


def test_repair_title_collapses_whitespace_and_reports_it() -> None:
    title, notes = update_pr_descriptions.repair_title("Add   a\tvalidation check")

    assert title == "Add a validation check"
    assert any("whitespace" in note for note in notes)


def test_repair_title_shortens_an_over_long_title_and_reports_both_lengths() -> None:
    title, notes = update_pr_descriptions.repair_title("a" * 40 + " " + "b" * 60)

    assert len(title) <= update_pr_descriptions.TITLE_LENGTH_LIMIT
    assert any("shortened the title from 101 to" in note for note in notes)


def test_repair_title_leaves_a_usable_title_alone() -> None:
    title, notes = update_pr_descriptions.repair_title("Add a validation check")

    assert title == "Add a validation check"
    assert notes == []


def test_parse_copilot_response_repairs_an_over_long_title_and_warns(
    capsys: pytest.CaptureFixture[str],
) -> None:
    title = "Share target models across projects via shared/target-models directory and validate each reference"
    response = f"{title}\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"

    draft = update_pr_descriptions.parse_copilot_response(response)

    assert len(draft["title"]) <= update_pr_descriptions.TITLE_LENGTH_LIMIT
    assert draft["title"] == "Share target models across projects via shared/target-models directory"
    assert "Warning: shortened the title" in capsys.readouterr().err


def test_parse_copilot_response_does_not_warn_for_a_usable_title(capsys: pytest.CaptureFixture[str]) -> None:
    response = f"Add a validation check\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"

    update_pr_descriptions.parse_copilot_response(response)

    assert capsys.readouterr().err == ""


def test_a_repaired_title_survives_the_draft_file_round_trip() -> None:
    title = "Share target models across projects via shared/target-models directory and validate each reference"
    response = f"{title}\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"

    draft = update_pr_descriptions.parse_copilot_response(response)

    assert update_pr_descriptions.parse_draft_file(update_pr_descriptions.serialize_draft_file(draft)) == draft


OSC8_LINK = "\x1b]8;id=md-1abc;https://github.com/o/r/issues/421\x07#421\x1b]8;;\x07"


def test_strip_terminal_escapes_removes_osc8_hyperlink_wrapping() -> None:
    text = f"fixes {OSC8_LINK} and #526"

    assert update_pr_descriptions.strip_terminal_escapes(text) == "fixes #421 and #526"


def test_strip_terminal_escapes_removes_colour_codes() -> None:
    assert update_pr_descriptions.strip_terminal_escapes("\x1b[1mbold\x1b[0m text") == "bold text"


def test_strip_terminal_escapes_keeps_newlines_and_tabs() -> None:
    text = "line one\nline\ttwo"

    assert update_pr_descriptions.strip_terminal_escapes(text) == text


def test_strip_terminal_escapes_removes_stray_control_characters() -> None:
    assert update_pr_descriptions.strip_terminal_escapes("a\x07b\x00c\x7fd") == "abcd"


def test_parse_copilot_response_strips_escape_sequences_from_the_body() -> None:
    body = VALID_BODY.replace("Changed.", f"Changed {OSC8_LINK}.")
    response = f"Add a validation check\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{body}"

    draft = update_pr_descriptions.parse_copilot_response(response)

    assert "\x1b" not in draft["body"]
    assert "\x07" not in draft["body"]
    assert "Changed #421." in draft["body"]


def test_parse_copilot_response_strips_escape_sequences_from_the_title() -> None:
    response = f"Add {OSC8_LINK} support\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"

    draft = update_pr_descriptions.parse_copilot_response(response)

    assert draft["title"] == "Add #421 support"


def test_parse_draft_file_strips_escape_sequences_from_an_existing_file() -> None:
    body = VALID_BODY.replace("Changed.", f"Changed {OSC8_LINK}.")
    content = update_pr_descriptions.serialize_draft_file({"title": "Example PR title", "body": body})

    draft = update_pr_descriptions.parse_draft_file(content)

    assert "\x1b" not in draft["body"]
    assert "Changed #421." in draft["body"]


def test_clean_draft_file_rewrites_a_file_that_contains_escape_sequences(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    body = VALID_BODY.replace("Changed.", f"Changed {OSC8_LINK}.")
    (tmp_path / "PR_528.txt").write_text(
        update_pr_descriptions.serialize_draft_file({"title": "Example PR title", "body": body}),
        encoding="utf-8",
    )

    changed, description = update_pr_descriptions.clean_draft_file(528)

    assert changed is True
    assert "removed 2 escape sequence(s)" in description
    assert "\x1b" not in (tmp_path / "PR_528.txt").read_text(encoding="utf-8")


def test_clean_draft_file_reports_a_clean_file_without_rewriting_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    path = tmp_path / "PR_528.txt"
    path.write_text(update_pr_descriptions.serialize_draft_file(make_draft()), encoding="utf-8")
    before = path.stat().st_mtime_ns

    changed, description = update_pr_descriptions.clean_draft_file(528)

    assert changed is False
    assert description == "already clean"
    assert path.stat().st_mtime_ns == before


def test_clean_draft_file_leaves_an_unparseable_file_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    path = tmp_path / "PR_528.txt"
    path.write_text("hand edited, not a draft\n", encoding="utf-8")

    changed, description = update_pr_descriptions.clean_draft_file(528)

    assert changed is False
    assert "left unchanged" in description
    assert path.read_text(encoding="utf-8") == "hand edited, not a draft\n"


def test_clean_draft_file_reports_a_missing_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)

    changed, description = update_pr_descriptions.clean_draft_file(528)

    assert changed is False
    assert "no draft file" in description


def test_clean_drafts_mode_reports_each_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(update_pr_descriptions, "PR_DRAFTS_DIR", tmp_path)
    body = VALID_BODY.replace("Changed.", f"Changed {OSC8_LINK}.")
    (tmp_path / "PR_528.txt").write_text(
        update_pr_descriptions.serialize_draft_file({"title": "Example PR title", "body": body}),
        encoding="utf-8",
    )
    (tmp_path / "PR_529.txt").write_text(update_pr_descriptions.serialize_draft_file(make_draft()), encoding="utf-8")
    monkeypatch.setattr(update_pr_descriptions.shutil, "which", lambda _: "/usr/bin/fake")
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "528-529", "--clean-drafts"])

    assert update_pr_descriptions.main() == 0
    captured = capsys.readouterr()
    assert "PR #528: removed 2 escape sequence(s)" in captured.out
    assert "PR #529: already clean" in captured.out
    assert "Cleaned 1 of 2 draft file(s)." in captured.err


PR_477_BASE = "f85fad0c85398d889ffd2d277d345276b9561070"


def test_local_pr_diff_is_skipped_when_the_commits_are_not_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "local_commit_exists", lambda oid: False)

    assert update_pr_descriptions.local_pr_diff("base", "head") is None


def test_local_pr_diff_excludes_generated_graph_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "local_commit_exists", lambda oid: True)
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> CompletedProcess[str]:
        commands.append(command)
        return CompletedProcess(command, 0, stdout="diff --git a/app.py b/app.py\n", stderr="")

    monkeypatch.setattr(update_pr_descriptions.subprocess, "run", fake_run)

    diff = update_pr_descriptions.local_pr_diff("base", "head")

    assert diff == "diff --git a/app.py b/app.py\n"
    assert commands[0][:3] == ["git", "diff", "base...head"]
    assert ":(exclude)graphify-out" in commands[0]


def test_local_pr_diff_returns_none_when_git_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "local_commit_exists", lambda oid: True)
    monkeypatch.setattr(
        update_pr_descriptions.subprocess,
        "run",
        lambda command, **kwargs: CompletedProcess(command, 128, stdout="", stderr="fatal"),
    )

    assert update_pr_descriptions.local_pr_diff("base", "head") is None


def test_load_pr_diff_prefers_the_local_diff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_pr_descriptions, "local_pr_diff", lambda base, head: "local patch")
    monkeypatch.setattr(
        update_pr_descriptions,
        "run_command",
        lambda *args, **kwargs: pytest.fail("gh pr diff was called despite a local diff"),
    )

    diff, source = update_pr_descriptions.load_pr_diff(477, {"baseRefOid": "b", "headRefOid": "h"}, None)

    assert diff == "local patch"
    assert "local git diff" in source


def test_load_pr_diff_falls_back_when_gh_refuses_a_large_pull_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 300-file limit must not fail the draft; changed paths still reach the model."""
    monkeypatch.setattr(update_pr_descriptions, "local_pr_diff", lambda base, head: None)

    def refuse_diff(*args: object, **kwargs: object) -> str:
        raise update_pr_descriptions.CommandError(
            "Command failed (gh pr diff): could not find pull request diff: HTTP 406: "
            "Sorry, the diff exceeded the maximum number of files (300)."
        )

    monkeypatch.setattr(update_pr_descriptions, "run_command", refuse_diff)
    metadata = {"files": [{"path": "backend/app.py"}, {"path": "frontend/src/App.vue"}]}

    diff, source = update_pr_descriptions.load_pr_diff(477, metadata, None)

    assert "only the changed paths are listed" in diff
    assert "- backend/app.py" in diff
    assert "- frontend/src/App.vue" in diff
    assert "HTTP 406" in diff
    assert "changed paths only" in source


def test_load_pr_context_uses_the_paginated_file_list_when_the_metadata_list_is_truncated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`gh pr view --json files` caps at 100 entries, which would hide extra files."""
    metadata = {
        "number": 477,
        "changedFiles": 150,
        "files": [{"path": f"file_{index}.py"} for index in range(100)],
        "closingIssuesReferences": [],
    }
    monkeypatch.setattr(update_pr_descriptions, "run_command", lambda *args, **kwargs: json.dumps(metadata))
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_pull_request_files",
        lambda number, repo: [{"path": f"file_{index}.py"} for index in range(150)],
    )
    monkeypatch.setattr(update_pr_descriptions, "load_pr_diff", lambda number, meta, repo: ("patch", "test"))
    monkeypatch.setattr(update_pr_descriptions, "get_issue_context", lambda references, repo: [])

    context = update_pr_descriptions.load_pr_context(477, None)

    assert len(context["metadata"]["files"]) == 150


def test_load_pr_context_keeps_the_metadata_file_list_when_it_is_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metadata = {"number": 549, "changedFiles": 2, "files": [{"path": "a.py"}, {"path": "b.py"}], "closingIssuesReferences": []}
    monkeypatch.setattr(update_pr_descriptions, "run_command", lambda *args, **kwargs: json.dumps(metadata))
    monkeypatch.setattr(
        update_pr_descriptions,
        "list_pull_request_files",
        lambda number, repo: pytest.fail("paginated file list was requested unnecessarily"),
    )
    monkeypatch.setattr(update_pr_descriptions, "load_pr_diff", lambda number, meta, repo: ("patch", "test"))
    monkeypatch.setattr(update_pr_descriptions, "get_issue_context", lambda references, repo: [])

    context = update_pr_descriptions.load_pr_context(549, None)

    assert len(context["metadata"]["files"]) == 2


def test_load_pr_context_reports_the_diff_source_in_the_rendered_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        update_pr_descriptions,
        "INSTRUCTIONS_PATH",
        Path("/tmp/nonexistent-instructions.md"),
    )
    context = {"metadata": {}, "linked_issues": [], "diff": "patch", "diff_source": "local git diff", "omitted_generated_paths": []}
    monkeypatch.setattr(Path, "read_text", lambda self, encoding=None: "text")

    rendered = update_pr_descriptions.render_context(context)

    assert "## Diff source" in rendered
    assert "local git diff" in rendered


def test_generate_draft_retries_a_malformed_response(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    responses = iter(["no separator here", f"Add a check\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}"])
    monkeypatch.setattr(
        update_pr_descriptions,
        "request_copilot_response",
        lambda context, model: (next(responses), {}),
    )

    draft = update_pr_descriptions.generate_draft({}, None, attempts=2)

    assert draft["title"] == "Add a check"
    assert "retrying" in capsys.readouterr().err


def test_generate_draft_reports_the_last_error_after_all_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[int] = []
    monkeypatch.setattr(
        update_pr_descriptions,
        "request_copilot_response",
        lambda context, model: (attempts.append(1) or "no separator", {}),
    )

    with pytest.raises(ValueError, match="without the separator"):
        update_pr_descriptions.generate_draft({}, None, attempts=3)

    assert len(attempts) == 3


def test_generate_draft_does_not_retry_a_successful_response(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def respond(context: object, model: object) -> tuple[str, dict[str, str]]:
        calls.append(1)
        return f"Add a check\n{update_pr_descriptions.COPILOT_BODY_SEPARATOR}\n{VALID_BODY}", {}

    monkeypatch.setattr(update_pr_descriptions, "request_copilot_response", respond)

    update_pr_descriptions.generate_draft({}, None, attempts=3)

    assert len(calls) == 1


def test_main_rejects_zero_attempts(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["update_pr_descriptions.py", "477", "--draft", "--attempts", "0"])

    assert update_pr_descriptions.main() == 2
    assert "--attempts must be at least 1." in capsys.readouterr().err


def _fake_merged_pull_requests(monkeypatch: pytest.MonkeyPatch, by_base: dict[str, list[dict]]) -> None:
    """Answer `gh pr list --base <branch>` with only the JSON fields asked for, as GitHub does."""

    def run_command(command: list[str], **_: object) -> str:
        fields = command[command.index("--json") + 1].split(",")
        records = by_base.get(command[command.index("--base") + 1], [])
        return json.dumps([{key: value for key, value in record.items() if key in fields} for record in records])

    monkeypatch.setattr(update_pr_descriptions, "run_command", run_command)


STAGING_PROMOTION = {
    "number": 1065,
    "title": "chore: promote dev into staging",
    "body": "<!-- promotion-pr -->",
    "headRefName": "dev",
    "baseRefName": "staging",
    "baseRefOid": "staging-before",
    "mergeCommit": {"oid": "promotion"},
    "mergedAt": "2026-12-23T09:36:00Z",
}


def test_staging_to_main_draft_expands_multiple_promotions_and_deduplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    shared_change = {
        "number": 1048,
        "title": "Shared change",
        "body": "## Summary\nShared change.\n\nCloses #741",
        "headRefName": "fix/shared",
        "baseRefName": "dev",
        "mergeCommit": {"oid": "shared"},
        "mergedAt": "2026-12-20T08:00:00Z",
    }
    first_change = {
        "number": 1063,
        "title": "First change",
        "body": "## Summary\nFirst change.\n\nCloses #742",
        "headRefName": "fix/first",
        "baseRefName": "dev",
        "mergeCommit": {"oid": "first"},
        "mergedAt": "2026-12-21T08:00:00Z",
    }
    second_change = {
        "number": 1070,
        "title": "Second change",
        "body": "## Summary\nSecond change.\n\nCloses #743",
        "headRefName": "fix/second",
        "baseRefName": "dev",
        "mergeCommit": {"oid": "second"},
        "mergedAt": "2026-12-22T08:00:00Z",
    }
    first_promotion = STAGING_PROMOTION | {
        "number": 1065,
        "baseRefOid": "staging-before-first",
        "mergeCommit": {"oid": "promotion-first"},
        "mergedAt": "2026-12-22T10:00:00Z",
    }
    second_promotion = STAGING_PROMOTION | {
        "number": 1080,
        "baseRefOid": "staging-before-second",
        "mergeCommit": {"oid": "promotion-second"},
        "mergedAt": "2026-12-23T09:00:00Z",
    }
    _fake_merged_pull_requests(
        monkeypatch,
        {
            "staging": [first_promotion, second_promotion],
            "dev": [shared_change, first_change, second_change],
        },
    )
    commits = {
        "main-tip": set(),
        "staging-main-promotion": {"promotion-first", "promotion-second"},
        "staging-before-first": set(),
        "staging-before-second": set(),
        "promotion-first": {"shared", "first"},
        "promotion-second": {"shared", "second"},
    }
    monkeypatch.setattr(update_pr_descriptions, "local_commit_set", commits.get)

    context = {
        "metadata": {
            "body": update_pr_descriptions.PROMOTION_MARKER,
            "headRefName": "staging",
            "baseRefName": "main",
            "baseRefOid": "main-tip",
            "mergeCommit": {"oid": "staging-main-promotion"},
            "url": "https://github.com/humlab-sead/sead_shape_shifter/pull/1090",
        }
    }
    draft = update_pr_descriptions.build_draft(context, None)
    included_section = draft["body"].split("## Included PRs", 1)[1].split("## User-facing release note", 1)[0]

    included_positions = [included_section.index(f"- [#{number}]") for number in (1048, 1063, 1070)]
    assert included_positions == sorted(included_positions)
    assert included_section.count("- [#1048]") == 1
    assert "#1065" not in included_section
    assert "#1080" not in included_section
    assert "Closes #741" in draft["body"]
    assert "Closes #742" in draft["body"]
    assert "Closes #743" in draft["body"]


def test_promotion_falls_back_to_its_included_pr_section(monkeypatch: pytest.MonkeyPatch) -> None:
    promotion = STAGING_PROMOTION | {
        "body": (
            f"{update_pr_descriptions.PROMOTION_MARKER}\n\n## Included PRs\n\n"
            "- [#1063](https://github.com/humlab-sead/sead_shape_shifter/pull/1063) Second change\n"
            "- #1048 First change\n"
        )
    }
    _fake_merged_pull_requests(monkeypatch, {"staging": [promotion], "dev": []})
    commits = {
        "main-tip": set(),
        "staging-main-promotion": {"promotion"},
        "staging-before": set(),
        "promotion": set(),
    }
    monkeypatch.setattr(update_pr_descriptions, "local_commit_set", commits.get)

    fetched_numbers: list[int] = []
    records = {
        1048: {"number": 1048, "title": "First change", "mergedAt": "2026-12-21T08:00:00Z"},
        1063: {"number": 1063, "title": "Second change", "mergedAt": "2026-12-22T08:00:00Z"},
    }

    def fetch_pull_requests(numbers: list[int], repo: str | None) -> list[dict]:
        fetched_numbers.extend(numbers)
        return [records[number] for number in numbers]

    monkeypatch.setattr(update_pr_descriptions, "fetch_pull_requests", fetch_pull_requests)

    included = update_pr_descriptions.list_included_pull_requests(
        {
            "headRefName": "staging",
            "baseRefName": "main",
            "baseRefOid": "main-tip",
            "mergeCommit": {"oid": "staging-main-promotion"},
        },
        None,
    )

    assert fetched_numbers == [1063, 1048]
    assert [record["number"] for record in included] == [1048, 1063]


def test_promotion_that_cannot_be_expanded_stays_in_the_list(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_merged_pull_requests(monkeypatch, {"staging": [STAGING_PROMOTION]})
    monkeypatch.setattr(update_pr_descriptions, "local_commit_set", {"main-tip": set()}.get)

    included = update_pr_descriptions.list_included_pull_requests(
        {"headRefName": "staging", "baseRefName": "main", "baseRefOid": "main-tip"}, None
    )

    assert [record["number"] for record in included] == [1065]
