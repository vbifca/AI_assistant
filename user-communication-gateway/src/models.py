from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ConfirmationStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class TelegramRecipient(BaseModel):
    type: Literal["telegram"] = "telegram"
    chat_id: int


class MobileRecipient(BaseModel):
    type: Literal["mobile"] = "mobile"
    device_id: str = Field(min_length=1, max_length=128)


Recipient = Annotated[TelegramRecipient | MobileRecipient, Field(discriminator="type")]


class MessageRequest(BaseModel):
    recipient: Recipient
    text: str = Field(min_length=1, max_length=4096)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageResponse(BaseModel):
    message_id: str
    transport: Literal["telegram", "mobile"]
    accepted: bool


class ConfirmationRequest(BaseModel):
    recipient: Recipient
    text: str = Field(min_length=1, max_length=4096)
    approve_label: str = Field(default="Approve", min_length=1, max_length=32)
    reject_label: str = Field(default="Reject", min_length=1, max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConfirmationResponse(BaseModel):
    confirmation_id: UUID
    status: ConfirmationStatus


class ConfirmationState(BaseModel):
    confirmation_id: UUID
    status: ConfirmationStatus
    recipient: Recipient
    text: str
    metadata: dict[str, Any]


class MobileDeviceRegistrationRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=256)
    platform: Literal["android", "ios"] = "android"
    app_version: str | None = Field(default=None, max_length=64)


class MobileDeviceRegistrationResponse(BaseModel):
    device_id: str
    conversation_id: str
    registered: bool = True


class MobileMessageSendRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=4096)


class MobileConfirmationActionRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=128)
    action: Literal["approved", "rejected"]


class MobileInboxItem(BaseModel):
    event_id: str
    kind: Literal["message", "confirmation"]
    created_at: str
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    confirmation_id: UUID | None = None
    status: ConfirmationStatus | None = None
    approve_label: str | None = None
    reject_label: str | None = None


class MobileInboxResponse(BaseModel):
    device_id: str
    items: list[MobileInboxItem]
