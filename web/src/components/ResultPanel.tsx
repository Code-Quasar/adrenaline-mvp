import type { Attempt } from "../types";

interface Props {
  attempt: Attempt | null;
  onUseKeyframe: (key: string) => void;
  onResume: (id: string) => void;
}

export function ResultPanel({ attempt, onUseKeyframe, onResume }: Props) {
  return (
    <section className="result-panel panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">Output</span>
          <h2>Result</h2>
        </div>
        {attempt && <Status status={attempt.simulated ? "simulated" : attempt.status} />}
      </div>
      {!attempt && (
        <div className="result-empty">
          <span>Result media, objective checks, latency and final cost appear here.</span>
        </div>
      )}
      {attempt && (
        <div className="result-body">
          {attempt.output_url ? (
            <div className="media-stage">
              {attempt.kind === "keyframe" ? (
                <img src={attempt.output_url} alt="Generated keyframe" />
              ) : (
                <video src={attempt.output_url} controls playsInline />
              )}
            </div>
          ) : (
            <div className="result-empty active">
              <strong>{attempt.simulated ? "Simulated: nothing was sent or billed. The request and price are exact." : statusCopy(attempt.status)}</strong>
              {attempt.error && <p>{attempt.error}</p>}
            </div>
          )}
          <div className="result-facts">
            <Fact label="Estimated" value={money(attempt.estimated_usd)} />
            <Fact label="Actual" value={attempt.actual_usd ? money(attempt.actual_usd) : "—"} />
            <Fact label="Accepted" value={seconds(attempt.seconds_to_accept)} />
            <Fact label="Total" value={seconds(attempt.seconds_total)} />
          </div>
          {attempt.probe && (
            <div className="probe-grid">
              {Object.entries(attempt.probe).map(([key, value]) => (
                <Fact key={key} label={key.replaceAll("_", " ")} value={String(value)} />
              ))}
            </div>
          )}
          <div className={`checks ${attempt.validation_issues?.length ? "has-issues" : ""}`}>
            <strong>{attempt.validation_issues?.length ? "Checks found issues" : "Objective checks passed"}</strong>
            {attempt.validation_issues?.map((issue) => <span key={issue}>{issue}</span>)}
          </div>
          <div className="result-actions">
            {attempt.kind === "keyframe" && attempt.output_key && (
              <button className="primary-button" type="button" onClick={() => onUseKeyframe(attempt.output_key!)}>
                Use as clip first frame
              </button>
            )}
            {["running", "outcome_unknown"].includes(attempt.status) && (
              <button className="secondary-button" type="button" onClick={() => onResume(attempt.id)}>
                {attempt.status === "running" ? "Continue waiting" : "Recover from bucket"}
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function Status({ status }: { status: string }) {
  return <span className={`status status-${status}`}>{status.replaceAll("_", " ")}</span>;
}

function Fact({ label, value }: { label: string; value: string }) {
  return <div className="fact"><span>{label}</span><strong>{value}</strong></div>;
}

const money = (value: string) => `$${Number(value).toFixed(4)}`;
const seconds = (value: number | null) => value === null ? "—" : `${value.toFixed(1)} s`;
const statusCopy = (status: string) => ({
  submitting: "Preparing the provider request…",
  running: "Generation is running…",
  failed: "Generation failed",
  outcome_unknown: "The provider outcome is uncertain",
  cancelled: "Generation was cancelled",
}[status] ?? status);
