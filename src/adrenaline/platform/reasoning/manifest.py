from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Reasoning runtime",
    summary=(
        "Runs each feature's LLM call as engine work, like the media models: priced from the "
        "catalog, simulated in plan mode, recorded in the ledger, its answer a checked schema "
        "saved as JSON."
    ),
    cost=CostClass.REASONING,
    depends_on=(
        "platform.assets",
        "platform.catalog",
        "platform.providers",
        "platform.providers.google",
        "platform.providers.openai_compat",
        "platform.skills",
    ),
    partial="no tools or images yet; Gemini, or any OpenAI-compatible endpoint",
)
