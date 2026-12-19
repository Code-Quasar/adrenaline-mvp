"""Make > Sound effects: each scene's cues found on Freesound, licensed for ads.

Free, so it runs in every mode. Each cue is searched once; the most relevant
sound that is CC0 or Attribution and no longer than its scene is kept. Steady
sounds (a motor, rain) are mostly recorded long, so when nothing short fits, a
longer recording is taken and the cut trims it to its scene. Its
preview is stored in the workspace the first time it is used, and its credit
travels with the cut. A cue with no usable sound is listed as missing rather
than filled with a worse one. Without a Freesound key, the ad has no effects.
"""

import asyncio

from adrenaline.kernel.chain import Call
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.step import ProcessStep
from adrenaline.make.sound.schemas import Effect, SceneSounds, SoundBrief, SoundEffects
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.providers.freesound.client import FreesoundClient, Sound

# Effects longer than this sound like ambience, not an effect.
MAX_EFFECT_S = 6.0
# The longest recording taken when nothing short fits; it is trimmed to its scene.
MAX_RECORDING_S = 20.0


class SoundStep(ProcessStep[SoundBrief, SoundEffects]):
    version = "make.sound/1"

    def __init__(self, freesound: FreesoundClient | None, media: LocalMediaStore) -> None:
        self._freesound = freesound
        self._media = media

    async def process(self, brief: SoundBrief, call: Call) -> SoundEffects:
        if not brief.scenes:
            return SoundEffects(note="no scene asks for a sound")
        if self._freesound is None:
            return SoundEffects(
                missing=_all_cues(brief), note="no Freesound key is set, so no effects were added"
            )
        freesound = self._freesound
        workspace = str(call.actor.workspace_id)
        wanted = [(scene, cue) for scene in brief.scenes for cue in scene.cues]
        found = await asyncio.gather(
            *(self._find(freesound, scene, cue, workspace) for scene, cue in wanted)
        )
        effects = tuple(effect for effect in found if effect is not None)
        missing = tuple(
            f"{scene.scene}: {cue}"
            for (scene, cue), effect in zip(wanted, found, strict=True)
            if effect is None
        )
        return SoundEffects(effects=effects, missing=missing)

    async def _find(
        self, freesound: FreesoundClient, scene: SceneSounds, cue: str, workspace: str
    ) -> Effect | None:
        sounds: list[Sound] = []
        for query in queries(cue):
            sounds = await freesound.search(query, max_s=min(scene.seconds, MAX_EFFECT_S))
            if not sounds:
                sounds = await freesound.search(query, max_s=MAX_RECORDING_S)
            if sounds:
                break
        if not sounds:
            return None
        sound = sounds[0]
        key = f"{workspace}/sounds/freesound-{sound.id}.mp3"
        if not await self._media.exists(key):
            await self._media.put_bytes(key, await freesound.preview(sound))
        return _effect(scene, cue, key, sound)


_FILLER = frozenset(
    [
        "a",
        "an",
        "the",
        "of",
        "as",
        "at",
        "in",
        "on",
        "into",
        "onto",
        "to",
        "from",
        "with",
        "and",
        "or",
        "its",
        "it",
        "is",
        "are",
        "that",
        "this",
        "sound",
        "sounds",
        "noise",
        "effect",
        "sfx",
        "subtle",
        "soft",
        "gentle",
        "quiet",
        "sharp",
        "loud",
    ]
)
# The most searches one cue may take, so a cue nothing matches stays cheap.
MAX_QUERIES = 4


def queries(cue: str) -> list[str]:
    """What to search for a cue, most specific first: Freesound matches short names best.

    The cue itself, then its words without filler and adjectives of loudness, then
    each pair of those words in order, then the last word alone (usually the noun).
    """
    words = [w for w in cue.lower().replace("-", " ").split() if w.isalnum()]
    kept = [w for w in words if w not in _FILLER]
    found: list[str] = [cue]
    for query in (" ".join(kept), *(" ".join(kept[i : i + 2]) for i in range(len(kept) - 1))):
        if query and query not in found:
            found.append(query)
    if kept and kept[-1] not in found:
        found.append(kept[-1])
    return found[:MAX_QUERIES]


def _effect(scene: SceneSounds, cue: str, key: str, sound: Sound) -> Effect:
    return Effect(
        scene=scene.scene,
        cue=cue,
        key=key,
        seconds=min(sound.duration_s, scene.seconds),
        credit=sound.credit,
        attribution_required=not sound.public_domain,
    )


def _all_cues(brief: SoundBrief) -> tuple[str, ...]:
    return tuple(f"{scene.scene}: {cue}" for scene in brief.scenes for cue in scene.cues)


def build(kernel: Kernel) -> SoundStep:
    return SoundStep(
        kernel.optional("platform.providers.freesound", FreesoundClient),
        kernel.get("platform.assets", LocalMediaStore),
    )
