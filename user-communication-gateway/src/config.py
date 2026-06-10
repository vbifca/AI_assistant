import os
from dataclasses import dataclass


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _int_set_env(name: str) -> frozenset[int]:
    value = os.getenv(name, "")
    if not value.strip():
        return frozenset()
    return frozenset(int(item.strip()) for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    service_name: str = os.getenv("SERVICE_NAME", "user-communication-gateway")
    environment: str = os.getenv("ENVIRONMENT", "local")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    telegram_bot_token: str | None = os.getenv("TELEGRAM_BOT_TOKEN")
    telegram_allowed_chat_ids: frozenset[int] = _int_set_env("TELEGRAM_ALLOWED_CHAT_IDS")
    telegram_polling_enabled: bool = _bool_env("TELEGRAM_POLLING_ENABLED", True)
    assistant_orchestrator_url: str | None = os.getenv("ASSISTANT_ORCHESTRATOR_URL")
    assistant_orchestrator_timeout_seconds: float = float(os.getenv("ASSISTANT_ORCHESTRATOR_TIMEOUT_SECONDS", "10.0"))
    loki_url: str | None = os.getenv("LOKI_URL")
    loki_timeout_seconds: float = float(os.getenv("LOKI_TIMEOUT_SECONDS", "2.0"))


settings = Settings()
