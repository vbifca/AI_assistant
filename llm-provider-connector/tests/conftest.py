import asyncio

import pytest
from pydantic import SecretStr

from llm_provider_connector.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(deepseek_api_key=SecretStr("test-key"), deepseek_max_retries=2)


@pytest.fixture(autouse=True)
def no_backoff_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

