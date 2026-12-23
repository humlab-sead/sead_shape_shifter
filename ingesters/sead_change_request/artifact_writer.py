"""Artifact bundle emission helpers for the SEAD change request ingester."""

import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from ingesters.sead_change_request.contracts import SubmissionContext, resolve_bundle_name
from ingesters.sead_change_request.sql_builder import encode_bundle_file_content
from src.path_resolution import resolve_contained_path


def utc_now() -> datetime:
    """Return the current UTC time; separated for deterministic tests."""
    return datetime.now(UTC)


def build_run_folder_name(run_id: str, started_at: datetime | None = None) -> str:
    """Build the exclusive run-folder name for one effective run ID."""
    started_at = started_at or utc_now()
    digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()
    return f"{started_at.strftime('%Y%m%dT%H%M%SZ')}_{digest}"


class RunFolderCollisionError(FileExistsError):
    """Raised when a run folder already exists for the same effective run ID."""


@dataclass(frozen=True, slots=True)
class StagedArtifactBundle:
    """A complete bundle written under a temporary name inside its run folder.

    Call ``publish()`` after SIMS confirms the Binding Set and the change request
    name is associated. The rename exposes the canonical bundle directory in one
    step, and only when that directory does not exist.
    """

    staging_directory: Path
    final_directory: Path

    @property
    def bundle_name(self) -> str:
        """Return the canonical bundle directory name."""
        return self.final_directory.name

    def publish(self) -> Path:
        """Rename the staged bundle to its final path and return it."""
        if self.final_directory.exists():
            raise FileExistsError(f"Bundle directory already exists at '{self.final_directory}'")
        self.staging_directory.rename(self.final_directory)
        return self.final_directory


def reserve_run_folder(output_folder: Path | str, run_id: str) -> Path:
    """Reserve an exclusive run folder under the managed output root.

    Raises RunFolderCollisionError when the same run identity already has a
    folder, so the caller fails before any SIMS or file side effect.
    """
    output_root = Path(output_folder)
    run_folder = output_root / build_run_folder_name(run_id)
    try:
        run_folder.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise RunFolderCollisionError(f"Run folder already exists for run ID '{run_id}'") from exc
    return run_folder


def write_artifact_bundle(
    run_folder: Path | str,
    deploy_artifact: dict[str, Any],
    submission_context: SubmissionContext,
) -> StagedArtifactBundle:
    """Write the rendered deploy artifact bundle to a temporary sibling inside the run folder.

    The bundle keeps its canonical name and internal layout. A pre-existing bundle
    directory is rejected instead of replaced, and payload paths are resolved inside
    the staging directory so they cannot escape it. The caller publishes the bundle
    with ``StagedArtifactBundle.publish`` after SIMS confirms the Binding Set.
    """
    run_folder_path = Path(run_folder)
    bundle_name = resolve_bundle_name(submission_context)
    final_directory = run_folder_path / bundle_name
    if final_directory.exists():
        raise FileExistsError(f"Bundle directory already exists at '{final_directory}'")

    staging_directory = run_folder_path / f".{bundle_name}.{uuid4().hex}.tmp"
    staging_directory.mkdir(parents=True, exist_ok=False)
    try:
        _write_bundle_contents(staging_directory, bundle_name, deploy_artifact)
    except Exception:
        shutil.rmtree(staging_directory, ignore_errors=True)
        raise

    return StagedArtifactBundle(staging_directory=staging_directory, final_directory=final_directory)


def _write_bundle_contents(staging_directory: Path, bundle_name: str, deploy_artifact: dict[str, Any]) -> None:
    """Write SQL files, manifest, and sidecar files under the canonical names."""
    for deploy_target in ["deploy", "revert", "verify"]:
        sql_key = f"{deploy_target}_sql"
        if sql_key not in deploy_artifact:
            raise ValueError(f"Deploy artifact is missing required '{sql_key}' field")

        target_folder = staging_directory / deploy_target
        target_folder.mkdir(parents=True, exist_ok=True)
        (target_folder / f"{bundle_name}.sql").write_text(str(deploy_artifact[sql_key]), encoding="utf-8")

    (staging_directory / "manifest.json").write_text(
        json.dumps(deploy_artifact["metadata_artifact"], indent=2, sort_keys=True),
        encoding="utf-8",
    )

    for relative_path, content in deploy_artifact.get("bundle_files", {}).items():
        artifact_path = resolve_contained_path(relative_path, staging_directory)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(encode_bundle_file_content(str(relative_path), str(content)))
