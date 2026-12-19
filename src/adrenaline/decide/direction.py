"""What Decide's art direction is decided from, once the script is written.

Every art-direction step (cast, location, style, product shots, voice, edit,
captions) reads the same brief, so they can run together; light and set are
decided after, from the place and the style they must fit.
"""

from adrenaline.decide.environment.location.schemas import Location
from adrenaline.decide.format.schemas import Format
from adrenaline.decide.hook.schemas import Hook
from adrenaline.decide.script.schemas import Script
from adrenaline.decide.strategy.schemas import Strategy
from adrenaline.decide.style.schemas import Style
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.handoff import Understanding


class DirectionBrief(FrozenSchema):
    """The product and every choice made up to the script."""

    understanding: Understanding
    strategy: Strategy
    format: Format
    hook: Hook
    script: Script


class SettingBrief(FrozenSchema):
    """The same, with the place and the look the light and the set must fit."""

    understanding: Understanding
    strategy: Strategy
    format: Format
    hook: Hook
    script: Script
    location: Location
    style: Style
