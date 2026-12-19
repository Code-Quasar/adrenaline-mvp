"""The Decide branch as a layer: an `Understanding` in, a `Decision` out.

Steps decide in rounds; steps in a round do not depend on each other and run
together:

    strategy, output            what the ad must achieve; which frames to deliver
    format, hook                the kind of ad and its length; the first seconds
    script                      the ad beat by beat
    cast, location, style,      the art direction, all read from the script:
    product shots, voice,       who, where, the look, how the product is shown,
    edit, captions              who speaks, the cut and music, the captions
    light and time, set         what must fit the place and the look

Offer and proof have no step yet and stay undecided; one variant is made.
"""

import asyncio
from dataclasses import dataclass

from adrenaline.decide.captions.capability import CaptionsStep
from adrenaline.decide.cast.capability import CastStep
from adrenaline.decide.cast.schemas import Cast
from adrenaline.decide.direction import DirectionBrief, SettingBrief
from adrenaline.decide.edit.capability import EditStep
from adrenaline.decide.environment.light_and_time.capability import LightAndTimeStep
from adrenaline.decide.environment.location.capability import LocationStep
from adrenaline.decide.environment.schemas import Environment
from adrenaline.decide.environment.set_and_props.capability import SetAndPropsStep
from adrenaline.decide.format.capability import FormatStep
from adrenaline.decide.format.schemas import FormatBrief
from adrenaline.decide.handoff import CreativeBrief, Decision
from adrenaline.decide.hook.capability import HookStep
from adrenaline.decide.hook.schemas import HookBrief
from adrenaline.decide.output.capability import OutputStep
from adrenaline.decide.output.schemas import OutputBrief
from adrenaline.decide.product_shots.capability import ProductShotsStep
from adrenaline.decide.script.capability import ScriptStep
from adrenaline.decide.script.schemas import Beat, Script, ScriptBrief
from adrenaline.decide.strategy.capability import StrategyStep
from adrenaline.decide.strategy.schemas import StrategyBrief
from adrenaline.decide.style.capability import StyleStep
from adrenaline.decide.variations.schemas import Variations
from adrenaline.decide.voice.capability import VoiceStep
from adrenaline.decide.voice.schemas import Delivery, Voice
from adrenaline.kernel.choices import SettingValue, auto
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Run
from adrenaline.understand.handoff import Understanding

# Beat lengths are rounded to this, in seconds, when fitted to the format.
BEAT_STEP_S = 0.1
MAX_BEAT_S = 15.0


@dataclass(frozen=True, slots=True)
class DecideSteps:
    strategy: StrategyStep
    output: OutputStep
    format: FormatStep
    hook: HookStep
    script: ScriptStep
    cast: CastStep
    location: LocationStep
    style: StyleStep
    product_shots: ProductShotsStep
    voice: VoiceStep
    edit: EditStep
    captions: CaptionsStep
    light_and_time: LightAndTimeStep
    set_and_props: SetAndPropsStep


class DecideLayer(Layer[Understanding, Decision]):
    branch = "decide"

    def __init__(self, steps: DecideSteps) -> None:
        self._steps = steps

    async def run(self, run: Run, given: Understanding) -> Decision:
        s = self._steps
        strategy, output = await asyncio.gather(
            run.step(s.strategy, StrategyBrief(understanding=given)),
            run.step(s.output, OutputBrief(market=given.market, brand=given.brand)),
        )
        format_brief = FormatBrief(understanding=given, strategy=strategy, output=output)
        chosen, hook = await asyncio.gather(
            run.step(s.format, format_brief),
            run.step(s.hook, HookBrief(understanding=given, strategy=strategy)),
        )
        # The merchant's length wins over the one Format picked.
        format_ = (
            chosen
            if given.duration_s is None
            else chosen.model_copy(update={"duration_s": given.duration_s})
        )
        script = await run.step(
            s.script,
            ScriptBrief(understanding=given, strategy=strategy, format=format_, hook=hook),
        )
        fitted = fit_script(script, format_.duration_s)
        script_note = None if fitted is script else f"beat timings fitted to {format_.duration_s}s"

        direction = DirectionBrief(
            understanding=given, strategy=strategy, format=format_, hook=hook, script=fitted
        )
        async with asyncio.TaskGroup() as round_:
            cast_task = round_.create_task(run.step(s.cast, direction))
            location_task = round_.create_task(run.step(s.location, direction))
            style_task = round_.create_task(run.step(s.style, direction))
            # Shots are planned around real photos: without any, they would only be words
            # the video model draws from, and it already has the product's look.
            shots_task = (
                round_.create_task(run.step(s.product_shots, direction))
                if given.product_photos
                else None
            )
            voice_task = round_.create_task(run.step(s.voice, direction))
            edit_task = round_.create_task(run.step(s.edit, direction))
            captions_task = round_.create_task(run.step(s.captions, direction))
        cast, location, style = cast_task.result(), location_task.result(), style_task.result()
        product_shots = shots_task.result() if shots_task is not None else None
        voice = voice_task.result()
        edit, captions = edit_task.result(), captions_task.result()
        setting = SettingBrief(**dict(direction), location=location, style=style)
        light, set_and_props = await asyncio.gather(
            run.step(s.light_and_time, setting), run.step(s.set_and_props, setting)
        )
        environment = Environment(
            location=location, set_and_props=set_and_props, light_and_time=light
        )
        brief = CreativeBrief(
            strategy=auto(strategy),
            hook=auto(hook),
            format=auto(format_),
            script=auto(fitted, script_note),
            output=auto(output),
            cast=auto(cast),
            voice=fit_voice(voice, fitted, cast),
            environment=auto(environment),
            style=auto(style),
            product_shots=auto(product_shots) if product_shots is not None else None,
            edit=auto(edit),
            captions=auto(captions),
        )
        return Decision(understanding=given, variations=auto(Variations()), briefs=(brief,))


def fit_voice(voice: Voice, script: Script, cast: Cast) -> SettingValue[Voice]:
    """The voice, made to agree with the script and the cast where it does not.

    Spoken lines need someone to speak them, and only someone in the cast can
    speak on camera; otherwise they are read as a voiceover.
    """
    speaks = any(beat.voiceover for beat in script.beats)
    if voice.delivery is Delivery.NONE and speaks:
        changed = voice.model_copy(update={"delivery": Delivery.VOICEOVER})
        return auto(changed, "the script has spoken lines, so they are read as a voiceover")
    if voice.delivery is Delivery.ON_CAMERA and not cast.people:
        changed = voice.model_copy(update={"delivery": Delivery.VOICEOVER})
        return auto(changed, "nobody is cast to speak on camera, so the lines are a voiceover")
    return auto(voice)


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
        DecideSteps(
            strategy=kernel.get("decide.strategy", StrategyStep),
            output=kernel.get("decide.output", OutputStep),
            format=kernel.get("decide.format", FormatStep),
            hook=kernel.get("decide.hook", HookStep),
            script=kernel.get("decide.script", ScriptStep),
            cast=kernel.get("decide.cast", CastStep),
            location=kernel.get("decide.environment.location", LocationStep),
            style=kernel.get("decide.style", StyleStep),
            product_shots=kernel.get("decide.product_shots", ProductShotsStep),
            voice=kernel.get("decide.voice", VoiceStep),
            edit=kernel.get("decide.edit", EditStep),
            captions=kernel.get("decide.captions", CaptionsStep),
            light_and_time=kernel.get("decide.environment.light_and_time", LightAndTimeStep),
            set_and_props=kernel.get("decide.environment.set_and_props", SetAndPropsStep),
        )
    )
