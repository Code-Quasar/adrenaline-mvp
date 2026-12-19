from adrenaline.kernel.contract import Area, LayerManifest

MANIFEST = LayerManifest(
    title="Studio",
    summary=(
        "Entry points that drive the engine: the Engine Console API, the lab command line and"
        " the workspace UI. Wiring and presentation only."
    ),
    area=Area.APP,
    rank=1,
)
