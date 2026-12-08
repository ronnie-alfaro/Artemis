"""Requests to fixed Substack web API endpoints."""

import json
import logging
import re
from typing import Annotated, Literal

import httpx
from pydantic import Field, StringConstraints

from app.domain.tool_calling import Arguments

logger = logging.getLogger(__name__)

SESSION_SECRET = "ARTEMIS_SUBSTACK_SESSION"
PROFILE_URL = "https://substack.com/api/v1/user/profile/self"
ConnectionState = Literal[
    "verified", "wrong_account", "rejected", "rate_limited", "unavailable", "invalid",
]


async def verify_substack_session(
    client: httpx.AsyncClient, configuration: str,
) -> tuple[ConnectionState, str | None]:
    credentials = _credentials(configuration)
    if credentials is None:
        return "invalid", None
    handle, session = credentials
    try:
        response = await client.get(
            PROFILE_URL,
            headers=_headers(session),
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


def _credentials(configuration: str) -> tuple[str, str] | None:
    try:
        handle, session = json.loads(configuration)
    except (ValueError, TypeError):
        return None
    if (
        not isinstance(handle, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", handle)
        or not isinstance(session, str)
        or not re.fullmatch(r"[a-zA-Z0-9.%:_~+=/\-]{1,4096}", session)
    ):
        return None
    return handle, session


def _headers(session: str) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Cookie": f"connect.sid={session}; substack.sid={session}",
    }


Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Publication = Annotated[str, StringConstraints(pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")]


class ArticleComment(Arguments):
    publication: Publication
    post_id: Annotated[int, Field(gt=0, le=2**53 - 1)]
    body: Body


class CommentReply(ArticleComment):
    parent_id: Annotated[int, Field(gt=0, le=2**53 - 1)]


class NoteReply(Arguments):
    parent_id: Annotated[int, Field(gt=0, le=2**53 - 1)]
    body: Body


Discussion = ArticleComment | CommentReply | NoteReply


async def send_discussion(
    client: httpx.AsyncClient, configuration: str, action: Discussion,
) -> tuple[str, int | None]:
    credentials = _credentials(configuration)
    if credentials is None:
        return "invalid", None
    _, session = credentials
    body: dict[str, object]
    if isinstance(action, NoteReply):
        origin = "https://substack.com"
        path = "/api/v1/comment/feed"
        paragraphs = [
            {"type": "paragraph", "content": [{"type": "text", "text": line}]}
            if line else {"type": "paragraph"}
            for line in action.body.splitlines()
        ]
        body = {
            "bodyJson": {
                "type": "doc", "attrs": {"schemaVersion": "v1", "title": None},
                "content": paragraphs,
            },
            "parent_id": action.parent_id, "tabId": "for-you",
            "surface": "permalink", "replyMinimumRole": "everyone",
        }
    else:
        origin = f"https://{action.publication}.substack.com"
        path = f"/api/v1/post/{action.post_id}/comment"
        body = {"body": action.body}
        if isinstance(action, CommentReply):
            body["parent_id"] = action.parent_id
    try:
        response = await client.post(
            origin + path, json=body, headers={**_headers(session), "Origin": origin},
            follow_redirects=False,
        )
    except httpx.RequestError:
        return "uncertain", None
    if not response.is_success:
        logger.warning(
            "Substack %s returned HTTP %d (challenge=%s)",
            type(action).__name__,
            response.status_code,
            response.headers.get("cf-mitigated", "").casefold() == "challenge",
        )
    if response.status_code == 429:
        return "rate_limited", None
    if 400 <= response.status_code < 500 or response.is_redirect:
        return "rejected", None
    if response.status_code not in {200, 201}:
        return "uncertain", None
    try:
        result = response.json()
    except ValueError:
        return "uncertain", None
    if not isinstance(result, dict):
        return "uncertain", None
    if isinstance(action, NoteReply) and "id" not in result:
        comment = result.get("comment")
        if isinstance(comment, dict):
            result = comment
    remote_id = result.get("id")
    if type(remote_id) is not int or remote_id <= 0:
        return "uncertain", None
    if isinstance(action, NoteReply) and result.get("parent_id") is None:
        if not await _confirm_note_parent(client, session, remote_id, action.parent_id):
            return "uncertain", None
    elif isinstance(action, (NoteReply, CommentReply)):
        if result.get("parent_id") != action.parent_id:
            return "uncertain", None
    return "sent", remote_id


async def _confirm_note_parent(
    client: httpx.AsyncClient, session: str, note_id: int, parent_id: int,
) -> bool:
    try:
        response = await client.get(
            f"https://substack.com/api/v1/reader/comment/{note_id}",
            headers=_headers(session),
            follow_redirects=False,
        )
        if not response.is_success:
            return False
        item = response.json()["item"]
        actual_note: object = item["comment"]["id"]
        actual_parent: object = item["parentComments"][-1]["id"]
        return actual_note == note_id and actual_parent == parent_id
    except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError):
        return False
