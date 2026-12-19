from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Hook",
    summary="The first two seconds: the line, the image and the motion that stop the scroll.",
    cost=CostClass.REASONING,
    depends_on=(
        "decide.strategy",
        "platform.reasoning",
        "understand",
    ),
    consumes=(
        "Understanding",
        "Strategy",
    ),
    produces=("Hook",),
)
