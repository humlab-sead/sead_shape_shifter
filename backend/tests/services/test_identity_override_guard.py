"""Tests for persisted-state safeguards on project identity overrides."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.services.identity_override_guard import IdentityOverrideGuard, IdentityOverrideGuardError
from backend.app.services.reconciliation.mapping_manager import EntityMappingManager
from src.reconciliation.mapping_model import Alias, EntityMapping, LinkOwner, LocalOnlyApproval, MappingCatalog, Metadata
from src.reconciliation.model import (
    DecisionStatus,
    EntityResolutionCatalog,
    EntityResolutionMetadata,
    EntityResolutionSet,
    ResolutionTarget,
    ResolvedEntityPair,
)

PROJECT = "pilot"
ENTITY = "term"
OVERRIDES = {ENTITY: {"identity_tracking": "tracked", "reconciliation": "allocate"}}


def _guard(tmp_path: Path) -> tuple[IdentityOverrideGuard, Path]:
    project_dir = tmp_path / PROJECT
    project_dir.mkdir()
    project_path = project_dir / "shapeshifter.yml"
    project_path.touch()
    return IdentityOverrideGuard(SimpleNamespace(), tmp_path), project_path


def _mapping_catalog(
    *,
    approval: LocalOnlyApproval | None = None,
    alias: Alias | None = None,
) -> MappingCatalog:
    return MappingCatalog(
        version="3.2",
        metadata=Metadata(project=PROJECT),
        entities={
            ENTITY: EntityMapping(
                local_key="term_name",
                public_id="term_id",
                local_only_approvals={"New term": approval} if approval is not None else {},
                aliases={"Child term": alias} if alias is not None else {},
            )
        },
    )


def _resolution_catalog(
    *,
    status: DecisionStatus | None = None,
    groups: dict[str, list[str]] | None = None,
) -> EntityResolutionCatalog:
    links = (
        [
            ResolvedEntityPair(
                local_key_value="Parent",
                source_value="Parent",
                status=status,
                target_id=42 if status == DecisionStatus.ACCEPTED else None,
            )
        ]
        if status is not None
        else []
    )
    return EntityResolutionCatalog(
        version="3.2",
        service_url="",
        entities={
            ENTITY: {
                "term_name": EntityResolutionSet(
                    metadata=EntityResolutionMetadata(remote=ResolutionTarget()),
                    links=links,
                    groups=groups or {},
                )
            }
        },
    )


def test_committed_new_approval_blocks_override_but_draft_does_not(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    guard, project_path = _guard(tmp_path)
    owner = LinkOwner(entity_name=ENTITY, target_field="term_name")
    committed = LocalOnlyApproval(owner=owner, committed_at=datetime(2026, 12, 1, tzinfo=UTC))
    monkeypatch.setattr(guard, "_load_reconciliation_catalog", lambda _project: _resolution_catalog())

    with pytest.raises(IdentityOverrideGuardError, match="committed New approval"):
        guard.validate_saved_state(PROJECT, project_path, OVERRIDES, _mapping_catalog(approval=committed))

    draft = LocalOnlyApproval(owner=owner)
    guard.validate_saved_state(PROJECT, project_path, OVERRIDES, _mapping_catalog(approval=draft))


@pytest.mark.parametrize("committed_at", [None, datetime(2026, 12, 1, tzinfo=UTC)])
def test_any_sidecar_alias_blocks_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, committed_at: datetime | None) -> None:
    guard, project_path = _guard(tmp_path)
    alias = Alias(
        parent_key="Parent",
        owner=LinkOwner(entity_name=ENTITY, target_field="term_name"),
        committed_at=committed_at,
    )
    monkeypatch.setattr(guard, "_load_reconciliation_catalog", lambda _project: _resolution_catalog())

    with pytest.raises(IdentityOverrideGuardError, match="saved group alias"):
        guard.validate_saved_state(PROJECT, project_path, OVERRIDES, _mapping_catalog(alias=alias))


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (DecisionStatus.LOCAL_ONLY, "New decision"),
        (None, "no decision"),
    ],
)
def test_new_or_undecided_saved_group_blocks_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: DecisionStatus | None,
    expected: str,
) -> None:
    guard, project_path = _guard(tmp_path)
    monkeypatch.setattr(
        guard,
        "_load_reconciliation_catalog",
        lambda _project: _resolution_catalog(status=status, groups={"Parent": ["Child"]}),
    )

    with pytest.raises(IdentityOverrideGuardError, match=expected):
        guard.validate_saved_state(PROJECT, project_path, OVERRIDES, _mapping_catalog())


def test_accepted_parent_group_remains_usable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    guard, project_path = _guard(tmp_path)
    monkeypatch.setattr(
        guard,
        "_load_reconciliation_catalog",
        lambda _project: _resolution_catalog(status=DecisionStatus.ACCEPTED, groups={"Parent": ["Child"]}),
    )

    guard.validate_saved_state(PROJECT, project_path, OVERRIDES, _mapping_catalog())


def test_saved_catalog_is_checked_when_mapping_sidecar_is_absent(tmp_path: Path) -> None:
    guard, project_path = _guard(tmp_path)
    manager = EntityMappingManager(project_service=SimpleNamespace(), config_dir=tmp_path)
    manager.save_catalog(
        PROJECT,
        _resolution_catalog(status=DecisionStatus.LOCAL_ONLY, groups={"Parent": ["Child"]}),
    )

    with pytest.raises(IdentityOverrideGuardError, match="New decision"):
        guard.validate_saved_state(PROJECT, project_path, OVERRIDES)


def test_malformed_mapping_sidecar_is_not_treated_as_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    guard, project_path = _guard(tmp_path)
    project_path.with_name("shapeshifter.mapping.yml").write_text("entities: [", encoding="utf-8")
    monkeypatch.setattr(guard, "_load_reconciliation_catalog", lambda _project: _resolution_catalog())

    with pytest.raises(IdentityOverrideGuardError, match="mapping sidecar could not be read"):
        guard.validate_saved_state(PROJECT, project_path, OVERRIDES)


def test_candidate_overrides_require_a_valid_target_model(tmp_path: Path) -> None:
    guard, project_path = _guard(tmp_path)
    current_config = {"metadata": {}, "entities": {}, "options": {}}
    candidate_metadata = {
        "name": PROJECT,
        "type": "shapeshifter-project",
        "target_model": {
            "model": {"name": "Test", "version": "1.0.0"},
            "entities": {ENTITY: {"role": "lookup"}},
        },
        "identity_overrides": OVERRIDES,
    }

    guard.validate_metadata(PROJECT, project_path, current_config, candidate_metadata)

    with pytest.raises(IdentityOverrideGuardError, match="requires a readable metadata.target_model"):
        guard.validate_metadata(
            PROJECT,
            project_path,
            current_config,
            {**candidate_metadata, "target_model": None},
        )
