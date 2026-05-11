# REST API reference — `/api/v1`

**Audience:** Implementers (backend + clients).  
**Consistency:** Same path prefix, payload shapes, pagination, errors, versioning, and idempotency semantics across modules.  
**Companion:** High-level routing index in [`system-architecture.md`](./system-architecture.md) §4.

### Document status: prototype alignment vs production readiness

| Aspect | Reality |
|--------|---------|
| **Relationship to repo** | Matches **domains and features** of the POC (gates, buildings, IAM catalog, tenancy, parking, complaints, assets, inventory, dashboards). |
| **Backend** | Repo has **no** production SaaS/onboarding APIs — demos use **`demoStorage`/local session**. |
| **These contracts** | **Design specification** — consistent versioning, validation, idempotency — intended for implementation and OpenAPI derivation. Treat as **staging** until security review + contract tests gate release. **Exception:** **Building Index** (Module 1) **[`module-01-building-index/contracts/building-index-v1.md`](./module-01-building-index/contracts/building-index-v1.md) v1.1** — structural **`config`** + spaces + draft **+ tenant onboarding (`§3`) + parking entitlements (`§5`)** — freeze until Phase 2 or **`/api/v2`**. **Also:** **Administration** (Module 2) **[`module-02-administration/contracts/administration-v1.md`](./module-02-administration/contracts/administration-v1.md) v1.3** — IAM + **tenant-resolved FBAC catalog** (onboarding roster vs **`PLATFORM_DEFAULT`**) + onboarding credential provisioning. **Gate Check** (Module 3) **[`module-03-gate-check/contracts/gate-check-v1.md`](./module-03-gate-check/contracts/gate-check-v1.md) v1.0.1** — **`§4`** building-scoped gate requests/passes/scans (**§4.10** movements prose vs OpenAPI **deferred**; **prototype ↔ API lifecycle §5/`§5.1`** in module contract). |

**Hard trust requirement (auth):** The **control plane User Management Service** validates **email/password** and mints short-lived onboarding assertions for the SPA. **`/api/v1` SaaS does not inspect or verify passwords.**

**Password storage:** **Raw / initial passwords** are stored **only** in **Onboarding UM** (hashed at rest); SaaS **`POST /api/v1/users`** may carry **`initialPassword`** **write-only**, forwarded to **`POST …/internal/v1/accounts`** (see [`onboarding-um-v1.yaml`](./openapi/onboarding-um-v1.yaml)) — never persisted in SaaS IAM tables.
**OpenAPI (machine-readable):** [`docs/openapi/saas-api-v1.yaml`](./openapi/saas-api-v1.yaml) (SaaS data plane), [`docs/openapi/onboarding-um-v1.yaml`](./openapi/onboarding-um-v1.yaml) (UM control plane). Lint with `npx @redocly/cli lint --config docs/openapi/redocly.yaml docs/openapi/*.yaml`.

**Module 1 frozen contract (Building Index):** [`docs/module-01-building-index/contracts/building-index-v1.md`](./module-01-building-index/contracts/building-index-v1.md) (**v1.1**). **Developer bundle** (OpenAPI slice, DDL, Cursor prompts): [`docs/module-01-building-index/README.md`](./module-01-building-index/README.md).

**Module 2 Administration (IAM + onboarding orchestration):** [`docs/module-02-administration/contracts/administration-v1.md`](./module-02-administration/contracts/administration-v1.md) (**v1.3** — dynamic **`catalogSource`**; OpenAPI **`FbacFeature`** / **`FbacActionKey`** are **patterns**, not exhaustive enums). **Developer bundle:** [`docs/module-02-administration/README.md`](./module-02-administration/README.md) — env/config under **`module-02-administration/config/`**.

**Module 3 Gate Check (requests, passes, scan batches):** [`docs/module-03-gate-check/contracts/gate-check-v1.md`](./module-03-gate-check/contracts/gate-check-v1.md) (**v1.0.1**). **Developer bundle:** [`docs/module-03-gate-check/README.md`](./module-03-gate-check/README.md).

**Stakeholder-approved surfaces & gap closure sequencing:** [`api-integration-plan.md`](./api-integration-plan.md) — contract updates stay in sync here and in OpenAPI before implementation.

---

## Global conventions

### Base path and versioning

| Rule | Value |
|------|--------|
| Prefix | **`/api/v1`** for all SaaS product APIs documented here |
| Breaking changes | New prefix **`/api/v2`**; maintain **`v1`** for deprecation window agreed with consumers |
| Trailing slashes | Servers **reject** ambiguous variants with **307** or **308** only if explicitly configured; clients must use documented paths **without** trailing slash |

### Headers

| Header | When | Rules |
|--------|------|--------|
| `Authorization` | Authenticated routes | Bearer **SaaS** access token; **unauthenticated**: `from-onboarding-token` (no `Authorization`), `auth/token` refresh only as documented |
| `Content-Type` | Bodies | `application/json; charset=utf-8` |
| `Accept` | All | Prefer `application/json`; errors use **`application/problem+json`** |
| `X-Request-Id` | Recommended | UUID v4; server echoes when missing |
| `X-Correlation-Id` | Recommended | Passed to logs, traces, integration events |
| `Idempotency-Key` | See per-endpoint tables | ASCII **1–128** chars; uniqueness is **logical** within scope (below) |
| `If-Match` | Optimistic concurrency | **`"{configVersion}"`** or **`W/"{etag}"`** as documented |

**Tenant routing:** Resolved from token claims and/or subdomain (per [`azure-saas-architecture.md`](./azure-saas-architecture.md)). Do **not** put `customerAccountId` in path for tenant APIs.

### Path parameters — shared validation

| Param | Validation |
|--------|-------------|
| `buildingId`, `tenantId`, `userId`, `*_Id` UUIDs | `uuid` lowercase, RFC 9562 canonical string form |
| `cursor` | Opaque **`base64url`** string emitted by API; **max 512** decoded bytes server-side |

### Query — pagination (list endpoints)

| Query | Validation | Default |
|-------|------------|---------|
| `limit` | Integer **1–100** inclusive | **20** |
| `cursor` | Opaque token or omitted | omit = first page |
| Sort | Endpoint-specific enums only | documented per route |

**List response envelope (consistent):**

```json
{
  "items": [],
  "nextCursor": "string|null",
  "hasMore": true
}
```

### Error model (`application/problem+json`)

All **4xx/5xx** use **RFC 9457**-style objects:

```json
{
  "type": "https://api.{host}/docs/problems/validation",
  "title": "Validation failed",
  "status": 422,
  "detail": "Human-readable summary",
  "instance": "/api/v1/buildings/{id}/gate/scans",
  "traceId": "string",
  "errors": [
    { "pointer": "/body/items/0/passId", "code": "REQUIRED", "message": "…" }
  ]
}
```

