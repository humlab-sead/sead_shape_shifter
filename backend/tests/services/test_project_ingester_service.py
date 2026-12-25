"""Tests for guarded project-to-ingester composition."""

import csv
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx
import pandas as pd
import pytest
import yaml

from backend.app.authorization.models import Action, AuthorizedResource, Principal, ResourceRecord, ResourceType
from backend.app.core.config import Settings
from backend.app.exceptions import ResourceNotFoundError
from backend.app.ingesters.protocol import IngesterMetadata, IngestionResult, ValidationResult
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.models.ingester import ProjectIngesterRequest, ProjectSubmissionOptions
from backend.app.models.project import Project, ProjectMetadata
from backend.app.services import ingester_runtime as ingester_runtime_module
from backend.app.services import project_ingester_service as project_ingester_module
from backend.app.services.change_request_dry_run import DryRunTargetChecker
from backend.app.services.project_data_provider_service import ProjectDataProviderError
from backend.app.services.project_ingester_service import ProjectIngesterConfigurationError, ProjectIngesterService
from backend.tests.ingesters.tracked_model_helpers import (
    PROVIDER_ID,
    SUBMISSION_COLUMNS,
    SUBMISSION_ENTITIES,
    ProviderRowChecker,
    tracked_uuid,
    with_tracked_rows,
)
from ingesters.sead_change_request.contracts import TrustedProjectContext
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester
from ingesters.sead_change_request.input_resolution import TRUSTED_PROJECT_CONTEXT_KEY
from src.output_expectations import OutputExpectationEvaluation, OutputExpectationResult
from src.reconciliation.mapping_model import (
    Alias,
    EntityMapping,
    Link,
    LinkOwner,
    LinkSource,
    LocalOnlyApproval,
    MappingCatalog,
    Metadata,
    encode_local_key,
)
from src.reconciliation.model import (
    DecisionStatus,
    EntityResolutionCatalog,
    EntityResolutionMetadata,
    EntityResolutionSet,
    ResolutionTarget,
    ResolvedEntityPair,
)


def authorized_project(
    *,
    action: Action = Action.EXECUTE,
    resource_type: ResourceType = ResourceType.PROJECT,
    lifecycle_state: str = "active",
    locator: str = "pilot",
) -> AuthorizedResource:
    """Build one project authorization result."""
    principal = Principal("operator", "test", datetime.now(UTC))
    resource = ResourceRecord(uuid4(), resource_type, locator, lifecycle_state)
    return AuthorizedResource(principal, action, resource)


def request(project_name: str = "pilot") -> ProjectIngesterRequest:
    """Build one valid request for the project-ingester service."""
    return ProjectIngesterRequest(
        project_name=project_name,
        submission_context=ProjectSubmissionOptions(
            submission_name="pilot-run",
            timestamp=datetime(2026, 10, 19, 12, 0),
            datatype="mal",
            identifier="PILOT_RUN",
        ),
    )


def output_expectation_result(
    *,
    name: str,
    status: str = "pass",
    entity: str = "sample",
    metric: str = "row_count",
    group_value: Any | None = None,
    measured_value: int | None = 2,
    expected_limit: dict[str, int] | None = None,
    failure_reason: str | None = None,
) -> OutputExpectationResult:
    """Build one Core output expectation result for service-level tests."""
    return OutputExpectationResult(
        name=name,
        entity=entity,
        metric=metric,
        group_value=group_value,
        measured_value=measured_value,
        expected_limit=expected_limit or {"equals": 2},
        status="fail" if status == "fail" else "pass",
        failure_reason=failure_reason,
    )


def evaluation_of(*results: OutputExpectationResult) -> OutputExpectationEvaluation:
    """Build an evaluation whose pass/fail decision follows its results."""
    return OutputExpectationEvaluation(results=list(results), passed=all(result.status == "pass" for result in results))


def core_project(*, target_model: dict[str, Any] | None = None, filename: str | None = None) -> SimpleNamespace:
    """Build a mapped core project with an optional target model."""
    return SimpleNamespace(
        cfg={"metadata": {"target_model": target_model}, "entities": {}},
        entities={},
        filename=filename,
    )


def write_expectations_sidecar(folder: Path, expectations: list[dict[str, Any]]) -> str:
    """Write a valid expectations sidecar and return the project file path beside it."""
    sidecar = folder / "shapeshifter.expectations.yml"
    sidecar.write_text(yaml.safe_dump({"expectations": expectations}), encoding="utf-8")
    return str(folder / "shapeshifter.yml")


def valid_target_model() -> dict[str, Any]:
    """Build a minimal target model for reference-only sample rows."""
    return {
        "model": {"name": "SEAD Test Model", "version": "0.1.0"},
        "entities": {"sample": {"role": "fact", "public_id": "sample_id"}},
        "constraints": [],
    }


def local_only_reconciliation_catalog(
    *,
    target_field: str = "site_name",
    decision_key: str = "Nordic Site",
    decision_status: DecisionStatus = DecisionStatus.LOCAL_ONLY,
) -> EntityResolutionCatalog:
    """Build a saved reconciliation catalog with one decision."""
    return EntityResolutionCatalog(
        version="3.0",
        service_url="",
        entities={
            "site": {
                target_field: EntityResolutionSet(
                    metadata=EntityResolutionMetadata(remote=ResolutionTarget()),
                    links=[
                        ResolvedEntityPair(
                            local_key_value=decision_key,
                            source_value="Nordic Site",
                            status=decision_status,
                        )
                    ],
                )
            }
        },
    )


def direct_fk_target_model() -> dict[str, Any]:
    """Build the target model used by saved-project direct-FK tests."""
    return {
        "model": {"name": "Direct FK Test Model", "version": "0.1.0"},
        "entities": {
            "location_type": {"role": "lookup", "public_id": "location_type_id", "target_table": "tbl_location_types"},
            "location": {
                "role": "fact",
                "public_id": "location_id",
                "target_table": "tbl_locations",
                "foreign_keys": [{"entity": "location_type", "required": True}],
            },
        },
        "constraints": [],
    }


def saved_direct_fk_project(
    *,
    value_source: str | None = "public_id",
    columns: list[str] | None = None,
    foreign_keys: list[dict[str, Any]] | None = None,
) -> Project:
    """Build one saved project with a direct-FK declaration and inline target model."""
    location: dict[str, Any] = {
        "type": "fixed",
        "columns": columns or ["location_type_id"],
        "values": [[42] if columns is None or "location_type_id" in columns else ["Norway"]],
    }
    if value_source is not None:
        location["foreign_key_value_sources"] = {"location_type": value_source}
    if foreign_keys:
        location["foreign_keys"] = foreign_keys
    return Project(
        metadata=ProjectMetadata(
            name="pilot",
            entity_count=1,
            data_provider_code="SEAD",
            provider_schema="test-schema",
            target_model=direct_fk_target_model(),
        ),
        entities={"location": location},
    )


class FakeProjectService:
    """Record saved-project loads."""

    def __init__(self, project: Project | None = None) -> None:
        self.project = project or Project(
            metadata=ProjectMetadata(name="pilot", entity_count=0),
            entities={},
            options={},
        )
        self.loaded: list[str] = []

    def load_project(self, project_name: str) -> Project:
        self.loaded.append(project_name)
        return self.project


class FakeTableIngester:
    """Capture the config and calls made by the composition service."""

    instances: list["FakeTableIngester"] = []
    validation_result = ValidationResult(is_valid=True)
    ingestion_result = IngestionResult(
        success=True,
        message="bundle generated",
        records_inserted=3,
        scope_name="provider://pilot",
        run_id="run-1",
        deploy_artifact={"deploy_sql": "SELECT 1;"},
    )

    @classmethod
    def get_metadata(cls) -> IngesterMetadata:
        return IngesterMetadata(
            key="fake_table",
            name="Fake table",
            description="Test table ingester",
            version="0.0.0",
            supported_formats=[],
            requires_config=True,
        )

    def __init__(self, config) -> None:
        self.config = config
        self.validation_call: tuple[dict[str, pd.DataFrame], str] | None = None
        self.ingestion_call: tuple[dict[str, pd.DataFrame], str, bool] | None = None
        self.instances.append(self)

    async def validate_tables(self, tables, *, source_name: str = "") -> ValidationResult:
        self.validation_call = (tables, source_name)
        return self.validation_result

    async def ingest_tables(self, tables, *, source_name: str = "", validate_first: bool = True) -> IngestionResult:
        self.ingestion_call = (tables, source_name, validate_first)
        return self.ingestion_result

    async def validate(self, source) -> ValidationResult:
        raise AssertionError("The file validation method must not be called")

    async def ingest(self, source, validate_first: bool = True) -> IngestionResult:
        raise AssertionError("The file ingestion method must not be called")


class FakeTableOnlyIngester:
    """Expose table methods without the configured ingester lifecycle."""

    async def validate_tables(self, tables, *, source_name: str = "") -> ValidationResult:
        raise AssertionError("The table validation method must not be called")

    async def ingest_tables(self, tables, *, source_name: str = "", validate_first: bool = True) -> IngestionResult:
        raise AssertionError("The table ingestion method must not be called")


class FakeFileIngester:
    """Expose only the shared file methods."""

    async def validate(self, source) -> ValidationResult:
        raise AssertionError("The file validation method must not be called")

    async def ingest(self, source, validate_first: bool = True) -> IngestionResult:
        raise AssertionError("The file ingestion method must not be called")


class FakeRegistry:
    """Return a selected ingester class."""

    def __init__(self, ingester_class) -> None:
        self.ingester_class = ingester_class

    def get(self, key: str):  # pylint: disable=unused-argument
        return self.ingester_class


class FakeProjectDataProviderService:
    """Return a fixed trusted project context."""

    def __init__(self, context: TrustedProjectContext | None = None) -> None:
        self.context = context or TrustedProjectContext(
            project_name="pilot",
            provider_code="SEAD",
            provider_schema="pilot",
            scope_name="provider://pilot",
            data_provider_id=51,
            business_keys={},
        )
        self.projects: list[Project] = []

    def build_trusted_context(self, project: Project) -> TrustedProjectContext:
        self.projects.append(project)
        return self.context


def settings(tmp_path: Path, **overrides: Any) -> Settings:
    """Build the dedicated target connection settings for a service test."""
    values: dict[str, Any] = {
        "APPLICATION_ROOT": tmp_path,
        "INGEST_TARGET_HOST": "target-db",
        "INGEST_TARGET_PORT": 5444,
        "INGEST_TARGET_DBNAME": "sead_test",
        "INGEST_TARGET_USER": "ingester",
        "INGEST_OUTPUT_DIR": Path("generated/change-requests"),
    }
    values.update(overrides)
    return Settings(**values)


