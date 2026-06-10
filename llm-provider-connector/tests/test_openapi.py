from fastapi.testclient import TestClient

from llm_provider_connector.app import create_app
from llm_provider_connector.config import get_settings


def test_openapi_documents_chat_request_and_error_shapes(monkeypatch) -> None:
    monkeypatch.delenv("LPC_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        schema = client.get("/openapi.json").json()

    chat = schema["paths"]["/v1/chat/completions"]["post"]
    assert "never logs message content" in chat["description"]
    assert chat["responses"]["422"]["description"] == "Request validation failed without echoing input."
    assert chat["responses"]["503"]["description"] == "Provider credentials are not configured."

    schemas = schema["components"]["schemas"]
    assert schemas["ChatRequest"]["example"]["task_level"] == "balanced"
    assert schemas["ChatResponse"]["example"]["provider"] == "deepseek"
    assert set(schemas["ErrorResponse"]["example"]) == {"error", "request_id"}
