from __future__ import annotations

import asyncio

from app.db.bootstrap_schema import apply_building_index_schema, create_database_if_missing


async def main() -> None:
    await create_database_if_missing()
    await apply_building_index_schema()


if __name__ == "__main__":
    asyncio.run(main())
