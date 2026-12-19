from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Google provider",
    summary=(
        "Gemini platform clients in our GCP project (a billable client that never retries), "
        "Cloud Storage hand-off, and adapters for Nano Banana and Omni."
    ),
    cost=CostClass.PAID,
    depends_on=(
        "platform.catalog",
        "platform.generation",
    ),
    public=(
        "capability",
        "schemas",
        "provider",
        "interactions",
        "nano_banana",
        "omni",
        "storage",
        "errors",
    ),
)
