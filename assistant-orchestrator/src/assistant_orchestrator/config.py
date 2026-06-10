from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ASSISTANT_ORCHESTRATOR_", env_file=".env", extra="ignore")

    service_name: str = "assistant-orchestrator"
    environment: str = "local"
    log_level: str = "INFO"

    memory_service_url: str = "http://127.0.0.1:8081"
    llm_connector_url: str = "http://127.0.0.1:8082"
    gateway_url: str = "http://127.0.0.1:8083"
    http_timeout_seconds: float = 10.0

    max_action_steps: int = 3
    summary_trigger_messages: int = 6
    context_message_limit: int = 8
    context_memory_limit: int = 5
    context_document_limit: int = 4


@lru_cache
def get_settings() -> Settings:
    return Settings()

