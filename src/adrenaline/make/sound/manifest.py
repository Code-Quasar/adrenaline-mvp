from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Sound effects",
    summary="Sound effects for each scene, from a library.",
    cost=CostClass.FREE,
    depends_on=(
        "platform.assets",
        "platform.providers.freesound",
    ),
    consumes=("SceneSounds",),
    produces=("SoundEffects",),
)
