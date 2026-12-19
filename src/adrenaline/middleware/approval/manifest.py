from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Approval",
    summary=(
        "Live paid work runs only for the exact amount the person confirmed, and never above "
        "the spending cap. Simulated work needs no approval."
    ),
    cost=CostClass.FREE,
    depends_on=("middleware.cost",),
    order=50,
    applies=(CostClass.PAID,),
    partial="One cap from settings; no per-workspace budgets or approvers yet.",
)
