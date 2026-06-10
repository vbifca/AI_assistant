import logging

from memory_service.logging import JsonFormatter


def test_logging_redacts_sensitive_fields() -> None:
    formatter = JsonFormatter()
    record = logging.makeLogRecord(
        {
            "levelname": "INFO",
            "levelno": logging.INFO,
            "msg": "memory_saved",
            "args": (),
            "content": "secret text",
            "arguments": {"raw": "secret"},
            "request_id": "req-1",
        }
    )
    output = formatter.format(record)
    assert "secret text" not in output
    assert '"[REDACTED]"' in output

