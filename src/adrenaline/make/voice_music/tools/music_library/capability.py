"""Make > Voice and music > Music library: the licensed track that best fits the mood.

Local and free. The library is a folder of audio files and a `library.yaml`
listing each with its moods, energy, length and licence; tracks without a
licence are never listed. A track fits by the mood words it shares with the
query; energy and being long enough for the ad break ties. Nothing that shares
no word is picked: no music is better than the wrong music.
"""

import re
from pathlib import Path

import yaml

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.step import ComputeStep
from adrenaline.make.voice_music.tools.music_library.schemas import MusicPick, MusicQuery, Track

INDEX = "library.yaml"
_WORD = re.compile(r"[a-z]+")


class _Library(FrozenSchema):
    tracks: tuple[Track, ...] = ()


class MusicLibraryStep(ComputeStep[MusicQuery, MusicPick]):
    version = "make.voice_music.tools.music_library/1"

    def __init__(self, root: Path) -> None:
        self._root = root

    def tracks(self) -> tuple[Track, ...]:
        index = self._root / INDEX
        if not index.is_file():
            return ()
        library = _Library.model_validate(yaml.safe_load(index.read_text(encoding="utf-8")) or {})
        return tuple(t for t in library.tracks if (self._root / t.file).is_file())

    def compute(self, brief: MusicQuery) -> MusicPick:
        tracks = self.tracks()
        if not tracks:
            return MusicPick(reason=f"the music library at {self._root} has no tracks")
        wanted = set(_WORD.findall(brief.mood.lower()))

        def fit(track: Track) -> tuple[int, int, int]:
            moods = {word for mood in track.moods for word in _WORD.findall(mood.lower())}
            return (
                len(wanted & moods),
                int(track.energy.lower() in wanted),
                int(track.seconds >= brief.seconds),
            )

        best = max(tracks, key=fit)
        if fit(best)[0] == 0:
            return MusicPick(reason=f"no track in the library is {brief.mood}")
        shared = sorted(wanted & {w for m in best.moods for w in _WORD.findall(m.lower())})
        return MusicPick(
            track=best, path=self._root / best.file, reason=f"shares {', '.join(shared)}"
        )


def build(kernel: Kernel) -> MusicLibraryStep:
    return MusicLibraryStep(kernel.settings.music_library)