def install_common_mocks(
    monkeypatch,
    *,
    project_service: FakeProjectService | None = None,
    registry_ingester: type = FakeTableIngester,
    specification_valid: bool = True,
    specification_errors: list[str] | None = None,
    specification_warnings: list[str] | None = None,
    table_store: dict[str, pd.DataFrame] | None = None,
    output_expectation_evaluation: OutputExpectationEvaluation | None = None,
    incomplete_entities: dict[str, str] | None = None,
) -> tuple[FakeProjectService, list[tuple[str, Any]]]:
    """Install isolated project, specification, registry, mapping, and normalization fakes."""
    project_service = project_service or FakeProjectService()
    calls: list[tuple[str, Any]] = []
    mapped = core_project(target_model=valid_target_model())

    monkeypatch.setattr(project_ingester_module.ProjectMapper, "to_core", staticmethod(lambda project: mapped))

    class FakeSpecification:
        def __init__(self, cfg, expectations_sidecar=None) -> None:  # pylint: disable=unused-argument
            self.errors = specification_errors or []
            self.warnings = specification_warnings or []

        def is_satisfied_by(self) -> bool:
            return specification_valid

    monkeypatch.setattr(project_ingester_module, "CompositeProjectSpecification", FakeSpecification)
    monkeypatch.setattr(
        project_ingester_module,
        "get_ingester_registry",
        lambda: FakeRegistry(registry_ingester),
    )

    async def normalize(
        project,
        *,
        translate,
        drop_foreign_keys,
        default_entity,
        env_file,
        check_output_expectations=False,
        expectations_sidecar=None,
    ):  # pylint: disable=unused-argument
        calls.append(("normalize", (project, translate, drop_foreign_keys, default_entity, env_file)))
        return SimpleNamespace(
            table_store=table_store or {"sample": pd.DataFrame({"sample_id": [1, 2]})},
            mapping_catalog=None,
            output_expectation_evaluation=output_expectation_evaluation,
            incomplete_entities=dict(incomplete_entities or {}),
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    return project_service, calls


def project_ingester_service(
    project_service: FakeProjectService,
    *,
    provider_service: FakeProjectDataProviderService | None = None,
    runtime_settings: Settings | None = None,
) -> ProjectIngesterService:
    """Construct the service with fake dependencies."""
    return ProjectIngesterService(
        project_service=project_service,  # type: ignore
        project_data_provider_service=provider_service or FakeProjectDataProviderService(),  # type: ignore
        settings=runtime_settings or settings(Path("/tmp/project-ingester-tests")),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
@pytest.mark.parametrize(
    "authorized",
    [
        None,
        authorized_project(action=Action.READ),
        authorized_project(resource_type=ResourceType.SHARED_DATA_SOURCE),
        authorized_project(lifecycle_state="inactive"),
        authorized_project(locator=" "),
    ],
)
async def test_invalid_project_resource_is_rejected_before_project_load(monkeypatch, method_name, authorized) -> None:
    """Invalid resource authorization must not load a project or invoke downstream work."""
    project_service, calls = install_common_mocks(monkeypatch)
    service = project_ingester_service(project_service)
    method = getattr(service, method_name)

    with pytest.raises(PermissionError):
        await method("sead_change_request", authorized, request())

    assert project_service.loaded == []
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_mismatched_project_name_is_rejected_before_project_load(monkeypatch, method_name) -> None:
    """The request locator must exactly match the authorized project locator."""
    project_service, calls = install_common_mocks(monkeypatch)
    service = project_ingester_service(project_service)
    method = getattr(service, method_name)

    with pytest.raises(PermissionError):
        await method("sead_change_request", authorized_project(), request("Pilot"))

    assert not project_service.loaded
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_authorized_project_executor_needs_no_application_role(monkeypatch, tmp_path, method_name) -> None:
    """A valid project executor reaches both operations without an application role."""
    project_service, calls = install_common_mocks(monkeypatch)
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    method = getattr(service, method_name)

    result = await method("sead_change_request", authorized_project(), request())

    if method_name == "validate_project_tables":
        assert result.is_valid is True
    else:
        assert result.success is True
    assert project_service.loaded == ["pilot"]
    assert calls[0][0] == "normalize"


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_project_operations_attach_committed_approvals_from_normalization_snapshot(monkeypatch, tmp_path, method_name) -> None:
    """Validation and ingestion pass verified links and committed local-only approvals."""
    project_service, calls = install_common_mocks(
        monkeypatch,
        table_store={"site": pd.DataFrame({"site_id": [42, None], "site_name": ["Accepted Site", "Nordic Site"]})},
    )
    committed_at = datetime(2026, 10, 31, tzinfo=UTC)
    owner = LinkOwner(entity_name="site", target_field="site_name")
    accepted_link = Link(
        target_id=42,
        source=LinkSource.RECONCILIATION,
        committed_at=committed_at,
        owner=owner,
        verified_at=committed_at,
        created_by="operator",
    )
    approval = LocalOnlyApproval(
        owner=owner,
        committed_at=committed_at,
    )
    catalog = MappingCatalog(
        metadata=Metadata(project="pilot"),
        entities={
            "site": EntityMapping(
                local_key="site_name",
                public_id="site_id",
                links={
                    "Accepted Site": accepted_link,
                    "Zero Site": accepted_link.model_copy(update={"target_id": 0}),
                    "Manual Site": Link(
                        target_id=43,
                        source=LinkSource.MANUAL,
                        committed_at=committed_at,
                        created_by="operator",
                    ),
                    "Unowned Site": Link(
                        target_id=44,
                        source=LinkSource.RECONCILIATION,
                        committed_at=committed_at,
                        verified_at=committed_at,
                        created_by="operator",
                    ),
                    "Unverified Site": Link(
                        target_id=45,
                        source=LinkSource.RECONCILIATION,
                        committed_at=committed_at,
                        owner=owner,
                        created_by="operator",
                    ),
                },
                local_only_approvals={"Nordic Site": approval},
            )
        },
    )

    async def normalize(
        project,
        *,
        translate,
        drop_foreign_keys,
        default_entity,
        env_file,
        check_output_expectations=False,
        expectations_sidecar=None,
    ):  # pylint: disable=unused-argument
        calls.append(("normalize", (project, translate, drop_foreign_keys, default_entity, env_file)))
        return SimpleNamespace(
            table_store={"site": pd.DataFrame({"site_id": [42, None], "site_name": ["Accepted Site", "Nordic Site"]})},
            mapping_catalog=catalog,
            output_expectation_evaluation=None,
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    provider_context = TrustedProjectContext(
        project_name="pilot",
        provider_code="SEAD",
        provider_schema="pilot",
        scope_name="provider://pilot",
        data_provider_id=51,
        business_keys={"site": ("site_name",)},
    )
    service = project_ingester_service(
        project_service,
        provider_service=FakeProjectDataProviderService(provider_context),
        runtime_settings=settings(tmp_path),
    )
    reconciliation_catalog = EntityResolutionCatalog(
        version="3.0",
        service_url="",
        entities={
            "site": {
                "site_name": EntityResolutionSet(
                    metadata=EntityResolutionMetadata(remote=ResolutionTarget()),
                    links=[
                        ResolvedEntityPair(
                            local_key_value="Accepted Site",
                            source_value="Accepted Site",
                            status=DecisionStatus.ACCEPTED,
                            target_id=42,
                        ),
                        ResolvedEntityPair(
                            local_key_value="Zero Site",
                            source_value="Zero Site",
                            status=DecisionStatus.ACCEPTED,
                            target_id=0,
                        ),
                        ResolvedEntityPair(
                            local_key_value="Nordic Site",
                            source_value="Nordic Site",
                            status=DecisionStatus.LOCAL_ONLY,
                        ),
                    ],
                )
            }
        },
    )
    monkeypatch.setattr(service.reconciliation_catalog_manager, "load_catalog", lambda _project_name: reconciliation_catalog)
    FakeTableIngester.instances.clear()

    result = await getattr(service, method_name)("sead_change_request", authorized_project(), request())

    assert result.is_valid if method_name == "validate_project_tables" else result.success
    ingester_config = FakeTableIngester.instances[-1].config
    attached = ingester_config.extra["trusted_project_context"]
    assert attached.mapping_project_name == "pilot"
    assert attached.local_key_columns_by_entity == {"site": ("site_name",)}
    assert attached.local_only_approvals == {"site": {"Nordic Site": approval}}
    assert attached.verified_local_only_approval_owners == {"site": {"Nordic Site": approval.owner}}
    assert attached.verified_reconciliation_links == {"site": {"Accepted Site": 42, "Zero Site": 0}}
    assert sum(call[0] == "normalize" for call in calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
@pytest.mark.parametrize(
    ("catalog", "expected_error"),
    [
        (EntityResolutionCatalog(version="3.0", service_url="", entities={}), "references missing reconciliation specification"),
        (local_only_reconciliation_catalog(decision_key="different-key"), "has no matching local-only decision"),
        (
            local_only_reconciliation_catalog(decision_status=DecisionStatus.PROPOSED),
            "has no matching local-only decision",
        ),
    ],
)
async def test_project_operations_reject_unverified_local_only_approval(
    monkeypatch, tmp_path, method_name, catalog, expected_error
) -> None:
    """A sidecar approval must match its saved specification and local-only decision."""
    project_service, _ = install_common_mocks(
        monkeypatch,
        table_store={"site": pd.DataFrame({"site_id": [None], "site_name": ["Nordic Site"]})},
    )
    approval = LocalOnlyApproval(
        owner=LinkOwner(entity_name="site", target_field="site_name"),
        committed_at=datetime(2026, 10, 31, tzinfo=UTC),
    )
    mapping_catalog = MappingCatalog(
        metadata=Metadata(project="pilot"),
        entities={
            "site": EntityMapping(
                local_key="site_name",
                public_id="site_id",
                local_only_approvals={"Nordic Site": approval},
            )
        },
    )

    async def normalize(
        project,  # pylint: disable=unused-argument
        *,
        translate,  # pylint: disable=unused-argument
        drop_foreign_keys,  # pylint: disable=unused-argument
        default_entity,  # pylint: disable=unused-argument
        env_file,  # pylint: disable=unused-argument
        check_output_expectations=False,  # pylint: disable=unused-argument
        expectations_sidecar=None,  # pylint: disable=unused-argument
    ):
        return SimpleNamespace(
            table_store={"site": pd.DataFrame({"site_id": [None], "site_name": ["Nordic Site"]})},
            mapping_catalog=mapping_catalog,
            output_expectation_evaluation=None,
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    monkeypatch.setattr(service.reconciliation_catalog_manager, "load_catalog", lambda _project_name: catalog)
    FakeTableIngester.instances.clear()

    result = await getattr(service, method_name)("sead_change_request", authorized_project(), request())

    if method_name == "validate_project_tables":
        assert result.is_valid is False
        error = result.errors[0]
    else:
        assert result.success is False
        error = result.error_details or ""
    assert expected_error in error
    assert not FakeTableIngester.instances


def test_attach_local_only_approvals_rejects_stale_curated_values(monkeypatch, tmp_path) -> None:
    approval = LocalOnlyApproval(
        owner=LinkOwner(entity_name="site", target_field="site_name"),
        committed_at=datetime(2026, 10, 31, tzinfo=UTC),
        curated_values={"site_name": "Exported Name"},
    )
    mapping_catalog = MappingCatalog(
        metadata=Metadata(project="pilot"),
        entities={
            "site": EntityMapping(
                local_key="site_name",
                public_id="site_id",
                local_only_approvals={"Nordic Site": approval},
            )
        },
    )
    reconciliation_catalog = EntityResolutionCatalog(
        version="3.0",
        service_url="",
        entities={
            "site": {
                "site_name": EntityResolutionSet(
                    metadata=EntityResolutionMetadata(remote=ResolutionTarget()),
                    links=[
                        ResolvedEntityPair(
                            local_key_value="Nordic Site",
                            source_value="Nordic Site",
                            status=DecisionStatus.LOCAL_ONLY,
                            curated_values={"site_name": "Current Name"},
                        )
                    ],
                )
            }
        },
    )
    service = project_ingester_service(FakeProjectService(), runtime_settings=settings(tmp_path))
    monkeypatch.setattr(service.reconciliation_catalog_manager, "load_catalog", lambda _project_name: reconciliation_catalog)
    config = SimpleNamespace(
        extra={
            TRUSTED_PROJECT_CONTEXT_KEY: TrustedProjectContext(
                project_name="pilot",
                provider_code="SEAD",
                provider_schema="pilot",
                scope_name="provider://pilot",
                data_provider_id=51,
            )
        }
    )

    with pytest.raises(ProjectIngesterConfigurationError, match="re-export the reconciliation approval"):
        service._attach_local_only_approvals("sead_change_request", "pilot", config, mapping_catalog)


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_project_operations_reject_sidecar_for_different_project(monkeypatch, tmp_path, method_name) -> None:
    """A normalization snapshot from another project must not reach the ingester."""
    project_service, _ = install_common_mocks(monkeypatch)
    catalog = MappingCatalog(metadata=Metadata(project="other-project"))

    async def normalize(*_args, **_kwargs):
        return SimpleNamespace(
            table_store={},
            mapping_catalog=catalog,
            output_expectation_evaluation=None,
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    FakeTableIngester.instances.clear()

    result = await getattr(service, method_name)("sead_change_request", authorized_project(), request())

    assert result.is_valid is False if method_name == "validate_project_tables" else result.success is False
    assert "does not match authorized project" in (result.errors[0] if method_name == "validate_project_tables" else result.error_details)
    assert not FakeTableIngester.instances


def test_unknown_ingester_raises_resource_not_found(monkeypatch) -> None:
    """An ingester that is not registered is reported as missing, not as a data error."""
    monkeypatch.setattr(project_ingester_module, "get_ingester_registry", lambda: SimpleNamespace(get=lambda key: None))

    with pytest.raises(ResourceNotFoundError, match="Ingester 'unknown' not found"):
        ProjectIngesterService._get_table_ingester("unknown")


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_direct_call_rejects_unvalidated_request_object_before_loading(monkeypatch, method_name) -> None:
    """Raw mappings cannot bypass strict request-model validation."""
    project_service, calls = install_common_mocks(monkeypatch)
    service = project_ingester_service(project_service)
    method = getattr(service, method_name)

    with pytest.raises(TypeError, match="ProjectIngesterRequest"):
        await method(
            "sead_change_request",
            authorized_project(),
            {"project_name": "pilot"},  # type: ignore
        )

    assert project_service.loaded == []
    assert not calls


@pytest.mark.asyncio
async def test_project_specification_failure_stops_before_normalization(monkeypatch) -> None:
    """Failed project specification checks return errors without table work."""
    project_service, calls = install_common_mocks(
        monkeypatch,
        specification_valid=False,
        specification_errors=[],
    )
    service = project_ingester_service(project_service)

    result = await service.validate_project_tables("sead_change_request", authorized_project(), request())

    assert result.is_valid is False
    assert result.errors == ["Project configuration validation failed"]
    assert not calls


@pytest.mark.asyncio
async def test_project_specification_exception_returns_project_error(monkeypatch) -> None:
    """An exception during project specification checks is returned as a project error."""
    project_service, calls = install_common_mocks(monkeypatch)

    class RaisingSpecification:
        errors = []
        warnings = []

        def __init__(self, cfg, expectations_sidecar=None) -> None:  # pylint: disable=unused-argument
            pass

        def is_satisfied_by(self) -> bool:
            raise ValueError("bad project")

    monkeypatch.setattr(project_ingester_module, "CompositeProjectSpecification", RaisingSpecification)
    service = project_ingester_service(project_service)

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.message == "Project validation failed"
    assert "bad project" in (result.error_details or "")
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize("run_id_conflict", [True, False])
async def test_run_id_conflict_is_returned_from_validation_and_ingestion(monkeypatch, tmp_path, run_id_conflict) -> None:
    """The client needs the conflict to know that the next run must have a new run ID."""
    project_service, _calls = install_common_mocks(monkeypatch)
    monkeypatch.setattr(FakeTableIngester, "validation_result", ValidationResult(is_valid=False, run_id_conflict=run_id_conflict))
    monkeypatch.setattr(
        FakeTableIngester,
        "ingestion_result",
        IngestionResult(success=False, message="Identity resolution incomplete", run_id_conflict=run_id_conflict),
    )
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    validation = await service.validate_project_tables("sead_change_request", authorized_project(), request())
    ingestion = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert validation.run_id_conflict is run_id_conflict
    assert ingestion.run_id_conflict is run_id_conflict


@pytest.mark.asyncio
async def test_warning_only_project_continues_and_table_validation_results_are_preserved(monkeypatch, tmp_path) -> None:
    """Project warnings do not block work, and validation result details are returned."""
    project_service, calls = install_common_mocks(
        monkeypatch,
        specification_warnings=["project warning"],
    )
    FakeTableIngester.instances.clear()
    FakeTableIngester.validation_result = ValidationResult(
        is_valid=True,
        warnings=["table warning"],
        infos=["table info"],
        pending_confirmation_report={"status": "pending"},
    )
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.validate_project_tables("sead_change_request", authorized_project(), request())

    ingester = FakeTableIngester.instances[-1]
    assert result.is_valid is True
    assert result.warnings == ["project warning", "table warning"]
    assert result.infos == ["table info"]
    assert result.pending_confirmation_report == {"status": "pending"}
    assert ingester.validation_call is not None
    assert ingester.validation_call[1] == "project:pilot"
    assert calls[0][0] == "normalize"


@pytest.mark.asyncio
async def test_project_validation_uses_standin_dependencies_without_changing_dispatch(monkeypatch, tmp_path) -> None:
    """Only project Validate receives the local SIMS and sequence stand-ins."""
    project_service, _calls = install_common_mocks(monkeypatch)
    FakeTableIngester.instances.clear()
    output_folder = tmp_path / "generated/change-requests"
    service = project_ingester_service(
        project_service,
        runtime_settings=settings(tmp_path, INGEST_OUTPUT_DIR=output_folder),
    )

    validation = await service.validate_project_tables("sead_change_request", authorized_project(), request())
    validation_config = FakeTableIngester.instances[-1].config
    assert validation.is_valid is True
    assert validation_config.extra["dry_run"] is True
    assert isinstance(validation_config.extra["collision_checker"], DryRunTargetChecker)
    assert not output_folder.exists()

    await service.ingest_project_tables("sead_change_request", authorized_project(), request())
    dispatch_config = FakeTableIngester.instances[-1].config

    assert "dry_run" not in dispatch_config.extra
    assert not isinstance(dispatch_config.extra["collision_checker"], DryRunTargetChecker)


@pytest.mark.asyncio
async def test_validation_standins_follow_configured_sims_client_not_ingester_key(monkeypatch, tmp_path) -> None:
    """Validation uses stand-ins whenever runtime config supplies a SIMS client."""
    project_service, _calls = install_common_mocks(monkeypatch)
    FakeTableIngester.instances.clear()
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda key, extra, configured_settings: {**extra, "sims_client": object()},
    )
    monkeypatch.setattr(
        project_ingester_module,
        "use_validation_dependencies",
        lambda extra, configured_settings, transport, placeholder_ids: {**extra, "dry_run": True},
    )
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.validate_project_tables("other_ingester", authorized_project(), request())

    assert result.is_valid is True
    assert FakeTableIngester.instances[-1].config.extra["dry_run"] is True


@pytest.mark.asyncio
async def test_file_only_ingester_returns_file_input_error_without_normalization(monkeypatch) -> None:
    """A registered file-only ingester gets a clear table-capability error."""
    project_service, calls = install_common_mocks(monkeypatch, registry_ingester=FakeFileIngester)
    service = project_ingester_service(project_service)

    validation = await service.validate_project_tables("sead", authorized_project(), request())
    ingestion = await service.ingest_project_tables("sead", authorized_project(), request())

    assert validation.is_valid is False
    assert "file input" in validation.errors[0].lower()
    assert ingestion.success is False
    assert ingestion.message == "File input required"
    assert "file input" in (ingestion.error_details or "").lower()
    assert not calls


@pytest.mark.asyncio
async def test_table_only_ingester_without_lifecycle_is_rejected(monkeypatch) -> None:
    """Reject table-capable classes that lack the configured ingester lifecycle."""
    project_service, calls = install_common_mocks(monkeypatch, registry_ingester=FakeTableOnlyIngester)
    service = project_ingester_service(project_service)

    validation = await service.validate_project_tables("sead", authorized_project(), request())
    ingestion = await service.ingest_project_tables("sead", authorized_project(), request())

    assert validation.is_valid is False
    assert "configured table-ingester lifecycle" in validation.errors[0]
    assert ingestion.success is False
    assert ingestion.message == "File input required"
    assert "configured table-ingester lifecycle" in (ingestion.error_details or "")
    assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "setting_override",
    [
        {"INGEST_TARGET_HOST": None},
        {"INGEST_TARGET_DBNAME": None},
        {"INGEST_TARGET_USER": None},
        {"INGEST_OUTPUT_DIR": None},
    ],
)
async def test_missing_backend_settings_stop_before_provider_or_normalization(monkeypatch, tmp_path, setting_override) -> None:
    """Incomplete server-owned target settings stop before provider, runtime, or table work."""
    project_service, calls = install_common_mocks(monkeypatch)
    provider_service = FakeProjectDataProviderService()
    injections: list[str] = []
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda key, extra, settings: injections.append("runtime") or extra,
    )
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_database_dependencies",
        lambda key, extra, db_config: injections.append("database") or extra,
    )
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path, **setting_override),
    )

    result = await service.validate_project_tables("sead_change_request", authorized_project(), request())

    assert result.is_valid is False
    assert result.errors
    assert not provider_service.projects
    assert not injections
    assert not calls


