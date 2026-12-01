"""Aggregate API router."""

from __future__ import annotations

from fastapi import APIRouter

from servermind.api.routes import (
    access,
    agent,
    agents,
    ai,
    analytics,
    approvals,
    auth,
    collaboration,
    connections,
    data,
    deployments,
    ecosystem,
    files,
    fleet,
    health,
    integrations,
    leases,
    logs,
    mcp_setup,
    meta,
    observability,
    plugins,
    profiles,
    published,
    reliability,
    scale,
    settings,
    terminal,
    tunnels,
    uploads,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(ai.router)
api_router.include_router(collaboration.router)
api_router.include_router(scale.router)
api_router.include_router(reliability.router)
api_router.include_router(ecosystem.router)
api_router.include_router(auth.router)
api_router.include_router(profiles.router)
api_router.include_router(fleet.router)
api_router.include_router(files.router)
api_router.include_router(published.router)
api_router.include_router(connections.router)
api_router.include_router(agents.router)
api_router.include_router(approvals.router)
api_router.include_router(leases.router)
api_router.include_router(access.router)
api_router.include_router(terminal.router)
api_router.include_router(logs.router)
api_router.include_router(settings.router)
api_router.include_router(uploads.router)
api_router.include_router(tunnels.router)
api_router.include_router(analytics.router)
api_router.include_router(workflows.router)
api_router.include_router(deployments.router)
api_router.include_router(data.router)
api_router.include_router(observability.router)
api_router.include_router(plugins.router)
api_router.include_router(integrations.router)
api_router.include_router(agent.router)
api_router.include_router(mcp_setup.router)
