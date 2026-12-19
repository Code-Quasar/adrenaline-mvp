from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Media generation",
    summary=(
        "The kinds of step whose work is a model making media: MediaStep for one call, "
        "JobStep for long jobs that are polled and resumed. Each stores and probes the file "
        "and returns it as Rendered."
    ),
    cost=CostClass.PAID,
    depends_on=(
        "platform.assets",
        "platform.catalog",
        "platform.media",
        "platform.providers",
    ),
)
