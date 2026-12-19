from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Lab command line",
    summary=(
        "Developer command line for one keyframe or clip by hand, with the same estimate, "
        "confirmation and ledger."
    ),
    cost=CostClass.FREE,
    depends_on=(
        "make",
        "make.image",
        "make.video",
        "middleware.cost",
        "middleware.ledger",
        "platform.db",
        "platform.tenancy",
        "understand.product",
    ),
)
