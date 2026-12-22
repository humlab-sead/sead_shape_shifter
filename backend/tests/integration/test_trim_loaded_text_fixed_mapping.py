from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.app.services.fixed_entity_mapping_change_service import FixedEntityMappingChangeService
from backend.app.services.fixed_entity_mapping_sync_service import FixedEntityMappingSyncService
from backend.app.utils.fixed_schema import derive_fixed_schema
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter
from src.reconciliation.mapping_manager import MappingManager
from src.reconciliation.mapping_model import EntityMapping, EntityType, Link, LinkSource, MappingCatalog, Metadata

CREATED = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entity_setting", "expected_key"),
    [(None, "L."), (False, " L. ")],
    ids=["inherit-project-setting", "entity-opt-out"],
)
async def test_fixed_row_save_key_is_resolved_during_normalization(
    tmp_path: Path,
    entity_setting: bool | None,
    expected_key: str,
) -> None:
    project_file = tmp_path / "shapeshifter.yml"
    project_file.write_text("entities: {}\n", encoding="utf-8")
    project_options = {"trim_strings": True}

    entity_config: dict[str, Any] = {
        "type": "fixed",
        "public_id": "author_id",
        "keys": ["author_name"],
        "columns": ["author_name"],
    }
    if entity_setting is not None:
        entity_config["trim_strings"] = entity_setting

    fixed_schema = derive_fixed_schema(entity_config)
    assert fixed_schema is not None
    row_by_column = {"system_id": 1, "author_id": 101, "author_name": " L. "}
    entity_config["values"] = [[row_by_column[column] for column in fixed_schema["full_columns"]]]

    manager = MappingManager()
    catalog = MappingCatalog(
        metadata=Metadata(project="trim-test", created_at=CREATED),
        entities={
            "author": EntityMapping(
                local_key="author_name",
                public_id="author_id",
                entity_type=EntityType.PRIMARY,
                links={
                    " L. ": Link(
                        target_id=99,
                        source=LinkSource.MANUAL,
                        created_by="existing-link",
                        created_at=CREATED,
                        committed_at=CREATED,
                    )
                },
            )
        },
    )
    manager.save(catalog, project_file)
    snapshot = manager.load_snapshot(project_file)

    change_set = FixedEntityMappingChangeService(manager).prepare_inline_change_set(
        entity_name="author",
        project_path=str(project_file),
        previous_entity=None,
        current_entity=entity_config,
        mapping_catalog=snapshot.catalog,
        project_options=project_options,
    )

    assert [upsert.key for upsert in change_set.upserts] == [expected_key]
    sync_result = FixedEntityMappingSyncService(manager).apply_change_set(
        change_set=change_set,
        snapshot=snapshot,
        project_path=project_file,
        row_version="rows-v1",
        created_by="test-user",
    )
    assert sync_result.succeeded
    saved_links = manager.load_snapshot(project_file).catalog.entities["author"].links
    assert expected_key in saved_links
    if entity_setting is None:
        assert saved_links[" L. "].target_id == 99

    normalization_entity: dict[str, Any] = {
        "type": "fixed",
        "public_id": "author_id",
        "keys": ["author_name"],
        "columns": ["author_name"],
        "values": [[" L. "]],
    }
    if entity_setting is not None:
        normalization_entity["trim_strings"] = entity_setting
    project = ShapeShiftProject(
        cfg={"options": project_options, "entities": {"author": normalization_entity}},
        filename=str(project_file),
    )
    normalizer = ShapeShifter(project=project)

    await normalizer.normalize()

    assert normalizer.table_store["author"]["author_id"].tolist() == [101]
