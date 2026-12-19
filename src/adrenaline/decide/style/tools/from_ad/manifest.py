from adrenaline.kernel.contract import CostClass, ToolManifest

MANIFEST = ToolManifest(
    title="Style from a reference ad",
    summary="Reads a reference ad and writes its look and camera language as an editable style.",
    cost=CostClass.REASONING,
    sources=("video",),
    fills="style",
)
