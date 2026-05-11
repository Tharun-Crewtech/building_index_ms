from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.controllers.building_index_controller import router as building_index_router
from app.core.config import get_settings
from app.core.logging_config import setup_logging
from app.db.session import verify_database_connection
from app.middleware.api_request_logging import api_request_logging_middleware
from app.utils.app_logger import log_error


settings = get_settings()
setup_logging()
app = FastAPI(title=settings.app_name, version=settings.app_version)

app.middleware("http")(api_request_logging_middleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://192.168.0.101:5173",
        "http://192.168.0.104:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(building_index_router)


@app.on_event("startup")
async def on_startup() -> None:
    await verify_database_connection()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    status_code = getattr(exc, "status_code", 500)
    detail = getattr(exc, "detail", str(exc))
    log_error(
        "Unhandled exception",
        request_id=request.headers.get("X-Request-ID"),
        extra={"status_code": status_code, "detail": str(detail)},
        exc=exc,
    )
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "error",
            "data": {},
            "message": str(detail),
        },
    )
