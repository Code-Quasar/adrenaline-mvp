from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Script",
    summary=(
        "The words, scene by scene: voice-over, dialogue and on-screen lines, in the market's"
        " language mix."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "decide.format",
        "decide.hook",
        "decide.strategy",
        "platform.reasoning",
        "understand",
    ),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
    ),
    produces=("Script",),
)
