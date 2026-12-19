"""Decide > Output: which frames to deliver, worked out from the platforms the ad runs on.

Local and free: each platform has a native frame. Vertical comes first, since
it is what short-form platforms show full screen.
"""

from adrenaline.decide.output.schemas import AspectRatio, EndCard, Output, OutputBrief
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.step import ComputeStep
from adrenaline.understand.market.schemas import Platform

NATIVE_FRAME: dict[Platform, AspectRatio] = {
    Platform.TIKTOK: "9:16",
    Platform.INSTAGRAM_REELS: "9:16",
    Platform.YOUTUBE_SHORTS: "9:16",
    Platform.SNAPCHAT: "9:16",
    Platform.INSTAGRAM_FEED: "4:5",
    Platform.FACEBOOK_FEED: "4:5",
}
_ORDER: tuple[AspectRatio, ...] = ("9:16", "4:5", "1:1", "16:9")


class OutputStep(ComputeStep[OutputBrief, Output]):
    version = "decide.output/1"

    def compute(self, brief: OutputBrief) -> Output:
        platforms = brief.market.platforms
        frames = {NATIVE_FRAME[platform] for platform in platforms}
        brand = brief.brand
        end_card = None
        if brand is not None:
            end_card = EndCard(logo=brand.logo is not None, text=brand.tagline)
        return Output(
            platforms=platforms,
            aspect_ratios=tuple(frame for frame in _ORDER if frame in frames),
            end_card=end_card,
        )


def build(kernel: Kernel) -> OutputStep:
    return OutputStep()
