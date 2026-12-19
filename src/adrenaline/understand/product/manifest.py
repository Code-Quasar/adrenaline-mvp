from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Product",
    summary=(
        "What is sold: features, benefits, price, proof points, objections and the product's "
        "look, grounded in the merchant's material; gaps are listed, never invented."
    ),
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=("ProductSource",),
    produces=("ProductProfile",),
    partial="reads text only; fetching the page and reading the photos come next",
)
