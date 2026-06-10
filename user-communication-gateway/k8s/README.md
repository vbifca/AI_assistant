# Kubernetes deployment

This deployment runs one replica of `user-communication-gateway` and pushes logs to the existing Loki service:

```text
http://loki.observability.svc.cluster.local:3100
```

Grafana is expected to read from that Loki datasource. In the current local k3s cluster Grafana is exposed on NodePort `32000`.

Telegram access is restricted to `chat_id` `2067312487` via `TELEGRAM_ALLOWED_CHAT_IDS`.

## Deploy

Build the image:

```bash
docker build -t user-communication-gateway:local .
```

For k3s without direct containerd access, publish the image to a local Docker registry:

```bash
docker run -d --restart unless-stopped -p 5000:5000 --name local-registry registry:2
docker tag user-communication-gateway:local localhost:5000/user-communication-gateway:local
docker push localhost:5000/user-communication-gateway:local
```

Set the Telegram token before applying if Telegram delivery must be active:

```bash
kubectl create namespace user-communication-gateway --dry-run=client -o yaml | kubectl apply -f -
kubectl -n user-communication-gateway create secret generic user-communication-gateway-secrets \
  --from-literal=TELEGRAM_BOT_TOKEN='<token>' \
  --dry-run=client -o yaml | kubectl apply -f -
```

Apply the manifests:

```bash
kubectl apply -k k8s
```

The Secret manifest is intentionally not included in `kustomization.yaml`, so applying the manifests will not write or overwrite the Telegram token from files.

Check the rollout and service:

```bash
kubectl -n user-communication-gateway rollout status deployment/user-communication-gateway
kubectl -n user-communication-gateway get pods,svc
```

The service is exposed at:

```text
http://<node-ip>:30080
```

If local requests return `502` because `HTTP_PROXY`/`HTTPS_PROXY` is set, bypass the proxy for node-local addresses:

```bash
curl --noproxy '*' http://<node-ip>:30080/health
```

## Logs in Grafana

Open Grafana:

```text
http://<node-ip>:32000
```

Use Explore with the Loki datasource and this query:

```logql
{service="user-communication-gateway", environment="local-k3s"}
```
