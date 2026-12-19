"""The Decide branch as a layer: an `Understanding` in, a `Decision` out.

Today five steps decide here, in three rounds; steps in a round do not depend
on each other and run together:

    strategy, output        what the ad must achieve; which frames to deliver
    format, hook            the kind of ad and its length; the first seconds
    script                  the ad beat by beat

Sections without a step yet (offer, proof, cast, voice, environment, style,
product shots, edit, captions) are left undecided, and one variant is made.
"""

import asyncio

from adrenaline.decide.format.capability import FormatStep
from adrenaline.decide.format.schemas import FormatBrief
from adrenaline.decide.handoff import CreativeBrief, Decision
from adrenaline.decide.hook.capability import HookStep
from adrenaline.decide.hook.schemas import HookBrief
from adrenaline.decide.output.capability import OutputStep
from adrenaline.decide.output.schemas import OutputBrief
from adrenaline.decide.script.capability import ScriptStep
from adrenaline.decide.script.schemas import Beat, Script, ScriptBrief
from adrenaline.decide.strategy.capability import StrategyStep
from adrenaline.decide.strategy.schemas import StrategyBrief
from adrenaline.decide.variations.schemas import Variations
from adrenaline.kernel.choices import auto
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Run
from adrenaline.understand.handoff import Understanding

# Beat lengths are rounded to this, in seconds, when fitted to the format.
BEAT_STEP_S = 0.1
MAX_BEAT_S = 15.0


class DecideLayer(Layer[Understanding, Decision]):
    branch = "decide"

    def __init__(
        self,
        strategy: StrategyStep,
        output: OutputStep,
        format_: FormatStep,
        hook: HookStep,
        script: ScriptStep,
    ) -> None:
        self._strategy = strategy
        self._output = output
        self._format = format_
        self._hook = hook
        self._script = script

    async def run(self, run: Run, given: Understanding) -> Decision:
        strategy, output = await asyncio.gather(
            run.step(self._strategy, StrategyBrief(understanding=given)),
            run.step(self._output, OutputBrief(market=given.market, brand=given.brand)),
        )
        format_, hook = await asyncio.gather(
            run.step(
                self._format, FormatBrief(understanding=given, strategy=strategy, output=output)
            ),
            run.step(self._hook, HookBrief(understanding=given, strategy=strategy)),
        )
        script = await run.step(
            self._script,
            ScriptBrief(understanding=given, strategy=strategy, format=format_, hook=hook),
        )
        fitted = fit_script(script, format_.duration_s)
        note = None if fitted is script else f"beat timings fitted to {format_.duration_s}s"
        brief = CreativeBrief(
            strategy=auto(strategy),
            hook=auto(hook),
            format=auto(format_),
            script=auto(fitted, note),
            output=auto(output),
        )
        return Decision(understanding=given, variations=auto(Variations()), briefs=(brief,))


def fit_script(script: Script, seconds: float) -> Script:
    """The script with its beats scaled to last `seconds`, keeping their proportions.

    Casting comes later, so any cast ids a beat names are dropped. Unchanged
    scripts are returned as they are.
    """
    beats = script.beats
    total = script.duration_s
    uncast = any(beat.cast for beat in beats)
    if abs(total - seconds) < BEAT_STEP_S and not uncast:
        return script
    scale = seconds / total
    fitted: list[Beat] = []
    for beat in beats:
        steps = max(round(beat.duration_s * scale / BEAT_STEP_S), 1)
        length = min(round(steps * BEAT_STEP_S, 1), MAX_BEAT_S)
        fitted.append(beat.model_copy(update={"duration_s": length, "cast": ()}))
    return Script(beats=tuple(fitted))


def build(kernel: Kernel) -> DecideLayer:
    return DecideLayer(
        kernel.get("decide.strategy", StrategyStep),
        kernel.get("decide.output", OutputStep),
        kernel.get("decide.format", FormatStep),
        kernel.get("decide.hook", HookStep),
        kernel.get("decide.script", ScriptStep),
    )
