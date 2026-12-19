from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Composition",
    summary="Assembles the final ad: scenes, voice, music, effects, captions and brand end card.",
    cost=CostClass.FREE,
    depends_on=(
        "decide.output",
        "make.edit",
        "plan",
        "platform.assets",
        "platform.generation",
    ),
    consumes=(
        "CutScene",
        "EndCardPlan",
        "Edit",
    ),
    produces=("Cut",),
)
