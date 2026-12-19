from adrenaline.kernel.contract import CostClass, ToolManifest

MANIFEST = ToolManifest(
    title="Cast from a photo",
    summary=(
        "Turns a consented photo of a person into an identity keyframe, with its consent record."
    ),
    cost=CostClass.REASONING,
    sources=("image",),
    fills="cast",
)
