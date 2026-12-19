from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Quality check",
    summary=(
        "After every output, compares what was measured with what the feature asked for: "
        "aspect, duration, audio. Technical checks only; no visual or brand review yet."
    ),
    cost=CostClass.FREE,
    depends_on=("platform.media",),
    order=80,
    applies=(CostClass.PAID,),
    partial="Technical checks only; no visual or brand review yet.",
)
