import json
import logging
import sys
from collections.abc import Mapping
from typing import Any


SENSITIVE_FIELDS = {
    "prompt",
    "prompts",
    "completion",
    "completions",
    "messages",
    "content",
    "tool_calls",
    "tool_arguments",
    "input",
    "embedding",
    "embeddings",
    "raw_response",
    "api_key",
    "authorization",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key.startswith("_") or key in _STANDARD_LOG_RECORD_FIELDS:
                continue
            payload[key] = "[REDACTED]" if str(key).lower() in SENSITIVE_FIELDS else redact(value)
        if record.exc_info:
            payload["error_class"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, default=str)


def redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: "[REDACTED]" if str(key).lower() in SENSITIVE_FIELDS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        named_logger = logging.getLogger(logger_name)
        named_logger.handlers.clear()
        named_logger.propagate = True
        named_logger.setLevel(level.upper())


_STANDARD_LOG_RECORD_FIELDS = set(logging.makeLogRecord({}).__dict__)
