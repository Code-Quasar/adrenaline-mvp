"""The engine trace: what each component is doing, as structured events.

Every engine component reports its steps here (`event` for a fact, `step`
for timed work). Events belong to a run: a run starts before anything is
recorded (compiling, pricing) and is attached to its attempt once the attempt
exists, so a run's full story is kept with the attempt.

Events always go to the log. Sinks registered with `add_sink` (the live hub,
the event store) receive only events attached to an attempt.

Details are made JSON-safe, long strings are cut, and the configured
redactor masks secrets, so the trace can be shown in a browser. Media bytes
never belong in details: report sizes and paths.
"""

import json
import logging
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel

from adrenaline.core.ids import new_id
from adrenaline.core.logging import Redactor

type Status = Literal["info", "start", "ok", "error"]

MAX_STRING = 4000
_log = logging.getLogger("adrenaline.trace")


@dataclass(frozen=True, slots=True)
class TraceEvent:
    id: UUID
    attempt_id: UUID | None
    at: datetime
    layer: str
    name: str
    status: Status
    duration_ms: float | None
    details: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "attempt_id": str(self.attempt_id) if self.attempt_id else None,
            "at": self.at.isoformat(),
            "layer": self.layer,
            "name": self.name,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "details": self.details,
        }

    @property
    def final(self) -> bool:
        """True for the event that ends an attempt's story."""
        return bool(self.details.get("final"))


class TraceSink(Protocol):
    def emit(self, event: TraceEvent) -> None: ...


@dataclass(slots=True)
class _Run:
    attempt_id: UUID | None = None
    pending: list[TraceEvent] = field(default_factory=list[TraceEvent])


_current: ContextVar[_Run | None] = ContextVar("adrenaline_trace_run", default=None)
_sinks: list[TraceSink] = []
_redactor = Redactor()


def configure(redactor: Redactor) -> None:
    global _redactor
    _redactor = redactor


def add_sink(sink: TraceSink) -> None:
    _sinks.append(sink)


def remove_sink(sink: TraceSink) -> None:
    if sink in _sinks:
        _sinks.remove(sink)


@contextmanager
def run(attempt_id: UUID | None = None) -> Generator[None]:
    """Start a run. Events before `attach` are held and then given the attempt."""
    token = _current.set(_Run(attempt_id=attempt_id))
    try:
        yield
    finally:
        _current.reset(token)


def attach(attempt_id: UUID) -> None:
    current = _current.get()
    if current is None or current.attempt_id is not None:
        return
    current.attempt_id = attempt_id
    pending, current.pending = current.pending, []
    for held in pending:
        _deliver(_with_attempt(held, attempt_id))


def event(layer: str, name: str, *, status: Status = "info", **details: Any) -> None:
    _record(layer, name, status, None, details)


@contextmanager
def step(layer: str, name: str, **details: Any) -> Generator[dict[str, Any]]:
    """Timed work. Yields a dict the step fills with its results."""
    _record(layer, name, "start", None, details)
    result: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        yield result
    except BaseException as error:
        elapsed = (time.perf_counter() - started) * 1000
        _record(layer, name, "error", elapsed, {**result, "error": _describe(error)})
        raise
    _record(layer, name, "ok", (time.perf_counter() - started) * 1000, result)


def _record(
    layer: str, name: str, status: Status, duration_ms: float | None, details: Mapping[str, Any]
) -> None:
    current = _current.get()
    item = TraceEvent(
        id=new_id(),
        attempt_id=current.attempt_id if current else None,
        at=datetime.now(UTC),
        layer=layer,
        name=name,
        status=status,
        duration_ms=round(duration_ms, 1) if duration_ms is not None else None,
        details={key: _safe(value) for key, value in details.items()},
    )
    _log.info(
        "%s.%s %s%s %s",
        layer,
        name,
        status,
        f" {item.duration_ms}ms" if item.duration_ms is not None else "",
        json.dumps(item.details, ensure_ascii=False),
    )
    if current is None:
        return
    if current.attempt_id is None:
        current.pending.append(item)
    else:
        _deliver(item)


def _deliver(item: TraceEvent) -> None:
    for sink in list(_sinks):
        try:
            sink.emit(item)
        except Exception:  # a broken sink must never break the engine
            _log.exception("trace sink failed")


def _with_attempt(item: TraceEvent, attempt_id: UUID) -> TraceEvent:
    return TraceEvent(
        id=item.id,
        attempt_id=attempt_id,
        at=item.at,
        layer=item.layer,
        name=item.name,
        status=item.status,
        duration_ms=item.duration_ms,
        details=item.details,
    )


def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def _safe(value: Any) -> Any:
    """JSON-safe, size-capped and redacted."""
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        text = _redactor(value)
        return text if len(text) <= MAX_STRING else text[:MAX_STRING] + "…"
    if isinstance(value, bytes | bytearray):
        return f"<{len(value)} bytes>"
    if isinstance(value, Enum):
        return _safe(value.value)
    if isinstance(value, Decimal | UUID | Path | datetime | date):
        return _safe(str(value))
    if isinstance(value, BaseModel):
        return _safe(value.model_dump(mode="json"))
    if is_dataclass(value) and not isinstance(value, type):
        return _safe(asdict(value))
    if isinstance(value, Mapping):
        items: Mapping[object, object] = value  # pyright: ignore[reportUnknownVariableType]
        return {str(k): _safe(v) for k, v in items.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_safe(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    fallback: object = value
    return _safe(str(fallback))
