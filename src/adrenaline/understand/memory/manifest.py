from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Memory",
    summary=(
        "What the merchant kept, rejected, locked and liked across projects, so every new ad "
        "starts from it."
    ),
    cost=CostClass.FREE,
)
