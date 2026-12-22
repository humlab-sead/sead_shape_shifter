"""Authorization and response tests for project-only ingester routes."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from backend.app.api.v1.endpoints import ingesters as ingester_endpoints
from backend.app.api.v1.endpoints import projects as project_endpoints
from backend.app.authorization.dependencies import get_authorization_service
from backend.app.authorization.models import Grant, ResourceType
from backend.app.authorization.repository import SQLiteAuthorizationRepository
from backend.app.authorization.service import AuthorizationService
from backend.app.core.config import settings
from backend.app.exceptions import ResourceNotFoundError
from backend.app.main import app
from backend.app.models.execute import OutputExpectationResult as OutputExpectationResultModel
from backend.app.models.ingester import DryRunResponse, IngestResponse, ProjectIngesterRequest, ValidateResponse
from backend.app.services import project_ingester_service as project_ingester_module
from backend.app.services.project_ingester_service import ProjectIngesterService
from backend.app.services.project_service import ProjectService
from backend.tests.services.test_project_ingester_service import (
    FakeProjectDataProviderService,
    install_common_mocks,
)
from backend.tests.services.test_project_ingester_service import settings as build_ingester_settings
from ingesters.sead_change_request.contracts import CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE
from ingesters.sead_change_request.ingester import SeadChangeRequestIngester
from src.exceptions import MissingBusinessKeyError

VALIDATE_PATH = "/api/v1/ingesters/sead_change_request/from-project/validate"
INGEST_PATH = "/api/v1/ingesters/sead_change_request/from-project/ingest"
DRY_RUN_PATH = "/api/v1/ingesters/sead_change_request/from-project/dry-run"
PROJECT_METHODS = [
    (VALIDATE_PATH, "validate_project_tables"),
    (INGEST_PATH, "ingest_project_tables"),
    (DRY_RUN_PATH, "dry_run_project_tables"),
]
PROJECT_REQUEST = {
    "project_name": "project-a",
    "submission_context": {
        "submission_name": "project_a_bugs",
        "timestamp": "2026-10-19T12:00:00",
        "datatype": "bugs",
        "identifier": "PROJECT_A",
    },
}


@pytest.fixture(name="authorization_repository")
def _authorization_repository(tmp_path, monkeypatch) -> Iterator[SQLiteAuthorizationRepository]:
    """Create an isolated authorization store and project directory."""
    projects_dir = tmp_path / "projects"
    projects_dir.mkdir()
    repository = SQLiteAuthorizationRepository(tmp_path / "authorization.sqlite3")
    repository.add_application_role("project-admin", "admin", "bootstrap")

    async def get_test_authorization_service() -> AuthorizationService:
        return AuthorizationService(repository)

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_authorization_service] = get_test_authorization_service
    monkeypatch.setattr(settings, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(project_endpoints, "get_project_service", lambda: ProjectService(projects_dir=projects_dir))
    try:
        yield repository
    finally:
        app.dependency_overrides = previous_overrides
        repository.close()


def client_for_principal(principal_id: str | None) -> AsyncClient:
    """Create an ASGI client authenticated as the requested principal."""

    async def authenticated_app(scope, receive, send) -> None:
        if scope["type"] == "http" and principal_id is not None:
            scope.setdefault("state", {})["authenticated_user"] = principal_id
        await app(scope, receive, send)

    return AsyncClient(transport=ASGITransport(app=authenticated_app), base_url="http://testserver")


async def create_project(name: str = "project-a") -> None:
    """Register a project through the public project endpoint."""
    async with client_for_principal("project-admin") as client:
        response = await client.post(
            "/api/v1/projects",
            json={
                "name": name,
                "data_provider_code": "test-provider",
                "provider_schema": "schema-one",
                "entities": {},
            },
        )
    assert response.status_code == 201


def install_project_ingester_stub(monkeypatch, **methods: AsyncMock) -> Mock:
    """Replace the project helper dependency with asynchronous method stubs."""
    service = Mock()
    for name, method in methods.items():
        setattr(service, name, method)
    monkeypatch.setitem(app.dependency_overrides, ingester_endpoints.get_project_ingester_service, lambda: service)
    return service


@pytest.mark.parametrize("path,method_name", PROJECT_METHODS)
@pytest.mark.parametrize(
    "principal_id,expected_status,expect_helper",
    [
        (None, 401, False),
        ("project-executor", 200, True),
        ("project-operator", 404, False),
        ("project-viewer", 404, False),
    ],
)
async def test_project_routes_authorize_project_executor_without_operator(
    authorization_repository: SQLiteAuthorizationRepository,
    monkeypatch,
    path: str,
    method_name: str,
    principal_id: str | None,
    expected_status: int,
    expect_helper: bool,
) -> None:
    """A project executor reaches the helper without an operator role; denied callers do not."""
    await create_project()
    resource = authorization_repository.get_resource_by_locator(ResourceType.PROJECT, "project-a")
    assert resource is not None
    now = datetime.now(UTC)
    authorization_repository.add_grant(Grant("project-executor", resource.resource_id, "executor", now, "bootstrap"))
    authorization_repository.add_grant(Grant("project-viewer", resource.resource_id, "viewer", now, "bootstrap"))
    authorization_repository.add_application_role("project-operator", "operator", "bootstrap")
    authorization_repository.add_application_role("project-viewer", "operator", "bootstrap")

    response_models = {
        "validate_project_tables": ValidateResponse(is_valid=True),
        "ingest_project_tables": IngestResponse(success=True, message="Bundle created"),
        "dry_run_project_tables": DryRunResponse(success=True, message="Dry run completed"),
    }
    helper_method = AsyncMock(return_value=response_models[method_name])
    install_project_ingester_stub(monkeypatch, **{method_name: helper_method})
    async with client_for_principal(principal_id) as client:
        response = await client.post(path, json=PROJECT_REQUEST)

    assert response.status_code == expected_status
    if expect_helper:
        helper_method.assert_awaited_once()
    else:
        helper_method.assert_not_awaited()


@pytest.mark.parametrize(
    "path,method_name,response_model",
    [
        (
            VALIDATE_PATH,
            "validate_project_tables",
            ValidateResponse(is_valid=True, errors=[], warnings=["Project has warnings"], infos=["Validated"]),
        ),
        (
            INGEST_PATH,
            "ingest_project_tables",
            IngestResponse(
                success=True,
                records_processed=3,
                message="Bundle created",
                submission_id=14,
                output_path="generated/change-requests/run-1/bundle",
                deploy_artifact={"bundle_files": {"deploy.sql": "SQL"}},
                error_details=None,
            ),
        ),
        (
            DRY_RUN_PATH,
            "dry_run_project_tables",
            DryRunResponse(
                success=True,
                message="Dry run completed",
                output_path="projects/project-a/output/dry-runs/20261220T090807Z",
                simulated_new_identities={"site": 2},
                skipped_sead_checks={"tbl_sites": 2},
                sims_checks_not_made=["Whether the entity types are enabled in SIMS"],
            ),
        ),
    ],
)
async def test_project_routes_forward_authorized_resource_request_and_response(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
    path: str,
    method_name: str,
    response_model: ValidateResponse | IngestResponse | DryRunResponse,
) -> None:
    """Forward the fixed ingester key, exact authorized project, typed request, and helper response."""
    await create_project()
    helper_method = AsyncMock(return_value=response_model)
    install_project_ingester_stub(monkeypatch, **{method_name: helper_method})

    async with client_for_principal("project-admin") as client:
        response = await client.post(path, json=PROJECT_REQUEST)

    assert response.status_code == 200
    assert response.json() == response_model.model_dump()
    helper_method.assert_awaited_once()
    assert helper_method.await_args is not None
    ingester_key, authorized_project, request = helper_method.await_args.args
    assert ingester_key == "sead_change_request"
    assert authorized_project.resource.locator == "project-a"
    assert isinstance(request, ProjectIngesterRequest)
    assert request.project_name == "project-a"


async def test_project_ingest_route_serializes_output_expectation_results(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
) -> None:
    """Return every expectation result, including grouped and missing-entity values, over HTTP."""
    await create_project()
    response_model = IngestResponse(
        success=False,
        records_processed=0,
        message="Output expectation checks failed; no tables were ingested.",
        output_path=None,
        error_details="Expected 2 rows but measured 3.",
        output_expectation_results=[
            OutputExpectationResultModel(
                name="site-count",
                entity="site",
                metric="row_count",
                group_value=None,
                measured_value=3,
                expected_limit={"equals": 2},
                status="fail",
                failure_reason="Expected 2 rows but measured 3.",
            ),
            OutputExpectationResultModel(
                name="site-group",
                entity="site",
                metric="grouped_row_count",
                group_value=True,
                measured_value=2,
                expected_limit={"equals": 2},
                status="pass",
            ),
            OutputExpectationResultModel(
                name="site-group-null",
                entity="site",
                metric="grouped_row_count",
                group_value=None,
                measured_value=1,
                expected_limit={"min": 1},
                status="pass",
            ),
            OutputExpectationResultModel(
                name="missing-site",
                entity="missing_site",
                metric="row_count",
                group_value=None,
                measured_value=None,
                expected_limit={"equals": 1},
                status="fail",
                failure_reason="Expected entity 'missing_site' is missing from the normalized output.",
            ),
        ],
    )
    helper_method = AsyncMock(return_value=response_model)
    install_project_ingester_stub(monkeypatch, ingest_project_tables=helper_method)

    async with client_for_principal("project-admin") as client:
        response = await client.post(INGEST_PATH, json=PROJECT_REQUEST)

    assert response.status_code == 200
    body = response.json()
    assert body == response_model.model_dump()
    results = body["output_expectation_results"]
    assert [item["name"] for item in results] == ["site-count", "site-group", "site-group-null", "missing-site"]
    assert [item["group_value"] for item in results] == [None, True, None, None]
    assert [item["metric"] for item in results] == ["row_count", "grouped_row_count", "grouped_row_count", "row_count"]
    assert results[3]["measured_value"] is None
    assert results[3]["failure_reason"] == "Expected entity 'missing_site' is missing from the normalized output."
    assert body["success"] is False
    assert body["output_path"] is None
    helper_method.assert_awaited_once()


async def test_project_validate_route_reports_no_output_expectation_results(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
) -> None:
    """Validation-only requests never evaluate full-output expectations."""
    await create_project()
    helper_method = AsyncMock(return_value=ValidateResponse(is_valid=True))
    install_project_ingester_stub(monkeypatch, validate_project_tables=helper_method)

    async with client_for_principal("project-admin") as client:
        response = await client.post(VALIDATE_PATH, json=PROJECT_REQUEST)

    assert response.status_code == 200
    assert "output_expectation_results" not in response.json()
    helper_method.assert_awaited_once()


@pytest.mark.parametrize("path,method_name", PROJECT_METHODS)
@pytest.mark.parametrize(
    "extra_fields",
    [
        {"source": "/tmp/input.xlsx"},
        {"config": {}},
        {"output_folder": "/tmp/output"},
        {"target_model": "caller.yml"},
        {"database": {"host": "caller"}},
        {"data_provider_code": "caller"},
        {"run_validation": True},
        {"validate_first": False},
        {"trusted_project_context": {"local_only_approvals": {"site": {"encoded-key": {"committed_at": "2026-10-19T12:00:00Z"}}}}},
        {"local_only_approvals": {"site": {"encoded-key": {"committed_at": "2026-10-19T12:00:00Z"}}}},
        {"submission_context": {**PROJECT_REQUEST["submission_context"], "project_name": "project-a"}},
        {"submission_context": {**PROJECT_REQUEST["submission_context"], "data_provider_code": "caller"}},
        {"foreign_key_value_sources": {"location": {"location_type": "public_id"}}},
    ],
)
async def test_project_routes_reject_file_and_caller_configuration_fields(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
    path: str,
    method_name: str,
    extra_fields: dict[str, object],
) -> None:
    """Reject source paths and arbitrary fields at both the top level and nested context."""
    await create_project()
    helper_method = AsyncMock()
    install_project_ingester_stub(monkeypatch, **{method_name: helper_method})
    request = {**PROJECT_REQUEST, **extra_fields}

    async with client_for_principal("project-admin") as client:
        response = await client.post(path, json=request)

    assert response.status_code == 422
    helper_method.assert_not_awaited()


@pytest.mark.parametrize("path,method_name", PROJECT_METHODS)
@pytest.mark.parametrize(
    "error,expected_status",
    [
        (MissingBusinessKeyError("Entity 'genus': more than one row has the same value for keys ['genus_name']."), 400),
        (ValueError("Entity 'genus': column 'x' is missing"), 400),
        (ResourceNotFoundError("Ingester 'sead_change_request' not found"), 404),
    ],
    ids=["repeated-keys", "other-data-error", "missing-ingester"],
)
async def test_project_routes_report_data_errors_as_bad_request(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
    path: str,
    method_name: str,
    error: Exception,
    expected_status: int,
) -> None:
    """A problem in the project's data returns 400 with its message; only a missing resource returns 404."""
    await create_project()
    install_project_ingester_stub(monkeypatch, **{method_name: AsyncMock(side_effect=error)})

    async with client_for_principal("project-admin") as client:
        response = await client.post(path, json=PROJECT_REQUEST)

    assert response.status_code == expected_status
    assert response.json()["detail"] == str(error)


