from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Any

import jwt
from fastapi import HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings


bearer_scheme = HTTPBearer(auto_error=False)
DEBUG_LOG_PATH = "debug-bd39a6.log"
settings = get_settings()


def _debug_log(hypothesis_id: str, location: str, message: str, data: dict[str, Any]) -> None:
    payload = {
        "sessionId": "bd39a6",
        "runId": "initial",
        "hypothesisId": hypothesis_id,
        "location": location,
        "message": message,
        "data": data,
        "timestamp": int(datetime.now(tz=timezone.utc).timestamp() * 1000),
    }
    with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(payload) + "\n")


@dataclass
class Principal:
    sub: str
    saas_tenant_id: str
    feature_grants: dict[str, set[str]] = field(default_factory=dict)
    building_scopes: set[str] = field(default_factory=set)


def _decode_jwt_payload_unsafe(token: str) -> dict[str, Any]:
    # region agent log
    _debug_log(
        "H1",
        "app/core/security.py:_decode_jwt_payload_unsafe",
        "token structure check",
        {"token_length": len(token), "dot_count": token.count(".")},
    )
    # endregion
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid JWT format")
    payload_part = parts[1]
    padding = "=" * (-len(payload_part) % 4)
    raw = base64.urlsafe_b64decode(payload_part + padding)
    return json.loads(raw.decode("utf-8"))


def create_access_token(
    *,
    sub: str,
    saas_tenant_id: str,
    feature_grants: list[dict[str, Any]],
    building_scopes: list[dict[str, Any]],
) -> str:
    expires_at = datetime.now(tz=timezone.utc).timestamp() + (settings.jwt_expire_minutes * 60)
    claims = {
        "sub": sub,
        "saas_tenant_id": saas_tenant_id,
        "feature_grants": feature_grants,
        "building_scopes": building_scopes,
        "exp": int(expires_at),
    }
    # region agent log
    _debug_log(
        "H5",
        "app/core/security.py:create_access_token",
        "issuing jwt token",
        {"sub_present": bool(sub), "tenant_present": bool(saas_tenant_id), "exp": int(expires_at)},
    )
    # endregion
    return jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def _decode_and_verify_token(token: str) -> dict[str, Any]:
    # region agent log
    _debug_log(
        "H6",
        "app/core/security.py:_decode_and_verify_token",
        "verifying jwt token",
        {"algorithm": settings.jwt_algorithm},
    )
    # endregion
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )


def resolve_principal_from_credentials(
    credentials: HTTPAuthorizationCredentials | None,
) -> Principal:
    # region agent log
    _debug_log(
        "H2",
        "app/core/security.py:resolve_principal_from_credentials",
        "credentials received",
        {"has_credentials": credentials is not None, "scheme": getattr(credentials, "scheme", None)},
    )
    # endregion
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )

    token = credentials.credentials
    try:
        payload = _decode_and_verify_token(token)
    except Exception as exc:  # noqa: BLE001
        # region agent log
        _debug_log(
            "H3",
            "app/core/security.py:resolve_principal_from_credentials",
            "token decode failed",
            {"error_type": type(exc).__name__, "error_message": str(exc)},
        )
        # endregion
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        ) from exc

    sub = str(payload.get("sub") or "")
    saas_tenant_id = str(payload.get("saas_tenant_id") or payload.get("tid") or "")
    # region agent log
    _debug_log(
        "H4",
        "app/core/security.py:resolve_principal_from_credentials",
        "claims extracted",
        {"has_sub": bool(sub), "has_saas_tenant_id": bool(saas_tenant_id), "claim_keys": sorted(payload.keys())},
    )
    # endregion
    if not sub or not saas_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing required claims",
        )

    feature_grants_raw = payload.get("feature_grants") or []
    feature_grants: dict[str, set[str]] = {}
    for grant in feature_grants_raw:
        feature = grant.get("feature")
        actions = grant.get("actions") or []
        if isinstance(feature, str) and feature:
            feature_grants[feature] = {str(action) for action in actions}

    building_scopes_raw = payload.get("building_scopes") or []
    building_scopes = {
        str(scope.get("buildingId"))
        for scope in building_scopes_raw
        if isinstance(scope, dict) and scope.get("buildingId")
    }

    return Principal(
        sub=sub,
        saas_tenant_id=saas_tenant_id,
        feature_grants=feature_grants,
        building_scopes=building_scopes,
    )
