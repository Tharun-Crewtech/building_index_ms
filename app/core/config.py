from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Building Index Module #1 API"
    app_version: str = "1.1.0"
    database_url: str = "postgresql+asyncpg://systemuser:123456@localhost:5432/Building_Index"
    admin_database_url: str = "postgresql+asyncpg://systemuser:123456@localhost:5432/Building_Index"
    database_name: str = "Building_Index"
    jwt_secret_key: str = "Crew@1234"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    uvicorn_host: str = "0.0.0.0"
    uvicorn_port: int = 8000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
