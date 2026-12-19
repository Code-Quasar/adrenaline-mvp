"""The Make branch as a layer: a `ProductionPlan` in, every scene rendered out.

It keeps the plan's continuity, which is what makes scenes look like one shoot:

    identities      each person's keyframe is drawn first, from their look
    scenes          all priced first, and none starts if the set is over the
                    budget; each is given the keyframes of the people in it and,
                    if it shows the product, the product's photos
    links           a scene linked to the one before starts from its last
                    frame, so it waits for it; every other scene renders at once

    finishing       the music is picked from the licensed library by the mood the
                    edit asked for; the editor decides the cut (trims,
                    transitions, animated titles, the end card's words) from
                    the scenes as made; and the cut is drawn once per frame the
                    ad is delivered in, by the Remotion editor or ffmpeg

A still is made by Image, a clip by Video. A scene the plan routes to a node
that cannot make scenes yet stops the layer before anything is spent.

Sound effects are the storyboard's per-scene cues, found on Freesound (CC0
and Attribution only) and laid in from the start of their scene.

Not yet here: product composites, generated voice and music.
"""

import asyncio
import math
from pathlib import Path
from typing import Any

from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Quoted, Run
from adrenaline.kernel.step import Step
from adrenaline.make.composition.capability import CompositionStep
from adrenaline.make.composition.schemas import Cut, CutBrief, CutScene, SceneMedia
from adrenaline.make.edit.capability import EditStep
from adrenaline.make.edit.schemas import EditBrief, EditScene
from adrenaline.make.handoff import Production
from adrenaline.make.image.capability import NANO_BANANA_MODEL_ID, ImageStep
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.make.sound.capability import SoundStep
from adrenaline.make.sound.schemas import SceneSounds, SoundBrief
from adrenaline.make.video.capability import OMNI_MODEL_ID, VideoStep
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.make.voice_music.tools.music_library.capability import MusicLibraryStep
from adrenaline.make.voice_music.tools.music_library.schemas import MusicPick, MusicQuery
from adrenaline.plan.continuity.schemas import Identity
from adrenaline.plan.handoff import Cutting, Direction, ProductionPlan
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
        self,
        image: ImageStep,
        video: VideoStep,
        music: MusicLibraryStep,
        sound: SoundStep,
        editor: EditStep,
        composition: CompositionStep,
        models: ModelCatalog,
        media: LocalMediaStore,
    ) -> None:
        self._image = image
        self._video = video
        self._music = music
        self._sound = sound
        self._editor = editor
        self._composition = composition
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
        made_media = [media for media in results if isinstance(media, Rendered)]
        return Production(
            variant=plan.variant,
            scenes=tuple(
                SceneMedia(scene=scene.id, media=media)
                for scene, media in zip(scenes, made_media, strict=True)
            ),
            cuts=await self._finish(run, plan, made_media),
        )

    async def _finish(
        self, run: Run, plan: ProductionPlan, media: list[Rendered]
    ) -> tuple[Cut, ...]:
        """One finished file per frame the ad is delivered in."""
        finish = plan.finish
        scenes = plan.storyboard.scenes
        seconds = sum(scene.duration_s for scene in scenes)

        async def music() -> MusicPick:
            if not finish.music:
                return MusicPick(reason="the edit asked for no music")
            return await run.step(self._music, MusicQuery(mood=finish.music, seconds=seconds))

        cues = SoundBrief(
            scenes=tuple(
                SceneSounds(scene=scene.id, cues=scene.sounds, seconds=scene.duration_s)
                for scene in scenes
                if scene.sounds
            )
        )
        pick, sounds = await asyncio.gather(music(), run.step(self._sound, cues))
        edit = await run.step(self._editor, edit_brief(plan, media))
        cut_scenes = tuple(
            CutScene(
                scene=scene.id,
                media=made,
                seconds=scene.duration_s,
                motion=scene.shot.motion.value,
                on_screen_text=scene.on_screen_text,
                spoken=scene.voiceover,
                effects=tuple(effect.key for effect in sounds.for_scene(scene.id)),
            )
            for scene, made in zip(scenes, media, strict=True)
        )
        briefs = [
            CutBrief(
                variant=plan.variant,
                scenes=cut_scenes,
                aspect_ratio=ratio,
                resolution=finish.resolution,
                captions=finish.captions,
                music=pick.path,
                music_title=pick.track.title if pick.track is not None else None,
                end_card=finish.end_card,
                credits=tuple((effect.key, effect.credit) for effect in sounds.effects),
                edit=edit,
            )
            for ratio in finish.aspect_ratios
        ]
        return tuple(await run.steps([(self._composition, brief) for brief in briefs]))

    def scene_work(
        self, scene: Scene, route: Route, plan: ProductionPlan, first_frame: Path | None = None
    ) -> tuple[Step[Any, Rendered], Any]:
        """The step that renders this scene, and its brief."""
        prompt = scene_prompt(scene, plan.direction)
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


