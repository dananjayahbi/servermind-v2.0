#!/usr/bin/env bash
# Post-release smoke check for the reference web node.
set -euo pipefail

service="${SERVICE:-storefront}"
port="${PORT:-3000}"

systemctl is-active --quiet "$service"
curl -fsS "http://127.0.0.1:${port}/api/health" >/dev/null
echo "ok: ${service} is active and /api/health responded"
