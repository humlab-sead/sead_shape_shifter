"""Load the output expectations sidecar file for a project.

The sidecar is named ``shapeshifter.expectations.yml`` and lives beside the
project file. It is read once per full run and parsed as written, without
resolving project directives.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from src.path_resolution import resolve_contained_path

SIDECAR_FILENAME = "shapeshifter.expectations.yml"
IN_MEMORY_PROJECT_FILENAME = "in-memory-config.yml"
EXPECTATIONS_FIELD = f"{SIDECAR_FILENAME}: expectations"
EXPECTATION_INVALID_CODE = "OUTPUT_EXPECTATION_INVALID"


@dataclass(frozen=True)
class SidecarIssue:
    """Describe one sidecar read, shape, or declaration problem."""

    message: str
    field: str = SIDECAR_FILENAME
    code: str = EXPECTATION_INVALID_CODE


@dataclass(frozen=True)
class ExpectationsSidecar:
    """Hold the expectation declarations loaded once from a sidecar file."""

    expectations: tuple[Any, ...] = ()
    issues: tuple[SidecarIssue, ...] = ()

    @property
    def valid(self) -> bool:
        """Return whether the loader reported no file or shape issues."""
        return not self.issues

    @property
    def configured(self) -> bool:
        """Return whether the snapshot contains at least one declaration."""
        return bool(self.expectations)


def load_expectations_sidecar(project_filename: str | None) -> ExpectationsSidecar:
    """Read the expectations sidecar beside a real project file.

    A missing file returns an empty snapshot. An absent filename or the default
    in-memory project filename returns an empty snapshot without probing the
    working directory. A file that exists but cannot be read, escapes the
    project folder, or has an invalid shape returns an issue that names the
    sidecar file.
    """
    if not project_filename or project_filename == IN_MEMORY_PROJECT_FILENAME:
        return ExpectationsSidecar()

    project_folder = Path(project_filename).parent
    sidecar_entry = project_folder / SIDECAR_FILENAME
    try:
        sidecar_entry.lstat()
    except FileNotFoundError:
        return ExpectationsSidecar()
    except OSError as exc:
        return _error(f"Could not inspect sidecar file '{SIDECAR_FILENAME}': {exc}")

    try:
        resolved_path = resolve_contained_path(SIDECAR_FILENAME, project_folder)
    except (OSError, ValueError) as exc:
        return _error(f"Sidecar file '{SIDECAR_FILENAME}' must stay inside the project folder: {exc}")

    try:
        text = _read_text(resolved_path)
    except (OSError, UnicodeError) as exc:
        return _error(f"Could not read sidecar file '{SIDECAR_FILENAME}': {exc}")

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return _error(f"Could not parse sidecar file '{SIDECAR_FILENAME}': {exc}")

    return _snapshot_from_data(data)


def _snapshot_from_data(data: Any) -> ExpectationsSidecar:
    """Check the sidecar file shape and return the loaded declarations."""
    if not isinstance(data, dict):
        return _error("Sidecar file must contain a mapping with one 'expectations' list.")
    if "expectations" not in data:
        return _error("Sidecar file must contain an 'expectations' list.", field=EXPECTATIONS_FIELD)

    unsupported = sorted(str(key) for key in data if key != "expectations")
    if unsupported:
        return _error("Sidecar file has unsupported top-level keys: " + ", ".join(unsupported) + ".")

    expectations = data["expectations"]
    if not isinstance(expectations, list):
        return _error("The 'expectations' value must be a list.", field=EXPECTATIONS_FIELD)

    return ExpectationsSidecar(expectations=tuple(expectations))


def _read_text(path: Path) -> str:
    """Read the sidecar as UTF-8 text."""
    return path.read_text(encoding="utf-8")


def _error(message: str, field: str = SIDECAR_FILENAME) -> ExpectationsSidecar:
    """Return an empty snapshot that holds one sidecar issue."""
    return ExpectationsSidecar(issues=(SidecarIssue(message=message, field=field),))
