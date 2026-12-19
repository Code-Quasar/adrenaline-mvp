from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Model catalog",
    summary=(
        "Every model the engine may use, with its capabilities and limits, from catalog.yaml."
    ),
    cost=CostClass.FREE,
    depends_on=(),
)
