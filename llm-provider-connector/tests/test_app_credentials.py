from fastapi.testclient import TestClient

from llm_provider_connector.app import create_app
from llm_provider_connector.config import get_settings


def test_service_starts_without_provider_credentials(monkeypatch) -> None:
    monkeypatch.delenv("LPC_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        health = client.get("/healthz")
        ready = client.get("/readyz")
        config = client.get("/configz")
        chat = client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "hello"}]},
        )

    assert health.status_code == 200
    assert ready.status_code == 200
    assert config.json() == {"provider": "deepseek", "provider_credentials": "missing"}
    assert chat.status_code == 503
    assert set(chat.json()) == {"error", "request_id"}


def test_missing_credentials_log_redacts_request_payload(monkeypatch, capsys) -> None:
    monkeypatch.delenv("LPC_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"x-request-id": "req-from-header"},
            json={"messages": [{"role": "user", "content": "do not log this prompt"}]},
        )

    logs = capsys.readouterr().out
    assert response.status_code == 503
    assert response.json() == {
        "error": "provider credentials are not configured",
        "request_id": "req-from-header",
    }
    assert "provider_credentials_missing" in logs
    assert "req-from-header" in logs
    assert "do not log this prompt" not in logs


def test_missing_credentials_request_is_counted_in_metrics(monkeypatch) -> None:
    monkeypatch.delenv("LPC_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"x-request-id": "metrics-missing-credentials"},
            json={"messages": [{"role": "user", "content": "metrics prompt"}], "task_level": "fast"},
        )
        metrics = client.get("/metrics").text

    assert response.status_code == 503
    assert (
        'llm_provider_connector_requests_total{model="deepseek-chat",'
        'provider="deepseek",status="credentials_missing"}'
    ) in metrics


def test_validation_error_does_not_echo_sensitive_payload(monkeypatch, capsys) -> None:
    monkeypatch.delenv("LPC_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"x-request-id": "validation-redaction-1"},
            json={
                "messages": [
                    {"role": "user", "content": "validation should not echo this prompt"}
                ],
                "temperature": 99,
            },
        )

    body = response.text
    logs = capsys.readouterr().out
    assert response.status_code == 422
    assert response.json() == {
        "error": "request validation failed",
        "request_id": "validation-redaction-1",
    }
    assert "validation should not echo this prompt" not in body
    assert "validation should not echo this prompt" not in logs
    assert "request_validation_failed" in logs
