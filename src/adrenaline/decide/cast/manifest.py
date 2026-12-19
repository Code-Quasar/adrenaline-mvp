from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Cast",
    summary=(
        "Who appears: presenter, models or hands only, and how they look, from consented "
        "references."
    ),
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
        "Script",
    ),
    produces=("Cast",),
)
