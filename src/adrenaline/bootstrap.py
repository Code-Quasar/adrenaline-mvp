"""Composition root: the one place that turns settings into live objects.

Entry points (the API process, the worker, scripts) call `build_engine_room`
once and pass what they need onward by constructor. Nothing else reads
secrets or constructs provider clients.
"""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine

from adrenaline.assets.store import LocalMediaStore, MediaStore
from adrenaline.core import trace
from adrenaline.core.logging import Redactor, configure_logging
from adrenaline.core.settings import Settings
from adrenaline.db.session import SessionFactory, create_engine, create_session_factory
from adrenaline.foundation.catalog import ModelCatalog
from adrenaline.foundation.google.provider import GoogleProvider, load_credentials
from adrenaline.foundation.pricing import PricingCatalog
from adrenaline.intelligence.skills import SkillLibrary
from adrenaline.tenancy.service import TenancyService


@dataclass(frozen=True, slots=True)
class EngineRoom:
    settings: Settings
    engine: AsyncEngine
    sessions: SessionFactory
    models: ModelCatalog
    pricing: PricingCatalog
    google: GoogleProvider | None
    media: MediaStore
    skills: SkillLibrary
    tenancy: TenancyService

    async def aclose(self) -> None:
        if self.google is not None:
            await self.google.aclose()
        await self.engine.dispose()


def build_engine_room(settings: Settings, *, configure_logs: bool = True) -> EngineRoom:
    if configure_logs:
        configure_logging(settings.log_level, settings.secret_values())
    trace.configure(Redactor(settings.secret_values()))
    engine = create_engine(settings.database_url)
    sessions = create_session_factory(engine)
    models = ModelCatalog.load()
    google = None
    if settings.gcp_project is not None and settings.gcp_bucket is not None:
        google = GoogleProvider(
            project=settings.gcp_project,
            location=settings.gcp_location,
            bucket=settings.gcp_bucket,
            credentials=load_credentials(settings.gcp_credentials_file),
            timeout_ms=settings.model_request_timeout_ms,
        )
    return EngineRoom(
        settings=settings,
        engine=engine,
        sessions=sessions,
        models=models,
        pricing=PricingCatalog.load(models),
        google=google,
        media=LocalMediaStore(settings.media_root),
        skills=SkillLibrary.load(settings.skills_root),
        tenancy=TenancyService(sessions),
    )
