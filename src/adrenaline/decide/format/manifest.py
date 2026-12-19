from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Format",
    summary=(
        "The ad's shape: UGC, demo, before and after, unboxing, talking head or montage, and "
        "its length."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "decide.output",
        "decide.strategy",
        "platform.reasoning",
        "understand",
    ),
    consumes=(
        "Understanding",
        "Strategy",
        "Output",
    ),
    produces=("Format",),
)
