from adrenaline.kernel.contract import Area, LayerManifest

MANIFEST = LayerManifest(
    title="Evaluate",
    summary=(
        "Reviews every output against the brief, scores variations, and feeds what was kept "
        "or rejected back into memory."
    ),
    area=Area.FEATURE,
    rank=6,
    hands_on="Review",
)
