#!/usr/bin/env python3
"""Move a proposal under docs/proposals, repair links and the index, and commit the move.

Without --apply the script changes nothing. It prints the planned move, the document's current
status block, and anything that needs a decision. With --apply it moves the files and commits.

What it does:
- Rewrites relative Markdown links inside the moved files and links to them from other Markdown
  files. A link is changed only when the move would break it.
- Replaces the full old path (docs/proposals/...) in Markdown text.
- Updates docs/proposals/README.md when the destination is done, future, onhold or archive. It handles
  an index with a table per status, an index with one table, and an index that is a list.
- Optionally updates the "## Status" block from text on standard input.
- Refuses to change anything if the result would contain a broken link that was not broken before.

Uncommitted work is kept out of the commit. When a file already has unstaged edits, the script
applies its own change to both versions and stages only its own change. Untracked files are
moved or edited, but stay untracked.

The same script is used in sead_shape_shifter, sead_authority_service and sead_change_control. Keep
the copies identical.

Usage (from anywhere in the repository):
    move_proposal.py <SOURCE> <DESTINATION>
    move_proposal.py <SOURCE> <DESTINATION> --apply --status-stdin <<'EOF'
    - **Implemented** (merged in [PR #1](https://example.org/1)).
    EOF

SOURCE is a path or a topic name. DESTINATION is done, future, onhold, archive, subfolder, or a path.
archive always means docs/proposals/archive, also for a proposal inside another topic folder.
Uses only the standard library and Git.
"""

from __future__ import annotations

import argparse
import os
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

PROPOSALS = "docs/proposals"
INDEX = f"{PROPOSALS}/README.md"
ARCHIVE = f"{PROPOSALS}/archive"
STATUS_FOLDERS = ("done", "future", "onhold", "archive")
INDEX_SECTIONS = {"future": "## Future Proposals", "onhold": "## On Hold"}
# The first words of an entry in an index that is a list, as in "- [Title](path) — done; what it does".
LIST_STATES = {"done": "done", "future": "deferred", "onhold": "on hold", "archive": "archived"}
LIST_ENTRY = re.compile(r"^([-*] \[.+?\]\(([^)\s]+)\)\s+[—–-]\s+)(.*)$")
# Not searched or edited: records of past releases, and this skill's own examples.
EXCLUDED = ("CHANGELOG.md", "docs/whats-new/", ".agents/skills/move-proposal/")
MAX_LISTED = 15

INLINE_LINK = re.compile(r"(\]\(\s*<?)([^)<>\s]+)")
REFERENCE_LINK = re.compile(r"^( {0,3}\[[^\]]+\]:\s*<?)([^<>\s]+)")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
EXTERNAL = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|/|#)")


class MoveError(Exception):
    """A problem that stops the move before any file is changed."""