| `status` | Use |
|---------|-----|
| 400 | Malformed JSON, unknown query param, bad opaque cursor |
| 401 | Missing/invalid credentials |
| 403 | Authenticated but feature/scope forbids (`USERS.VIEW`, building not in scope) |
| 404 | Resource missing **or** not visible under scope (avoid existence leaks where policy requires) |
| 409 | State conflict (`If-Match` stale, duplicate unique field, illegal FSM transition) |
| 412 | Preconditions failed when using `If-Match` / `-Unmodified-Since` patterns |
| 422 | Semantics/field validation (**primary** validation errors) |
| 429 | Rate limit (**include** `Retry-After`) |
| 500 | Unexpected server error (**no** stack in response) |

### Shared JSON field rules

| Field type | Validation |
|------------|-------------|
| `email` | Unicode trim; **`@`** present; **max 254** chars; normalization to lowercase ASCII local-part policy as product dictates |
| `phoneE164` | Optional; if present **`^\+[1-9]\d{1,14}$`** |
| `string` generic (name, title) | **Trim** WS; **1–255** chars unless endpoint says otherwise |
| `longText` (description, complaint body) | **Trim**; **max 16000** UTF-16 code units |
| `instant` | ISO 8601 UTC with **`Z`** suffix (e.g. `2026-05-02T14:22:03.000Z`) |
| `localDate` | `YYYY-MM-DD` |
| `money` | Object `{ "amountMinor": "string", "currency": "USD" }` — `amountMinor` integer string **0–999999999999** (no decimals in wire) |

### Successful mutation response pattern

Where applicable, mutations return **`200`** with body including **`aggregateVersion`** (integer monotone per aggregate) **or** entity **`etag`** in header for subsequent `If-Match`.

---

## Idempotency strategy (critical APIs)

### Rules

| Rule | Specification |
|------|----------------|
| Scope key | Stored as **`(customerAccountId, idempotencyKey, HTTP method, canonical path template)`** — e.g. path template `POST /api/v1/buildings/{buildingId}/gate/requests/{requestId}:approve` with concrete ids |
| **Duplicate** replay | Same key + method + route + body hash → **`200`** or **`201`** with **same** response body (+ headers) within TTL |
| **Conflict** replay | Same key but **different body hash** → **`409`** with `problem` type `idempotency-key-mismatch` |
| TTL | **72 hours** retained server-side minimum; prune after TTL |
| Who sets key | Clients **must** send on **critical** endpoints (table below); gateways may inject for server-to-server retries |
| **GET/HEAD** | Idempotency-Key **ignored** |
| **`POST /scans` batch** | Key applies to **whole batch**; duplicate batch must be bitwise identical payloads |

### Critical endpoints (**`Idempotency-Key` required**)

Violations → **`422`** with `errors[0].code = ` **`IDEMPOTENCY_KEY_REQUIRED`**.

| Module | Methods & path patterns |
|--------|-------------------------|
| Identity | `PATCH /me`, `POST /users`, `GET /users/{id}`, `PATCH /users/{id}`, `POST /roles`, `PATCH /roles/{id}`, `DELETE /roles/{id}`, `PUT /roles/{id}/permissions` |
| Org & Building | `POST /buildings`, `PATCH /buildings/{id}`, `PUT /buildings/{id}/config`, `POST /buildings/{id}/spaces:bulkUpsert` (if present) |
| Tenancy | `POST /buildings/{id}/tenants`, `POST /tenants/{id}:transition`, `PATCH /tenants/{id}` |
| Gate | `POST .../gate/requests`, `:approve`, `:deny`, `.../passes/{id}:check-in`, `:check-out`, `:revoke`, `POST .../gate/scans`, `POST .../gate/material-movements`, `POST .../gate/vehicle-movements` |
| Parking | `POST .../parking/entitlements:allocate`, `:release` |
| Commercial | `POST .../spaces/{id}/occupancy-facts`, `PUT .../tenants/{id}/commercial-dossier` |
| Community | `POST .../communications`, `POST .../communications/{id}:publish`, `PATCH .../communications/{id}` |
| Complaints | `POST .../complaints`, `PATCH /complaints/{id}`, `POST /complaints/{id}:transition` |
| Assets | `POST/PATCH .../assets`, lifecycle `:assign`, `:dispose`, … |
| Inventory | Stock mutation posts (`receive`, `issue`, …) |

### Optional idempotency (recommended)

`POST /auth/logout`, `POST /auth/sessions/from-onboarding-token`, **`POST /auth/token`** (**refresh-only**) — keyed to avoid duplicate refresh rotation if client retries.

### Realtime token (**not** durable idempotency)

`POST /realtime/token` — **`Idempotency-Key` optional**; TTL short (**60s**); duplicates may issue new JWT with same subscriptions.

---

# Module specifications

Notation: **`R`** = Required idempotency key, **`O`** = optional, **`-`** = not used.

---

## 1. Identity & Access

**Feature gates:** `USERS`, `ROLES`, auth routes use session policy without feature enum where noted.

### 1.1 Authentication trust boundary (Onboarding control plane ↔ SaaS data plane)

| Step | System | Responsibility |
|------|--------|----------------|
| 1 | Browser | Collect **email + password**. |
| 2 | **Onboarding — User Management** (not **`/api/v1` SaaS**) | Authenticate credential; optionally enforce MFA; issue **short-lived signed assertion** (recommended: JWT). Never returns SaaS bearer token. |
| 3 | SPA | Call **SaaS** `POST /api/v1/auth/sessions/from-onboarding-token` with that assertion only. |
| 4 | **SaaS API** | **Verify assertion** signature via **Onboarding JWKS** (`iss`, `aud`, `exp`, `nbf`); **trust** bounded claims; **reject** assertions not intended for SaaS **`aud`**; **never** validates password hashes. Resolve **routing** (`tenantId`/`customerAccountId`) from global catalog (**shard/schema**); optional **`organizationId`** from catalog/assertion alignment; load **roles, building scopes, permission matrix** from **SaaS tenant schema** (+ sync rules if onboarding is canonical for coarse flags). Mint **SaaS access JWT** + **refresh token** carrying **minimal claims** (`sub`, tenant, org, optional `pwd_reset_required`). |
| 5 | Downstream SaaS APIs | Bearer = **only** SaaS JWT; revocation via token version/session store as designed. |

**Password change / forgot-password / MFA enrollment:** Hosted on **Onboarding UM** URLs only — **no SaaS endpoints** consume raw passwords below.

**Onboarding UM (example, not `/api/v1` SaaS):** `POST {onboarding_base}/sessions` — body `{ "email", "password", "tenantHint?": "uuid" }`; response **`{ "assertion": "<JWT>", "expiresInSeconds": 300 }`** (shape fixed at integration). Alternative: cookie session + **`GET …/sessions/assertion`** for SPA — still **never** exposes SaaS bearer until SaaS **`from-onboarding-token`**.

### 1.2 `POST /api/v1/auth/sessions/from-onboarding-token`

**Primary browser login:** exchange onboarding assertion → SaaS session tokens.

**Idempotency:** **O**

**Headers:** **`Content-Type: application/json`**; no `Authorization` on this route.

**Request:**

```json
{
  "assertion": "eyJhbGc…",
  "deviceLabel": "string|null"
}
```