@pytest.mark.parametrize("path,method_name", PROJECT_METHODS)
async def test_project_route_query_body_mismatch_is_concealed_before_project_work(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
    path: str,
    method_name: str,
) -> None:
    """The helper rejects a query-authorized project that differs from the typed body locator."""
    await create_project()
    await create_project("project-b")
    helper_method = AsyncMock(side_effect=PermissionError("Requested project does not match the authorized project"))
    install_project_ingester_stub(monkeypatch, **{method_name: helper_method})

    async with client_for_principal("project-admin") as client:
        response = await client.post(path, params={"project_name": "project-b"}, json=PROJECT_REQUEST)

    assert response.status_code == 404
    assert response.json()["detail"] == "Resource not found"
    helper_method.assert_awaited_once()
    assert helper_method.await_args is not None
    _, authorized_project, request = helper_method.await_args.args
    assert authorized_project.resource.locator == "project-b"
    assert request.project_name == "project-a"


@pytest.mark.parametrize(
    "path,method_name,response_model",
    [
        (
            VALIDATE_PATH,
            "validate_project_tables",
            ValidateResponse(is_valid=False, errors=["Project specification failed"], warnings=[], infos=[]),
        ),
        (
            INGEST_PATH,
            "ingest_project_tables",
            IngestResponse(
                success=False,
                records_processed=0,
                message="Ingester data validation failed",
                output_path=None,
                error_details="Invalid normalized rows",
                deploy_artifact=None,
                submission_id=None,
            ),
        ),
        (
            DRY_RUN_PATH,
            "dry_run_project_tables",
            DryRunResponse(success=False, message="Validation failed", error_details="Invalid normalized rows"),
        ),
    ],
)
async def test_project_routes_preserve_project_and_data_validation_failures(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
    path: str,
    method_name: str,
    response_model: ValidateResponse | IngestResponse | DryRunResponse,
) -> None:
    """Return helper validation failures through the existing response models unchanged."""
    await create_project()
    helper_method = AsyncMock(return_value=response_model)
    install_project_ingester_stub(monkeypatch, **{method_name: helper_method})

    async with client_for_principal("project-admin") as client:
        response = await client.post(path, json=PROJECT_REQUEST)

    assert response.status_code == 200
    assert response.json() == response_model.model_dump()
    helper_method.assert_awaited_once()


