from adrenaline.kernel.contract import Area, LayerManifest

MANIFEST = LayerManifest(
    title="Plan",
    summary=(
        "Turns decisions into a storyboard of scenes: what each shot is, what to reuse or "
        "generate, which model makes it, and what must stay consistent."
    ),
    area=Area.FEATURE,
    rank=4,
    hands_on="ProductionPlan",
)
