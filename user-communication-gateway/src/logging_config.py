import json
import logging
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from src.config import Settings


class JsonFormatter(logging.Formatter):
    _standard_fields = frozenset(vars(logging.LogRecord("", 0, "", 0, "", (), None)))

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in self._standard_fields and key not in {"message", "asctime"}:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class LokiHandler(logging.Handler):
    def __init__(self, url: str, timeout_seconds: float, labels: dict[str, str]) -> None:
        super().__init__()
        self.url = url.rstrip("/") + "/loki/api/v1/push"
        self.timeout_seconds = timeout_seconds
        self.labels = labels

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
            payload = {
                "streams": [
                    {
                        "stream": self.labels | {"level": record.levelname.lower()},
                        "values": [[str(time.time_ns()), line]],
                    }
                ]
            }
            data = json.dumps(payload).encode("utf-8")
            request = urllib.request.Request(
                self.url,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=self.timeout_seconds):
                return
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            self.handleError(record)


def configure_logging(settings: Settings) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(settings.log_level.upper())
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    formatter = JsonFormatter()

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    root.addHandler(stdout_handler)

    if settings.loki_url:
        loki_handler = LokiHandler(
            settings.loki_url,
            settings.loki_timeout_seconds,
            labels={
                "service": settings.service_name,
                "environment": settings.environment,
            },
        )
        loki_handler.setFormatter(formatter)
        root.addHandler(loki_handler)