@pytest.mark.parametrize("path", ["/api/v1/ingesters/sead_change_request/validate", "/api/v1/ingesters/sead_change_request/ingest"])
async def test_generic_file_routes_require_operator_role_for_project_executor(
    authorization_repository: SQLiteAuthorizationRepository,
    monkeypatch,
    path: str,
) -> None:
    """Generic file routes still require the operator role, not just project access."""
    await create_project()
    resource = authorization_repository.get_resource_by_locator(ResourceType.PROJECT, "project-a")
    assert resource is not None
    now = datetime.now(UTC)
    authorization_repository.add_grant(Grant("project-executor", resource.resource_id, "executor", now, "bootstrap"))

    service = Mock()
    monkeypatch.setattr(ingester_endpoints, "get_ingester_service", lambda: service)

    async with client_for_principal("project-executor") as client:
        response = await client.post(path, json={"source": "/tmp/input.xlsx"})

    assert response.status_code == 403
    service.validate.assert_not_called()
    service.ingest.assert_not_called()


@pytest.mark.parametrize(
    "path,payload",
    [
        ("/api/v1/ingesters/sead_change_request/validate", {"source": "/tmp/input.xlsx", "project_name": "project-a"}),
        (
            "/api/v1/ingesters/sead_change_request/ingest",
            {"source": "/tmp/input.xlsx", "project_name": "project-a", "submission_name": "test", "data_types": "bugs"},
        ),
    ],
)
async def test_shared_change_request_file_input_remains_retired(
    authorization_repository: SQLiteAuthorizationRepository,
    monkeypatch,
    path: str,
    payload: dict[str, object],
) -> None:
    """The shared Change Request file routes reject retired input for an authorized operator."""
    await create_project()
    resource = authorization_repository.get_resource_by_locator(ResourceType.PROJECT, "project-a")
    assert resource is not None
    now = datetime.now(UTC)
    authorization_repository.add_grant(Grant("project-operator", resource.resource_id, "executor", now, "bootstrap"))
    authorization_repository.add_application_role("project-operator", "operator", "bootstrap")

    service = Mock()
    monkeypatch.setattr(ingester_endpoints, "get_ingester_service", lambda: service)

    async with client_for_principal("project-operator") as client:
        response = await client.post(path, json=payload)

    assert response.status_code == 400
    assert response.json()["detail"] == CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE
    service.validate.assert_not_called()
    service.ingest.assert_not_called()


