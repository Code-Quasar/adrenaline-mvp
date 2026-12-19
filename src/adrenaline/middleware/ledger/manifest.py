from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Ledger and trace",
    summary=(
        "Every paid call is recorded before it is sent, sent at most once, closed with its "
        "outcome and actual cost, and traced event by event."
    ),
    cost=CostClass.FREE,
    depends_on=(
        "middleware.cost",
        "platform.assets",
        "platform.catalog",
        "platform.db",
        "platform.providers",
    ),
    order=70,
    applies=(CostClass.REASONING, CostClass.PAID),
    public=(
        "capability",
        "schemas",
        "models",
        "trace_store",
    ),
)
