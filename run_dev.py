"""Run the API with host/port from settings (see app.core.config)."""

from __future__ import annotations

import sys

import uvicorn

from app.core.config import get_settings

if __name__ == "__main__":
    settings = get_settings()
    print(
        f"Binding host={settings.uvicorn_host!r} port={settings.uvicorn_port} "
        "(use 0.0.0.0 to allow http://192.168.0.104:8000 from your LAN).",
        file=sys.stderr,
    )
    uvicorn.run(
        "app.main:app",
        host=settings.uvicorn_host,
        port=settings.uvicorn_port,
        reload=True,
    )
