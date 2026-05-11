from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any


LOGGER_NAME = "building_index_app"
# Always write under project root (app/utils -> .. -> .. is repo root), not process cwd.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
LOG_FILE_PATH = _PROJECT_ROOT / "logs" / "app.log"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 5


def _ist_converter(_: float) -> tuple[int, ...]:
    return datetime.now(tz=IST).timetuple()


def setup_app_logger() -> logging.Logger:
    """
    Configure a reusable application logger.
    - Creates logs/app.log automatically
    - Appends logs by default
    - Rotates when max size is reached
    """
    LOG_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(LOGGER_NAME)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    formatter.converter = _ist_converter

    file_handler = RotatingFileHandler(
        filename=LOG_FILE_PATH,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def _build_message(
    message: str,
    request_id: str | None = None,
    user_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    parts = [message]
    if request_id:
        parts.append(f"request_id={request_id}")
    if user_id:
        parts.append(f"user_id={user_id}")
    if extra:
        extras = ", ".join(f"{key}={value}" for key, value in extra.items())
        parts.append(f"extra={{{extras}}}")
    return " | ".join(parts)


def log_success(
    message: str,
    request_id: str | None = None,
    user_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    try:
        logger = setup_app_logger()
        logger.info(_build_message(message, request_id=request_id, user_id=user_id, extra=extra))
    except Exception:
        # Logging should never crash the app.
        pass


def log_error(
    message: str,
    request_id: str | None = None,
    user_id: str | None = None,
    extra: dict[str, Any] | None = None,
    exc: Exception | None = None,
) -> None:
    try:
        logger = setup_app_logger()
        msg = _build_message(message, request_id=request_id, user_id=user_id, extra=extra)
        if exc is None:
            logger.error(msg)
        else:
            logger.error(msg, exc_info=(type(exc), exc, exc.__traceback__))
    except Exception:
        # Logging should never crash the app.
        pass


# Compatibility wrappers requested by API design docs/user requirement.
def logSuccess(
    message: str,
    request_id: str | None = None,
    user_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    log_success(message, request_id=request_id, user_id=user_id, extra=extra)


def logError(
    message: str,
    request_id: str | None = None,
    user_id: str | None = None,
    extra: dict[str, Any] | None = None,
    exc: Exception | None = None,
) -> None:
    log_error(message, request_id=request_id, user_id=user_id, extra=extra, exc=exc)

