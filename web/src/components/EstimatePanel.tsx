import type { Estimate } from "../types";

interface Props {
  estimate: Estimate | null;
  busy: "estimate" | "generate" | null;
  disabled: boolean;
  error: string | null;
  onEstimate: () => void;
  onGenerate: () => void;
  onPlan: () => void;
}

export function EstimatePanel({ estimate, busy, disabled, error, onEstimate, onGenerate, onPlan }: Props) {
  return (
    <section className="estimate-panel">
      {estimate ? (
        <details className="compiled-request">
          <summary>
            <span>Compiled request</span>
            <code>{estimate.fingerprint.slice(0, 10)}</code>
          </summary>
          <pre>{JSON.stringify(estimate.request, null, 2)}</pre>
        </details>
      ) : (
        <div className="estimate-empty">Estimate to inspect the exact provider request before spending.</div>
      )}
      {error && <div className="callout error">{error}</div>}
      <div className="estimate-actions">
        <div>
          <span className="eyebrow">Provider estimate</span>
          <strong>{estimate ? money(estimate.estimated_usd) : "—"}</strong>
          {estimate && <small>{estimate.model_name}</small>}
        </div>
        <button className="secondary-button" type="button" disabled={disabled || busy !== null} onClick={onEstimate}>
          {busy === "estimate" ? "Estimating…" : estimate ? "Re-estimate" : "Estimate"}
        </button>
        <button
          className="secondary-button"
          type="button"
          title="Record the exact request and price and send nothing"
          disabled={!estimate || busy !== null}
          onClick={onPlan}
        >
          Plan $0
        </button>
        <button className="primary-button" type="button" disabled={!estimate || busy !== null} onClick={onGenerate}>
          {busy === "generate" ? "Starting…" : `Generate ${estimate ? money(estimate.estimated_usd) : ""}`}
        </button>
      </div>
    </section>
  );
}

const money = (value: string) => `$${Number(value).toFixed(Number(value) < 0.1 ? 3 : 2)}`;