| Field | Rules |
|-------|--------|
| `assertion` | **RS256 or ES256** JWT from Onboarding **`iss`** (allowlist); **max 8192** chars |
| `deviceLabel` | Optional client hint **1–128** chars for audit/session lists |

**Onboarding JWT — required claims for SaaS**

| Claim | Meaning |
|-------|---------|
| `sub` | **userId** (UUID) canonical in onboarding |
| **`tid`** (or `tenant_id` documented out-of-band) | **tenantId / customerAccountId** for catalog lookup |
| `iss`, `aud` | Issuer URIs stable; **`aud`** must include SaaS client id **`saas-api`** string |
| `exp`, optional `iat`, `nbf` | RFC 7519 semantics |
| **`jti`** | Strongly recommended; replay cache **≤ assertion TTL** (e.g. 5 min sliding) on SaaS |
| **`org_id`** (optional) | **organizationId** if distinct from SaaS routing tenant |

**Validation (SaaS):** JWKS **`kid`** present; **`alg`** pinned; **`aud`** + **`tid`**/`sub` validated; **`tid`** resolves to active tenant row in catalog; user record exists/active in SaaS IAM mirror or query path or **provision-on-first-login** if product allows — **still no password check**.

**Response `200`:**

```json
{
  "accessToken": "string",
  "tokenType": "Bearer",
  "expiresInSeconds": 3600,
  "refreshToken": "string",
  "refreshExpiresInSeconds": 2592000,
  "tokenTypeRefresh": "Refresh",
  "mustChangePassword": false,
  "user": {
    "id": "uuid",
    "email": "email",
    "displayName": "string",
    "category": "PROPERTY|BUILDING|TENANT"
  }
}
```

`mustChangePassword` is copied from assertion claim **or** SaaS user policy row **after** catalog load — **not** from password verification on SaaS.

**Errors:** **`401`** invalid/expired assertion; **`403`** tenant suspended/disabled.

### 1.3 `POST /api/v1/auth/token`

**SaaS refresh only** — rotates **refresh** and **access** from **prior SaaS-issued refresh token**. **Does not accept password.**

**Idempotency:** **O**

**Request:**

```json
{
  "grantType": "refresh_token",
  "refreshToken": "string"
}
```

| Field | Rules |
|-------|--------|
| `grantType` | Must be **`refresh_token`** |
| `refreshToken` | Opaque SaaS refresh; **reject** onboarding assertion here (**`422`** `UNSUPPORTED_GRANT`) |

server-to-server **`client_credentials`** (callers bypass onboarding) belongs in a separate **integrations** endpoint if needed — **not** mixed here.

**Response `200`:** Same token envelope as **`1.2`** (omit `mustChangePassword` if unchanged).

### 1.4 `POST /api/v1/auth/logout`

**Idempotency:** **O**

**Request:** `{ "refreshToken": "string|null" }`

**Behavior:** Invalidate refresh family server-side + optional **Onboarding** session callback if product requires global sign-out (webhook or client calls Onboarding separately — document per deployment).

**Response:** **`204`** no body.

### 1.5 `GET /api/v1/me`

**Auth:** **SaaS** `Authorization: Bearer <accessToken>`.

**Idempotency:** **-**

**Response `200`:**

```json
{
  "user": {
    "id": "uuid",
    "email": "email",
    "displayName": "string",
    "category": "PROPERTY|BUILDING|TENANT",
    "status": "ACTIVE|DISABLED",
    "mustChangePassword": false
  },
  "featureGrants": [
    {
      "feature": "GATE_CHECK",
      "actions": ["VIEW", "VISITOR_APPROVE_ENTRY"]
    }
  ],
  "buildingScopes": [{ "buildingId": "uuid", "roleHints": ["BUILDING_ADMIN"] }],
  "activeBuildingId": "uuid|null",
  "effectivePolicyVersion": 17
}
```

### 1.6 `PATCH /api/v1/me`

Session profile only (not IAM grants).

**Idempotency:** **R**

**Request:**

```json
{
  "displayName": "string|null",
  "locale": "^[a-z]{2}-[A-Z]{2}$|null"
}
```

**Validation:** At least one field non-null.

**Response `200`:** Subset of `GET /me` user object.

### 1.7 `PATCH /api/v1/me/active-building`

**Idempotency:** **R**

**Request:** `{ "buildingId": "uuid|null" }` — `null` clears active workspace where policy allows.

**Validation:** **`buildingId`** must be **in `buildingScopes`** when non-null.

**Response `200`:** `{ "activeBuildingId": "uuid|null", "effectivePolicyVersion": 18 }`

### 1.8 `GET /api/v1/users`

**Permission:** `USERS.VIEW` + optional `buildingId` filter within scope.

**Query:** `buildingId?`, `status?` (`ACTIVE|DISABLED|INVITED|PASSWORD_RESET_REQUIRED`), `limit`, `cursor`, `q?` **max 100** chars.

**Response `200`:** cursor list envelope; **item** (**`UserListItem`**) minimal shape:

```json
{
  "id": "uuid",
  "email": "email",
  "displayName": "string",
  "designation": "string|null",
  "phoneE164": "+9715…|null",
  "category": "PROPERTY|BUILDING|TENANT",
  "status": "INVITED|ACTIVE|DISABLED|PASSWORD_RESET_REQUIRED",
  "buildingIds": ["uuid"],
  "organizationId": "OrganizationId|null",
  "tenantId": "uuid|null",
  "gateId": "uuid|null",
  "mustChangePassword": false
}
```

### 1.8.1 `GET /api/v1/users/{userId}`

**Permission:** `USERS.VIEW` and target user within operator building / org scope.

**Response `200`:** **`UserDetail`** — all **`UserListItem`** fields plus **`effectiveFeatureGrants`** (same entries as **`GET /me` `featureGrants`**) and optional persisted **`featureActionOverrides`** (SPA-style per-feature action toggles).

**Response `404`:** missing or not visible.

### 1.9 `POST /api/v1/users`

**Permission:** `USERS.CREATE`

**Idempotency:** **R**

```json
{
  "email": "email",
  "displayName": "string",
  "designation": "string|null",
  "phoneE164": "+…|null",
  "category": "PROPERTY|BUILDING|TENANT",
  "buildingIds": ["uuid"],
  "tenantId": "uuid|null",
  "gateId": "uuid|null",
  "organizationId": "OrganizationId|null",
  "roleAssignment": {
    "roleId": "uuid",
    "buildingId": "uuid|null"
  },
  "initialPassword": "string|null (write-only)"
}
```

**Credentials split:** When **`initialPassword`** is present, the SaaS backend **must** call **Onboarding UM** **`POST /internal/v1/accounts`** with machine credentials (see [`module-02-administration/config/env.example`](./module-02-administration/config/env.example)) and **must not** store the password string in the SaaS IAM database. Omit **`initialPassword`** for email-only invite flows that set credentials later.

**Validation**

