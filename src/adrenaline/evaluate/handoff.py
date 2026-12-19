"""What Evaluate hands back: a verdict, and which scenes to make again."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from adrenaline.evaluate.critique.schemas import Issue, Severity
from adrenaline.evaluate.score.schemas import Score
from adrenaline.kernel.contract import FrozenSchema


class Verdict(StrEnum):
    SHIP = "ship"
    RETRY = "retry"  # make some scenes again
    REWORK = "rework"  # back to Decide or Plan


class Review(FrozenSchema):
    variant: str
    verdict: Verdict
    issues: tuple[Issue, ...] = ()
    scores: tuple[Score, ...] = ()
    summary: str = Field(description="The verdict in two sentences, for the merchant.")

    @model_validator(mode="after")
    def _no_shipping_blockers(self) -> Self:
        if self.verdict is Verdict.SHIP and any(
            i.severity is Severity.BLOCKER for i in self.issues
        ):
            raise ValueError("a cut with a blocker cannot ship")
        return self

    def retry_scenes(self) -> list[str]:
        """Scenes with a blocker or major issue, in the order found."""
        found: list[str] = []
        for issue in self.issues:
            if issue.scene and issue.severity is not Severity.MINOR and issue.scene not in found:
                found.append(issue.scene)
        return found
