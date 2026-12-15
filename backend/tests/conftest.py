import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import jpype
import pytest
from httpx import ASGITransport, AsyncClient

from backend.app.authorization.dependencies import get_authorization_service
from backend.app.authorization.repository import SQLiteAuthorizationRepository
from backend.app.authorization.service import AuthorizationService
from backend.app.core.config import get_settings
from backend.app.core.config import settings as application_settings
from backend.app.ingesters.registry import get_ingester_registry
from backend.app.main import app, lifespan
from backend.tests.environment_isolation import RESOLVER_DIRECTORY_VARIABLES, restore_environment_after
from src.loaders.sql_loaders import init_jvm_for_ucanaccess

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
LOCAL_DATA_DIR = REPOSITORY_ROOT / "data"


@pytest.fixture(scope="module", name="local_data_directory")
def _local_data_directory() -> Path:
    """Return the local data directory or skip tests that require it."""
    if not LOCAL_DATA_DIR.is_dir():
        pytest.skip(f"Local data directory not found: {LOCAL_DATA_DIR}")

    if not (LOCAL_DATA_DIR / "test.env").is_file():
        pytest.skip(f"Local data test environment not found: {LOCAL_DATA_DIR / 'test.env'}")

    return LOCAL_DATA_DIR


@pytest.fixture(scope="module")
def ucanaccess_required() -> None:
    """Skip Access-backed tests when the UCanAccess JARs are unavailable."""
    ucanaccess_dir = REPOSITORY_ROOT / "lib" / "ucanaccess"
    jar_files = list(ucanaccess_dir.rglob("*.jar")) if ucanaccess_dir.is_dir() else []
    if not jar_files:
        pytest.skip(f"UCanAccess JARs not found under {ucanaccess_dir}")

    if not jpype.isJVMStarted():
        init_jvm_for_ucanaccess(str(ucanaccess_dir))


@pytest.fixture(scope="session", autouse=True)
def discover_ingesters():
    """Discover ingesters before running any tests (session-scoped, runs once).

    This ensures that ingesters are available for both unit and integration tests.
    """
    if not get_ingester_registry()._initialized:
        get_ingester_registry().discover(search_paths=["ingesters"])
    yield


@pytest.fixture
def settings(monkeypatch):

    monkeypatch.setenv("SHAPE_SHIFTER_PROJECT_NAME", "Shape Shifter Configuration Editor")
    monkeypatch.setenv("SHAPE_SHIFTER_VERSION", "0.1.0")
    monkeypatch.setenv("SHAPE_SHIFTER_ENVIRONMENT", "development")
    monkeypatch.setenv("SHAPE_SHIFTER_API_V1_PREFIX", "/api/v1")

    monkeypatch.setenv("SHAPE_SHIFTER_PROJECTS_DIR", "tests/test_data/projects")
    monkeypatch.setenv("SHAPE_SHIFTER_GLOBAL_DATA_DIR", "tests/test_data/projects/shared/shared-data")
    monkeypatch.setenv("SHAPE_SHIFTER_GLOBAL_DATA_SOURCE_DIR", "tests/test_data/projects/shared/data-sources")

    get_settings.cache_clear()  # reset the lru_cache
    cfg = get_settings()
    yield cfg
    get_settings.cache_clear()  # avoid leaking between tests


@pytest.fixture(autouse=True)
def isolate_settings_environment(monkeypatch) -> None:
    """Remove ambient SHAPE_SHIFTER_* variables so Settings tests see defaults.

    Some tests load deployment environment files, such as tests/test.env, into the process
    environment. Those values would otherwise leak into every later test that constructs
    Settings and make the result depend on test order and on the number of test workers.
    """
    for name in list(os.environ):
        if name.startswith("SHAPE_SHIFTER_"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def restore_resolver_directory_environment() -> Iterator[None]:
    """Undo the directory variables that creating a `Settings` object writes to `os.environ`.

    A test that builds `Settings(APPLICATION_ROOT=tmp_path)` otherwise leaves
    `GLOBAL_DATA_SOURCE_DIR` pointing at its temporary directory. A later test on the same
    worker that loads a project then fails to find `sead-options.yml`. Which tests share a
    worker depends on how pytest-xdist distributes them, so the failure came and went.
    """
    with restore_environment_after(RESOLVER_DIRECTORY_VARIABLES):
        yield


@pytest.fixture(autouse=True)
def disable_ucanaccess_jvm_startup(monkeypatch) -> None:
    """Disable process-wide runtime initialization in ordinary backend tests."""
    monkeypatch.setattr(application_settings, "UCANACCESS_JVM_STARTUP_ENABLED", False)
    monkeypatch.setattr(application_settings, "LOG_CONFIGURE_ON_STARTUP_ENABLED", False)


@pytest.fixture(autouse=True)
def test_provider_registry(tmp_path_factory, monkeypatch) -> None:
    """Give project binding tests one isolated provider with two registered schemas."""
    registry_dir = tmp_path_factory.mktemp("test-provider-registry")
    (registry_dir / "test-provider.yml").write_text(
        """
code: test-provider
name: Test Provider
schemas:
  - provider_schema: schema-one
    scope_name: provider://test-provider/schema-one
  - provider_schema: schema-two
    scope_name: provider://test-provider/schema-two
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(application_settings, "GLOBAL_DATA_PROVIDER_DIR", registry_dir)


@pytest.fixture
async def authorized_client(tmp_path, monkeypatch) -> AsyncIterator[AsyncClient]:
    """Create an authenticated client backed by an isolated authorization store.

    The trusted test principal is a bootstrap administrator and becomes owner
    of resources it creates, so requests exercise the real authorization path.
    """
    principal_id = "test-user"
    authorization_database = tmp_path / "state" / "authorization.sqlite3"
    monkeypatch.setattr(application_settings, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(application_settings, "AUTHORIZATION_DATABASE_PATH", authorization_database)

    repository = SQLiteAuthorizationRepository(authorization_database)
    repository.bootstrap_admins([principal_id])
    authorization_service = AuthorizationService(repository)
    previous_overrides = app.dependency_overrides.copy()

    async def override_authorization_service() -> AuthorizationService:
        return authorization_service

    app.dependency_overrides[get_authorization_service] = override_authorization_service

    async def authenticated_app(scope, receive, send) -> None:
        if scope["type"] == "http":
            scope.setdefault("state", {})["authenticated_user"] = principal_id
        await app(scope, receive, send)

    transport = ASGITransport(app=authenticated_app)
    try:
        async with (
            lifespan(app),
            AsyncClient(
                transport=transport,
                base_url="http://testserver",
                headers={application_settings.TRUSTED_PROXY_AUTH_HEADER: principal_id},
            ) as client,
        ):
            yield client
    finally:
        app.dependency_overrides = previous_overrides
        repository.close()