| Field | Rules |
|-------|--------|
| `buildingIds` | **1–200** entries; all in operator scope; **required** for BUILDING/TENANT category per policy |
| `roleAssignment` | **Required** unless invite is roleless; `buildingId` must match category rules |
| `tenantId` | **Required** when `category` **TENANT**; must reference an occupancy tenant in scope |
| `gateId` | Optional; building gate for security / BUILDING roles (Building Index) |
| `initialPassword` | Optional; when set, min length **12**; forward + forget in SaaS process memory only |

**Response `201`:** `{ "userId": "uuid", "inviteExpiresAt": "instant" }`

### 1.10 `PATCH /api/v1/users/{userId}`

**Permission:** `USERS.EDIT`

**Idempotency:** **R**

Send **at least one** field:

```json
{
  "displayName": "string|null",
  "designation": "string|null",
  "phoneE164": "+…|null",
  "status": "ACTIVE|DISABLED|INVITED|PASSWORD_RESET_REQUIRED|null",
  "mustChangePassword": true,
  "buildingIds": ["uuid"]|null,
  "tenantId": "uuid|null",
  "gateId": "uuid|null",
  "featureActionOverrides": { "GATE_CHECK": { "VIEW": true } }|null
}
```

**Semantics:** `featureActionOverrides` top-level keys must be **`feature`** strings returned by **`GET …/permissions/catalog`** for **this tenant** (**`catalogSource`**-aware resolution); inner map **`action`** → enabled using keys from **that **`feature`** row** (same catalog).

**Validation:** Cannot disable self if sole property admin (product rule) → **409**.

**Response `200`:** **`UserDetail`** (same as **§1.8.1**).

### 1.10.1 `GET /api/v1/permissions/catalog`

**Permission:** **`ROLES.VIEW`** (same gate as viewing role definitions).

**Purpose:** Deliver the **feature × allowable actions × UI labels** for **this SaaS tenant** (Roles & Permissions checkbox grid).

**Tenant resolution**

| Condition | Behaviour |
|-----------|-----------|
| **Tenant roster exists** in SaaS (e.g. **`saas_tenant_feature_catalog`** populated by onboarding / platform admin — see Module 2 DDL **`002`**). | **`catalogSource`** = **`TENANT_STORE`** — **`items[]`** reflects **enabled** onboarding choices (titles/actions may be merged from seeded templates plus DB overrides). |
| **Empty / absent** roster (greenfield tenant or pre-migration). | **`catalogSource`** = **`PLATFORM_DEFAULT`** — **`items[]`** synthesized from reference **`PERMISSION_CATALOG`** semantics (`permissionCatalog.ts` / **`FEATURE_ACTION_REGISTRY`** equivalents). Same shape as SPA defaults. |

Clients **must** use **`catalogSource`** + **`items`** as the authoritative feature list for role editing; **`FbacFeature` / `FbacActionKey`** in OpenAPI are **pattern-scoped strings** (not exhaustive enums).

**Response `200`:**

```json
{
  "catalogSource": "TENANT_STORE|PLATFORM_DEFAULT",
  "items": [
    {
      "feature": "GATE_CHECK",
      "title": "Gate Check",
      "actions": [{ "key": "VIEW", "label": "View" }]
    }
  ]
}
```

**Schemas (OpenAPI):** **`PermissionCatalogResponse`** (now includes **`catalogSource`**), **`FbacFeature`** / **`FbacActionKey`** (**`^[A-Z][A-Z0-9_]*$`** strings — not fixed enums).

**Validation reminder:** **`PUT …/roles/{roleId}/permissions`** must reject any **`PermissionEntry`** whose **`feature`** is absent from **`items[]`** for **this tenant’s** catalog resolution, or whose **`actions`** are not all allowed on that **`feature`** row (**422** preferred).

### 1.11 `GET /api/v1/roles`

**Permission:** `ROLES.VIEW`

**Response `200`:**

```json
{
  "items": [
    {
      "id": "uuid",
      "name": "string",
      "description": "string|null",
      "appliesTo": "PROPERTY|BUILDING|TENANT|BOTH|null",
      "isSystemTemplate": true,
      "templateKey": "PROPERTY_ADMIN|null",
      "permissions": [{ "feature": "GATE_CHECK", "actions": ["VIEW"] }],
      "version": 3
    }
  ]
}
```

**Note:** **`appliesTo`** is set for **custom** roles (SPA `crew_custom_roles`); seeded system rows use **`templateKey`** instead.

### 1.11.1 `POST /api/v1/roles`

**Permission:** `ROLES.CREATE`

**Idempotency:** **R**

**Request:** `{ "name": "…", "description": "…", "appliesTo": "PROPERTY|BUILDING|TENANT|BOTH", "permissions": [ … ] }` — **`permissions`** optional; default empty (tighten via **`PUT …/permissions`**).

**Response `201`:** **`RoleDefinition`** for the new custom row (`isSystemTemplate`: **false**).

### 1.11.2 `PATCH /api/v1/roles/{roleId}`

**Permission:** `ROLES.EDIT`

**Idempotency:** **R**

**Request:** at least one of **`name`**, **`description`**, **`appliesTo`**. **System templates** → **409** (use **`PUT …/permissions`** only for those).

**Response `200`:** **`RoleDefinition`**.

### 1.11.3 `DELETE /api/v1/roles/{roleId}`

**Permission:** `ROLES.DELETE`

**Idempotency:** **R**

**Responses:** **`204`** removed; **`409`** if any user still assigns this role.

### 1.12 `PUT /api/v1/roles/{roleId}/permissions`

**Permission:** `ROLES.EDIT`

**Idempotency:** **R**

**Request:**

```json
{
  "expectedVersion": 3,
  "permissions": [
    { "feature": "PARKING", "actions": ["VIEW", "ALLOCATE"] }
  ]
}
```

**Validation**

| Field | Rules |
|-------|--------|
| `expectedVersion` | Non-negative int; **optimistic lock** on role definition |
| `permissions` | Features must exist in server catalog; actions subset of allowed per feature **or** **422** |

**Response `200`:** full role object with **`version`: 4**

### 1.13 `POST /api/v1/realtime/token`

**Idempotency:** **O**

```json
{
  "buildingId": "uuid",
  "topics": ["gate.pass", "gate.queue", "building.config"]
}
```

**Validation:** `topics` **1–10** items; allowed set per server; **buildingId** in scope.

**Response `200`:** `{ "token": "string", "expiresInSeconds": 60, "endpoint": "wss://…" }`

---

## 2. Organization & Building configuration

**Feature gates:** `BUILDING`, `PARKING` (zones read), `GROUND_STAFF_VENDORS` for roster where owned here.

### 2.0 Module 1 — Building Index (frozen contract)

Normative payloads plus **tenant onboarding + parking allocations** inclusion are in **[`module-01-building-index/contracts/building-index-v1.md`](./module-01-building-index/contracts/building-index-v1.md)** (**v1.1**). This §2 stays the structural quick reference; authoritative tenant flows **`§3`**; parking entitlement flows **`§5`**.

---

### 2.1 Organizations

**Permission:** `BUILDING.VIEW` (GET) / `BUILDING.CREATE` or platform org-admin (POST) / `BUILDING.EDIT` (PATCH) — exact catalog alignment TBD IAM; callers must lack cross-tenant leakage.

