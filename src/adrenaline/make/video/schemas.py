"""What a clip should be, as other features describe it."""

from pathlib import Path

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.make.inputs import Prompt


class ClipBrief(FrozenSchema):
    """What one clip should be. Written by a person (lab) or the planner (later)."""

    prompt: Prompt
    duration_s: int
    aspect_ratio: str = "9:16"
    resolution: str = "720p"
    first_frame: Path | None = None
    references: tuple[Path, ...] = ()
