from adrenaline.kernel.contract import CostClass, ToolManifest

MANIFEST = ToolManifest(
    title="Sound effects library",
    summary=(
        "Searches the sound library by description and length; returns clips with their licence."
    ),
    cost=CostClass.FREE,
    sources=("query",),
    fills="effects",
)
