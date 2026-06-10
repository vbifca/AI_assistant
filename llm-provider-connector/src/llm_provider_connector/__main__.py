import uvicorn

from llm_provider_connector.config import get_settings
from llm_provider_connector.logging import configure_logging


def main() -> None:
    configure_logging(get_settings().log_level)
    uvicorn.run(
        "llm_provider_connector.app:app",
        host="0.0.0.0",
        port=8080,
        log_config=None,
    )


if __name__ == "__main__":
    main()
