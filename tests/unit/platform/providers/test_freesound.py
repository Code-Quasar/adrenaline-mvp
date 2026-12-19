import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest

from adrenaline.core.actor import Actor, Role, UserId, WorkspaceId
from adrenaline.kernel.chain import Call
from adrenaline.kernel.contract import CostClass
from adrenaline.make.sound.capability import SoundStep
from adrenaline.make.sound.schemas import SceneSounds, SoundBrief
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.providers.errors import ProviderAuthError
from adrenaline.platform.providers.freesound.client import FreesoundClient, usable

CC0 = "http://creativecommons.org/publicdomain/zero/1.0/"
BY = "https://creativecommons.org/licenses/by/4.0/"
BY_NC = "http://creativecommons.org/licenses/by-nc/3.0/"


def hit(id: int, licence: str, name: str = "whir") -> dict[str, Any]:
    return {
        "id": id,
        "name": name,
        "username": "maker",
        "license": licence,
        "duration": 2.0,
        "url": f"https://freesound.org/s/{id}/",
        "previews": {"preview-hq-mp3": f"https://cdn.freesound.org/previews/{id}.mp3"},
    }


def client(
    seen: list[httpx.Request], results: list[dict[str, Any]], status: int = 200
) -> FreesoundClient:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith(".mp3"):
            return httpx.Response(200, content=b"ID3 mp3")
        return httpx.Response(status, json={"count": len(results), "results": results})

    return FreesoundClient(api_key="test-key", transport=httpx.MockTransport(handle))


async def test_search_sends_the_token_and_asks_only_for_ad_safe_licences() -> None:
    seen: list[httpx.Request] = []
    sounds = await client(seen, [hit(1, CC0)]).search("blender motor", max_s=3)
    [request] = seen
    assert request.headers["authorization"] == "Token test-key"
    assert request.url.path == "/apiv2/search/"
    assert request.url.params["query"] == "blender motor"
    assert request.url.params["filter"] == (
        'duration:[0.2 TO 3.0] license:("Creative Commons 0" OR "Attribution")'
    )
    assert [s.id for s in sounds] == [1]


async def test_non_commercial_sounds_are_dropped_even_if_the_search_returns_them() -> None:
    sounds = await client([], [hit(1, BY_NC), hit(2, BY)]).search("whoosh", max_s=3)
    assert [s.id for s in sounds] == [2]
    assert sounds[0].credit == '"whir" by maker (https://freesound.org/s/2/), CC BY'


@pytest.mark.parametrize(
    ("licence", "ok"),
    [
        (CC0, True),
        (BY, True),
        (BY_NC, False),
        ("http://creativecommons.org/licenses/sampling+/1.0/", False),
    ],
)
def test_only_cc0_and_attribution_are_usable(licence: str, ok: bool) -> None:
    assert usable(licence) is ok


async def test_a_bad_key_is_an_auth_error() -> None:
    with pytest.raises(ProviderAuthError):
        await client([], [], status=401).search("x", max_s=3)


def call() -> Call:
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)
    return Call("make.sound", object(), actor, CostClass.FREE)  # type: ignore[arg-type]


BRIEF = SoundBrief(
    scenes=(
        SceneSounds(scene="s1", cues=("blender motor", "ice clink"), seconds=3),
        SceneSounds(scene="s2", cues=("unicorn neigh",), seconds=2),
    )
)


async def test_each_cue_gets_its_best_sound_stored_once_with_its_credit(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith(".mp3"):
            return httpx.Response(200, content=b"ID3 mp3")
        query = request.url.params["query"]
        results = {"blender motor": [hit(7, BY)], "ice clink": [hit(8, CC0)]}.get(query, [])
        return httpx.Response(200, content=json.dumps({"results": results}))

    freesound = FreesoundClient(api_key="k", transport=httpx.MockTransport(handle))
    step = SoundStep(freesound, LocalMediaStore(tmp_path))
    the_call = call()

    found = await step.process(BRIEF, the_call)

    assert [(e.scene, e.cue) for e in found.effects] == [
        ("s1", "blender motor"),
        ("s1", "ice clink"),
    ]
    assert found.missing == ("s2: unicorn neigh",)
    blender = found.for_scene("s1")[0]
    assert blender.attribution_required
    assert (tmp_path / blender.key).read_bytes() == b"ID3 mp3"
    downloads = sum(1 for r in seen if r.url.path.endswith(".mp3"))
    await step.process(BRIEF, the_call)  # already stored: not downloaded again
    assert sum(1 for r in seen if r.url.path.endswith(".mp3")) == downloads


async def test_without_a_key_the_ad_has_no_effects_and_says_why(tmp_path: Path) -> None:
    found = await SoundStep(None, LocalMediaStore(tmp_path)).process(BRIEF, call())
    assert found.effects == ()
    assert found.note == "no Freesound key is set, so no effects were added"
    assert len(found.missing) == 3


async def test_a_steady_sound_with_no_short_take_uses_a_longer_one_cut_to_its_scene(
    tmp_path: Path,
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".mp3"):
            return httpx.Response(200, content=b"ID3 mp3")
        long_ok = "20.0" in request.url.params["filter"]
        results = [{**hit(9, CC0), "duration": 12.0}] if long_ok else []
        return httpx.Response(200, content=json.dumps({"results": results}))

    freesound = FreesoundClient(api_key="k", transport=httpx.MockTransport(handle))
    brief = SoundBrief(scenes=(SceneSounds(scene="s1", cues=("blender motor",), seconds=3),))
    found = await SoundStep(freesound, LocalMediaStore(tmp_path)).process(brief, call())
    [effect] = found.effects
    assert effect.seconds == 3


def test_a_long_cue_is_also_searched_as_shorter_names() -> None:
    from adrenaline.make.sound.capability import queries

    assert queries("soft mechanical click of the airless pump") == [
        "soft mechanical click of the airless pump",
        "mechanical click airless pump",
        "mechanical click",
        "click airless",
    ]
    assert queries("whoosh") == ["whoosh"]
