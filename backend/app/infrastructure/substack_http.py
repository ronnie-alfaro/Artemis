"""Read-only verification against the Substack web API."""

import json
import re
from typing import Literal

import httpx

SESSION_SECRET = "ARTEMIS_SUBSTACK_SESSION"
PROFILE_URL = "https://substack.com/api/v1/user/profile/self"
ConnectionState = Literal[
    "verified", "wrong_account", "rejected", "rate_limited", "unavailable", "invalid",
]


async def verify_substack_session(
    client: httpx.AsyncClient, configuration: str,
) -> tuple[ConnectionState, str | None]:
    try:
        handle, session = json.loads(configuration)
    except (ValueError, TypeError):
        return "invalid", None
    if (
        not isinstance(handle, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", handle)
        or not isinstance(session, str)
        or not re.fullmatch(r"[a-zA-Z0-9.%:_~+=/\-]{1,4096}", session)
    ):
        return "invalid", None
    try:
        response = await client.get(
            PROFILE_URL,
            headers={
                "Accept": "application/json",
                "Cookie": f"connect.sid={session}; substack.sid={session}",
            },
            follow_redirects=False,
        )
    except httpx.RequestError:
        return "unavailable", None
    if response.status_code in {401, 403} or response.is_redirect:
        return "rejected", None
    if response.status_code == 429:
        return "rate_limited", None
    if response.status_code != 200:
        return "unavailable", None
    try:
        profile = response.json()
    except ValueError:
        return "invalid", None
    actual = profile.get("handle") if isinstance(profile, dict) else None
    if not isinstance(actual, str):
        return "invalid", None
    if actual.casefold() != handle.casefold():
        return "wrong_account", None
    return "verified", handle
