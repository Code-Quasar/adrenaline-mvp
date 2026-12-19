"""Make > Edit: how the made scenes are cut together, titled and closed.

The editor decides the edit as data: each scene's trim and the transition
into it, the titles over it and how they move, and the end card's words.
Nothing here is drawn; the renderer draws it, so a change costs nothing.
"""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from adrenaline.kernel.contract import FrozenSchema

# The shortest a shot may play, and the longest a transition may take.
MIN_SHOT_S = 1.0
MAX_TRANSITION_S = 0.6


class Transition(StrEnum):
    CUT = "cut"  # hard cut: the default for short-form
    FADE = "fade"  # crossfade
    SLIDE_LEFT = "slide_left"  # the next shot pushes in from the right
    SLIDE_UP = "slide_up"  # the next shot pushes in from below
    WIPE = "wipe"  # a hard edge sweeps across
    ZOOM = "zoom"  # the next shot punches in from a closer frame


class TitleAnimation(StrEnum):
    POP = "pop"  # springs up from small, for a hook or a punchline
    SLIDE_UP = "slide_up"  # rises into place
    FADE = "fade"
    WORD_BY_WORD = "word_by_word"  # each word lands in turn


class TitlePosition(StrEnum):
    TOP = "top"
    MIDDLE = "middle"
    BOTTOM = "bottom"  # above the captions


class EditScene(FrozenSchema):
    """One made scene, as the editor is shown it."""

    scene: str
    planned_s: float = Field(gt=0, description="How long the storyboard wanted it.")
    made_s: float = Field(gt=0, description="How long the made clip or still really is.")
    kind: str = Field(description="video or image.")
    purpose: str = Field(description="The script beats it plays, like 'hook' or 'cta'.")
    action: str
    voiceover: str | None = None
    on_screen_text: str | None = Field(default=None, description="The storyboard's title, if any.")
    shows_product: bool = False


class EditBrief(FrozenSchema):
    """What the edit is decided from: the made scenes, the edit asked for, the brand."""

    scenes: tuple[EditScene, ...] = Field(min_length=1)
    duration_s: float = Field(gt=0, description="How long the ad lasts before its end card.")
    language: str
    pacing: str | None = None
    transitions: str | None = Field(default=None, description="What Decide's edit asked for.")
    caption_style: str | None = None
    brand_name: str | None = None
    tagline: str | None = None
    brand_colour: str | None = Field(default=None, description="Hex, like '#2bb59a'.")
    end_card_s: float | None = Field(default=None, description="None: the ad has no end card.")
    product: str = Field(description="The product profile, the only source of facts.")


class Shot(FrozenSchema):
    scene: str
    trim_start_s: float = Field(default=0, ge=0, description="Seconds cut from the start.")
    seconds: float = Field(gt=0, description="How long it plays in the cut.")
    transition_in: Transition = Transition.CUT
    transition_s: float = Field(default=0, ge=0, le=MAX_TRANSITION_S)


class Title(FrozenSchema):
    scene: str
    text: str
    at_s: float = Field(default=0, ge=0, description="When it appears, from the scene's start.")
    seconds: float = Field(gt=0)
    animation: TitleAnimation = TitleAnimation.POP
    position: TitlePosition = TitlePosition.TOP
    emphasis: str | None = Field(default=None, description="One word of the text, in the accent.")


class EndCard(FrozenSchema):
    headline: str = Field(description="At most 6 words: the offer or the call to action.")
    button: str | None = Field(default=None, description="A short call, like 'Commander'.")


class Edit(FrozenSchema):
    shots: tuple[Shot, ...] = Field(min_length=1, description="Every scene, in order.")
    titles: tuple[Title, ...] = ()
    end_card: EndCard | None = None
    accent_colour: str | None = Field(default=None, description="Hex, for emphasis and buttons.")

    @model_validator(mode="after")
    def _well_formed(self) -> Self:
        if self.shots[0].transition_in is not Transition.CUT or self.shots[0].transition_s:
            raise ValueError("the first shot starts the ad: it has no transition in")
        for shot in self.shots:
            if shot.transition_in is Transition.CUT and shot.transition_s:
                raise ValueError(f"shot {shot.scene}: a cut takes no time")
        return self

    @property
    def duration_s(self) -> float:
        """The cut's length: transitions overlap the shots they join."""
        return sum(shot.seconds for shot in self.shots) - sum(s.transition_s for s in self.shots)
