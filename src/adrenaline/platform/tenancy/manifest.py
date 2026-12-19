from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Workspaces and brands",
    summary=(
        "Workspaces (tenants), memberships, roles and brands; every request acts as one actor"
        " in one workspace."
    ),
    cost=CostClass.FREE,
    depends_on=("platform.db",),
    public=(
        "capability",
        "schemas",
        "service",
        "records",
        "models",
        "lab",
    ),
)
