"""Where the ``sensei-dojo`` server is: ``SENSEI_DOJO_URL`` when set, otherwise found on the home network (mDNS)."""

import os
import asyncio
import logging

from zeroconf import IPVersion, ServiceStateChange
from zeroconf.asyncio import AsyncZeroconf, AsyncServiceInfo, AsyncServiceBrowser


logger = logging.getLogger(__name__)

SENSEI_DOJO_URL_ENV = "SENSEI_DOJO_URL"
# Short timeouts: the server is on the home network, and the child is waiting for Reachy to answer.
REQUEST_TIMEOUT_S = 3.0
# Announced by sensei-dojo (sensei_dojo/discovery.py); the phone app looks for the same service.
SERVICE_TYPE = "_sensei-dojo._tcp.local."
_DISCOVERY_TIMEOUT_S = 3.0
_RESOLVE_TIMEOUT_MS = 1500

_discovered_url: str | None = None
_discovery_lock = asyncio.Lock()


async def sensei_dojo_url() -> str | None:
    """Return the base URL of ``sensei-dojo`` (e.g. ``http://192.168.1.20:9000``), or None if it cannot be found.

    ``SENSEI_DOJO_URL`` is read at each call, because the instance ``.env`` is loaded after the imports. Without it,
    the server found on the network is kept until ``forget_discovered_url()``.
    """
    global _discovered_url
    configured = os.getenv(SENSEI_DOJO_URL_ENV, "").strip().rstrip("/")
    if configured:
        return configured
    async with _discovery_lock:  # concurrent callers share one search
        if _discovered_url is None:
            try:
                _discovered_url = await asyncio.wait_for(_browse(), _DISCOVERY_TIMEOUT_S)
                logger.info("Found sensei-dojo on the network at %s", _discovered_url)
            except asyncio.TimeoutError:
                logger.debug("No sensei-dojo server announced on the network")
            except OSError as exc:
                logger.warning("Cannot look for sensei-dojo on the network: %s", exc)
        return _discovered_url


def forget_discovered_url() -> None:
    """Drop the server found on the network after a connection failure: the next call looks for it again."""
    global _discovered_url
    _discovered_url = None


async def _browse() -> str:
    """Wait for the first announced ``sensei-dojo`` that resolves to an IPv4 address and return its base URL."""
    names: asyncio.Queue[str] = asyncio.Queue()

    def on_service_state_change(
        zeroconf: object, service_type: str, name: str, state_change: ServiceStateChange
    ) -> None:
        if state_change is ServiceStateChange.Added:
            names.put_nowait(name)

    async with AsyncZeroconf(ip_version=IPVersion.V4Only) as azc:
        browser = AsyncServiceBrowser(azc.zeroconf, SERVICE_TYPE, handlers=[on_service_state_change])
        try:
            while True:
                info = AsyncServiceInfo(SERVICE_TYPE, await names.get())
                if await info.async_request(azc.zeroconf, _RESOLVE_TIMEOUT_MS):
                    addresses = info.parsed_addresses(IPVersion.V4Only)
                    if addresses and info.port:
                        return f"http://{addresses[0]}:{info.port}"
        finally:
            await browser.async_cancel()
