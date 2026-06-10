from llm_provider_connector.logging import redact


def test_redacts_sensitive_payload_fields() -> None:
    value = {
        "provider": "deepseek",
        "messages": [{"role": "user", "content": "secret prompt"}],
        "usage": {"total_tokens": 10},
        "nested": {"tool_arguments": {"token": "secret"}},
    }

    assert redact(value) == {
        "provider": "deepseek",
        "messages": "[REDACTED]",
        "usage": {"total_tokens": 10},
        "nested": {"tool_arguments": "[REDACTED]"},
    }

