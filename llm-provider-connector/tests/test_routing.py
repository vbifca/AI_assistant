from pydantic import SecretStr

from llm_provider_connector.config import Settings
from llm_provider_connector.routing import ModelRouter


def test_routes_task_levels_to_configured_models() -> None:
    router = ModelRouter(
        Settings(
            deepseek_api_key=SecretStr("test-key"),
            model_fast="deepseek-lite",
            model_balanced="deepseek-chat",
            model_powerful="deepseek-reasoner",
        )
    )

    assert router.choose_model("fast") == "deepseek-lite"
    assert router.choose_model("balanced") == "deepseek-chat"
    assert router.choose_model("powerful") == "deepseek-reasoner"


def test_explicit_model_override_wins() -> None:
    router = ModelRouter(Settings(deepseek_api_key=SecretStr("test-key")))

    assert router.choose_model("fast", explicit_model="deepseek-custom") == "deepseek-custom"

