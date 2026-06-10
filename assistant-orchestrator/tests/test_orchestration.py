import asyncio
from typing import Any
from uuid import UUID, uuid4

from assistant_orchestrator.config import Settings
from assistant_orchestrator.models import ChatMessage, DeliveryTarget, TaskCreateRequest, UserMessageEvent
from assistant_orchestrator.orchestration import OrchestratorService


class FakeMemoryClient:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.summaries: list[dict[str, Any]] = []
        self.tasks: dict[str, dict[str, Any]] = {}
        self.approvals: list[dict[str, Any]] = []
        self.tool_calls: list[dict[str, Any]] = []
        self.memory_proposals: list[dict[str, Any]] = []

    async def save_message(self, conversation_id: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        record = {"conversation_id": conversation_id, **payload}
        self.messages.append(record)
        return record

    async def save_summary(self, conversation_id: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        record = {"conversation_id": conversation_id, **payload}
        self.summaries.append(record)
        return record

    async def conversation_context(self, conversation_id: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        recent = [item for item in self.messages if item["conversation_id"] == conversation_id][-payload["limit_messages"] :]
        return {
            "conversation_id": conversation_id,
            "recent_messages": recent,
            "summary": self.summaries[-1] if self.summaries else None,
            "memories": [{"content": "GitLab UI is on 192.168.1.131:8088"}],
            "documents": [],
            "tasks": list(self.tasks.values()),
            "approvals": self.approvals,
        }

    async def propose_memory(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        self.memory_proposals.append(payload)
        return {"memory_id": str(uuid4()), **payload}

    async def record_tool_call(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        self.tool_calls.append(payload)
        return {"tool_call_id": str(uuid4()), **payload}

    async def create_approval(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        record = {"approval_id": str(uuid4()), **payload}
        self.approvals.append(record)
        return record

    async def create_task(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        task_id = str(uuid4())
        record = {
            "task_id": task_id,
            "created_at": "2026-06-03T00:00:00Z",
            "updated_at": "2026-06-03T00:00:00Z",
            **payload,
        }
        self.tasks[task_id] = record
        return record

    async def get_task(self, task_id: UUID, headers: dict[str, str]) -> dict[str, Any]:
        return self.tasks[str(task_id)]


class FakeLLMClient:
    async def chat(self, task_level: str, messages: list[ChatMessage], request_id: str, headers: dict[str, str]) -> str:
        last = messages[-1].content.lower()
        if "classify" in messages[0].content.lower():
            if "remember" in last:
                return '{"classification":"needs_tool"}'
            if "delete" in last:
                return '{"classification":"needs_confirmation"}'
            return '{"classification":"needs_memory"}'
        if "choose exactly one tool" in messages[0].content.lower():
            return '{"tool_name":"memory.write_fact"}'
        if task_level == "powerful":
            return "1. Inspect context 2. Prepare task 3. Report status"
        if "summarize the conversation" in messages[0].content.lower():
            return "Conversation summary"
        return "Balanced answer from fake llm"


class FakeGatewayClient:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.confirmations: list[dict[str, Any]] = []

    async def send_message(self, target: DeliveryTarget, text: str, metadata: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        payload = {"chat_id": target.chat_id, "text": text, "metadata": metadata}
        self.messages.append(payload)
        return {"accepted": True, **payload}

    async def send_confirmation(self, target: DeliveryTarget, text: str, metadata: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        payload = {"chat_id": target.chat_id, "text": text, "metadata": metadata}
        self.confirmations.append(payload)
        return {"accepted": True, **payload}


def build_service() -> OrchestratorService:
    return OrchestratorService(
        settings=Settings(),
        memory_client=FakeMemoryClient(),
        llm_client=FakeLLMClient(),
        gateway_client=FakeGatewayClient(),
    )


def test_needs_tool_flow_stores_memory() -> None:
    service = build_service()
    event = UserMessageEvent(
        user_id="2067312487",
        channel="telegram",
        conversation_id="conv-1",
        message="Remember that the GitLab UI is on 192.168.1.131:8088",
        delivery=DeliveryTarget(chat_id=2067312487),
    )
    response = asyncio.run(service.handle_user_message(event, {"x-request-id": "req-1", "x-trace-id": "trace-1"}))
    assert response.classification == "needs_tool"
    assert response.actions[0].tool_name == "memory.write_fact"


def test_confirmation_flow_creates_approval() -> None:
    service = build_service()
    event = UserMessageEvent(
        user_id="2067312487",
        channel="telegram",
        conversation_id="conv-2",
        message="Delete the deployment after confirmation",
        delivery=DeliveryTarget(chat_id=2067312487),
    )
    response = asyncio.run(service.handle_user_message(event, {"x-request-id": "req-2", "x-trace-id": "trace-2"}))
    assert response.classification == "needs_confirmation"
    assert response.approval_id is not None


def test_task_request_creates_task() -> None:
    service = build_service()
    response = asyncio.run(
        service.create_task_from_request(
            TaskCreateRequest(kind="plan", input_text="Prepare rollout plan", conversation_id="conv-3"),
            {"x-request-id": "req-3", "x-trace-id": "trace-3"},
        )
    )
    assert response.task is not None
    assert response.task.kind == "plan"
