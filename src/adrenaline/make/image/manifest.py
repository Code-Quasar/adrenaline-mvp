from adrenaline.kernel.contract import CapabilityManifest, CostClass, Setting

MANIFEST = CapabilityManifest(
    title="Image",
    summary=(
        "Makes keyframes and stills with Nano Banana: compiles the brief for the model, sends "
        "it, stores and probes the image."
    ),
    cost=CostClass.PAID,
    depends_on=(
        "platform.assets",
        "platform.catalog",
        "platform.generation",
        "platform.media",
        "platform.providers",
        "platform.providers.google",
    ),
    consumes=("KeyframeBrief",),
    produces=("Rendered",),
    settings=(
        Setting(name="aspect_ratio", summary="Frame shape, from the output's platforms."),
        Setting(name="image_size", summary="1K, 2K or 4K."),
    ),
)
