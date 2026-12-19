from adrenaline.kernel.contract import CostClass, MiddlewareManifest

MANIFEST = MiddlewareManifest(
    title="Scope",
    summary="Every call runs as one actor in one workspace, and everything it records is theirs.",
    cost=CostClass.FREE,
    order=10,
)