# Words on screen are added in the edit, where they are spelled right and can be
# changed for free; a video model asked for none still draws some unless told.
NO_TEXT = (
    "No text, captions, titles, prices, badges, logos, watermarks or graphics anywhere in "
    "frame; only words printed on the product itself."
)


def scene_prompt(scene: Scene, direction: Direction | None = None) -> str:
    """What the model is asked for: the action, how it is shot, the shared look, the line."""
    direction = direction or Direction()
    shot = scene.shot
    camera = f"{shot.framing.value.replace('_', ' ')} shot, {shot.motion.value.replace('_', ' ')}"
    lines = [scene.action.strip().rstrip(".") + ".", f"Camera: {camera}."]
    if shot.angle:
        lines.append(f"Angle: {shot.angle}.")
    lines.append(NO_TEXT)
    if direction.look:
        lines.append(f"Look: {direction.look.strip().rstrip('.')}.")
    if scene.voiceover:
        how = f" ({direction.voice})" if direction.voice else ""
        if direction.on_camera and scene.cast:
            lines.append(f'Spoken on camera{how}: "{scene.voiceover}"')
        else:
            lines.append(f'Voiceover{how}, nobody in frame speaks: "{scene.voiceover}"')
    return " ".join(lines)


def edit_brief(plan: ProductionPlan, media: list[Rendered]) -> EditBrief:
    """The made scenes as the editor sees them: what each plays, and how long it really is."""
    cutting = plan.finish.cutting or Cutting(language="en", product="")
    scenes = tuple(
        EditScene(
            scene=scene.id,
            planned_s=scene.duration_s,
            made_s=made.duration_s or scene.duration_s,
            kind=made.kind.value,
            purpose=", ".join(scene.beats),
            action=scene.action,
            voiceover=scene.voiceover,
            on_screen_text=scene.on_screen_text,
            shows_product=scene.shows_product,
        )
        for scene, made in zip(plan.storyboard.scenes, media, strict=True)
    )
    card = plan.finish.end_card
    return EditBrief(
        scenes=scenes,
        duration_s=plan.storyboard.duration_s,
        language=cutting.language,
        pacing=cutting.pacing,
        transitions=cutting.transitions,
        caption_style=cutting.caption_style,
        brand_name=cutting.brand_name,
        tagline=cutting.tagline,
        brand_colour=cutting.brand_colour,
        end_card_s=card.seconds if card is not None else None,
        product=cutting.product,
    )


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
        kernel.get("make.voice_music.tools.music_library", MusicLibraryStep),
        kernel.get("make.sound", SoundStep),
        kernel.get("make.edit", EditStep),
        kernel.get("make.composition", CompositionStep),
        kernel.get("platform.catalog", ModelCatalog),
        kernel.get("platform.assets", LocalMediaStore),
    )
