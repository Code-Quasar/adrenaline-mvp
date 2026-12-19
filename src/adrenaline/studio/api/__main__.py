"""Run the local Engine Console API on http://127.0.0.1:8000."""

import asyncio

import uvicorn

from adrenaline.bootstrap import build_kernel
from adrenaline.core.settings import Settings
from adrenaline.studio.api.app import create_app
from adrenaline.studio.api.console import Console


async def serve() -> None:
    kernel = build_kernel(Settings())  # pyright: ignore[reportCallIssue]
    app = create_app(kernel.get("studio.api", Console))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="info"))
    try:
        await server.serve()
    finally:
        await kernel.aclose()


if __name__ == "__main__":
    asyncio.run(serve())
