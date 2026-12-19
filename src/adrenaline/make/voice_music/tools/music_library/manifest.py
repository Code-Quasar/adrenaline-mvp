from adrenaline.kernel.contract import CostClass, ToolManifest

MANIFEST = ToolManifest(
    title="Music library",
    summary=(
        "Searches the music library by mood, tempo and length; returns tracks with their licence."
    ),
    cost=CostClass.FREE,
    sources=("query",),
    fills="music",
)
