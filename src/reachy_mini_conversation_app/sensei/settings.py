"""Settings of the Reachy Sensei modes, read from the environment (the instance ``.env`` is loaded into it)."""

import os


SENSEI_DOJO_URL_ENV = "SENSEI_DOJO_URL"
# Short timeouts: the server is on the home network, and the child is waiting for Reachy to answer.
REQUEST_TIMEOUT_S = 3.0


def sensei_dojo_url() -> str | None:
    """Return the base URL of the ``sensei-dojo`` server (e.g. ``http://192.168.1.20:9000``), or None if unset.

    Read at each call rather than at import time, because the instance ``.env`` is loaded after the imports.
    """
    url = os.getenv(SENSEI_DOJO_URL_ENV, "").strip().rstrip("/")
    return url or None
