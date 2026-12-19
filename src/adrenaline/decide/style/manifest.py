from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Style",
    summary="The look and camera language: palette, grade, lens, shot types and motion.",
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
        "Script",
    ),
    produces=("Style",),
)
