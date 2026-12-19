from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Libraries",
    summary=(
        "Search ports for sound effects, music and stock media: a local folder first, a "
        "provider later. Every item carries its licence."
    ),
    cost=CostClass.FREE,
)
