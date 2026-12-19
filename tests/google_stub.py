"""A local stand-in for the Gemini API: canned answers, recorded requests, no network."""

import json
import os
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote

import pytest
from google.oauth2.credentials import Credentials

from adrenaline.platform.providers.google.provider import GoogleProvider


@dataclass
class Reply:
    status: int = 200
    body: dict[str, Any] | bytes = field(default_factory=dict[str, Any])
    headers: dict[str, str] = field(default_factory=dict[str, str])


@dataclass
class Seen:
    method: str
    path: str
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


type Route = Callable[[Seen, str], Reply]


@dataclass
class GoogleStub:
    """Routes match on (method, path substring), first match wins."""

    base: str = ""
    routes: list[tuple[str, str, Route]] = field(default_factory=list[tuple[str, str, Route]])
    seen: list[Seen] = field(default_factory=list[Seen])

    def on(self, method: str, path_part: str, route: Route) -> None:
        self.routes.append((method, path_part, route))

    def answer(self, method: str, path_part: str, reply: Reply) -> None:
        self.on(method, path_part, lambda _seen, _base: reply)

    def requests(self, method: str, path_part: str) -> list[Seen]:
        return [s for s in self.seen if s.method == method and path_part in s.path]

    def serve_storage(self, objects: dict[str, bytes] | None = None) -> dict[str, bytes]:
        """Cloud Storage JSON API: object reads, existence checks and uploads.

        `objects` maps object names to content; uploads are added to it.
        """
        store = objects if objects is not None else {}

        def object_name(path: str) -> str:
            return unquote(path.split("/o/", 1)[1].split("?", 1)[0])

        def download(seen: Seen, _base: str) -> Reply:
            name = object_name(seen.path)
            return (
                Reply(body=store[name]) if name in store else Reply(404, {"error": {"code": 404}})
            )

        def metadata(seen: Seen, _base: str) -> Reply:
            if "/o/" not in seen.path:
                return Reply(body={"name": "test-bucket"})
            name = object_name(seen.path)
            return (
                Reply(body={"name": name})
                if name in store
                else Reply(404, {"error": {"code": 404}})
            )

        def upload(seen: Seen, _base: str) -> Reply:
            # multipart/related: JSON metadata part, then the media part.
            parts = seen.body.split(b"\r\n\r\n")
            name = json.loads(parts[1].split(b"\r\n")[0])["name"]
            store[name] = parts[2].rsplit(b"\r\n--", 1)[0]
            return Reply(body={"name": name, "bucket": "test-bucket"})

        self.on("GET", "/download/storage/", download)
        self.on("GET", "/storage/v1/b/", metadata)
        self.on("POST", "/upload/storage/", upload)
        return store


@contextmanager
def google_stub(monkeypatch: pytest.MonkeyPatch) -> Generator[GoogleStub]:
    stub = GoogleStub()

    class Handler(BaseHTTPRequestHandler):
        def handle_any(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            seen = Seen(self.command, self.path, dict(self.headers), self.rfile.read(length))
            stub.seen.append(seen)
            route = next(
                (r for m, p, r in stub.routes if m == self.command and p in self.path), None
            )
            reply = route(seen, stub.base) if route else Reply(404, {"error": {"code": 404}})
            data = reply.body if isinstance(reply.body, bytes) else json.dumps(reply.body).encode()
            self.send_response(reply.status)
            content_type = "video/mp4" if isinstance(reply.body, bytes) else "application/json"
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            for name, value in reply.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = handle_any

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    stub.base = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", stub.base)
    try:
        yield stub
    finally:
        server.shutdown()
        server.server_close()


def stub_provider(base_url: str | None = None) -> GoogleProvider:
    """A Gemini-platform provider aimed at the local stub (or at `base_url`)."""
    base = base_url or os.environ["GOOGLE_GEMINI_BASE_URL"]
    return GoogleProvider(
        project="test-project",
        location="global",
        bucket="gs://test-bucket/lab",
        credentials=Credentials(token="test-token-not-real"),  # pyright: ignore[reportUnknownMemberType]
        timeout_ms=5_000,
        base_url=base,
        storage_endpoint=base,
    )
