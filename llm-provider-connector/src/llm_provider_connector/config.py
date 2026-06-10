from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


TaskLevel = Literal["fast", "balanced", "powerful"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LPC_", env_file=".env", extra="ignore")

    service_name: str = "llm-provider-connector"
    environment: str = "local"
    log_level: str = "INFO"

    deepseek_api_key: SecretStr | None = Field(default=None)
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_timeout_seconds: float = 30.0
    deepseek_max_retries: int = 2

    model_fast: str = "deepseek-chat"
    model_balanced: str = "deepseek-chat"
    model_powerful: str = "deepseek-reasoner"

    max_messages: int = 64
    max_message_chars: int = 20000

    metrics_enabled: bool = True

    def model_for_level(self, level: TaskLevel) -> str:
        return {
            "fast": self.model_fast,
            "balanced": self.model_balanced,
            "powerful": self.model_powerful,
        }[level]


@lru_cache
def get_settings() -> Settings:
    return Settings()
