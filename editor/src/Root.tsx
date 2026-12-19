import React from "react";
import { Composition } from "remotion";
import { Ad } from "./Ad";
import type { Timeline } from "./timeline";

// A placeholder for the studio; renders always get the engine's timeline.
const EMPTY: Timeline = {
  fps: 30,
  width: 1080,
  height: 1920,
  durationInFrames: 30,
  font: "Ubuntu Sans",
  accent: "#2bb59a",
  shots: [],
  titles: [],
  captions: [],
  audio: [],
  music: null,
  endCard: null,
};

export const Root: React.FC = () => (
  <Composition
    id="Ad"
    component={Ad}
    defaultProps={EMPTY}
    durationInFrames={EMPTY.durationInFrames}
    fps={EMPTY.fps}
    width={EMPTY.width}
    height={EMPTY.height}
    calculateMetadata={({ props }) => ({
      durationInFrames: props.durationInFrames,
      fps: props.fps,
      width: props.width,
      height: props.height,
    })}
  />
);
