"""Log each API request outcome to logs/app.log (success vs HTTP error status)."""

from __future__ import annotations

import time
from typing import Callable

from starlette.requests import Request
from starlette.responses import Response

from app.utils.app_logger import log_error, log_success


async def api_request_logging_middleware(
    request: Request, call_next: Callable[[Request], Response]
) -> Response:
    path = request.url.path
    if not path.startswith("/api"):
        return await call_next(request)

    method = request.method
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 1)
    status_code = response.status_code

    extra = {
        "method": method,
        "path": path,
        "status_code": status_code,
        "duration_ms": duration_ms,
    }

    if status_code >= 500:
        log_error("API request failed (server)", extra=extra)
    elif status_code >= 400:
        log_error("API request failed (client)", extra=extra)
    else:
        log_success("API request completed", extra=extra)

    return response
