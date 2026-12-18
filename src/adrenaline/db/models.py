"""The one place that knows every module's tables, for Alembic."""


def import_all_models() -> None:
    import adrenaline.production.models  # pyright: ignore[reportUnusedImport]
    import adrenaline.tenancy.models  # noqa: F401  # pyright: ignore[reportUnusedImport]
