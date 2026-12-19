"""The checks Decide and Plan answers are reviewed with, on the blender run's real mistakes."""

from adrenaline.decide import checks
from tests.samples import understanding

SOURCE = checks.source_text(understanding())


def test_numbers_must_be_stated() -> None:
    assert checks.ungrounded("cta", "Un bol de 380 ml, 39 EUR.", SOURCE) == []
    [problem] = checks.ungrounded("cta", "Nettoyé en 10 secondes.", SOURCE)
    assert "10 is not stated" in problem


def test_web_addresses_must_be_given() -> None:
    [problem] = checks.ungrounded("offer", "Sur blender-go.fr", SOURCE)
    assert "blender-go.fr" in problem


def test_a_price_keeps_the_currency_the_source_states() -> None:
    source = checks.source_text(
        understanding().model_copy(
            update={"product": understanding().product.model_copy(update={"price": "$39.99"})}
        )
    )
    problems = checks.ungrounded("offer", "Seulement 39,99 €", source)
    assert any("EUR" in p for p in problems)
    # The market's own currency is where the ad runs, not a stated price.
    assert "EUR" not in source.split('"price"')[1].split(",")[0]


def test_actions_may_not_ask_for_graphics() -> None:
    printed = checks.printed(understanding())
    ok = "A woman's hand presses the jar's button; the brand name 'Pocket Blender' on the jar."
    assert checks.text_in_frame("hook", ok, printed) == []
    [problem] = checks.text_in_frame(
        "offer", "A red starburst with the price, countdown '30 sec'", printed
    )
    assert "starburst" in problem
    assert "'30 sec'" in problem


def test_lines_fit_their_time() -> None:
    assert checks.fits_time("hook", "Un smoothie frais en 30 secondes.", 3) == []
    [problem] = checks.fits_time(
        "proof", "Plus de deux mille clients satisfaits le recommandent déjà chaque jour.", 3
    )
    assert "11 words for 3 s" in problem


def test_titles_are_short_plain_and_new() -> None:
    assert checks.title_fits("hook", "Zéro vaisselle", "Un smoothie frais en 30 secondes.") == []
    problems = checks.title_fits(
        "hook", "Smoothie au bureau ● 30 secondes ● Zéro vaisselle ● USB-C", None
    )
    assert len(problems) == 2  # separators, and too many words
    [repeat] = checks.title_fits("demo", "Smoothie frais", "Un smoothie frais en 30 secondes.")
    assert "repeats the voiceover" in repeat


def test_the_viewer_is_addressed_one_way() -> None:
    assert checks.one_address("fr-FR", ["Vous allez adorer.", "Votre smoothie."]) == []
    assert checks.one_address("fr-FR", ["Vous allez adorer.", "Prends le tien."]) == []
    assert checks.one_address("fr-FR", ["Vous allez adorer.", "Ton smoothie t'attend."])
    assert checks.one_address("en-GB", ["You and your smoothie."]) == []


def test_numbers_match_however_they_are_written() -> None:
    source = '{"features": ["Six stainless steel blades"], "proof": "4.6 from 2,318 reviews"}'
    assert checks.ungrounded("proof", "6 lames, 4,6 sur 5 et 2 318 avis", source) == [
        "proof: 5 is not stated anywhere in the product profile; use only numbers it states, "
        "or say it without a number"
    ]
