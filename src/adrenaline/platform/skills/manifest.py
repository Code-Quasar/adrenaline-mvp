from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Skills library",
    summary=(
        "Loads the professional creative skills from skills/ with a version, for reasoning prompts."
    ),
    cost=CostClass.FREE,
    depends_on=(),
)
