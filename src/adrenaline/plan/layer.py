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

from adrenaline.decide.handoff import Decision
from adrenaline.decide.script.schemas import Script
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Run
from adrenaline.make.layer import MakeLayer
from adrenaline.make.layer import build as build_make
from adrenaline.plan.continuity.capability import ContinuityStep
from adrenaline.plan.continuity.schemas import ContinuityBrief
from adrenaline.plan.handoff import ProductionPlan
from adrenaline.plan.router.capability import MADE_BY, RouterStep
from adrenaline.plan.router.schemas import Route, RouterBrief
from adrenaline.plan.storyboard.capability import StoryboardStep
from adrenaline.plan.storyboard.schemas import Storyboard, StoryboardBrief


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
        continuity, routing = await asyncio.gather(
            run.step(
                self._continuity,
                ContinuityBrief(
                    understanding=understanding, storyboard=storyboard, people=cast_of(storyboard)
                ),
            ),
            run.step(self._router, RouterBrief(storyboard=storyboard)),
        )
        draft = ProductionPlan(
            variant=brief.variant,
            aspect_ratio=brief.output.value.aspect_ratios[0],
            storyboard=storyboard,
            continuity=continuity.model_copy(
                update={"product_references": understanding.product_photos}
            ),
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
