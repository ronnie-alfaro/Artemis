import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

from app.agents.browser import fetch_page, public_address


@pytest.mark.asyncio
async def test_browser_blocks_nonpublic_redirect(monkeypatch) -> None:
    async def addresses(host, *_args, **_kwargs):
        ip = "127.0.0.1" if host == "local.test" else "93.184.216.34"
        return [(None, None, None, "", (ip, 443))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", addresses)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == "public.test"
        assert request.extensions["sni_hostname"] == "public.test"
        return httpx.Response(302, headers={"Location": "https://local.test/private"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ValueError, match="públicas"):
            await fetch_page(client, "https://public.test/")


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["http://example.com", "https://example.com:444/", "file:///etc/passwd"])
async def test_browser_requires_public_https(url) -> None:
    with pytest.raises(ValueError, match="HTTPS pública"):
        await public_address(url)


@pytest.mark.asyncio
async def test_browser_reads_html_without_forwarding_credentials(monkeypatch) -> None:
    monkeypatch.setattr("app.agents.browser.public_address",
                        AsyncMock(return_value=("public.test", "93.184.216.34")))

    def respond(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        assert "cookie" not in request.headers
        return httpx.Response(200, headers={"Content-Type": "text/html"}, text="<p>Hola</p>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await fetch_page(client, "https://public.test/") == "<p>Hola</p>"
