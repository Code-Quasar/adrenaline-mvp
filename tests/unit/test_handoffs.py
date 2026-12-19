"""The handoffs between branches: one valid ad from Understanding to Review, and the
cross-section rules each handoff enforces."""

import re
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from adrenaline.decide.handoff import CreativeBrief, Decision
from adrenaline.evaluate.handoff import Review
from adrenaline.kernel.choices import SettingValue, Source
from adrenaline.make.handoff import Production
from adrenaline.plan.handoff import ProductionPlan
from adrenaline.understand.handoff import Understanding

PRODUCT = {
    "name": "Pocket Blender",
    "category": "kitchen",
    "one_line": "A cordless blender for smoothies on the go.",
    "features": ["USB-C charging"],
    "benefits": [{"benefit": "Smoothies anywhere", "from_feature": "USB-C charging"}],
    "price": "$39",
    "proof_points": ["4.6 stars from 2,318 reviews"],
    "objections": ["Strong enough for frozen fruit?"],
    "look": {"shape": "cylinder", "colours": ["mint"], "materials": [], "distinctive_details": []},
    "unknowns": [],
}


def clip(key: str, seconds: float) -> dict[str, object]:
    return {"key": key, "kind": "video", "width": 720, "height": 1280, "duration_s": seconds}


def still(key: str) -> dict[str, object]:
    return {"key": key, "kind": "image", "width": 1080, "height": 1920}


def section(value: object, **extra: object) -> dict[str, object]:
    return {"value": value, **extra}


def brief(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "strategy": section(
            {
                "objective": "conversion",
                "segment": "busy commuters",
                "awareness": "problem_aware",
                "angle": "breakfast in your bag",
                "key_message": "Fresh smoothies anywhere, in 30 seconds.",
                "reasons_to_believe": ["4.6 stars from 2,318 reviews"],
            }
        ),
        "hook": section(
            {
                "kind": "problem",
                "line": "No time for breakfast?",
                "visual": "a rushed morning",
                "seconds": 2,
            }
        ),
        "offer": section({"text": "Now $39", "cta": "Shop now"}),
        "proof": section({"points": ["4.6 stars from 2,318 reviews"]}),
        "format": section({"kind": "problem_solution", "duration_s": 15}),
        "script": section(
            {
                "beats": [
                    {
                        "id": "hook",
                        "purpose": "hook",
                        "action": "she runs late",
                        "voiceover": "No time for breakfast?",
                        "cast": ["mia"],
                        "duration_s": 3,
                    },
                    {
                        "id": "demo",
                        "purpose": "demo",
                        "action": "blends on the train",
                        "cast": ["mia"],
                        "duration_s": 8,
                    },
                    {
                        "id": "cta",
                        "purpose": "cta",
                        "action": "end card",
                        "on_screen_text": "Shop now",
                        "duration_s": 4,
                    },
                ]
            }
        ),
        "cast": section(
            {
                "people": [
                    {
                        "id": "mia",
                        "role": "presenter",
                        "age_range": "25-35",
                        "look": "short dark hair",
                        "wardrobe": "trench coat",
                        "energy": "upbeat",
                    }
                ]
            },
            source="merchant",
            locked=True,
        ),
        "voice": section({"delivery": "voiceover", "language": "en-US"}),
        "environment": section(
            {
                "location": {"place": "city train"},
                "set_and_props": {"props": ["tote bag"]},
                "light_and_time": {"time_of_day": "morning", "light": "soft daylight"},
            }
        ),
        "style": section({"look": "bright handheld UGC", "camera": "phone, close"}),
        "product_shots": section(
            {"shots": [{"id": "hero", "kind": "hero", "description": "jar in hand"}]}
        ),
        "edit": section({"pacing": "a cut every 2 s", "transitions": "hard cuts"}),
        "captions": section({"burn_in": True}),
        "output": section({"platforms": ["tiktok"], "aspect_ratios": ["9:16"]}),
    }
    data.update(changes)
    return data


UNDERSTANDING: dict[str, Any] = {
    "product": PRODUCT,
    "product_photos": ["ws/blender.png"],
    "market": {"country": "US", "language": "en-US", "currency": "USD", "platforms": ["tiktok"]},
}


def plan(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "variant": "a",
        "storyboard": {
            "scenes": [
                {
                    "id": "s1",
                    "beats": ["hook"],
                    "render": "clip",
                    "duration_s": 3,
                    "shot": {"framing": "medium", "motion": "handheld"},
                    "action": "she runs late",
                    "cast": ["mia"],
                },
                {
                    "id": "s2",
                    "beats": ["demo"],
                    "render": "clip",
                    "duration_s": 8,
                    "shot": {"framing": "close", "motion": "push_in"},
                    "action": "blends",
                    "product_shot": "hero",
                },
                {
                    "id": "s3",
                    "beats": ["cta"],
                    "render": "end_card",
                    "duration_s": 4,
                    "shot": {"framing": "wide", "motion": "static"},
                    "action": "logo",
                },
            ]
        },
        "continuity": {
            "identities": [{"person": "mia", "look": "short dark hair, trench coat"}],
            "links": [{"after": "s1", "scene": "s2"}],
        },
        "routes": [
            {
                "scene": "s1",
                "node": "make.video",
                "model": "google/gemini-omni-1.2-flash",
                "estimate_usd": "0.21",
            },
            {
                "scene": "s2",
                "node": "make.video",
                "model": "google/gemini-omni-1.2-flash",
                "estimate_usd": "0.56",
            },
            {"scene": "s3", "node": "make.composition", "estimate_usd": "0"},
        ],
    }
    data.update(changes)
    return data


