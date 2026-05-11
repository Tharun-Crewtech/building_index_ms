from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import text

from app.db.session import engine
from app.core.security import Principal

DEBUG_LOG_PATH = "debug-c52e8e.log"
IST = timezone(timedelta(hours=5, minutes=30))


def now_iso() -> str:
    return datetime.now(tz=IST).isoformat()


def _non_null_text(value: Any) -> str:
    """For NOT NULL TEXT columns when the API omits optional fields."""
    if value is None:
        return ""
    return str(value).strip()


def _normalize_parking_levels(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="parkingLevels must be a list",
        )
    normalized: list[str] = []
    for item in value:
        text_value = str(item).strip()
        if not text_value:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="parkingLevels cannot contain empty values",
            )
        normalized.append(text_value)
    return normalized


def _debug_log(hypothesis_id: str, location: str, message: str, data: dict[str, Any]) -> None:
    payload = {
        "sessionId": "c52e8e",
        "runId": "initial",
        "hypothesisId": hypothesis_id,
        "location": location,
        "message": message,
        "data": data,
        "timestamp": int(datetime.now(tz=IST).timestamp() * 1000),
    }
    with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(payload) + "\n")


class BuildingIndexService:
    def __init__(self) -> None:
        self.organizations: dict[str, dict[str, dict[str, Any]]] = {}
        self.buildings: dict[str, dict[str, dict[str, Any]]] = {}
        self.building_configs: dict[str, dict[str, dict[str, Any]]] = {}
        self.spaces: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        self.setup_drafts: dict[str, dict[str, dict[str, Any]]] = {}
        self.tenants: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        self.tenant_by_id: dict[str, tuple[str, str]] = {}
        self.parking: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        self.idempotency: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def is_buildings_unlocked(self, principal: Principal) -> bool:
        bucket = self._tenant_bucket(principal, self.buildings)
        # Wizard flow: unlock building-scoped APIs after first building exists,
        # while setupComplete is only flipped to True at final review confirmation.
        return bool(bucket)

    def require_buildings_unlocked(self, principal: Principal) -> None:
        if not self.is_buildings_unlocked(principal):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="BUILDINGS_LOCKED",
            )

    def _tenant_bucket(self, principal: Principal, store: dict[str, Any]) -> dict[str, Any]:
        return store.setdefault(principal.saas_tenant_id, {})

    def _normalize_building_type(self, raw_value: str) -> str:
        normalized = str(raw_value).strip().upper()
        allowed = {"SINGLE_BLOCK", "MULTI_BLOCK"}
        if normalized not in allowed:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid buildingType",
            )
        return normalized

    def check_permission(
        self,
        principal: Principal,
        feature: str,
        action: str,
        building_id: str | None = None,
    ) -> None:
        allowed_actions = principal.feature_grants.get(feature, set())
        if action not in allowed_actions:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        if building_id and principal.building_scopes and building_id not in principal.building_scopes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    def get_idempotent(
        self,
        principal: Principal,
        method: str,
        route_key: str,
        idempotency_key: str,
        body: Any,
    ) -> dict[str, Any] | None:
        key = (principal.saas_tenant_id, principal.sub, method, f"{route_key}:{idempotency_key}")
        entry = self.idempotency.get(key)
        if entry is None:
            return None
        body_hash = sha256(str(body).encode("utf-8")).hexdigest()
        if entry["hash"] != body_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="idempotency-key-mismatch",
            )
        return deepcopy(entry["response"])

    def put_idempotent(
        self,
        principal: Principal,
        method: str,
        route_key: str,
        idempotency_key: str,
        body: Any,
        response: Any,
    ) -> None:
        key = (principal.saas_tenant_id, principal.sub, method, f"{route_key}:{idempotency_key}")
        self.idempotency[key] = {
            "hash": sha256(str(body).encode("utf-8")).hexdigest(),
            "response": deepcopy(response),
        }

    def list_organizations(self, principal: Principal) -> dict[str, Any]:
        bucket = self._tenant_bucket(principal, self.organizations)
        return {"items": list(bucket.values()), "nextCursor": None, "hasMore": False}

    def create_organization(self, principal: Principal, payload: dict[str, Any]) -> dict[str, Any]:
        bucket = self._tenant_bucket(principal, self.organizations)
        organization_id = str(uuid4())
        bucket[organization_id] = {"id": organization_id, "name": payload["name"]}
        return {"organizationId": organization_id}

    async def create_organization_persisted(
        self, principal: Principal, payload: dict[str, Any]
    ) -> dict[str, Any]:
        created = self.create_organization(principal, payload)
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO org_organization (saas_tenant_id, id, name)
                    VALUES (:saas_tenant_id, :id, :name)
                    """
                ),
                {
                    "saas_tenant_id": principal.saas_tenant_id,
                    "id": created["organizationId"],
                    "name": payload["name"],
                },
            )
        return created

    def patch_organization(
        self, principal: Principal, organization_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        bucket = self._tenant_bucket(principal, self.organizations)
        org = bucket.get(organization_id)
        if org is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
        org.update({k: v for k, v in payload.items() if v is not None})
        return org

    def list_buildings(self, principal: Principal) -> dict[str, Any]:
        bucket = self._tenant_bucket(principal, self.buildings)
        items = list(bucket.values())
        if principal.building_scopes:
            items = [item for item in items if item["id"] in principal.building_scopes]
        return {"items": items, "nextCursor": None, "hasMore": False}

    def create_building(self, principal: Principal, payload: dict[str, Any]) -> dict[str, Any]:
        orgs = self._tenant_bucket(principal, self.organizations)
        if payload["organizationId"] not in orgs:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
        payload["buildingType"] = self._normalize_building_type(payload["buildingType"])

        bucket = self._tenant_bucket(principal, self.buildings)
        building_id = str(uuid4())
        record = {
            "id": building_id,
            "organizationId": payload["organizationId"],
            "name": payload["name"],
            "pincode": payload.get("pincode"),
            "lifecycleState": "CONFIGURATION",
            "configVersion": 0,
            "timezone": payload["timezone"],
            "buildingType": payload["buildingType"],
            "address": payload["address"],
            "location": None,
            "state": payload.get("state"),
            "city": payload.get("city"),
            "propertyDisplayType": None,
            "facilityCount": None,
            "parkingSlotTotal": None,
            "numberOfFloors": payload.get("numberOfFloors"),
            "numberOfGates": payload.get("numberOfGates"),
            "parkingLevels": _normalize_parking_levels(payload.get("parkingLevels")),
            "twoWheelerParking": payload.get("twoWheelerParking"),
            "fourWheelerParking": payload.get("fourWheelerParking"),
            "floorName": payload.get("floorName"),
            "totalArea": payload.get("totalArea"),
            "setupComplete": False,
            "isActive": True,
            "createdAt": now_iso(),
            "updatedAt": now_iso(),
            "created_by": principal.sub,
        }
        bucket[building_id] = record
        self._tenant_bucket(principal, self.building_configs)[building_id] = {}
        # region agent log
        _debug_log(
            "H4",
            "app/services/building_index_service.py:create_building",
            "building persisted to in-memory store",
            {
                "tenant": principal.saas_tenant_id,
                "in_memory_buildings_count": len(bucket),
                "db_write_executed": False,
            },
        )
        # endregion
        return {"buildingId": building_id, "configVersion": 0}

    async def create_building_persisted(
        self, principal: Principal, payload: dict[str, Any]
    ) -> dict[str, Any]:
        created = self.create_building(principal, payload)
        building_id = created["buildingId"]
        async with engine.begin() as connection:
            # region agent log
            current_database = (await connection.execute(text("SELECT current_database()"))).scalar_one()
            columns_result = await connection.execute(
                text(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_name = 'bld_building'
                    ORDER BY ordinal_position
                    """
                )
            )
            bld_columns = [row[0] for row in columns_result.fetchall()]
            _debug_log(
                "H_SCHEMA",
                "app/services/building_index_service.py:create_building_persisted",
                "bld_building schema before insert",
                {
                    "database": current_database,
                    "has_pincode": "pincode" in bld_columns,
                    "has_code": "code" in bld_columns,
                    "has_address": "address" in bld_columns,
                    "has_address_json": "address_json" in bld_columns,
                },
            )
            # endregion
            has_state = "state" in bld_columns
            has_city = "city" in bld_columns
            has_number_of_floors = "number_of_floors" in bld_columns
            has_number_of_gates = "number_of_gates" in bld_columns
            has_parking_levels = "parking_levels" in bld_columns
            has_two_wheeler_parking = "two_wheeler_parking" in bld_columns
            has_four_wheeler_parking = "four_wheeler_parking" in bld_columns
            has_floor_name = "floor_name" in bld_columns
            has_total_area = "total_area" in bld_columns

            insert_columns = [
                "id",
                "saas_tenant_id",
                "organization_id",
                "name",
                "pincode",
                "lifecycle_state",
                "config_version",
                "timezone",
                "building_type",
                "address",
                "property_display_type",
                "facility_count",
                "parking_slot_total",
                "setup_complete",
                "is_active",
            ]
            insert_values = [
                ":id",
                ":saas_tenant_id",
                ":organization_id",
                ":name",
                ":pincode",
                ":lifecycle_state",
                ":config_version",
                ":timezone",
                ":building_type",
                ":address",
                ":property_display_type",
                ":facility_count",
                ":parking_slot_total",
                ":setup_complete",
                ":is_active",
            ]

            # Insert state/city only if the DB schema has them yet.
            address_idx_plus_1 = insert_columns.index("address") + 1
            if has_state:
                insert_columns.insert(address_idx_plus_1, "state")
                insert_values.insert(address_idx_plus_1, ":state")
                address_idx_plus_1 += 1
            if has_city:
                insert_columns.insert(address_idx_plus_1, "city")
                insert_values.insert(address_idx_plus_1, ":city")
                address_idx_plus_1 += 1
            if has_number_of_floors:
                insert_columns.insert(address_idx_plus_1, "number_of_floors")
                insert_values.insert(address_idx_plus_1, ":number_of_floors")
                address_idx_plus_1 += 1
            if has_number_of_gates:
                insert_columns.insert(address_idx_plus_1, "number_of_gates")
                insert_values.insert(address_idx_plus_1, ":number_of_gates")
                address_idx_plus_1 += 1
            if has_parking_levels:
                insert_columns.insert(address_idx_plus_1, "parking_levels")
                insert_values.insert(address_idx_plus_1, "CAST(:parking_levels AS jsonb)")
                address_idx_plus_1 += 1
            if has_two_wheeler_parking:
                insert_columns.insert(address_idx_plus_1, "two_wheeler_parking")
                insert_values.insert(address_idx_plus_1, ":two_wheeler_parking")
                address_idx_plus_1 += 1
            if has_four_wheeler_parking:
                insert_columns.insert(address_idx_plus_1, "four_wheeler_parking")
                insert_values.insert(address_idx_plus_1, ":four_wheeler_parking")
                address_idx_plus_1 += 1
            if has_floor_name:
                insert_columns.insert(address_idx_plus_1, "floor_name")
                insert_values.insert(address_idx_plus_1, ":floor_name")
                address_idx_plus_1 += 1
            if has_total_area:
                insert_columns.insert(address_idx_plus_1, "total_area")
                insert_values.insert(address_idx_plus_1, ":total_area")

            insert_stmt = text(
                f"""
                    INSERT INTO bld_building ({", ".join(insert_columns)})
                    VALUES ({", ".join(insert_values)})
                """
            )

            await connection.execute(
                insert_stmt,
                {
                    "id": building_id,
                    "saas_tenant_id": principal.saas_tenant_id,
                    "organization_id": payload["organizationId"],
                    "name": payload["name"],
                    "pincode": payload.get("pincode"),
                    "lifecycle_state": "CONFIGURATION",
                    "config_version": 0,
                    "timezone": payload["timezone"],
                    "building_type": payload["buildingType"],
                    "address": payload["address"],
                    **(
                        {"state": _non_null_text(payload.get("state"))}
                        if has_state
                        else {}
                    ),
                    **(
                        {"city": _non_null_text(payload.get("city"))} if has_city else {}
                    ),
                    **(
                        {"number_of_floors": payload.get("numberOfFloors")}
                        if has_number_of_floors
                        else {}
                    ),
                    **(
                        {"number_of_gates": payload.get("numberOfGates")}
                        if has_number_of_gates
                        else {}
                    ),
                    **(
                        {
                            "parking_levels": json.dumps(
                                _normalize_parking_levels(payload.get("parkingLevels"))
                            )
                        }
                        if has_parking_levels
                        else {}
                    ),
                    **(
                        {"two_wheeler_parking": payload.get("twoWheelerParking")}
                        if has_two_wheeler_parking
                        else {}
                    ),
                    **(
                        {"four_wheeler_parking": payload.get("fourWheelerParking")}
                        if has_four_wheeler_parking
                        else {}
                    ),
                    **(
                        {"floor_name": payload.get("floorName")} if has_floor_name else {}
                    ),
                    **(
                        {"total_area": payload.get("totalArea")} if has_total_area else {}
                    ),
                    "property_display_type": None,
                    "facility_count": None,
                    "parking_slot_total": None,
                    "setup_complete": False,
                    "is_active": True,
                },
            )
            await connection.execute(
                text(
                    """
                    INSERT INTO bld_building_config (building_id, saas_tenant_id, payload_json, updated_at)
                    VALUES (:building_id, :saas_tenant_id, '{}'::jsonb, now())
                    """
                ),
                {
                    "building_id": building_id,
                    "saas_tenant_id": principal.saas_tenant_id,
                },
            )
        # region agent log
        _debug_log(
            "H5",
            "app/services/building_index_service.py:create_building_persisted",
            "building persisted to postgres",
            {"building_id": building_id, "db_write_executed": True},
        )
        # endregion
        return created

    def get_building(self, principal: Principal, building_id: str) -> dict[str, Any]:
        bucket = self._tenant_bucket(principal, self.buildings)
        building = bucket.get(building_id)
        if building is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Building not found")
        return building

    async def patch_building(
        self, principal: Principal, building_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        building = self.get_building(principal, building_id)
        if "parkingLevels" in payload:
            payload["parkingLevels"] = _normalize_parking_levels(payload["parkingLevels"])
        for key, value in payload.items():
            if value is not None:
                if key == "buildingType":
                    value = self._normalize_building_type(value)
                    payload[key] = value
                building[key] = value
        building["updatedAt"] = now_iso()
        if not payload:
            return building

        key_map = {
            "organizationId": "organization_id",
            "name": "name",
            "pincode": "pincode",
            "lifecycleState": "lifecycle_state",
            "timezone": "timezone",
            "buildingType": "building_type",
            "address": "address",
            "state": "state",
            "city": "city",
            "propertyDisplayType": "property_display_type",
            "facilityCount": "facility_count",
            "parkingSlotTotal": "parking_slot_total",
            "setupComplete": "setup_complete",
            "isActive": "is_active",
            "numberOfFloors": "number_of_floors",
            "numberOfGates": "number_of_gates",
            "parkingLevels": "parking_levels",
            "twoWheelerParking": "two_wheeler_parking",
            "fourWheelerParking": "four_wheeler_parking",
            "floorName": "floor_name",
            "totalArea": "total_area",
        }

        async with engine.begin() as connection:
            columns_result = await connection.execute(
                text(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_name = 'bld_building'
                    ORDER BY ordinal_position
                    """
                )
            )
            bld_columns = {row[0] for row in columns_result.fetchall()}
            set_clauses: list[str] = []
            params: dict[str, Any] = {
                "id": building_id,
                "saas_tenant_id": principal.saas_tenant_id,
            }
            for key, value in payload.items():
                if value is None:
                    continue
                column = key_map.get(key)
                if column is None or column not in bld_columns:
                    continue
                if key == "parkingLevels":
                    set_clauses.append(f"{column} = CAST(:{column} AS jsonb)")
                    params[column] = json.dumps(value)
                else:
                    set_clauses.append(f"{column} = :{column}")
                    params[column] = value
            if set_clauses:
                await connection.execute(
                    text(
                        f"""
                        UPDATE bld_building
                        SET {", ".join(set_clauses)}, updated_at = CURRENT_TIMESTAMP
                        WHERE id = :id
                          AND saas_tenant_id = :saas_tenant_id
                        """
                    ),
                    params,
                )
        return building

    async def put_first_building(
        self, principal: Principal, payload: dict[str, Any]
    ) -> dict[str, Any]:
        orgs = self._tenant_bucket(principal, self.organizations)
        if not orgs:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

        # Preserve existing data: create a new building instead of overwriting one.
        organization_id = next(iter(orgs))
        create_payload = {
            "organizationId": organization_id,
            "name": payload["name"],
            "pincode": None,
            "timezone": "Asia/Kolkata",
            "buildingType": "SINGLE_BLOCK",
            "address": payload["location"],
            "state": payload.get("state"),
            "city": payload.get("city"),
        }
        created = await self.create_building_persisted(principal, create_payload)
        building_id = created["buildingId"]

        # Keep compatibility with clients expecting location/setup fields.
        bucket = self._tenant_bucket(principal, self.buildings)
        building = bucket[building_id]
        building["location"] = payload["location"]
        building["setupComplete"] = False
        building["updatedAt"] = now_iso()

        return {
            "buildingId": building_id,
            "setupComplete": False,
        }

    def get_config(self, principal: Principal, building_id: str) -> dict[str, Any]:
        self.get_building(principal, building_id)
        payload = deepcopy(self._tenant_bucket(principal, self.building_configs).get(building_id, {}))
        return {
            "buildingId": building_id,
            "configVersion": self.get_building(principal, building_id)["configVersion"],
            **payload,
        }

    def put_config(
        self, principal: Principal, building_id: str, if_match: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        building = self.get_building(principal, building_id)
        expected = if_match.strip().replace('"', "")
        if expected != str(building["configVersion"]):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Stale If-Match")
        self._tenant_bucket(principal, self.building_configs)[building_id] = payload
        building["configVersion"] += 1
        building["updatedAt"] = now_iso()
        return self.get_config(principal, building_id)

    async def list_spaces(
        self, principal: Principal, building_id: str, include_archived: bool
    ) -> dict[str, Any]:
        self.get_building(principal, building_id)
        async with engine.begin() as connection:
            result = await connection.execute(
                text(
                    """
                    SELECT
                        id,
                        floor_id,
                        floor_name,
                        block_id,
                        space_code,
                        label,
                        area_sqft,
                        kind,
                        archived_at
                    FROM bld_space
                    WHERE saas_tenant_id = :saas_tenant_id
                      AND building_id = :building_id
                    ORDER BY created_at ASC
                    """
                ),
                {
                    "saas_tenant_id": principal.saas_tenant_id,
                    "building_id": building_id,
                },
            )
            rows = result.mappings().all()

        db_items: list[dict[str, Any]] = []
        for row in rows:
            item = {
                "id": str(row["id"]),
                "floorId": str(row["floor_id"]) if row["floor_id"] is not None else None,
                "floorName": row["floor_name"],
                "blockId": row["block_id"],
                "spaceCode": row["space_code"],
                "label": row["label"],
                "areaSqft": float(row["area_sqft"]) if row["area_sqft"] is not None else None,
                "kind": row["kind"],
                "archivedAt": row["archived_at"].isoformat() if row["archived_at"] is not None else None,
            }
            db_items.append(item)

        cache = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {})
        cache.clear()
        for item in db_items:
            cache[item["id"]] = item

        items = db_items
        if not include_archived:
            items = [item for item in items if item.get("archivedAt") is None]
        return {"items": items, "nextCursor": None, "hasMore": False}

    async def create_space(
        self, principal: Principal, building_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_building(principal, building_id)
        if not payload.get("floorId") and not payload.get("floorName"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="floorId or floorName required")
        space_id = str(uuid4())
        item = {"id": space_id, "archivedAt": None, **payload, "created_by": principal.sub}
        self._tenant_bucket(principal, self.spaces).setdefault(building_id, {})[space_id] = item
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO bld_space (
                        id,
                        building_id,
                        saas_tenant_id,
                        floor_id,
                        floor_name,
                        block_id,
                        space_code,
                        label,
                        area_sqft,
                        kind,
                        archived_at,
                        created_at,
                        updated_at
                    ) VALUES (
                        :id,
                        :building_id,
                        :saas_tenant_id,
                        :floor_id,
                        :floor_name,
                        :block_id,
                        :space_code,
                        :label,
                        :area_sqft,
                        :kind,
                        :archived_at,
                        now(),
                        now()
                    )
                    """
                ),
                {
                    "id": space_id,
                    "building_id": building_id,
                    "saas_tenant_id": principal.saas_tenant_id,
                    "floor_id": payload.get("floorId"),
                    "floor_name": payload.get("floorName"),
                    "block_id": payload.get("blockId"),
                    "space_code": payload.get("spaceCode"),
                    "label": payload["label"],
                    "area_sqft": payload.get("areaSqft"),
                    "kind": payload["kind"],
                    "archived_at": None,
                },
            )
        return {"spaceId": space_id}

    async def patch_space(
        self, principal: Principal, building_id: str, space_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        row = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {}).get(space_id)
        if row is None:
            await self.list_spaces(principal, building_id, include_archived=True)
            row = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {}).get(space_id)
            if row is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Space not found")
        row.update({k: v for k, v in payload.items() if v is not None})
        async with engine.begin() as connection:
            set_clauses: list[str] = []
            params: dict[str, Any] = {
                "id": space_id,
                "building_id": building_id,
                "saas_tenant_id": principal.saas_tenant_id,
            }
            key_map = {
                "floorId": "floor_id",
                "floorName": "floor_name",
                "blockId": "block_id",
                "spaceCode": "space_code",
                "label": "label",
                "areaSqft": "area_sqft",
                "kind": "kind",
                "archivedAt": "archived_at",
            }
            for key, value in payload.items():
                if value is None:
                    continue
                column = key_map.get(key)
                if column is None:
                    continue
                set_clauses.append(f"{column} = :{column}")
                params[column] = value
            if not set_clauses:
                return row
            await connection.execute(
                text(
                    f"""
                    UPDATE bld_space
                    SET {", ".join(set_clauses)}, updated_at = now()
                    WHERE id = :id
                      AND building_id = :building_id
                      AND saas_tenant_id = :saas_tenant_id
                    """
                ),
                params,
            )
        return row

    async def delete_space(self, principal: Principal, building_id: str, space_id: str) -> None:
        row = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {}).get(space_id)
        if row is None:
            await self.list_spaces(principal, building_id, include_archived=True)
            row = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {}).get(space_id)
            if row is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Space not found")
        row["archivedAt"] = now_iso()
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    UPDATE bld_space
                    SET archived_at = now(), updated_at = now()
                    WHERE id = :id
                      AND building_id = :building_id
                      AND saas_tenant_id = :saas_tenant_id
                    """
                ),
                {
                    "id": space_id,
                    "building_id": building_id,
                    "saas_tenant_id": principal.saas_tenant_id,
                },
            )

    async def bulk_upsert_spaces(
        self, principal: Principal, building_id: str, items: list[dict[str, Any]]
    ) -> dict[str, Any]:
        bucket = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {})
        seen_natural: set[tuple[str, str, str]] = set()
        out_ids: list[str] = []
        for item in items:
            natural = (
                str(item.get("spaceCode")),
                str(item.get("blockId")),
                str(item.get("floorName")),
            )
            if natural in seen_natural:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Bulk identity clash")
            seen_natural.add(natural)

            candidate_id = item.get("id")
            if candidate_id and candidate_id in bucket:
                bucket[candidate_id].update({k: v for k, v in item.items() if v is not None})
                out_ids.append(candidate_id)
                await self.patch_space(principal, building_id, candidate_id, item)
            else:
                space_id = str(uuid4())
                label = item.get("label")
                kind = item.get("kind")
                if not label or not kind:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="label and kind are required",
                    )
                row = {
                    "id": space_id,
                    "archivedAt": None,
                    "floorId": item.get("floorId"),
                    "floorName": item.get("floorName"),
                    "blockId": item.get("blockId"),
                    "spaceCode": item.get("spaceCode"),
                    "label": label,
                    "areaSqft": item.get("areaSqft"),
                    "kind": kind,
                }
                bucket[space_id] = row
                out_ids.append(space_id)
                async with engine.begin() as connection:
                    await connection.execute(
                        text(
                            """
                            INSERT INTO bld_space (
                                id,
                                building_id,
                                saas_tenant_id,
                                floor_id,
                                floor_name,
                                block_id,
                                space_code,
                                label,
                                area_sqft,
                                kind,
                                archived_at,
                                created_at,
                                updated_at
                            ) VALUES (
                                :id,
                                :building_id,
                                :saas_tenant_id,
                                :floor_id,
                                :floor_name,
                                :block_id,
                                :space_code,
                                :label,
                                :area_sqft,
                                :kind,
                                :archived_at,
                                now(),
                                now()
                            )
                            """
                        ),
                        {
                            "id": space_id,
                            "building_id": building_id,
                            "saas_tenant_id": principal.saas_tenant_id,
                            "floor_id": row.get("floorId"),
                            "floor_name": row.get("floorName"),
                            "block_id": row.get("blockId"),
                            "space_code": row.get("spaceCode"),
                            "label": row["label"],
                            "area_sqft": row.get("areaSqft"),
                            "kind": row["kind"],
                            "archived_at": None,
                        },
                    )
        return {"upsertedCount": len(out_ids), "spaceIds": out_ids}

    def get_setup_draft(self, principal: Principal, building_id: str) -> dict[str, Any]:
        draft = self._tenant_bucket(principal, self.setup_drafts).get(building_id)
        return {"draft": draft}

    def put_setup_draft(self, principal: Principal, building_id: str, draft: dict[str, Any]) -> dict[str, Any]:
        if draft.get("buildingId") != building_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body buildingId mismatch")
        self._tenant_bucket(principal, self.setup_drafts)[building_id] = draft
        return {"draft": draft}

    def delete_setup_draft(self, principal: Principal, building_id: str) -> None:
        self._tenant_bucket(principal, self.setup_drafts).pop(building_id, None)

    def list_tenants(self, principal: Principal, building_id: str) -> dict[str, Any]:
        items = list(self._tenant_bucket(principal, self.tenants).setdefault(building_id, {}).values())
        summaries = [
            {
                "id": item["id"],
                "legalName": item["legalName"],
                "onboardingState": item["onboardingState"],
                "primaryContactEmail": item.get("primaryContactEmail"),
            }
            for item in items
        ]
        return {"items": summaries, "nextCursor": None, "hasMore": False}

    def create_tenant(self, principal: Principal, building_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        spaces = self._tenant_bucket(principal, self.spaces).setdefault(building_id, {})
        for space_id in payload["requestedSpaceIds"]:
            if space_id not in spaces:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Space out of scope")
        tenant_id = str(uuid4())
        row = {
            "id": tenant_id,
            "buildingId": building_id,
            "legalName": payload["legalName"],
            "primaryContactEmail": payload.get("primaryContactEmail"),
            "requestedSpaceIds": payload["requestedSpaceIds"],
            "spaceAllocations": [],
            "onboardingState": "DRAFT",
            "version": 0,
        }
        self._tenant_bucket(principal, self.tenants).setdefault(building_id, {})[tenant_id] = row
        self.tenant_by_id[tenant_id] = (principal.saas_tenant_id, building_id)
        return {"tenantId": tenant_id, "onboardingState": "DRAFT"}

    def _get_tenant(self, principal: Principal, tenant_id: str) -> dict[str, Any]:
        locator = self.tenant_by_id.get(tenant_id)
        if locator is None or locator[0] != principal.saas_tenant_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
        building_id = locator[1]
        tenant = self._tenant_bucket(principal, self.tenants).setdefault(building_id, {}).get(tenant_id)
        if tenant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
        return tenant

    def get_tenant(self, principal: Principal, tenant_id: str) -> dict[str, Any]:
        return self._get_tenant(principal, tenant_id)

    def patch_tenant(self, principal: Principal, tenant_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        tenant = self._get_tenant(principal, tenant_id)
        if payload["expectedVersion"] != tenant["version"]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Stale expectedVersion")
        for key in ("legalName", "primaryContactEmail", "spaceAllocations"):
            value = payload.get(key)
            if value is not None:
                tenant[key] = value
        tenant["version"] += 1
        return tenant

    def transition_tenant(self, principal: Principal, tenant_id: str, command: str) -> dict[str, Any]:
        tenant = self._get_tenant(principal, tenant_id)
        transitions = {
            "DRAFT": {"SUBMIT_FOR_REVIEW": "IN_REVIEW"},
            "IN_REVIEW": {"ACTIVATE": "OPERATIONAL"},
            "OPERATIONAL": {"SUSPEND": "SUSPENDED", "VACATE": "VACATED"},
            "SUSPENDED": {"ACTIVATE": "OPERATIONAL", "VACATE": "VACATED"},
            "VACATED": {},
        }
        next_state = transitions.get(tenant["onboardingState"], {}).get(command)
        if next_state is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Illegal transition")
        tenant["onboardingState"] = next_state
        tenant["version"] += 1
        return {"onboardingState": next_state, "version": tenant["version"]}

    def get_parking_entitlements(
        self, principal: Principal, building_id: str, tenant_id: str | None
    ) -> dict[str, Any]:
        items = list(self._tenant_bucket(principal, self.parking).setdefault(building_id, {}).values())
        if tenant_id:
            items = [item for item in items if item["tenantId"] == tenant_id]
        return {"buildingId": building_id, "items": items}

    def _zone_capacity_map(self, principal: Principal, building_id: str) -> dict[str, int]:
        config = self._tenant_bucket(principal, self.building_configs).get(building_id, {})
        zones = config.get("parkingMasterZones") or []
        return {str(zone["zoneId"]): int(zone.get("totalCapacity", 0)) for zone in zones}

    def _parking_mutate(
        self,
        principal: Principal,
        building_id: str,
        tenant_id: str,
        expected_version: int,
        zone_id: str,
        delta: int,
    ) -> dict[str, Any]:
        caps = self._zone_capacity_map(principal, building_id)
        if zone_id not in caps:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown zoneId")
        bucket = self._tenant_bucket(principal, self.parking).setdefault(building_id, {})
        row = bucket.get(tenant_id)
        if row is None:
            if expected_version != 0:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Stale expectedVersion")
            row = {"tenantId": tenant_id, "allocatedSlots": 0, "breakdown": [], "version": 0}
            bucket[tenant_id] = row
        if expected_version != row["version"]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Stale expectedVersion")

        current_per_zone = {item["zoneId"]: int(item["slots"]) for item in row["breakdown"]}
        current_per_zone[zone_id] = current_per_zone.get(zone_id, 0) + delta
        if current_per_zone[zone_id] < 0:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Release exceeds allocation")

        total_for_zone = 0
        for tenant_row in bucket.values():
            tenant_breakdown = {b["zoneId"]: int(b["slots"]) for b in tenant_row["breakdown"]}
            if tenant_row["tenantId"] == tenant_id:
                total_for_zone += current_per_zone.get(zone_id, 0)
            else:
                total_for_zone += tenant_breakdown.get(zone_id, 0)
        if total_for_zone > caps[zone_id]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Parking over capacity")

        row["breakdown"] = [
            {"zoneId": zid, "slots": slots} for zid, slots in current_per_zone.items() if slots > 0
        ]
        row["allocatedSlots"] = sum(item["slots"] for item in row["breakdown"])
        row["version"] += 1
        return self.get_parking_entitlements(principal, building_id, tenant_id=None)

    def parking_allocate(
        self,
        principal: Principal,
        building_id: str,
        tenant_id: str,
        expected_version: int,
        zone_id: str,
        delta_slots: int,
    ) -> dict[str, Any]:
        return self._parking_mutate(
            principal=principal,
            building_id=building_id,
            tenant_id=tenant_id,
            expected_version=expected_version,
            zone_id=zone_id,
            delta=delta_slots,
        )

    def parking_release(
        self,
        principal: Principal,
        building_id: str,
        tenant_id: str,
        expected_version: int,
        zone_id: str,
        release_slots: int,
    ) -> dict[str, Any]:
        return self._parking_mutate(
            principal=principal,
            building_id=building_id,
            tenant_id=tenant_id,
            expected_version=expected_version,
            zone_id=zone_id,
            delta=-release_slots,
        )


service = BuildingIndexService()
