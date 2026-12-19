"""The Plan branch as a layer: a `Decision` in, a priced `ProductionPlan` out.

    storyboard              the brief as scenes, only in renders Make can do
    continuity, router      who looks how and what continues; which node and model
    pricing                 each scene quoted by the Make step that will render it

Continuity and the router both read only the storyboard, so they run
together. Pricing goes through the middleware chain like any quote, so the
plan's prices are the ones Make will be held to; nothing is recorded.
One variant is planned at a time.
"""

import asyncio
import logging

from adrenaline.decide import checks
from adrenaline.decide.handoff import CreativeBrief, Decision
from adrenaline.decide.script.schemas import Script
from adrenaline.decide.voice.schemas import Delivery
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Run
from adrenaline.make.layer import MakeLayer
from adrenaline.make.layer import build as build_make
from adrenaline.plan.continuity.capability import ContinuityStep
from adrenaline.plan.continuity.schemas import ContinuityBrief, Identity
from adrenaline.plan.handoff import Cutting, Direction, EndCardPlan, Finish, ProductionPlan
from adrenaline.plan.router.capability import MADE_BY, RouterStep
from adrenaline.plan.router.schemas import Route, RouterBrief
from adrenaline.plan.storyboard.capability import StoryboardStep
from adrenaline.plan.storyboard.schemas import Render, Scene, Storyboard, StoryboardBrief
from adrenaline.understand.handoff import Understanding


class StoryboardMismatchError(ValueError):
    """The storyboard does not play the script it was drawn from."""


class PlanLayer(Layer[Decision, ProductionPlan]):
    branch = "plan"

    def __init__(
        self,
        storyboard: StoryboardStep,
        continuity: ContinuityStep,
        router: RouterStep,
        make: MakeLayer,
    ) -> None:
        self._storyboard = storyboard
        self._continuity = continuity
        self._router = router
        self._make = make

    async def run(self, run: Run, given: Decision) -> ProductionPlan:
        if len(given.briefs) != 1:
            raise ValueError(f"{len(given.briefs)} variants given; Plan makes one at a time")
        [brief] = given.briefs
        understanding = given.understanding
        storyboard = await run.step(
            self._storyboard,
            StoryboardBrief(understanding=understanding, brief=brief, renders=tuple(MADE_BY)),
        )
        check_plays(storyboard, brief.script.value)
        storyboard = say_once(fit_renders(storyboard))
        cast = cast_identities(brief)
        uncast = tuple(p for p in cast_of(storyboard) if p not in {i.person for i in cast})
        continuity, routing = await asyncio.gather(
            run.step(
                self._continuity,
                ContinuityBrief(understanding=understanding, storyboard=storyboard, people=uncast),
            ),
            run.step(self._router, RouterBrief(storyboard=storyboard)),
        )
        invented = tuple(i for i in continuity.identities if i.person in uncast)
        draft = ProductionPlan(
            variant=brief.variant,
            aspect_ratio=brief.output.value.aspect_ratios[0],
            storyboard=storyboard,
            continuity=continuity.model_copy(
                update={
                    "identities": cast + invented,
                    "product_references": understanding.product_photos,
                }
            ),
            direction=direction_of(brief),
            finish=finish_of(brief, understanding),
            routes=routing.routes,
        )
        return await self._priced(run, draft)

    async def _priced(self, run: Run, plan: ProductionPlan) -> ProductionPlan:
        routes = {route.scene: route for route in plan.routes}
        priced: list[Route] = []
        for scene in plan.storyboard.scenes:
            route = routes[scene.id]
            step, brief = self._make.scene_work(scene, route, plan)
            quoted = await run.quote(step, brief)
            priced.append(route.model_copy(update={"estimate_usd": quoted.estimate_usd}))
        return plan.model_copy(update={"routes": tuple(priced)})


_log = logging.getLogger(__name__)

# What a scene the storyboard asked for, but nothing makes yet, is made as instead.
# Composition adds the real end card, so an end-card scene is only a still before it.
STAND_INS: dict[Render, Render] = {
    Render.PRODUCT_COMPOSITE: Render.STILL,
    Render.END_CARD: Render.STILL,
}


def fit_renders(storyboard: Storyboard) -> Storyboard:
    """Scenes in a render Make cannot do yet are made as their stand-in, shown the product."""
    scenes: list[Scene] = []
    for scene in storyboard.scenes:
        stand_in = STAND_INS.get(scene.render) if scene.render not in MADE_BY else None
        if stand_in is None:
            scenes.append(scene)
            continue
        _log.warning("scene %s: %s made as a %s", scene.id, scene.render.value, stand_in.value)
        shows_product = scene.shows_product or scene.render is Render.PRODUCT_COMPOSITE
        scenes.append(scene.model_copy(update={"render": stand_in, "shows_product": shows_product}))
    return storyboard.model_copy(update={"scenes": tuple(scenes)})


