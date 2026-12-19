from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Storyboard",
    summary=(
        "Scene by scene: shot, line, duration and what each scene must show. The plan a "
        "merchant edits."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "decide",
        "platform.reasoning",
        "understand",
    ),
    consumes=(
        "Understanding",
        "CreativeBrief",
    ),
    produces=("Storyboard",),
)
