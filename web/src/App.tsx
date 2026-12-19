import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { EnginePanel } from "./components/EnginePanel";
import { EstimatePanel } from "./components/EstimatePanel";
import { History } from "./components/History";
import { OptionsForm } from "./components/OptionsForm";
import { ResultPanel } from "./components/ResultPanel";
import { TracePanel } from "./components/TracePanel";
import { EngineMap } from "./engine-map/EngineMap";
import type { Attempt, ClipBrief, EngineCatalog, Estimate, KeyframeBrief, Mode, Options, RunMode } from "./types";

export default function App() {
  const [options, setOptions] = useState<Options | null>(null);
  const [catalog, setCatalog] = useState<EngineCatalog | null>(null);
  const [history, setHistory] = useState<Attempt[]>([]);
  const [mode, setMode] = useState<Mode>("keyframe");
  const [keyframe, setKeyframe] = useState<KeyframeBrief | null>(null);
  const [clip, setClip] = useState<ClipBrief | null>(null);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const [busy, setBusy] = useState<"estimate" | "generate" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [engineOpen, setEngineOpen] = useState(false);
  const [traceRevision, setTraceRevision] = useState(0);
  const [view, setView] = useState<"console" | "map">("console");

  const refreshHistory = useCallback(async () => setHistory(await api.history()), []);
  const refreshAttempt = useCallback(async () => {
    if (!attempt) return;
    const updated = await api.attempt(attempt.id);
    setAttempt(updated);
    await refreshHistory();
  }, [attempt?.id, refreshHistory]);

  useEffect(() => {
    Promise.all([api.options(), api.engine(), api.history()])
      .then(([available, engine, attempts]) => {
        setOptions(available);
        setCatalog(engine);
        setHistory(attempts);
        setKeyframe({
          prompt: "",
          aspect_ratio: available.keyframe.defaults.aspect_ratio,
          image_size: available.keyframe.defaults.image_size,
          references: [],
        });
        setClip({
          prompt: "",
          duration_s: available.clip.defaults.duration_s,
          aspect_ratio: available.clip.defaults.aspect_ratio,
          resolution: available.clip.defaults.resolution,
          first_frame: null,
          references: [],
          background: available.clip.defaults.background,
        });
      })
      .catch((caught) => setError(message(caught)));
  }, []);

  const currentBrief = mode === "keyframe" ? keyframe : clip;
  const estimateRun = async () => {
    if (!currentBrief) return;
    setBusy("estimate");
    setError(null);
    try {
      setEstimate(await api.estimate(mode, currentBrief));
    } catch (caught) {
      setError(message(caught));
    } finally {
      setBusy(null);
    }
  };
  const generate = async (run: RunMode = "produce") => {
    if (!currentBrief || !estimate) return;
    setBusy("generate");
    setError(null);
    try {
      const started = await api.generate(mode, currentBrief, estimate.estimated_usd, run);
      setAttempt({
        id: started.attempt_id,
        kind: mode,
        model_id: estimate.model_id,
        created_at: new Date().toISOString(),
        request: estimate.request,
        background: mode === "clip" ? (currentBrief as ClipBrief).background : false,
        simulated: run === "plan",
        status: "submitting",
        provider_job_id: null,
        estimated_usd: estimate.estimated_usd,
        actual_usd: null,
        output_key: null,
        output_url: null,
        output_sha256: null,
        output_bytes: null,
        probe: null,
        validation_issues: null,
        error: null,
        seconds_to_accept: null,
        seconds_total: null,
      });
      setEstimate(null);
      await refreshHistory();
    } catch (caught) {
      setError(message(caught));
    } finally {
      setBusy(null);
    }
  };

  if (!options || !keyframe || !clip) {
    return <div className="boot-screen"><div className="brand-mark">A</div><span>{error ?? "Loading engine console…"}</span></div>;
  }

  const selectMode = (next: Mode) => {
    setMode(next);
    setEstimate(null);
    setError(null);
  };
  const useKeyframe = (key: string) => {
    setClip((current) => current && { ...current, first_frame: key });
    selectMode("clip");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const resume = async (id: string) => {
    setError(null);
    try {
      setAttempt(await api.resume(id));
      setTraceRevision((current) => current + 1);
    } catch (caught) {
      setError(message(caught));
    }
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand"><span className="brand-mark">A</span><div><strong>Adrenaline</strong><small>Engine Console</small></div></div>
        <div className="segmented mode-tabs">
          <button className={view === "console" && mode === "keyframe" ? "active" : ""} onClick={() => { setView("console"); selectMode("keyframe"); }}>Keyframe</button>
          <button className={view === "console" && mode === "clip" ? "active" : ""} onClick={() => { setView("console"); selectMode("clip"); }}>Clip</button>
          <button className={view === "map" ? "active" : ""} onClick={() => setView("map")}>Engine map</button>
        </div>
        <button className="engine-button" type="button" onClick={() => setEngineOpen(true)}>Models <span>⌁</span></button>
      </header>

      {view === "map" && <EngineMap load={api.graph} />}
      {view === "console" && <>

      <main className="workspace">
        <section className="control-column panel">
          <div className="panel-heading">
            <div><span className="eyebrow">{mode === "keyframe" ? options.keyframe.model_name : options.clip.model_name}</span><h1>{mode === "keyframe" ? "Generate keyframe" : "Generate clip"}</h1></div>
            <span className="cap">cap ${options.max_usd}</span>
          </div>
          <OptionsForm
            mode={mode}
            options={options}
            keyframe={keyframe}
            clip={clip}
            history={history}
            onKeyframe={setKeyframe}
            onClip={setClip}
            onDirty={() => { setEstimate(null); setError(null); }}
          />
          <EstimatePanel
            estimate={estimate}
            busy={busy}
            disabled={!currentBrief?.prompt.trim()}
            error={error}
            onEstimate={() => void estimateRun()}
            onGenerate={() => void generate()}
            onPlan={() => void generate("plan")}
          />
        </section>

        <div className="output-column">
          <TracePanel
            attemptId={attempt?.id ?? null}
            revision={traceRevision}
            onFinal={refreshAttempt}
          />
          <ResultPanel attempt={attempt} onUseKeyframe={useKeyframe} onResume={(id) => void resume(id)} />
        </div>
      </main>

      <History attempts={history} selected={attempt?.id ?? null} onSelect={(selected) => { setAttempt(selected); setError(null); }} />
      </>}
      <EnginePanel open={engineOpen} catalog={catalog} onClose={() => setEngineOpen(false)} />
    </div>
  );
}

const message = (error: unknown) => error instanceof Error ? error.message : "Something went wrong";
