"""The Google provider, when the settings name a GCP project and bucket.

Nothing else reads provider credentials.
"""

from adrenaline.kernel.factory import Engine
from adrenaline.platform.providers.google import provider
from adrenaline.platform.providers.google.provider import GoogleProvider


def build(engine: Engine) -> GoogleProvider | None:
    settings = engine.settings
    if settings.gcp_project is None or settings.gcp_bucket is None:
        return None
    google = GoogleProvider(
        project=settings.gcp_project,
        location=settings.gcp_location,
        bucket=settings.gcp_bucket,
        credentials=provider.load_credentials(settings.gcp_credentials_file),
        timeout_ms=settings.model_request_timeout_ms,
    )
    engine.on_close(google.aclose)
    return google
