from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Media store",
    summary="Stores media bytes by validated key with their hash and size; local disk today.",
    cost=CostClass.FREE,
    depends_on=(),
)
