import { useEffect, useRef, useState } from "react";
import type { TraceEvent } from "../types";

interface Props {
  attemptId: string | null;
  revision: number;
  onFinal: () => void;
}

export function TracePanel({ attemptId, revision, onFinal }: Props) {
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const finalCalled = useRef(false);

  useEffect(() => {
    setEvents([]);
    setConnected(false);
    finalCalled.current = false;
    if (!attemptId) return;
    const source = new EventSource(`/api/attempts/${attemptId}/events`);
    source.onopen = () => setConnected(true);
    source.addEventListener("trace", (raw) => {
      const event = JSON.parse((raw as MessageEvent<string>).data) as TraceEvent;
      setEvents((current) => current.some((item) => item.id === event.id) ? current : [...current, event]);
    });
    source.addEventListener("complete", () => {
      if (!finalCalled.current) {
        finalCalled.current = true;
        source.close();
        setConnected(false);
        onFinal();
      }
    });
    source.onerror = () => setConnected(false);
    return () => source.close();
  }, [attemptId, revision, onFinal]);

  return (
    <section className="trace-panel panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">Execution</span>
          <h2>Engine trace</h2>
        </div>
        <div className="trace-meta">
          {attemptId && <code>{attemptId.slice(0, 8)}</code>}
          <span className={`connection ${connected ? "live" : ""}`}>{connected ? "Live" : events.length ? "Saved" : "Idle"}</span>
        </div>
      </div>
      <div className="trace-list">
        {!attemptId && <EmptyTrace />}
        {attemptId && events.length === 0 && <div className="trace-loading">Waiting for engine events…</div>}
        {events.map((event) => <TraceRow key={event.id} event={event} />)}
      </div>
    </section>
  );
}

function TraceRow({ event }: { event: TraceEvent }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`trace-row ${event.status}`}>
      <button type="button" className="trace-summary" onClick={() => setOpen((value) => !value)}>
        <span className="trace-dot" />
        <time>{new Date(event.at).toLocaleTimeString([], { hour12: false })}</time>
        <span className="trace-layer">{event.layer}</span>
        <strong>{event.name}</strong>
        {event.duration_ms !== null && <span className="duration">{event.duration_ms.toFixed(0)} ms</span>}
        <span className="disclosure">{open ? "−" : "+"}</span>
      </button>
      {open && <pre>{JSON.stringify(event.details, null, 2)}</pre>}
    </div>
  );
}

function EmptyTrace() {
  return (
    <div className="trace-empty">
      <div className="trace-orbit"><span /><span /><span /></div>
      <strong>No run selected</strong>
      <p>Estimate and generate, or open a past attempt to replay its complete trace.</p>
    </div>
  );
}
