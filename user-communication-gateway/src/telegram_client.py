import asyncio
import logging
from typing import Any
from uuid import UUID

import httpx

from src.config import Settings
from src.models import ConfirmationRequest, ConfirmationStatus, MessageRequest
from src.storage import ConfirmationStore

logger = logging.getLogger(__name__)
POLLING_TIMEOUT_SECONDS = 20
HTTP_TIMEOUT_SECONDS = 35


class TelegramClient:
    def __init__(self, settings: Settings, store: ConfirmationStore) -> None:
        self.settings = settings
        self.store = store
        self._offset = 0
        self._polling_task: asyncio.Task[None] | None = None
        self._client: httpx.AsyncClient | None = None
        self._orchestrator_client: httpx.AsyncClient | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.settings.telegram_bot_token)

    async def start(self) -> None:
        if not self.enabled:
            logger.warning("telegram_bot_token_missing")
            return
        self._client = httpx.AsyncClient(
            base_url=f"https://api.telegram.org/bot{self.settings.telegram_bot_token}",
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        if self.settings.assistant_orchestrator_url:
            self._orchestrator_client = httpx.AsyncClient(
                base_url=self.settings.assistant_orchestrator_url.rstrip("/"),
                timeout=self.settings.assistant_orchestrator_timeout_seconds,
            )
        if self.settings.telegram_polling_enabled:
            self._polling_task = asyncio.create_task(self._poll_updates())
            logger.info("telegram_polling_started")

    async def stop(self) -> None:
        if self._polling_task:
            self._polling_task.cancel()
            try:
                await self._polling_task
            except asyncio.CancelledError:
                pass
        if self._client:
            await self._client.aclose()
        if self._orchestrator_client:
            await self._orchestrator_client.aclose()

    async def send_message(self, request: MessageRequest) -> str:
        self._ensure_allowed_chat(request.recipient.chat_id)
        data = await self._post(
            "sendMessage",
            json={
                "chat_id": request.recipient.chat_id,
                "text": request.text,
                "disable_web_page_preview": True,
            },
        )
        return str(data["result"]["message_id"])

    async def send_confirmation(self, confirmation_id: UUID, request: ConfirmationRequest) -> str:
        self._ensure_allowed_chat(request.recipient.chat_id)
        data = await self._post(
            "sendMessage",
            json={
                "chat_id": request.recipient.chat_id,
                "text": request.text,
                "disable_web_page_preview": True,
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {
                                "text": request.approve_label,
                                "callback_data": f"confirm:{confirmation_id}:approved",
                            },
                            {
                                "text": request.reject_label,
                                "callback_data": f"confirm:{confirmation_id}:rejected",
                            },
                        ]
                    ]
                },
            },
        )
        return str(data["result"]["message_id"])

    async def _poll_updates(self) -> None:
        while True:
            try:
                data = await self._post(
                    "getUpdates",
                    json={
                        "offset": self._offset,
                        "timeout": POLLING_TIMEOUT_SECONDS,
                        "allowed_updates": ["callback_query", "message"],
                    },
                )
                for update in data.get("result", []):
                    self._offset = max(self._offset, int(update["update_id"]) + 1)
                    await self._handle_update(update)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("telegram_polling_failed")
                await asyncio.sleep(3)

    async def _handle_update(self, update: dict[str, Any]) -> None:
        callback = update.get("callback_query")
        if callback:
            user_id = callback.get("from", {}).get("id")
            if not self._is_allowed_chat(user_id):
                logger.warning("telegram_callback_rejected", extra={"chat_id": user_id})
                await self._answer_callback(callback["id"], "Access denied")
                return
            await self._handle_callback(callback)
            return

        message = update.get("message")
        if message:
            chat_id = message["chat"]["id"]
            text = message.get("text", "")
            is_start = self._is_start_command(text)
            if not self._is_allowed_chat(chat_id):
                if is_start:
                    from_user = message.get("from", {})
                    logger.warning(
                        "telegram_start_rejected",
                        extra={
                            "chat_id": chat_id,
                            "user_id": from_user.get("id"),
                            "username": from_user.get("username"),
                            "first_name": from_user.get("first_name"),
                            "last_name": from_user.get("last_name"),
                        },
                    )
                else:
                    logger.warning("telegram_message_rejected", extra={"chat_id": chat_id})
                return
        if message and is_start:
            logger.info("telegram_start_accepted", extra={"chat_id": chat_id})
            await self._post(
                "sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": f"Communication gateway connected. Your chat_id is {chat_id}.",
                },
            )
            return
        if message and text.strip():
            await self._forward_user_message(chat_id, text)

    async def _handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = callback["id"]
        data = callback.get("data", "")
        parts = data.split(":")
        if len(parts) != 3 or parts[0] != "confirm":
            await self._answer_callback(callback_id, "Unsupported action")
            return

        try:
            confirmation_id = UUID(parts[1])
            status = ConfirmationStatus(parts[2])
        except ValueError:
            await self._answer_callback(callback_id, "Invalid confirmation")
            return

        state = await self.store.set_status(confirmation_id, status)
        if state is None:
            await self._answer_callback(callback_id, "Confirmation not found")
            return

        await self._answer_callback(callback_id, f"Recorded: {status.value}")
        message = callback.get("message")
        if message:
            await self._post(
                "editMessageReplyMarkup",
                json={
                    "chat_id": message["chat"]["id"],
                    "message_id": message["message_id"],
                    "reply_markup": {"inline_keyboard": []},
                },
            )
        logger.info(
            "confirmation_status_changed",
            extra={"confirmation_id": str(confirmation_id), "status": status.value},
        )

    async def _answer_callback(self, callback_id: str, text: str) -> None:
        await self._post("answerCallbackQuery", json={"callback_query_id": callback_id, "text": text})

    async def _post(self, method: str, json: dict[str, Any]) -> dict[str, Any]:
        if not self._client:
            raise RuntimeError("Telegram client is not configured")
        response = await self._client.post(f"/{method}", json=json)
        if response.status_code >= 400:
            raise RuntimeError(
                f"Telegram API HTTP error for {method}: "
                f"status={response.status_code}, body={response.text}"
            )
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API error for {method}: {data}")
        return data

    async def _forward_user_message(self, chat_id: int, text: str) -> None:
        await self.forward_external_user_message(
            user_id=str(chat_id),
            channel="telegram",
            conversation_id=f"telegram:{chat_id}",
            message=text,
            delivery={"chat_id": chat_id},
            metadata={"source": "telegram"},
        )

    async def forward_external_user_message(
        self,
        *,
        user_id: str,
        channel: str,
        conversation_id: str,
        message: str,
        delivery: dict[str, Any],
        metadata: dict[str, Any],
    ) -> None:
        if self._orchestrator_client is None:
            logger.warning(
                "assistant_orchestrator_not_configured",
                extra={"channel": channel, "user_id": user_id},
            )
            return
        response = await self._orchestrator_client.post(
            "/v1/events/user-message",
            json={
                "user_id": user_id,
                "channel": channel,
                "conversation_id": conversation_id,
                "message": message,
                "delivery": delivery,
                "metadata": metadata,
            },
        )
        if response.status_code >= 400:
            raise RuntimeError(
                "assistant orchestrator request failed: "
                f"status={response.status_code}, body={response.text}"
            )
        logger.info("user_message_forwarded", extra={"channel": channel, "user_id": user_id})

    def _ensure_allowed_chat(self, chat_id: int) -> None:
        if not self._is_allowed_chat(chat_id):
            raise PermissionError(f"Telegram chat_id is not allowed: {chat_id}")

    def _is_allowed_chat(self, chat_id: int | None) -> bool:
        if chat_id is None:
            return False
        allowed_chat_ids = self.settings.telegram_allowed_chat_ids
        return not allowed_chat_ids or chat_id in allowed_chat_ids

    @staticmethod
    def _is_start_command(text: str) -> bool:
        command = text.strip().split(maxsplit=1)[0] if text.strip() else ""
        return command == "/start" or command.startswith("/start@")
