from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://portal:changeme@db:5432/portal"
    alembic_database_url: str = "postgresql+psycopg2://portal:changeme@db:5432/portal"
    secret_key: str = "change-me-please-use-a-long-random-string"
    portal_api_key: str = ""

    # Bootstrap fallbacks — overridden by values stored in DB once the app is configured
    jc_api_key: str = ""
    snipeit_base_url: str = ""
    snipeit_api_key: str = ""
    snipeit_jc_field_id: int = 0

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    return Settings()
