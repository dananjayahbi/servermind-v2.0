"""Export the FastAPI OpenAPI document for SDK generation and contracts."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from servermind.core.config import RuntimeConfig
from servermind.main import create_app


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("contracts/openapi.json")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        config = RuntimeConfig.from_env(data_dir=Path(tmp) / "openapi")
        app = create_app(config)
        document = app.openapi()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote {output} ({len(document.get('paths', {}))} paths)")


if __name__ == "__main__":
    main()
