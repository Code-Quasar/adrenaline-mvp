"""Checks on what Decide and Plan write, run before anything is paid for.

Each returns problems as sentences a model can act on: steps use them in
`review`, so a failing answer is rewritten once with the problems listed.
They are plain code and cheap, so they also guard the plan Make is given.

- grounded: every number, price and web address said or shown is in the source.
- no text in frame: actions describe only what is physically there; words on
  screen are added by the edit, never drawn by the video model.
- timing: a line can be said in its time; a title can be read at a glance.
- one address: the viewer is spoken to one way throughout.
"""

import re
from collections.abc import Iterable

from adrenaline.understand.handoff import Understanding

# Comfortable speech for a voiceover a viewer must follow: about 150 words a minute.
WORDS_PER_SECOND = 2.5
TITLE_MAX_WORDS = 6

# A number, with its thousands kept together: "2,318", "2 318" (French) and "39,99".
_NUMBER = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+(?:[.,]\d+)*")
# Numbers a source may write in words, in English and French; enough for counts
# like "six blades".
_SPELLED_BY_NUMBER = {
    0: ("zero", "zéro"), 1: ("one", "un", "une"), 2: ("two", "deux"), 3: ("three", "trois"),
    4: ("four", "quatre"), 5: ("five", "cinq"), 6: ("six",), 7: ("seven", "sept"),
    8: ("eight", "huit"), 9: ("nine", "neuf"), 10: ("ten", "dix"), 11: ("eleven", "onze"),
    12: ("twelve", "douze"), 15: ("fifteen", "quinze"), 20: ("twenty", "vingt"),
}  # fmt: skip
_SPELLED = {word: str(n) for n, words in _SPELLED_BY_NUMBER.items() for word in words}
_ADDRESS = re.compile(
    r"\b(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|fr|net|org|io|co|shop|store|eu|de|es|it|uk|be|ch)\b",
    re.IGNORECASE,
)
_CURRENCIES = {
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD",
    "£": "GBP", "gbp": "GBP",
}  # fmt: skip
_CURRENCY = re.compile(r"[€$£]|\b(?:eur|euros?|usd|dollars?|gbp)\b", re.IGNORECASE)
_SEPARATORS = re.compile(r"[●•·|▪■◆★]")
# Asking a video model for these makes it draw letters, numbers and graphics.
_GRAPHICS = re.compile(
    r"\b(?:on[- ]screen|text|texts|caption|captions|subtitle|subtitles|title card|headline|"
    r"badge|badges|sticker|stickers|infographic|graphic|graphics|overlay|overlays|countdown|"
    r"starburst|price tag|emoji|emojis|checkmark|split[- ]screen|lower third|logo animation|"
    r"typography|lettering|words appear)\b",
    re.IGNORECASE,
)
# Text in quotes: straight, curly (U+2018/2019, U+201C/201D) and French guillemets.
# A quote opens after a space and closes before one, so "the woman's hand" is no quote.
_QUOTED = re.compile(
    "(?:^|(?<=[\\s(:]))['\u2018\"\u201c\u00ab]\\s*([^'\u2019\"\u201d\u00bb\\n]{2,80}?)"
    "\\s*['\u2019\"\u201d\u00bb](?=[\\s.,;:!?)]|$)"
)
_FORMAL_FR = re.compile(r"\b(?:vous|votre|vos)\b", re.IGNORECASE)
_FAMILIAR_FR = re.compile(r"\b(?:tu|ton|ta|tes|toi|t'|te)\b", re.IGNORECASE)


def source_text(understanding: Understanding) -> str:
    """Everything known to be true about the product and brand, as text.

    The market is left out: its currency is where the ad runs, not a price anyone stated.
    """
    parts = [understanding.product.model_dump_json()]
    if understanding.brand is not None:
        parts.append(understanding.brand.model_dump_json())
    return "\n".join(parts)


def printed(understanding: Understanding) -> tuple[str, ...]:
    """Words really printed on the product or its packaging, which a frame may show."""
    names = [understanding.product.name]
    if understanding.brand is not None:
        names += [understanding.brand.name, understanding.brand.tagline or ""]
    return tuple(name for name in names if name)


