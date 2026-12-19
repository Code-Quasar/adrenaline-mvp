import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  interpolate,
  OffthreadVideo,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { linearTiming, TransitionSeries } from "@remotion/transitions";
import type { TransitionPresentation } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { wipe } from "@remotion/transitions/wipe";
import type {
  Motion,
  Timeline,
  TimelineCaption,
  TimelineEndCard,
  TimelineShot,
  TimelineTitle,
  TransitionKind,
} from "./timeline";

// How far a still or a push-in moves over its shot.
const MOVE = 0.1;

export const Ad: React.FC<Timeline> = (timeline) => {
  const sequences: React.ReactNode[] = [];
  timeline.shots.forEach((shot, index) => {
    if (index > 0 && shot.transition.kind !== "cut" && shot.transition.frames > 0) {
      sequences.push(
        <TransitionSeries.Transition
          key={`t${index}`}
          presentation={presentation(shot.transition.kind)}
          timing={linearTiming({ durationInFrames: shot.transition.frames })}
        />,
      );
    }
    sequences.push(
      <TransitionSeries.Sequence key={`s${index}`} durationInFrames={shot.frames}>
        <ShotView shot={shot} />
      </TransitionSeries.Sequence>,
    );
  });
  const card = timeline.endCard;
  if (card) {
    sequences.push(
      <TransitionSeries.Transition
        key="tcard"
        presentation={fade()}
        timing={linearTiming({ durationInFrames: Math.round(timeline.fps * 0.3) })}
      />,
      <TransitionSeries.Sequence key="card" durationInFrames={card.frames}>
        <EndCardView card={card} accent={timeline.accent} font={timeline.font} />
      </TransitionSeries.Sequence>,
    );
  }
  return (
    <AbsoluteFill style={{ backgroundColor: "black", fontFamily: timeline.font }}>
      <TransitionSeries>{sequences}</TransitionSeries>
      {timeline.captions.map((caption, i) => (
        <Sequence key={`c${i}`} from={caption.fromFrame} durationInFrames={caption.frames}>
          <CaptionView caption={caption} />
        </Sequence>
      ))}
      {timeline.titles.map((title, i) => (
        <Sequence key={`ti${i}`} from={title.fromFrame} durationInFrames={title.frames}>
          <TitleView title={title} accent={timeline.accent} />
        </Sequence>
      ))}
      {timeline.audio.map((audio, i) => (
        <Sequence key={`a${i}`} from={audio.fromFrame} durationInFrames={audio.frames}>
          <Audio
            src={staticFile(audio.src)}
            volume={(f) =>
              audio.volume *
              interpolate(f, [audio.frames - audio.fadeOutFrames, audio.frames], [1, 0], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              })
            }
          />
        </Sequence>
      ))}
      {timeline.music ? (
        <Audio src={staticFile(timeline.music.src)} volume={timeline.music.volume} />
      ) : null}
    </AbsoluteFill>
  );
};

// Presentations differ in their props; the series only needs one of them.
function presentation(kind: TransitionKind): TransitionPresentation<Record<string, unknown>> {
  return pick(kind) as unknown as TransitionPresentation<Record<string, unknown>>;
}

function pick(kind: TransitionKind) {
  switch (kind) {
    case "slide_left":
      return slide({ direction: "from-right" });
    case "slide_up":
      return slide({ direction: "from-bottom" });
    case "wipe":
      return wipe({ direction: "from-left" });
    default:
      return fade(); // fade, and zoom's blend under its punch-in
  }
}

const ShotView: React.FC<{ shot: TimelineShot }> = ({ shot }) => {
  const frame = useCurrentFrame();
  const progress = shot.frames > 1 ? frame / (shot.frames - 1) : 0;
  let transform = moveFor(shot.kind === "image" ? shot.motion : "static", progress);
  if (shot.transition.kind === "zoom" && shot.transition.frames > 0) {
    // A punch-in: the shot lands from a closer frame over its transition.
    const punch = interpolate(frame, [0, shot.transition.frames], [1.25, 1], {
      extrapolateRight: "clamp",
    });
    transform = `scale(${punch}) ${transform}`;
  }
  const style: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: "cover",
    transform,
  };
  return (
    <AbsoluteFill>
      {shot.kind === "video" ? (
        <OffthreadVideo
          src={staticFile(shot.src)}
          trimBefore={shot.trimStartFrames}
          volume={shot.volume}
          style={style}
        />
      ) : (
        <Img src={staticFile(shot.src)} style={style} />
      )}
    </AbsoluteFill>
  );
};

