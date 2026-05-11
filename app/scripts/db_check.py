from __future__ import annotations

import asyncio

from sqlalchemy import text

from app.db.session import engine


async def main() -> None:
    async with engine.begin() as connection:
        tz_result = await connection.execute(text("SHOW TIME ZONE"))
        print("db session timezone:", tz_result.scalar_one())

        cols_result = await connection.execute(
            text(
                """
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'bld_building'
                ORDER BY ordinal_position
                """
            )
        )
        cols = cols_result.fetchall()
        print("bld_building columns:", len(cols))
        for name, dtype, nullable in cols:
            print(f"- {name}: {dtype} nullable={nullable}")

        user_result = await connection.execute(text("SELECT to_regclass('public.app_user')"))
        print("app_user table:", user_result.scalar_one())

        trig_result = await connection.execute(
            text(
                """
                SELECT tgname
                FROM pg_trigger
                WHERE tgrelid = 'bld_building'::regclass
                  AND NOT tgisinternal
                ORDER BY tgname
                """
            )
        )
        print("bld_building triggers:", [row[0] for row in trig_result.fetchall()])


if __name__ == "__main__":
    asyncio.run(main())

