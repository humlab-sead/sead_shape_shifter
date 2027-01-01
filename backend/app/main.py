"""FastAPI application entry point."""

import shlex
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from starlette.formparsers import MultiPartParser

from backend.app.api.v1.api import api_router
from backend.app.authorization.dependencies import declare_authenticated_route
from backend.app.authorization.operations import development_bootstrap_required
from backend.app.core.config import settings
from backend.app.core.logging_config import configure_logging
from backend.app.core.proxy_secret import load_proxy_secret
from backend.app.core.state_manager import ApplicationState, init_app_state
from backend.app.ingesters.registry import IngesterRegistry, get_ingester_registry
from backend.app.middleware.correlation import CorrelationMiddleware, correlation_id_var, get_correlation_id
from backend.app.middleware.proxy_auth import ProxyAuthenticationMiddleware
from backend.app.services.advisor.service import AdvisorService, init_advisor_service
from backend.app.services.data_source_service import DataSourceService
from backend.app.services.integrity_troubleshooter_context_store import (
    IntegrityTroubleshooterContextStore,
    init_integrity_troubleshooter_context_store,
)
from backend.app.services.link_experiment_context_store import (
    LinkExperimentContextStore,
    init_link_experiment_context_store,
)
from backend.app.services.project_service import ProjectService
from backend.app.utils.public_errors import public_error_detail
from backend.app.utils.safe_logging import sanitize_log_value
from src.loaders.sql_loaders import init_jvm_for_ucanaccess
from src.path_resolution import resolve_contained_path


