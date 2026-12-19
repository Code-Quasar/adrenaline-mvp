"""Market expertise a reasoning step draws on when the ad is for that market.

A step says what it needs of the market (its language, its culture, or both);
the ad's market decides which skills that brings. A market with no pack here
adds nothing, so a new market is one entry, not a change to every step.
"""

from enum import StrEnum

from pydantic import BaseModel


class Local(StrEnum):
    LANGUAGE = "language"  # writing or directing words in the market's own speech
    CULTURE = "culture"  # people, places, trust, occasions as the market lives them


# By ISO country code: the skills each need brings for that market.
PACKS: dict[str, dict[Local, tuple[str, ...]]] = {
    "TN": {
        Local.LANGUAGE: (
            "tunisian-darija",
            "tunisian-darija/references/language-features.md",
            "tunisian-darija/references/code-switching-and-register.md",
            "tunisian-darija/references/natural-phrasing.md",
            "tunisian-darija/references/script-and-spelling.md",
            "tunisian-darija/references/advertising-dialogue.md",
        ),
        Local.CULTURE: ("tunisian-market",),
    },
}

# Languages that place an ad in a market even when no market profile is at hand.
LANGUAGE_COUNTRY = {"aeb": "TN", "ar-tn": "TN", "aeb-tn": "TN"}

DEPTH = 3


def country_of(brief: object) -> str | None:
    """The ad's market, found in the brief: its market profile, or its language."""
    country = _find_country(brief, DEPTH)
    if country is not None:
        return country.upper()
    language = getattr(brief, "language", None)
    if isinstance(language, str):
        return LANGUAGE_COUNTRY.get(language.lower())
    return None


def local_skills(brief: object, needs: frozenset[Local]) -> tuple[str, ...]:
    """The skills the step's needs bring for the brief's market, in a stable order."""
    if not needs:
        return ()
    pack = PACKS.get(country_of(brief) or "", {})
    return tuple(skill for need in Local if need in needs for skill in pack.get(need, ()))


def _find_country(value: object, depth: int) -> str | None:
    """The country of the first `market` field found: any schema with a `country` code."""
    if depth == 0 or not isinstance(value, BaseModel):
        return None
    market = getattr(value, "market", None)
    country = getattr(market, "country", None)
    if isinstance(country, str):
        return country
    for name in type(value).model_fields:
        found = _find_country(getattr(value, name), depth - 1)
        if found is not None:
            return found
    return None