class _RecordingSimsClient:
    """Record SIMS scope and run ID without contacting a live service."""

    def __init__(self) -> None:
        self.scope_names: list[str | None] = []
        self.run_ids: list[str | None] = []

    async def resolve_batch(self, _items, submission_context) -> dict[str, object]:
        self.scope_names.append(submission_context.scope_name)
        self.run_ids.append(submission_context.run_id)
        return {"outcomes": [], "binding_set_uuid": None, "binding_set_state": "confirmed"}


class _RecordingCollisionChecker:
    """Record read-only target verification without writing to the target database."""

    def __init__(self) -> None:
        self.row_exists_calls: list[tuple[str, dict[str, object]]] = []

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        self.row_exists_calls.append((table_name, filters))
        return True

    async def target_id_exists(self, _table_name: str, _public_id_column: str, _target_id: int) -> bool:
        return False


async def test_executor_without_operator_creates_bundle_through_real_service(
    authorization_repository: SQLiteAuthorizationRepository,
    monkeypatch,
    tmp_path,
) -> None:
    """A project executor validates and creates a real bundle without an operator role."""
    await create_project()
    resource = authorization_repository.get_resource_by_locator(ResourceType.PROJECT, "project-a")
    assert resource is not None
    now = datetime.now(UTC)
    authorization_repository.add_grant(Grant("project-executor", resource.resource_id, "executor", now, "bootstrap"))

    project_service, _ = install_common_mocks(monkeypatch, registry_ingester=SeadChangeRequestIngester)
    provider_service = FakeProjectDataProviderService()
    sims_client = _RecordingSimsClient()
    collision_checker = _RecordingCollisionChecker()
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_runtime_dependencies",
        lambda key, extra, configured_settings: {**extra, "sims_client": sims_client},
    )
    monkeypatch.setattr(
        project_ingester_module,
        "inject_ingester_database_dependencies",
        lambda key, extra, db_config: {**extra, "collision_checker": collision_checker},
    )

    service = ProjectIngesterService(
        project_service=project_service,  # type: ignore
        project_data_provider_service=provider_service,  # type: ignore
        settings=build_ingester_settings(tmp_path),
    )
    monkeypatch.setitem(app.dependency_overrides, ingester_endpoints.get_project_ingester_service, lambda: service)

    run_id = "executor-run-1"
    request_body = {
        **PROJECT_REQUEST,
        "submission_context": {**PROJECT_REQUEST["submission_context"], "run_id": run_id},
    }

    async with client_for_principal("project-executor") as client:
        validate_response = await client.post(VALIDATE_PATH, json=request_body)
        ingest_response = await client.post(INGEST_PATH, json=request_body)

    assert validate_response.status_code == 200
    assert validate_response.json()["is_valid"] is True
    assert ingest_response.status_code == 200
    body = ingest_response.json()
    assert body["success"] is True
    assert body["run_id"] == run_id
    assert body["scope_name"] == "provider://pilot"

    output_root = tmp_path / "generated/change-requests"
    run_folders = [path for path in output_root.iterdir() if path.is_dir()]
    assert len(run_folders) == 1
    assert Path(body["output_path"]).resolve().is_relative_to(output_root.resolve())
    assert not hasattr(collision_checker, "execute")
    assert not hasattr(collision_checker, "nextval")

    second_request = {
        **PROJECT_REQUEST,
        "submission_context": {**PROJECT_REQUEST["submission_context"], "run_id": "executor-run-2"},
    }
    async with client_for_principal("project-executor") as client:
        second_ingest = await client.post(INGEST_PATH, json=second_request)

    assert second_ingest.status_code == 200
    assert second_ingest.json()["success"] is True
    assert second_ingest.json()["run_id"] == "executor-run-2"
    assert len([path for path in output_root.iterdir() if path.is_dir()]) == 2


