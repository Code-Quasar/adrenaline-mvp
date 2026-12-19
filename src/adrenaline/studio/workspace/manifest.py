from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Workspace UI",
    summary=(
        "The merchant's screen: start from an intent, see the project, edit any scene, chat, "
        "approve spending."
    ),
    cost=CostClass.FREE,
)
