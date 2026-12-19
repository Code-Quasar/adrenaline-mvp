from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Media probe",
    summary="Measures images and clips with ffprobe: size, duration, aspect, audio.",
    cost=CostClass.FREE,
)
