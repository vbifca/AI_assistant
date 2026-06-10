from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


Classification = Literal["direct_answer", "needs_memory", "needs_tool", "needs_confirmation", "long_running_task"]
TaskStatus = Literal["queued", "running", "completed", "failed", "awaiting_confirmation"]


class ErrorResponse(BaseModel):
    error: str
    request_id: str
    trace_id: str


class DeliveryTarget(BaseModel):
    type: Literal["telegram", "mobile"] = "telegram"
    chat_id: int | None = None
    device_id: str | None = None

    @model_validator(mode="after")
    def validate_target(self) -> "DeliveryTarget":
        if self.type == "telegram" and self.chat_id is None:
            raise ValueError("chat_id is required for telegram delivery")
        if self.type == "mobile" and not self.device_id:
            raise ValueError("device_id is required for mobile delivery")
        return self


class UserMessageEvent(BaseModel):
    user_id: str
    channel: str
    conversation_id: str
    message: str = Field(min_length=1)
    request_id: str | None = None
    trace_id: str | None = None
    delivery: DeliveryTarget | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskCreateRequest(BaseModel):
    user_id: str | None = None
    channel: str | None = None
    conversation_id: str | None = None
    kind: str = Field(min_length=1)
    input_text: str = Field(min_length=1)
    request_id: str | None = None
    trace_id: str | None = None
    delivery: DeliveryTarget | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskView(BaseModel):
    task_id: UUID
    conversation_id: str | None = None
    status: TaskStatus
    kind: str
    input_summary: str
    output_summary: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ActionAuditRecord(BaseModel):
    tool_name: str
    status: str
    summary: str


class OrchestratorResponse(BaseModel):
    request_id: str
    trace_id: str
    conversation_id: str | None = None
    classification: Classification
    response_text: str | None = None
    task: TaskView | None = None
    approval_id: UUID | None = None
    actions: list[ActionAuditRecord] = Field(default_factory=list)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ToolSchema(BaseModel):
    name: str
    description: str
    dangerous: bool = False


class ContextPack(BaseModel):
    conversation_id: str
    recent_messages: list[dict[str, Any]]
    summary: dict[str, Any] | None = None
    memories: list[dict[str, Any]] = Field(default_factory=list)
    documents: list[dict[str, Any]] = Field(default_factory=list)
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    approvals: list[dict[str, Any]] = Field(default_factory=list)
    candidate_tools: list[ToolSchema] = Field(default_factory=list)
    token_budget: int
