"""Aggregate API router."""

from __future__ import annotations

from fastapi import APIRouter

from servermind.api.routes import (
    access,
    agent,
    agents,
    analytics,
    approvals,
    auth,
    connections,
    deployments,
    fleet,
    health,
    leases,
    logs,
    mcp_setup,
    observability,
    profiles,
    published,
    settings,
    terminal,
    tunnels,
    uploads,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profiles.router)
api_router.include_router(fleet.router)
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
api_router.include_router(observability.router)
api_router.include_router(agent.router)
api_router.include_router(mcp_setup.router)
