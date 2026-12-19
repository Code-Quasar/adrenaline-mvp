from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Mode",
    summary=(
        "Plan, preview or produce: decides per call whether the work runs live or is "
        "simulated at $0, and refuses live work when no provider is configured."
    ),
    cost=CostClass.FREE,
    order=30,
)
