from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Freesound provider",
    summary=(
        "Searches Freesound for licensed sound effects (CC0 and Attribution only) and "
        "downloads their previews."
    ),
    cost=CostClass.FREE,
    public=("capability", "client"),
)
