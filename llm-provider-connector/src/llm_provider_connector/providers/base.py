from abc import ABC, abstractmethod

from llm_provider_connector.models import ChatRequest, ChatResponse


class ProviderClient(ABC):
    @abstractmethod
    async def chat(self, request: ChatRequest, model: str, request_id: str) -> ChatResponse:
        raise NotImplementedError

