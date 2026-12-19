"""FastAPI routes for the internal Engine Console."""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from fastapi.sse import EventSourceResponse, ServerSentEvent

from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.kernel.factory import CapabilityUnavailableError
from adrenaline.kernel.modes import Mode
from adrenaline.make.inputs import BriefRejectedError
from adrenaline.middleware.approval.capability import SpendLimitError
from adrenaline.platform.assets.capability import InvalidKeyError, MissingObjectError

from .console import Console
from .schemas import (
    AttemptResponse,
    ClipBriefInput,
    ClipRunInput,
    EstimateResponse,
    KeyframeBriefInput,
    KeyframeRunInput,
    RunResponse,
    UploadResponse,
)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def create_app(console: Console) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        await console.start()
        try:
            yield
        finally:
            await console.aclose()

    app = FastAPI(
        title="Adrenaline Engine Console",
        version="0.1.0",
        lifespan=lifespan,
        max_body_size=MAX_UPLOAD_BYTES + 1024 * 1024,
    )
    router = APIRouter(prefix="/api")

    @router.get("/options")
    async def options() -> dict[str, object]:
        return console.options()

    @router.get("/engine")
    async def engine() -> dict[str, object]:
        return console.engine()

    @router.get("/engine/graph")
    async def engine_graph() -> dict[str, object]:
        return console.graph()

    @router.post("/uploads", response_model=UploadResponse, status_code=201)
    async def upload(file: Annotated[UploadFile, File()]) -> UploadResponse:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "image exceeds the 20 MB upload limit")
        uploaded = await console.upload(
            name=file.filename or "image", mime_type=file.content_type or "", data=data
        )
        return UploadResponse(
            key=uploaded.stored.key,
            name=uploaded.name,
            mime_type=uploaded.mime_type,
            bytes=uploaded.stored.size,
            sha256=uploaded.stored.sha256,
            url=f"/api/media/{uploaded.stored.key}",
        )

    @router.post("/keyframes/estimate", response_model=EstimateResponse)
    async def estimate_keyframe(brief: KeyframeBriefInput) -> EstimateResponse:
        return await console.estimate_keyframe(brief)

    @router.post("/clips/estimate", response_model=EstimateResponse)
    async def estimate_clip(brief: ClipBriefInput) -> EstimateResponse:
        return await console.estimate_clip(brief)

    @router.post("/keyframes", response_model=RunResponse, status_code=202)
    async def start_keyframe(run: KeyframeRunInput) -> RunResponse:
        attempt_id = await console.start_keyframe(run.brief, run.confirmed_usd, Mode(run.mode))
        return RunResponse(attempt_id=attempt_id)

    @router.post("/clips", response_model=RunResponse, status_code=202)
    async def start_clip(run: ClipRunInput) -> RunResponse:
        attempt_id = await console.start_clip(run.brief, run.confirmed_usd, Mode(run.mode))
        return RunResponse(attempt_id=attempt_id)

    @router.get("/attempts", response_model=list[AttemptResponse])
    async def attempts(
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[AttemptResponse]:
        return await console.recent(limit=limit)

    @router.get("/attempts/{attempt_id}", response_model=AttemptResponse)
    async def attempt(attempt_id: UUID) -> AttemptResponse:
        return await console.attempt(attempt_id)

    @router.get("/attempts/{attempt_id}/events", response_class=EventSourceResponse)
    async def events(attempt_id: UUID) -> AsyncGenerator[ServerSentEvent]:
        # Resolve visibility before response headers are sent, so missing attempts are 404s.
        await console.attempt(attempt_id)
        async for event in console.events(attempt_id):
            yield event

    @router.post("/attempts/{attempt_id}/resume", response_model=AttemptResponse, status_code=202)
    async def resume(attempt_id: UUID) -> AttemptResponse:
        return await console.resume(attempt_id)

    @router.get("/media/{key:path}", response_class=Response)
    async def media(key: str) -> Response:
        data, mime_type = await console.media_bytes(key)
        return Response(data, media_type=mime_type)

    app.include_router(router)

    @app.exception_handler(ConflictError)
    async def conflict_handler(_: Request, error: ConflictError) -> Response:
        return _error(409, str(error))

    @app.exception_handler(NotFoundError)
    async def not_found_handler(_: Request, error: NotFoundError) -> Response:
        return _error(404, str(error))

    @app.exception_handler(MissingObjectError)
    async def missing_media_handler(_: Request, error: MissingObjectError) -> Response:
        return _error(404, f"media not found: {error}")

    @app.exception_handler(InvalidKeyError)
    async def invalid_key_handler(_: Request, error: InvalidKeyError) -> Response:
        return _error(400, str(error))

    @app.exception_handler(BriefRejectedError)
    async def brief_handler(_: Request, error: BriefRejectedError) -> Response:
        return _error(422, str(error))

    @app.exception_handler(SpendLimitError)
    async def spend_handler(_: Request, error: SpendLimitError) -> Response:
        return _error(422, str(error))

    @app.exception_handler(CapabilityUnavailableError)
    async def provider_handler(_: Request, error: CapabilityUnavailableError) -> Response:
        return _error(503, str(error))

    @app.exception_handler(ValueError)
    async def value_handler(_: Request, error: ValueError) -> Response:
        return _error(422, str(error))

    return app


def _error(status: int, detail: str) -> Response:
    return Response(
        content=json.dumps({"detail": detail}),
        status_code=status,
        media_type="application/json",
    )