@pytest.mark.asyncio
async def test_trusted_config_uses_backend_values_and_only_named_submission_fields(monkeypatch, tmp_path) -> None:
    """The injected config excludes request overrides and uses the authorized project."""
    project_service, calls = install_common_mocks(monkeypatch)
    provider_service = FakeProjectDataProviderService()
    injection_order: list[str] = []

    def inject_runtime(key, extra, configured_settings):  # pylint: disable=unused-argument
        injection_order.append("runtime")
        assert set(extra) == {"target_model", "trusted_project_context", "submission_context", "deploy_strategy"}
        return dict(extra)

    def inject_database(key, extra, db_config):  # pylint: disable=unused-argument
        injection_order.append("database")
        assert db_config == {
            "host": "target-db",
            "port": 5444,
            "dbname": "sead_test",
            "user": "ingester",
        }
        return dict(extra)

    monkeypatch.setattr(project_ingester_module, "inject_ingester_runtime_dependencies", inject_runtime)
    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", inject_database)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path),
    )

    project_request = request().model_copy(update={"deploy_strategy": "direct"})
    result = await service.validate_project_tables("sead_change_request", authorized_project(), project_request)

    config = FakeTableIngester.instances[-1].config
    assert result.is_valid is True
    assert config.host == "target-db"
    assert config.port == 5444
    assert config.dbname == "sead_test"
    assert config.user == "ingester"
    assert config.output_folder == str(tmp_path / "generated/change-requests")
    assert config.submission_name == "pilot-run"
    assert config.data_types == "mal"
    assert set(config.extra) == {"target_model", "trusted_project_context", "submission_context", "deploy_strategy"}
    assert config.extra["submission_context"]["project_name"] == "pilot"
    assert "scope_name" not in config.extra["submission_context"]
    assert config.extra["deploy_strategy"] == "direct"
    assert config.extra["trusted_project_context"].project_name == "pilot"
    assert injection_order == ["runtime", "database"]
    assert provider_service.projects == [project_service.project]
    assert project_service.loaded == ["pilot"]
    assert calls[0][1][1:4] == (False, False, None)


@pytest.mark.asyncio
async def test_missing_target_model_stops_before_provider_or_normalization(monkeypatch, tmp_path) -> None:
    """A project without a resolved target model cannot start ingester work."""
    project_service, calls = install_common_mocks(monkeypatch)
    provider_service = FakeProjectDataProviderService()
    mapped = core_project(target_model=None)
    monkeypatch.setattr(project_ingester_module.ProjectMapper, "to_core", staticmethod(lambda project: mapped))
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda *args: pytest.fail("Runtime injection must not happen for a missing target model"),
    )
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path),
    )

    result = await service.validate_project_tables("sead_change_request", authorized_project(), request())

    assert result.is_valid is False
    assert "metadata.target_model" in result.errors[0]
    assert not provider_service.projects
    assert not calls


