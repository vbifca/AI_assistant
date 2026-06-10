# Assistant Orchestrator

> Personal project developed with AI assistance.
> Primary development happens in a private local GitLab instance; this GitHub repository is a backup mirror only.
> CI/CD is intentionally disabled here to avoid accidental GitHub runs and notifications.

`assistant-orchestrator` is the central coordinator between user-facing channels, memory, LLM providers, and internal executors.

## Scope

MVP responsibilities:

- Accept normalized user-message and task events.
- Classify requests into `direct_answer`, `needs_memory`, `needs_tool`, `needs_confirmation`, or `long_running_task`.
- Build a compact `ContextPack` from `memory-service`.
- Use `llm-provider-connector` task levels: `fast` for classification and summaries, `balanced` for normal replies, `powerful` for planning and tool choice.
- Send final answers or approval requests through `user-communication-gateway`.
- Persist messages, summaries, tool calls, approvals, tasks, and memory proposals through `memory-service`.

## API

System endpoints:

- `GET /healthz`
- `GET /readyz`
- `GET /configz`

Workflow endpoints:

- `POST /v1/events/user-message`
- `POST /v1/tasks`
- `GET /v1/tasks/{task_id}`

Run the service and open `/docs` for the full schema.

## Configuration

Environment variables use the `ASSISTANT_ORCHESTRATOR_` prefix:

| Variable | Required | Default |
| --- | --- | --- |
| `ASSISTANT_ORCHESTRATOR_MEMORY_SERVICE_URL` | no | `http://127.0.0.1:8081` |
| `ASSISTANT_ORCHESTRATOR_LLM_CONNECTOR_URL` | no | `http://127.0.0.1:8082` |
| `ASSISTANT_ORCHESTRATOR_GATEWAY_URL` | no | `http://127.0.0.1:8083` |
| `ASSISTANT_ORCHESTRATOR_LOG_LEVEL` | no | `INFO` |
| `ASSISTANT_ORCHESTRATOR_MAX_ACTION_STEPS` | no | `3` |
| `ASSISTANT_ORCHESTRATOR_SUMMARY_TRIGGER_MESSAGES` | no | `6` |
| `ASSISTANT_ORCHESTRATOR_HTTP_TIMEOUT_SECONDS` | no | `10` |

## Local Run

`memory-service`, `llm-provider-connector`, and `user-communication-gateway` must be reachable first.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
export ASSISTANT_ORCHESTRATOR_MEMORY_SERVICE_URL='http://127.0.0.1:8081'
export ASSISTANT_ORCHESTRATOR_LLM_CONNECTOR_URL='http://127.0.0.1:8082'
export ASSISTANT_ORCHESTRATOR_GATEWAY_URL='http://127.0.0.1:8083'
PYTHONPATH=src python -m assistant_orchestrator
```

Example request:

```bash
curl --noproxy '*' -X POST http://127.0.0.1:8080/v1/events/user-message \
  -H 'Content-Type: application/json' \
  -d '{
    "user_id": "2067312487",
    "channel": "telegram",
    "conversation_id": "conv-1",
    "message": "Remember that the GitLab UI is on 192.168.1.131:8088",
    "delivery": {"chat_id": 2067312487}
  }'
```

For mobile clients, send `channel: "mobile"` and `delivery: {"type":"mobile","device_id":"<device-id>"}`.

## Test

```bash
python3 -m compileall src
PYTHONPATH=src pytest -q
```

Tests use fake in-process clients and do not call external services.

## Docker

```bash
docker build -t assistant-orchestrator:local .
docker tag assistant-orchestrator:local localhost:5000/assistant-orchestrator:local
docker push localhost:5000/assistant-orchestrator:local
```

## Kubernetes

Deploy:

```bash
kubectl apply -k k8s
kubectl -n assistant-orchestrator rollout status deployment/assistant-orchestrator
kubectl -n assistant-orchestrator get pods,svc
kubectl -n assistant-orchestrator logs deployment/assistant-orchestrator --tail=100
```

The deployment assumes:

- `memory-service` is reachable as `http://memory-service.memory-service.svc.cluster.local`
- `llm-provider-connector` is reachable as `http://llm-provider-connector.llm-provider-connector.svc.cluster.local`
- `user-communication-gateway` is reachable as `http://user-communication-gateway.user-communication-gateway.svc.cluster.local`

## Important Notes And Deliberate MVP Boundaries

- The orchestrator uses heuristic classification and tool fallback when the LLM connector is unavailable. This keeps the service functional without silently widening context.
- Tool execution is intentionally narrow in this MVP: memory writes, task creation, and approval requests. It records audit rows for every action step.
- The action loop is intentionally single-step in this MVP. `max_action_steps` is already part of config and API flow, but there is no multi-step planner/executor chain yet.
- `long_running_task` currently creates and tracks task records plus a compact plan, but does not include a background worker. That deviation is documented instead of hidden.
- Replies sent through the gateway are short summaries only. Raw prompts, full LLM transcripts, and raw tool arguments are not logged or persisted.
