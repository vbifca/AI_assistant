from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MEMORY_SERVICE_", env_file=".env", extra="ignore")

    service_name: str = "memory-service"
    environment: str = "local"
    log_level: str = "INFO"

    database_url: str = Field(default="postgresql+asyncpg://memory_service:memory_service@127.0.0.1:5432/memory_service")
    vector_size: int = 1536
    default_search_limit: int = 5
    message_context_limit: int = 12
    app_name: str = "memory-service"


@lru_cache
def get_settings() -> Settings:
    return Settings()

