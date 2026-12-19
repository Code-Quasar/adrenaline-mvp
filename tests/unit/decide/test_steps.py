import pytest

from adrenaline.decide.cast.schemas import Cast
from adrenaline.decide.format.capability import FormatStep
from adrenaline.decide.format.schemas import FormatBrief
from adrenaline.decide.handoff import CreativeBrief
from adrenaline.decide.hook.capability import HookStep
from adrenaline.decide.hook.schemas import HookBrief
from adrenaline.decide.layer import fit_script, fit_voice
from adrenaline.decide.output.capability import OutputStep
from adrenaline.decide.output.schemas import OutputBrief
from adrenaline.decide.script.capability import ScriptStep
from adrenaline.decide.script.schemas import Beat, Purpose, Script, ScriptBrief
from adrenaline.decide.strategy.capability import StrategyStep
from adrenaline.decide.strategy.schemas import StrategyBrief
from adrenaline.decide.voice.schemas import Delivery, Voice
from adrenaline.kernel.choices import auto
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.testing import offline_kernel
from adrenaline.understand.brand.schemas import BrandKit
from adrenaline.understand.market.schemas import Platform
from adrenaline.understand.product.capability import ProductStep
from adrenaline.understand.product.schemas import ProductSource
from tests.samples import understanding


@pytest.fixture(scope="module")
def kernel() -> Kernel:
    return offline_kernel()


def test_the_examples_chain_into_a_valid_brief(kernel: Kernel) -> None:
    """Plan mode hands each step's example to the next; together they make a whole brief."""
    given = understanding()
    output = kernel.get("decide.output", OutputStep).compute(OutputBrief(market=given.market))
    strategy = kernel.get("decide.strategy", StrategyStep).example(
        StrategyBrief(understanding=given)
    )
    format_ = kernel.get("decide.format", FormatStep).example(
        FormatBrief(understanding=given, strategy=strategy, output=output)
    )
    hook = kernel.get("decide.hook", HookStep).example(
        HookBrief(understanding=given, strategy=strategy)
    )
    script = kernel.get("decide.script", ScriptStep).example(
        ScriptBrief(understanding=given, strategy=strategy, format=format_, hook=hook)
    )
    brief = CreativeBrief(
        strategy=auto(strategy),
        hook=auto(hook),
        format=auto(format_),
        script=auto(script),
        output=auto(output),
    )
    assert brief.script.value.duration_s == format_.duration_s
    assert "simulated" in brief.strategy.value.angle.lower()


def test_each_step_is_told_the_expertise_it_draws_on(kernel: Kernel) -> None:
    given = understanding()
    hook = kernel.get("decide.hook", HookStep)
    strategy = kernel.get("decide.strategy", StrategyStep).example(
        StrategyBrief(understanding=given)
    )
    system = hook.quote(HookBrief(understanding=given, strategy=strategy)).request.system
    assert system.startswith("You are the creative strategist")
    assert "# Expertise: creative-strategy/references/hooks.md" in system


def test_a_step_with_no_skills_keeps_its_instructions_as_written(kernel: Kernel) -> None:
    product = kernel.get("understand.product", ProductStep)
    request = product.quote(ProductSource(text="A cordless blender for smoothies.")).request
    assert request.system == ProductStep.system.strip()


def test_output_delivers_each_platform_native_frame_vertical_first() -> None:
    market = understanding(Platform.FACEBOOK_FEED, Platform.TIKTOK, Platform.INSTAGRAM_REELS).market
    output = OutputStep().compute(OutputBrief(market=market))
    assert output.aspect_ratios == ("9:16", "4:5")
    assert output.end_card is None


def test_a_brand_gets_an_end_card() -> None:
    brand = BrandKit(name="Blendy", voice=("warm",), tagline="Blend anywhere.")
    output = OutputStep().compute(OutputBrief(market=understanding().market, brand=brand))
    assert output.end_card is not None
    assert (output.end_card.logo, output.end_card.text) == (False, "Blend anywhere.")


def beat(id: str, purpose: Purpose, seconds: float, *cast: str) -> Beat:
    return Beat(id=id, purpose=purpose, action="x", duration_s=seconds, cast=cast)


def test_a_script_is_fitted_to_the_format_and_uncast() -> None:
    script = Script(
        beats=(
            beat("a", Purpose.HOOK, 2),
            beat("b", Purpose.DEMO, 10, "mia"),
            beat("c", Purpose.CTA, 4),
        )
    )
    fitted = fit_script(script, 20)
    assert [b.duration_s for b in fitted.beats] == [2.5, 12.5, 5.0]
    assert all(b.cast == () for b in fitted.beats)


def test_a_script_that_already_fits_is_kept() -> None:
    script = Script(beats=(beat("a", Purpose.HOOK, 3), beat("b", Purpose.CTA, 12)))
    assert fit_script(script, 15) is script


def test_spoken_lines_are_never_left_without_a_voice() -> None:
    script = Script(
        beats=(Beat(id="a", purpose=Purpose.HOOK, action="x", duration_s=3, voiceover="Hi."),)
    )
    voice = fit_voice(Voice(delivery=Delivery.NONE, language="fr-FR"), script, Cast())
    assert voice.value.delivery is Delivery.VOICEOVER
    assert voice.note == "the script has spoken lines, so they are read as a voiceover"


def test_nobody_speaks_on_camera_when_nobody_is_cast() -> None:
    script = Script(beats=(Beat(id="a", purpose=Purpose.HOOK, action="x", duration_s=3),))
    voice = fit_voice(Voice(delivery=Delivery.ON_CAMERA, language="fr-FR"), script, Cast())
    assert voice.value.delivery is Delivery.VOICEOVER
