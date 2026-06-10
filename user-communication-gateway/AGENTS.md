# AGENTS.md

## Project

`user-communication-gateway` is a small Python service for sending user-facing messages. The current transports are Telegram and a simple in-memory mobile inbox. It exposes HTTP endpoints from `src/server.py`, stores confirmation state in memory, polls Telegram for callbacks and `/start`, and emits JSON logs to stdout and Loki.

## Repository Layout

- `src/` - application code.
- `src/server.py` - ASGI server entrypoint.
- `src/main.py` - FastAPI app lifecycle and routes.
- `src/telegram_client.py` - Telegram send, polling, allowlist checks, callback handling.
- `src/storage.py` - confirmation state plus mobile device/inbox state.
- `src/logging_config.py` - JSON stdout logging and Loki push handler.
- `k8s/` - kustomize Kubernetes manifests for local k3s.
- `.gitlab-ci.yml` - local GitLab CI pipeline.

## Local Infrastructure

- GitLab: `http://192.168.1.131:8088`
- GitLab project: `http://192.168.1.131:8088/root/user-communication-gateway`
- Git remote: `http://192.168.1.131:8088/root/user-communication-gateway.git`
- Local Docker registry: `localhost:5000`
- k3s node IP: `192.168.1.131`
- Application URL: `http://192.168.1.131:30080`
- Kubernetes Dashboard: `https://192.168.1.131:32443`
- Grafana: `http://192.168.1.131:32000`

The GitLab container is published on LAN port `8088`; port `80` is not used for GitLab because it conflicts with local k3s/Traefik behavior.

## Commands

Run the basic Python syntax check:

```bash
python3 -m compileall src
```

Build and publish the local image:

```bash
docker build -t user-communication-gateway:local .
docker tag user-communication-gateway:local localhost:5000/user-communication-gateway:local
docker push localhost:5000/user-communication-gateway:local
```

Deploy to local k3s:

```bash
kubectl apply -k k8s
kubectl -n user-communication-gateway rollout restart deployment/user-communication-gateway
kubectl -n user-communication-gateway rollout status deployment/user-communication-gateway
```

Inspect runtime state:

```bash
kubectl -n user-communication-gateway get pods,svc
kubectl -n user-communication-gateway logs deployment/user-communication-gateway --tail=100
```

Check health:

```bash
curl --noproxy '*' http://192.168.1.131:30080/health
```

## CI/CD

The GitLab pipeline has three stages:

- `test` - runs `python -m compileall src`.
- `build` - builds Docker image `localhost:5000/user-communication-gateway:local` and pushes it to the local registry.
- `deploy` - applies `k8s/`, restarts the deployment, and waits for rollout.

The mobile transport is intentionally MVP-only:

- device registration and inbox state are kept in memory,
- restart clears mobile device registrations and inbox history,
- this is acceptable for local single-user development but not for production.

The local GitLab runner is `local-docker-k3s`. It uses Docker executor with:

- Docker socket mounted for image builds.
- `/etc/rancher/k3s/k3s.yaml` mounted for cluster access.
- local `kubectl`/`k3s` binary mounted for deploy jobs.
- `clone_url` set to `http://192.168.1.131:8088`.

## Kubernetes Notes

The app runs in namespace `user-communication-gateway`.

The deployment intentionally uses:

- `hostNetwork: true`
- `dnsPolicy: ClusterFirstWithHostNet`
- `HTTP_PROXY` / `HTTPS_PROXY` set to `http://127.0.0.1:2080`
- `NO_PROXY` for local cluster and LAN ranges

This is required because Telegram API access from this host works through the local proxy on `127.0.0.1:2080`.

Because `hostNetwork` exposes the app on the host network, the deployment strategy uses:

```yaml
maxSurge: 0
maxUnavailable: 1
```

Do not change this casually: two pods cannot bind the same host port `8080` during rollout.

## Telegram Behavior

`TELEGRAM_ALLOWED_CHAT_IDS` restricts who can receive messages and interact with callbacks. The current local deployment allows only chat id `2067312487`.

Unknown users:

- `/start` is logged as `telegram_start_rejected`.
- no reply is sent.

Allowed users:

- `/start`, `/start@botname`, and `/start payload` are accepted.
- the bot replies with the user's `chat_id`.
- the event is logged as `telegram_start_accepted`.

Do not remove the allowlist behavior unless explicitly requested.

## Logging

Logs are JSON. Loki labels are:

- `service="user-communication-gateway"`
- `environment="local-k3s"`

Useful Grafana/Loki queries:

```logql
{service="user-communication-gateway", environment="local-k3s"}
{service="user-communication-gateway", environment="local-k3s"} |= "telegram_start_rejected"
{service="user-communication-gateway", environment="local-k3s"} |= "telegram_start_accepted"
```

Do not enable verbose `httpx` logging for Telegram calls. Telegram bot tokens can appear in request URLs.

## Secrets

Do not commit secrets. In particular:

- Do not commit `TELEGRAM_BOT_TOKEN`.
- Do not add Kubernetes Secret manifests containing real tokens.
- Do not print bot tokens in logs or final messages.

The Telegram token is stored as a Kubernetes Secret named:

```text
user-communication-gateway-secrets
```

in namespace:

```text
user-communication-gateway
```

## Editing Guidelines

- Keep changes narrowly scoped.
- Prefer existing patterns in `src/`.
- Add comments only where they clarify non-obvious behavior.
- Avoid changing local infrastructure addresses unless the user asks.
- If changing Kubernetes manifests, consider whether GitLab CI deploy still works.
- After code edits, run `python3 -m compileall src`.
