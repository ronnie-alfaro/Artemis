import asyncio
from urllib.parse import urljoin

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.agents.browser import MAX_HTML, public_address
from app.domain.reminders import ScheduledAction


class Monitor(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    url: str = Field(min_length=1, max_length=2048)
    hours: int = Field(strict=True, ge=1, le=87600)
    action: ScheduledAction | None = None
    word: str | None = Field(default=None, min_length=1, max_length=256)


async def probe(monitor: Monitor, client: httpx.AsyncClient) -> str | None:
    url = monitor.url
    try:
        async with asyncio.timeout(20):
            for _ in range(5):
                host, address = await public_address(url)
                target = httpx.URL(url).copy_with(host=address)
                async with client.stream(
                    "GET", target, headers={"Host": host, "Connection": "close",
                                            "Accept-Encoding": "identity"},
                    extensions={"sni_hostname": host}, follow_redirects=False,
                ) as response:
                    if response.has_redirect_location:
                        url = urljoin(url, response.headers["location"])
                        continue
                    if not response.is_success:
                        return f"HTTP {response.status_code}"
                    if not monitor.word:
                        return None
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=16384):
                        data.extend(chunk[:MAX_HTML - len(data)])
                        if len(data) >= MAX_HTML:
                            break
                    text = data.decode(response.encoding or "utf-8", errors="replace")
                    if monitor.word.casefold() in text.casefold():
                        return f'Se encontró «{monitor.word}»'
                    return None
            return "Demasiadas redirecciones"
    except (OSError, httpx.RequestError):
        return "Sin respuesta"
