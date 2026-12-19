"""The OpenAI-compatible chat client, when the settings name an endpoint and a key.

Nothing else reads its credentials.
"""

from adrenaline.kernel.factory import Engine
from adrenaline.platform.providers.openai_compat.client import ChatClient


def build(engine: Engine) -> ChatClient | None:
    settings = engine.settings
    if settings.llm_base_url is None or settings.llm_api_key is None:
        return None
    client = ChatClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout_s=settings.llm_timeout_s,
    )
    engine.on_close(client.aclose)
    return client
