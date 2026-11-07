"""Starts the local API. Run by `momllm serve`."""

import logging
import os

import uvicorn

from momllm.api.app import create_app
from momllm.config import load_settings


def main() -> None:
    os.environ["OTEL_SDK_DISABLED"] = "true"
    settings = load_settings()
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=settings.logs_dir / "momllm.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its URLs would fill the log
    uvicorn.run(
        create_app(settings),
        host=settings.api.host,
        port=settings.api.port,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
