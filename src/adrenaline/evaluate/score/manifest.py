from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Score",
    summary="Predicts how strong each variation is, to rank them.",
    cost=CostClass.REASONING,
)
