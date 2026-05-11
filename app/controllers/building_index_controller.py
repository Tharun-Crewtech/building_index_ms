from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import text

from app.core.dependencies import get_current_principal, require_idempotency_key
from app.core.security import Principal, create_access_token
from app.db.session import engine
from app.schemas.building_index import (
    BulkUpsertSpacesRequest,
    CreateBuildingRequest,
    CreateOrganizationRequest,
    CreateSpaceRequest,
    CreateTenantRequest,
    ParkingAllocateRequest,
    ParkingReleaseRequest,
    PatchBuildingRequest,
    PostFirstBuildingRequest,
    PatchOrganizationRequest,
    PatchSpaceRequest,
    PatchTenantRequest,
    TenantTransitionRequest,
)
from app.schemas.common import ApiResponse, LoginRequest
from app.services.building_index_service import service
from app.utils.app_logger import log_error, log_success


router = APIRouter(prefix="/api/v1")
DEBUG_LOG_PATH = "debug-bd39a6.log"
IST = timezone(timedelta(hours=5, minutes=30))
legacy_demo_users = {
    "admin@buildingindex.local": {
        "passwords": {"Crew@123", "admin123"},
        "sub": "demo-user-1",
        "saas_tenant_id": "00000000-0000-0000-0000-000000000001",
    }
}


def ok(data: Any, message: str = "success") -> ApiResponse:
    return ApiResponse(status="success", data=data, message=message)


def _require_buildings_unlocked(principal: Principal) -> None:
    service.require_buildings_unlocked(principal)


def _debug_log(hypothesis_id: str, location: str, message: str, data: dict[str, Any]) -> None:
    payload = {
        "sessionId": "bd39a6",
        "runId": "initial",
        "hypothesisId": hypothesis_id,
        "location": location,
        "message": message,
        "data": data,
        "timestamp": int(datetime.now(tz=IST).timestamp() * 1000),
    }
    with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(payload) + "\n")


