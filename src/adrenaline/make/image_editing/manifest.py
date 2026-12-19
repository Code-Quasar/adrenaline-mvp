from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Image editing",
    summary="Inpainting, background swaps and upscaling of existing images.",
    cost=CostClass.PAID,
)
