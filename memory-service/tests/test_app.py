from fastapi.testclient import TestClient

from memory_service.app import create_app
from memory_service.store import InMemoryStore


def test_conversation_context_round_trip() -> None:
    app = create_app(store=InMemoryStore.empty())
    client = TestClient(app)

    response = client.post(
        "/v1/conversations/conv-1/messages",
        json={"role": "user", "content": "Remember that the cluster is on 192.168.1.131", "user_id": "u-1"},
    )
    assert response.status_code == 200

    client.post(
        "/v1/memories",
        json={
            "content": "Cluster node IP is 192.168.1.131",
            "scope": "infrastructure",
            "user_id": "u-1",
            "conversation_id": "conv-1",
            "tags": ["k3s"],
        },
    )

    context = client.post("/v1/conversations/conv-1/context", json={"query": "cluster", "user_id": "u-1"})
    assert context.status_code == 200
    payload = context.json()
    assert payload["conversation_id"] == "conv-1"
    assert len(payload["recent_messages"]) == 1
    assert payload["memories"][0]["content"] == "Cluster node IP is 192.168.1.131"


def test_task_context_includes_approvals() -> None:
    app = create_app(store=InMemoryStore.empty())
    client = TestClient(app)

    task = client.post(
        "/v1/tasks",
        json={"conversation_id": "conv-2", "kind": "plan", "input_summary": "Create rollout plan"},
    )
    task_id = task.json()["task_id"]
    approval = client.post(
        "/v1/approvals",
        json={
            "conversation_id": "conv-2",
            "task_id": task_id,
            "action_type": "deploy",
            "summary": "Deploy to production",
        },
    )
    assert approval.status_code == 200

    context = client.post("/v1/tasks/context", json={"conversation_id": "conv-2"})
    assert context.status_code == 200
    payload = context.json()
    assert payload["tasks"][0]["task_id"] == task_id
    assert payload["approvals"][0]["action_type"] == "deploy"