@router.post("/login", response_model=ApiResponse)
async def login(payload: LoginRequest) -> ApiResponse:
    identity = str(payload.email).strip().lower()
    if identity == "admin":
        identity = "admin@buildingindex.local"

    legacy_user = legacy_demo_users.get(identity)
    user_sub: str | None = None
    user_tenant: str | None = None
    db_password: str | None = None
    try:
        async with engine.begin() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT id, email, password, saas_tenant_id
                    FROM app_user
                    WHERE LOWER(email) = LOWER(:email)
                    """
                ),
                {"email": identity},
            )
            user = result.mappings().first()
            if user is not None:
                user_sub = str(user["id"])
                user_tenant = str(user["saas_tenant_id"])
                db_password = str(user["password"])
    except Exception as exc:  # noqa: BLE001
        # Backward compatibility when app_user table is not initialized yet.
        log_error(
            "Login database lookup failed",
            extra={"identity": identity},
            exc=exc,
        )
        pass

    if user_sub is None:
        if legacy_user is None or payload.password not in legacy_user["passwords"]:
            log_error(
                "Login failed: invalid credentials",
                extra={"identity": identity},
            )
            return ApiResponse(status="error", data={}, message="Invalid email or password")
        user_sub = legacy_user["sub"]
        user_tenant = legacy_user["saas_tenant_id"]
    elif db_password != payload.password:
        # Keep backward compatibility for demo admin credentials even if DB has stale password.
        if legacy_user is None or payload.password not in legacy_user["passwords"]:
            log_error(
                "Login failed: invalid credentials",
                user_id=user_sub,
                extra={"identity": identity},
            )
            return ApiResponse(status="error", data={}, message="Invalid email or password")

    token = create_access_token(
        sub=user_sub,
        saas_tenant_id=user_tenant,
        feature_grants=[
            {"feature": "BUILDING", "actions": ["VIEW", "CREATE", "EDIT"]},
            {"feature": "TENANTS", "actions": ["VIEW", "CREATE", "EDIT"]},
            {"feature": "PARKING", "actions": ["VIEW", "ALLOCATE"]},
        ],
        building_scopes=[],
    )
    log_success(
        "Login succeeded",
        user_id=user_sub,
        extra={"identity": identity},
    )
    return ok({"access_token": token, "token_type": "Bearer", "expires_in_minutes": 60})


@router.get("/secure-example", response_model=ApiResponse)
async def secure_example(principal: Principal = Depends(get_current_principal)) -> ApiResponse:
    return ok(
        {
            "authenticated": True,
            "sub": principal.sub,
            "saas_tenant_id": principal.saas_tenant_id,
        }
    )


@router.get("/organizations", response_model=ApiResponse)
async def list_organizations(principal: Principal = Depends(get_current_principal)) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "VIEW")
    return ok(service.list_organizations(principal))


@router.post("/organizations", response_model=ApiResponse, status_code=status.HTTP_201_CREATED)
async def post_organization(
    payload: CreateOrganizationRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "CREATE")
    cached = service.get_idempotent(
        principal, "POST", "/organizations", idempotency_key, payload.model_dump()
    )
    if cached:
        return ok(cached)
    created = await service.create_organization_persisted(principal, payload.model_dump())
    service.put_idempotent(
        principal, "POST", "/organizations", idempotency_key, payload.model_dump(), created
    )
    return ok(created)


@router.patch("/organizations/{organization_id}", response_model=ApiResponse)
async def patch_organization(
    organization_id: str,
    payload: PatchOrganizationRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT")
    body = payload.model_dump(exclude_unset=True)
    cached = service.get_idempotent(
        principal, "PATCH", f"/organizations/{organization_id}", idempotency_key, body
    )
    if cached:
        return ok(cached)
    updated = service.patch_organization(principal, organization_id, body)
    service.put_idempotent(
        principal, "PATCH", f"/organizations/{organization_id}", idempotency_key, body, updated
    )
    return ok(updated)


@router.post("/first_building", response_model=ApiResponse)
async def first_building(
    payload: PostFirstBuildingRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT")
    body = payload.model_dump()
    cached = service.get_idempotent(principal, "POST", "/first_building", idempotency_key, body)
    if cached:
        return ok(cached)
    result = await service.put_first_building(principal, body)
    service.put_idempotent(principal, "POST", "/first_building", idempotency_key, body, result)
    return ok(result)


@router.get("/buildings", response_model=ApiResponse)
async def list_buildings(principal: Principal = Depends(get_current_principal)) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "VIEW")
    _require_buildings_unlocked(principal)
    return ok(service.list_buildings(principal))


@router.post("/buildings", response_model=ApiResponse, status_code=status.HTTP_201_CREATED)
async def post_building(
    payload: CreateBuildingRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    # region agent log
    _debug_log(
        "H1",
        "app/controllers/building_index_controller.py:post_building",
        "post_building called",
        {"has_idempotency_key": bool(idempotency_key), "org_id": payload.organizationId},
    )
    # endregion
    service.check_permission(principal, "BUILDING", "CREATE")
    _require_buildings_unlocked(principal)
    body = payload.model_dump()
    cached = service.get_idempotent(principal, "POST", "/buildings", idempotency_key, body)
    if cached:
        # region agent log
        _debug_log(
            "H2",
            "app/controllers/building_index_controller.py:post_building",
            "idempotency cache hit for post_building",
            {"cached": True},
        )
        # endregion
        return ok(cached)
    created = await service.create_building_persisted(principal, body)
    # region agent log
    _debug_log(
        "H3",
        "app/controllers/building_index_controller.py:post_building",
        "building created via service",
        {"building_id": created.get("buildingId"), "config_version": created.get("configVersion")},
    )
    # endregion
    building = service.get_building(principal, created["buildingId"])
    service.put_idempotent(principal, "POST", "/buildings", idempotency_key, body, building)
    return ok(building)


@router.get("/buildings/{building_id}", response_model=ApiResponse)
async def get_building(
    building_id: str, principal: Principal = Depends(get_current_principal)
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "VIEW", building_id)
    _require_buildings_unlocked(principal)
    return ok(service.get_building(principal, building_id))


@router.patch("/buildings/{building_id}", response_model=ApiResponse)
async def patch_building(
    building_id: str,
    payload: PatchBuildingRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump(exclude_unset=True)
    cached = service.get_idempotent(
        principal, "PATCH", f"/buildings/{building_id}", idempotency_key, body
    )
    if cached:
        return ok(cached)
    updated = await service.patch_building(principal, building_id, body)
    service.put_idempotent(
        principal, "PATCH", f"/buildings/{building_id}", idempotency_key, body, updated
    )
    return ok(updated)


@router.get("/buildings/{building_id}/config", response_model=ApiResponse)
async def get_config(
    building_id: str, principal: Principal = Depends(get_current_principal)
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "VIEW", building_id)
    _require_buildings_unlocked(principal)
    return ok(service.get_config(principal, building_id))


@router.put("/buildings/{building_id}/config", response_model=ApiResponse)
async def put_config(
    building_id: str,
    payload: dict[str, Any],
    principal: Principal = Depends(get_current_principal),
    if_match: str = Header(alias="If-Match"),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    cached = service.get_idempotent(
        principal, "PUT", f"/buildings/{building_id}/config", idempotency_key, payload
    )
    if cached:
        return ok(cached)
    updated = service.put_config(principal, building_id, if_match, payload)
    service.put_idempotent(
        principal,
        "PUT",
        f"/buildings/{building_id}/config",
        idempotency_key,
        payload,
        updated,
    )
    return ok(updated)


@router.get("/buildings/{building_id}/spaces", response_model=ApiResponse)
async def list_spaces(
    building_id: str,
    include_archived: bool = Query(default=False, alias="includeArchived"),
    principal: Principal = Depends(get_current_principal),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "VIEW", building_id)
    _require_buildings_unlocked(principal)
    return ok(await service.list_spaces(principal, building_id, include_archived))


@router.post("/buildings/{building_id}/spaces", response_model=ApiResponse, status_code=201)
async def post_space(
    building_id: str,
    payload: CreateSpaceRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump()
    cached = service.get_idempotent(
        principal, "POST", f"/buildings/{building_id}/spaces", idempotency_key, body
    )
    if cached:
        return ok(cached)
    created = await service.create_space(principal, building_id, body)
    service.put_idempotent(
        principal, "POST", f"/buildings/{building_id}/spaces", idempotency_key, body, created
    )
    return ok(created)


@router.patch("/buildings/{building_id}/spaces/{space_id}", response_model=ApiResponse)
async def patch_space(
    building_id: str,
    space_id: str,
    payload: PatchSpaceRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump(exclude_unset=True)
    cached = service.get_idempotent(
        principal,
        "PATCH",
        f"/buildings/{building_id}/spaces/{space_id}",
        idempotency_key,
        body,
    )
    if cached:
        return ok(cached)
    updated = await service.patch_space(principal, building_id, space_id, body)
    service.put_idempotent(
        principal,
        "PATCH",
        f"/buildings/{building_id}/spaces/{space_id}",
        idempotency_key,
        body,
        updated,
    )
    return ok(updated)


@router.delete("/buildings/{building_id}/spaces/{space_id}", status_code=204)
async def delete_space(
    building_id: str,
    space_id: str,
    principal: Principal = Depends(get_current_principal),
) -> Response:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    await service.delete_space(principal, building_id, space_id)
    return Response(status_code=204)


@router.post("/buildings/{building_id}/spaces:bulkUpsert", response_model=ApiResponse)
async def bulk_upsert_spaces(
    building_id: str,
    payload: BulkUpsertSpacesRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump()
    cached = service.get_idempotent(
        principal, "POST", f"/buildings/{building_id}/spaces:bulkUpsert", idempotency_key, body
    )
    if cached:
        return ok(cached)
    result = await service.bulk_upsert_spaces(principal, building_id, payload.items)
    service.put_idempotent(
        principal, "POST", f"/buildings/{building_id}/spaces:bulkUpsert", idempotency_key, body, result
    )
    return ok(result)


@router.get("/buildings/{building_id}/setup-draft", response_model=ApiResponse)
async def get_setup_draft(
    building_id: str, principal: Principal = Depends(get_current_principal)
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "VIEW", building_id)
    _require_buildings_unlocked(principal)
    return ok(service.get_setup_draft(principal, building_id))


@router.put("/buildings/{building_id}/setup-draft", response_model=ApiResponse)
async def put_setup_draft(
    building_id: str,
    payload: dict[str, Any],
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    cached = service.get_idempotent(
        principal, "PUT", f"/buildings/{building_id}/setup-draft", idempotency_key, payload
    )
    if cached:
        return ok(cached)
    result = service.put_setup_draft(principal, building_id, payload)
    service.put_idempotent(
        principal, "PUT", f"/buildings/{building_id}/setup-draft", idempotency_key, payload, result
    )
    return ok(result)


@router.delete("/buildings/{building_id}/setup-draft", status_code=204)
async def delete_setup_draft(
    building_id: str,
    principal: Principal = Depends(get_current_principal),
) -> Response:
    service.check_permission(principal, "BUILDING", "EDIT", building_id)
    _require_buildings_unlocked(principal)
    service.delete_setup_draft(principal, building_id)
    return Response(status_code=204)


@router.get("/buildings/{building_id}/tenants", response_model=ApiResponse)
async def list_tenants(
    building_id: str, principal: Principal = Depends(get_current_principal)
) -> ApiResponse:
    service.check_permission(principal, "TENANTS", "VIEW", building_id)
    _require_buildings_unlocked(principal)
    return ok(service.list_tenants(principal, building_id))


@router.post("/buildings/{building_id}/tenants", response_model=ApiResponse, status_code=201)
async def post_tenant(
    building_id: str,
    payload: CreateTenantRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "TENANTS", "CREATE", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump()
    cached = service.get_idempotent(
        principal, "POST", f"/buildings/{building_id}/tenants", idempotency_key, body
    )
    if cached:
        return ok(cached)
    created = service.create_tenant(principal, building_id, body)
    service.put_idempotent(
        principal, "POST", f"/buildings/{building_id}/tenants", idempotency_key, body, created
    )
    return ok(created)


@router.get("/tenants/{tenant_id}", response_model=ApiResponse)
async def get_tenant(tenant_id: str, principal: Principal = Depends(get_current_principal)) -> ApiResponse:
    tenant = service.get_tenant(principal, tenant_id)
    service.check_permission(principal, "TENANTS", "VIEW", tenant["buildingId"])
    return ok(tenant)


@router.patch("/tenants/{tenant_id}", response_model=ApiResponse)
async def patch_tenant(
    tenant_id: str,
    payload: PatchTenantRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    current = service.get_tenant(principal, tenant_id)
    service.check_permission(principal, "TENANTS", "EDIT", current["buildingId"])
    body = payload.model_dump(exclude_unset=True)
    cached = service.get_idempotent(principal, "PATCH", f"/tenants/{tenant_id}", idempotency_key, body)
    if cached:
        return ok(cached)
    updated = service.patch_tenant(principal, tenant_id, body)
    service.put_idempotent(principal, "PATCH", f"/tenants/{tenant_id}", idempotency_key, body, updated)
    return ok(updated)


@router.post("/tenants/{tenant_id}:transition", response_model=ApiResponse)
async def transition_tenant(
    tenant_id: str,
    payload: TenantTransitionRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    current = service.get_tenant(principal, tenant_id)
    service.check_permission(principal, "TENANTS", "EDIT", current["buildingId"])
    body = payload.model_dump(exclude_unset=True)
    cached = service.get_idempotent(
        principal, "POST", f"/tenants/{tenant_id}:transition", idempotency_key, body
    )
    if cached:
        return ok(cached)
    result = service.transition_tenant(principal, tenant_id, payload.command)
    service.put_idempotent(
        principal, "POST", f"/tenants/{tenant_id}:transition", idempotency_key, body, result
    )
    return ok(result)


@router.get("/buildings/{building_id}/parking/entitlements", response_model=ApiResponse)
async def get_parking_entitlements(
    building_id: str,
    tenant_id: str | None = Query(default=None, alias="tenantId"),
    principal: Principal = Depends(get_current_principal),
) -> ApiResponse:
    service.check_permission(principal, "PARKING", "VIEW", building_id)
    _require_buildings_unlocked(principal)
    result = service.get_parking_entitlements(principal, building_id, tenant_id)
    return ok(result)


@router.post("/buildings/{building_id}/parking/entitlements:allocate", response_model=ApiResponse)
async def parking_allocate(
    building_id: str,
    payload: ParkingAllocateRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "PARKING", "ALLOCATE", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump()
    cached = service.get_idempotent(
        principal,
        "POST",
        f"/buildings/{building_id}/parking/entitlements:allocate",
        idempotency_key,
        body,
    )
    if cached:
        return ok(cached)
    result = service.parking_allocate(
        principal,
        building_id,
        payload.tenantId,
        payload.expectedVersion,
        payload.zoneId,
        payload.deltaSlots,
    )
    service.put_idempotent(
        principal,
        "POST",
        f"/buildings/{building_id}/parking/entitlements:allocate",
        idempotency_key,
        body,
        result,
    )
    return ok(result)


@router.post("/buildings/{building_id}/parking/entitlements:release", response_model=ApiResponse)
async def parking_release(
    building_id: str,
    payload: ParkingReleaseRequest,
    principal: Principal = Depends(get_current_principal),
    idempotency_key: str = Depends(require_idempotency_key),
) -> ApiResponse:
    service.check_permission(principal, "PARKING", "ALLOCATE", building_id)
    _require_buildings_unlocked(principal)
    body = payload.model_dump()
    cached = service.get_idempotent(
        principal,
        "POST",
        f"/buildings/{building_id}/parking/entitlements:release",
        idempotency_key,
        body,
    )
    if cached:
        return ok(cached)
    result = service.parking_release(
        principal,
        building_id,
        payload.tenantId,
        payload.expectedVersion,
        payload.zoneId,
        payload.releaseSlots,
    )
    service.put_idempotent(
        principal,
        "POST",
        f"/buildings/{building_id}/parking/entitlements:release",
        idempotency_key,
        body,
        result,
    )
    return ok(result)
