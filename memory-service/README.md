# Memory Service

> Personal project developed with AI assistance.
> Primary development happens in a private local GitLab instance; this GitHub repository is a backup mirror only.
> CI/CD is intentionally disabled here to avoid accidental GitHub runs and notifications.

`memory-service` stores conversation history, compact summaries, long-term memory facts, document chunks, tool-call audits, approvals, and task records for assistant workflows.

## Scope

MVP responsibilities:

- PostgreSQL-backed storage with `pgvector`.
- HTTP API for conversations, summaries, context packs, memory search/write/propose, documents search, tool calls, approvals, and tasks.
- JSON logs with `request_id` and `trace_id`.
- Redaction of message content, prompts, completions, and raw tool arguments from logs.

## API

System endpoints:

- `GET /healthz`
- `GET /readyz`
- `GET /configz`

Conversation and context endpoints:

- `POST /v1/conversations/{conversation_id}/messages`
- `GET /v1/conversations/{conversation_id}/messages`
- `POST /v1/conversations/{conversation_id}/summaries`
- `POST /v1/conversations/{conversation_id}/context`

Memory and document endpoints:

- `POST /v1/memories/search`
- `POST /v1/memories`
- `POST /v1/memories/proposals`
- `POST /v1/documents/search`

Audit and task endpoints:

- `POST /v1/tool-calls`
- `POST /v1/approvals`
- `POST /v1/tasks`
- `GET /v1/tasks/{task_id}`
- `POST /v1/tasks/context`

Run the service and open `/docs` for the full OpenAPI schema.

## Configuration

Environment variables use the `MEMORY_SERVICE_` prefix:

| Variable | Required | Default |
| --- | --- | --- |
| `MEMORY_SERVICE_DATABASE_URL` | yes | none |
| `MEMORY_SERVICE_LOG_LEVEL` | no | `INFO` |
| `MEMORY_SERVICE_VECTOR_SIZE` | no | `1536` |
| `MEMORY_SERVICE_SEARCH_LIMIT` | no | `5` |
| `MEMORY_SERVICE_MESSAGE_CONTEXT_LIMIT` | no | `12` |

Example local DSN:

```text
postgresql+asyncpg://memory_service:<password>@127.0.0.1:5432/memory_service
```

## Local Run

Start PostgreSQL with `pgvector`. One local option is Docker:

```bash
docker run --rm --name memory-service-postgres \
  -e POSTGRES_DB=memory_service \
  -e POSTGRES_USER=memory_service \
  -e POSTGRES_PASSWORD='<secret>' \
  -p 5432:5432 \
  pgvector/pgvector:pg16
```

Then run the service:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
export MEMORY_SERVICE_DATABASE_URL='postgresql+asyncpg://memory_service:<secret>@127.0.0.1:5432/memory_service'
PYTHONPATH=src python -m memory_service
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

Tests use the in-memory repository. They do not require PostgreSQL.

## Docker

```bash
docker build -t memory-service:local .
docker tag memory-service:local localhost:5000/memory-service:local
docker push localhost:5000/memory-service:local
```

## Kubernetes

Create the PostgreSQL password outside git:

```bash
kubectl create namespace memory-service --dry-run=client -o yaml | kubectl apply -f -
kubectl -n memory-service create secret generic memory-service-postgres-secrets \
  --from-literal=postgres-password='<secret>'
```

Deploy:

```bash
kubectl apply -k k8s
kubectl -n memory-service rollout status deployment/memory-service
kubectl -n memory-service get pods,svc
kubectl -n memory-service logs deployment/memory-service --tail=100
```

The kustomize bundle includes a local PostgreSQL `StatefulSet` using the `pgvector/pgvector:pg16` image and a PVC. The password still comes from a Kubernetes Secret created outside git.

## Important Notes

- The service stores vector columns and can rank by cosine distance when callers provide embeddings. It does not generate embeddings itself in this MVP.
- `documents/search` searches only existing chunks. Ingestion is intentionally left to a separate writer job or admin flow.
- Logs keep metadata only. Raw message content, summaries, and tool arguments are redacted.
