"""Market expertise: a step's needs bring the skills of the ad's market, and only those."""

from pydantic import BaseModel

from adrenaline.kernel.testing import offline_kernel
from adrenaline.make.edit.capability import EditStep
from adrenaline.make.edit.schemas import EditBrief, EditScene
from adrenaline.platform.reasoning.local import Local, country_of, local_skills
from adrenaline.understand.market.schemas import MarketProfile, Platform


class Understood(BaseModel):
    market: MarketProfile


class Brief(BaseModel):
    understanding: Understood  # found below the brief's top, as in Decide's briefs


def understanding(country: str, language: str) -> Brief:
    market = MarketProfile(
        country=country, language=language, currency="TND", platforms=(Platform.TIKTOK,)
    )
    return Brief(understanding=Understood(market=market))


def test_a_tunisian_ad_brings_darija_and_the_market() -> None:
    tunisian = understanding("TN", "aeb")
    assert country_of(tunisian) == "TN"
    both = local_skills(tunisian, frozenset({Local.LANGUAGE, Local.CULTURE}))
    assert both[0] == "tunisian-darija"
    assert both[-1] == "tunisian-market"
    assert local_skills(tunisian, frozenset({Local.CULTURE})) == ("tunisian-market",)


def test_other_markets_and_steps_with_no_needs_bring_nothing() -> None:
    assert local_skills(understanding("FR", "fr-FR"), frozenset(Local)) == ()
    assert local_skills(understanding("TN", "aeb"), frozenset()) == ()


def test_the_editor_writes_titles_with_darija_when_the_ad_speaks_it() -> None:
    step = offline_kernel().get("make.edit", EditStep)
    scene = EditScene(
        scene="hook", planned_s=3, made_s=3, kind="video", purpose="hook", action="driving"
    )
    brief = EditBrief(scenes=(scene,), duration_s=3, language="aeb", product="{}")
    assert "# Expertise: tunisian-darija" in step.quote(brief).request.system
    french = brief.model_copy(update={"language": "fr-FR"})
    assert "# Expertise: tunisian-darija" not in step.quote(french).request.system
