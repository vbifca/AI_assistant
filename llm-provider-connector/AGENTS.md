# AGENTS.md

## Project

`llm-provider-connector` is a planned microservice for connecting internal applications to LLM providers. It should centralize provider clients, model routing, request validation, retries, timeouts, observability, and safe handling of provider credentials.

## Repository Layout

The service is not scaffolded yet. When adding code, keep the layout explicit and small:

- `src/` - application code.
- `tests/` - automated tests.
- `k8s/` - kustomize Kubernetes manifests for local k3s, if deployment is added.
- `.gitlab-ci.yml` or `.github/workflows/` - CI/CD config, if CI is added.
- `README.md` - local run, test, configuration, and deployment instructions.

## Provider Integration Rules

- Do not hard-code provider API keys, organization ids, project ids, access tokens, or endpoint credentials.
- Do not log prompts, completions, tool arguments, uploaded files, embeddings input, or raw provider responses unless the user explicitly asks for a redacted debug mode.
- Log stable metadata instead: provider, model, request id, latency, status code, token counts, retry count, and error class.
- Treat request and response payloads as sensitive by default.
- Use per-provider timeouts and bounded retries. Do not retry non-idempotent requests unless the provider behavior is understood.
- Keep provider-specific SDK calls isolated behind narrow adapter modules so routing and application code do not depend on one vendor.
- Prefer explicit model configuration over hidden defaults.

## Secrets

- Do not commit `.env`, real Kubernetes Secret manifests, provider keys, or test credentials.
- Store local secrets in environment variables, CI variables, or Kubernetes Secrets.
- If a command needs to inspect a Kubernetes Secret, do not print the full value.
- If temporary credentials are created, revoke or delete them after the task.

## Local Network And Proxy

- For local services, use `curl --noproxy '*'`.
- If provider access depends on local proxy settings, document `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, and `no_proxy` in `README.md` and deployment manifests.
- Include local and cluster addresses in `NO_PROXY` when needed:

```text
localhost,127.0.0.1,192.168.0.0/16,.svc,.cluster.local
```

## Docker

- Before changing image behavior, inspect `Dockerfile`, `.dockerignore`, and CI build steps.
- Do not rely on Docker cache as proof that new code is in the image.
- For local registry builds, prefer:

```bash
docker build -t llm-provider-connector:local .
docker tag llm-provider-connector:local localhost:5000/llm-provider-connector:local
docker push localhost:5000/llm-provider-connector:local
```

## Kubernetes

- If Kubernetes manifests are added, use namespace `llm-provider-connector` unless the user asks otherwise.
- Do not add real provider credentials to git.
- Before changing deployed resources, inspect current namespace, workloads, services, ingress, and events.
- After deployment, verify rollout and logs:

```bash
kubectl -n llm-provider-connector rollout status deployment/llm-provider-connector
kubectl -n llm-provider-connector get pods,svc
kubectl -n llm-provider-connector logs deployment/llm-provider-connector --tail=100
```

## CI/CD

- Keep pipeline stages small: test, build, deploy.
- If using local GitLab, prefer SSH remote configuration and do not store PATs in remote URLs.
- If a pipeline fails, inspect the concrete job trace before changing code or CI config.

## Testing

- Add focused tests for provider routing, request validation, timeout behavior, retry policy, and redaction of logs.
- If the project is Python, run:

```bash
python3 -m compileall src
```

- If the project is Node or TypeScript, use the existing package manager lock file and scripts from `package.json`.
- Avoid real provider calls in unit tests. Use fakes, fixtures, or recorded redacted responses.

## Editing Guidelines

- Keep changes narrowly scoped.
- Read `README.md`, manifests, and CI config before modifying runtime behavior.
- Do not introduce new dependencies without a clear reason and matching lock-file updates.
- Prefer structured parsers and typed configuration over ad hoc string handling.
- Keep error messages useful but free of secrets and raw user payloads.

