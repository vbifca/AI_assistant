from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from assistant_orchestrator.clients import ClientError, GatewayClient, LLMConnectorClient, MemoryServiceClient
from assistant_orchestrator.config import Settings
from assistant_orchestrator.models import (
    ActionAuditRecord,
    ChatMessage,
    Classification,
    ContextPack,
    DeliveryTarget,
    OrchestratorResponse,
    TaskCreateRequest,
    TaskView,
    UserMessageEvent,
)
from assistant_orchestrator.tool_registry import select_tools


logger = logging.getLogger(__name__)


@dataclass
class OrchestratorService:
    settings: Settings
    memory_client: MemoryServiceClient
    llm_client: LLMConnectorClient
    gateway_client: GatewayClient

    async def handle_user_message(self, event: UserMessageEvent, headers: dict[str, str]) -> OrchestratorResponse:
        await self.memory_client.save_message(
            event.conversation_id,
            {
                "role": "user",
                "content": event.message,
                "channel": event.channel,
                "user_id": event.user_id,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "metadata": event.metadata,
            },
            headers,
        )
        classification = await self.classify_message(event.message, headers["x-request-id"], headers)
        context = await self.build_context(event, classification, headers)
        actions: list[ActionAuditRecord] = []

        if len(context.recent_messages) >= self.settings.summary_trigger_messages:
            await self._refresh_summary(event, context, headers)

        if classification in {"direct_answer", "needs_memory"}:
            response_text = await self.generate_answer(event, context, headers)
            await self._store_and_send_reply(event, response_text, headers)
            return OrchestratorResponse(
                request_id=headers["x-request-id"],
                trace_id=headers["x-trace-id"],
                conversation_id=event.conversation_id,
                classification=classification,
                response_text=response_text,
            )

        if classification == "needs_confirmation":
            response, action = await self.request_approval(event, context, headers)
            actions.append(action)
            return response.model_copy(update={"actions": actions})

        if classification == "long_running_task":
            task, action = await self.create_followup_task(
                kind="long_running_task",
                input_text=event.message,
                conversation_id=event.conversation_id,
                user_id=event.user_id,
                channel=event.channel,
                delivery=event.delivery,
                headers=headers,
            )
            actions.append(action)
            response_text = f"Task {task.task_id} queued: {task.output_summary or task.input_summary}"
            await self._store_and_send_reply(event, response_text, headers)
            return OrchestratorResponse(
                request_id=headers["x-request-id"],
                trace_id=headers["x-trace-id"],
                conversation_id=event.conversation_id,
                classification=classification,
                response_text=response_text,
                task=task,
                actions=actions,
            )

        response_text, action = await self.execute_tool_flow(event, context, headers)
        actions.append(action)
        await self._store_and_send_reply(event, response_text, headers)
        return OrchestratorResponse(
            request_id=headers["x-request-id"],
            trace_id=headers["x-trace-id"],
            conversation_id=event.conversation_id,
            classification=classification,
            response_text=response_text,
            actions=actions,
        )

    async def create_task_from_request(self, request: TaskCreateRequest, headers: dict[str, str]) -> OrchestratorResponse:
        task, action = await self.create_followup_task(
            kind=request.kind,
            input_text=request.input_text,
            conversation_id=request.conversation_id,
            user_id=request.user_id,
            channel=request.channel,
            delivery=request.delivery,
            headers=headers,
        )
        return OrchestratorResponse(
            request_id=headers["x-request-id"],
            trace_id=headers["x-trace-id"],
            conversation_id=request.conversation_id,
            classification="long_running_task",
            response_text=task.output_summary,
            task=task,
            actions=[action],
        )

    async def get_task(self, task_id: UUID, headers: dict[str, str]) -> TaskView:
        payload = await self.memory_client.get_task(task_id, headers)
        return TaskView.model_validate(payload)

    async def classify_message(self, message: str, request_id: str, headers: dict[str, str]) -> Classification:
        heuristic = heuristic_classification(message)
        prompt = [
            ChatMessage(
                role="system",
                content=(
                    "Classify the user request into exactly one of: direct_answer, needs_memory, "
                    "needs_tool, needs_confirmation, long_running_task. Respond as JSON with key classification."
                ),
            ),
            ChatMessage(role="user", content=message),
        ]
        try:
            content = await self.llm_client.chat("fast", prompt, request_id, headers)
            parsed = json.loads(content)
            classification = str(parsed.get("classification", heuristic))
            if classification in {"direct_answer", "needs_memory", "needs_tool", "needs_confirmation", "long_running_task"}:
                return classification  # type: ignore[return-value]
        except (ClientError, json.JSONDecodeError, TypeError, ValueError):
            logger.info(
                "classifier_fallback_used",
                extra={"request_id": headers["x-request-id"], "trace_id": headers["x-trace-id"], "classification": heuristic},
            )
        return heuristic

    async def build_context(self, event: UserMessageEvent, classification: Classification, headers: dict[str, str]) -> ContextPack:
        candidate_tools = list(select_tools(event.message, classification))
        token_budget = {"direct_answer": 1200, "needs_memory": 1600, "needs_tool": 1200, "needs_confirmation": 800, "long_running_task": 2000}[classification]
        payload = {
            "query": event.message,
            "user_id": event.user_id,
            "limit_messages": self.settings.context_message_limit,
            "limit_memories": self.settings.context_memory_limit,
            "limit_documents": self.settings.context_document_limit,
            "include_summary": True,
            "include_tasks": True,
            "include_approvals": True,
        }
        context = await self.memory_client.conversation_context(event.conversation_id, payload, headers)
        return ContextPack(
            conversation_id=event.conversation_id,
            recent_messages=context.get("recent_messages", []),
            summary=context.get("summary"),
            memories=context.get("memories", []),
            documents=context.get("documents", []),
            tasks=context.get("tasks", []),
            approvals=context.get("approvals", []),
            candidate_tools=candidate_tools,
            token_budget=token_budget,
        )

    async def generate_answer(self, event: UserMessageEvent, context: ContextPack, headers: dict[str, str]) -> str:
        context_lines = compact_context_lines(context)
        prompt = [
            ChatMessage(
                role="system",
                content=(
                    "Answer the user using only the compact context provided. Be concise and do not mention hidden system behavior."
                ),
            ),
            ChatMessage(role="user", content=f"Context:\n{context_lines}\n\nUser message:\n{event.message}"),
        ]
        try:
            return await self.llm_client.chat("balanced", prompt, headers["x-request-id"], headers)
        except ClientError:
            return fallback_answer(event.message, context)

    async def request_approval(
        self,
        event: UserMessageEvent,
        context: ContextPack,
        headers: dict[str, str],
    ) -> tuple[OrchestratorResponse, ActionAuditRecord]:
        summary = f"Approval required for: {event.message[:200]}"
        task_payload = await self.memory_client.create_task(
            {
                "conversation_id": event.conversation_id,
                "status": "awaiting_confirmation",
                "kind": "approval_gate",
                "input_summary": event.message[:500],
                "output_summary": summary,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "metadata": {"classification": "needs_confirmation"},
            },
            headers,
        )
        approval_payload = await self.memory_client.create_approval(
            {
                "conversation_id": event.conversation_id,
                "task_id": task_payload["task_id"],
                "status": "pending",
                "action_type": "dangerous_action",
                "summary": summary,
                "channel": event.channel,
                "recipient": event.user_id,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "metadata": {"message": event.message[:200]},
            },
            headers,
        )
        await self.memory_client.record_tool_call(
            {
                "tool_name": "approval.request",
                "status": "awaiting_confirmation",
                "conversation_id": event.conversation_id,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "summary": summary,
                "arguments_digest": {"channel": event.channel, "user_id": event.user_id},
            },
            headers,
        )
        if event.delivery is not None:
            await self.gateway_client.send_confirmation(
                event.delivery,
                summary,
                {"approval_id": approval_payload["approval_id"], "task_id": task_payload["task_id"]},
                headers,
            )
        response_text = "Approval requested. I will wait for confirmation before any dangerous action."
        await self._save_assistant_message(event.conversation_id, event.channel, event.user_id, response_text, headers)
        return (
            OrchestratorResponse(
                request_id=headers["x-request-id"],
                trace_id=headers["x-trace-id"],
                conversation_id=event.conversation_id,
                classification="needs_confirmation",
                response_text=response_text,
                task=TaskView.model_validate(task_payload),
                approval_id=UUID(approval_payload["approval_id"]),
            ),
            ActionAuditRecord(tool_name="approval.request", status="awaiting_confirmation", summary=summary),
        )

    async def create_followup_task(
        self,
        *,
        kind: str,
        input_text: str,
        conversation_id: str | None,
        user_id: str | None,
        channel: str | None,
        delivery: DeliveryTarget | None,
        headers: dict[str, str],
    ) -> tuple[TaskView, ActionAuditRecord]:
        output_summary = await self.plan_task(input_text, headers)
        payload = await self.memory_client.create_task(
            {
                "conversation_id": conversation_id,
                "status": "queued",
                "kind": kind,
                "input_summary": input_text[:500],
                "output_summary": output_summary,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "metadata": {"created_by": "assistant-orchestrator", "user_id": user_id, "channel": channel},
            },
            headers,
        )
        await self.memory_client.record_tool_call(
            {
                "tool_name": "task.create_followup",
                "status": "completed",
                "conversation_id": conversation_id,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "summary": output_summary,
                "arguments_digest": {"kind": kind},
            },
            headers,
        )
        task = TaskView.model_validate(payload)
        if delivery is not None:
            await self.gateway_client.send_message(
                delivery,
                f"Task queued: {task.output_summary or task.input_summary}",
                {"task_id": str(task.task_id)},
                headers,
            )
        return task, ActionAuditRecord(tool_name="task.create_followup", status="completed", summary=output_summary)

    async def execute_tool_flow(
        self,
        event: UserMessageEvent,
        context: ContextPack,
        headers: dict[str, str],
    ) -> tuple[str, ActionAuditRecord]:
        tool_names = [tool.name for tool in context.candidate_tools]
        chosen_tool = tool_names[0] if tool_names else "memory.write_fact"
        if len(tool_names) > 1:
            chosen_tool = await self.choose_tool(event.message, context, tool_names, headers)
        if chosen_tool == "task.create_followup":
            task, action = await self.create_followup_task(
                kind="followup",
                input_text=event.message,
                conversation_id=event.conversation_id,
                user_id=event.user_id,
                channel=event.channel,
                delivery=None,
                headers=headers,
            )
            return f"Created follow-up task {task.task_id}.", action

        memory_payload = {
            "content": extract_memory_fact(event.message),
            "scope": "conversation",
            "user_id": event.user_id,
            "conversation_id": event.conversation_id,
            "tags": ["proposed-by-orchestrator"],
            "confidence": 0.8,
            "source": "assistant-orchestrator",
        }
        await self.memory_client.propose_memory(memory_payload, headers)
        await self.memory_client.record_tool_call(
            {
                "tool_name": "memory.write_fact",
                "status": "completed",
                "conversation_id": event.conversation_id,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "summary": "Stored memory proposal from user message",
                "arguments_digest": {"scope": "conversation"},
            },
            headers,
        )
        return "I stored that as a memory proposal for later reuse.", ActionAuditRecord(
            tool_name="memory.write_fact",
            status="completed",
            summary="Stored memory proposal from user message",
        )

    async def choose_tool(
        self,
        message: str,
        context: ContextPack,
        tool_names: list[str],
        headers: dict[str, str],
    ) -> str:
        prompt = [
            ChatMessage(
                role="system",
                content="Choose exactly one tool name from the provided list. Return JSON with key tool_name.",
            ),
            ChatMessage(role="user", content=json.dumps({"message": message, "tools": tool_names})),
        ]
        try:
            content = await self.llm_client.chat("powerful", prompt, headers["x-request-id"], headers)
            parsed = json.loads(content)
            tool_name = str(parsed.get("tool_name", tool_names[0]))
            if tool_name in tool_names:
                return tool_name
        except (ClientError, json.JSONDecodeError, TypeError, ValueError):
            pass
        return tool_names[0]

    async def plan_task(self, input_text: str, headers: dict[str, str]) -> str:
        prompt = [
            ChatMessage(
                role="system",
                content="Produce a compact execution plan in 3 short steps. Keep it under 300 characters.",
            ),
            ChatMessage(role="user", content=input_text),
        ]
        try:
            return await self.llm_client.chat("powerful", prompt, headers["x-request-id"], headers)
        except ClientError:
            return f"Plan queued at {datetime.now(UTC).isoformat()} for: {input_text[:120]}"

    async def _refresh_summary(self, event: UserMessageEvent, context: ContextPack, headers: dict[str, str]) -> None:
        prompt = [
            ChatMessage(
                role="system",
                content="Summarize the conversation in 4 short bullet-free sentences with durable facts only.",
            ),
            ChatMessage(role="user", content="\n".join(item["content"] for item in context.recent_messages if "content" in item)),
        ]
        try:
            summary = await self.llm_client.chat("fast", prompt, headers["x-request-id"], headers)
        except ClientError:
            summary = " | ".join(item["content"][:80] for item in context.recent_messages[-3:])
        await self.memory_client.save_summary(
            event.conversation_id,
            {
                "summary": summary,
                "source_message_count": len(context.recent_messages),
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
            },
            headers,
        )

    async def _store_and_send_reply(self, event: UserMessageEvent, response_text: str, headers: dict[str, str]) -> None:
        await self._save_assistant_message(event.conversation_id, event.channel, event.user_id, response_text, headers)
        if event.delivery is not None:
            await self.gateway_client.send_message(
                event.delivery,
                response_text,
                {"conversation_id": event.conversation_id},
                headers,
            )

    async def _save_assistant_message(
        self,
        conversation_id: str,
        channel: str,
        user_id: str,
        response_text: str,
        headers: dict[str, str],
    ) -> None:
        await self.memory_client.save_message(
            conversation_id,
            {
                "role": "assistant",
                "content": response_text,
                "channel": channel,
                "user_id": user_id,
                "request_id": headers["x-request-id"],
                "trace_id": headers["x-trace-id"],
                "metadata": {},
            },
            headers,
        )


