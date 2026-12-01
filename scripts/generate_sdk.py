"""Generate thin typed endpoint maps for the official SDKs from OpenAPI."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("contracts/openapi.json")
    if not source.exists():
        raise SystemExit(f"OpenAPI document not found: {source}")
    document = json.loads(source.read_text(encoding="utf-8"))
    endpoints: dict[str, dict[str, str]] = {}
    for path, methods in (document.get("paths") or {}).items():
        for method, operation in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            operation_id = operation.get("operationId") or f"{method}_{path}"
            endpoints[operation_id] = {"method": method.upper(), "path": path}

    python_path = Path("sdk/python/servermind_sdk/generated.py")
    python_path.parent.mkdir(parents=True, exist_ok=True)
    python_path.write_text(
        '"""Generated from contracts/openapi.json. Do not edit by hand."""\n\n'
        f"API_VERSION = {document.get('info', {}).get('version', '1.0.0')!r}\n"
        f"ENDPOINTS: dict[str, dict[str, str]] = {endpoints!r}\n",
        encoding="utf-8",
    )

    typescript_path = Path("sdk/typescript/src/generated.ts")
    typescript_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "// Generated from contracts/openapi.json. Do not edit by hand.",
        "export const apiVersion = " + json.dumps(document.get("info", {}).get("version", "1.0.0")) + ";",
        "export const endpoints = " + json.dumps(endpoints, indent=2, sort_keys=True) + " as const;",
        "export type EndpointName = keyof typeof endpoints;",
        "",
    ]
    typescript_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {len(endpoints)} endpoint(s)")


if __name__ == "__main__":
    main()
