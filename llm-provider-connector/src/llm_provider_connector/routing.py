from llm_provider_connector.config import Settings, TaskLevel


class ModelRouter:
    def __init__(self, settings: Settings):
        self._settings = settings

    def choose_model(self, task_level: TaskLevel, explicit_model: str | None = None) -> str:
        if explicit_model:
            return explicit_model
        return self._settings.model_for_level(task_level)

