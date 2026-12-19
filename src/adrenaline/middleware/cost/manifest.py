from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Cost",
    summary=(
        "Prices every billable call before it runs, from the feature's quote and versioned "
        "prices, and prices what the provider reports afterwards."
    ),
    cost=CostClass.FREE,
    depends_on=("platform.catalog",),
    order=40,
    applies=(CostClass.REASONING, CostClass.PAID),
)
