import type { Attempt } from "../types";

interface Props {
  attempts: Attempt[];
  selected: string | null;
  onSelect: (attempt: Attempt) => void;
}

export function History({ attempts, selected, onSelect }: Props) {
  return (
    <section className="history">
      <div className="history-heading">
        <span className="eyebrow">Run history</span>
        <span>{attempts.length} attempts</span>
      </div>
      <div className="history-list">
        {attempts.length === 0 && <div className="history-empty">No generation attempts yet.</div>}
        {attempts.map((attempt) => (
          <button
            type="button"
            key={attempt.id}
            className={selected === attempt.id ? "selected" : ""}
            onClick={() => onSelect(attempt)}
          >
            <span className={`history-icon ${attempt.kind}`}>
              {attempt.kind === "keyframe" ? "◇" : "▷"}
            </span>
            <span className="history-name">
              <strong>{attempt.kind}</strong>
              <small>{attempt.id.slice(0, 8)} · {new Date(attempt.created_at).toLocaleString()}</small>
            </span>
            <span className={`status status-${attempt.simulated ? "simulated" : attempt.status}`}>{attempt.simulated ? "simulated" : attempt.status.replaceAll("_", " ")}</span>
            <span className="history-cost">${Number(attempt.actual_usd ?? attempt.estimated_usd).toFixed(3)}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