@pytest.mark.asyncio
async def test_invalid_target_model_stops_before_provider_or_normalization(monkeypatch, tmp_path) -> None:
    """An invalid resolved target model cannot reach provider or runtime services."""
    project_service, calls = install_common_mocks(monkeypatch)
    provider_service = FakeProjectDataProviderService()
    mapped = core_project(target_model={"model": {"name": "missing-version"}})
    monkeypatch.setattr(project_ingester_module.ProjectMapper, "to_core", staticmethod(lambda project: mapped))
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda *args: pytest.fail("Runtime injection must not happen for an invalid target model"),
    )
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path),
    )

    result = await service.validate_project_tables("sead_change_request", authorized_project(), request())

    assert result.is_valid is False
    assert result.errors
    assert not provider_service.projects
    assert not calls


@pytest.mark.asyncio
async def test_provider_binding_failure_stops_before_runtime_injection(monkeypatch, tmp_path) -> None:
    """A missing registered provider binding cannot reach runtime clients or table work."""
    project_service, calls = install_common_mocks(monkeypatch)
    provider_service = FakeProjectDataProviderService()
    injections: list[str] = []

    def fail_build_context(project: Project) -> TrustedProjectContext:
        raise ProjectDataProviderError("Provider-schema pair is not registered")

    provider_service.build_trusted_context = fail_build_context
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda *args: injections.append("runtime") or args[1],
    )
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_database_dependencies",
        lambda *args: injections.append("database") or args[1],
    )
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path),
    )

    result = await service.validate_project_tables("sead_change_request", authorized_project(), request())

    assert result.is_valid is False
    assert "not registered" in result.errors[0]
    assert not injections
    assert not calls


@pytest.mark.asyncio
async def test_successful_ingest_writes_only_bundle_under_managed_root(monkeypatch, tmp_path) -> None:
    """The helper passes normalized tables to the real ingester without workbook I/O."""

    project_service, calls = install_common_mocks(monkeypatch, registry_ingester=SeadChangeRequestIngester)
    provider_service = FakeProjectDataProviderService()
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda key, extra, configured_settings: dict(extra),
    )
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_database_dependencies",
        lambda key, extra, db_config: dict(extra),
    )
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path),
    )
    monkeypatch.setattr(pd, "read_excel", lambda *args, **kwargs: pytest.fail("The helper must not read a workbook"))

    validation = await service.validate_project_tables("sead_change_request", authorized_project(), request())
    output_root = tmp_path / "generated/change-requests"
    assert validation.is_valid is True
    assert not output_root.exists()

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is True
    assert result.records_processed == 0
    assert result.scope_name == "provider://pilot"
    assert result.run_id is not None
    assert result.deploy_artifact is not None
    assert result.output_path is not None
    assert calls[0][0] == "normalize"
    run_folders = [path for path in output_root.iterdir() if path.is_dir()]
    assert len(run_folders) == 1
    bundle_dirs = [path for path in run_folders[0].iterdir() if path.is_dir()]
    assert len(bundle_dirs) == 1
    assert Path(result.output_path).resolve() == bundle_dirs[0].resolve()
    bundle_files = {path.relative_to(bundle_dirs[0]).as_posix() for path in bundle_dirs[0].rglob("*") if path.is_file()}
    assert any(path.startswith("deploy/") for path in bundle_files)
    assert any(path.startswith("revert/") for path in bundle_files)
    assert any(path.startswith("verify/") for path in bundle_files)
    assert "manifest.json" in bundle_files
    assert not any(path.lower().endswith((".xlsx", ".xls")) for path in bundle_files)


class _DirectFkCollisionChecker:
    """Return deterministic target lookup results for saved-project service tests."""

    def __init__(self, existing_id: int) -> None:
        self.existing_id = existing_id

    async def target_id_column_type(self, _table_name: str, _column_name: str) -> str:
        return "integer"

    async def target_id_exists(self, _table_name: str, _column_name: str, target_id: int) -> bool:
        return target_id == self.existing_id

    async def row_exists(self, _table_name: str, _filters: dict[str, object]) -> bool:
        return True


