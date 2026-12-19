from adrenaline.kernel.contract import CostClass, ToolManifest

MANIFEST = ToolManifest(
    title="Style from an image",
    summary=(
        "Reads an image the merchant likes and writes it as an editable style: palette, "
        "light, camera and mood."
    ),
    cost=CostClass.REASONING,
    sources=("image",),
    fills="style",
)
