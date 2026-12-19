from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Set and props",
    summary="What is in the frame around the product: surfaces, props and dressing.",
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
        "Script",
        "Location",
        "Style",
    ),
    produces=("SetAndProps",),
)