#### `GET /api/v1/organizations`

Paginated `{ items, nextCursor?, hasMore }` of `{ id, name }`. **`id`** is **`OrganizationId`** (UUID string or legacy bootstrap id mapped server-side).

#### `POST /api/v1/organizations`

**Idempotency:** **R**

```json
{ "name": "string (1–200)" }
```

**Response `201`:** `{ "organizationId": "OrganizationId" }`

#### `PATCH /api/v1/organizations/{organizationId}`

**Idempotency:** **R** — `{ "name": "…" }` partial.

**Response `200`:** organization summary `{ id, name }`.

---

### 2.2 `GET /api/v1/buildings`

**Permission:** `BUILDING.VIEW`

**Response `200`:** list envelope items include **`organizationId`**, **`isActive`**, **`configVersion`**, `id`, `name`, `code`, `lifecycleState`, `createdAt`.

---

### 2.3 `POST /api/v1/buildings`

**Permission:** `BUILDING.CREATE`

**Idempotency:** **R**

```json
{
  "organizationId": "OrganizationId",
  "name": "string",
  "code": "string|null",
  "timezone": "IANA string e.g. Asia/Kolkata",
  "buildingType": "SINGLE_BLOCK|MULTI_BLOCK",
  "address": {
    "line1": "string",
    "city": "string",
    "state": "string",
    "pincode": "string"
  }
}
```

**Validation:** Same as §2 shell rules; **`organizationId`** must exist.

**Response `201`:** `{ "buildingId": "uuid", "configVersion": 0 }`

---

### 2.4 `GET /api/v1/buildings/{buildingId}`

**Permission:** `BUILDING.VIEW` + scope

**Response `200`:** Extended shell — `id`, `organizationId`, `name`, `code`, `lifecycleState`, `configVersion`, `timezone`, **`buildingType`**, **`address`**, optional **`propertyDisplayType`**, optional **`facilityCount`**, optional **`parkingSlotTotal`**, **`setupComplete`**, **`isActive`**, **`updatedAt`**.

---

### 2.5 `PATCH /api/v1/buildings/{buildingId}`

**Permission:** `BUILDING.EDIT`

**Idempotency:** **R**

Partial shell: `name`, `code`, `lifecycleState`, `timezone`, `organizationId` (restricted), `buildingType`, `address` (partial object via patch semantics), `propertyDisplayType`, `facilityCount`, `parkingSlotTotal`, `setupComplete`, `isActive`.

**Lifecycle:** illegal FSM transitions → **409**.

**Response `200`:** same as GET.

---

### 2.6 `GET /api/v1/buildings/{buildingId}/config`

**Permission:** `BUILDING.VIEW`

**Response `200`:** **`BuildingConfigReadPayload`** — includes optional enriched **`blocks[]`** with **`structuralFloors[]`**. Each floor may carry read-only **`spaceSegments[]`** merged from tenancy when that subsystem exists; omitted or empty otherwise.

Structural write shape for PUT omit segments; retains existing **`gates`**, **`floors`**, **`facilities`**, **`parkingZones`**, adds **`blocks`**, **`parkingMasterZones`**, **`parkingLevelsLegacy`**, **`parkingEntitlementRatios`** (defaults 750 / 1000 for two-/four-wheeler SFT per slot).

```json
{
  "buildingId": "uuid",
  "configVersion": 12,
  "gates": [{ "id": "uuid", "name": "string", "kind": "MAIN|BASEMENT" }],
  "floors": [{ "id": "uuid", "label": "string", "sortOrder": 0 }],
  "facilities": [],
  "parkingZones": [
    { "id": "uuid", "name": "string", "capacity": 50, "kind": "BASEMENT|VISITOR" }
  ],
  "blocks": [],
  "parkingMasterZones": [{ "zoneId": "string", "name": "string", "totalCapacity": 0 }],
  "parkingLevelsLegacy": [],
  "parkingEntitlementRatios": {
    "twoWheelerSftPerSlot": 750,
    "fourWheelerSftPerSlot": 1000
  }
}
```

**Block row (PUT):** `blockId`, `blockName`, `targetBuiltUpSft`, `numberOfFloors`, `parkingCount`, `commonAreas`, `structuralFloors[]` (**`floorName`**, **`totalArea` only — no `spaceSegments` on write**), `occupiedRows[]` (`rowId`, `floorName`, `area`, **`occupied`** = `TENANT|SOLD|UNSOLD|FITOUTS`, `comments`), `totalSft`.

---

### 2.7 `PUT /api/v1/buildings/{buildingId}/config`

**Permission:** `BUILDING.EDIT`

**Idempotency:** **R**  
**Headers:** **`If-Match: "12"`** (must match current `configVersion`)

**Request:** **`BuildingConfigPayload`** — same JSON keys as GET response body excluding top-level **`buildingId`** / **`configVersion`** semantics; **`configVersion` in body ignored**; optimistic lock from **`If-Match` only**.

**Validation**

| Area | Rules |
|------|--------|
| `gates` | **1–50**; names **unique** per building case-insensitive |
| `floors.sortOrder` | **0–9999** |
| `parkingZones.capacity` | **0–100000** |
| `blocks` | max **64**; per-block structural + occupied validations; **`spaceSegments` rejected on write** |
| Conflict `floors` vs `blocks` | **400** when demonstrably inconsistent |

**Response `200`:** full **`BuildingConfigResponse`** with **`configVersion`** incremented.

**409** if `If-Match` stale.

---

### 2.8 `GET /api/v1/buildings/{buildingId}/spaces`

**Permission:** `BUILDING.VIEW`

**Query:** `floorId?`, **`floorName?`**, **`blockId?`**, **`includeArchived?`** (default false), `limit`, `cursor`

**Item (`SpaceRow`):** `id`, optional `spaceCode`, optional `blockId`, `floorId` nullable, `floorName` nullable, `label`, `areaSqft`, `kind`, **`archivedAt`** nullable.

---

### 2.9 `POST /api/v1/buildings/{buildingId}/spaces`

**Idempotency:** **R**

```json
{
  "label": "string",
  "kind": "OFFICE|RETAIL|OTHER",
  "floorId": "uuid|null",
  "floorName": "string|null",
  "blockId": "string|null",
  "spaceCode": "string|null",
  "areaSqft": 1200
}
```

At least one of **`floorId`** or **`floorName`** should be supplied (server **400** if neither). **Response `201`:** `{ "spaceId": "uuid" }`.

---

### 2.10 `PATCH /api/v1/buildings/{buildingId}/spaces/{spaceId}`

**Permission:** `BUILDING.EDIT`  
**Idempotency:** **R**

Partial **`PatchSpaceRequest`** (any subset of labels, ids, floors, codes, **`archivedAt` reset** rules server-defined).

**Response `200`:** **`SpaceRow`**.

---

### 2.11 `DELETE /api/v1/buildings/{buildingId}/spaces/{spaceId}`

**Permission:** `BUILDING.EDIT`

