import { useRef, useState } from "react";
import { api } from "../api";
import type { Attempt } from "../types";

interface Props {
  label: string;
  values: string[];
  max: number;
  history: Attempt[];
  single?: boolean;
  onChange: (values: string[]) => void;
}

export function ImagePicker({ label, values, max, history, single = false, onChange }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const available = history.filter(
    (attempt) =>
      attempt.kind === "keyframe" &&
      attempt.status === "succeeded" &&
      attempt.output_key &&
      !values.includes(attempt.output_key),
  );

  const add = (key: string) => {
    onChange(single ? [key] : [...values, key].slice(0, max));
  };

  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setUploading(true);
    setError(null);
    try {
      const remaining = single ? 1 : Math.max(max - values.length, 0);
      const uploaded = await Promise.all([...files].slice(0, remaining).map(api.upload));
      const keys = uploaded.map((item) => item.key);
      onChange(single ? keys.slice(-1) : [...values, ...keys].slice(0, max));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Upload failed");
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <div className="field image-picker">
      <div className="field-heading">
        <label>{label}</label>
        <span>{single ? (values.length ? "1 selected" : "optional") : `${values.length}/${max}`}</span>
      </div>
      {values.length > 0 && (
        <div className="media-chips">
          {values.map((key) => (
            <div className="media-chip" key={key}>
              <img src={`/api/media/${key}`} alt="Selected input" />
              <span title={key}>{key.split("/").at(-1)}</span>
              <button type="button" onClick={() => onChange(values.filter((item) => item !== key))}>
                ×
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="picker-actions">
        <input
          ref={input}
          hidden
          type="file"
          accept="image/png,image/jpeg,image/webp"
          multiple={!single}
          onChange={(event) => void upload(event.target.files)}
        />
        <button
          className="quiet-button"
          type="button"
          disabled={uploading || (!single && values.length >= max)}
          onClick={() => input.current?.click()}
        >
          {uploading ? "Uploading…" : "+ Upload image"}
        </button>
        {available.length > 0 && (
          <select
            aria-label={`Choose ${label.toLowerCase()} from history`}
            value=""
            onChange={(event) => add(event.target.value)}
          >
            <option value="">Use past keyframe…</option>
            {available.map((attempt) => (
              <option key={attempt.id} value={attempt.output_key ?? ""}>
                {attempt.id.slice(0, 8)} · {new Date(attempt.created_at).toLocaleTimeString()}
              </option>
            ))}
          </select>
        )}
      </div>
      {error && <p className="field-error">{error}</p>}
    </div>
  );
}
