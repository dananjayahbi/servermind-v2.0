# API versioning and deprecation policy

ServerMind exposes a stable operator and agent API under `/api/v1`. The MCP
catalog has its own version (`CATALOG_VERSION`) because tool contracts can move
independently of REST resources.

- Every `/api/*` response carries `X-ServerMind-API-Version`,
  `X-ServerMind-API-Status`, and `X-ServerMind-Catalog-Version`.
- `GET /api/v1/version` returns the application, catalog, API, and SDK versions.
- `GET /api/v1/deprecations` lists every deprecated route with its sunset date,
  replacement, and message.
- A deprecated route also returns `Deprecation`, `Sunset`, `Link`, and
  `X-ServerMind-Deprecation` headers.

## Compatibility rules

1. Additive fields are allowed in any minor release.
2. Removing a field, changing a type, or changing an error code requires a new
   API version.
3. Deprecated routes remain available for at least one minor release and carry
   a machine-readable sunset date.
4. Clients must tolerate unknown fields and should branch on error `code`, not
   on prose.
5. The database schema is separate from the API version. Startup refuses a
   database newer than the running application.

## Current status

- API `1`: stable.
- Deprecated route: `/api/v1/analytics/legacy-summary` → `/api/v1/analytics/summary`.
- Minimum supported SDK: `1.0.0`.