def _numbers(text: str, *, spelled: bool = False) -> set[str]:
    """Numbers as their digits alone, so "2,318", "2 318" and "2318" are one number."""
    found = {re.sub(r"\D", "", number) for number in _NUMBER.findall(text)}
    if spelled:
        found |= {_SPELLED[w] for w in re.findall(r"\w+", text.lower()) if w in _SPELLED}
    return found


def ungrounded(where: str, text: str | None, source: str) -> list[str]:
    """Numbers, web addresses and currencies in `text` that the source does not state."""
    if not text:
        return []
    problems: list[str] = []
    known = _numbers(source, spelled=True)
    invented = sorted(_numbers(text) - known - {"1"})
    if invented:
        problems.append(
            f"{where}: {', '.join(invented)} is not stated anywhere in the product profile; "
            "use only numbers it states, or say it without a number"
        )
    lowered = source.lower()
    for address in _ADDRESS.findall(text):
        if address.lower().rstrip(".") not in lowered:
            problems.append(
                f"{where}: the web address {address} is not in the source; never invent one"
            )
    stated = {_CURRENCIES[c.lower()] for c in _CURRENCY.findall(source)}
    for currency in {_CURRENCIES[c.lower()] for c in _CURRENCY.findall(text)} - stated:
        problems.append(
            f"{where}: the source states no price in {currency}; quote a price only as the "
            "source writes it, in its currency, or leave the price out"
        )
    return problems


def text_in_frame(where: str, action: str, allowed: Iterable[str] = ()) -> list[str]:
    """An action that asks the video model to draw words or graphics.

    `allowed` are words really printed in the world, like the product's own label.
    """
    allow = [a.lower() for a in allowed if a]
    found = {m.group(0).lower() for m in _GRAPHICS.finditer(action)}
    quoted = [q for q in _QUOTED.findall(action) if not any(a in q.lower() for a in allow)]
    if not found and not quoted:
        return []
    what = ", ".join(sorted(found) + [f"'{q}'" for q in quoted])
    return [
        f"{where}: the action asks for words or graphics in frame ({what}). Describe only what "
        "a camera would film: people, the product, hands, objects, light. Text, prices, "
        "badges and titles are added in the edit from on_screen_text, never drawn"
    ]


def words(text: str) -> int:
    return len([w for w in re.split(r"\s+", text) if re.search(r"\w", w)])


def fits_time(where: str, line: str | None, seconds: float) -> list[str]:
    """A voiceover that cannot be said clearly in its seconds."""
    if not line:
        return []
    most = int(WORDS_PER_SECOND * seconds)
    count = words(line)
    if count <= most:
        return []
    return [
        f"{where}: the voiceover has {count} words for {seconds:g} s; at most {most} can be "
        "said clearly. Cut words, or give it more time"
    ]


def title_fits(where: str, title: str | None, line: str | None = None) -> list[str]:
    """On-screen text that is too long to read at a glance, or that repeats the voiceover."""
    if not title:
        return []
    problems: list[str] = []
    if _SEPARATORS.search(title):
        problems.append(f"{where}: on-screen text uses separator symbols; write plain words")
    count = words(_SEPARATORS.sub(" ", title))
    if count > TITLE_MAX_WORDS:
        problems.append(
            f"{where}: on-screen text has {count} words; at most {TITLE_MAX_WORDS}, read at a "
            "glance"
        )
    if line and _repeats(title, line):
        problems.append(
            f"{where}: on-screen text repeats the voiceover, which the captions already show; "
            "make it add something or leave it out"
        )
    return problems


def _repeats(title: str, line: str) -> bool:
    def content(text: str) -> set[str]:
        return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 3}

    shown = content(title)
    return bool(shown) and len(shown & content(line)) / len(shown) >= 0.7


def one_address(language: str, lines: Iterable[str | None]) -> list[str]:
    """Spoken to as both 'vous' and 'tu' (French), which reads as careless."""
    if not language.lower().startswith("fr"):
        return []
    said = " ".join(line for line in lines if line)
    if _FORMAL_FR.search(said) and _FAMILIAR_FR.search(said):
        return [
            "the lines mix 'vous' and 'tu'; address the viewer one way throughout, as the "
            "brand's voice does, else 'vous'"
        ]
    return []
