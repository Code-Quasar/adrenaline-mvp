export type Mode = "keyframe" | "clip";
/** plan: exact request and price recorded, nothing sent ($0). produce: really generate. */
export type RunMode = "plan" | "produce";

export interface Options {
  max_usd: string;
  uploads: { mime_types: string[] };
  keyframe: {
    model_id: string;
    model_name: string;
    aspect_ratios: string[];
    image_sizes: string[];
    max_references: number;
    defaults: { aspect_ratio: string; image_size: string };
  };
  clip: {
    model_id: string;
    model_name: string;
    duration: { min: number; max: number; default: number | null };
    aspect_ratios: string[];
    resolutions: string[];
    max_images: number;
    defaults: {
      duration_s: number;
      aspect_ratio: string;
      resolution: string;
      background: boolean;
    };
  };
}

export interface KeyframeBrief {
  prompt: string;
  aspect_ratio: string;
  image_size: string;
  references: string[];
}

export interface ClipBrief {
  prompt: string;
  duration_s: number;
  aspect_ratio: string;
  resolution: string;
  first_frame: string | null;
  references: string[];
  background: boolean;
}

export interface Estimate {
  model_id: string;
  model_name: string;
  request: Record<string, unknown>;
  fingerprint: string;
  estimated_usd: string;
  price_versions: string[];
}

export interface Attempt {
  id: string;
  kind: Mode;
  model_id: string;
  created_at: string;
  request: Record<string, unknown>;
  background: boolean;
  simulated: boolean;
  status: string;
  provider_job_id: string | null;
  estimated_usd: string;
  actual_usd: string | null;
  output_key: string | null;
  output_url: string | null;
  output_sha256: string | null;
  output_bytes: number | null;
  probe: Record<string, unknown> | null;
  validation_issues: string[] | null;
  error: string | null;
  seconds_to_accept: number | null;
  seconds_total: number | null;
}

export interface TraceEvent {
  id: string;
  attempt_id: string;
  at: string;
  layer: string;
  name: string;
  status: "info" | "start" | "ok" | "error";
  duration_ms: number | null;
  details: Record<string, unknown>;
}

export interface Upload {
  key: string;
  name: string;
  mime_type: string;
  bytes: number;
  sha256: string;
  url: string;
}

export interface EngineCatalog {
  models: Array<Record<string, unknown>>;
  prices: Array<Record<string, unknown>>;
}
