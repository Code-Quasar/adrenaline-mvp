"""What a keyframe should be, as other features describe it."""

from pathlib import Path

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.make.inputs import Prompt


class KeyframeBrief(FrozenSchema):
    prompt: Prompt
    aspect_ratio: str = "9:16"
    image_size: str = "2K"
    references: tuple[Path, ...] = ()
