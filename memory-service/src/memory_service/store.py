from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, Integer, MetaData, String, Table, Text, select, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from memory_service.models import (
    ApprovalRecord,
    ApprovalWriteRequest,
    ContextRequest,
    ConversationContext,
    DocumentChunkRecord,
    DocumentSearchRequest,
    MemoryProposalWriteRequest,
    MemoryRecord,
    MemorySearchRequest,
    MemoryWriteRequest,
    MessageRecord,
    MessageWriteRequest,
    SummaryRecord,
    SummaryWriteRequest,
    TaskContextRequest,
    TaskRecord,
    TaskWriteRequest,
    ToolCallRecord,
    ToolCallWriteRequest,
)


metadata = MetaData()

conversations_table = Table(
    "conversations",
    metadata,
    Column("conversation_id", String(255), primary_key=True),
    Column("user_id", String(255), nullable=True),
    Column("channel", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

messages_table = Table(
    "messages",
    metadata,
    Column("message_id", PGUUID(as_uuid=True), primary_key=True),
    Column("conversation_id", String(255), ForeignKey("conversations.conversation_id"), nullable=False, index=True),
    Column("role", String(32), nullable=False),
    Column("content", Text, nullable=False),
    Column("channel", String(64), nullable=True),
    Column("user_id", String(255), nullable=True),
    Column("request_id", String(128), nullable=True),
    Column("trace_id", String(128), nullable=True),
    Column("metadata_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

summaries_table = Table(
    "conversation_summaries",
    metadata,
    Column("summary_id", PGUUID(as_uuid=True), primary_key=True),
    Column("conversation_id", String(255), ForeignKey("conversations.conversation_id"), nullable=False, index=True),
    Column("summary", Text, nullable=False),
    Column("source_message_count", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

memory_entries_table = Table(
    "memory_entries",
    metadata,
    Column("memory_id", PGUUID(as_uuid=True), primary_key=True),
    Column("content", Text, nullable=False),
    Column("scope", String(64), nullable=False),
    Column("user_id", String(255), nullable=True),
    Column("conversation_id", String(255), nullable=True, index=True),
    Column("tags", JSON, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("source", String(128), nullable=False),
    Column("embedding", Vector(1536), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

memory_proposals_table = Table(
    "memory_proposals",
    metadata,
    Column("proposal_id", PGUUID(as_uuid=True), primary_key=True),
    Column("content", Text, nullable=False),
    Column("scope", String(64), nullable=False),
    Column("user_id", String(255), nullable=True),
    Column("conversation_id", String(255), nullable=True, index=True),
    Column("tags", JSON, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("source", String(128), nullable=False),
    Column("embedding", Vector(1536), nullable=True),
    Column("rationale", Text, nullable=True),
    Column("status", String(32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

documents_table = Table(
    "documents",
    metadata,
    Column("document_id", PGUUID(as_uuid=True), primary_key=True),
    Column("source", String(255), nullable=True, index=True),
    Column("title", String(255), nullable=True),
    Column("metadata_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

document_chunks_table = Table(
    "document_chunks",
    metadata,
    Column("chunk_id", PGUUID(as_uuid=True), primary_key=True),
    Column("document_id", PGUUID(as_uuid=True), ForeignKey("documents.document_id"), nullable=False, index=True),
    Column("chunk_index", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("metadata_json", JSON, nullable=False),
    Column("embedding", Vector(1536), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

tool_calls_table = Table(
    "tool_calls",
    metadata,
    Column("tool_call_id", PGUUID(as_uuid=True), primary_key=True),
    Column("tool_name", String(128), nullable=False),
    Column("status", String(32), nullable=False),
    Column("conversation_id", String(255), nullable=True, index=True),
    Column("request_id", String(128), nullable=True),
    Column("trace_id", String(128), nullable=True),
    Column("summary", Text, nullable=False),
    Column("arguments_digest", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

approvals_table = Table(
    "approvals",
    metadata,
    Column("approval_id", PGUUID(as_uuid=True), primary_key=True),
    Column("conversation_id", String(255), nullable=True, index=True),
    Column("task_id", PGUUID(as_uuid=True), nullable=True, index=True),
    Column("status", String(32), nullable=False),
    Column("action_type", String(128), nullable=False),
    Column("summary", Text, nullable=False),
    Column("channel", String(64), nullable=True),
    Column("recipient", String(255), nullable=True),
    Column("request_id", String(128), nullable=True),
    Column("trace_id", String(128), nullable=True),
    Column("metadata_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

tasks_table = Table(
    "tasks",
    metadata,
    Column("task_id", PGUUID(as_uuid=True), primary_key=True),
    Column("conversation_id", String(255), nullable=True, index=True),
    Column("status", String(64), nullable=False),
    Column("kind", String(128), nullable=False),
    Column("input_summary", Text, nullable=False),
    Column("output_summary", Text, nullable=True),
    Column("request_id", String(128), nullable=True),
    Column("trace_id", String(128), nullable=True),
    Column("metadata_json", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


class Store(Protocol):
    async def ping(self) -> bool: ...
    async def save_message(self, conversation_id: str, request: MessageWriteRequest) -> MessageRecord: ...
    async def list_messages(self, conversation_id: str, limit: int) -> list[MessageRecord]: ...
    async def save_summary(self, conversation_id: str, request: SummaryWriteRequest) -> SummaryRecord: ...
    async def latest_summary(self, conversation_id: str) -> SummaryRecord | None: ...
    async def write_memory(self, request: MemoryWriteRequest) -> MemoryRecord: ...
    async def propose_memory(self, request: MemoryProposalWriteRequest) -> MemoryRecord: ...
    async def search_memories(self, request: MemorySearchRequest) -> list[MemoryRecord]: ...
    async def search_documents(self, request: DocumentSearchRequest) -> list[DocumentChunkRecord]: ...
    async def record_tool_call(self, request: ToolCallWriteRequest) -> ToolCallRecord: ...
    async def create_approval(self, request: ApprovalWriteRequest) -> ApprovalRecord: ...
    async def create_task(self, request: TaskWriteRequest) -> TaskRecord: ...
    async def get_task(self, task_id: UUID) -> TaskRecord | None: ...
    async def task_context(self, request: TaskContextRequest) -> dict[str, list[TaskRecord] | list[ApprovalRecord]]: ...
    async def conversation_context(self, conversation_id: str, request: ContextRequest) -> ConversationContext: ...


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class PostgresStore:
    database_url: str
    vector_size: int

    def __post_init__(self) -> None:
        self.engine: AsyncEngine = create_async_engine(self.database_url, future=True)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def initialize(self) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.run_sync(metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()

    async def ping(self) -> bool:
        async with self.session_factory() as session:
            await session.execute(text("SELECT 1"))
        return True

    async def save_message(self, conversation_id: str, request: MessageWriteRequest) -> MessageRecord:
        now = utcnow()
        message_id = uuid4()
        async with self.session_factory() as session:
            await self._upsert_conversation(session, conversation_id, request.user_id, request.channel, now)
            await session.execute(
                messages_table.insert().values(
                    message_id=message_id,
                    conversation_id=conversation_id,
                    role=request.role,
                    content=request.content,
                    channel=request.channel,
                    user_id=request.user_id,
                    request_id=request.request_id,
                    trace_id=request.trace_id,
                    metadata_json=request.metadata,
                    created_at=now,
                )
            )
            await session.commit()
        return MessageRecord(
            message_id=message_id,
            conversation_id=conversation_id,
            role=request.role,
            content=request.content,
            channel=request.channel,
            user_id=request.user_id,
            request_id=request.request_id,
            trace_id=request.trace_id,
            metadata=request.metadata,
            created_at=now,
        )

    async def list_messages(self, conversation_id: str, limit: int) -> list[MessageRecord]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(messages_table)
                .where(messages_table.c.conversation_id == conversation_id)
                .order_by(messages_table.c.created_at.desc())
                .limit(limit)
            )
        rows = list(result.mappings())
        return [message_from_row(row) for row in reversed(rows)]

    async def save_summary(self, conversation_id: str, request: SummaryWriteRequest) -> SummaryRecord:
        now = utcnow()
        summary_id = uuid4()
        async with self.session_factory() as session:
            await self._upsert_conversation(session, conversation_id, None, None, now)
            await session.execute(
                summaries_table.insert().values(
                    summary_id=summary_id,
                    conversation_id=conversation_id,
                    summary=request.summary,
                    source_message_count=request.source_message_count,
                    created_at=now,
                )
            )
            await session.commit()
        return SummaryRecord(
            summary_id=summary_id,
            conversation_id=conversation_id,
            summary=request.summary,
            source_message_count=request.source_message_count,
            created_at=now,
        )

    async def latest_summary(self, conversation_id: str) -> SummaryRecord | None:
        async with self.session_factory() as session:
            result = await session.execute(
                select(summaries_table)
                .where(summaries_table.c.conversation_id == conversation_id)
                .order_by(summaries_table.c.created_at.desc())
                .limit(1)
            )
        row = result.mappings().first()
        return summary_from_row(row) if row else None

    async def write_memory(self, request: MemoryWriteRequest) -> MemoryRecord:
        now = utcnow()
        memory_id = uuid4()
        async with self.session_factory() as session:
            await session.execute(
                memory_entries_table.insert().values(
                    memory_id=memory_id,
                    content=request.content,
                    scope=request.scope,
                    user_id=request.user_id,
                    conversation_id=request.conversation_id,
                    tags=request.tags,
                    confidence=request.confidence,
                    source=request.source,
                    embedding=request.embedding,
                    created_at=now,
                )
            )
            await session.commit()
        return MemoryRecord(
            memory_id=memory_id,
            content=request.content,
            scope=request.scope,
            user_id=request.user_id,
            conversation_id=request.conversation_id,
            tags=request.tags,
            confidence=request.confidence,
            source=request.source,
            created_at=now,
        )

    async def propose_memory(self, request: MemoryProposalWriteRequest) -> MemoryRecord:
        now = utcnow()
        proposal_id = uuid4()
        async with self.session_factory() as session:
            await session.execute(
                memory_proposals_table.insert().values(
                    proposal_id=proposal_id,
                    content=request.content,
                    scope=request.scope,
                    user_id=request.user_id,
                    conversation_id=request.conversation_id,
                    tags=request.tags,
                    confidence=request.confidence,
                    source=request.source,
                    embedding=request.embedding,
                    rationale=request.rationale,
                    status=request.status,
                    created_at=now,
                )
            )
            await session.commit()
        return MemoryRecord(
            memory_id=proposal_id,
            content=request.content,
            scope=request.scope,
            user_id=request.user_id,
            conversation_id=request.conversation_id,
            tags=request.tags,
            confidence=request.confidence,
            source=request.source,
            created_at=now,
        )

    async def search_memories(self, request: MemorySearchRequest) -> list[MemoryRecord]:
        async with self.session_factory() as session:
            statement = select(memory_entries_table)
            if request.conversation_id:
                statement = statement.where(memory_entries_table.c.conversation_id == request.conversation_id)
            if request.user_id:
                statement = statement.where(memory_entries_table.c.user_id == request.user_id)
            if request.scope:
                statement = statement.where(memory_entries_table.c.scope == request.scope)
            if request.query:
                statement = statement.where(memory_entries_table.c.content.ilike(f"%{request.query}%"))
            statement = statement.order_by(memory_entries_table.c.created_at.desc()).limit(request.limit)
            result = await session.execute(statement)
        return [memory_from_row(row) for row in result.mappings()]

    async def search_documents(self, request: DocumentSearchRequest) -> list[DocumentChunkRecord]:
        async with self.session_factory() as session:
            statement = (
                select(
                    document_chunks_table,
                    documents_table.c.title,
                    documents_table.c.source,
                )
                .join(documents_table, document_chunks_table.c.document_id == documents_table.c.document_id)
            )
            if request.source:
                statement = statement.where(documents_table.c.source == request.source)
            if request.query:
                statement = statement.where(document_chunks_table.c.content.ilike(f"%{request.query}%"))
            statement = statement.order_by(document_chunks_table.c.created_at.desc()).limit(request.limit)
            result = await session.execute(statement)
        return [document_from_row(row) for row in result.mappings()]

    async def record_tool_call(self, request: ToolCallWriteRequest) -> ToolCallRecord:
        now = utcnow()
        tool_call_id = uuid4()
        async with self.session_factory() as session:
            await session.execute(
                tool_calls_table.insert().values(
                    tool_call_id=tool_call_id,
                    tool_name=request.tool_name,
                    status=request.status,
                    conversation_id=request.conversation_id,
                    request_id=request.request_id,
                    trace_id=request.trace_id,
                    summary=request.summary,
                    arguments_digest=request.arguments_digest,
                    created_at=now,
                )
            )
            await session.commit()
        return ToolCallRecord(
            tool_call_id=tool_call_id,
            tool_name=request.tool_name,
            status=request.status,
            conversation_id=request.conversation_id,
            request_id=request.request_id,
            trace_id=request.trace_id,
            summary=request.summary,
            arguments_digest=request.arguments_digest,
            created_at=now,
        )

    async def create_approval(self, request: ApprovalWriteRequest) -> ApprovalRecord:
        now = utcnow()
        approval_id = uuid4()
        async with self.session_factory() as session:
            await session.execute(
                approvals_table.insert().values(
                    approval_id=approval_id,
                    conversation_id=request.conversation_id,
                    task_id=request.task_id,
                    status=request.status,
                    action_type=request.action_type,
                    summary=request.summary,
                    channel=request.channel,
                    recipient=request.recipient,
                    request_id=request.request_id,
                    trace_id=request.trace_id,
                    metadata_json=request.metadata,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
        return ApprovalRecord(
            approval_id=approval_id,
            conversation_id=request.conversation_id,
            task_id=request.task_id,
            status=request.status,
            action_type=request.action_type,
            summary=request.summary,
            channel=request.channel,
            recipient=request.recipient,
            request_id=request.request_id,
            trace_id=request.trace_id,
            metadata=request.metadata,
            created_at=now,
            updated_at=now,
        )

    async def create_task(self, request: TaskWriteRequest) -> TaskRecord:
        now = utcnow()
        task_id = uuid4()
        async with self.session_factory() as session:
            await session.execute(
                tasks_table.insert().values(
                    task_id=task_id,
                    conversation_id=request.conversation_id,
                    status=request.status,
                    kind=request.kind,
                    input_summary=request.input_summary,
                    output_summary=request.output_summary,
                    request_id=request.request_id,
                    trace_id=request.trace_id,
                    metadata_json=request.metadata,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
        return TaskRecord(
            task_id=task_id,
            conversation_id=request.conversation_id,
            status=request.status,
            kind=request.kind,
            input_summary=request.input_summary,
            output_summary=request.output_summary,
            request_id=request.request_id,
            trace_id=request.trace_id,
            metadata=request.metadata,
            created_at=now,
            updated_at=now,
        )

    async def get_task(self, task_id: UUID) -> TaskRecord | None:
        async with self.session_factory() as session:
            result = await session.execute(select(tasks_table).where(tasks_table.c.task_id == task_id))
        row = result.mappings().first()
        return task_from_row(row) if row else None

    async def task_context(self, request: TaskContextRequest) -> dict[str, list[TaskRecord] | list[ApprovalRecord]]:
        async with self.session_factory() as session:
            task_statement = select(tasks_table)
            approval_statement = select(approvals_table)
            if request.task_id:
                task_statement = task_statement.where(tasks_table.c.task_id == request.task_id)
                approval_statement = approval_statement.where(approvals_table.c.task_id == request.task_id)
            if request.conversation_id:
                task_statement = task_statement.where(tasks_table.c.conversation_id == request.conversation_id)
                approval_statement = approval_statement.where(approvals_table.c.conversation_id == request.conversation_id)
            task_statement = task_statement.order_by(tasks_table.c.updated_at.desc()).limit(request.limit)
            approval_statement = approval_statement.order_by(approvals_table.c.updated_at.desc()).limit(request.limit)
            tasks_result = await session.execute(task_statement)
            approvals_result = await session.execute(approval_statement)
        return {
            "tasks": [task_from_row(row) for row in tasks_result.mappings()],
            "approvals": [approval_from_row(row) for row in approvals_result.mappings()],
        }

    async def conversation_context(self, conversation_id: str, request: ContextRequest) -> ConversationContext:
        messages = await self.list_messages(conversation_id, request.limit_messages)
        summary = await self.latest_summary(conversation_id) if request.include_summary else None
        memories = await self.search_memories(
            MemorySearchRequest(
                query=request.query,
                embedding=request.embedding,
                conversation_id=conversation_id,
                user_id=request.user_id,
                limit=request.limit_memories,
            )
        )
        documents = await self.search_documents(
            DocumentSearchRequest(query=request.query, embedding=request.embedding, limit=request.limit_documents)
        )
        task_context = await self.task_context(TaskContextRequest(conversation_id=conversation_id, limit=request.limit_documents))
        return ConversationContext(
            conversation_id=conversation_id,
            recent_messages=messages,
            summary=summary,
            memories=memories,
            documents=documents,
            tasks=task_context["tasks"] if request.include_tasks else [],
            approvals=task_context["approvals"] if request.include_approvals else [],
        )

    async def _upsert_conversation(
        self,
        session: AsyncSession,
        conversation_id: str,
        user_id: str | None,
        channel: str | None,
        now: datetime,
    ) -> None:
        existing = await session.execute(
            select(conversations_table.c.conversation_id).where(conversations_table.c.conversation_id == conversation_id)
        )
        if existing.first():
            await session.execute(
                conversations_table.update()
                .where(conversations_table.c.conversation_id == conversation_id)
                .values(updated_at=now, user_id=user_id or conversations_table.c.user_id, channel=channel or conversations_table.c.channel)
            )
        else:
            await session.execute(
                conversations_table.insert().values(
                    conversation_id=conversation_id,
                    user_id=user_id,
                    channel=channel,
                    created_at=now,
                    updated_at=now,
                )
            )


@dataclass
class InMemoryStore:
    messages: dict[str, list[MessageRecord]]
    summaries: dict[str, list[SummaryRecord]]
    memories: list[MemoryRecord]
    documents: list[DocumentChunkRecord]
    tool_calls: list[ToolCallRecord]
    approvals: list[ApprovalRecord]
    tasks: list[TaskRecord]

    @classmethod
    def empty(cls) -> "InMemoryStore":
        return cls(messages={}, summaries={}, memories=[], documents=[], tool_calls=[], approvals=[], tasks=[])

    async def ping(self) -> bool:
        return True

    async def save_message(self, conversation_id: str, request: MessageWriteRequest) -> MessageRecord:
        record = MessageRecord(
            message_id=uuid4(),
            conversation_id=conversation_id,
            role=request.role,
            content=request.content,
            channel=request.channel,
            user_id=request.user_id,
            request_id=request.request_id,
            trace_id=request.trace_id,
            metadata=request.metadata,
            created_at=utcnow(),
        )
        self.messages.setdefault(conversation_id, []).append(record)
        return record

    async def list_messages(self, conversation_id: str, limit: int) -> list[MessageRecord]:
        return self.messages.get(conversation_id, [])[-limit:]

    async def save_summary(self, conversation_id: str, request: SummaryWriteRequest) -> SummaryRecord:
        record = SummaryRecord(
            summary_id=uuid4(),
            conversation_id=conversation_id,
            summary=request.summary,
            source_message_count=request.source_message_count,
            created_at=utcnow(),
        )
        self.summaries.setdefault(conversation_id, []).append(record)
        return record

    async def latest_summary(self, conversation_id: str) -> SummaryRecord | None:
        items = self.summaries.get(conversation_id, [])
        return items[-1] if items else None

    async def write_memory(self, request: MemoryWriteRequest) -> MemoryRecord:
        record = MemoryRecord(
            memory_id=uuid4(),
            content=request.content,
            scope=request.scope,
            user_id=request.user_id,
            conversation_id=request.conversation_id,
            tags=request.tags,
            confidence=request.confidence,
            source=request.source,
            created_at=utcnow(),
        )
        self.memories.append(record)
        return record

    async def propose_memory(self, request: MemoryProposalWriteRequest) -> MemoryRecord:
        return await self.write_memory(request)

    async def search_memories(self, request: MemorySearchRequest) -> list[MemoryRecord]:
        matches = []
        for record in self.memories:
            if request.conversation_id and record.conversation_id != request.conversation_id:
                continue
            if request.user_id and record.user_id != request.user_id:
                continue
            if request.scope and record.scope != request.scope:
                continue
            if request.query and request.query.lower() not in record.content.lower():
                continue
            matches.append(record)
        return matches[-request.limit :]

    async def search_documents(self, request: DocumentSearchRequest) -> list[DocumentChunkRecord]:
        matches = []
        for record in self.documents:
            if request.source and record.source != request.source:
                continue
            if request.query and request.query.lower() not in record.content.lower():
                continue
            matches.append(record)
        return matches[-request.limit :]

    async def record_tool_call(self, request: ToolCallWriteRequest) -> ToolCallRecord:
        record = ToolCallRecord(
            tool_call_id=uuid4(),
            tool_name=request.tool_name,
            status=request.status,
            conversation_id=request.conversation_id,
            request_id=request.request_id,
            trace_id=request.trace_id,
            summary=request.summary,
            arguments_digest=request.arguments_digest,
            created_at=utcnow(),
        )
        self.tool_calls.append(record)
        return record

    async def create_approval(self, request: ApprovalWriteRequest) -> ApprovalRecord:
        record = ApprovalRecord(
            approval_id=uuid4(),
            conversation_id=request.conversation_id,
            task_id=request.task_id,
            status=request.status,
            action_type=request.action_type,
            summary=request.summary,
            channel=request.channel,
            recipient=request.recipient,
            request_id=request.request_id,
            trace_id=request.trace_id,
            metadata=request.metadata,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.approvals.append(record)
        return record

    async def create_task(self, request: TaskWriteRequest) -> TaskRecord:
        now = utcnow()
        record = TaskRecord(
            task_id=uuid4(),
            conversation_id=request.conversation_id,
            status=request.status,
            kind=request.kind,
            input_summary=request.input_summary,
            output_summary=request.output_summary,
            request_id=request.request_id,
            trace_id=request.trace_id,
            metadata=request.metadata,
            created_at=now,
            updated_at=now,
        )
        self.tasks.append(record)
        return record

    async def get_task(self, task_id: UUID) -> TaskRecord | None:
        for record in self.tasks:
            if record.task_id == task_id:
                return record
        return None

    async def task_context(self, request: TaskContextRequest) -> dict[str, list[TaskRecord] | list[ApprovalRecord]]:
        tasks = self.tasks
        approvals = self.approvals
        if request.task_id:
            tasks = [item for item in tasks if item.task_id == request.task_id]
            approvals = [item for item in approvals if item.task_id == request.task_id]
        if request.conversation_id:
            tasks = [item for item in tasks if item.conversation_id == request.conversation_id]
            approvals = [item for item in approvals if item.conversation_id == request.conversation_id]
        return {"tasks": tasks[-request.limit :], "approvals": approvals[-request.limit :]}

    async def conversation_context(self, conversation_id: str, request: ContextRequest) -> ConversationContext:
        task_context = await self.task_context(TaskContextRequest(conversation_id=conversation_id, limit=request.limit_documents))
        return ConversationContext(
            conversation_id=conversation_id,
            recent_messages=await self.list_messages(conversation_id, request.limit_messages),
            summary=await self.latest_summary(conversation_id) if request.include_summary else None,
            memories=await self.search_memories(
                MemorySearchRequest(
                    query=request.query,
                    conversation_id=conversation_id,
                    user_id=request.user_id,
                    limit=request.limit_memories,
                )
            ),
            documents=await self.search_documents(DocumentSearchRequest(query=request.query, limit=request.limit_documents)),
            tasks=task_context["tasks"] if request.include_tasks else [],
            approvals=task_context["approvals"] if request.include_approvals else [],
        )


def message_from_row(row: Any) -> MessageRecord:
    return MessageRecord(
        message_id=row["message_id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content=row["content"],
        channel=row["channel"],
        user_id=row["user_id"],
        request_id=row["request_id"],
        trace_id=row["trace_id"],
        metadata=row["metadata_json"] or {},
        created_at=row["created_at"],
    )


def summary_from_row(row: Any) -> SummaryRecord:
    return SummaryRecord(
        summary_id=row["summary_id"],
        conversation_id=row["conversation_id"],
        summary=row["summary"],
        source_message_count=row["source_message_count"],
        created_at=row["created_at"],
    )


def memory_from_row(row: Any) -> MemoryRecord:
    return MemoryRecord(
        memory_id=row["memory_id"],
        content=row["content"],
        scope=row["scope"],
        user_id=row["user_id"],
        conversation_id=row["conversation_id"],
        tags=row["tags"] or [],
        confidence=row["confidence"],
        source=row["source"],
        created_at=row["created_at"],
    )


def document_from_row(row: Any) -> DocumentChunkRecord:
    return DocumentChunkRecord(
        chunk_id=row["chunk_id"],
        document_id=row["document_id"],
        title=row.get("title"),
        source=row.get("source"),
        chunk_index=row["chunk_index"],
        content=row["content"],
        metadata=row["metadata_json"] or {},
        created_at=row["created_at"],
    )


def tool_call_from_row(row: Any) -> ToolCallRecord:
    return ToolCallRecord(
        tool_call_id=row["tool_call_id"],
        tool_name=row["tool_name"],
        status=row["status"],
        conversation_id=row["conversation_id"],
        request_id=row["request_id"],
        trace_id=row["trace_id"],
        summary=row["summary"],
        arguments_digest=row["arguments_digest"] or {},
        created_at=row["created_at"],
    )


def approval_from_row(row: Any) -> ApprovalRecord:
    return ApprovalRecord(
        approval_id=row["approval_id"],
        conversation_id=row["conversation_id"],
        task_id=row["task_id"],
        status=row["status"],
        action_type=row["action_type"],
        summary=row["summary"],
        channel=row["channel"],
        recipient=row["recipient"],
        request_id=row["request_id"],
        trace_id=row["trace_id"],
        metadata=row["metadata_json"] or {},
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def task_from_row(row: Any) -> TaskRecord:
    return TaskRecord(
        task_id=row["task_id"],
        conversation_id=row["conversation_id"],
        status=row["status"],
        kind=row["kind"],
        input_summary=row["input_summary"],
        output_summary=row["output_summary"],
        request_id=row["request_id"],
        trace_id=row["trace_id"],
        metadata=row["metadata_json"] or {},
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )

