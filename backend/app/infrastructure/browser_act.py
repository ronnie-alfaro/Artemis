"""Ask the signed-in Substack browser to publish one Note comment."""

import json
import re
from pathlib import Path
from typing import Literal, cast

import httpx

SOCKET = Path("/run/artemis-browser-act/act.sock")
BrowserState = Literal["sent", "needs_login", "busy", "rejected", "uncertain", "unavailable"]
_NOTE_URL = re.compile(
    r"^https://substack\.com/"
    r"(?:@[A-Za-z0-9_-]+/|profile/[A-Za-z0-9_-]+/)?"
    r"note/c-(?P<id>\d{1,16})$"
)
_STATES = {"sent", "needs_login", "busy", "rejected", "uncertain"}


def accepted_note_url(url: str) -> bool:
    match = _NOTE_URL.fullmatch(url)
    if match is None:
        return False
    number = int(match.group("id"))
    return 0 < number <= 2**53 - 1


async def publish_note_comment(url: str, text: str) -> BrowserState:
    if not accepted_note_url(url) or not text.strip() or len(text) > 5000:
        return "unavailable"
    if not SOCKET.is_socket():
        return "unavailable"
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(SOCKET)),
            timeout=50, trust_env=False,
        ) as client:
            response = await client.post(
                "http://browser/comment",
                content=json.dumps({"url": url, "text": text}).encode(),
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, OSError, ValueError, TimeoutError):
        return "uncertain"
    state = payload.get("state") if isinstance(payload, dict) else None
    if isinstance(state, str) and state in _STATES:
        return cast(BrowserState, state)
    return "uncertain"
