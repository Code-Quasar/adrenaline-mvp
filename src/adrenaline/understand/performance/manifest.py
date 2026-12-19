from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Performance",
    summary=(
        "Results from ad platforms once ads run: hook rate, click rate, cost per sale, by "
        "variation."
    ),
    cost=CostClass.FREE,
)