def say_once(storyboard: Storyboard) -> Storyboard:
    """A line copied onto the next scenes of its beat is said once, on the first."""
    scenes: list[Scene] = []
    previous: str | None = None
    for scene in storyboard.scenes:
        line = scene.voiceover
        if line is not None and line == previous:
            scene = scene.model_copy(update={"voiceover": None})
        scenes.append(scene)
        previous = line
    return storyboard.model_copy(update={"scenes": tuple(scenes)})


def check_plays(storyboard: Storyboard, script: Script) -> None:
    """Every beat is played, in order, and no scene plays a beat the script lacks."""
    beats = [beat.id for beat in script.beats]
    played = [beat for scene in storyboard.scenes for beat in scene.beats]
    unknown = set(played) - set(beats)
    if unknown:
        raise StoryboardMismatchError(f"scenes play beats the script lacks: {sorted(unknown)}")
    missing = [beat for beat in beats if beat not in played]
    if missing:
        raise StoryboardMismatchError(f"no scene plays {missing}")
    first_play = sorted(beats, key=played.index)
    if first_play != beats:
        raise StoryboardMismatchError(f"scenes play the beats out of order: {first_play}")


def cast_identities(brief: CreativeBrief) -> tuple[Identity, ...]:
    """The cast Decide chose, as identities: their look is fixed, and a given photo is used."""
    if brief.cast is None:
        return ()
    return tuple(
        Identity(
            person=person.id,
            look=f"{person.look}, {person.age_range}; wearing {person.wardrobe}",
            keyframe=person.reference,
        )
        for person in brief.cast.value.people
    )


def direction_of(brief: CreativeBrief) -> Direction:
    """The look and the voice every scene is asked for, from Decide's art direction."""
    parts: list[str] = []
    if brief.style is not None:
        style = brief.style.value
        parts.append(style.look)
        if style.palette:
            parts.append("palette " + ", ".join(style.palette))
        if style.grade:
            parts.append(f"grade {style.grade}")
        parts.append(f"camera {style.camera}")
    if brief.environment is not None:
        place = brief.environment.value
        where = place.location
        parts.append(f"in {where.place}" + (f" ({where.details})" if where.details else ""))
        light = place.light_and_time
        parts.append(f"{light.time_of_day}, {light.light}")
        if place.set_and_props.props:
            parts.append("props: " + ", ".join(place.set_and_props.props))
    voice, on_camera = None, False
    if brief.voice is not None and brief.voice.value.delivery is not Delivery.NONE:
        v = brief.voice.value
        on_camera = v.delivery is Delivery.ON_CAMERA
        details = [d for d in (v.style, v.pace, v.accent) if d]
        voice = ", ".join([*details, f"in {v.language}"])
    return Direction(look="; ".join(parts) or None, voice=voice, on_camera=on_camera)


def finish_of(brief: CreativeBrief, understanding: Understanding) -> Finish:
    output = brief.output.value
    music = None
    if brief.edit is not None and brief.edit.value.music is not None:
        music = f"{brief.edit.value.music.mood}, {brief.edit.value.music.energy}"
    end_card = None
    if output.end_card is not None:
        brand = understanding.brand
        colour = brand.colours[0].hex if brand is not None and brand.colours else None
        end_card = EndCardPlan(
            seconds=output.end_card.seconds,
            text=output.end_card.text,
            logo=brand.logo if brand is not None and output.end_card.logo else None,
            colour=colour,
        )
    captions = brief.captions.value.burn_in if brief.captions is not None else True
    edit = brief.edit.value if brief.edit is not None else None
    brand = understanding.brand
    cutting = Cutting(
        language=understanding.market.language,
        pacing=edit.pacing if edit else None,
        transitions=edit.transitions if edit else None,
        caption_style=brief.captions.value.style if brief.captions is not None else None,
        brand_name=brand.name if brand else None,
        tagline=brand.tagline if brand else None,
        brand_colour=brand.colours[0].hex if brand and brand.colours else None,
        product=checks.source_text(understanding),
    )
    return Finish(
        aspect_ratios=output.aspect_ratios,
        resolution=output.resolution,
        captions=captions,
        music=music,
        end_card=end_card,
        cutting=cutting,
    )


def cast_of(storyboard: Storyboard) -> tuple[str, ...]:
    """Everyone the scenes cast, in order of first appearance."""
    people = dict.fromkeys(person for scene in storyboard.scenes for person in scene.cast)
    return tuple(people)


def build(kernel: Kernel) -> PlanLayer:
    return PlanLayer(
        kernel.get("plan.storyboard", StoryboardStep),
        kernel.get("plan.continuity", ContinuityStep),
        kernel.get("plan.router", RouterStep),
        build_make(kernel),
    )
