from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Executor",
    summary="Runs a planned production in order, durably, so a crash resumes where it stopped.",
    cost=CostClass.FREE,
)
