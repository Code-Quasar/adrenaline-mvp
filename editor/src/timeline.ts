// The timeline the engine sends: everything is in frames, already placed.
// It mirrors adrenaline/make/composition/timeline.py; change both together.

export type TransitionKind = "cut" | "fade" | "slide_left" | "slide_up" | "wipe" | "zoom";
export type TitleAnimation = "pop" | "slide_up" | "fade" | "word_by_word";
export type TitlePosition = "top" | "middle" | "bottom";
export type Motion = "static" | "push_in" | "pull_out" | "pan" | "handheld" | "orbit";

export type TimelineShot = {
  src: string; // a file in the render's public folder
  kind: "video" | "image";
  trimStartFrames: number;
  frames: number; // how long it plays, its transition in included
  transition: { kind: TransitionKind; frames: number };
  motion: Motion;
  volume: number;
};

export type TimelineTitle = {
  text: string;
  fromFrame: number;
  frames: number;
  animation: TitleAnimation;
  position: TitlePosition;
  emphasis: string | null;
};

export type TimelineCaption = { text: string; fromFrame: number; frames: number };

export type TimelineAudio = {
  src: string;
  fromFrame: number;
  frames: number;
  volume: number;
  fadeOutFrames: number;
};

export type TimelineEndCard = {
  frames: number;
  headline: string | null;
  button: string | null;
  colour: string;
  logo: string | null;
};

export type Timeline = {
  fps: number;
  width: number;
  height: number;
  durationInFrames: number;
  font: string;
  accent: string;
  shots: TimelineShot[];
  titles: TimelineTitle[];
  captions: TimelineCaption[];
  audio: TimelineAudio[];
  music: TimelineAudio | null;
  endCard: TimelineEndCard | null;
};
