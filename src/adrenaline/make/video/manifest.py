from adrenaline.kernel.contract import CapabilityManifest, CostClass, Setting

MANIFEST = CapabilityManifest(
    title="Video",
    summary=(
        "Makes clips with Gemini Omni Flash: compiles the brief, uploads its images, follows "
        "the job, stores and probes the video. Running and unknown jobs can be resumed."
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
    consumes=("ClipBrief",),
    produces=("Rendered",),
    settings=(
        Setting(name="duration_s", summary="Clip length, within the model's range."),
        Setting(name="resolution", summary="360p to 4K; higher costs more per second."),
    ),
)
