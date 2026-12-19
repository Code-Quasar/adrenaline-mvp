from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Light and time",
    summary="Time of day, season and the light it brings: golden hour, studio, night.",
    cost=CostClass.REASONING,
    depends_on=("platform.reasoning",),
    consumes=(
        "Understanding",
        "Strategy",
        "Format",
        "Hook",
        "Script",
        "Location",
        "Style",
    ),
    produces=("LightAndTime",),
)
