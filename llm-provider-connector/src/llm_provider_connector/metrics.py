from prometheus_client import Counter, Histogram, generate_latest
from prometheus_client.core import REGISTRY


REQUEST_COUNT = Counter(
    "llm_provider_connector_requests_total",
    "Total LLM requests by provider, model, and status.",
    ["provider", "model", "status"],
)
REQUEST_LATENCY = Histogram(
    "llm_provider_connector_request_seconds",
    "LLM request latency by provider and model.",
    ["provider", "model"],
)


def metrics_response() -> bytes:
    return generate_latest(REGISTRY)

