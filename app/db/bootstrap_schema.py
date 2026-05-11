from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings


def _split_sql_statements(sql_script: str) -> list[str]:
    filtered_lines: list[str] = []
    for line in sql_script.splitlines():
        if line.strip().startswith("--"):
            continue
        filtered_lines.append(line)
    normalized_script = "\n".join(filtered_lines)
    statements = [
        stmt.strip()
        for stmt in normalized_script.split(";")
        if stmt and stmt.strip()
    ]
    cleaned: list[str] = []
    for statement in statements:
        normalized = re.sub(r"\s+", " ", statement).strip().upper()
        if normalized in {"BEGIN", "COMMIT"}:
            continue
        cleaned.append(statement)
    return cleaned


async def create_database_if_missing() -> None:
    settings = get_settings()
    admin_engine = create_async_engine(
        settings.admin_database_url,
        future=True,
        pool_pre_ping=True,
        isolation_level="AUTOCOMMIT",
    )
    try:
        async with admin_engine.connect() as connection:
            exists_query = text("SELECT 1 FROM pg_database WHERE datname = :database_name")
            result = await connection.execute(exists_query, {"database_name": settings.database_name})
            if result.scalar_one_or_none() is None:
                await connection.exec_driver_sql(f'CREATE DATABASE "{settings.database_name}"')
    finally:
        await admin_engine.dispose()


async def apply_building_index_schema() -> None:
    settings = get_settings()
    sql_file = Path("001_building_index_schema.sql")
    sql_script = sql_file.read_text(encoding="utf-8")
    statements = _split_sql_statements(sql_script)

    target_engine = create_async_engine(settings.database_url, future=True, pool_pre_ping=True)
    try:
        async with target_engine.begin() as connection:
            for index, statement in enumerate(statements):
                statement_value = statement.strip() if isinstance(statement, str) else statement
                if not statement_value:
                    continue
                try:
                    await connection.exec_driver_sql(statement_value)
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(
                        f"Failed SQL statement #{index}: {statement_value[:200]}"
                    ) from exc
    finally:
        await target_engine.dispose()
