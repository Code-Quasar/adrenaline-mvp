"""The Make branch as a layer: a `ProductionPlan` in, every scene rendered out.

It keeps the plan's continuity, which is what makes scenes look like one shoot:

    identities      each person's keyframe is drawn first, from their look
    scenes          all priced first, and none starts if the set is over the
                    budget; each is given the keyframes of the people in it and,
                    if it shows the product, the product's photos
    links           a scene linked to the one before starts from its last
                    frame, so it waits for it; every other scene renders at once

A still is made by Image, a clip by Video. A scene the plan routes to a node
that cannot make scenes yet stops the layer before anything is spent.

Not yet here: product composites, end cards and cutting the scenes together.
"""

import asyncio
import math
from pathlib import Path
from typing import Any

from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Quoted, Run
from adrenaline.kernel.step import Step
from adrenaline.make.composition.schemas import SceneMedia
from adrenaline.make.handoff import Production
from adrenaline.make.image.capability import NANO_BANANA_MODEL_ID, ImageStep
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.make.video.capability import OMNI_MODEL_ID, VideoStep
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.plan.continuity.schemas import Identity
from adrenaline.plan.handoff import ProductionPlan
from adrenaline.plan.router.schemas import Route
from adrenaline.plan.storyboard.schemas import Scene
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import ImageLimits, ModelCatalog, VideoLimits
from adrenaline.platform.generation.capability import MediaKind, Rendered
from adrenaline.platform.media.capability import last_frame

IMAGE = "make.image"
VIDEO = "make.video"
# Identity keyframes are portraits, whatever the ad's frame.
IDENTITY_FRAME = "3:4"


class UnmakeableSceneError(ValueError):
    """The plan routes a scene to a node that cannot make scenes yet."""


class MakeLayer(Layer[ProductionPlan, Production]):
    branch = "make"

    def __init__(
        self, image: ImageStep, video: VideoStep, models: ModelCatalog, media: LocalMediaStore
    ) -> None:
        self._image = image
        self._video = video
        self._models = models
        self._media = media

    async def run(self, run: Run, given: ProductionPlan) -> Production:
        plan = await self._draw_identities(run, given)
        scenes = plan.storyboard.scenes
        routes = {route.scene: route for route in plan.routes}
        after = {link.scene: link.after for link in plan.continuity.links}

        # A linked scene is priced without its first frame, which it does not have yet.
        quoted: dict[str, Quoted[Rendered]] = {}
        for scene in scenes:
            step, brief = self.scene_work(scene, routes[scene.id], plan)
            quoted[scene.id] = await run.quote(step, brief)
        run.reserve(list(quoted.values()))

        made: dict[str, asyncio.Task[Rendered]] = {}

        async def make(scene: Scene) -> Rendered:
            if scene.id not in after:
                return await run.send(quoted[scene.id])
            before = await made[after[scene.id]]
            frame = await self._last_frame(before)
            step, brief = self.scene_work(scene, routes[scene.id], plan, first_frame=frame)
            return await run.send(await run.quote(step, brief))

        for scene in scenes:  # a link always points back, so its task already exists
            made[scene.id] = asyncio.create_task(make(scene))
        results = await asyncio.gather(*made.values(), return_exceptions=True)
        failed = [result for result in results if isinstance(result, BaseException)]
        if failed:
            raise failed[0]
        return Production(
            variant=plan.variant,
            scenes=tuple(
                SceneMedia(scene=scene.id, media=media)
                for scene, media in zip(scenes, results, strict=True)
                if isinstance(media, Rendered)
            ),
        )

    def scene_work(
        self, scene: Scene, route: Route, plan: ProductionPlan, first_frame: Path | None = None
    ) -> tuple[Step[Any, Rendered], Any]:
        """The step that renders this scene, and its brief."""
        prompt = scene_prompt(scene)
        references = self._references(scene, plan)
        if route.node == IMAGE:
            limits = self._models.get(route.model or NANO_BANANA_MODEL_ID).limits
            cap = limits.max_reference_images if isinstance(limits, ImageLimits) else 0
            brief = KeyframeBrief(
                prompt=prompt, aspect_ratio=plan.aspect_ratio, references=references[:cap]
            )
            return self._image, brief
        if route.node == VIDEO:
            limits = self._video_limits(scene, route)
            cap = limits.max_reference_images - (first_frame is not None)
            brief = ClipBrief(
                prompt=prompt,
                duration_s=clip_seconds(scene.duration_s, limits),
                aspect_ratio=clip_frame(plan.aspect_ratio, limits),
                first_frame=first_frame,
                references=references[:cap],
            )
            return self._video, brief
        raise UnmakeableSceneError(f"scene {scene.id}: {route.node} cannot make scenes yet")

    async def _draw_identities(self, run: Run, plan: ProductionPlan) -> ProductionPlan:
        """Each person's keyframe, made once and together, before any scene that casts them."""
        cast = {person for scene in plan.storyboard.scenes for person in scene.cast}
        todo = [i for i in plan.continuity.identities if i.keyframe is None and i.person in cast]
        if not todo:
            return plan
        briefs = [
            (self._image, KeyframeBrief(prompt=identity_prompt(i), aspect_ratio=IDENTITY_FRAME))
            for i in todo
        ]
        drawn = dict(zip([i.person for i in todo], await run.steps(briefs), strict=True))
        identities = tuple(
            i.model_copy(update={"keyframe": drawn[i.person].key}) if i.person in drawn else i
            for i in plan.continuity.identities
        )
        continuity = plan.continuity.model_copy(update={"identities": identities})
        return plan.model_copy(update={"continuity": continuity})

    def _references(self, scene: Scene, plan: ProductionPlan) -> tuple[Path, ...]:
        """The people in the scene first, then the product if it is in frame."""
        keyframes = {i.person: i.keyframe for i in plan.continuity.identities}
        keys = [key for person in scene.cast if (key := keyframes.get(person)) is not None]
        if scene.shows_product:
            keys += plan.continuity.product_references
        return tuple(self._media.path(key) for key in keys)

    async def _last_frame(self, before: Rendered) -> Path:
        if before.kind is MediaKind.IMAGE:
            return self._media.path(before.key)
        key = f"{before.key}.last.png"
        await self._media.put_bytes(key, await last_frame(self._media.path(before.key)))
        return self._media.path(key)

    def _video_limits(self, scene: Scene, route: Route) -> VideoLimits:
        limits = self._models.get(route.model or OMNI_MODEL_ID).limits
        if not isinstance(limits, VideoLimits):
            raise UnmakeableSceneError(f"scene {scene.id}: {route.model} does not make video")
        return limits


