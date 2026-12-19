"""Tests for finding the sensei-dojo server (``sensei/settings.py``): configured URL first, else found on the network."""

import asyncio

import httpx
import pytest

from reachy_mini_conversation_app.sensei import client, settings


class FakeBrowser:
    """Stand-in for the mDNS search: answers the given URLs in turn and counts the searches."""

    def __init__(self, *urls: str) -> None:
        """Keep the URLs to answer."""
        self.urls = list(urls)
        self.searches = 0

    async def browse(self) -> str:
        """Answer the next URL, or never answer when none is left (no server on the network)."""
        self.searches += 1
        if not self.urls:
            await asyncio.Event().wait()
        return self.urls.pop(0)


@pytest.fixture(autouse=True)
def _no_server_known(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test without a configured or discovered server."""
    monkeypatch.delenv(settings.SENSEI_DOJO_URL_ENV, raising=False)
    monkeypatch.setattr(settings, "_discovered_url", None)


@pytest.mark.asyncio
async def test_configured_url_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    """SENSEI_DOJO_URL is used as is, without looking on the network."""
    browser = FakeBrowser("http://10.0.0.9:9000")
    monkeypatch.setattr(settings, "_browse", browser.browse)
    monkeypatch.setenv(settings.SENSEI_DOJO_URL_ENV, "http://192.168.1.20:9000/")
    assert await settings.sensei_dojo_url() == "http://192.168.1.20:9000"
    assert browser.searches == 0


@pytest.mark.asyncio
async def test_found_server_is_kept_until_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server found on the network is searched once, and again after a connection failure."""
    browser = FakeBrowser("http://192.168.1.20:9000", "http://192.168.1.31:9000")
    monkeypatch.setattr(settings, "_browse", browser.browse)
    first = await asyncio.gather(settings.sensei_dojo_url(), settings.sensei_dojo_url())
    assert first == ["http://192.168.1.20:9000"] * 2
    assert browser.searches == 1
    settings.forget_discovered_url()
    assert await settings.sensei_dojo_url() == "http://192.168.1.31:9000"


@pytest.mark.asyncio
async def test_no_server_on_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing announced before the timeout: no URL, and requests fail with a clear error."""
    monkeypatch.setattr(settings, "_browse", FakeBrowser().browse)
    monkeypatch.setattr(settings, "_DISCOVERY_TIMEOUT_S", 0.05)
    assert await settings.sensei_dojo_url() is None
    with pytest.raises(client.SenseiServerError, match="not found on the network"):
        await client.request("GET", "/api/children")


@pytest.mark.asyncio
async def test_unreachable_server_is_searched_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request that cannot connect drops the found address, so the next one looks for the server again."""
    browser = FakeBrowser("http://192.0.2.1:9", "http://192.168.1.31:9000")
    monkeypatch.setattr(settings, "_browse", browser.browse)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        client.httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(refuse), **kwargs)
    )
    with pytest.raises(client.SenseiServerError) as error:
        await client.request("GET", "/api/children")
    assert error.value.status_code is None
    assert await settings.sensei_dojo_url() == "http://192.168.1.31:9000"
    assert browser.searches == 2