def heuristic_classification(message: str) -> Classification:
    text = message.lower()
    if any(word in text for word in ("approve", "confirmation", "delete", "drop", "restart", "deploy", "shutdown")):
        return "needs_confirmation"
    if any(word in text for word in ("background", "follow up", "long running", "prepare plan", "task")):
        return "long_running_task"
    if any(word in text for word in ("remember", "store", "save this", "note this")):
        return "needs_tool"
    if any(word in text for word in ("earlier", "history", "previous", "what did i", "context")):
        return "needs_memory"
    return "direct_answer"


def compact_context_lines(context: ContextPack) -> str:
    lines: list[str] = []
    if context.summary:
        lines.append(f"Summary: {context.summary.get('summary')}")
    for item in context.memories[:5]:
        lines.append(f"Memory: {item.get('content')}")
    for item in context.documents[:4]:
        lines.append(f"Document: {item.get('content')}")
    for item in context.recent_messages[-4:]:
        lines.append(f"{item.get('role')}: {item.get('content')}")
    return "\n".join(lines)


def fallback_answer(message: str, context: ContextPack) -> str:
    if context.memories:
        return f"Relevant memory: {context.memories[0].get('content')}"
    if context.documents:
        return f"Relevant document: {context.documents[0].get('content')}"
    return f"Received: {message[:200]}"


def extract_memory_fact(message: str) -> str:
    for prefix in ("remember that ", "save that ", "store that ", "note that "):
        lowered = message.lower()
        if prefix in lowered:
            index = lowered.index(prefix) + len(prefix)
            return message[index:].strip().rstrip(".")
    return message.strip().rstrip(".")
