import asyncio
from datetime import datetime, UTC
from uuid import UUID, uuid4

from pydantic import BaseModel

from src.models import (
    ConfirmationRequest,
    ConfirmationState,
    ConfirmationStatus,
    MobileDeviceRegistrationRequest,
    MobileInboxItem,
)


class ConfirmationStore:
    def __init__(self) -> None:
        self._items: dict[UUID, ConfirmationState] = {}
        self._lock = asyncio.Lock()

    async def create(self, request: ConfirmationRequest) -> ConfirmationState:
        async with self._lock:
            confirmation_id = uuid4()
            state = ConfirmationState(
                confirmation_id=confirmation_id,
                status=ConfirmationStatus.pending,
                recipient=request.recipient,
                text=request.text,
                metadata=request.metadata,
            )
            self._items[confirmation_id] = state
            return state

    async def get(self, confirmation_id: UUID) -> ConfirmationState | None:
        async with self._lock:
            return self._items.get(confirmation_id)

    async def set_status(
        self,
        confirmation_id: UUID,
        status: ConfirmationStatus,
    ) -> ConfirmationState | None:
        async with self._lock:
            state = self._items.get(confirmation_id)
            if state is None:
                return None
            updated = state.model_copy(update={"status": status})
            self._items[confirmation_id] = updated
            return updated


confirmation_store = ConfirmationStore()


class MobileDeviceRecord(BaseModel):
    device_id: str
    user_id: str
    conversation_id: str
    device_name: str | None = None
    platform: str
    app_version: str | None = None


class MobileDeviceStore:
    def __init__(self) -> None:
        self._items: dict[str, MobileDeviceRecord] = {}
        self._lock = asyncio.Lock()

    async def register(self, request: MobileDeviceRegistrationRequest) -> MobileDeviceRecord:
        async with self._lock:
            record = MobileDeviceRecord(
                device_id=request.device_id,
                user_id=request.user_id,
                conversation_id=f"mobile:{request.device_id}",
                device_name=request.device_name,
                platform=request.platform,
                app_version=request.app_version,
            )
            self._items[request.device_id] = record
            return record

    async def get(self, device_id: str) -> MobileDeviceRecord | None:
        async with self._lock:
            return self._items.get(device_id)


class MobileInboxStore:
    def __init__(self) -> None:
        self._items: dict[str, list[MobileInboxItem]] = {}
        self._lock = asyncio.Lock()

    async def append(
        self,
        *,
        device_id: str,
        kind: str,
        text: str,
        metadata: dict[str, object],
        confirmation_id: UUID | None = None,
        status: ConfirmationStatus | None = None,
        approve_label: str | None = None,
        reject_label: str | None = None,
    ) -> MobileInboxItem:
        async with self._lock:
            item = MobileInboxItem(
                event_id=str(uuid4()),
                kind=kind,
                created_at=datetime.now(UTC).isoformat(),
                text=text,
                metadata=dict(metadata),
                confirmation_id=confirmation_id,
                status=status,
                approve_label=approve_label,
                reject_label=reject_label,
            )
            self._items.setdefault(device_id, []).append(item)
            return item

    async def list_items(self, device_id: str) -> list[MobileInboxItem]:
        async with self._lock:
            return list(self._items.get(device_id, []))

    async def update_confirmation_status(
        self,
        *,
        device_id: str,
        confirmation_id: UUID,
        status: ConfirmationStatus,
    ) -> None:
        async with self._lock:
            items = self._items.get(device_id, [])
            for index, item in enumerate(items):
                if item.confirmation_id == confirmation_id:
                    items[index] = item.model_copy(update={"status": status})


mobile_device_store = MobileDeviceStore()
mobile_inbox_store = MobileInboxStore()
