import type { Attempt, ClipBrief, KeyframeBrief, Mode, Options } from "../types";
import { ImagePicker } from "./ImagePicker";

interface Props {
  mode: Mode;
  options: Options;
  keyframe: KeyframeBrief;
  clip: ClipBrief;
  history: Attempt[];
  onKeyframe: (brief: KeyframeBrief) => void;
  onClip: (brief: ClipBrief) => void;
  onDirty: () => void;
}

export function OptionsForm({
  mode,
  options,
  keyframe,
  clip,
  history,
  onKeyframe,
  onClip,
  onDirty,
}: Props) {
  const changeKeyframe = (patch: Partial<KeyframeBrief>) => {
    onDirty();
    onKeyframe({ ...keyframe, ...patch });
  };
  const changeClip = (patch: Partial<ClipBrief>) => {
    onDirty();
    onClip({ ...clip, ...patch });
  };

  if (mode === "keyframe") {
    return (
      <div className="options-form">
        <Prompt value={keyframe.prompt} onChange={(prompt) => changeKeyframe({ prompt })} />
        <div className="field-row">
          <Select
            label="Aspect ratio"
            value={keyframe.aspect_ratio}
            options={options.keyframe.aspect_ratios}
            onChange={(aspect_ratio) => changeKeyframe({ aspect_ratio })}
          />
          <Select
            label="Image size"
            value={keyframe.image_size}
            options={options.keyframe.image_sizes}
            onChange={(image_size) => changeKeyframe({ image_size })}
          />
        </div>
        <ImagePicker
          label="Reference images"
          values={keyframe.references}
          max={options.keyframe.max_references}
          history={history}
          onChange={(references) => changeKeyframe({ references })}
        />
      </div>
    );
  }

  const durations = Array.from(
    { length: options.clip.duration.max - options.clip.duration.min + 1 },
    (_, index) => String(options.clip.duration.min + index),
  );
  return (
    <div className="options-form">
      <Prompt value={clip.prompt} onChange={(prompt) => changeClip({ prompt })} />
      <div className="field-row three">
        <Select
          label="Duration"
          value={String(clip.duration_s)}
          options={durations}
          suffix="s"
          onChange={(duration_s) => changeClip({ duration_s: Number(duration_s) })}
        />
        <Select
          label="Aspect ratio"
          value={clip.aspect_ratio}
          options={options.clip.aspect_ratios}
          onChange={(aspect_ratio) => changeClip({ aspect_ratio })}
        />
        <Select
          label="Resolution"
          value={clip.resolution}
          options={options.clip.resolutions}
          onChange={(resolution) => changeClip({ resolution })}
        />
      </div>
      <ImagePicker
        label="First frame"
        values={clip.first_frame ? [clip.first_frame] : []}
        max={1}
        single
        history={history}
        onChange={(values) => changeClip({ first_frame: values[0] ?? null })}
      />
      <ImagePicker
        label="Reference images"
        values={clip.references}
        max={options.clip.max_images - (clip.first_frame ? 1 : 0)}
        history={history}
        onChange={(references) => changeClip({ references })}
      />
      <div className="field">
        <div className="field-heading"><label>Execution mode</label></div>
        <div className="segmented compact">
          <button
            type="button"
            className={clip.background ? "active" : ""}
            onClick={() => changeClip({ background: true })}
          >
            Background
          </button>
          <button
            type="button"
            className={!clip.background ? "active" : ""}
            onClick={() => changeClip({ background: false })}
          >
            Foreground
          </button>
        </div>
        <p className="field-note">
          Background returns a job immediately and polls it. Foreground keeps Google's create request open.
        </p>
      </div>
    </div>
  );
}

function Prompt({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <div className="field">
      <div className="field-heading">
        <label htmlFor="prompt">Prompt</label>
        <span>{value.length}/8000</span>
      </div>
      <textarea
        id="prompt"
        rows={8}
        value={value}
        placeholder="Describe exactly what the model should make…"
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

function Select({
  label,
  value,
  options,
  suffix = "",
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  suffix?: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className="field">
      <div className="field-heading"><label>{label}</label></div>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => <option key={option} value={option}>{option}{suffix}</option>)}
      </select>
    </div>
  );
}
