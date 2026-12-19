from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Router",
    summary=(
        "Picks the model and route for each shot from what it needs and what each model accepts."
    ),
    cost=CostClass.FREE,
)