function moveFor(motion: Motion, progress: number): string {
  switch (motion) {
    case "push_in":
    case "handheld":
    case "orbit":
      return `scale(${1 + MOVE * progress})`;
    case "pull_out":
      return `scale(${1 + MOVE * (1 - progress)})`;
    case "pan":
      return `scale(${1 + MOVE}) translateX(${(0.5 - progress) * MOVE * 100}%)`;
    default:
      return "none";
  }
}

const TitleView: React.FC<{ title: TimelineTitle; accent: string }> = ({ title, accent }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 160 } });
  const exit = interpolate(frame, [title.frames - 6, title.frames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  let transform = "none";
  let opacity = exit;
  if (title.animation === "pop") {
    transform = `scale(${interpolate(enter, [0, 1], [0.6, 1])})`;
    opacity *= Math.min(enter * 2, 1);
  } else if (title.animation === "slide_up") {
    transform = `translateY(${interpolate(enter, [0, 1], [height * 0.04, 0])}px)`;
    opacity *= enter;
  } else if (title.animation === "fade") {
    opacity *= interpolate(frame, [0, 8], [0, 1], { extrapolateRight: "clamp" });
  }
  const words = title.text.split(/\s+/);
  const perWord = Math.max(Math.floor(fps * 0.18), 3);
  const top = { top: "13%", middle: "42%", bottom: "62%" }[title.position];
  return (
    <AbsoluteFill style={{ alignItems: "center" }}>
      <div
        dir="auto"
        style={{
          position: "absolute",
          top,
          width: "84%",
          textAlign: "center",
          transform,
          opacity,
          fontSize: height * 0.052,
          fontWeight: 800,
          lineHeight: 1.1,
          color: "white",
          textTransform: "uppercase",
          letterSpacing: "0.01em",
          textShadow: "0 4px 18px rgba(0,0,0,0.55), 0 2px 4px rgba(0,0,0,0.6)",
        }}
      >
        {words.map((word, i) => {
          const shown =
            title.animation === "word_by_word"
              ? spring({ frame: frame - i * perWord, fps, config: { damping: 16 } })
              : 1;
          const emphasised =
            title.emphasis !== null &&
            word.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "") ===
              title.emphasis.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
          return (
            <span
              key={i}
              style={{
                display: "inline-block",
                marginRight: "0.28em",
                color: emphasised ? accent : "white",
                opacity: shown,
                transform: `translateY(${(1 - shown) * 20}px)`,
              }}
            >
              {word}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

const CaptionView: React.FC<{ caption: TimelineCaption }> = ({ caption }) => {
  const frame = useCurrentFrame();
  const { height } = useVideoConfig();
  const opacity = interpolate(frame, [0, 3], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ alignItems: "center" }}>
      <div
        dir="auto"
        style={{
          position: "absolute",
          bottom: "16%",
          maxWidth: "86%",
          padding: "0.25em 0.6em",
          borderRadius: height * 0.012,
          backgroundColor: "rgba(0,0,0,0.55)",
          color: "white",
          fontSize: height * 0.032,
          fontWeight: 700,
          textAlign: "center",
          lineHeight: 1.25,
          opacity,
        }}
      >
        {caption.text}
      </div>
    </AbsoluteFill>
  );
};

const EndCardView: React.FC<{ card: TimelineEndCard; accent: string; font: string }> = ({
  card,
  accent,
}) => {
  const frame = useCurrentFrame();
  const { fps, height, width } = useVideoConfig();
  const enter = spring({ frame, fps, config: { damping: 15 } });
  const button = spring({ frame: frame - Math.round(fps * 0.4), fps, config: { damping: 12 } });
  return (
    <AbsoluteFill
      style={{
        backgroundColor: card.colour,
        alignItems: "center",
        justifyContent: "center",
        gap: height * 0.04,
      }}
    >
      {card.logo ? (
        <Img
          src={staticFile(card.logo)}
          style={{ width: width * 0.4, transform: `scale(${enter})` }}
        />
      ) : null}
      {card.headline ? (
        <div
          dir="auto"
          style={{
            width: "84%",
            textAlign: "center",
            color: "white",
            fontWeight: 800,
            fontSize: height * 0.05,
            lineHeight: 1.1,
            textTransform: "uppercase",
            transform: `translateY(${(1 - enter) * 40}px)`,
            opacity: enter,
          }}
        >
          {card.headline}
        </div>
      ) : null}
      {card.button ? (
        <div
          style={{
            padding: "0.45em 1.4em",
            borderRadius: 999,
            backgroundColor: "white",
            color: accent === card.colour ? "#111111" : accent,
            fontWeight: 800,
            fontSize: height * 0.034,
            transform: `scale(${button})`,
          }}
        >
          {card.button}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