**Soft-archive** — **204**. Idempotent semantics: repeated delete stays archived.

---

### 2.12 `POST /api/v1/buildings/{buildingId}/spaces:bulkUpsert`

**Permission:** `BUILDING.EDIT`  
**Idempotency:** **R**

Body `{ "items": [ … ] }` (max **500** rows). Each item may include **`id`** (update), or omit **`id`** and use natural key **`spaceCode` + `blockId` + `floorName`** for insert/upsert — exact matching is server-defined; overlaps → **409**.

**Response `200`:** `{ "upsertedCount": 0, "spaceIds": ["uuid"] }`.

---

### 2.13 `GET /api/v1/buildings/{buildingId}/setup-draft`

**Permission:** `BUILDING.VIEW`

**Response `200`:** `{ "draft": null | BuildingSetupDraft }` — aligns with **`version: 1`**, **`step1`** (building name/type/address), optional **`step2`** (`manual` \| `upload` branches per OpenAPI schemas).

---

### 2.14 Setup draft: PUT and DELETE

- **`PUT /api/v1/buildings/{buildingId}/setup-draft`** — Replace draft; **`Idempotency` R**; optional **`If-Match`**. Body = full **`BuildingSetupDraft`**; **`buildingId`** in body must equal path **or** **400**. **200** returns `{ "draft": … }`.

- **`DELETE /api/v1/buildings/{buildingId}/setup-draft`** — Clears wizard draft; **204**.

---

### 2.15 Ground staff / vendor roster (if owned by Building context)

`GET/POST/PATCH /api/v1/buildings/{buildingId}/ground-staff-vendors` — **Permission** `GROUND_STAFF_VENDORS.*` (**not** included in frozen Building Index DoD.)

**POST idempotency:** **R**

Request item validation: `vendorName` **1–200**; `category` enum; `badgeId` **max 64** optional.

---

## 3. Tenancy & Occupancy

**Frozen under Building Index Module #1**: building-scoped onboarding + PATCH + transition below. Canonical scope + parking pairing: **[`module-01-building-index/contracts/building-index-v1.md`](./module-01-building-index/contracts/building-index-v1.md)** §7.

**Feature gates:** tenant onboarding via operations pages — map to **`BUILDING.EDIT`** or dedicated **`TENANTS_*`** when added to catalog.

### 3.1 `GET /api/v1/buildings/{buildingId}/tenants`

**Permission:** building operator scope

**Response `200`:** list envelope:

```json
{
  "id": "uuid",
  "legalName": "string",
  "onboardingState": "DRAFT|IN_REVIEW|OPERATIONAL|SUSPENDED|VACATED",
  "primaryContactEmail": "email|null"
}
```

### 3.2 `POST /api/v1/buildings/{buildingId}/tenants`

**Idempotency:** **R**

```json
{
  "legalName": "string",
  "primaryContactEmail": "email|null",
  "requestedSpaceIds": ["uuid"]
}
```

**Validation:** `legalName` **1–300**; spaces belong to **`buildingId`**.

**Response `201`:** `{ "tenantId": "uuid", "onboardingState": "DRAFT" }`

### 3.3 `GET /api/v1/tenants/{tenantId}`

**Response `200`:**

```json
{
  "id": "uuid",
  "buildingId": "uuid",
  "legalName": "string",
  "onboardingState": "DRAFT|IN_REVIEW|OPERATIONAL|SUSPENDED|VACATED",
  "spaceAllocations": [{ "spaceId": "uuid", "effectiveFrom": "localDate", "effectiveTo": "localDate|null" }],
  "version": 4
}
```

### 3.4 `PATCH /api/v1/tenants/{tenantId}`

**Idempotency:** **R**

```json
{
  "expectedVersion": 4,
  "legalName": "string|null",
  "primaryContactEmail": "email|null",
  "spaceAllocations": [
    { "spaceId": "uuid", "effectiveFrom": "localDate", "effectiveTo": "localDate|null" }
  ]|null
}
```

**Validation:** No overlapping allocations per space; dates consistent.

**Response `200`:** full tenant; **`version` 5**.

### 3.5 `POST /api/v1/tenants/{tenantId}:transition`

**Idempotency:** **R**

```json
{
  "command": "SUBMIT_FOR_REVIEW|ACTIVATE|SUSPEND|VACATE",
  "reason": "string|null"
}
```

**Validation:** Command legal for current `onboardingState` → else **409**.

**Response `200`:** `{ "onboardingState": "IN_REVIEW", "version": 6 }`

---

## 4. Gate & Site Access

**Frozen module bundle:** [`docs/module-03-gate-check/contracts/gate-check-v1.md`](./module-03-gate-check/contracts/gate-check-v1.md) (**v1.0.1**) — aligns this section with **`gate-check-v1`** OpenAPI slice; **§4.10** material/vehicle verbs remain **Markdown-only** until OpenAPI (**see module contract §1 *Deferred***). **Prototype ↔ API** lifecycle (**dual building/tenant hop**, **`deny` vs demo**) — **§5/`§5.1`**. Implementer-facing summary: [**`docs/module-03-gate-check/DEVELOPER-DELIVERY.md`**](./module-03-gate-check/DEVELOPER-DELIVERY.md).

**Feature gates:** `GATE_CHECK` actions per operation.

### 4.1 `GET /api/v1/buildings/{buildingId}/gate/requests`

**Permission:** `GATE_CHECK.VISITOR_VIEW` or `VIEW`

**Query:** `status?`, `dateFrom?` `localDate`, `dateTo?`, `limit`, `cursor`

**Item:**

```json
{
  "id": "uuid",
  "kind": "VISITOR|WALK_IN|PREREGISTERED",
  "status": "PENDING|APPROVED|DENIED|CANCELLED",
  "subjectName": "string",
  "vehicleReg": "string|null",
  "requestedAt": "instant",
  "tenantId": "uuid|null",
  "version": 2
}
```

### 4.2 `POST /api/v1/buildings/{buildingId}/gate/requests`

**Permission:** `GATE_CHECK.VISITOR_CREATE_REQUEST`

**Idempotency:** **R**

```json
{
  "kind": "VISITOR|WALK_IN|PREREGISTERED",
  "subjectName": "string",
  "subjectPhone": "phoneE164|null",
  "vehicleReg": "string|null",
  "tenantId": "uuid|null",
  "visitPurpose": "string|null",
  "expectedArrival": "instant|null"
}
```

**Validation:** `subjectName` **1–200**; `vehicleReg` **max 32** if present.

**Response `201`:** `{ "requestId": "uuid", "status": "PENDING", "version": 1 }`

### 4.3 `POST /api/v1/buildings/{buildingId}/gate/requests/{requestId}:approve`

**Permission:** `GATE_CHECK.VISITOR_APPROVE_ENTRY`

**Idempotency:** **R**

```json
{
  "expectedVersion": 2,
  "passExpiresAt": "instant",
  "notes": "string|null"
}
```

**Validation:** `passExpiresAt` **> now** and **< now + 30d** (configurable bound).

