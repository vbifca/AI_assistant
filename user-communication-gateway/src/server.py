import os

import uvicorn

from src.config import settings
from src.logging_config import configure_logging


def main() -> None:
    configure_logging(settings)
    uvicorn.run(
        "src.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8080")),
        log_config=None,
        proxy_headers=True,
    )


if __name__ == "__main__":
    main()
