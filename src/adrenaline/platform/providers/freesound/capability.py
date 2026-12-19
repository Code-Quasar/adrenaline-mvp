"""The Freesound client, when the settings hold a Freesound API key.

Nothing else reads its credentials.
"""

from adrenaline.kernel.factory import Kernel
from adrenaline.platform.providers.freesound.client import FreesoundClient


def build(kernel: Kernel) -> FreesoundClient | None:
    key = kernel.settings.freesound_api_key
    if key is None:
        return None
    client = FreesoundClient(api_key=key.get_secret_value())
    kernel.on_close(client.aclose)
    return client