@pytest.mark.asyncio
@pytest.mark.parametrize(("target_id", "expected_valid"), [(42, True), (999, False)])
async def test_saved_direct_fk_map_reaches_validation_and_ingestion_through_real_mapper_and_ingester(
    monkeypatch, tmp_path, target_id, expected_valid
) -> None:
    """Use the saved map in both table methods, accepting only IDs found by target lookup."""
    project = saved_direct_fk_project()
    project_service = FakeProjectService(project)
    provider_service = FakeProjectDataProviderService()
    source_tables = {"location": pd.DataFrame({"location_id": [None], "location_type_id": [target_id]})}
    checker = _DirectFkCollisionChecker(existing_id=42)
    seen_maps: list[dict[str, dict[str, str]]] = []

    class ValidSpecification:
        def __init__(self, _cfg, expectations_sidecar=None) -> None:  # pylint: disable=unused-argument
            self.errors: list[str] = []
            self.warnings: list[str] = []

        def is_satisfied_by(self) -> bool:
            return True

    monkeypatch.setattr(project_ingester_module, "CompositeProjectSpecification", ValidSpecification)

    async def normalize(
        mapped_project,
        *,
        translate,
        drop_foreign_keys,
        default_entity,
        env_file,
        check_output_expectations=False,
        expectations_sidecar=None,
    ):  # pylint: disable=unused-argument
        assert mapped_project.get_table("location").foreign_keys == []
        return SimpleNamespace(
            table_store=source_tables,
            mapping_catalog=None,
            output_expectation_evaluation=None,
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)

    def inject_runtime(key, extra, configured_settings):  # pylint: disable=unused-argument
        seen_maps.append(extra["foreign_key_value_sources"])
        return with_tracked_rows(
            {
                **extra,
                "identity_assignments": {"location": {0: {"state": "newly_allocated_entity", "target_id": 601}}},
            }
        )

    monkeypatch.setattr(project_ingester_module, "inject_ingester_runtime_dependencies", inject_runtime)

    def inject_database(key, extra, db_config):  # pylint: disable=unused-argument
        return {**extra, "collision_checker": checker}

    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", inject_database)
    runtime_settings = settings(tmp_path, INGEST_OUTPUT_DIR=tmp_path / "generated/change-requests")
    service = ProjectIngesterService(
        project_service=project_service,  # type: ignore[arg-type]
        project_data_provider_service=provider_service,  # type: ignore[arg-type]
        settings=runtime_settings,
    )

    validation = await service.validate_project_tables("sead_change_request", authorized_project(), request())
    ingestion = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    expected_map = {"location": {"location_type": "public_id"}}
    assert validation.is_valid is expected_valid
    assert ingestion.success is expected_valid
    assert seen_maps == [expected_map, expected_map]
    if expected_valid:
        assert ingestion.output_path is not None
        assert ingestion.deploy_artifact is not None
        manifest = json.loads((Path(ingestion.output_path) / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["direct_target_id_foreign_keys"] == [
            {"source_entity": "location", "target_entity": "location_type", "column": "location_type_id"}
        ]
        assert str(target_id) in ingestion.deploy_artifact["deploy_sql"]
    else:
        assert "value 999" in validation.errors[0]
        assert "value 999" in (ingestion.error_details or "")
        output_root = tmp_path / "generated/change-requests"
        assert not output_root.exists() or not list(output_root.glob("**/*"))


@pytest.mark.asyncio
async def test_invalid_output_expectation_stops_ingestion_before_normalization(monkeypatch, tmp_path) -> None:
    """The real composite check rejects invalid sidecar expectations before normalization or writes."""
    project_file = write_expectations_sidecar(
        tmp_path,
        [{"name": "missing-site", "entity": "missing", "metric": "row_count", "equals": 0}],
    )
    project = Project(
        metadata=ProjectMetadata(name="pilot", entity_count=0, file_path=project_file),
        entities={},
        options={},
    )
    project_service = FakeProjectService(project)
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    FakeTableIngester.instances.clear()
    monkeypatch.setattr(
        project_ingester_module,
        "normalize_project",
        lambda *args, **kwargs: pytest.fail("Invalid declarations must stop before normalization"),
    )

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.message == "Project validation failed"
    assert "shapeshifter.expectations.yml: expectations[0].entity" in (result.error_details or "")
    assert not FakeTableIngester.instances


@pytest.mark.asyncio
async def test_malformed_sidecar_expectation_stops_ingestion_before_normalization(monkeypatch, tmp_path) -> None:
    """A file that exists but cannot be parsed blocks ingestion and names the sidecar."""
    (tmp_path / "shapeshifter.expectations.yml").write_text("expectations: [unclosed\n", encoding="utf-8")
    project = Project(
        metadata=ProjectMetadata(name="pilot", entity_count=0, file_path=str(tmp_path / "shapeshifter.yml")),
        entities={},
        options={},
    )
    project_service = FakeProjectService(project)
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    monkeypatch.setattr(
        project_ingester_module,
        "normalize_project",
        lambda *args, **kwargs: pytest.fail("Invalid declarations must stop before normalization"),
    )

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.message == "Project validation failed"
    assert "shapeshifter.expectations.yml" in (result.error_details or "")


@pytest.mark.asyncio
@pytest.mark.parametrize("sidecar_exists", [False, True])
async def test_retired_expectation_options_key_stops_ingestion_before_normalization(monkeypatch, tmp_path, sidecar_exists) -> None:
    """The retired options key fails with the replacement file named, with or without a sidecar."""
    expectations = [{"name": "site-count", "entity": "site", "metric": "row_count", "equals": 1}]
    project_file = write_expectations_sidecar(tmp_path, expectations) if sidecar_exists else str(tmp_path / "shapeshifter.yml")
    project = Project(
        metadata=ProjectMetadata(name="pilot", entity_count=0, file_path=project_file),
        entities={},
        options={"output_expectations": expectations},
    )
    project_service = FakeProjectService(project)
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    monkeypatch.setattr(
        project_ingester_module,
        "normalize_project",
        lambda *args, **kwargs: pytest.fail("Invalid declarations must stop before normalization"),
    )

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert "options.output_expectations" in (result.error_details or "")
    assert "shapeshifter.expectations.yml" in (result.error_details or "")


@pytest.mark.asyncio
async def test_valid_output_expectation_reaches_project_ingestion(monkeypatch, tmp_path) -> None:
    """A valid sidecar declaration passes the real mapper and composite check before ingestion."""
    project_file = write_expectations_sidecar(
        tmp_path,
        [{"name": "site-count", "entity": "site", "metric": "row_count", "equals": 1}],
    )
    project = Project(
        metadata=ProjectMetadata(name="pilot", entity_count=1, target_model=valid_target_model(), file_path=project_file),
        entities={
            "site": {
                "type": "sql",
                "columns": ["site_key", "site_name"],
                "keys": ["site_key"],
                "data_source": "db1",
                "query": "SELECT 1",
            }
        },
        options={
            "data_sources": {"db1": {"driver": "postgresql"}},
        },
    )
    project_service = FakeProjectService(project)
    calls: list[dict[str, Any]] = []

    async def normalize(*_args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            table_store={"site": pd.DataFrame({"site_id": [1]})},
            mapping_catalog=None,
            output_expectation_evaluation=evaluation_of(
                output_expectation_result(
                    name="site-count",
                    entity="site",
                    measured_value=1,
                    expected_limit={"equals": 1},
                )
            ),
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    monkeypatch.setattr(project_ingester_module, "get_ingester_registry", lambda: FakeRegistry(FakeTableIngester))
    monkeypatch.setattr(project_ingester_module, "inject_ingester_runtime_dependencies", lambda _key, extra, _settings: extra)
    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", lambda _key, extra, _config: extra)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    validation = await service.validate_project_tables("sead_change_request", authorized_project(), request())
    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert validation.is_valid is True
    assert result.success is True
    assert calls[0].get("check_output_expectations", False) is False
    assert calls[1]["check_output_expectations"] is True
    assert calls[1]["expectations_sidecar"].expectations[0]["name"] == "site-count"
    assert FakeTableIngester.instances[-1].ingestion_call is not None
    assert [item.name for item in result.output_expectation_results] == ["site-count"]
    assert result.output_expectation_results[0].status == "pass"
    assert result.output_expectation_results[0].measured_value == 1


@pytest.mark.asyncio
async def test_expectation_ingestion_loads_sidecar_once_for_validation_and_normalization(monkeypatch, tmp_path) -> None:
    """Validation and normalization share one sidecar snapshot for a full ingestion run."""
    from backend.app.services import project_ingester_service as ingester_module  # pylint: disable=reimported,import-outside-toplevel

    project_file = write_expectations_sidecar(
        tmp_path,
        [{"name": "site-count", "entity": "site", "metric": "row_count", "equals": 1}],
    )
    project = Project(
        metadata=ProjectMetadata(name="pilot", entity_count=1, target_model=valid_target_model(), file_path=project_file),
        entities={
            "site": {
                "type": "sql",
                "columns": ["site_key", "site_name"],
                "keys": ["site_key"],
                "data_source": "db1",
                "query": "SELECT 1",
            }
        },
        options={"data_sources": {"db1": {"driver": "postgresql"}}},
    )
    real_load = ingester_module.load_expectations_sidecar
    load_count = 0

    def counting_load(project_filename: str | None):
        nonlocal load_count
        load_count += 1
        return real_load(project_filename)

    monkeypatch.setattr(ingester_module, "load_expectations_sidecar", counting_load)
    captured: list[dict[str, Any]] = []
    sidecar_path = tmp_path / "shapeshifter.expectations.yml"

    async def normalize(*_args, **kwargs):
        captured.append(kwargs)
        sidecar_path.unlink()
        return SimpleNamespace(
            table_store={"site": pd.DataFrame({"site_id": [1]})},
            mapping_catalog=None,
            output_expectation_evaluation=evaluation_of(output_expectation_result(name="site-count")),
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    monkeypatch.setattr(project_ingester_module, "get_ingester_registry", lambda: FakeRegistry(FakeTableIngester))
    monkeypatch.setattr(project_ingester_module, "inject_ingester_runtime_dependencies", lambda _key, extra, _settings: extra)
    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", lambda _key, extra, _config: extra)
    service = project_ingester_service(FakeProjectService(project), runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is True
    assert load_count == 1
    assert captured[0]["expectations_sidecar"].expectations[0]["name"] == "site-count"
    assert not sidecar_path.exists()


@pytest.mark.asyncio
async def test_dry_run_expectation_results_are_reported(monkeypatch, tmp_path) -> None:
    """A project-table dry run retains its output expectation results."""
    evaluation = evaluation_of(output_expectation_result(name="sample-count"))
    project_service, _ = install_common_mocks(monkeypatch, output_expectation_evaluation=evaluation)
    projects_dir = tmp_path / "projects"
    projects_dir.mkdir()
    FakeTableIngester.instances.clear()
    service = project_ingester_service(
        project_service,
        runtime_settings=settings(
            tmp_path,
            PROJECTS_DIR=projects_dir,
            INGEST_OUTPUT_DIR=None,
            INGEST_STAGING_TARGET_SCHEMA="public",
        ),
    )

    result = await service.dry_run_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is True
    assert [item.name for item in result.output_expectation_results] == ["sample-count"]


@pytest.mark.asyncio
async def test_failed_output_expectations_block_project_ingestion_writes(monkeypatch, tmp_path) -> None:
    """A failed expectation returns every result and never reaches the ingester."""
    evaluation = evaluation_of(
        output_expectation_result(
            name="site-count",
            entity="site",
            status="fail",
            measured_value=3,
            expected_limit={"equals": 2},
            failure_reason="Expected 2 rows but measured 3.",
        ),
        output_expectation_result(
            name="site-group",
            entity="site",
            metric="grouped_row_count",
            group_value="SEAD",
            status="fail",
            measured_value=4,
            expected_limit={"max": 1},
            failure_reason="Expected at most 1 row but measured 4.",
        ),
        output_expectation_result(
            name="site-group",
            entity="site",
            metric="grouped_row_count",
            group_value=True,
            measured_value=1,
            expected_limit={"equals": 1},
        ),
    )
    project_service, _ = install_common_mocks(monkeypatch, output_expectation_evaluation=evaluation)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.records_processed == 0
    assert result.output_path is None
    assert result.deploy_artifact is None
    assert result.message == "Output expectation checks failed; no tables were ingested."
    assert [item.name for item in result.output_expectation_results] == ["site-count", "site-group", "site-group"]
    assert [item.group_value for item in result.output_expectation_results] == [None, "SEAD", True]
    assert [item.status for item in result.output_expectation_results] == ["fail", "fail", "pass"]
    assert [item.measured_value for item in result.output_expectation_results] == [3, 4, 1]
    assert "Expected 2 rows but measured 3." in (result.error_details or "")
    assert "Expected at most 1 row but measured 4." in (result.error_details or "")
    assert not FakeTableIngester.instances


@pytest.mark.asyncio
async def test_missing_expected_entity_fails_project_ingestion_without_measurement(monkeypatch, tmp_path) -> None:
    """An absent expected entity fails explicitly and keeps a null measurement."""
    evaluation = evaluation_of(
        output_expectation_result(
            name="site-count",
            entity="missing_site",
            status="fail",
            measured_value=None,
            failure_reason="Expected entity 'missing_site' is missing from the normalized output.",
        )
    )
    project_service, _ = install_common_mocks(monkeypatch, output_expectation_evaluation=evaluation)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.output_expectation_results[0].entity == "missing_site"
    assert result.output_expectation_results[0].measured_value is None
    assert result.output_expectation_results[0].failure_reason is not None
    assert "missing_site" in (result.error_details or "")
    assert not FakeTableIngester.instances


@pytest.mark.asyncio
async def test_incomplete_unconfigured_entity_blocks_project_ingestion_writes(monkeypatch, tmp_path) -> None:
    """A passing evaluation cannot ingest partial output from another entity."""
    evaluation = evaluation_of(output_expectation_result(name="sample-count"))
    project_service, _ = install_common_mocks(
        monkeypatch,
        output_expectation_evaluation=evaluation,
        incomplete_entities={"location": "DataSourceError: connection refused"},
    )
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.message == "Full-run output is incomplete; no tables were ingested."
    assert "entity 'location'" in (result.error_details or "")
    assert "connection refused" in (result.error_details or "")
    assert [item.name for item in result.output_expectation_results] == ["sample-count"]
    assert not FakeTableIngester.instances


@pytest.mark.asyncio
@pytest.mark.parametrize(("translate", "drop_foreign_keys"), [(False, False), (True, True)])
async def test_passing_output_expectations_ingest_transformed_tables_and_report_recorded_results(
    monkeypatch, tmp_path, translate, drop_foreign_keys
) -> None:
    """The gate uses the recorded pre-translation result while the ingester receives transformed tables."""
    evaluation = evaluation_of(
        output_expectation_result(
            name="site-key-count",
            entity="site",
            metric="distinct_key_count",
            measured_value=2,
            expected_limit={"min": 2, "max": 2},
        )
    )
    transformed_tables = {"site_target": pd.DataFrame({"site_id": [1, 2]})}
    project_service, calls = install_common_mocks(
        monkeypatch,
        table_store=transformed_tables,
        output_expectation_evaluation=evaluation,
    )
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))
    ingest_request = request().model_copy(update={"translate": translate, "drop_foreign_keys": drop_foreign_keys})

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), ingest_request)

    ingester = FakeTableIngester.instances[-1]
    assert result.success is True
    assert ingester.ingestion_call is not None
    assert ingester.ingestion_call[0] is transformed_tables
    assert [item.entity for item in result.output_expectation_results] == ["site"]
    assert result.output_expectation_results[0].measured_value == 2
    assert result.output_expectation_results[0].expected_limit == {"min": 2, "max": 2}
    assert calls[-1][1][1] is translate
    assert calls[-1][1][2] is drop_foreign_keys


@pytest.mark.asyncio
async def test_project_without_output_expectations_keeps_existing_ingestion(monkeypatch, tmp_path) -> None:
    """Projects without expectations ingest as before and report an empty result list."""
    project_service, _ = install_common_mocks(monkeypatch)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is True
    assert result.output_expectation_results == []
    assert FakeTableIngester.instances[-1].ingestion_call is not None


@pytest.mark.asyncio
async def test_downstream_ingester_failure_still_reports_expectation_results(monkeypatch, tmp_path) -> None:
    """A failing ingester keeps the passing expectation results in its response."""
    evaluation = evaluation_of(output_expectation_result(name="sample-count"))
    project_service, _ = install_common_mocks(monkeypatch, output_expectation_evaluation=evaluation)
    monkeypatch.setattr(
        FakeTableIngester,
        "ingestion_result",
        IngestionResult(
            success=False,
            message="Ingester data validation failed",
            records_inserted=0,
            error_details="Invalid normalized rows",
        ),
    )
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    assert result.success is False
    assert result.error_details == "Invalid normalized rows"
    assert [item.name for item in result.output_expectation_results] == ["sample-count"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("value_source", "expected_map"),
    [("system_id", {"location": {"location_type": "system_id"}}), (None, None)],
)
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_saved_default_and_explicit_system_id_keep_the_core_link_and_config_shape(
    monkeypatch, tmp_path, value_source, expected_map, method_name
) -> None:
    """Keep the local Core link and omit the config map when the saved project has no declaration."""
    project_service = FakeProjectService(saved_direct_fk_project(value_source=value_source, foreign_keys=[{"entity": "location_type"}]))

    class ValidSpecification:
        def __init__(self, _cfg, expectations_sidecar=None) -> None:  # pylint: disable=unused-argument
            self.errors: list[str] = []
            self.warnings: list[str] = []

        def is_satisfied_by(self) -> bool:
            return True

    monkeypatch.setattr(project_ingester_module, "CompositeProjectSpecification", ValidSpecification)

    async def normalize(*_args, **_kwargs):
        return SimpleNamespace(
            table_store={"location": pd.DataFrame({"location_type_id": [1]})},
            mapping_catalog=None,
            output_expectation_evaluation=None,
            incomplete_entities={},
        )

    monkeypatch.setattr(project_ingester_module, "normalize_project", normalize)
    monkeypatch.setattr(
        project_ingester_module,
        "get_ingester_registry",
        lambda: FakeRegistry(FakeTableIngester),
    )
    monkeypatch.setattr(project_ingester_module, "inject_ingester_runtime_dependencies", lambda _key, extra, _settings: extra)
    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", lambda _key, extra, _config: extra)
    FakeTableIngester.instances.clear()
    FakeTableIngester.validation_result = ValidationResult(is_valid=True)
    FakeTableIngester.ingestion_result = IngestionResult(
        success=True,
        message="bundle generated",
        records_inserted=1,
        scope_name="provider://pilot",
        run_id="run-1",
        deploy_artifact={"deploy_sql": "SELECT 1;"},
    )
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await getattr(service, method_name)("sead_change_request", authorized_project(), request())

    assert result.is_valid is True if method_name == "validate_project_tables" else result.success is True
    config = FakeTableIngester.instances[-1].config
    if expected_map is None:
        assert "foreign_key_value_sources" not in config.extra
    else:
        assert config.extra["foreign_key_value_sources"] == expected_map
    mapped_project = ProjectMapper.to_core(project_service.project)
    assert mapped_project.get_table("location").foreign_keys


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("columns", "foreign_keys", "expected_code"),
    [
        (["location_type_id"], [{"entity": "location_type"}], "DIRECT_FK_CORE_LINK_CONFLICT"),
        (["location_name"], None, "DIRECT_FK_OUTPUT_COLUMN_MISSING"),
    ],
)
@pytest.mark.parametrize("method_name", ["validate_project_tables", "ingest_project_tables"])
async def test_saved_direct_fk_declaration_errors_stop_before_normalization(
    monkeypatch, tmp_path, columns, foreign_keys, expected_code, method_name
) -> None:
    """Reject direct-mode conflicts and missing output columns before row processing."""
    project_service = FakeProjectService(saved_direct_fk_project(columns=columns, foreign_keys=foreign_keys))

    class ValidSpecification:
        def __init__(self, _cfg, expectations_sidecar=None) -> None:  # pylint: disable=unused-argument
            self.errors: list[str] = []
            self.warnings: list[str] = []

        def is_satisfied_by(self) -> bool:
            return True

    monkeypatch.setattr(project_ingester_module, "CompositeProjectSpecification", ValidSpecification)
    monkeypatch.setattr(
        project_ingester_module,
        "normalize_project",
        lambda *args, **kwargs: pytest.fail("Invalid direct declarations must stop before normalization"),
    )
    provider_service = FakeProjectDataProviderService()
    service = ProjectIngesterService(
        project_service=project_service,  # type: ignore[arg-type]
        project_data_provider_service=provider_service,  # type: ignore[arg-type]
        settings=settings(tmp_path),
    )

    result = await getattr(service, method_name)("sead_change_request", authorized_project(), request())
    error_details = result.errors[0] if method_name == "validate_project_tables" else result.error_details

    assert result.is_valid is False if method_name == "validate_project_tables" else result.success is False
    assert error_details is not None
    assert expected_code in error_details
    assert "entity 'location'" in error_details
    if expected_code == "DIRECT_FK_CORE_LINK_CONFLICT":
        assert "field 'foreign_key_value_sources.location_type'" in error_details
    else:
        assert "column 'location_type_id'" in error_details
    assert not provider_service.projects
    output_root = tmp_path / "generated/change-requests"
    assert not output_root.exists() or not list(output_root.glob("**/*"))


