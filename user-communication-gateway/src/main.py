import logging
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from src.config import settings
from src.logging_config import configure_logging
from src.models import (
    ConfirmationRequest,
    ConfirmationResponse,
    ConfirmationState,
    MessageRequest,
    MessageResponse,
    MobileConfirmationActionRequest,
    MobileDeviceRegistrationRequest,
    MobileDeviceRegistrationResponse,
    MobileInboxResponse,
    MobileMessageSendRequest,
    MobileRecipient,
    TelegramRecipient,
)
from src.storage import confirmation_store, mobile_device_store, mobile_inbox_store
from src.telegram_client import TelegramClient

configure_logging(settings)
logger = logging.getLogger(__name__)
telegram = TelegramClient(settings, confirmation_store)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await telegram.start()
    logger.info("service_started")
    try:
        yield
    finally:
        await telegram.stop()
        logger.info("service_stopped")


app = FastAPI(
    title="User Communication Gateway",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/messages", response_model=MessageResponse, status_code=202)
async def send_message(request: MessageRequest) -> MessageResponse:
    try:
        if isinstance(request.recipient, TelegramRecipient):
            message_id = await telegram.send_message(request)
            transport = "telegram"
        else:
            await _ensure_mobile_device_registered(request.recipient.device_id)
            item = await mobile_inbox_store.append(
                device_id=request.recipient.device_id,
                kind="message",
                text=request.text,
                metadata=request.metadata,
            )
            message_id = item.event_id
            transport = "mobile"
    except PermissionError as exc:
        extra = {"recipient_type": request.recipient.type}
        if isinstance(request.recipient, TelegramRecipient):
            extra["chat_id"] = request.recipient.chat_id
        else:
            extra["device_id"] = request.recipient.device_id
        logger.warning("message_recipient_rejected", extra=extra)
        raise HTTPException(status_code=403, detail="Recipient is not allowed") from exc
    except Exception as exc:
        logger.exception("message_send_failed")
        raise HTTPException(status_code=502, detail="Failed to deliver message") from exc
    logger.info("message_sent", extra={"transport": transport, "message_id": message_id})
    return MessageResponse(message_id=message_id, transport=transport, accepted=True)


@app.post("/api/v1/confirmations", response_model=ConfirmationResponse, status_code=202)
async def create_confirmation(request: ConfirmationRequest) -> ConfirmationResponse:
    state = await confirmation_store.create(request)
    try:
        if isinstance(request.recipient, TelegramRecipient):
            await telegram.send_confirmation(state.confirmation_id, request)
        else:
            await _ensure_mobile_device_registered(request.recipient.device_id)
            await mobile_inbox_store.append(
                device_id=request.recipient.device_id,
                kind="confirmation",
                text=request.text,
                metadata=request.metadata,
                confirmation_id=state.confirmation_id,
                status=state.status,
                approve_label=request.approve_label,
                reject_label=request.reject_label,
            )
    except PermissionError as exc:
        extra = {"recipient_type": request.recipient.type}
        if isinstance(request.recipient, TelegramRecipient):
            extra["chat_id"] = request.recipient.chat_id
        else:
            extra["device_id"] = request.recipient.device_id
        logger.warning("confirmation_recipient_rejected", extra=extra)
        raise HTTPException(status_code=403, detail="Recipient is not allowed") from exc
    except Exception as exc:
        logger.exception("confirmation_send_failed", extra={"confirmation_id": str(state.confirmation_id)})
        raise HTTPException(status_code=502, detail="Failed to deliver confirmation") from exc
    logger.info("confirmation_created", extra={"confirmation_id": str(state.confirmation_id)})
    return ConfirmationResponse(confirmation_id=state.confirmation_id, status=state.status)


@app.get("/api/v1/confirmations/{confirmation_id}", response_model=ConfirmationState)
async def get_confirmation(confirmation_id: UUID) -> ConfirmationState:
    state = await confirmation_store.get(confirmation_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Confirmation not found")
    return state


@app.post("/api/v1/mobile/devices/register", response_model=MobileDeviceRegistrationResponse)
async def register_mobile_device(
    request: MobileDeviceRegistrationRequest,
) -> MobileDeviceRegistrationResponse:
    record = await mobile_device_store.register(request)
    logger.info("mobile_device_registered", extra={"device_id": record.device_id, "user_id": record.user_id})
    return MobileDeviceRegistrationResponse(
        device_id=record.device_id,
        conversation_id=record.conversation_id,
    )


@app.get("/api/v1/mobile/inbox", response_model=MobileInboxResponse)
async def get_mobile_inbox(device_id: str) -> MobileInboxResponse:
    await _ensure_mobile_device_registered(device_id)
    items = await mobile_inbox_store.list_items(device_id)
    return MobileInboxResponse(device_id=device_id, items=items)


@app.post("/api/v1/mobile/messages", status_code=202)
async def send_mobile_message(request: MobileMessageSendRequest) -> dict[str, str | bool]:
    record = await _ensure_mobile_device_registered(request.device_id)
    await telegram.forward_external_user_message(
        user_id=record.user_id,
        channel="mobile",
        conversation_id=record.conversation_id,
        message=request.text,
        delivery={"type": "mobile", "device_id": record.device_id},
        metadata={"source": "mobile-app", "platform": record.platform},
    )
    logger.info("mobile_user_message_forwarded", extra={"device_id": record.device_id, "user_id": record.user_id})
    return {"accepted": True, "conversation_id": record.conversation_id}


@app.post("/api/v1/mobile/confirmations/{confirmation_id}", status_code=202)
async def resolve_mobile_confirmation(
    confirmation_id: UUID,
    request: MobileConfirmationActionRequest,
) -> ConfirmationState:
    record = await _ensure_mobile_device_registered(request.device_id)
    state = await confirmation_store.get(confirmation_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Confirmation not found")
    if not isinstance(state.recipient, MobileRecipient) or state.recipient.device_id != record.device_id:
        raise HTTPException(status_code=403, detail="Confirmation belongs to another device")
    updated = await confirmation_store.set_status(confirmation_id, state.status.__class__(request.action))
    if updated is None:
        raise HTTPException(status_code=404, detail="Confirmation not found")
    await mobile_inbox_store.update_confirmation_status(
        device_id=record.device_id,
        confirmation_id=confirmation_id,
        status=updated.status,
    )
    logger.info(
        "mobile_confirmation_resolved",
        extra={"device_id": record.device_id, "confirmation_id": str(confirmation_id), "status": updated.status.value},
    )
    return updated


async def _ensure_mobile_device_registered(device_id: str):
    record = await mobile_device_store.get(device_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Mobile device is not registered")
    return record
