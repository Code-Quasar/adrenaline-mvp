from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Engine Console API",
    summary=(
        "Local HTTP API and live trace stream for the Engine Console: estimate, confirm, run "
        "and inspect attempts."
    ),
    cost=CostClass.FREE,
    depends_on=(
        "make",
        "make.image",
        "make.video",
        "middleware.approval",
        "middleware.cost",
        "middleware.ledger",
        "platform.assets",
        "platform.catalog",
        "platform.db",
        "platform.tenancy",
    ),
)