@pytest.mark.asyncio
async def test_ingestion_forces_validation_and_does_not_write_after_validation_failure(monkeypatch, tmp_path) -> None:
    """Ingestion calls the table method with validation enabled and maps its failure."""
    project_service, _ = install_common_mocks(monkeypatch)
    FakeTableIngester.instances.clear()
    FakeTableIngester.ingestion_result = IngestionResult(
        success=False,
        message="Validation failed",
        error_details="missing required sample_id",
    )
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path))

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), request())

    ingester = FakeTableIngester.instances[-1]
    assert result.success is False
    assert result.records_processed == 0
    assert result.error_details == "missing required sample_id"
    assert ingester.ingestion_call is not None
    assert ingester.ingestion_call[2] is True
    assert not list((tmp_path / "generated/change-requests").glob("**/*"))


def _group_reconciliation_catalog(*, groups: dict[str, list[str]] | None = None, parent_accepted: bool = False) -> EntityResolutionCatalog:
    """A feature_type specification with a New group P <- C and an accepted group A (target 42) <- D."""
    parent = (
        ResolvedEntityPair(local_key_value="P", source_value="P", status=DecisionStatus.ACCEPTED, target_id=41)
        if parent_accepted
        else ResolvedEntityPair(local_key_value="P", source_value="P", status=DecisionStatus.LOCAL_ONLY)
    )
    accepted = ResolvedEntityPair(local_key_value="A", source_value="A", status=DecisionStatus.ACCEPTED, target_id=42)
    return EntityResolutionCatalog(
        version="3.0",
        service_url="",
        entities={
            "feature_type": {
                "feature_type_name": EntityResolutionSet(
                    metadata=EntityResolutionMetadata(remote=ResolutionTarget()),
                    links=[parent, accepted],
                    groups=groups if groups is not None else {"P": ["C"], "A": ["D"]},
                )
            }
        },
    )


def _attach_group_context(
    monkeypatch, tmp_path, reconciliation_catalog: EntityResolutionCatalog, *, child_link_target: int = 42
) -> TrustedProjectContext:
    """Run backend verification for a sidecar holding both groups and return the updated trusted context."""
    owner = LinkOwner(entity_name="feature_type", target_field="feature_type_name")
    committed_at = datetime(2026, 12, 1, tzinfo=UTC)

    def link(target_id: int) -> Link:
        return Link(
            target_id=target_id,
            source=LinkSource.RECONCILIATION,
            owner=owner,
            verified_at=committed_at,
            committed_at=committed_at,
            created_by="reviewer",
        )

    mapping_catalog = MappingCatalog(
        metadata=Metadata(project="pilot"),
        entities={
            "feature_type": EntityMapping(
                local_key="feature_type_name",
                public_id="feature_type_id",
                links={"A": link(42), "D": link(child_link_target)},
                local_only_approvals={"P": LocalOnlyApproval(owner=owner, committed_at=committed_at)},
                aliases={"C": Alias(parent_key="P", owner=owner, committed_at=committed_at)},
            )
        },
    )
    service = project_ingester_service(FakeProjectService(), runtime_settings=settings(tmp_path))
    monkeypatch.setattr(service.reconciliation_catalog_manager, "load_catalog", lambda _project_name: reconciliation_catalog)
    config = SimpleNamespace(
        extra={
            TRUSTED_PROJECT_CONTEXT_KEY: TrustedProjectContext(
                project_name="pilot",
                provider_code="SEAD",
                provider_schema="pilot",
                scope_name="provider://pilot",
                data_provider_id=51,
            )
        }
    )
    updated = service._attach_local_only_approvals("sead_change_request", "pilot", config, mapping_catalog)
    assert updated.extra is not None
    return updated.extra[TRUSTED_PROJECT_CONTEXT_KEY]


def test_attach_local_only_approvals_verifies_group_aliases(monkeypatch, tmp_path) -> None:
    context = _attach_group_context(monkeypatch, tmp_path, _group_reconciliation_catalog())

    assert context.verified_local_only_aliases == {"feature_type": {"C": "P"}}


def test_attach_local_only_approvals_verifies_child_links_of_accepted_parent(monkeypatch, tmp_path) -> None:
    context = _attach_group_context(monkeypatch, tmp_path, _group_reconciliation_catalog())

    assert context.verified_reconciliation_links == {"feature_type": {"A": 42, "D": 42}}


def test_attach_local_only_approvals_rejects_alias_whose_group_changed(monkeypatch, tmp_path) -> None:
    catalog = _group_reconciliation_catalog(groups={"A": ["D"]})

    with pytest.raises(ProjectIngesterConfigurationError, match="key 'C' under parent 'P'.*re-export the reconciliation group"):
        _attach_group_context(monkeypatch, tmp_path, catalog)


def test_attach_local_only_approvals_rejects_alias_under_non_new_parent(monkeypatch, tmp_path) -> None:
    # An accepted parent cannot also hold the New approval, so the alias check is isolated from the approval check.
    catalog = _group_reconciliation_catalog(parent_accepted=True)
    resolution_set = catalog.get("feature_type", "feature_type_name")
    assert resolution_set is not None
    owner = LinkOwner(entity_name="feature_type", target_field="feature_type_name")
    committed_at = datetime(2026, 12, 1, tzinfo=UTC)
    mapping_catalog = MappingCatalog(
        metadata=Metadata(project="pilot"),
        entities={
            "feature_type": EntityMapping(
                local_key="feature_type_name",
                public_id="feature_type_id",
                aliases={"C": Alias(parent_key="P", owner=owner, committed_at=committed_at)},
            )
        },
    )
    service = project_ingester_service(FakeProjectService(), runtime_settings=settings(tmp_path))
    monkeypatch.setattr(service.reconciliation_catalog_manager, "load_catalog", lambda _project_name: catalog)
    config = SimpleNamespace(
        extra={
            TRUSTED_PROJECT_CONTEXT_KEY: TrustedProjectContext(
                project_name="pilot",
                provider_code="SEAD",
                provider_schema="pilot",
                scope_name="provider://pilot",
                data_provider_id=51,
            )
        }
    )

    with pytest.raises(ProjectIngesterConfigurationError, match="key 'C' under parent 'P' has a parent without a New decision"):
        service._attach_local_only_approvals("sead_change_request", "pilot", config, mapping_catalog)


def test_attach_local_only_approvals_rejects_child_link_with_different_target(monkeypatch, tmp_path) -> None:
    with pytest.raises(ProjectIngesterConfigurationError, match="key 'D'.*re-export the reconciliation group"):
        _attach_group_context(monkeypatch, tmp_path, _group_reconciliation_catalog(), child_link_target=43)


def test_attach_local_only_approvals_rejects_child_link_when_group_changes(monkeypatch, tmp_path) -> None:
    catalog = _group_reconciliation_catalog(groups={"P": ["C"]})

    with pytest.raises(ProjectIngesterConfigurationError, match="key 'D'.*re-export the reconciliation group"):
        _attach_group_context(monkeypatch, tmp_path, catalog)


def staging_request(deploy_strategy: str | None = "inline_staging") -> ProjectIngesterRequest:
    """Build a valid request that selects one deploy strategy."""
    return request().model_copy(update={"deploy_strategy": deploy_strategy})


@pytest.mark.asyncio
@pytest.mark.parametrize("deploy_strategy", ["inline_staging", " Inline_Staging "])
async def test_inline_staging_receives_the_backend_target_schema(monkeypatch, tmp_path, deploy_strategy) -> None:
    """The saved-project request can select inline staging because the backend supplies the schema."""
    project_service, _ = install_common_mocks(monkeypatch)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path, INGEST_STAGING_TARGET_SCHEMA="public"))

    result = await service.validate_project_tables("sead_change_request", authorized_project(), staging_request(deploy_strategy))

    assert result.is_valid is True
    assert FakeTableIngester.instances[-1].config.extra["staging_target_schema"] == "public"


@pytest.mark.asyncio
@pytest.mark.parametrize("deploy_strategy", [None, "inline_insert", "copy_csv"])
async def test_other_deploy_strategies_receive_no_staging_schema(monkeypatch, tmp_path, deploy_strategy) -> None:
    """The ingester rejects a staging schema for other strategies, so the configured setting is not passed."""
    project_service, _ = install_common_mocks(monkeypatch)
    FakeTableIngester.instances.clear()
    service = project_ingester_service(project_service, runtime_settings=settings(tmp_path, INGEST_STAGING_TARGET_SCHEMA="public"))

    result = await service.validate_project_tables("sead_change_request", authorized_project(), staging_request(deploy_strategy))

    assert result.is_valid is True
    assert "staging_target_schema" not in FakeTableIngester.instances[-1].config.extra


@pytest.mark.asyncio
@pytest.mark.parametrize("schema", [None, "  "])
async def test_inline_staging_without_a_target_schema_setting_stops_before_normalization(monkeypatch, tmp_path, schema) -> None:
    """A missing server setting is reported by name before provider or table work."""
    project_service, calls = install_common_mocks(monkeypatch)
    provider_service = FakeProjectDataProviderService()
    service = project_ingester_service(
        project_service,
        provider_service=provider_service,
        runtime_settings=settings(tmp_path, INGEST_STAGING_TARGET_SCHEMA=schema),
    )

    validation = await service.validate_project_tables("sead_change_request", authorized_project(), staging_request())
    ingestion = await service.ingest_project_tables("sead_change_request", authorized_project(), staging_request())

    assert validation.is_valid is False
    assert "INGEST_STAGING_TARGET_SCHEMA" in validation.errors[0]
    assert ingestion.success is False
    assert "INGEST_STAGING_TARGET_SCHEMA" in (ingestion.error_details or "")
    assert not provider_service.projects
    assert not calls


class _AllocatingSimsClient:
    """Allocate one SIMS ID per requested row in a confirmed Binding Set."""

    async def resolve_batch(self, items, submission_context) -> dict[str, Any]:  # pylint: disable=unused-argument
        outcomes = [{"target_id": 900, "tracked_identity_uuid": tracked_uuid(item.entity_name, 900)} for item in items]
        return {"outcomes": outcomes, "binding_set_uuid": "binding-staging", "binding_set_state": "confirmed"}

    async def get_binding_set_state(self, binding_set_uuid: str) -> str:  # pylint: disable=unused-argument
        return "confirmed"

    async def associate_change_request(self, binding_set_uuid: str, change_request_name: str) -> None:  # pylint: disable=unused-argument
        return None


