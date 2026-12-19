from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="OpenAI-compatible provider",
    summary=(
        "Chat client for any OpenAI-compatible endpoint (interim: DeepSeek on Featherless), "
        "with failures mapped to provider-neutral errors."
    ),
    cost=CostClass.REASONING,
    public=("capability", "client"),
)