**Response `200`:** `{ "requestId": "uuid", "status": "APPROVED", "passId": "uuid", "passExpiresAt": "instant", "version": 3 }`

### 4.4 `POST /api/v1/buildings/{buildingId}/gate/requests/{requestId}:deny`

**Permission:** `GATE_CHECK.VISITOR_REJECT_ENTRY`

**Idempotency:** **R**

```json
{
  "expectedVersion": 2,
  "reasonCode": "POLICY|UNKNOWN_VISITOR|OTHER",
  "notes": "string|null"
}
```

**Response `200`:** `{ "requestId": "uuid", "status": "DENIED", "version": 3 }`

### 4.5 `GET /api/v1/buildings/{buildingId}/gate/passes/{passId}`

**Permission:** `GATE_CHECK.VIEW` (or device role with limited claim)

**Response `200`:**

```json
{
  "passId": "uuid",
  "state": "ISSUED|ON_SITE|EXITED|REVOKED|EXPIRED",
  "requestId": "uuid",
  "buildingId": "uuid",
  "expiresAt": "instant",
  "version": 5,
  "otpHint": "string|null"
}
```

### 4.6 `POST /api/v1/buildings/{buildingId}/gate/passes/{passId}:check-in`

**Permission:** `GATE_CHECK.BUILDING_SCAN` or `VEHICLE_ENTRY` per device policy

**Idempotency:** **R**

```json
{
  "expectedVersion": 5,
  "gateId": "uuid",
  "scanMethod": "QR|MANUAL|OTP",
  "deviceId": "string|null"
}
```

**Validation:** Transition `ISSUED → ON_SITE` only once; duplicate idempotent returns same final state.

**Response `200`:** pass object.

### 4.7 `POST /api/v1/buildings/{buildingId}/gate/passes/{passId}:check-out`

**Idempotency:** **R** — same pattern as check-in; valid from `ON_SITE`.

### 4.8 `POST /api/v1/buildings/{buildingId}/gate/passes/{passId}:revoke`

**Idempotency:** **R**

```json
{
  "expectedVersion": 5,
  "reasonCode": "SECURITY|USER_ERROR|OTHER"
}
```

### 4.9 `POST /api/v1/buildings/{buildingId}/gate/scans`

**High volume.** **Permission:** gate device credential or `GATE_CHECK.BUILDING_SCAN`

**Idempotency:** **R** (batch-level)

```json
{
  "batchId": "uuid",
  "items": [
    {
      "clientEventId": "uuid",
      "occurredAt": "instant",
      "scanType": "BUILDING_ENTRY|TENANT_ENTRY|VEHICLE",
      "gateId": "uuid",
      "payload": { "raw": "string|null", "passId": "uuid|null" }
    }
  ]
}
```

**Validation**

| Field | Rules |
|-------|--------|
| `items` | **1–500** per request |
| `clientEventId` | **Unique within batch** |
| `occurredAt` | Not more than **5 minutes** in future; not older than **24h** unless admin role |

**Response `202`:**

```json
{
  "accepted": 500,
  "duplicatesIgnored": 0,
  "batchId": "uuid"
}
```

### 4.10 Material / vehicle movement command endpoints (representative)

`POST .../gate/material-movements`, `POST .../gate/vehicle-movements`

**Idempotency:** **R**

Body includes `direction` **IN|OUT**, `referenceId`, `driverName` **max 200**, `vehicleReg` **max 32**. Response returns movement **`id`** and **`version`**.

---

## 5. Parking operations

**Frozen under Building Index Module #1** for entitlement CRUD (**structural masters** remain on **`PUT …/config`**). See **[`module-01-building-index/contracts/building-index-v1.md`](./module-01-building-index/contracts/building-index-v1.md)** §8.

**Feature gates:** `PARKING.VIEW`, `PARKING.ALLOCATE`

### 5.1 `GET /api/v1/buildings/{buildingId}/parking/entitlements`

**Query:** `tenantId` **optional** — omitted ⇒ **portfolio rollup**: **200** **`ParkingEntitlementsEnvelope`** `{ "buildingId": "uuid", "items": [ { "tenantId", "allocatedSlots", "breakdown": [ { "zoneId": "master-zone-ref", "slots": 4 } ], "version": 3 } … ] }` (one row per onboarded tenant carrying parking facts; **empty `items`** if none).

With **`tenantId`**, **`items`** is either **exactly one** matching tenant (**or zero** pending first allocation writes).

Every **`breakdown[].zoneId`** resolves to **`building.config.parkingMasterZones[].zoneId`** (opaque string **`1–128`**, may or may not be UUID).

### 5.2 `POST /api/v1/buildings/{buildingId}/parking/entitlements:allocate`

**Idempotency:** **R**

```json
{
  "expectedVersion": 3,
  "tenantId": "uuid",
  "zoneId": "ParkingMaster.zoneId|string",
  "deltaSlots": 2
}
```

**Validation:** Zone exists (`config`); **`Σ tenant slots`** per zone **`≤`** master **`totalCapacity`**; **`deltaSlots 1–10000`**.

### 5.3 `POST /api/v1/buildings/{buildingId}/parking/entitlements:release`

**Idempotency:** **R**

```json
{
  "expectedVersion": 5,
  "tenantId": "uuid",
  "zoneId": "ParkingMaster.zoneId|string",
  "releaseSlots": 2
}
```

**Responses `200`:** refreshed **`ParkingEntitlementsEnvelope`** (same shape as **`GET`**). **`409`** on stale **`expectedVersion`**, over-release, or policy breach.

---

## 6. Commercial & Compliance

**Feature gates:** `SPACE_OCCUPANCY`, `TENANT_COMMERCIAL_RECORDS`

### 6.1 `GET /api/v1/buildings/{buildingId}/spaces/{spaceId}/occupancy-facts`

**Response `200`:**

```json
{
  "items": [
    {
      "version": 3,
      "effectiveFrom": "localDate",
      "status": "VACANT|OCCUPIED|FIT_OUT|OTHER",
      "evidenceDocumentId": "uuid|null",
      "createdAt": "instant",
      "createdByUserId": "uuid"
    }
  ]
}
```

### 6.2 `POST /api/v1/buildings/{buildingId}/spaces/{spaceId}/occupancy-facts`

**Idempotency:** **R**

```json
{
  "effectiveFrom": "localDate",
  "status": "VACANT|OCCUPIED|FIT_OUT|OTHER",
  "evidenceDocumentId": "uuid|null",
  "notes": "string|null"
}
```

**Response `201`:** `{ "factVersion": 4 }`

### 6.3 `GET /api/v1/tenants/{tenantId}/commercial-dossier`

**Response `200`:**

```json
{
  "tenantId": "uuid",
  "version": 7,
  "sections": {
    "leaseReference": "string|null",
    "customFields": {}
  },
  "documentIds": ["uuid"]
}
```

### 6.4 `PUT /api/v1/tenants/{tenantId}/commercial-dossier`

**Idempotency:** **R**

**Headers:** `If-Match: "7"` optional if using ETag; or body:

