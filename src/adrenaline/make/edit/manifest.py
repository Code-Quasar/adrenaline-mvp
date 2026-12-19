from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Edit",
    summary=(
        "Decides the cut from the scenes as made: trims, transitions, animated titles and "
        "the end card's words, checked like every line; the renderer draws it."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "decide",
        "platform.reasoning",
    ),
    consumes=("EditScene",),
    produces=("Edit",),
)
