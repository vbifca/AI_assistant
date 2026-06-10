import asyncio
import logging
from typing import Any

import httpx

from llm_provider_connector.config import Settings
from llm_provider_connector.models import ChatRequest, ChatResponse, Usage
from llm_provider_connector.providers.base import ProviderClient


logger = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class DeepSeekClient(ProviderClient):
    provider = "deepseek"

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None):
        if settings.deepseek_api_key is None:
            raise ValueError("LPC_DEEPSEEK_API_KEY is required")
        self._settings = settings
        self._owned_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            base_url=settings.deepseek_base_url.rstrip("/"),
            timeout=httpx.Timeout(settings.deepseek_timeout_seconds),
        )

    async def aclose(self) -> None:
        if self._owned_client:
            await self._client.aclose()

    async def chat(self, request: ChatRequest, model: str, request_id: str) -> ChatResponse:
        payload = {
            "model": model,
            "messages": [message.model_dump() for message in request.messages],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens

        response = await self._post_with_retries(payload, request_id, model)
        return _parse_response(response, model=model, request_id=request_id)

    async def _post_with_retries(
        self, payload: dict[str, Any], request_id: str, model: str
    ) -> dict[str, Any]:
        api_key = self._settings.deepseek_api_key.get_secret_value().strip()
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        attempt = 0
        while True:
            try:
                response = await self._client.post(
                    "/chat/completions",
                    headers=headers,
                    json=payload,
                )
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.ConnectTimeout) as exc:
                if attempt >= self._settings.deepseek_max_retries:
                    raise ProviderError("provider request failed") from exc
                await _backoff(attempt)
                attempt += 1
                continue

            if response.status_code in {429, 500, 502, 503, 504}:
                if attempt < self._settings.deepseek_max_retries:
                    await _backoff(attempt)
                    attempt += 1
                    continue
            if response.is_error:
                raise ProviderError("provider returned an error", status_code=response.status_code)

            logger.info(
                "provider_request_completed",
                extra={
                    "provider": self.provider,
                    "model": model,
                    "request_id": request_id,
                    "status_code": response.status_code,
                    "retry_count": attempt,
                },
            )
            return response.json()


async def _backoff(attempt: int) -> None:
    await asyncio.sleep(min(0.25 * (2**attempt), 2.0))


def _parse_response(raw: dict[str, Any], model: str, request_id: str) -> ChatResponse:
    try:
        choice = raw["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError("provider response shape is invalid") from exc

    usage = raw.get("usage") or {}
    return ChatResponse(
        provider="deepseek",
        model=model,
        request_id=request_id,
        content=content,
        usage=Usage(
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
        ),
    )
