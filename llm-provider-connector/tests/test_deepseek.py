import httpx
import pytest

from llm_provider_connector.config import Settings
from llm_provider_connector.models import ChatMessage, ChatRequest
from llm_provider_connector.providers.deepseek import DeepSeekClient, ProviderError


@pytest.mark.asyncio
async def test_retries_retryable_status(settings) -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, json={"error": "temporary"})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://api.deepseek.com")
    provider = DeepSeekClient(settings, http_client=client)

    response = await provider.chat(
        ChatRequest(messages=[ChatMessage(role="user", content="hello")]),
        model="deepseek-chat",
        request_id="req-1",
    )

    assert calls == 2
    assert response.content == "ok"
    assert response.usage.total_tokens == 2


@pytest.mark.asyncio
async def test_does_not_retry_non_retryable_status(settings) -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": "bad request"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://api.deepseek.com")
    provider = DeepSeekClient(settings, http_client=client)

    with pytest.raises(ProviderError):
        await provider.chat(
            ChatRequest(messages=[ChatMessage(role="user", content="hello")]),
            model="deepseek-chat",
            request_id="req-1",
        )

    assert calls == 1


@pytest.mark.asyncio
async def test_strips_api_key_whitespace_in_authorization_header() -> None:
    captured_authorization = None

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_authorization
        captured_authorization = request.headers["Authorization"]
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    settings = Settings(deepseek_api_key="sk-test-with-newline\n")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://api.deepseek.com")
    provider = DeepSeekClient(settings, http_client=client)

    response = await provider.chat(
        ChatRequest(messages=[ChatMessage(role="user", content="hello")]),
        model="deepseek-chat",
        request_id="req-1",
    )

    assert response.content == "ok"
    assert captured_authorization == "Bearer sk-test-with-newline"
