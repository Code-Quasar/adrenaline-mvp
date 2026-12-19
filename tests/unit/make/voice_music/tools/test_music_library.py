from pathlib import Path

from adrenaline.make.voice_music.tools.music_library.capability import MusicLibraryStep
from adrenaline.make.voice_music.tools.music_library.schemas import MusicQuery

LIBRARY = """
tracks:
  - {file: sunny.m4a, title: Sunny, moods: [warm, upbeat, acoustic], energy: medium,
     seconds: 30, licence: owned}
  - {file: night.m4a, title: Night, moods: [dark, moody], energy: low, seconds: 60,
     licence: owned}
  - {file: gone.m4a, title: Gone, moods: [upbeat], energy: high, seconds: 30, licence: owned}
"""


def library(root: Path) -> MusicLibraryStep:
    (root / "library.yaml").write_text(LIBRARY)
    for name in ("sunny.m4a", "night.m4a"):  # gone.m4a is listed but missing
        (root / name).write_bytes(b"audio")
    return MusicLibraryStep(root)


def test_the_track_sharing_the_most_mood_words_is_picked(tmp_path: Path) -> None:
    pick = library(tmp_path).compute(MusicQuery(mood="warm, upbeat acoustic; medium", seconds=20))
    assert pick.track is not None
    assert (pick.track.title, pick.path) == ("Sunny", tmp_path / "sunny.m4a")
    assert pick.reason == "shares acoustic, upbeat, warm"


def test_a_listed_file_that_is_missing_is_never_picked(tmp_path: Path) -> None:
    assert [t.title for t in library(tmp_path).tracks()] == ["Sunny", "Night"]


def test_no_music_is_better_than_the_wrong_music(tmp_path: Path) -> None:
    pick = library(tmp_path).compute(MusicQuery(mood="epic orchestral", seconds=20))
    assert pick.track is None
    assert pick.path is None


def test_an_empty_library_picks_nothing(tmp_path: Path) -> None:
    pick = MusicLibraryStep(tmp_path).compute(MusicQuery(mood="warm", seconds=20))
    assert pick.track is None
    assert "has no tracks" in pick.reason
