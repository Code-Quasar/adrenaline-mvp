from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Continuity",
    summary=(
        "Keeps the cast, product and light the same across scenes with identity keyframes and"
        " references."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "plan.storyboard",
        "platform.reasoning",
        "understand",
    ),
    consumes=(
        "Understanding",
        "Storyboard",
    ),
    produces=("Continuity",),
)
