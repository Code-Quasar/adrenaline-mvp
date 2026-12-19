from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Merchant assets",
    summary=(
        "The merchant's own photos and footage, understood once: what is in them, their "
        "quality and usable shots."
    ),
    cost=CostClass.REASONING,
)
