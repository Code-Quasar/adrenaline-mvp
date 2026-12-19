from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Production planner",
    summary="Orders the work into a run: what is made first and what waits on what.",
    cost=CostClass.FREE,
)
