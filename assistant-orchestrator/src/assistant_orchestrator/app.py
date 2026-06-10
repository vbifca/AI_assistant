import logging
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from assistant_orchestrator.clients import GatewayClient, LLMConnectorClient, MemoryServiceClient
from assistant_orchestrator.config import Settings, get_settings
from assistant_orchestrator.logging import configure_logging
from assistant_orchestrator.models import ErrorResponse, OrchestratorResponse, TaskCreateRequest, TaskView, UserMessageEvent
from assistant_orchestrator.orchestration import OrchestratorService


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    app.state.settings = settings
    if getattr(app.state, "service", None) is None:
        http = httpx.AsyncClient(timeout=settings.http_timeout_seconds)
        app.state.http = http
        app.state.service = OrchestratorService(
            settings=settings,
            memory_client=MemoryServiceClient(settings.memory_service_url, http),
            llm_client=LLMConnectorClient(settings.llm_connector_url, http),
            gateway_client=GatewayClient(settings.gateway_url, http),
        )
    try:
        yield
    finally:
        http = getattr(app.state, "http", None)
        if http is not None:
            await http.aclose()


def create_app(service: OrchestratorService | None = None) -> FastAPI:
    app = FastAPI(
        title="Assistant Orchestrator",
        version="0.1.0",
        description="Central coordinator between user channels, memory, LLM routing, and internal tools.",
        lifespan=lifespan,
        responses={422: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    if service is not None:
        app.state.service = service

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
    async def readyz() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/configz", tags=["system"])
    async def configz(settings: Settings = Depends(get_settings)) -> dict[str, str | int]:
        return {
            "service": settings.service_name,
            "memory_service_url": settings.memory_service_url,
            "llm_connector_url": settings.llm_connector_url,
            "gateway_url": settings.gateway_url,
            "max_action_steps": settings.max_action_steps,
        }

    @app.post("/v1/events/user-message", response_model=OrchestratorResponse, tags=["workflow"])
    async def user_message(event: UserMessageEvent, request: Request, service: OrchestratorService = Depends(get_service)) -> OrchestratorResponse:
        headers = request_headers(request)
        return await service.handle_user_message(event, headers)

    @app.post("/v1/tasks", response_model=OrchestratorResponse, tags=["workflow"])
    async def create_task(payload: TaskCreateRequest, request: Request, service: OrchestratorService = Depends(get_service)) -> OrchestratorResponse:
        headers = request_headers(request)
        return await service.create_task_from_request(payload, headers)

    @app.get("/v1/tasks/{task_id}", response_model=TaskView, tags=["workflow"])
    async def get_task(task_id: uuid.UUID, request: Request, service: OrchestratorService = Depends(get_service)) -> TaskView:
        headers = request_headers(request)
        return await service.get_task(task_id, headers)

    return app


def get_service(request: Request) -> OrchestratorService:
    return request.app.state.service


def request_headers(request: Request) -> dict[str, str]:
    return {"x-request-id": request.state.request_id, "x-trace-id": request.state.trace_id}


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

