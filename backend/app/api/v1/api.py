"""API v1 router configuration."""

from fastapi import APIRouter

from backend.app.api.v1.endpoints import (
    advisor,
    columns,
    data_providers,
    data_sources,
    directives,
    entities,
    execute,
    filters,
    health,
    help_docs,
    ingesters,
    integrity_troubleshooter,
    link_troubleshooter,
    logs,
    mapping,
    materialization,
    permissions,
    preview,
    projects,
    query,
    reconciliation,
    schema,
    sessions,
    suggestions,
    tasks,
    validation,
    whats_new,
)

api_router = APIRouter()

# Include endpoint routers
api_router.include_router(health.router, tags=["health"])
api_router.include_router(help_docs.router, tags=["help-docs"])
api_router.include_router(sessions.router, tags=["sessions"])
api_router.include_router(projects.router, tags=["projects"])
api_router.include_router(entities.router, tags=["entities"])
api_router.include_router(columns.router, tags=["columns"])
api_router.include_router(directives.router, tags=["directives"])
api_router.include_router(validation.router, tags=["validation"])
api_router.include_router(link_troubleshooter.router, tags=["link-troubleshooter"])
api_router.include_router(integrity_troubleshooter.router, tags=["integrity-troubleshooter"])
api_router.include_router(advisor.router, tags=["advisor"])
api_router.include_router(tasks.router, tags=["tasks"])
api_router.include_router(data_sources.router, tags=["data-sources"])
api_router.include_router(data_providers.router, tags=["data-providers"])
api_router.include_router(schema.router, tags=["schema"])
api_router.include_router(query.router, tags=["query"])
api_router.include_router(suggestions.router, tags=["suggestions"])
api_router.include_router(preview.router, tags=["preview"])
api_router.include_router(reconciliation.router, tags=["reconciliation"])
api_router.include_router(mapping.router, tags=["mapping"])
api_router.include_router(execute.router, tags=["execute"])
api_router.include_router(materialization.router, tags=["materialization"])
api_router.include_router(ingesters.router, prefix="/ingesters", tags=["ingesters"])
api_router.include_router(filters.router, tags=["filters"])
api_router.include_router(logs.router, tags=["logs"])
api_router.include_router(permissions.router, tags=["permissions"])
api_router.include_router(whats_new.router, tags=["whats-new"])
