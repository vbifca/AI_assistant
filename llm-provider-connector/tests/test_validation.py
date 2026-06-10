import pytest
from fastapi import HTTPException
from pydantic import SecretStr, ValidationError

from llm_provider_connector.app import _validate_payload_size
from llm_provider_connector.config import Settings
from llm_provider_connector.models import ChatMessage, ChatRequest


def test_rejects_blank_model_override() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(messages=[ChatMessage(role="user", content="hello")], model=" ")


def test_rejects_too_many_messages() -> None:
    request = ChatRequest(
        messages=[
            ChatMessage(role="user", content=str(index))
            for index in range(3)
        ]
    )
    settings = Settings(deepseek_api_key=SecretStr("test-key"), max_messages=2)

    with pytest.raises(HTTPException) as exc:
        _validate_payload_size(request, settings)

    assert exc.value.status_code == 422


def test_rejects_message_content_over_limit() -> None:
    request = ChatRequest(messages=[ChatMessage(role="user", content="abcd")])
    settings = Settings(deepseek_api_key=SecretStr("test-key"), max_message_chars=3)

    with pytest.raises(HTTPException) as exc:
        _validate_payload_size(request, settings)

    assert exc.value.status_code == 422