def git(root: Path, *args: str, data: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    """Runs a Git command in the repository and returns the completed process."""
    result = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, check=False)
    if check and result.returncode != 0:
        raise MoveError(f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result


def git_paths(root: Path, *args: str) -> list[str]:
    """Returns the NUL-separated paths printed by a Git command."""
    return [p for p in git(root, *args).stdout.decode().split("\0") if p]


@dataclass
class Move:
    """The files and folders to move, as repository-relative paths, and what exists on disk."""

    root: Path
    pairs: dict[str, str]
    _exists: dict[str, bool] = field(default_factory=dict)

    def new_path(self, path: str) -> str:
        """Returns where a path is after the move."""
        for old, new in self.pairs.items():
            if path == old or path.startswith(old + "/"):
                return new + path[len(old) :]
        return path

    def exists_before(self, path: str) -> bool:
        if path not in self._exists:
            self._exists[path] = (self.root / path).exists()
        return self._exists[path]

    def exists_after(self, path: str) -> bool:
        for old, new in self.pairs.items():
            if path == new or path.startswith(new + "/"):
                return self.exists_before(old + path[len(new) :])
            if new.startswith(path + "/"):
                return True
        moved = any(path == old or path.startswith(old + "/") for old in self.pairs)
        return not moved and self.exists_before(path)


def split_target(target: str) -> tuple[str, str]:
    """Splits a link target into its path and its query or fragment."""
    match = re.search(r"[?#]", target)
    return (target[: match.start()], target[match.start() :]) if match else (target, "")


def resolve(document: str, target_path: str) -> str:
    """Returns the repository-relative path that a relative link in a document points to."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(document), unquote(target_path)))


def relative_path(target: str, folder: str) -> str:
    """Returns the path from a folder to a target. Both are repository-relative; the target may be outside."""
    base = "/a/b/c/d/e/f"  # An invented absolute location, so the result does not depend on the current folder.
    return posixpath.relpath(posixpath.normpath(f"{base}/{target}"), posixpath.normpath(f"{base}/{folder}"))


def map_links(text: str, change: Callable[[str], str]) -> str:
    """Applies a function to every relative link target outside fenced code blocks."""

    def substitute(match: re.Match[str]) -> str:
        target = match.group(2)
        return match.group(1) + (target if EXTERNAL.match(target) else change(target))

    fence = ""
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        marker = FENCE.match(line)
        if marker and not fence:
            fence = marker.group(1)
        elif marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
            fence = ""
        elif not fence:
            lines[i] = REFERENCE_LINK.sub(substitute, INLINE_LINK.sub(substitute, line))
    return "".join(lines)


def old_path_pattern(path: str) -> re.Pattern[str]:
    """Matches a path as written in text, but not a longer name that starts the same way."""
    return re.compile(rf"(?<![\w/.-]){re.escape(path)}(?![\w-]|\.\w)")


def rewrite_paths(move: Move, document: str, text: str) -> str:
    """Returns the text with links and full old paths updated for the move."""
    new_document = move.new_path(document)

    def change(target: str) -> str:
        path, suffix = split_target(target)
        if not path:
            return target
        old_target = resolve(document, path)
        # A target that does not exist may not be a path at all, unless it clearly is one.
        if not path.startswith("../") and not move.exists_before(old_target):
            return target
        new_target = move.new_path(old_target)
        if resolve(new_document, path) == new_target:
            return target
        # Work on the encoded text of the link, so that escapes such as %20 are kept.
        encoded = posixpath.normpath(posixpath.join(posixpath.dirname(document), path))
        relative = relative_path(move.new_path(encoded), posixpath.dirname(new_document))
        if path.startswith("./") and not relative.startswith("../"):
            relative = "./" + relative
        return relative + ("/" if path.endswith("/") else "") + suffix

    text = map_links(text, change)
    for old, new in move.pairs.items():
        # Full paths, and the shorter "proposals/..." form used in link labels under docs/.
        for prefix in ("", "docs/"):
            text = old_path_pattern(old.removeprefix(prefix)).sub(new.removeprefix(prefix), text)
    return text


def broken_links(document: str, text: str, exists: Callable[[str], bool]) -> list[str]:
    """Returns the relative link targets in a document that do not exist."""
    broken: list[str] = []

    def inspect(target: str) -> str:
        path, _ = split_target(target)
        if path:
            if not exists(resolve(document, path)):
                broken.append(target)
        return target

    map_links(text, inspect)
    return broken


def status_span(lines: list[str]) -> tuple[int, int] | None:
    """Returns the line range between the "## Status" heading and the next heading of that level."""
    start = next((i + 1 for i, line in enumerate(lines) if re.match(r"## Status\s*$", line)), None)
    if start is None:
        return None
    end = next((i for i in range(start, len(lines)) if re.match(r"##? ", lines[i])), len(lines))
    return start, end


def list_items(lines: list[str]) -> list[list[str]]:
    """Groups lines into top-level list items, or paragraphs when there is no list."""
    items: list[list[str]] = []
    previous_blank = True
    for line in lines:
        if not line.strip():
            previous_blank = True
            continue
        if re.match(r"[-*] ", line) or (previous_blank and not line[0].isspace()) or not items:
            items.append([])
        items[-1].append(line)
        previous_blank = False
    return items


def update_status(text: str, new_status: str, replace_all: bool) -> str:
    """Updates the "## Status" block.

    By default the first new list item replaces the first existing one, and any others are added
    at the end of the list. With replace_all the new text replaces the whole block.
    """
    lines = text.splitlines(keepends=True)
    span = status_span(lines)
    if span is None:
        raise MoveError("the document has no '## Status' section to update")
    start, end = span
    new_lines = [line + "\n" for line in new_status.strip().splitlines() if not re.match(r"## Status\s*$", line)]
    while new_lines and not new_lines[0].strip():
        new_lines.pop(0)
    if not new_lines:
        raise MoveError("the new status text is empty")
    if any(re.match(r"##? ", line) for line in new_lines):
        raise MoveError("the new status text must not contain a heading")
    block = lines[start:end]
    if replace_all or not any(line.strip() for line in block):
        return "".join(lines[:start] + ["\n"] + new_lines + ["\n"] + lines[end:])

    first_new, *rest_new = list_items(new_lines)
    first_old = list_items(block)[0]
    at = next(i for i, line in enumerate(block) if line.strip())
    block[at : at + len(first_old)] = first_new
    last_bullet = max((i for i, line in enumerate(block) if re.match(r"[-*] ", line)), default=at)
    insert_at = last_bullet + 1
    while insert_at < len(block) and block[insert_at].strip():
        insert_at += 1
    block[insert_at:insert_at] = [line for item in rest_new for line in item]
    return "".join(lines[:start] + block + lines[end:])


def index_state(status_block: str) -> str:
    """Returns one short table cell that describes the first status item."""
    items = list_items(status_block.splitlines())
    text = " ".join(line.strip() for line in items[0]) if items else ""
    return re.sub(r"^[-*] ", "", text).replace("**", "").replace("|", "\\|") or "On hold"


def update_list_entry(line: str, document: str | None, destination: str) -> str:
    """Returns a list entry for the moved document with its first status words replaced.

    The status words are a short phrase before the first semicolon. Without one, the new status is
    added in front of the text. Any other line is returned unchanged.
    """
    entry = LIST_ENTRY.match(line)
    if not entry or EXTERNAL.match(entry.group(2)) or resolve(INDEX, split_target(entry.group(2))[0]) != document:
        return line
    words, separator, rest = entry.group(3).partition(";")
    text = rest.strip() if separator and len(words.split()) <= 4 else entry.group(3)
    return f"{entry.group(1)}{LIST_STATES[destination]}; {text}\n"


def update_index(text: str, moved_to: set[str], document: str | None, destination: str, state: str) -> tuple[str, list[str]]:
    """Updates the entries of moved proposals in the root index, and describes each change.

    Expects text whose links are already updated. A table row belongs to a moved proposal when the
    link in its first cell points into one of the new paths. The row is removed for done and archive,
    and otherwise moved to the table for the destination. When the index has no such table, the row
    stays and its Status cell is updated. In a list, only the entry for the main document changes.
    """
    lines = text.splitlines(keepends=True)
    section = INDEX_SECTIONS.get(destination)
    has_section = section in [line.strip() for line in lines]
    notes: list[str] = []
    rows: list[str] = []
    kept: list[str] = []
    current = ""
    header: list[str] = []
    for line in lines:
        if line.startswith("## "):
            current = line.strip()
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]] if line.startswith("|") else []
        header = (header or cells) if cells else []
        link = INLINE_LINK.search(cells[0]) if cells else None
        target = resolve(INDEX, split_target(link.group(2))[0]) if link and not EXTERNAL.match(link.group(2)) else ""
        if not any(target == new or target.startswith(new + "/") for new in moved_to) or current == section:
            changed = update_list_entry(line, document, destination)
            if changed != line:
                notes.append(f"the entry now reads: {changed.strip()}")
            kept.append(changed)
            continue
        where = current[3:] or "the table"
        if destination in ("done", "archive"):
            notes.append(f"removed the row {cells[0]} from {where}")
            continue
        if not has_section:
            if "Status" in header and len(cells) == len(header):
                cells[header.index("Status")] = state
                line = f"| {' | '.join(cells)} |\n"
                notes.append(f"updated the status of the row {cells[0]}")
            kept.append(line)
            continue
        rows.append(f"| {cells[0]} | {cells[-1]} |\n" if destination == "future" else f"| {cells[0]} | {state} | {cells[-1]} |\n")
        notes.append(f"moved the row {cells[0]} from {where} to {str(section)[3:]}")
    if rows:
        at = next(i for i, line in enumerate(kept) if line.strip() == section)
        end = next((i for i in range(at + 1, len(kept)) if kept[i].startswith("## ")), len(kept))
        last = max((i for i in range(at, end) if kept[i].startswith("|")), default=at)
        kept[last + 1 : last + 1] = rows
    return "".join(kept), notes


def find_source(root: Path, name: str) -> str:
    """Returns the repository-relative path of a proposal given as a path or a topic name."""
    folder = root / PROPOSALS
    clean = name.strip().rstrip("/")
    for candidate in (Path(clean), root / clean, folder / clean, folder / f"{clean}.md"):
        full = Path(os.path.normpath(candidate if candidate.is_absolute() else Path.cwd() / candidate))
        if full.exists() and full.is_relative_to(folder) and full != folder:
            return full.relative_to(root).as_posix()
    base = Path(clean).name
    stem = base.removesuffix(".md")
    names = {base, stem} if base == stem else {base}
    found = [p for p in folder.rglob("*") if p.name in names or (base == stem and p.name == f"{stem}.md")]
    # A folder and the document of the same name inside it are one proposal.
    found = [p for p in found if p.parent not in found]
    if len(found) == 1:
        return found[0].relative_to(root).as_posix()
    if found:
        raise MoveError(f"'{name}' matches several proposals: " + ", ".join(sorted(p.relative_to(root).as_posix() for p in found)))
    similar = sorted({p.relative_to(root).as_posix() for p in folder.rglob("*.md") if stem.lower() in p.name.lower()})[:MAX_LISTED]
    raise MoveError(f"no proposal named '{name}' under {PROPOSALS}" + (f"; similar: {', '.join(similar)}" if similar else ""))


def find_destination(root: Path, source: str, destination: str) -> str:
    """Returns the new repository-relative path for a source and a destination name or path."""
    parent, name = posixpath.split(source)
    if destination == "subfolder":
        if not name.endswith(".md"):
            raise MoveError(f"{source} is already a folder")
        return f"{parent}/{name.removesuffix('.md')}/{name}"
    if destination == "archive":
        if parent == ARCHIVE:
            raise MoveError(f"{source} is already in {ARCHIVE}/")
        return f"{ARCHIVE}/{name}"
    if destination in STATUS_FOLDERS:
        if posixpath.basename(parent) == destination:
            raise MoveError(f"{source} is already in {destination}/")
        if posixpath.basename(parent) in STATUS_FOLDERS:
            parent = posixpath.dirname(parent)
        return f"{parent}/{destination}/{name}"
    if "/" not in destination:
        raise MoveError(f"unknown destination '{destination}'; use done, future, onhold, archive, subfolder, or a path containing '/'")
    path = Path(destination)
    full = Path(os.path.normpath(path if path.is_absolute() else root / path))
    if not full.is_relative_to(root / PROPOSALS):
        raise MoveError(f"the destination must be under {PROPOSALS}/")
    result = full.relative_to(root).as_posix()
    into_folder = destination.endswith("/") or full.is_dir() or (name.endswith(".md") and full.suffix != ".md")
    return f"{result}/{name}" if into_folder and posixpath.basename(result) != name else result


def main_document(root: Path, source: str) -> str | None:
    """Returns the document that holds the proposal's status block."""
    if source.endswith(".md"):
        return source
    name = posixpath.basename(source)
    return next((f"{source}/{f}" for f in (f"{name}.md", "README.md") if (root / source / f).is_file()), None)


@dataclass
class Edit:
    """The new content of one file on disk and, when tracked, the content to stage."""

    path: str
    on_disk: bytes
    staged: bytes | None


def print_list(title: str, items: list[str], limit: int = MAX_LISTED) -> None:
    """Prints a titled list, shortened to a fixed number of items. Prints nothing for an empty list."""
    if items:
        print(f"\n{title}")
        for item in items[:limit]:
            print(f"  {item[:220]}")
        if len(items) > limit:
            print(f"  ... and {len(items) - limit} more")


def run(args: argparse.Namespace) -> int:
    """Plans the move, prints it, and carries it out when --apply is given."""
    top = subprocess.run(["git", "-C", args.repo, "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    if top.returncode != 0:
        raise MoveError(f"{args.repo} is not in a Git repository")
    root = Path(top.stdout.strip())

    source = find_source(root, args.source)
    destination = find_destination(root, source, args.destination)
    pairs = {source: destination}
    for extra in args.also:
        extra_source = find_source(root, extra)
        pairs[extra_source] = f"{posixpath.dirname(destination)}/{posixpath.basename(extra_source)}"
    for old, new in pairs.items():
        if (root / new).exists():
            raise MoveError(f"{new} already exists")
        if new.startswith(old + "/"):
            raise MoveError(f"cannot move {old} into itself")
    if len(set(pairs.values())) != len(pairs):
        raise MoveError("two sources have the same destination")
    move = Move(root, pairs)

    def inside(path: str) -> bool:
        return any(path == old or path.startswith(old + "/") for old in pairs)

    # Tracked files with their mode and blob ID. Symbolic links and submodules are not read.
    tracked: dict[str, tuple[str, str]] = {}
    for entry in git_paths(root, "ls-files", "-s", "-z"):
        info, path = entry.split("\t", 1)
        mode, blob, _ = info.split()
        tracked[path] = (mode, blob)
    untracked = git_paths(root, "ls-files", "-z", "--others", "--exclude-standard", "--", "docs")
    unstaged = set(git_paths(root, "diff-files", "--name-only", "-z"))
    staged_before = git_paths(root, "diff", "--cached", "--name-only", "-z")

    document = main_document(root, source)
    new_status = sys.stdin.read() if args.status_stdin or args.status_block_stdin else ""
    if (args.status_stdin or args.status_block_stdin) and not new_status.strip():
        raise MoveError("the new status text is empty")
    if new_status and not document:
        raise MoveError(f"no main document found in {source}, so there is no status to update")
    status_folder = posixpath.basename(posixpath.dirname(destination))
    index_target = status_folder if status_folder in STATUS_FOLDERS else ""
    state = ""
    topic = posixpath.basename(source).removesuffix(".md")
    where = "into a subfolder" if args.destination == "subfolder" else f"to {index_target or posixpath.dirname(destination)}"
    branch = git(root, "branch", "--show-current").stdout.decode().strip()
    new_branch = ""
    if args.new_branch_on and args.new_branch_on == branch and not args.no_commit:
        new_branch = "chore/move-" + re.sub(r"[^a-z0-9]+", "-", f"{topic} {where}".lower()).strip("-")
        if git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{new_branch}", check=False).returncode == 0:
            raise MoveError(f"the branch {new_branch} already exists")

    def transform(path: str, text: str) -> tuple[str, list[str]]:
        text = rewrite_paths(move, path, text)
        if path == document and new_status:
            text = update_status(text, new_status, args.status_block_stdin)
        if path == INDEX and index_target:
            return update_index(text, set(pairs.values()), move.new_path(document) if document else None, index_target, state)
        return text, []

    def read(path: str) -> str | None:
        full = root / path
        if full.is_symlink() or not full.is_file():
            return None
        try:
            return full.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            return None

    status_block = ""
    if document and (document_text := read(document)) is not None:
        lines = transform(document, document_text)[0].splitlines(keepends=True) if document != INDEX else []
        if span := status_span(lines):
            status_block = "".join(lines[span[0] : span[1]]).strip()
    state = index_state(status_block)

    edits: list[Edit] = []
    notes: list[str] = []
    new_broken: list[str] = []
    old_broken: list[str] = []
    mentions: list[str] = []
    short_names = [re.compile(rf"(?<![\w.-]){re.escape('/'.join(old.split('/')[-2:]))}(?![\w-]|\.\w)") for old in pairs]
    candidates = [p for p in [*tracked, *untracked] if p.endswith(".md") and not p.startswith(EXCLUDED)]
    for path in candidates:
        before = read(path)
        if before is None:
            continue
        after, index_notes = transform(path, before)
        notes += index_notes
        if after != before or inside(path):
            # Compare after the path changes, because a broken link in a moved file is also rewritten.
            was_broken = {rewrite_paths(move, path, f"]({target})")[2:-1] for target in broken_links(path, before, move.exists_before)}
            for target in dict.fromkeys(broken_links(move.new_path(path), after, move.exists_after)):
                (old_broken if target in was_broken else new_broken).append(f"{move.new_path(path)} -> {target}")
        mentions += [
            f"{move.new_path(path)}:{n}: {line.strip()}"
            for n, line in enumerate(after.splitlines(), 1)
            if any(pattern.search(line) for pattern in short_names)
        ]
        staged: bytes | None = None
        if path in tracked:
            text = git(root, "cat-file", "blob", tracked[path][1]).stdout.decode("utf-8", "replace") if path in unstaged else before
            changed = transform(path, text)[0] if path in unstaged else after
            staged = changed.encode() if changed != text else None
        if after != before or staged is not None:
            edits.append(Edit(path, after.encode(), staged))

    # Other tracked text files are only reported. They may be code, where an edit needs a decision.
    for old, pattern in zip(pairs, short_names):
        needle = "/".join(old.split("/")[-2:])
        found = git(root, "grep", "-nIzF", "-e", needle, "--", ":!*.md", check=False).stdout.decode("utf-8", "replace")
        for hit in found.splitlines():
            path, number, line = (hit.split("\0", 2) + ["", ""])[:3]
            if path and not path.startswith(EXCLUDED) and pattern.search(line):
                mentions.append(f"{move.new_path(path)}:{number}: {line.strip()}")

    print(f"Repository: {root}")
    print("Commit on: " + (f"new branch {new_branch}" if new_branch else branch or "detached HEAD"))
    print("\nMove:")
    for old, new in pairs.items():
        print(f"  {old} -> {new}")
    moved_edits = sum(inside(edit.path) for edit in edits)
    print(f"Files to update: {moved_edits} moved, {len(edits) - moved_edits} other")
    print_list("Other files updated:", [edit.path for edit in edits if not inside(edit.path)])
    links_only = "links updated, rows kept" if any(edit.path == INDEX for edit in edits) else "no change needed"
    print("\nRoot index: " + ("; ".join(notes) or links_only))
    print(f"\nStatus block ({move.new_path(document) if document else 'no main document found'}):\n{status_block or '(none)'}")
    print_list("Links that were already broken before the move:", old_broken, limit=5)
    print_list("Old path still mentioned (not changed, check these):", mentions)
    if source.endswith(".md"):
        stem = source.removesuffix(".md")
        companions = [p for p in [*tracked, *untracked] if p.startswith(stem + "_") and "/" not in p[len(stem) :] and not inside(p)]
        print_list("Files that may belong to this proposal (add with --also <PATH>):", companions)
    moving = [p for p in tracked if inside(p)]
    print_list("Uncommitted edits in moved files (kept, not committed):", sorted(move.new_path(p) for p in unstaged if inside(p)))
    print_list("Untracked files (moved, stay untracked):", [move.new_path(p) for p in untracked if inside(p)])

    if new_broken:
        print_list("ERROR: these links would be broken:", new_broken)
        raise MoveError("nothing was changed")
    if staged_before:
        raise MoveError("nothing was changed: there are staged changes; commit or unstage them first: " + ", ".join(staged_before[:5]))
    if not args.apply:
        print("\nPreview only; nothing was changed. Run again with --apply to move and commit.")
        return 0

    for old, new in pairs.items():
        (root / new).parent.mkdir(parents=True, exist_ok=True)
        (root / old).rename(root / new)
    for edit in edits:
        (root / move.new_path(edit.path)).write_bytes(edit.on_disk)

    entries = {path: tracked[path] for path in moving}
    for edit in edits:
        if edit.staged is not None:
            blob = git(root, "hash-object", "-w", "--stdin", data=edit.staged).stdout.decode().strip()
            entries[edit.path] = (tracked[edit.path][0], blob)
    records = [f"0 {'0' * 40}\t{path}" for path in moving]
    records += [f"{mode} {blob}\t{move.new_path(path)}" for path, (mode, blob) in entries.items()]
    if not records:
        print("\nMoved. The files are not tracked by Git, so there is nothing to commit.")
        return 0
    git(root, "update-index", "-z", "--index-info", data="".join(record + "\0" for record in records).encode())

    if args.no_commit:
        print("\nMoved and staged. Not committed.")
        return 0
    if new_branch:
        git(root, "switch", "--quiet", "--create", new_branch)
    result = git(root, "commit", "-q", "-m", f"chore: moved {topic} {where}", check=False)
    if result.returncode != 0:
        output = (result.stdout + result.stderr).decode(errors="replace").strip()
        raise MoveError(f"the files are moved and staged, but the commit failed:\n{output[-2000:]}")
    print("\nCommitted: " + git(root, "log", "-1", "--format=%h %s").stdout.decode().strip())
    print(git(root, "show", "--shortstat", "--find-renames", "--format=", "HEAD").stdout.decode().strip())
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Move a proposal, repair links and commit. Previews unless --apply is given.")
    parser.add_argument("source", help="path or topic name of the proposal")
    parser.add_argument("destination", help="done, future, onhold, archive, subfolder, or a path under docs/proposals")
    parser.add_argument("--also", action="append", default=[], metavar="PATH", help="move this file to the same folder; can be repeated")
    status = parser.add_mutually_exclusive_group()
    status.add_argument("--status-stdin", action="store_true", help="read items: the first replaces the first, others are added")
    status.add_argument("--status-block-stdin", action="store_true", help="read text that replaces the whole status block")
    parser.add_argument("--apply", action="store_true", help="move the files and commit")
    parser.add_argument("--no-commit", action="store_true", help="with --apply, stage the move without committing")
    parser.add_argument("--new-branch-on", metavar="BRANCH", help="commit to a new branch when BRANCH is checked out")
    parser.add_argument("--repo", default=".", help="a folder in the repository (default: current folder)")
    try:
        return run(parser.parse_args())
    except MoveError as error:
        print(f"\nerror: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
