import hashlib
from datetime import datetime, timezone

import pytest
import yaml
from loguru import logger

from src.model import TableConfig
from src.reconciliation.mapping_manager import (
    MISSING_CONTENT_VERSION,
    MappingManager,
    MappingVersionConflictError,
    UnsupportedMappingVersionError,
)
from src.reconciliation.mapping_model import (
    Alias,
    EntityMapping,
    EntityType,
    Link,
    LinkOwner,
    LinkSource,
    LocalOnlyApproval,
    MappingCatalog,
    Metadata,
    decode_local_key,
    encode_local_key,
)
from src.reconciliation.mapping_validator import SidecarValidationError, validate_entity_mapping, validate_local_key


def make_table_config(
    *,
    entity_name: str = "samples",
    public_id: str = "sample_id",
    keys: list[str] | None = None,
    extra_columns: dict[str, str] | None = None,
) -> TableConfig:
    entities_cfg = {
        entity_name: {
            "public_id": public_id,
            "keys": keys or ["sample_code"],
            "columns": ["sample_name"],
            "extra_columns": extra_columns or {},
        }
    }
    return TableConfig(entities_cfg=entities_cfg, entity_name=entity_name)


def make_link(
    *,
    target_id: int,
    source: LinkSource,
    created_by: str = "tester",
    committed: bool = True,
) -> Link:
    committed_at = datetime(2026, 1, 1, tzinfo=timezone.utc) if committed else None
    return Link(
        target_id=target_id,
        source=source,
        created_by=created_by,
        committed_at=committed_at,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def make_catalog() -> MappingCatalog:
    return MappingCatalog(
        metadata=Metadata(
            project="demo-project",
            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        entities={
            "samples": EntityMapping(
                local_key=["site_code", "sample_code"],
                public_id="sample_id",
                entity_type=EntityType.PRIMARY,
                description="Sample mappings",
                links={
                    encode_local_key(["site_code", "sample_code"], ["SEAD", "S1"]): make_link(
                        target_id=100,
                        source=LinkSource.MANUAL,
                    ),
                    encode_local_key(["site_code", "sample_code"], ["SEAD", "S2"]): make_link(
                        target_id=200,
                        source=LinkSource.RECONCILIATION,
                    ),
                },
            )
        },
    )


def test_link_rejects_negative_target_ids() -> None:
    with pytest.raises(ValueError):
        make_link(target_id=-1, source=LinkSource.MANUAL)


def test_link_accepts_target_id_zero() -> None:
    assert make_link(target_id=0, source=LinkSource.MANUAL).target_id == 0


def test_mapping_catalog_parses_valid_yaml_fixture() -> None:
    fixture = yaml.safe_load("""
version: "2.0"
metadata:
  project: demo-project
  created_at: 2026-01-01T00:00:00Z
  updated_at: 2026-01-02T00:00:00Z
entities:
  samples:
    local_key:
      - site_code
      - sample_code
    public_id: sample_id
    entity_type: primary
    description: Sample mappings
    links:
      SEAD|S1:
        target_id: 100
        source: manual
        confidence: 0.99
        created_at: 2026-01-01T00:00:00Z
        committed_at: 2026-01-02T00:00:00Z
        notes: curated
        created_by: tester
        reviewed_by: reviewer
""")

    catalog = MappingCatalog.model_validate(fixture)

    assert catalog.version == "2.0"
    assert catalog.metadata.project == "demo-project"
    assert catalog.metadata.created_at == datetime(2026, 1, 1, tzinfo=timezone.utc)
    entity = catalog.entities["samples"]
    assert entity.local_key == ["site_code", "sample_code"]
    assert entity.public_id == "sample_id"
    assert entity.entity_type == EntityType.PRIMARY
    assert entity.description == "Sample mappings"
    link = entity.links["SEAD|S1"]
    assert link.target_id == 100
    assert link.source == LinkSource.MANUAL
    assert link.confidence == pytest.approx(0.99)
    assert link.notes == "curated"
    assert link.created_by == "tester"
    assert link.reviewed_by == "reviewer"


def test_mapping_manager_load_returns_empty_catalog_when_file_is_absent(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()

    manager = MappingManager()

    catalog = manager.load(project_dir)

    assert catalog.version == "2.0"
    assert catalog.metadata.project == "demo-project"
    assert catalog.entities == {}


def test_mapping_manager_load_save_round_trip_preserves_catalog_fields(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    catalog = make_catalog()
    manager = MappingManager()

    manager.save(catalog, project_dir)

    reloaded = MappingManager().load(project_dir)

    assert reloaded.model_dump(mode="json") == catalog.model_dump(mode="json")


def write_sidecar_with_version(project_dir, version_line: str):
    project_dir.mkdir()
    sidecar = project_dir / "shapeshifter.mapping.yml"
    sidecar.write_text(
        f"{version_line}"
        "metadata: {project: demo-project, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z'}\n"
        "entities: {}\n",
        encoding="utf-8",
    )
    return sidecar


def test_mapping_manager_rejects_newer_sidecar_version_without_changing_file(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    sidecar = write_sidecar_with_version(project_dir, "version: '3.0'\n")
    original = sidecar.read_bytes()

    for load in (MappingManager().load, MappingManager().load_snapshot):
        with pytest.raises(UnsupportedMappingVersionError) as exc_info:
            load(project_dir)
        assert str(sidecar) in str(exc_info.value)
        assert "'3.0'" in str(exc_info.value)

    assert sidecar.read_bytes() == original


def test_mapping_manager_rejects_non_string_sidecar_version(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    write_sidecar_with_version(project_dir, "version: 2.0\n")

    with pytest.raises(UnsupportedMappingVersionError):
        MappingManager().load(project_dir)


def test_mapping_manager_treats_missing_sidecar_version_as_current(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    write_sidecar_with_version(project_dir, "")

    assert MappingManager().load(project_dir).version == "2.0"


def test_mapping_manager_persists_owner_and_null_verification_without_changing_legacy_links(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    catalog = make_catalog()
    owned_key = "owned"
    catalog.entities["samples"].links[owned_key] = Link(
        target_id=300,
        source=LinkSource.RECONCILIATION,
        created_by="reconciliation",
        committed_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
        owner=LinkOwner(entity_name="samples", target_field="sample_code"),
    )

    MappingManager().save(catalog, project_dir)

    sidecar = yaml.safe_load((project_dir / "shapeshifter.mapping.yml").read_text(encoding="utf-8"))
    links = sidecar["entities"]["samples"]["links"]
    assert links[owned_key]["owner"] == {"entity_name": "samples", "target_field": "sample_code"}
    assert links[owned_key]["verified_at"] is None
    assert "owner" not in links["SEAD|S1"]
    assert "verified_at" not in links["SEAD|S1"]
    assert MappingManager().load(project_dir).entities["samples"].links[owned_key].verified_at is None


def test_mapping_manager_persists_local_only_approval_separately_from_links(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    catalog = make_catalog()
    encoded_key = encode_local_key(["site_code", "sample_code"], ["SE|AD", "S1"])
    catalog.entities["samples"].local_only_approvals[encoded_key] = LocalOnlyApproval(
        owner=LinkOwner(entity_name="samples", target_field="sample_code"),
        committed_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )

    MappingManager().save(catalog, project_dir)

    sidecar = yaml.safe_load((project_dir / "shapeshifter.mapping.yml").read_text(encoding="utf-8"))
    entity = sidecar["entities"]["samples"]
    assert set(entity["links"]) == set(catalog.entities["samples"].links)
    assert encoded_key not in entity["links"]
    assert entity["local_only_approvals"][encoded_key] == {
        "owner": {"entity_name": "samples", "target_field": "sample_code"},
        "committed_at": "2026-01-02T00:00:00Z",
    }

    reloaded = MappingManager().load(project_dir)
    assert reloaded.committed_local_only_approvals_by_entity("samples") == {
        encoded_key: catalog.entities["samples"].local_only_approvals[encoded_key]
    }
    assert reloaded.committed_local_only_approvals_by_entity("missing") == {}


def test_mapping_catalog_ignores_uncommitted_local_only_approvals() -> None:
    catalog = make_catalog()
    catalog.entities["samples"].local_only_approvals["S1"] = LocalOnlyApproval(
        owner=LinkOwner(entity_name="samples", target_field="sample_code")
    )

    assert catalog.committed_local_only_approvals_by_entity("samples") == {}


@pytest.mark.parametrize(
    "approval",
    [
        {},
        {"owner": {"entity_name": "samples", "target_field": ""}},
        {"owner": {"entity_name": " ", "target_field": "sample_code"}},
    ],
)
def test_local_only_approval_requires_a_valid_owner(approval: dict) -> None:
    with pytest.raises(ValueError):
        LocalOnlyApproval.model_validate(approval)


@pytest.mark.parametrize(
    "owner",
    [
        {"entity_name": "", "target_field": "sample_code"},
        {"entity_name": "samples", "target_field": ""},
        {"entity_name": " ", "target_field": "sample_code"},
        {"entity_name": "samples", "target_field": "  "},
        {"entity_name": "samples"},
    ],
)
def test_link_rejects_partial_or_blank_owner(owner: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        Link(source=LinkSource.RECONCILIATION, created_by="reconciliation", owner=owner)


def test_mapping_manager_snapshot_uses_exact_bytes_and_separate_missing_version(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    manager = MappingManager()

    missing_snapshot = manager.load_snapshot(project_dir)
    assert missing_snapshot.content_version == MISSING_CONTENT_VERSION
    assert missing_snapshot.content_version != missing_snapshot.catalog.version

    manager.save(make_catalog(), project_dir, expected_version=missing_snapshot.content_version)
    sidecar_path = project_dir / "shapeshifter.mapping.yml"
    original_bytes = sidecar_path.read_bytes()
    original_snapshot = manager.load_snapshot(project_dir)

    sidecar_path.write_bytes(original_bytes + b"\n")
    edited_snapshot = manager.load_snapshot(project_dir)

    assert original_snapshot.content_version == hashlib.sha256(original_bytes).hexdigest()
    assert edited_snapshot.content_version == hashlib.sha256(original_bytes + b"\n").hexdigest()
    assert edited_snapshot.content_version != original_snapshot.content_version
    assert edited_snapshot.catalog.version == "2.0"


def test_mapping_manager_rejects_stale_save_without_mutating_cache_or_disk(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    manager = MappingManager()
    cached_catalog = manager.load(project_dir)
    snapshot = manager.load_snapshot(project_dir)
    second_catalog = make_catalog()
    second_manager = MappingManager()
    second_manager.save(second_catalog, project_dir, expected_version=snapshot.content_version)
    sidecar_path = project_dir / "shapeshifter.mapping.yml"
    external_bytes = sidecar_path.read_bytes()

    with pytest.raises(MappingVersionConflictError):
        manager.save(cached_catalog, project_dir, expected_version=snapshot.content_version)

    assert sidecar_path.read_bytes() == external_bytes
    assert manager._cache[manager._cache_key(project_dir)] is cached_catalog


def test_mapping_manager_load_refreshes_cache_after_another_manager_saves(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    first_manager = MappingManager()
    cached_catalog = first_manager.load(project_dir)
    second_manager = MappingManager()
    second_snapshot = second_manager.load_snapshot(project_dir)

    second_manager.save(make_catalog(), project_dir, expected_version=second_snapshot.content_version)

    refreshed_catalog = first_manager.load(project_dir)

    assert refreshed_catalog is not cached_catalog
    assert "samples" in refreshed_catalog.entities


def test_mapping_manager_cleans_temporary_file_when_atomic_replace_fails(tmp_path, monkeypatch) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    manager = MappingManager()

    def fail_replace(_source, _destination):
        raise OSError("replace failed")

    monkeypatch.setattr("src.reconciliation.mapping_manager.os.replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        manager.save(make_catalog(), project_dir, expected_version=MISSING_CONTENT_VERSION)

    assert not (project_dir / "shapeshifter.mapping.yml").exists()
    assert list(project_dir.glob(".tmp-mapping-*.yml")) == []


@pytest.mark.parametrize(
    ("local_key", "values", "expected_encoded", "expected_decoded"),
    [
        ("sample_code", "S1", "S1", ["S1"]),
        (["site_code", "sample_code"], ["SEAD", "S1"], "SEAD|S1", ["SEAD", "S1"]),
        (["site_code", "sample_code"], ["SE|AD", "S1"], r"SE\|AD|S1", ["SE|AD", "S1"]),
        (["site_code", "sample_code"], [None, "S1"], "<NULL>|S1", ["", "S1"]),
    ],
)
def test_compound_key_encoding_cases(local_key, values, expected_encoded, expected_decoded) -> None:
    encoded = encode_local_key(local_key, values)

    assert encoded == expected_encoded
    assert decode_local_key(local_key, encoded) == expected_decoded


def test_validate_entity_mapping_raises_on_public_id_mismatch() -> None:
    entity_mapping = EntityMapping(local_key="sample_code", public_id="wrong_id")
    entity_config = make_table_config(public_id="sample_id")

    with pytest.raises(SidecarValidationError, match="specifies public_id 'wrong_id'.*entity public_id is 'sample_id'"):
        validate_entity_mapping(entity_mapping, entity_config)


def test_validate_entity_mapping_accepts_matching_public_id() -> None:
    entity_mapping = EntityMapping(local_key="sample_code", public_id="sample_id")
    entity_config = make_table_config(public_id="sample_id")

    validate_entity_mapping(entity_mapping, entity_config)


@pytest.mark.parametrize("local_key", ["system_id", "sample_id", "derived_label"])
def test_validate_local_key_raises_for_forbidden_columns(local_key: str) -> None:
    entity_mapping = EntityMapping(local_key=local_key, public_id="sample_id")
    entity_config = make_table_config(extra_columns={"derived_label": "@value:Derived"})

    with pytest.raises(SidecarValidationError):
        validate_local_key(entity_mapping, entity_config)


def test_validate_local_key_warns_when_key_not_in_entity_keys() -> None:
    entity_mapping = EntityMapping(local_key="alternate_code", public_id="sample_id")
    entity_config = make_table_config(keys=["sample_code"])
    messages: list[str] = []

    sink_id = logger.add(lambda message: messages.append(str(message)), level="WARNING")
    try:
        validate_local_key(entity_mapping, entity_config)
    finally:
        logger.remove(sink_id)

    assert any("alternate_code" in message and "is not in entity.keys" in message for message in messages)


def test_replace_entity_manual_links_replaces_only_manual_links() -> None:
    catalog = make_catalog()
    new_links = {
        encode_local_key(["site_code", "sample_code"], ["SEAD", "S3"]): make_link(
            target_id=300,
            source=LinkSource.MANUAL,
        )
    }

    manual_count = MappingManager.replace_entity_manual_links(catalog, "samples", new_links)

    entity_links = catalog.entities["samples"].links
    assert manual_count == 1
    assert encode_local_key(["site_code", "sample_code"], ["SEAD", "S1"]) not in entity_links
    assert encode_local_key(["site_code", "sample_code"], ["SEAD", "S2"]) in entity_links
    assert entity_links[encode_local_key(["site_code", "sample_code"], ["SEAD", "S2"])].source == LinkSource.RECONCILIATION
    assert entity_links[encode_local_key(["site_code", "sample_code"], ["SEAD", "S3"])].target_id == 300


def make_alias_catalog() -> MappingCatalog:
    catalog = make_catalog()
    catalog.entities["samples"].aliases["child"] = Alias(
        parent_key="parent",
        owner=LinkOwner(entity_name="samples", target_field="sample_code"),
        committed_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    return catalog


def test_mapping_manager_round_trips_aliases_as_version_2_2(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    manager = MappingManager()

    manager.save(make_alias_catalog(), project_dir)

    reloaded = MappingManager().load(project_dir)
    assert reloaded.version == "2.2"
    assert reloaded.committed_aliases_by_entity("samples")["child"].parent_key == "parent"
    assert reloaded.committed_aliases_by_entity("missing") == {}
    assert reloaded.entities["samples"].links.keys() == make_catalog().entities["samples"].links.keys()


@pytest.mark.parametrize("curated, version", [(False, "2.0"), (True, "2.1")])
def test_mapping_manager_keeps_earlier_versions_without_aliases(tmp_path, curated: bool, version: str) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    catalog = make_alias_catalog()
    catalog.version = "2.2"
    catalog.entities["samples"].aliases.clear()
    if curated:
        catalog.entities["samples"].local_only_approvals["new"] = LocalOnlyApproval(
            owner=LinkOwner(entity_name="samples", target_field="sample_code"), curated_values={"sample_name": "x"}
        )

    MappingManager().save(catalog, project_dir)

    saved = yaml.safe_load((project_dir / "shapeshifter.mapping.yml").read_text(encoding="utf-8"))
    assert saved["version"] == version
    assert "aliases" not in saved["entities"]["samples"]


def test_mapping_manager_rejects_aliases_under_an_earlier_version(tmp_path) -> None:
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    MappingManager().save(make_alias_catalog(), project_dir)
    sidecar = project_dir / "shapeshifter.mapping.yml"
    sidecar.write_text(sidecar.read_text(encoding="utf-8").replace("version: '2.2'", "version: '2.1'"), encoding="utf-8")

    with pytest.raises(UnsupportedMappingVersionError, match="aliases"):
        MappingManager().load(project_dir)


@pytest.mark.parametrize("key, parent", [("SEAD|S1", "parent"), ("new", "parent"), ("child", "child")])
def test_entity_mapping_rejects_conflicting_aliases(key: str, parent: str) -> None:
    owner = LinkOwner(entity_name="samples", target_field="sample_code")

    with pytest.raises(ValueError):
        EntityMapping(
            local_key="sample_code",
            public_id="sample_id",
            links={"SEAD|S1": make_link(target_id=1, source=LinkSource.MANUAL)},
            local_only_approvals={"new": LocalOnlyApproval(owner=owner)},
            aliases={key: Alias(parent_key=parent, owner=owner)},
        )
