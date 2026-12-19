from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Critique",
    summary=(
        "Reviews each output against the brief before the merchant sees it: hook strength, "
        "brand fit, product accuracy."
    ),
    cost=CostClass.REASONING,
)