def aggregate_target_model() -> dict[str, Any]:
    """Build a tracked parent with one child that only inline staging can write."""
    return {
        "model": {"name": "SEAD Test Model", "version": "0.1.0"},
        "entities": {
            "dataset": {
                "role": "fact",
                "public_id": "dataset_id",
                "target_table": "tbl_datasets",
                "columns": {"dataset_name": {"required": True, "type": "string", "nullable": False}},
            },
            "analysis_entity": {
                "role": "fact",
                "public_id": "analysis_entity_id",
                "target_table": "tbl_analysis_entities",
                "aggregate_parent": "dataset",
                "columns": {"dataset_id": {"required": True, "type": "integer", "nullable": False}},
                "foreign_keys": [{"entity": "dataset", "required": True}],
            },
        },
        "constraints": [],
    }


@pytest.mark.asyncio
async def test_saved_project_writes_a_new_child_row_with_inline_staging(monkeypatch, tmp_path) -> None:
    """A new child row, blocked by the direct strategies, is staged through the real ingester."""
    tables = {
        "dataset": pd.DataFrame({"system_id": [10], "dataset_id": [None], "dataset_name": ["D1"]}),
        "analysis_entity": pd.DataFrame({"system_id": [100], "analysis_entity_id": [None], "dataset_id": [10]}),
    }
    project_service, _ = install_common_mocks(monkeypatch, registry_ingester=SeadChangeRequestIngester, table_store=tables)
    mapped = core_project(target_model=aggregate_target_model())
    monkeypatch.setattr(project_ingester_module.ProjectMapper, "to_core", staticmethod(lambda project: mapped))
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda key, extra, configured_settings: with_tracked_rows({**extra, "sims_client": _AllocatingSimsClient()}),
    )
    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", lambda key, extra, db_config: extra)
    service = project_ingester_service(
        project_service,
        runtime_settings=settings(
            tmp_path, INGEST_STAGING_TARGET_SCHEMA="public", INGEST_OUTPUT_DIR=tmp_path / "generated/change-requests"
        ),
    )

    direct = await service.ingest_project_tables("sead_change_request", authorized_project(), staging_request("inline_insert"))
    staged = await service.ingest_project_tables("sead_change_request", authorized_project(), staging_request())

    assert direct.success is False
    assert "inherit_aggregate" in (direct.error_details or "")
    assert staged.success is True, staged.error_details
    assert staged.deploy_artifact is not None
    assert staged.deploy_artifact["metadata"]["deploy_strategy"] == "inline_staging"
    assert "tbl_analysis_entities" in staged.deploy_artifact["deploy_sql"]


def saved_submission_target_model() -> dict[str, Any]:
    """Build a target model with the submission tables and a dataset that can refer to another dataset."""
    return {
        "model": {"name": "SEAD Test Model", "version": "0.1.0"},
        "entities": {
            "submission_state": {"role": "classifier", "public_id": "submission_state_id", "target_table": "tbl_submission_states"},
            "data_provider": {
                "role": "lookup",
                "public_id": "data_provider_id",
                "target_table": "tbl_data_providers",
                "columns": {"data_provider_name": {"required": True, "type": "string", "nullable": False}},
            },
            "submission": {
                "role": "fact",
                "identity_tracking": "tracked",
                "reconciliation": "allocate",
                "public_id": "submission_id",
                "target_table": "tbl_submissions",
                "foreign_keys": [{"entity": "submission_state", "required": True}, {"entity": "data_provider", "required": True}],
            },
            "dataset": {
                "role": "fact",
                "identity_tracking": "tracked",
                "reconciliation": "allocate",
                "public_id": "dataset_id",
                "target_table": "tbl_datasets",
                "columns": {"dataset_name": {"required": True, "type": "string", "nullable": False}},
                "foreign_keys": [{"entity": "submission", "required": True}, {"entity": "dataset", "required": False}],
            },
        },
        "constraints": [],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["inline_insert", "copy_csv", "inline_staging"])
async def test_saved_project_with_its_fixed_provider_row_writes_a_submission(monkeypatch, tmp_path, strategy) -> None:
    """The project's own fixed provider row is accepted, and the run adds one submission and one dataset."""
    tables = {
        "data_provider": pd.DataFrame({"system_id": [1], "data_provider_id": [51], "data_provider_code": ["SEAD"]}),
        "dataset": pd.DataFrame({"system_id": [10], "dataset_id": [None], "dataset_name": ["D1"]}),
    }
    project_service, _ = install_common_mocks(monkeypatch, registry_ingester=SeadChangeRequestIngester, table_store=tables)
    mapped = core_project(target_model=saved_submission_target_model())
    monkeypatch.setattr(project_ingester_module.ProjectMapper, "to_core", staticmethod(lambda project: mapped))
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda key, extra, configured_settings: with_tracked_rows(
            {**extra, "sims_client": _AllocatingSimsClient(), "collision_checker": ProviderRowChecker()}
        ),
    )
    monkeypatch.setattr(project_ingester_module, "inject_ingester_database_dependencies", lambda key, extra, db_config: extra)
    service = project_ingester_service(
        project_service,
        runtime_settings=settings(
            tmp_path, INGEST_STAGING_TARGET_SCHEMA="public", INGEST_OUTPUT_DIR=tmp_path / "generated/change-requests"
        ),
    )

    result = await service.ingest_project_tables("sead_change_request", authorized_project(), staging_request(strategy))

    assert result.success is True, result.error_details
    assert result.deploy_artifact is not None
    lines = [line.strip() for line in result.deploy_artifact["deploy_sql"].splitlines()]
    writes = [line for line in lines if "INSERT INTO" in line or line.startswith("\\copy")]
    for table in ("tbl_submissions", "tbl_datasets"):
        assert any(table in line for line in writes), writes
    assert not any("tbl_data_providers" in line for line in writes), writes


EXISTING_SITE_ID = 500
EXISTING_TYPE_ID = 700


def dry_run_target_model() -> dict[str, Any]:
    """Build a model with tracked, reconciled, child, bridge and sequence-backed entities."""
    return {
        "model": {"name": "Dry Run Test Model", "version": "0.1.0"},
        "entities": {
            **SUBMISSION_ENTITIES,
            "submission": {**SUBMISSION_ENTITIES["submission"], "columns": SUBMISSION_COLUMNS},
            "feature_type": {
                "role": "classifier",
                "public_id": "feature_type_id",
                "public_uuid": "feature_type_uuid",
                "target_table": "tbl_feature_types",
                "reconciliation": "reconcile-exact",
                "columns": {"feature_type_name": {"type": "string"}},
            },
            "site": {
                "role": "fact",
                "public_id": "site_id",
                "public_uuid": "site_uuid",
                "target_table": "tbl_sites",
                "columns": {"site_name": {"type": "string"}},
            },
            "sample_group": {
                "role": "fact",
                "public_id": "sample_group_id",
                "public_uuid": "sample_group_uuid",
                "target_table": "tbl_sample_groups",
                "foreign_keys": [{"entity": "site", "required": True}],
            },
            "site_feature": {
                "role": "bridge",
                "target_table": "tbl_site_features",
                "unique_sets": [["site_id", "feature_type_id"]],
                "foreign_keys": [{"entity": "site", "required": True}, {"entity": "feature_type", "required": True}],
            },
            "site_note": {
                "role": "fact",
                "identity_tracking": "child",
                "aggregate_parent": "site",
                "public_id": "site_note_id",
                "public_id_generation": "database_sequence",
                "target_table": "tbl_site_notes",
                "columns": {"note": {"type": "string"}},
                "foreign_keys": [{"entity": "site", "required": True}],
            },
        },
        "constraints": [],
    }


def dry_run_tables() -> dict[str, pd.DataFrame]:
    """Build new, existing, grouped, child, bridge and sequence-backed rows."""
    return {
        "feature_type": pd.DataFrame(
            {
                "system_id": [1, 2, 3],
                "feature_type_id": pd.Series([None, None, EXISTING_TYPE_ID], dtype="object"),
                "feature_type_name": ["Pit", "Pits", "Hearth"],
            }
        ),
        "site": pd.DataFrame(
            {
                "system_id": [1, 2, 3],
                "site_id": pd.Series([None, None, EXISTING_SITE_ID], dtype="object"),
                "site_name": ["New 1", "New 2", "Old"],
            }
        ),
        "sample_group": pd.DataFrame({"system_id": [1, 2], "sample_group_id": [None, None], "site_id": [1, 2], "group_name": ["G1", "G2"]}),
        "site_feature": pd.DataFrame({"system_id": [1, 2], "site_id": [1, 3], "feature_type_id": [2, 3]}),
        "site_note": pd.DataFrame({"system_id": [1], "site_note_id": [None], "site_id": [1], "note": ["A note"]}),
    }


def dry_run_trusted_context() -> TrustedProjectContext:
    """Approve 'Pit' as New with 'Pits' grouped under it, and link 'Hearth' to its existing ID."""
    key = {name: encode_local_key(["feature_type_name"], [name]) for name in ("Pit", "Pits", "Hearth")}
    owner = LinkOwner(entity_name="feature_type", target_field="feature_type_name")
    return TrustedProjectContext(
        project_name="pilot",
        provider_code="SEAD",
        provider_schema="pilot",
        scope_name="provider://pilot",
        data_provider_id=PROVIDER_ID,
        business_keys={
            "feature_type": ("feature_type_name",),
            "site": ("site_name",),
            "sample_group": ("group_name",),
        },
        mapping_project_name="pilot",
        local_key_columns_by_entity={"feature_type": ("feature_type_name",)},
        local_only_approvals={"feature_type": {key["Pit"]: LocalOnlyApproval(owner=owner, committed_at=datetime(2026, 12, 1, tzinfo=UTC))}},
        verified_local_only_approval_owners={"feature_type": {key["Pit"]: owner}},
        verified_local_only_aliases={"feature_type": {key["Pits"]: key["Pit"]}},
        verified_reconciliation_links={"feature_type": {key["Hearth"]: EXISTING_TYPE_ID}},
    )


class _RecordingSeadChecker(ProviderRowChecker):
    """Record every SEAD lookup, and hand out sequence IDs only when a test allows it."""

    sequence_ids: list[int] = []

    def __init__(self, **_connection: Any) -> None:
        self.lookups: list[tuple[str, list[Any]]] = []
        self.remaining_ids = list(self.sequence_ids)

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        self.lookups.append((table_name, list(filters.values())))
        return await super().row_exists(table_name, filters)

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool:
        self.lookups.append((table_name, [target_id]))
        return False

    async def reserve_database_id(self, table_name: str, public_id_column: str) -> int:  # pylint: disable=unused-argument
        if not self.remaining_ids:
            raise AssertionError("A dry run must not call nextval")
        return self.remaining_ids.pop(0)


