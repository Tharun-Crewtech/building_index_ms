"""From repo root: python -m app  (listens on all interfaces — see Settings.uvicorn_host)."""

from __future__ import annotations

import sys

import uvicorn

from app.core.config import get_settings

if __name__ == "__main__":
    settings = get_settings()
    print(
        "Starting API — open http://127.0.0.1:8000/docs locally, "
        "or http://<this-PC-IPv4>:8000/docs from your LAN.",
        file=sys.stderr,
    )
    uvicorn.run(
        "app.main:app",
        host=settings.uvicorn_host,
        port=settings.uvicorn_port,
        reload=True,
    )
