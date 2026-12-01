"""API version and deprecation policy (DEV-14)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

API_VERSION = "1"
API_STATUS = "stable"
SUPPORTED_VERSIONS = ("1",)
MINIMUM_SDK_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class Deprecation:
    path: str
    sunset: str
    replacement: str
    message: str = ""

    def headers(self) -> dict[str, str]:
        return {
            "Deprecation": "true",
            "Sunset": self.sunset,
            "Link": f'<{self.replacement}>; rel="successor-version"',
            "X-ServerMind-Deprecation": self.message or f"Use {self.replacement}",
        }


DEPRECATIONS: dict[str, Deprecation] = {
    "/api/v1/analytics/legacy-summary": Deprecation(
        path="/api/v1/analytics/legacy-summary",
        sunset="Tue, 01 Jun 2027 00:00:00 GMT",
        replacement="/api/v1/analytics/summary",
        message="legacy-summary is kept for one release window; use analytics/summary.",
    )
}


def deprecation_for(path: str) -> Deprecation | None:
    return DEPRECATIONS.get(path)


def policy() -> dict[str, Any]:
    return {
        "api_version": API_VERSION,
        "status": API_STATUS,
        "supported_versions": list(SUPPORTED_VERSIONS),
        "minimum_sdk_version": MINIMUM_SDK_VERSION,
        "deprecations": [
            {
                "path": item.path,
                "sunset": item.sunset,
                "replacement": item.replacement,
                "message": item.message,
            }
            for item in DEPRECATIONS.values()
        ],
    }