```json
{
  "expectedVersion": 7,
  "sections": { "leaseReference": "string|null", "customFields": {} },
  "documentIds": ["uuid"]
}
```

**Validation:** `documentIds` **max 200**; all ids exist in document service.

**Response `200`:** full dossier **`version` 8**

---

## 7. Community communications

**Feature gates:** match product (e.g. community publish under operations) — **`COMMUNICATION_*`** when in catalog; else `BUILDING.EDIT` for admin publish.

### 7.1 `GET /api/v1/buildings/{buildingId}/communications`

**Query:** `channel?` (`NOTICE|MAINTENANCE|CIRCULAR|SAFETY|ALERT`), `limit`, `cursor`

**Item:**

```json
{
  "id": "uuid",
  "title": "string",
  "channel": "NOTICE|…",
  "publishState": "DRAFT|SCHEDULED|PUBLISHED|ARCHIVED",
  "validFrom": "instant|null",
  "validTo": "instant|null"
}
```

### 7.2 `POST /api/v1/buildings/{buildingId}/communications`

**Idempotency:** **R**

```json
{
  "title": "string",
  "body": "longText",
  "channel": "NOTICE|MAINTENANCE|CIRCULAR|SAFETY|ALERT",
  "targetAudienceKey": "ALL_TENANTS|BUILDING_OPERATORS|CUSTOM",
  "validFrom": "instant|null",
  "validTo": "instant|null"
}
```

**Validation:** `validTo` **≥** `validFrom` when both set.

**Response `201`:** `{ "communicationId": "uuid", "publishState": "DRAFT" }`

### 7.3 `PATCH /api/v1/buildings/{buildingId}/communications/{communicationId}`

**Idempotency:** **R**

```json
{
  "expectedVersion": 2,
  "title": "string|null",
  "body": "longText|null",
  "validFrom": "instant|null",
  "validTo": "instant|null"
}
```

### 7.4 `POST /api/v1/buildings/{buildingId}/communications/{communicationId}:publish`

**Idempotency:** **R**

```json
{ "expectedVersion": 3 }
```

**Response `200`:** `{ "publishState": "PUBLISHED", "version": 4 }`

---

## 8. Complaints & Cases

**Feature gates:** `COMPLAINTS.*`

### 8.1 `GET /api/v1/buildings/{buildingId}/complaints`

List envelope; item includes `referenceCode` **`max 32`**, `status`, `severity`.

### 8.2 `POST /api/v1/buildings/{buildingId}/complaints`

**Idempotency:** **R**

```json
{
  "title": "string",
  "description": "longText",
  "category": "FACILITIES|SECURITY|OTHER",
  "severity": "LOW|MEDIUM|HIGH",
  "tenantId": "uuid|null",
  "spaceId": "uuid|null"
}
```

**Validation:** `title` **1–200**; **either** `tenantId` or building-level complaint allowed per policy.

**Response `201`:** `{ "caseId": "uuid", "referenceCode": "CMP-2026-0142", "status": "OPEN", "version": 1 }`

### 8.3 `PATCH /api/v1/complaints/{caseId}`

**Idempotency:** **R**

```json
{
  "expectedVersion": 4,
  "status": "OPEN|TRIAGED|IN_PROGRESS|RESOLVED|CLOSED|null",
  "assignmentUserId": "uuid|null",
  "comment": "longText|null"
}
```

### 8.4 `POST /api/v1/complaints/{caseId}:transition`

**Idempotency:** **R**

```json
{ "command": "TRIAGE|START_WORK|RESOLVE|CLOSE|REOPEN", "comment": "string|null" }
```

**409** if invalid transition.

---

## 9. Assets

**Feature gates:** `ASSETS.*`

### 9.1 `GET /api/v1/buildings/{buildingId}/assets`

List with `cursor`, filters `status`, `category`.

### 9.2 `POST /api/v1/buildings/{buildingId}/assets`

**Idempotency:** **R**

```json
{
  "name": "string",
  "category": "HVAC|ELECTRICAL|OTHER",
  "serialNumber": "string|null",
  "locationDescription": "string|null",
  "spaceId": "uuid|null"
}
```

**Response `201`:** `{ "assetId": "uuid", "lifecycleState": "ACTIVE", "version": 1 }`

### 9.3 `PATCH /api/v1/buildings/{buildingId}/assets/{assetId}`

**Idempotency:** **R** with `expectedVersion`.

### 9.4 `POST /api/v1/buildings/{buildingId}/assets/{assetId}:assign`

**Idempotency:** **R**

```json
{
  "expectedVersion": 3,
  "assigneeUserId": "uuid|null",
  "spaceId": "uuid|null"
}
```

---

## 10. Inventory

**Feature gates:** inventory module when wired to catalog (align names with `permissionCatalog` when added).

### 10.1 `GET /api/v1/buildings/{buildingId}/inventory/items`

### 10.2 `POST /api/v1/buildings/{buildingId}/inventory/movements:receive`

**Idempotency:** **R**

```json
{
  "skuId": "uuid",
  "quantityMinor": "1000",
  "storageLocationId": "uuid",
  "referencePo": "string|null",
  "note": "string|null"
}
```

**Validation:** `quantityMinor` **positive** integer string; **max precision** per SKU UOM server-side.

**Response `200`:** `{ "movementId": "uuid", "newBalanceMinor": "5000", "stockVersion": 12 }`

### 10.3 `POST /api/v1/buildings/{buildingId}/inventory/movements:issue`

Same pattern with negative ledger semantics; **critical** stock check → **409** `insufficient-stock`.

---

## 11. Insights & Reporting (read-only)

**Feature gates:** `DASHBOARD.VIEW`, `PORTFOLIO_DASHBOARD.VIEW`, `PORTFOLIO_DASHBOARD.REPORTS` for exports.

### 11.1 `GET /api/v1/portfolio/metrics`

**Query:** `buildingIds` repeated param **max 50**; `from` `localDate`, `to` `localDate`.

**Response `200`:** Aggregated KPIs (occupancy %, open complaints, visitors today) — schema versioned; add fields only as optional for backward compatibility.

### 11.2 `GET /api/v1/buildings/{buildingId}/dashboard`

**Response `200`:** Building-scoped snapshot object; **no mutations**.

### 11.3 `POST /api/v1/reports:export` (optional)

**Idempotency:** **R** — returns **`202`** + `jobId`; poll `GET /api/v1/reports/jobs/{jobId}`.

---

## Consistency checklist (reviewers)

- [ ] All paths start with **`/api/v1`**
- [ ] List endpoints return **`items` + `nextCursor` + `hasMore`**
- [ ] Mutations that change business state use **`expectedVersion`** **or** **`If-Match`** where concurrent updates exist
- [ ] Critical mutations enforce **`Idempotency-Key`** and document **scope**
- [ ] Errors use **`application/problem+json`** with **`traceId`**
- [ ] UUIDs and instants validated uniformly
- [ ] Feature checks map to [`permissionCatalog.ts`](../src/app/permissions/permissionCatalog.ts) keys

---

*Document version: 1.0 — align OpenAPI generator task with this file as source of truth.*
