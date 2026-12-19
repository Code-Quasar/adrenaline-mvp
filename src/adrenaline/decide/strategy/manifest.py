from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Strategy",
    summary=(
        "The goal and the angle: awareness, conversion or retargeting, and the one message "
        "the ad carries."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "platform.reasoning",
        "understand",
        "understand.audience",
    ),
    consumes=("Understanding",),
    produces=("Strategy",),
)