@pytest.fixture(name="dry_run_setup")
def _dry_run_setup(monkeypatch, tmp_path):
    """Return a service for the dry-run project with real dependencies, and fail on any SIMS network request."""
    tables = dry_run_tables()
    project_service, _ = install_common_mocks(monkeypatch, registry_ingester=SeadChangeRequestIngester, table_store=tables)
    mapped = core_project(target_model=dry_run_target_model())
    monkeypatch.setattr(project_ingester_module.ProjectMapper, "to_core", staticmethod(lambda project: mapped))
    checkers: list[_RecordingSeadChecker] = []

    def build_checker(**connection: Any) -> _RecordingSeadChecker:
        checkers.append(_RecordingSeadChecker(**connection))
        return checkers[-1]

    monkeypatch.setattr(ingester_runtime_module, "SeadChangeRequestTargetCollisionChecker", build_checker)

    async def refuse(self, sims_request):  # pylint: disable=unused-argument
        raise AssertionError(f"A dry run must not send {sims_request.method} {sims_request.url}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)

    projects_dir = tmp_path / "projects"
    (projects_dir / "pilot").mkdir(parents=True)

    def build(strategy: str | None = None, **overrides: Any) -> ProjectIngesterService:
        if strategy == "inline_staging":
            del tables["site_feature"]  # Inline staging cannot write a bridge without its own ID.
        values = {"PROJECTS_DIR": projects_dir, "INGEST_OUTPUT_DIR": None, "INGEST_STAGING_TARGET_SCHEMA": "public", **overrides}
        return project_ingester_service(
            project_service,
            provider_service=FakeProjectDataProviderService(dry_run_trusted_context()),
            runtime_settings=settings(tmp_path, **values),
        )

    return SimpleNamespace(build=build, checkers=checkers, dry_runs=projects_dir / "pilot" / "output" / "dry-runs")


def dry_run_request(strategy: str | None = None) -> ProjectIngesterRequest:
    """Build a dry-run request with a fixed run ID."""
    base = request()
    context = base.submission_context.model_copy(update={"run_id": "run-1"})
    return base.model_copy(update={"submission_context": context, "deploy_strategy": strategy})


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["inline_insert", "copy_csv", "inline_staging"])
async def test_dry_run_creates_a_blocked_change_request_without_sims(dry_run_setup, strategy) -> None:
    """A dry run completes for every deploy strategy, without INGEST_OUTPUT_DIR and without SIMS."""
    result = await dry_run_setup.build(strategy).dry_run_project_tables(
        "sead_change_request", authorized_project(), dry_run_request(strategy)
    )

    assert result.success is True, result.error_details
    assert result.run_id == "run-1"
    assert result.scope_name == "provider://pilot"
    assert result.simulated_new_identities == {"submission": 1, "feature_type": 1, "site": 2, "sample_group": 2}
    assert len(result.sims_checks_not_made) == 5
    assert result.message == "Dry run completed"

    folder = Path(result.output_path)
    assert folder.parent == dry_run_setup.dry_runs
    assert {path.name for path in folder.iterdir() if path.is_file()} == {"sims-requests.json", "identities.csv"}
    manifest = json.loads(next(folder.rglob("manifest.json")).read_text(encoding="utf-8"))
    assert manifest["dry_run"] is True
    assert manifest["deploy_strategy"] == strategy
    deploy_sql = next(folder.rglob("deploy/*.sql")).read_text(encoding="utf-8")
    assert deploy_sql.index("RAISE EXCEPTION 'This change request is from a dry run") < deploy_sql.index("SET CONSTRAINTS")


@pytest.mark.asyncio
async def test_dry_run_ids_come_from_one_counter_and_children_refer_to_them(dry_run_setup) -> None:
    """New, shared, existing, child and sequence-backed rows get consistent IDs in the generated SQL."""
    result = await dry_run_setup.build().dry_run_project_tables("sead_change_request", authorized_project(), dry_run_request())

    assert result.success is True, result.error_details
    folder = Path(result.output_path)
    with (folder / "identities.csv").open(encoding="utf-8", newline="") as file:
        identities = list(csv.DictReader(file))
    requests = json.loads((folder / "sims-requests.json").read_text(encoding="utf-8"))
    resolve = next(entry for entry in requests if entry["path"] == "/identity/resolve")
    assert len(identities) == len(resolve["body"]["requests"])

    by_entity: dict[str, list[dict[str, str]]] = {}
    for row in identities:
        by_entity.setdefault(row["entity"], []).append(row)
    assert [row["kind"] for row in by_entity["feature_type"]] == ["new", "existing", "shared"]
    new_type, existing_type, shared_type = (int(row["id"]) for row in by_entity["feature_type"])
    assert existing_type == EXISTING_TYPE_ID
    assert shared_type == new_type
    sites = [int(row["id"]) for row in by_entity["site"]]
    groups = [int(row["id"]) for row in by_entity["sample_group"]]

    sql = next(folder.rglob("deploy/*.sql")).read_text(encoding="utf-8")
    note = re.search(r'INSERT INTO "tbl_site_notes" \("site_note_id", "site_id", "note"\) VALUES \((-\d+), (-\d+)', sql)
    assert note is not None
    note_id, note_site_id = (int(value) for value in note.groups())
    assert note_site_id == sites[0]
    new_ids = [int(by_entity["submission"][0]["id"]), new_type, *sites, *groups, note_id]
    assert sorted(new_ids, reverse=True) == list(range(-1000000001, -1000000001 - len(new_ids), -1))

    group_rows = re.findall(r'INSERT INTO "tbl_sample_groups" \((.*?)\) VALUES \((.*?)\);', sql)
    values = [dict(zip(columns.split(", "), row.split(", "), strict=True)) for columns, row in group_rows]
    assert [(int(row['"sample_group_id"']), int(row['"site_id"'])) for row in values] == list(zip(groups, sites, strict=True))


@pytest.mark.asyncio
async def test_dry_run_sends_only_real_values_to_sead(dry_run_setup) -> None:
    """Lookups with a placeholder are skipped and reported; the others still run."""
    result = await dry_run_setup.build().dry_run_project_tables("sead_change_request", authorized_project(), dry_run_request())

    assert result.success is True, result.error_details
    (checker,) = dry_run_setup.checkers
    assert ("tbl_data_providers", [PROVIDER_ID, "SEAD"]) in checker.lookups
    assert ("tbl_site_features", [EXISTING_SITE_ID, EXISTING_TYPE_ID]) in checker.lookups
    sent_numbers = [value for _, values in checker.lookups for value in values if not isinstance(value, str)]
    assert all(value > 0 for value in sent_numbers), checker.lookups
    assert result.skipped_sead_checks == {
        "tbl_submissions": 1,
        "tbl_feature_types": 1,
        "tbl_sites": 2,
        "tbl_sample_groups": 2,
        "tbl_site_features": 1,
        "tbl_site_notes": 1,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["inline_insert", "inline_staging"])
async def test_dry_run_records_the_requests_a_normal_run_sends(monkeypatch, dry_run_setup, tmp_path, strategy) -> None:
    """Given the same SIMS answers, a normal run sends the same paths and bodies."""
    service = dry_run_setup.build(strategy, INGEST_OUTPUT_DIR=tmp_path / "generated", SIMS_CONTRACT_REGISTRATION_TOKEN="s3cret-token")
    dry_run = await service.dry_run_project_tables("sead_change_request", authorized_project(), dry_run_request(strategy))
    assert dry_run.success is True, dry_run.error_details
    saved = (Path(dry_run.output_path) / "sims-requests.json").read_text(encoding="utf-8")
    recorded = json.loads(saved)
    assert "s3cret-token" not in saved
    assert not (tmp_path / "generated").exists()

    answers = [entry["answer"] for entry in recorded]
    sent: list[dict[str, Any]] = []

    async def replay(self, sims_request):  # pylint: disable=unused-argument
        content = await sims_request.aread()
        body = json.loads(content) if content else None
        sent.append({"method": sims_request.method, "path": sims_request.url.path, "body": body})
        return httpx.Response(200, json=answers[len(sent) - 1], request=sims_request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", replay)
    note_id = -1000000001  # The dry run reserves the sequence-backed ID first.
    monkeypatch.setattr(_RecordingSeadChecker, "sequence_ids", [note_id])
    normal = await service.ingest_project_tables("sead_change_request", authorized_project(), dry_run_request(strategy))

    assert normal.success is True, normal.error_details
    assert sent == [{key: entry[key] for key in ("method", "path", "body")} for entry in recorded]
    assert [entry["path"] for entry in sent][:3] == ["/identity/capabilities", "/identity/scope-contracts", "/identity/resolve"]
    # Apart from the error at the start, the dry run wrote the same deploy file.
    dry_run_sql = next(Path(dry_run.output_path).rglob("deploy/*.sql")).read_text(encoding="utf-8")
    normal_sql = next(Path(normal.output_path).rglob("deploy/*.sql")).read_text(encoding="utf-8")
    assert re.sub(r"DO \$dry_run\$.*?\$dry_run\$;\n", "", dry_run_sql, flags=re.DOTALL) == normal_sql


@pytest.mark.asyncio
async def test_dry_run_of_a_nested_project_uses_its_own_folder(monkeypatch, dry_run_setup, tmp_path) -> None:
    """The folder comes from the authorized project name."""
    service = dry_run_setup.build()
    context = replace(dry_run_trusted_context(), project_name="group:project", mapping_project_name="group:project")
    monkeypatch.setattr(service, "project_data_provider_service", FakeProjectDataProviderService(context))
    body = dry_run_request().model_copy(update={"project_name": "group:project"})

    result = await service.dry_run_project_tables("sead_change_request", authorized_project(locator="group:project"), body)

    assert result.success is True, result.error_details
    assert Path(result.output_path).parent == tmp_path / "projects" / "group" / "project" / "output" / "dry-runs"


@pytest.mark.asyncio
async def test_dry_run_that_fails_before_the_first_request_leaves_no_folder(monkeypatch, dry_run_setup) -> None:
    """A provider row that SEAD does not have stops the run before any SIMS request."""

    async def missing(self, table_name, filters):  # pylint: disable=unused-argument
        return False

    monkeypatch.setattr(_RecordingSeadChecker, "row_exists", missing)

    result = await dry_run_setup.build().dry_run_project_tables("sead_change_request", authorized_project(), dry_run_request())

    assert result.success is False
    assert "No SEAD data provider row matches" in (result.error_details or "")
    assert result.output_path is None
    assert not list(dry_run_setup.dry_runs.iterdir())


@pytest.mark.asyncio
async def test_dry_run_that_fails_after_a_request_keeps_the_request_files(monkeypatch, dry_run_setup) -> None:
    """A collision in SEAD fails the run, and the two request files remain."""

    async def exists(self, table_name, filters):  # pylint: disable=unused-argument
        return True

    monkeypatch.setattr(_RecordingSeadChecker, "row_exists", exists)

    result = await dry_run_setup.build().dry_run_project_tables("sead_change_request", authorized_project(), dry_run_request())

    assert result.success is False
    assert result.error_details
    assert {path.name for path in Path(result.output_path).iterdir()} == {"sims-requests.json", "identities.csv"}
    assert result.simulated_new_identities["site"] == 2


@pytest.mark.asyncio
async def test_dry_run_hides_the_text_of_an_unexpected_error(monkeypatch, dry_run_setup) -> None:
    """An unexpected exception becomes a failed result with the folder path and without the exception text."""

    async def fail(self, table_name, public_id_column, target_id):  # pylint: disable=unused-argument
        raise RuntimeError("secret connection detail")

    monkeypatch.setattr(DryRunTargetChecker, "target_id_exists", fail)

    result = await dry_run_setup.build().dry_run_project_tables("sead_change_request", authorized_project(), dry_run_request())

    assert result.success is False
    assert "secret" not in result.model_dump_json()
    assert (Path(result.output_path) / "sims-requests.json").is_file()


@pytest.mark.asyncio
async def test_dry_run_stops_before_the_ingester_like_a_normal_run(dry_run_setup) -> None:
    """Missing target database settings fail the dry run without creating a folder."""
    result = await dry_run_setup.build(INGEST_TARGET_HOST=None).dry_run_project_tables(
        "sead_change_request", authorized_project(), dry_run_request()
    )

    assert result.success is False
    assert "INGEST_TARGET_HOST" in (result.error_details or "")
    assert result.output_path is None
    assert not dry_run_setup.dry_runs.exists()


@pytest.mark.asyncio
async def test_dry_run_requires_the_authorized_project(dry_run_setup) -> None:
    """The dry run applies the same project check as ingestion."""
    with pytest.raises(PermissionError):
        await dry_run_setup.build().dry_run_project_tables("sead_change_request", authorized_project(), request("other"))
