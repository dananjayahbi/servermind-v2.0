"""Public API metadata (DEV-14)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from servermind import __version__
from servermind.core.versioning import policy
from servermind.mcp.catalog import CATALOG_VERSION

router = APIRouter(tags=["meta"])


@router.get("/version")
async def api_version() -> dict[str, Any]:
    return {
        "app_version": __version__,
        "catalog_version": CATALOG_VERSION,
        **policy(),
    }


@router.get("/deprecations")
async def deprecations() -> dict[str, Any]:
    return policy()
