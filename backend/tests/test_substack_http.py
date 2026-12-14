import json

import httpx
import pytest

from app.infrastructure.substack_http import (
    PROFILE_URL,
    ArticleComment,
    CommentReply,
    NoteReply,
    send_discussion,
    verify_substack_session,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "payload", "state"), [
    (200, {"handle": "yosoyartemisa"}, "verified"),
    (200, {"handle": "other"}, "wrong_account"),
    (200, {"email": "private@example.test"}, "invalid"),
    (302, {}, "rejected"),
    (403, {}, "rejected"),
    (429, {}, "rate_limited"),
])
async def test_verify_substack_session(
    status: int, payload: dict[str, str], state: str,
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == PROFILE_URL
        assert request.headers["cookie"] == "connect.sid=s%3Atest; substack.sid=s%3Atest"
        return httpx.Response(status, json=payload, headers={"Location": "https://example.test"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await verify_substack_session(client, '["yosoyartemisa","s%3Atest"]')
    assert result == (state, "yosoyartemisa" if state == "verified" else None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("action", "url", "expected_body", "upstream"), [
    (
        ArticleComment(publication="artemis", post_id=12, body="Un comentario"),
        "https://artemis.substack.com/api/v1/post/12/comment",
        {"body": "Un comentario"}, {"id": 13},
    ),
    (
        CommentReply(publication="artemis", post_id=12, parent_id=13, body="Una respuesta"),
        "https://artemis.substack.com/api/v1/post/12/comment",
        {"body": "Una respuesta", "parent_id": 13}, {"id": 14, "parent_id": 13},
    ),
    (
        NoteReply(parent_id=20, body="Una respuesta"),
        "https://substack.com/api/v1/comment/feed",
        {"parent_id": 20, "surface": "permalink"}, {"id": 21, "parent_id": 20},
    ),
])
async def test_send_discussion(action, url, expected_body, upstream) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == url
        body = json.loads(request.content)
        assert all(body[key] == expected for key, expected in expected_body.items())
        if isinstance(action, NoteReply):
            assert body["bodyJson"]["type"] == "doc"
        return httpx.Response(200, json=upstream)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await send_discussion(client, '["yosoyartemisa","s%3Atest"]', action)
    assert result == ("sent", upstream["id"])


@pytest.mark.asyncio
async def test_reply_requires_confirmation_of_parent() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"id": 42}))
    async with httpx.AsyncClient(transport=transport) as client:
        result = await send_discussion(
            client, '["yosoyartemisa","s%3Atest"]', NoteReply(parent_id=13, body="Una respuesta"),
        )
    assert result == ("uncertain", None)


@pytest.mark.asyncio
@pytest.mark.parametrize("published", [{"id": 42}, {"comment": {"id": 42}}])
async def test_note_reply_confirms_parent_from_thread(published: dict[str, object]) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json=published)
        assert str(request.url) == "https://substack.com/api/v1/reader/comment/42"
        return httpx.Response(200, json={
            "item": {
                "comment": {"id": 42, "ancestor_path": "13"},
                "parentComments": [{"id": 13}],
            },
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await send_discussion(
            client, '["yosoyartemisa","s%3Atest"]', NoteReply(parent_id=13, body="Una respuesta"),
        )
    assert result == ("sent", 42)
