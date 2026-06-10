import logging
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from memory_service.config import Settings, get_settings
from memory_service.logging import configure_logging
from memory_service.models import (
    ApprovalRecord,
    ApprovalWriteRequest,
    ContextRequest,
    ConversationContext,
    DocumentChunkRecord,
    DocumentSearchRequest,
    ErrorResponse,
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
from memory_service.store import InMemoryStore, PostgresStore, Store


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    app.state.settings = settings
    if getattr(app.state, "store", None) is None:
        store = PostgresStore(settings.database_url, settings.vector_size)
        await store.initialize()
        app.state.store = store
    try:
        yield
    finally:
        store = getattr(app.state, "store", None)
        if isinstance(store, PostgresStore):
            await store.close()


def create_app(store: Store | None = None) -> FastAPI:
    app = FastAPI(
        title="Memory Service",
        version="0.1.0",
        description="Central storage service for assistant dialogue history, summaries, memory, and task audit records.",
        lifespan=lifespan,
        responses={422: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    if store is not None:
        app.state.store = store

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        trace_id = request.headers.get("x-trace-id") or request_id
        request.state.request_id = request_id
        request.state.trace_id = trace_id
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        response.headers["x-trace-id"] = trace_id
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        return error_response(exc.status_code, _error_message(exc.detail), request)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        logger.warning(
            "request_validation_failed",
            extra={
                "request_id": request.state.request_id,
                "trace_id": request.state.trace_id,
                "path": request.url.path,
                "status_code": 422,
                "error_class": exc.__class__.__name__,
            },
        )
        return error_response(422, "request validation failed", request)

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        logger.exception(
            "unhandled_request_failed",
            extra={
                "request_id": request.state.request_id,
                "trace_id": request.state.trace_id,
                "path": request.url.path,
                "status_code": 500,
                "error_class": exc.__class__.__name__,
            },
        )
        return error_response(500, "internal server error", request)

    @app.get("/healthz", tags=["system"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["system"])
    async def readyz(store: Store = Depends(get_store)) -> dict[str, str]:
        await store.ping()
        return {"status": "ready"}

    @app.get("/configz", tags=["system"])
    async def configz(settings: Settings = Depends(get_settings)) -> dict[str, int | str]:
        return {
            "service": settings.service_name,
            "vector_size": settings.vector_size,
            "default_search_limit": settings.default_search_limit,
        }

    @app.post("/v1/conversations/{conversation_id}/messages", response_model=MessageRecord, tags=["conversations"])
    async def add_message(conversation_id: str, payload: MessageWriteRequest, store: Store = Depends(get_store)) -> MessageRecord:
        return await store.save_message(conversation_id, payload)

    @app.get("/v1/conversations/{conversation_id}/messages", response_model=list[MessageRecord], tags=["conversations"])
    async def list_messages(conversation_id: str, limit: int = 20, store: Store = Depends(get_store)) -> list[MessageRecord]:
        return await store.list_messages(conversation_id, limit)

    @app.post("/v1/conversations/{conversation_id}/summaries", response_model=SummaryRecord, tags=["conversations"])
    async def save_summary(conversation_id: str, payload: SummaryWriteRequest, store: Store = Depends(get_store)) -> SummaryRecord:
        return await store.save_summary(conversation_id, payload)

    @app.post("/v1/conversations/{conversation_id}/context", response_model=ConversationContext, tags=["conversations"])
    async def conversation_context(
        conversation_id: str,
        payload: ContextRequest,
        store: Store = Depends(get_store),
    ) -> ConversationContext:
        return await store.conversation_context(conversation_id, payload)

    @app.post("/v1/memories/search", response_model=list[MemoryRecord], tags=["memory"])
    async def search_memories(payload: MemorySearchRequest, store: Store = Depends(get_store)) -> list[MemoryRecord]:
        return await store.search_memories(payload)

    @app.post("/v1/memories", response_model=MemoryRecord, tags=["memory"])
    async def write_memory(payload: MemoryWriteRequest, store: Store = Depends(get_store)) -> MemoryRecord:
        return await store.write_memory(payload)

    @app.post("/v1/memories/proposals", response_model=MemoryRecord, tags=["memory"])
    async def propose_memory(payload: MemoryProposalWriteRequest, store: Store = Depends(get_store)) -> MemoryRecord:
        return await store.propose_memory(payload)

    @app.post("/v1/documents/search", response_model=list[DocumentChunkRecord], tags=["documents"])
    async def search_documents(payload: DocumentSearchRequest, store: Store = Depends(get_store)) -> list[DocumentChunkRecord]:
        return await store.search_documents(payload)

    @app.post("/v1/tool-calls", response_model=ToolCallRecord, tags=["audit"])
    async def record_tool_call(payload: ToolCallWriteRequest, store: Store = Depends(get_store)) -> ToolCallRecord:
        return await store.record_tool_call(payload)

    @app.post("/v1/approvals", response_model=ApprovalRecord, tags=["audit"])
    async def create_approval(payload: ApprovalWriteRequest, store: Store = Depends(get_store)) -> ApprovalRecord:
        return await store.create_approval(payload)

    @app.post("/v1/tasks", response_model=TaskRecord, tags=["tasks"])
    async def create_task(payload: TaskWriteRequest, store: Store = Depends(get_store)) -> TaskRecord:
        return await store.create_task(payload)

    @app.get("/v1/tasks/{task_id}", response_model=TaskRecord, tags=["tasks"])
    async def get_task(task_id: uuid.UUID, store: Store = Depends(get_store)) -> TaskRecord:
        task = await store.get_task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return task

    @app.post("/v1/tasks/context", tags=["tasks"])
    async def task_context(payload: TaskContextRequest, store: Store = Depends(get_store)) -> dict[str, list[TaskRecord] | list[ApprovalRecord]]:
        return await store.task_context(payload)

    return app


def get_store(request: Request) -> Store:
    return request.app.state.store


def _error_message(detail: object) -> str:
    if isinstance(detail, str):
        return detail
    return "request failed"


def error_response(status_code: int, error: str, request: Request) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    trace_id = getattr(request.state, "trace_id", request_id)
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "request_id": request_id, "trace_id": trace_id},
        headers={"x-request-id": request_id, "x-trace-id": trace_id},
    )


app = create_app()

