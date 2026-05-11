# Building Index — frozen API contract (Module 1)

**Version:** `1.1`

**Amendment log:** § Appendix at bottom of file.  

**OpenAPI (module slice):** [`../openapi/building-index-v1.openapi.yaml`](../openapi/building-index-v1.openapi.yaml) — bundle with Redocly: `npm exec @redocly/cli bundle …/building-index-v1.openapi.yaml -o …/building-index-v1.bundled.yaml`  
**OpenAPI (full monolith, merge truth):** [`../../openapi/saas-api-v1.yaml`](../../openapi/saas-api-v1.yaml)  
**REST prose:** [`../../api-reference-v1.md`](../../api-reference-v1.md) (**§2**, **§3**, **§5**)

**Postgres DDL (proposal):** [`../db/001_building_index_schema.sql`](../db/001_building_index_schema.sql)

**Status:** Frozen for implementation. **No substantive changes** to these surfaces until Phase 2+ backlog or an explicit **`/api/v2`** cut; typo fixes and optional **additive** nullable fields permitted only if marked non-breaking in PR and noted in the amendment log below.

---

## 1. Purpose

End-to-end **Building Index (Module #1)** includes:

1. Portfolio shell (**organizations**, **buildings**) and authoritative **structural configuration** (**`blocks`**, gates/floors, **parking master zones**, entitlement ratios) with **`configVersion`** + **`If-Match`**.  
2. **Space catalog** CRUD, bulk-upsert, and soft-delete.  
3. **Wizard setup draft** persisted server-side.  
4. **Tenant onboarding**: create/list tenants within a building, assign **spaces** (**`requestedSpaceIds`**, **`spaceAllocations`**), PATCH with **`expectedVersion`**, and **`POST …:transition`** (**`SUBMIT_FOR_REVIEW`**, **`ACTIVATE`**, **`SUSPEND`**, **`VACATE`**).  
5. **Parking allocations** against **structured master capacity** (**`GET/POST …/parking/entitlements`** with **allocate/release** verbs), using **`zoneId` strings** aligned with **`parkingMasterZones[].zoneId`** (same physical model as **`ParkingZone.zoneId`** in the demo).

Operational merge rules: onboarding may **publish** **`spaceSegments`** (and tenant-linked parking slices on segments) onto **`GET …/config`** projections; **`PUT …/config`** never accepts **`spaceSegments`** from the client.

**Out of scope (later modules)**

- Gate passes / visitor approvals / scanned events (**Gate module** — **[`module-03-gate-check`](../module-03-gate-check/README.md)**).  
- **Commercial dossiers**, compliance evidence chains, standalone **documents** ingestion (beyond fields below).  
- **In-app notifications** feeds, IAM catalog CRUD expansion.  
- **Ground staff roster** (**`GET …/ground-staff-vendors`** is documented under Building tag but excluded from Building Index Phase 1 **DoD**).

**Deferred — future implementation (explicitly not in Module #1 v1.1 DoD)**

These product ideas stay **backlog** until a later contract revision (additive OpenAPI + UX), after core Building Index APIs are shipped and stable:

1. **Excel bulk import** — Property Admin uploads a workbook to **provision one or more buildings** with **spaces** and **parking master/slots** (or equivalent structure) **in one flow**, typically with **downloadable template**, **row-level validation**, **preview**, and optionally **async job** + **`jobId`** for large files. *Today:* comparable outcomes are achievable only by **composing** existing **`POST /buildings`**, **`PUT …/config`**, and **`spaces:bulkUpsert`** (or scripted clients), not via a dedicated import surface.

2. **Conversational / typed “agent” setup** — Admin **describes** buildings in natural language and the product **maps** intent to **`PUT …/config`** / **`POST /buildings`** (etc.) behind **confirmation, auditing, and guardrails** (often LLM + tool calls). **Not** part of **`v1.1`**; depends on trustworthy automation and observability patterns outside this REST freeze.

**Prototype alignment:** `src/app/modules/gate-check/demo/demoStorage.ts` (`DemoBuilding`, `DemoTenant`/allocations parity), `src/app/modules/parking/parkingManagementModel.ts` (**`ParkingZone`**, **`ParkingAllocation`** rollup math).

**Developer kickoff:** [`../DEVELOPER-DELIVERY.md`](../DEVELOPER-DELIVERY.md) (read order, artifact checklist, SPA ↔ API matrix).

---

## 2. Versioning and concurrency

| Concept | Rule |
|--------|------|
| **URL** | All routes under `/api/v1/…`. |
| **Building config** | `configVersion` (int64, monotonic per building). **`PUT …/config`** requires **`If-Match`** equal to current `configVersion`. Success → server returns new `configVersion`. Stale **`If-Match`** → **409**. |
| **Tenant onboarding** | **`PATCH /tenants/{id}`** accepts **`expectedVersion`** equal to current **`TenantDetail.version`**; **`POST …:transition`** obeys onboarding FSM (**409** illegal command). |
| **Parking entitlements** | **`allocate`/`release`** bodies include **`expectedVersion`** equal to **`ParkingTenantEntitlements.version`** for that **(building, tenant)** entitlement row (**409** if stale). Independent from **`TenantDetail.version`**. |
| **Parking vs structural config** | **Zone capacity** (**`totalCapacity`**) edits only via **`PUT …/config`**. Allocation APIs never redefine masters; **`zoneId`** strings tie rows to **`parkingMasterZones`**. |
| **Building shell** | `PATCH …/buildings/{id}` may advance server timestamps; it does **not** replace **`If-Match`** on config (config remains its own atomic unit). |
| **Idempotency** | **`Idempotency-Key`** required where OpenAPI marks **R** (repeat POST/PUT delivers same logical effect within the server’s replay window). |
| **Additive minor changes** | New optional JSON properties on responses are allowed globally under `v1` without reopening Module 1, provided clients ignore unknown keys. Removing or narrowing types is forbidden without `v2`. |

---

## 3. Organizations (prerequisite)

Organizations are visible to Property Ops; every building **`organizationId`** references one.

| Method | Path | Notes |
|--------|------|--------|
| GET | `/api/v1/organizations` | Cursor list envelope; principals see orgs consistent with IAM. |
| POST | `/api/v1/organizations` | Create `{ "name" }`; server assigns `id`. **Idempotency: R**. |
| PATCH | `/api/v1/organizations/{organizationId}` | Rename / limited metadata. **Idempotency: R**. |

**Semantics:** Matches demo `DemoOrganization` (`organizationId`, `name`). Server id is canonical UUID string in API payloads.

---

## 4. Building shell

### 4.1 List / create / get / patch

| Method | Path | Notes |
|--------|------|--------|
| GET | `/api/v1/buildings` | Summary rows include **`organizationId`**, **`isActive`**, **`configVersion`**. |
| POST | `/api/v1/buildings` | **`organizationId`** (required), **`name`**, **`timezone`**, **`address`**, **`buildingType`** (`SINGLE_BLOCK` \| `MULTI_BLOCK`). Optional **`code`**. Default lifecycle server-defined (typically `SHELL` or `CONFIGURATION`). |
| GET | `/api/v1/buildings/{buildingId}` | Full **`BuildingDetail`** shell. |
| PATCH | `/api/v1/buildings/{buildingId}` | Partial shell: name, code, lifecycle, timezone, organizationId (restricted), **`address`**, **`buildingType`**, **`propertyDisplayType`**, **`facilityCount`**, **`parkingSlotTotal`**, **`setupComplete`**, **`isActive`**. |

**Soft archive:** `isActive: false` hides the building from assignment lists (same as demo normalization).

---

## 5. Building config (authoritative structural model)

### 5.1 GET/PUT `/api/v1/buildings/{buildingId}/config`

**PUT** body is **`BuildingConfigPayload`**. **`If-Match`** is mandatory (see §2).

**Authoritative structural data for Building Index** lives in **`blocks`** (wizard + index parity). Each block carries:

- Identifiers and labels: **`blockId`**, **`blockName`**
- High-level knobs: **`targetBuiltUpSft`**, **`numberOfFloors`**, **`parkingCount`**, **`commonAreas`**
- **`structuralFloors[]`**: `floorName`, `totalArea` — **writes must not send `spaceSegments`**; segments are appended by tenancy onboarding and merged on **GET**.
- **`occupiedRows[]`**: `rowId`, `floorName`, `area`, **`occupied`** (`TENANT` \| `SOLD` \| `UNSOLD` \| `FITOUTS`), `comments`
- **`totalSft`**: may be recomputed server-side from structural floors

**Legacy / adjunct fields** (backward compatibility and auxiliary UIs):

- **`gates`**, **`floors`**, **`facilities`**, **`parkingZones`** — existing OpenAPI shapes; Gate module may continue to use **`floors`** while Building Index prefers **`blocks`**. If both are present, server validation policy: **blocks author structural SFT**; **`floors`** must not contradict block-derived labels where overlapping (exact FSM is implementation-defined; contract requires **400** on demonstrable conflict).
- **`parkingMasterZones`**: structural master list (`zoneId`, `name`, `totalCapacity`) — aligns with `ParkingZone` in the parking module.
- **`parkingLevelsLegacy`**: deprecated per-class JSON shape (two/four wheeler per level) for imports; prefer **`parkingMasterZones`**.
- **`parkingEntitlementRatios`**: `twoWheelerSftPerSlot`, `fourWheelerSftPerSlot` (defaults 750 / 1000).

**Response-only on GET (optional, merged):** under each `structuralFloors[]` element, **`spaceSegments[]`** MAY appear (`spaceCode`, `blockId`, `floor`, tenant linkage, occupancy purpose, slots) when tenancy projections exist — **ignored on PUT**.

---

## 6. Space catalog

Row-oriented API for listings, integrations, and partial edits. **Module 1** requires full CRUD below. Structural truth remains **`config.blocks`**; the server MAY derive `GET …/spaces` from blocks plus overlays, or persist a normalized table — opaque to clients.

| Method | Path | Notes |
|--------|------|--------|
| GET | `/api/v1/buildings/{buildingId}/spaces` | Filters: `floorId?`, **`floorName?`**, **`blockId?`**, `includeArchived?`, cursor. |
| POST | `/api/v1/buildings/{buildingId}/spaces` | Create row. |
| PATCH | `/api/v1/buildings/{buildingId}/spaces/{spaceId}` | Partial update. **Idempotency: R**. |
| DELETE | `/api/v1/buildings/{buildingId}/spaces/{spaceId}` | **Soft-archive** (`archivedAt` set); **404** if not found or not in scope. |
| POST | `/api/v1/buildings/{buildingId}/spaces:bulkUpsert` | Batch create/update by `id` or `spaceCode`+`blockId`+`floorName` match; **Idempotency: R**. |

**`SpaceRow`** (list item): includes `id`, optional `spaceCode`, optional `blockId`, `floorId` nullable, **`floorName`** nullable, `label`, `areaSqft`, `kind`, `archivedAt` nullable.

**Conflicts:** Overlapping identity in bulkUpsert → **409** with problem detail.

---

## 7. Tenant onboarding (within Module #1)

All routes are building-scoped or tenant-global as listed; OpenAPI **`tenancy`** / **`commercial`** tags.

| Method | Path | Notes |
|--------|------|--------|
| GET | `/api/v1/buildings/{buildingId}/tenants` | Portfolio list (**`TenantSummary`**). |
| POST | `/api/v1/buildings/{buildingId}/tenants` | Create draft tenant; **`requestedSpaceIds[]`** MUST reference **`spaceId`/catalog rows owned by **`buildingId`**. **Idempotency: R**. |
| GET | `/api/v1/tenants/{tenantId}` | **`TenantDetail`** including **`spaceAllocations`** (effective-from/to windows). |
| PATCH | `/api/v1/tenants/{tenantId}` | **`expectedVersion`**, optional **`spaceAllocations`** replace semantics per OpenAPI (**no overlapping leases per space**). **Idempotency: R**. |
| POST | `/api/v1/tenants/{tenantId}:transition` | Lifecycle command (**`SUBMIT_FOR_REVIEW`**, **`ACTIVATE`**, **`SUSPEND`**, **`VACATE`**). Illegal command from current **`onboardingState`** → **409**. **Idempotency: R**. |

**Permissions:** Prefer dedicated **`TENANTS_*`** catalog entries mapping to **`BUILDING.EDIT`** until IAM hardens; callers must satisfy building scope (**403** outside).

**Read model:** Successfully issued allocations **eventually** reflected under **`GET …/config`** as **`blocks[].structuralFloors[].spaceSegments[]`** (plus optional parking slice attribution on tenant lines).

**Still out:** **`/tenants/{id}/commercial-dossier`**, **`/spaces/{spaceId}/occupancy-facts`** — commercial/compliance overlays (Module Documents / Compliance stream **§6** prose), not Phase 1 Building Index UX unless product explicitly adopts them earlier.

---

## 8. Parking allocations vs master zones (within Module #1)

**Structural capacity** (**`parkingMasterZones`**) lives only under **`PUT …/config`** (with **`If-Match`**). Allocations mutate **logical slot counts leased to tenants** and **never** redefine zone capacity tables.

| Method | Path | Notes |
|--------|------|--------|
| GET | `/api/v1/buildings/{buildingId}/parking/entitlements` | Query **`tenantId` optional**. **Omitted** ⇒ **`ParkingEntitlementsEnvelope`** lists **every** **`ParkingTenantEntitlements`** row (**building rollup for portfolio UI**); **provided** ⇒ at most matching tenant (**empty `items`** if none yet). **`zoneId` in breakdowns** mirrors **`ParkingMasterZoneDef.zoneId`**. |
| POST | `/api/v1/buildings/{buildingId}/parking/entitlements:allocate` | **`ParkingAllocateRequest`**: **`expectedVersion`**, **`tenantId`**, **`zoneId`**, **`deltaSlots`** (positive). Validates **Σ allocations per zone ≤ `totalCapacity`**. **409** stale version or insufficient balance. |
| POST | `/api/v1/buildings/{buildingId}/parking/entitlements:release` | **`ParkingReleaseRequest`**: positive **`releaseSlots`**. Same concurrency rules. |

**Response:** **`ParkingEntitlementsEnvelope`** (`buildingId`, `items[]` per tenant totals + per-zone **`slots`**). Mutations return refreshed envelope (**optimistic versioning per tenant entitlement row**, see schema descriptions).

---

## 9. Wizard setup draft

Server-backed draft so Property Admin survives refresh/device change (`LS_BUILDING_SETUP_DRAFT` replacement).

| Method | Path | Notes |
|--------|------|--------|
| GET | `/api/v1/buildings/{buildingId}/setup-draft` | **200** `{ "draft": BuildingSetupDraft \| null }` |
| PUT | `/api/v1/buildings/{buildingId}/setup-draft` | Replace draft; **`If-Match` optional weak ETag** for draft blob if server issues one on GET. **Idempotency: R**. |
| DELETE | `/api/v1/buildings/{buildingId}/setup-draft` | Clears draft. **204** |

**`BuildingSetupDraft`** matches demo `version: 1`, `buildingId`, `step1` (name, buildingType, address), `step2` (`manual` \| `upload` branches with block/gate/parking wizard fields). Invalid `buildingId` in path vs body → **400**.

**Finalize:** Client calls existing **`PUT …/config`** (and **`PATCH` building** as needed) after wizard commit; then **`DELETE …/setup-draft`**.

---

## 10. Permissions and errors

- **403** if JWT valid but resource not in principal’s building/org scope (`BUILDING.VIEW`, `BUILDING.EDIT`, `PARKING.VIEW`, `PARKING.ALLOCATE`).
- **404** unknown building / organization / space / tenant.
- **409** — **`If-Match`** stale on **building config**; **expectedVersion** stale on **tenant PATCH** or **parking allocate/release**; illegal onboarding transition; parking over-capacity; bulk identity clashes.
- **422** / **400** structural validation (areas, duplicate gates, malformed allocations).

---

## 11. Definition of Done (contract-only checklist)

- [x] Normative document (this file) + **`api-reference-v1.md`** quick reference (**§2** Building Index umbrella + **`§3` tenants + `§5` parking** anchored here).
- [x] **`saas-api-v1.yaml`**: Module #1 aggregates organizations, shells, **`config`** (`blocks`/master zones), spaces + bulk, setup draft, **`/buildings/{id}/tenants` + `/tenants/*`**, **`/parking/entitlements*`** with **`ParkingEntitlementsEnvelope`**.
- [x] Redocly lint green on **`docs/openapi/saas-api-v1.yaml`**.
- [ ] Backend + SPA adapters (tracked separately).

---

## 12. Change control

To materially narrow or break this bundle after **`v1.1`** freeze: open **Phase 2** backlog, reference this version, migrate via **`/api/v2`** or ADR-approved supersession notes. Minor non-breaking additives follow §2 **Additive minor changes** rules.

---

## Appendix: Amendment log (v1.1)

| Version | Date | Summary |
|---------|------|--------|
| **1.1** | 2026-05-02 | **In scope**: tenant onboarding + parking entitlements (**allocate/release**, building rollup GET). **`zoneId`** aligns with **`parkingMasterZones`**. **`ParkingEntitlementsEnvelope`** replaces single-tenant **`ParkingEntitlements`** response. **`GET entitlements`** `tenantId` optional. **`ParkingDeltaRequest`** split into **`ParkingAllocateRequest` / `ParkingReleaseRequest`**. |
| **1.1 (doc)** | 2026-05-02 | **Deferred / future**: Excel **bulk building+spaces+parking import**; **conversational agent** for building creation — recorded under §1; **no API change** in this revision. |
| **1.0** | (prior) | Building shell, **`config`** including **`blocks`**, spaces, setup-draft. |
