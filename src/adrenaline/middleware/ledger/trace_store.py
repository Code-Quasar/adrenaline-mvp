"""Where trace events go besides the log: saved with their attempt, and live.

`EventWriter` saves every attempt event, so a run's story can be replayed.
`TraceHub` hands events to whoever is watching an attempt right now.
"""

import asyncio
import logging
from uuid import UUID

from sqlalchemy import select

from adrenaline.core.actor import Actor
from adrenaline.core.trace import TraceEvent
from adrenaline.middleware.ledger.capability import AttemptRecorder
from adrenaline.middleware.ledger.models import AttemptEvent
from adrenaline.platform.db.session import SessionFactory

_log = logging.getLogger(__name__)


class EventWriter:
    """Saves events in the background; `drain` waits for pending writes."""

    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions
        self._pending: set[asyncio.Task[None]] = set()

    def emit(self, event: TraceEvent) -> None:
        task = asyncio.get_running_loop().create_task(self._save(event))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def drain(self) -> None:
        while self._pending:
            await asyncio.gather(*list(self._pending), return_exceptions=True)

    async def _save(self, event: TraceEvent) -> None:
        if event.attempt_id is None:
            return
        try:
            async with self._sessions.begin() as session:
                session.add(
                    AttemptEvent(
                        id=event.id,
                        attempt_id=event.attempt_id,
                        at=event.at,
                        layer=event.layer,
                        name=event.name,
                        status=event.status,
                        duration_ms=event.duration_ms,
                        details=event.details,
                    )
                )
        except Exception:
            _log.exception("could not save trace event %s.%s", event.layer, event.name)


class TraceHub:
    """Live fan-out of an attempt's events to its current watchers."""

    def __init__(self) -> None:
        self._watchers: dict[UUID, set[asyncio.Queue[TraceEvent]]] = {}

    def emit(self, event: TraceEvent) -> None:
        if event.attempt_id is None:
            return
        for queue in self._watchers.get(event.attempt_id, ()):
            queue.put_nowait(event)

    def subscribe(self, attempt_id: UUID) -> asyncio.Queue[TraceEvent]:
        queue: asyncio.Queue[TraceEvent] = asyncio.Queue()
        self._watchers.setdefault(attempt_id, set()).add(queue)
        return queue

    def unsubscribe(self, attempt_id: UUID, queue: asyncio.Queue[TraceEvent]) -> None:
        watchers = self._watchers.get(attempt_id)
        if watchers is None:
            return
        watchers.discard(queue)
        if not watchers:
            del self._watchers[attempt_id]


async def load_events(
    sessions: SessionFactory, recorder: AttemptRecorder, actor: Actor, attempt_id: UUID
) -> list[TraceEvent]:
    """An attempt's saved events, oldest first. Workspace-scoped through the recorder."""
    await recorder.load(actor, attempt_id)
    async with sessions() as session:
        rows = await session.scalars(
            select(AttemptEvent)
            .where(AttemptEvent.attempt_id == attempt_id)
            .order_by(AttemptEvent.id)
        )
        return [
            TraceEvent(
                id=row.id,
                attempt_id=row.attempt_id,
                at=row.at,
                layer=row.layer,
                name=row.name,
                status=row.status,  # pyright: ignore[reportArgumentType]
                duration_ms=row.duration_ms,
                details=row.details,
            )
            for row in rows
        ]