def test_one_ad_flows_through_every_handoff() -> None:
    understanding = Understanding.model_validate(UNDERSTANDING)
    decision = Decision.model_validate(
        {"understanding": UNDERSTANDING, "variations": section({"count": 1}), "briefs": [brief()]}
    )
    made = ProductionPlan.model_validate(plan())
    production = Production.model_validate(
        {
            "variant": "a",
            "scenes": [
                {"scene": "s1", "media": clip("ws/s1.mp4", 3)},
                {"scene": "s2", "media": clip("ws/s2.mp4", 8)},
                {"scene": "s3", "media": still("ws/s3.png")},
            ],
            "cuts": [
                {
                    "key": "ws/cut.mp4",
                    "aspect_ratio": "9:16",
                    "duration_s": 15,
                    "scenes": ["s1", "s2", "s3"],
                }
            ],
        }
    )
    review = Review.model_validate(
        {
            "variant": "a",
            "verdict": "retry",
            "issues": [
                {
                    "scene": "s2",
                    "category": "product_fidelity",
                    "severity": "major",
                    "description": "the lid changed colour",
                },
                {
                    "scene": "s1",
                    "category": "technical",
                    "severity": "minor",
                    "description": "slight blur",
                },
            ],
            "summary": "Strong hook; the blender's lid is the wrong colour in the demo.",
        }
    )
    assert understanding.product.name == "Pocket Blender"
    assert decision.briefs[0].locked() == ["cast"]
    cast = decision.briefs[0].cast
    assert cast is not None
    assert cast.source is Source.MERCHANT
    assert made.estimate_usd == Decimal("0.77")
    assert not production.simulated
    assert review.retry_scenes() == ["s2"]


def test_a_brief_round_trips_through_json() -> None:
    value = CreativeBrief.model_validate(brief())
    assert CreativeBrief.model_validate_json(value.model_dump_json()) == value


def test_every_section_says_who_chose_it() -> None:
    value = CreativeBrief.model_validate(brief())
    assert all(isinstance(v, SettingValue) for name, v in value if name != "variant")


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        (
            {"format": section({"kind": "demo", "duration_s": 30})},
            "the script runs 15s but the format is 30s",
        ),
        ({"cast": section({"people": []})}, "casts ['mia'], who are not in the cast"),
        (
            {"voice": section({"delivery": "none", "language": "en"})},
            "voiceover but the voice delivery is none",
        ),
    ],
)
def test_a_brief_must_agree_with_itself(changes: dict[str, Any], error: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(error)):
        CreativeBrief.model_validate(brief(**changes))


def test_the_script_opens_with_the_hook() -> None:
    script = brief()["script"]["value"]
    beats = [script["beats"][1], script["beats"][0], script["beats"][2]]
    with pytest.raises(ValidationError, match="the first beat is the hook"):
        CreativeBrief.model_validate(brief(script=section({"beats": beats})))


def test_a_decision_has_one_brief_per_variation() -> None:
    with pytest.raises(ValidationError, match="2 variations asked, 1 briefs"):
        Decision.model_validate(
            {
                "understanding": UNDERSTANDING,
                "variations": section({"count": 2}),
                "briefs": [brief()],
            }
        )


def test_every_scene_is_routed_once() -> None:
    with pytest.raises(ValidationError, match="every scene needs exactly one route"):
        ProductionPlan.model_validate(plan(routes=plan()["routes"][:2]))


def test_a_scene_starts_only_from_an_earlier_one() -> None:
    links = {
        "identities": [{"person": "mia", "look": "short dark hair"}],
        "links": [{"after": "s2", "scene": "s1"}],
    }
    with pytest.raises(ValidationError, match="cannot start from s2"):
        ProductionPlan.model_validate(plan(continuity=links))


def test_a_cut_uses_only_made_scenes() -> None:
    with pytest.raises(ValidationError, match="never made"):
        Production.model_validate(
            {
                "variant": "a",
                "scenes": [{"scene": "s1", "media": clip("k", 3)}],
                "cuts": [
                    {"key": "c", "aspect_ratio": "9:16", "duration_s": 6, "scenes": ["s1", "s2"]}
                ],
            }
        )


def test_a_blocker_cannot_ship() -> None:
    issue = {
        "scene": None,
        "category": "policy",
        "severity": "blocker",
        "description": "health claim",
    }
    with pytest.raises(ValidationError, match="cannot ship"):
        Review.model_validate(
            {"variant": "a", "verdict": "ship", "issues": [issue], "summary": "x"}
        )


def test_a_reference_is_a_file_or_a_url() -> None:
    market = {"country": "US", "language": "en-US", "currency": "USD", "platforms": ["tiktok"]}
    both = {"kind": "image", "key": "k", "url": "https://x", "take": ["style"]}
    with pytest.raises(ValidationError, match="not both"):
        Understanding.model_validate({"product": PRODUCT, "market": market, "references": [both]})


def test_everyone_a_scene_casts_has_an_identity() -> None:
    with pytest.raises(ValidationError, match=r"casts \['mia'\], who have no identity"):
        ProductionPlan.model_validate(plan(continuity={}))
