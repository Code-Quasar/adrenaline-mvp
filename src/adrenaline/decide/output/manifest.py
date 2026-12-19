from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Output",
    summary="Platforms, aspect ratios, durations and how many variations to deliver.",
    cost=CostClass.FREE,
    depends_on=("understand.market",),
)
