import type {
  Attempt,
  ClipBrief,
  EngineCatalog,
  Estimate,
  KeyframeBrief,
  Mode,
  Options,
  RunMode,
  Upload,
} from "./types";
import type { EngineGraph } from "./engine-map/types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      message = formatDetail(body.detail) ?? message;
    } catch {
      // Preserve the HTTP status if the response is not JSON.
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

function formatDetail(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return detail == null ? null : JSON.stringify(detail);

  return detail
    .map((item) => {
      if (!item || typeof item !== "object") return String(item);
      const error = item as { loc?: unknown; msg?: unknown };
      const location = Array.isArray(error.loc)
        ? error.loc.filter((part) => part !== "body").join(".")
        : "";
      const reason = typeof error.msg === "string" ? error.msg : JSON.stringify(item);
      return location ? `${location}: ${reason}` : reason;
    })
    .join("; ");
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  options: () => request<Options>("/api/options"),
  engine: () => request<EngineCatalog>("/api/engine"),
  graph: () => request<EngineGraph>("/api/engine/graph"),
  history: () => request<Attempt[]>("/api/attempts"),
  attempt: (id: string) => request<Attempt>(`/api/attempts/${id}`),
  estimate: (mode: Mode, brief: KeyframeBrief | ClipBrief) =>
    request<Estimate>(`/api/${mode === "keyframe" ? "keyframes" : "clips"}/estimate`, json(brief)),
  generate: (mode: Mode, brief: KeyframeBrief | ClipBrief, confirmed: string, run: RunMode = "produce") =>
    request<{ attempt_id: string }>(
      `/api/${mode === "keyframe" ? "keyframes" : "clips"}`,
      json({ brief, confirmed_usd: confirmed, mode: run }),
    ),
  resume: (id: string) => request<Attempt>(`/api/attempts/${id}/resume`, { method: "POST" }),
  upload: async (file: File): Promise<Upload> => {
    const data = new FormData();
    data.append("file", file);
    return request<Upload>("/api/uploads", { method: "POST", body: data });
  },
};
