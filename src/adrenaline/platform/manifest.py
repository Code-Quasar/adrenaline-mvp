from adrenaline.kernel.contract import Area, LayerManifest

MANIFEST = LayerManifest(
    title="Platform",
    summary=(
        "The plumbing features and middleware stand on: database, media store, model catalog,"
        " provider clients, tenancy, skills. Not part of the engine map."
    ),
    area=Area.PLATFORM,
    rank=8,
)
