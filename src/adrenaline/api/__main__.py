"""Run the local Engine Console API on http://127.0.0.1:8000."""

import asyncio

import uvicorn

from adrenaline.api.app import create_app
from adrenaline.api.console import build_console
from adrenaline.bootstrap import build_engine_room
from adrenaline.core.settings import Settings


async def serve() -> None:
    room = build_engine_room(Settings())  # pyright: ignore[reportCallIssue]
    app = create_app(build_console(room))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="info"))
    try:
        await server.serve()
    finally:
        await room.aclose()


if __name__ == "__main__":
    asyncio.run(serve())
