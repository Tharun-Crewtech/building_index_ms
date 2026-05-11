from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings


def _split_sql_statements_dollar_aware(sql_script: str) -> list[str]:
    """
    Split SQL script on semicolons, but do NOT split inside dollar-quoted blocks ($$...$$).
    This is required for CREATE FUNCTION ... $$ ... $$ bodies.
    """
    statements: list[str] = []
    buff: list[str] = []
    i = 0
    in_dollar = False
    while i < len(sql_script):
        ch = sql_script[i]
        # Toggle on $$ markers (good enough for our migration files)
        if ch == "$" and i + 1 < len(sql_script) and sql_script[i + 1] == "$":
            in_dollar = not in_dollar
            buff.append("$$")
            i += 2
            continue
        if ch == ";" and not in_dollar:
            stmt = "".join(buff).strip()
            if stmt and stmt.upper() not in {"BEGIN", "COMMIT"}:
                statements.append(stmt)
            buff.clear()
            i += 1
            continue
        buff.append(ch)
        i += 1

    tail = "".join(buff).strip()
    if tail and tail.upper() not in {"BEGIN", "COMMIT"}:
        statements.append(tail)
    return statements


async def main() -> None:
    settings = get_settings()
    sql_file = Path("002_building_login_migration.sql")
    sql_script = sql_file.read_text(encoding="utf-8")
    statements = _split_sql_statements_dollar_aware(sql_script)

    engine = create_async_engine(settings.database_url, future=True, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            for statement in statements:
                await connection.exec_driver_sql(statement)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

