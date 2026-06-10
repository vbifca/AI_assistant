from fastapi.testclient import TestClient

from assistant_orchestrator.app import create_app
from test_orchestration import build_service


def test_user_message_endpoint() -> None:
    app = create_app(service=build_service())
    client = TestClient(app)
    response = client.post(
        "/v1/events/user-message",
        json={
            "user_id": "2067312487",
            "channel": "telegram",
            "conversation_id": "conv-1",
            "message": "Remember that the GitLab UI is on 192.168.1.131:8088",
            "delivery": {"chat_id": 2067312487},
        },
    )
    assert response.status_code == 200
    assert response.json()["classification"] == "needs_tool"
