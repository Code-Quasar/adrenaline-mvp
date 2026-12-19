"""Quality middleware: measurable checks on every output.

Only measurable properties are checked. Whether an output is good is a human
or advisory judgement and never triggers regeneration by itself.
"""

from typing import Any

from adrenaline.core import trace
from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Call, Middleware, Outcome, OutcomeStatus
from adrenaline.platform.media.capability import Expectation, ImageProbe, MediaProbe

# Generated clips may differ from the requested length by a few frames.
DURATION_TOLERANCE_S = 0.5
# Image models round sizes to their own grid (Nano Banana 9:16 is 768x1376).
ASPECT_TOLERANCE = 0.02


class QualityCheck(Middleware):
    async def finish(self, call: Call, outcome: Outcome) -> None:
        if outcome.status is not OutcomeStatus.SUCCEEDED or call.simulated:
            return
        expected = call.work.expect(call)
        if isinstance(outcome.probe, MediaProbe) and isinstance(expected, Expectation):
            outcome.issues = check_clip(outcome.probe, expected)
        elif isinstance(outcome.probe, ImageProbe) and isinstance(expected, Expectation):
            outcome.issues = check_image(outcome.probe, expected.aspect_ratio)


def check_clip(probe: MediaProbe, expected: Expectation) -> list[str]:
    """Measurable problems; an empty list means the clip meets the request."""
    issues: list[str] = []
    if (
        expected.duration_s is not None
        and abs(probe.duration_s - expected.duration_s) > DURATION_TOLERANCE_S
    ):
        issues.append(f"duration {probe.duration_s:.2f}s, expected {expected.duration_s:g}s")
    want_w, _, want_h = expected.aspect_ratio.partition(":")
    if probe.width * int(want_h) != probe.height * int(want_w):
        issues.append(f"frame {probe.width}x{probe.height} is not {expected.aspect_ratio}")
    if expected.audio and not probe.has_audio:
        issues.append("no audio stream")
    _report_checks(issues, expected=expected)
    return issues


def check_image(probe: ImageProbe, aspect_ratio: str) -> list[str]:
    want_w, _, want_h = aspect_ratio.partition(":")
    wanted = int(want_w) / int(want_h)
    actual = probe.width / probe.height
    issues: list[str] = []
    if abs(actual - wanted) / wanted > ASPECT_TOLERANCE:
        issues.append(f"image {probe.width}x{probe.height} is not {aspect_ratio}")
    _report_checks(issues, expected={"aspect_ratio": aspect_ratio})
    return issues


def _report_checks(issues: list[str], **details: Any) -> None:
    trace.event("media", "checks", status="error" if issues else "ok", issues=issues, **details)


def build(engine: Engine) -> QualityCheck:
    return QualityCheck()
