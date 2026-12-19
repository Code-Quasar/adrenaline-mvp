from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Product shots",
    summary="How the product is shown so it stays exact: angles, close-ups, packshot, in use.",
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
        "Script",
    ),
    produces=("ProductShots",),
)
