# LLM Provider Connector

> Personal project developed with AI assistance.
> Primary development happens in a private local GitLab instance; this GitHub repository is a backup mirror only.
> CI/CD is intentionally disabled here to avoid accidental GitHub runs and notifications.

Centralized internal microservice for routing application requests to LLM providers. The first provider adapter is DeepSeek.

## API

Run the service and open `/docs` for OpenAPI documentation.

### `POST /v1/chat/completions`

Request payload:

```json
{
  "task_level": "balanced",
  "messages": [
    {"role": "user", "content": "Summarize this incident."}
  ],
  "temperature": 0.2,
  "max_tokens": 1024,
  "request_id": "optional-client-request-id"
}
```

`task_level` selects the model unless `model` is explicitly set:

| Level | Default model |
| --- | --- |
| `fast` | `LPC_MODEL_FAST` |
| `balanced` | `LPC_MODEL_BALANCED` |
| `powerful` | `LPC_MODEL_POWERFUL` |

Response payload:

```json
{
  "provider": "deepseek",
  "model": "deepseek-chat",
  "request_id": "req-123",
  "content": "Response text",
  "usage": {
    "prompt_tokens": 10,
    "completion_tokens": 20,
    "total_tokens": 30
  }
}
```

Error response payload:

```json
{
  "error": "provider credentials are not configured",
  "request_id": "req-123"
}
```

The service treats prompts, completions, tool arguments, embeddings, files, and raw provider responses as sensitive. Logs contain metadata only: provider, model, request id, latency, status, token counts when available, retry count, and error class.
Validation errors return a stable error code and request id without echoing invalid request input.

## Configuration

Environment variables use the `LPC_` prefix:

| Variable | Required | Default |
| --- | --- | --- |
| `LPC_DEEPSEEK_API_KEY` | yes | none |
| `LPC_DEEPSEEK_BASE_URL` | no | `https://api.deepseek.com` |
| `LPC_DEEPSEEK_TIMEOUT_SECONDS` | no | `30` |
| `LPC_DEEPSEEK_MAX_RETRIES` | no | `2` |
| `LPC_MODEL_FAST` | no | `deepseek-chat` |
| `LPC_MODEL_BALANCED` | no | `deepseek-chat` |
| `LPC_MODEL_POWERFUL` | no | `deepseek-reasoner` |
| `LPC_LOG_LEVEL` | no | `INFO` |

Proxy variables can be set through environment or Kubernetes manifests:

```text
HTTP_PROXY
HTTPS_PROXY
NO_PROXY=localhost,127.0.0.1,192.168.0.0/16,.svc,.cluster.local
no_proxy=localhost,127.0.0.1,192.168.0.0/16,.svc,.cluster.local
```

Do not commit `.env` files or real provider credentials.

## Local Run

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
export LPC_DEEPSEEK_API_KEY='<secret>'
PYTHONPATH=src python -m llm_provider_connector
```

Health checks:

```bash
curl --noproxy '*' http://127.0.0.1:8080/healthz
curl --noproxy '*' http://127.0.0.1:8080/readyz
curl --noproxy '*' http://127.0.0.1:8080/configz
```

## Test

```bash
python3 -m compileall src
PYTHONPATH=src pytest -q
```

Unit tests use fakes and `httpx.MockTransport`; they do not call DeepSeek.

## Docker

```bash
docker build -t llm-provider-connector:local .
docker tag llm-provider-connector:local localhost:5000/llm-provider-connector:local
docker push localhost:5000/llm-provider-connector:local
```

Run locally:

```bash
docker run --rm -p 8080:8080 \
  -e LPC_DEEPSEEK_API_KEY='<secret>' \
  llm-provider-connector:local
```

## Kubernetes

Create the provider key as a Kubernetes Secret outside git:

```bash
kubectl create namespace llm-provider-connector --dry-run=client -o yaml | kubectl apply -f -
kubectl -n llm-provider-connector create secret generic llm-provider-connector-secrets \
  --from-literal=deepseek-api-key='<secret>'
```

Deploy:

```bash
kubectl apply -k k8s
kubectl -n llm-provider-connector rollout status deployment/llm-provider-connector
kubectl -n llm-provider-connector get pods,svc
kubectl -n llm-provider-connector logs deployment/llm-provider-connector --tail=100
```

The deployment references `llm-provider-connector-secrets` as optional so the container can start and expose `/healthz`, `/readyz`, `/docs`, and `/metrics` before credentials are added. `/configz` reports whether provider credentials are configured. Chat requests return `503` until `LPC_DEEPSEEK_API_KEY` is configured through the Kubernetes Secret.

## Observability

The service writes JSON logs to stdout. In k3s, configure Grafana Loki or another log collector to scrape pod logs with labels:

```text
service=llm-provider-connector
namespace=llm-provider-connector
app=llm-provider-connector
environment=local-k3s
```

Prometheus metrics are exposed at `/metrics`; Grafana can visualize these metrics after Prometheus scraping is configured.

Useful Grafana Loki queries for the Kubernetes stack:

```logql
{namespace="llm-provider-connector", container="app"}
{namespace="llm-provider-connector", container="app"} |~ "provider_credentials_missing|provider_request_failed|unhandled_request_failed"
{namespace="llm-provider-connector", container="app"} | json | level=~"WARNING|ERROR|CRITICAL"
```

Use `/configz` to distinguish a healthy process from missing provider credentials. Missing credentials are logged as `provider_credentials_missing` with provider, model, request id, status code, and error class; request bodies are not logged.

A ready-to-import Grafana dashboard is stored at `grafana/dashboards/llm-provider-connector-errors.json`. It uses the Kubernetes Loki datasource named `Loki` and shows error report counts, error event logs, and LLM request completion metadata.

## GitLab CI/CD

`.gitlab-ci.yml` contains `test`, `build`, and `deploy` stages. Configure the local GitLab runner with Docker build access and Kubernetes access to this server. Store secrets as GitLab CI variables or Kubernetes Secrets, not in the repository.
