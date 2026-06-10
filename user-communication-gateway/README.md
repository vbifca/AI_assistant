# User Communication Gateway

> Personal project developed with AI assistance.
> Primary development happens in a private local GitLab instance; this GitHub repository is a backup mirror only.
> CI/CD is intentionally disabled here to avoid accidental GitHub runs and notifications.

Microservice for user-facing communication from internal services. The first transport is a Telegram bot.

The service now also exposes a lightweight mobile transport backed by an in-memory device inbox. This is intended for the `mobile-control` frontend stack.

## API

- `GET /health`
- `POST /api/v1/messages` sends a plain Telegram message.
- `POST /api/v1/confirmations` sends a Telegram message with approve/reject inline buttons.
- `GET /api/v1/confirmations/{confirmation_id}` returns current confirmation status.
- `POST /api/v1/mobile/devices/register` registers a mobile device.
- `GET /api/v1/mobile/inbox?device_id=...` returns the current mobile inbox for a device.
- `POST /api/v1/mobile/messages` forwards a mobile user message to `assistant-orchestrator`.
- `POST /api/v1/mobile/confirmations/{confirmation_id}` resolves a mobile confirmation.

Example:

```bash
curl -X POST http://localhost:8080/api/v1/confirmations \
  -H 'Content-Type: application/json' \
  -d '{
    "recipient": {"type": "telegram", "chat_id": 123456789},
    "text": "Approve this action?",
    "metadata": {"source_service": "ai-agent"}
  }'
```

Telegram users can send `/start` to the bot to receive their `chat_id`.

Mobile clients use `device_id` plus `user_id`; they do not go through Telegram.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | unset | Telegram bot token from BotFather. Required for Telegram transport. |
| `TELEGRAM_ALLOWED_CHAT_IDS` | unset | Comma-separated Telegram `chat_id` allowlist. When set, only these users can receive messages and interact with callbacks. |
| `TELEGRAM_POLLING_ENABLED` | `true` | Starts Telegram long polling for button callbacks. |
| `ASSISTANT_ORCHESTRATOR_URL` | unset | Optional base URL of `assistant-orchestrator`. When set, incoming Telegram text messages are forwarded to `/v1/events/user-message`. |
| `ASSISTANT_ORCHESTRATOR_TIMEOUT_SECONDS` | `10` | Timeout for forwarding user messages to `assistant-orchestrator`. |
| `LOKI_URL` | unset | Base Loki URL, for example `http://loki:3100`. |
| `SERVICE_NAME` | `user-communication-gateway` | Loki service label. |
| `ENVIRONMENT` | `local` | Loki environment label. |
| `LOG_LEVEL` | `INFO` | Python logging level. |

All logs are emitted as JSON to stdout. When `LOKI_URL` is set, the service also pushes logs to `/loki/api/v1/push`.

## Docker

```bash
docker build -t user-communication-gateway .
docker run --rm -p 8080:8080 \
  -e TELEGRAM_BOT_TOKEN='<token>' \
  -e LOKI_URL='http://host.docker.internal:3100' \
  user-communication-gateway
```

For Linux Docker hosts, replace `host.docker.internal` with the reachable Loki host or run the service and Loki in the same Docker network.

## Kubernetes

Kubernetes manifests are in `k8s/`. They run one application replica, expose it on NodePort `30080`, and push logs to Loki at `http://loki.observability.svc.cluster.local:3100` for viewing in Grafana.

See `k8s/README.md` for deploy and verification commands.
