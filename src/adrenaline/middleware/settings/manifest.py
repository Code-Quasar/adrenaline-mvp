from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Settings",
    summary=(
        "Resolves every feature setting: the merchant's lock, else an accepted suggestion, "
        "else the default, and records where each value came from."
    ),
    cost=CostClass.FREE,
    order=20,
)
