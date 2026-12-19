from typing import Any, cast

import pytest

from adrenaline.core.errors import ConflictError
from adrenaline.kernel.chain import Call, Outcome, OutcomeStatus
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.kernel.step import Step


class Brief(FrozenSchema):
    text: str


class Answer(FrozenSchema):
    words: int


class Counting(Step[Brief, Answer]):
    version = "test.count/1"

    def __init__(self, value: object = None, stand_in: Answer | None = None) -> None:
        self.value = value
        self.stand_in = stand_in

    def quote(self, brief: Brief) -> Any:
        return len(brief.text.split())

    async def perform(self, call: Call) -> Outcome:
        return Outcome(OutcomeStatus.SUCCEEDED, value=self.value)

    def placeholder(self, call: Call) -> Answer | None:
        return self.stand_in


class Kind[B, R](Step[B, R]):
    """A kind in between, generic like `ReasoningStep`."""


class Feature(Kind[Brief, Answer]):
    version = "test.feature/1"

    def quote(self, brief: Brief) -> Any:
        return None

    async def perform(self, call: Call) -> Outcome:
        return Outcome(OutcomeStatus.SUCCEEDED)


CALL = cast(Call, None)


def test_types_come_from_the_declaration() -> None:
    assert Counting.brief_type() is Brief
    assert Counting.result_type() is Answer


def test_types_are_found_through_a_kind() -> None:
    assert Feature.brief_type() is Brief
    assert Feature.result_type() is Answer


def test_a_kind_alone_has_no_types() -> None:
    with pytest.raises(TypeError, match="does not say its Step types"):
        Kind.result_type()


async def test_send_returns_the_promised_result() -> None:
    outcome = await Counting(Answer(words=3)).send(CALL)
    assert outcome.value == Answer(words=3)


async def test_send_rejects_a_result_of_the_wrong_type() -> None:
    with pytest.raises(TypeError, match="returned a Brief, not a Answer"):
        await Counting(Brief(text="no")).send(CALL)


async def test_simulate_without_a_placeholder_carries_no_value() -> None:
    outcome = await Counting().simulate(CALL)
    assert outcome.status is OutcomeStatus.SUCCEEDED
    assert outcome.value is None


async def test_simulate_hands_on_the_placeholder() -> None:
    outcome = await Counting(stand_in=Answer(words=0)).simulate(CALL)
    assert outcome.value == Answer(words=0)
    assert outcome.message is None


async def test_one_call_steps_have_nothing_to_resume() -> None:
    with pytest.raises(ConflictError, match="nothing to resume"):
        await Counting().resume(CALL)


def test_media_steps_take_their_types_through_their_kind() -> None:
    from adrenaline.make.image.capability import ImageStep
    from adrenaline.make.image.schemas import KeyframeBrief
    from adrenaline.make.video.capability import VideoStep
    from adrenaline.make.video.schemas import ClipBrief
    from adrenaline.platform.generation.capability import Rendered

    assert (ImageStep.brief_type(), ImageStep.result_type()) == (KeyframeBrief, Rendered)
    assert (VideoStep.brief_type(), VideoStep.result_type()) == (ClipBrief, Rendered)