def _log_development_authorization_bootstrap_hint() -> None:
    """Print a bootstrap command when the opted-in local authorization store is incomplete."""
    principal_id = settings.DEVELOPMENT_PRINCIPAL_ID
    if (
        not settings.AUTHORIZATION_DEV_BOOTSTRAP_HINT_ENABLED
        or settings.ENVIRONMENT != "development"
        or settings.TRUSTED_PROXY_AUTH_ENABLED
        or not principal_id
    ):
        return

    development_database = (settings.APPLICATION_ROOT / "state" / "authorization-dev.sqlite3").resolve()
    if settings.AUTHORIZATION_DATABASE_PATH.resolve() != development_database:
        return

    project_locators = {project.name for project in ProjectService(settings.PROJECTS_DIR).list_projects()}
    shared_data_source_locators = {source.name for source in DataSourceService(settings.GLOBAL_DATA_SOURCE_DIR).list_data_sources()}
    try:
        bootstrap_required = development_bootstrap_required(
            development_database,
            principal_id,
            project_locators,
            shared_data_source_locators,
        )
    except sqlite3.Error:
        logger.warning(
            "Could not inspect the development authorization database. Check it with `uv run sead-authorization integrity-check`."
        )
        return

    if not bootstrap_required:
        return

    bootstrap_command = (
        "SHAPE_SHIFTER_ENVIRONMENT=development \\\n"
        "SHAPE_SHIFTER_TRUSTED_PROXY_AUTH_ENABLED=false \\\n"
        f"SHAPE_SHIFTER_DEVELOPMENT_PRINCIPAL_ID={shlex.quote(principal_id)} \\\n"
        "SHAPE_SHIFTER_AUTHORIZATION_DATABASE_PATH=state/authorization-dev.sqlite3 \\\n"
        "uv run sead-authorization dev-bootstrap"
    )
    logger.warning(
        "Development authorization is not initialized for the current local resources. "
        "Run this from the repository root to initialize it:\n{}",
        bootstrap_command,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:  # pylint: disable=unused-argument, redefined-outer-name
    """Application lifespan events."""
    # TestClient runs lifespan in a portal thread. Tests keep the existing
    # pytest logging sinks because replacing queued Loguru sinks there can hang.
    if settings.LOG_CONFIGURE_ON_STARTUP_ENABLED:
        configure_logging(
            log_dir=settings.LOG_DIR,
            log_level=settings.LOG_LEVEL,
            enable_file_logging=settings.LOG_FILE_ENABLED,
            enable_console_logging=settings.LOG_CONSOLE_ENABLED,
            rotation=settings.LOG_ROTATION,
            retention=settings.LOG_RETENTION,
            compression=settings.LOG_COMPRESSION,
            filter_framework_frames=settings.LOG_FILTER_FRAMEWORK_FRAMES,
        )

    logger.info("")
    logger.info("Starting Shape Shifter Project Editor API")
    logger.info(f"Version: {settings.VERSION}")
    logger.info(f"Environment: {settings.ENVIRONMENT}")

    # Initialize application state (NO default config loading)
    logger.info(f"Project directory: {settings.PROJECTS_DIR}")
    app_state: ApplicationState = init_app_state(settings.PROJECTS_DIR)
    await app_state.start()

    # Link experiment contexts are in-process state, so they share the single-worker
    # deployment requirement already recorded for ApplicationState.
    experiment_context_store: LinkExperimentContextStore = init_link_experiment_context_store()
    await experiment_context_store.start()
    integrity_context_store: IntegrityTroubleshooterContextStore = init_integrity_troubleshooter_context_store()
    await integrity_context_store.start()
    advisor_service: AdvisorService = init_advisor_service()
    await advisor_service.start()

    _log_development_authorization_bootstrap_hint()

    # Initialize JVM for UCanAccess (MS Access database support)
    # Must be done once at startup, as JPype doesn't allow JVM restart
    if settings.UCANACCESS_JVM_STARTUP_ENABLED:
        logger.info("Initializing JVM for MS Access database support...")
        init_jvm_for_ucanaccess()
    else:
        logger.info("Skipping JVM initialization for MS Access database support")

    ingester_registry: IngesterRegistry = get_ingester_registry()
    ingester_registry.discover(search_paths=settings.INGESTER_PATHS, enabled_only=settings.ENABLED_INGESTERS)

    logger.info("Application ready - configurations loaded on-demand via sessions")

    yield

    # Cleanup
    await advisor_service.stop()
    await integrity_context_store.stop()
    await experiment_context_store.stop()
    await app_state.stop()
    logger.info("Shutting down Shape Shifter Project Editor API")


app = FastAPI(
    title=settings.APPLICATION_NAME,
    version=settings.VERSION,
    description="REST API for editing Shape Shifter YAML projects",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    docs_url=f"{settings.API_V1_PREFIX}/docs",
    redoc_url=f"{settings.API_V1_PREFIX}/redoc",
    lifespan=lifespan,
)

documentation_paths = {path for path in (app.openapi_url, app.docs_url, app.redoc_url) if path is not None}
for route in app.routes:
    endpoint = getattr(route, "endpoint", None)
    if getattr(route, "path", None) in documentation_paths and callable(endpoint):
        declare_authenticated_route(endpoint)

# Increase multipart form data size limit for file uploads (default is 1MB)
# Set to 100MB to match our application's file upload limits
# Handle both old (max_file_size) and new (max_part_size) Starlette attribute names
if hasattr(MultiPartParser, "max_file_size"):
    MultiPartParser.max_file_size = 100 * 1024 * 1024  # type: ignore[attr-defined]
if hasattr(MultiPartParser, "max_part_size"):
    MultiPartParser.max_part_size = 100 * 1024 * 1024  # type: ignore[attr-defined]

# logger.debug("Configuring FastAPI application")
# logger.debug(f"Allowed CORS origins: {settings.ALLOWED_ORIGINS}")
# logger.debug(f"Allowed CORS origin regex: {settings.ALLOWED_ORIGIN_REGEX}")


# Exception handler for unhandled exceptions
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Catch all unhandled exceptions and log with full traceback.

    This is a last-resort handler. Most errors should be caught by the
    @handle_endpoint_errors decorator which provides better context.
    """
    # This handler runs outside CorrelationMiddleware, so restore the request's ID for the log line and response.
    request_id: str | None = getattr(request.state, "correlation_id", None)
    token = correlation_id_var.set(request_id or get_correlation_id())
    try:
        logger.error(
            "Unhandled exception during {} {}: type={} details={}",
            request.method,
            request.url.path,
            type(exc).__name__,
            sanitize_log_value(exc),
        )
        detail = public_error_detail("An unexpected error occurred")
    finally:
        correlation_id_var.reset(token)

    return JSONResponse(
        status_code=500,
        headers={"X-Correlation-ID": request_id} if request_id else None,
        content={
            "detail": detail,
            "error_type": "InternalServerError",
            "message": "An unexpected error occurred. The error has been logged.",
        },
    )


# Correlation ID middleware (outermost — wraps all requests for tracing)
app.add_middleware(CorrelationMiddleware)

# Require the identity authenticated by nginx when enabled for the deployment.
# Health checks remain available without authentication for container orchestration.
# The secret is loaded here, not in Settings, so command-line tools run without the file.
PROXY_SECRET = (
    load_proxy_secret(settings.TRUSTED_PROXY_SECRET_FILE, required=settings.ENVIRONMENT == "production")
    if settings.TRUSTED_PROXY_AUTH_ENABLED
    else None
)
app.add_middleware(
    ProxyAuthenticationMiddleware,
    enabled=settings.TRUSTED_PROXY_AUTH_ENABLED,
    header_name=settings.TRUSTED_PROXY_AUTH_HEADER,
    groups_enabled=settings.TRUSTED_PROXY_GROUPS_ENABLED,
    groups_header_name=settings.TRUSTED_PROXY_GROUPS_HEADER,
    public_paths={f"{settings.API_V1_PREFIX}/health"},
    secret=PROXY_SECRET,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API router
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


# Serve canonical documentation files from the repository/root docs directory.
docs_dir = Path(__file__).parent.parent.parent / "docs"
if docs_dir.exists() and docs_dir.is_dir():
    logger.info(f"Serving documentation from: {docs_dir}")
    app.mount("/docs", StaticFiles(directory=docs_dir), name="docs")


# Serve static frontend files (production mode)
frontend_dist = Path(__file__).parent.parent.parent / "frontend" / "dist"


def resolve_spa_file(full_path: str, dist_dir: Path) -> Path:
    """Return the file the SPA catch-all should serve for a requested path.

    Serves the requested file only when it resolves inside ``dist_dir``.
    Absolute paths and parent traversal (for example ``/etc/passwd`` or
    ``../secret``) resolve outside the root and fall back to ``index.html``,
    preserving client-side routing without exposing files outside the build.
    """
    index_file = dist_dir / "index.html"
    try:
        file_path = resolve_contained_path(full_path, dist_dir)
    except ValueError:
        return index_file
    if file_path.is_file():
        return file_path
    return index_file


if frontend_dist.exists() and frontend_dist.is_dir():
    logger.info(f"Serving frontend from: {frontend_dist}")
    # Mount static files (JS, CSS, assets)
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="assets")

    # SPA catch-all route - serve index.html for all non-API routes
    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        """Serve SPA for all routes (except API and static assets)."""
        return FileResponse(resolve_spa_file(full_path, frontend_dist))

else:
    logger.info(f"Frontend dist directory not found: {frontend_dist}")
    logger.info("Running in API-only mode. Build frontend with 'cd frontend && pnpm run build'")

    @app.get("/")
    async def root() -> dict[str, str]:
        """Root endpoint - redirect to docs (API-only mode)."""
        return {
            "message": "Shape Shifter Project Editor API",
            "version": settings.VERSION,
            "docs": f"{settings.API_V1_PREFIX}/docs",
        }
