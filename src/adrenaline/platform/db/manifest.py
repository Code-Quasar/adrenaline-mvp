from adrenaline.kernel.contract import CapabilityManifest, CostClass

MANIFEST = CapabilityManifest(
    title="Database",
    summary=(
        "Declarative base, engine and sessions, migrations and the table registry Alembic reads."
    ),
    cost=CostClass.FREE,
    depends_on=(),
    public=(
        "capability",
        "schemas",
        "base",
        "session",
        "migrate",
        "tables",
    ),
)