def clip_seconds(wanted: float, limits: VideoLimits) -> int:
    """Whole seconds the model accepts; a longer clip is trimmed when the scenes are cut."""
    return min(max(math.ceil(wanted), limits.duration_s.min), limits.duration_s.max)


def clip_frame(aspect_ratio: str, limits: VideoLimits) -> str:
    """The ad's frame if the model makes it, else the model's frame of the same orientation."""
    if aspect_ratio in limits.aspect_ratios:
        return aspect_ratio
    portrait = _portrait(aspect_ratio)
    same = [ratio for ratio in limits.aspect_ratios if _portrait(ratio) == portrait]
    return (same or list(limits.aspect_ratios))[0]


def _portrait(aspect_ratio: str) -> bool:
    width, _, height = aspect_ratio.partition(":")
    return int(width) <= int(height)


def scene_prompt(scene: Scene) -> str:
    """What the model is asked for: the action, then how it is shot."""
    shot = scene.shot
    camera = f"{shot.framing.value.replace('_', ' ')} shot, {shot.motion.value.replace('_', ' ')}"
    lines = [scene.action.strip().rstrip(".") + ".", f"Camera: {camera}."]
    if shot.angle:
        lines.append(f"Angle: {shot.angle}.")
    if scene.voiceover:
        lines.append(f'Spoken line: "{scene.voiceover}"')
    return " ".join(lines)


def identity_prompt(identity: Identity) -> str:
    """A character sheet: the same person, drawn plainly, for every scene to match."""
    return (
        f"Character reference photo of one person: {identity.look.strip().rstrip('.')}. "
        "Full body, standing, facing the camera, neutral expression, plain light grey studio "
        "background, soft even light, photorealistic."
    )


def build(kernel: Kernel) -> MakeLayer:
    return MakeLayer(
        kernel.get(IMAGE, ImageStep),
        kernel.get(VIDEO, VideoStep),
        kernel.get("platform.catalog", ModelCatalog),
        kernel.get("platform.assets", LocalMediaStore),
    )
