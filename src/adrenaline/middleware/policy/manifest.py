from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Policy",
    summary=(
        "Checks claims, consent, licences and platform rules before money is spent and before"
        " export."
    ),
    cost=CostClass.FREE,
    order=60,
)
