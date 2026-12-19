from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Location",
    summary="Where scenes happen: home, street, studio or store, true to the market.",
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
        "Script",
    ),
    produces=("Location",),
)
