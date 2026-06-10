import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from llm_provider_connector.config import Settings, get_settings
from llm_provider_connector.logging import configure_logging
from llm_provider_connector.metrics import REQUEST_COUNT, REQUEST_LATENCY, metrics_response
from llm_provider_connector.models import ChatRequest, ChatResponse, ErrorResponse
from llm_provider_connector.providers.base import ProviderClient
from llm_provider_connector.providers.deepseek import DeepSeekClient, ProviderError
from llm_provider_connector.routing import ModelRouter


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    app.state.settings = settings
    app.state.router = ModelRouter(settings)
    app.state.provider_client = DeepSeekClient(settings) if settings.deepseek_api_key else None
    try:
        yield
    finally:
        if app.state.provider_client is not None:
            await app.state.provider_client.aclose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="LLM Provider Connector",
        version="0.1.0",
        description="Centralized internal API for routing LLM requests to provider adapters.",
        lifespan=lifespan,
        responses={
            422: {"model": ErrorResponse},
            500: {"model": ErrorResponse},
            502: {"model": ErrorResponse},
            503: {"model": ErrorResponse},
        },
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        return response

    @app.exception_handler(HTTPException)
    async def log_http_exception(request: Request, exc: HTTPException):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        error = _error_message(exc.detail)
        if exc.status_code >= 500:
            logger.warning(
                "http_request_failed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": exc.status_code,
                    "error_class": exc.__class__.__name__,
                },
            )
        return _error_response(exc.status_code, error, request_id)

    @app.exception_handler(RequestValidationError)
    async def log_validation_exception(request: Request, exc: RequestValidationError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.warning(
            "request_validation_failed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": 422,
                "error_class": exc.__class__.__name__,
                "validation_error_count": len(exc.errors()),
            },
        )
        return _error_response(422, "request validation failed", request_id)

    @app.exception_handler(Exception)
    async def log_unhandled_exception(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.exception(
            "unhandled_request_failed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": 500,
                "error_class": exc.__class__.__name__,
            },
        )
        return JSONResponse(
            status_code=500,
            content={"error": "internal server error", "request_id": request_id},
            headers={"x-request-id": request_id},
        )

    @app.get("/healthz", tags=["system"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["system"])
    async def readyz() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/configz", tags=["system"])
    async def configz(settings: Settings = Depends(get_settings)) -> dict[str, str]:
        provider_credentials = "configured" if settings.deepseek_api_key else "missing"
        return {"provider": "deepseek", "provider_credentials": provider_credentials}

    @app.get("/metrics", tags=["system"])
    async def metrics(settings: Settings = Depends(get_settings)) -> Response:
        if not settings.metrics_enabled:
            raise HTTPException(status_code=404, detail="metrics disabled")
        return Response(metrics_response(), media_type="text/plain; version=0.0.4")

    @app.post(
        "/v1/chat/completions",
        response_model=ChatResponse,
        tags=["chat"],
        summary="Create a chat completion through the selected LLM provider.",
        description=(
            "Routes a sensitive chat request to the configured provider adapter. "
            "The service logs only stable metadata and never logs message content."
        ),
        responses={
            422: {"model": ErrorResponse, "description": "Request validation failed without echoing input."},
            502: {"model": ErrorResponse, "description": "Provider request failed."},
            503: {"model": ErrorResponse, "description": "Provider credentials are not configured."},
        },
    )
    async def chat_completion(request_body: ChatRequest, request: Request) -> ChatResponse:
        _validate_payload_size(request_body, request.app.state.settings)
        request_id = request_body.request_id or request.state.request_id
        router: ModelRouter = request.app.state.router
        provider: ProviderClient | None = request.app.state.provider_client
        model = router.choose_model(request_body.task_level, request_body.model)
        started = time.perf_counter()
        status = "ok"
        token_counts: dict[str, int | None] = {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
        }
        try:
            if provider is None:
                status = "credentials_missing"
                logger.warning(
                    "provider_credentials_missing",
                    extra={
                        "provider": "deepseek",
                        "model": model,
                        "request_id": request_id,
                        "status_code": 503,
                        "error_class": "ProviderCredentialsMissing",
                    },
                )
                raise HTTPException(
                    status_code=503,
                    detail={"error": "provider credentials are not configured", "request_id": request_id},
                )
            response = await provider.chat(request_body, model=model, request_id=request_id)
            token_counts = response.usage.model_dump()
            return response
        except ProviderError as exc:
            status = "provider_error"
            logger.warning(
                "provider_request_failed",
                extra={
                    "provider": "deepseek",
                    "model": model,
                    "request_id": request_id,
                    "status_code": exc.status_code,
                    "error_class": exc.__class__.__name__,
                },
            )
            raise HTTPException(
                status_code=502,
                detail={"error": "provider request failed", "request_id": request_id},
            ) from exc
        finally:
            latency = time.perf_counter() - started
            REQUEST_COUNT.labels("deepseek", model, status).inc()
            REQUEST_LATENCY.labels("deepseek", model).observe(latency)
            logger.info(
                "llm_request_completed",
                extra={
                    "provider": "deepseek",
                    "model": model,
                    "request_id": request_id,
                    "latency_seconds": round(latency, 6),
                    "status": status,
                    **token_counts,
                },
            )

    return app


def _validate_payload_size(request: ChatRequest, settings: Settings) -> None:
    if len(request.messages) > settings.max_messages:
        raise HTTPException(status_code=422, detail=f"messages must contain at most {settings.max_messages} items")
    for message in request.messages:
        if len(message.content) > settings.max_message_chars:
            raise HTTPException(status_code=422, detail="message content exceeds configured limit")


def _error_message(detail: object) -> str:
    if isinstance(detail, dict) and isinstance(detail.get("error"), str):
        return detail["error"]
    if isinstance(detail, str):
        return detail
    return "request failed"


def _error_response(status_code: int, error: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "request_id": request_id},
        headers={"x-request-id": request_id},
    )


app = create_app()
