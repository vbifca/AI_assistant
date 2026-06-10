from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

from assistant_orchestrator.models import ChatMessage, DeliveryTarget


class ClientError(RuntimeError):
    pass


@dataclass
class MemoryServiceClient:
    base_url: str
    http: httpx.AsyncClient

    async def save_message(self, conversation_id: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/conversations/{conversation_id}/messages", json=payload, headers=headers)
        return await _json_response(response)

    async def save_summary(self, conversation_id: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/conversations/{conversation_id}/summaries", json=payload, headers=headers)
        return await _json_response(response)

    async def conversation_context(self, conversation_id: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/conversations/{conversation_id}/context", json=payload, headers=headers)
        return await _json_response(response)

    async def propose_memory(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/memories/proposals", json=payload, headers=headers)
        return await _json_response(response)

    async def record_tool_call(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/tool-calls", json=payload, headers=headers)
        return await _json_response(response)

    async def create_approval(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/approvals", json=payload, headers=headers)
        return await _json_response(response)

    async def create_task(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(f"{self.base_url}/v1/tasks", json=payload, headers=headers)
        return await _json_response(response)

    async def get_task(self, task_id: UUID, headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.get(f"{self.base_url}/v1/tasks/{task_id}", headers=headers)
        return await _json_response(response)


@dataclass
class GatewayClient:
    base_url: str
    http: httpx.AsyncClient

    async def send_message(self, target: DeliveryTarget, text: str, metadata: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        response = await self.http.post(
            f"{self.base_url}/api/v1/messages",
            json={"recipient": self._recipient_payload(target), "text": text, "metadata": metadata},
            headers=headers,
        )
        return await _json_response(response)

    async def send_confirmation(
        self,
        target: DeliveryTarget,
        text: str,
        metadata: dict[str, Any],
        headers: dict[str, str],
    ) -> dict[str, Any]:
        response = await self.http.post(
            f"{self.base_url}/api/v1/confirmations",
            json={"recipient": self._recipient_payload(target), "text": text, "metadata": metadata},
            headers=headers,
        )
        return await _json_response(response)

    @staticmethod
    def _recipient_payload(target: DeliveryTarget) -> dict[str, Any]:
        if target.type == "mobile":
            return {"type": "mobile", "device_id": target.device_id}
        return {"type": "telegram", "chat_id": target.chat_id}


@dataclass
class LLMConnectorClient:
    base_url: str
    http: httpx.AsyncClient

    async def chat(self, task_level: str, messages: list[ChatMessage], request_id: str, headers: dict[str, str]) -> str:
        response = await self.http.post(
            f"{self.base_url}/v1/chat/completions",
            json={
                "task_level": task_level,
                "messages": [message.model_dump() for message in messages],
                "temperature": 0.2,
                "request_id": request_id,
            },
            headers=headers,
        )
        payload = await _json_response(response)
        return str(payload["content"])


async def _json_response(response: httpx.Response) -> dict[str, Any]:
    if response.status_code >= 400:
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise ClientError(f"{response.status_code} response from upstream") from exc
        raise ClientError(str(payload.get("error") or payload))
    return response.json()