async def test_executor_dry_run_saves_files_in_the_project_folder(
    authorization_repository: SQLiteAuthorizationRepository,
    monkeypatch,
    tmp_path,
) -> None:
    """A project executor gets a result without SQL, and the files are in the authorized project's folder."""
    await create_project()
    resource = authorization_repository.get_resource_by_locator(ResourceType.PROJECT, "project-a")
    assert resource is not None
    authorization_repository.add_grant(Grant("project-executor", resource.resource_id, "executor", datetime.now(UTC), "bootstrap"))
    project_service, _ = install_common_mocks(monkeypatch, registry_ingester=SeadChangeRequestIngester)
    service = ProjectIngesterService(
        project_service=project_service,  # type: ignore
        project_data_provider_service=FakeProjectDataProviderService(),  # type: ignore
        settings=build_ingester_settings(tmp_path, INGEST_OUTPUT_DIR=None),
    )
    monkeypatch.setitem(app.dependency_overrides, ingester_endpoints.get_project_ingester_service, lambda: service)

    async with client_for_principal("project-executor") as client:
        response = await client.post(DRY_RUN_PATH, json=PROJECT_REQUEST)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True, body
    assert Path(body["output_path"]).parent == tmp_path / "projects" / "project-a" / "output" / "dry-runs"
    assert list(Path(body["output_path"]).rglob("manifest.json"))
    assert not {"deploy_artifact", "statements"} & body.keys()
    assert "INSERT" not in response.text
    assert "BEGIN" not in response.text


async def test_dry_run_route_hides_unexpected_errors(
    authorization_repository: SQLiteAuthorizationRepository,  # pylint: disable=unused-argument
    monkeypatch,
) -> None:
    """An unexpected exception gives a general 500 message."""
    await create_project()
    install_project_ingester_stub(monkeypatch, dry_run_project_tables=AsyncMock(side_effect=RuntimeError("secret detail")))

    async with client_for_principal("project-admin") as client:
        response = await client.post(DRY_RUN_PATH, json=PROJECT_REQUEST)

    assert response.status_code == 500
    assert response.json()["detail"] == "Dry run failed"
