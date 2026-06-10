from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


ConversationRole = Literal["system", "user", "assistant", "tool"]
TaskStatus = Literal["queued", "running", "completed", "failed", "awaiting_confirmation"]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired"]
ToolStatus = Literal["started", "completed", "failed", "awaiting_confirmation"]


class ErrorResponse(BaseModel):
    error: str
    request_id: str
    trace_id: str


class MessageWriteRequest(BaseModel):
    role: ConversationRole
    content: str = Field(min_length=1)
    channel: str | None = None
    user_id: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageRecord(BaseModel):
    message_id: UUID
    conversation_id: str
    role: ConversationRole
    content: str
    channel: str | None = None
    user_id: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class SummaryWriteRequest(BaseModel):
    summary: str = Field(min_length=1)
    source_message_count: int = Field(ge=1)
    request_id: str | None = None
    trace_id: str | None = None


class SummaryRecord(BaseModel):
    summary_id: UUID
    conversation_id: str
    summary: str
    source_message_count: int
    created_at: datetime


class MemoryWriteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    content: str = Field(min_length=1)
    scope: str = Field(default="conversation")
    user_id: str | None = None
    conversation_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0, le=1)
    source: str = Field(default="orchestrator")
    embedding: list[float] | None = Field(default=None)


class MemoryProposalWriteRequest(MemoryWriteRequest):
    rationale: str | None = None
    status: Literal["proposed", "accepted", "rejected"] = "proposed"


class MemoryRecord(BaseModel):
    memory_id: UUID
    content: str
    scope: str
    user_id: str | None = None
    conversation_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    confidence: float
    source: str
    created_at: datetime


class MemorySearchRequest(BaseModel):
    query: str | None = None
    embedding: list[float] | None = None
    conversation_id: str | None = None
    user_id: str | None = None
    scope: str | None = None
    limit: int = Field(default=5, ge=1, le=25)


class DocumentChunkRecord(BaseModel):
    chunk_id: UUID
    document_id: UUID
    title: str | None = None
    source: str | None = None
    chunk_index: int
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DocumentSearchRequest(BaseModel):
    query: str | None = None
    embedding: list[float] | None = None
    source: str | None = None
    limit: int = Field(default=5, ge=1, le=25)


class ToolCallWriteRequest(BaseModel):
    tool_name: str = Field(min_length=1)
    status: ToolStatus
    conversation_id: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    summary: str = Field(min_length=1)
    arguments_digest: dict[str, Any] = Field(default_factory=dict)


class ToolCallRecord(BaseModel):
    tool_call_id: UUID
    tool_name: str
    status: ToolStatus
    conversation_id: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    summary: str
    arguments_digest: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ApprovalWriteRequest(BaseModel):
    conversation_id: str | None = None
    task_id: UUID | None = None
    status: ApprovalStatus = "pending"
    action_type: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    channel: str | None = None
    recipient: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApprovalRecord(BaseModel):
    approval_id: UUID
    conversation_id: str | None = None
    task_id: UUID | None = None
    status: ApprovalStatus
    action_type: str
    summary: str
    channel: str | None = None
    recipient: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class TaskWriteRequest(BaseModel):
    conversation_id: str | None = None
    status: TaskStatus = "queued"
    kind: str = Field(min_length=1)
    input_summary: str = Field(min_length=1)
    output_summary: str | None = None
    request_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskRecord(BaseModel):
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


class TaskContextRequest(BaseModel):
    conversation_id: str | None = None
    task_id: UUID | None = None
    limit: int = Field(default=5, ge=1, le=25)


class ContextRequest(BaseModel):
    query: str | None = None
    embedding: list[float] | None = None
    limit_messages: int = Field(default=12, ge=1, le=50)
    limit_memories: int = Field(default=5, ge=1, le=25)
    limit_documents: int = Field(default=5, ge=1, le=25)
    include_summary: bool = True
    include_tasks: bool = True
    include_approvals: bool = True
    user_id: str | None = None


class ConversationContext(BaseModel):
    conversation_id: str
    recent_messages: list[MessageRecord]
    summary: SummaryRecord | None = None
    memories: list[MemoryRecord] = Field(default_factory=list)
    documents: list[DocumentChunkRecord] = Field(default_factory=list)
    tasks: list[TaskRecord] = Field(default_factory=list)
    approvals: list[ApprovalRecord] = Field(default_factory=list)

