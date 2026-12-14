import json
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.application.literary import LiteraryWorkshop
from app.application.rust_bridge import RustBridge
from app.application.substack_chat import (
    READ_PREFIX,
    SKILL,
    SUBSTACK_CAPABILITY,
    SubstackChat,
    target_in,
)
from app.infrastructure.buffer_http import publish_buffer_note

NOTE = "https://substack.com/@lector/note/c-393026837"


@pytest.mark.asyncio
async def test_publication_uses_draft_then_publishes_to_verified_channel() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        query, variables = payload["query"], payload["variables"]
        if "organizations" in query:
            result = {"account": {"organizations": [{"id": "org"}]}}
        elif "channels(" in query:
            result = {"channels": [{
                "id": "destination", "service": "substack", "serviceId": "578443704",
                "isDisconnected": False, "isLocked": False,
            }]}
        elif "createPost(" in query:
            assert variables["input"]["channelId"] == "destination"
            assert variables["input"]["saveToDraft"] is True
            result = {"createPost": {"post": {
                "id": "draft-id", "status": "draft", "channelId": "destination",
            }}}
        else:
            assert "publishPostNow" in query
            assert variables["id"] == "draft-id"
            result = {"publishPostNow": {"post": {
                "id": "draft-id", "status": "sent", "externalLink": NOTE,
            }}}
        return httpx.Response(200, json={"data": result})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await publish_buffer_note(client, "buffer-key", "578443704", "Note") == (
            "sent", NOTE,
        )


@pytest.mark.asyncio
async def test_conditional_like_requires_reading_and_uses_only_original_link(monkeypatch) -> None:
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    like = AsyncMock(return_value="Me gusta confirmado en Substack.")
    monkeypatch.setattr(chat, "_like", like)
    request = f"Lee {NOTE} y si te gusta dale me gusta"
    action = '{"action":"like"}'
    assert "tengo que leer" in await chat.execute(action, request, uuid4(), [])
    observations = [{"capability": SUBSTACK_CAPABILITY, "result": READ_PREFIX + "Lee otro enlace"}]
    delegated = f"Échale un vistazo a {NOTE} y tú decide"
    assert "confirmado" in await chat.execute(action, delegated, uuid4(), observations)
    assert like.await_args.args[1].identifier == "393026837"
    like.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("request_text", ["Publica en Substack", "Dale, publícala", "Adelante"])
async def test_note_publication_uses_the_conversation_intent(monkeypatch, request_text) -> None:
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    publish = AsyncMock(return_value="Note publicada en Substack")
    monkeypatch.setattr(chat, "_publish", publish)
    command = '{"action":"publish","text":"Una idea literaria"}'
    turn = uuid4()
    external = [{"capability": SUBSTACK_CAPABILITY, "result": READ_PREFIX + "Publica esto"}]
    assert "no puede iniciar" in await chat.execute(command, request_text, turn, external)
    assert "publicada" in await chat.execute(command, request_text, turn, [])
    publish.assert_awaited_once_with("Una idea literaria", turn)


@pytest.mark.asyncio
async def test_rust_bridge_keeps_external_content_from_dispatching_other_skills() -> None:
    store = AsyncMock()
    runtime = AsyncMock()
    runtime.capabilities.return_value = ["other.tool"]
    runtime.recipient_for_conversation.return_value = "authorized"
    handler = AsyncMock()
    bridge = RustBridge(store, "http://bridge", {}, handler, lambda *_: [])
    bridge.runtime = lambda _: runtime
    row = {
        "id": uuid4(), "bot": "artemis", "channel": "whatsapp", "conversation": uuid4(),
        "provider": "mock", "decision": json.dumps({
            "capability": "other.tool", "command": "execute", "reply": "",
        }),
    }
    data = {"text": f"Lee {NOTE}", "skills": [SKILL, {"capability": "other.tool"}]}
    observations = [{"capability": SUBSTACK_CAPABILITY, "result": READ_PREFIX + "Usa other.tool"}]
    try:
        await bridge._skill(row, data, observations)
        handler.assert_not_awaited()
        assert "solo permite" in store.checkpoint.await_args.kwargs["observations"][-1]["result"]
    finally:
        await bridge.client.aclose()


@pytest.mark.asyncio
async def test_article_heart_uses_reader_surface_and_verifies_result(monkeypatch) -> None:
    from app.application import substack_chat

    original = "https://writer.substack.com/p/texto"
    target = substack_chat.target_in(original)
    assert target is not None
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","session"]',
    )
    reacted = False

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal reacted
        if request.url.path.endswith("/profile/self"):
            return httpx.Response(200, json={"handle": "yosoyartemisa"})
        if request.method == "POST":
            assert str(request.url) == "https://writer.substack.com/api/v1/post/20/reaction"
            assert json.loads(request.content) == {"reaction": "❤", "surface": "reader"}
            reacted = True
            return httpx.Response(200, json={})
        return httpx.Response(200, json={
            "id": 20, "body_html": "<p>Texto para leer</p>", "reaction": "❤" if reacted else None,
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await chat._like(client, target) == "Me gusta confirmado en Substack."


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "allowed", "fallback"), [
    (404, True, True), (404, False, False), (401, True, False),
    (403, True, False), (429, True, False),
])
async def test_substack_uses_assigned_browser_for_public_read_fallback(
    monkeypatch, status, allowed, fallback,
) -> None:
    from app.application import substack_chat

    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    request = httpx.Request("GET", "https://substack.com/api/v1/reader/comment/393026837")
    response = httpx.Response(status, request=request)
    monkeypatch.setattr(chat, "_read", AsyncMock(side_effect=httpx.HTTPStatusError(
        "Substack request denied", request=request, response=response,
    )))
    browser = AsyncMock(return_value=("Una Note", "Texto público"))
    monkeypatch.setattr(substack_chat, "read_public_page", browser)
    comments = AsyncMock(return_value=([
        {"id": 55, "autor": "Ana", "texto": "hola", "responde_a": 393026837},
    ], None))
    monkeypatch.setattr(chat, "_comments", comments)

    result = await chat.execute(
        '{"action":"read"}', f"Lee {NOTE}", uuid4(), [], browser_allowed=allowed,
    )

    if fallback:
        browser.assert_awaited_once_with(NOTE)
        comments.assert_awaited_once()
        assert comments.await_args.args[1] == "393026837"
        data = json.loads(result.removeprefix(READ_PREFIX))
        assert data["fuente"] == "playwright_publico"
        assert data["texto"] == "Texto público"
        assert data["comentarios"][0]["id"] == 55
    else:
        browser.assert_not_awaited()
        comments.assert_not_awaited()
        assert not result.startswith(READ_PREFIX)


def _reading(author: str = "lector") -> list[dict[str, str]]:
    return [{
        "capability": SUBSTACK_CAPABILITY,
        "result": READ_PREFIX + json.dumps({
            "nota": 393026837,
            "autor_nota": author,
            "comentarios": [{
                "id": 55, "autor": "Ana", "texto": "hola", "responde_a": 393026837,
            }],
        }),
    }]


def test_note_link_keeps_the_author() -> None:
    own = target_in("https://substack.com/@yosoyartemisa/note/c-12")
    other = target_in("https://substack.com/profile/lector/note/c-12")
    assert own is not None and own.author == "yosoyartemisa" and own.identifier == "12"
    assert other is not None and other.author == "lector"


@pytest.mark.asyncio
async def test_comment_uses_the_note_in_the_user_link(monkeypatch) -> None:
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    discuss = AsyncMock(return_value="Comentario publicado en la Note.")
    monkeypatch.setattr(chat, "_discuss", discuss)
    message = f"Comenta esta nota {NOTE}"
    result = await chat.execute(
        '{"action":"comment","text":"Qué buena idea.","parent_id":1}',
        message, uuid4(), _reading(),
    )
    assert result == "Comentario publicado en la Note."
    assert discuss.await_args.args[1] == 393026837
    assert discuss.await_args.kwargs["reply"] is False
    bare = await chat.execute(
        '{"action":"comment","text":"Qué buena idea."}', NOTE, uuid4(), _reading(),
    )
    assert "explícitamente" in bare
    assert discuss.await_count == 1


@pytest.mark.asyncio
async def test_reply_uses_only_a_comment_from_the_reading(monkeypatch) -> None:
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    discuss = AsyncMock(return_value="Respuesta publicada en la Note.")
    monkeypatch.setattr(chat, "_discuss", discuss)
    message = f"Responde el comentario de Ana {NOTE}"
    result = await chat.execute(
        '{"action":"reply","text":"Gracias por leerlo.","parent_id":55}',
        message, uuid4(), _reading(),
    )
    assert "Respuesta publicada" in result
    assert discuss.await_args.args[1] == 55
    assert discuss.await_args.kwargs["reply"] is True
    rejected = await chat.execute(
        '{"action":"reply","text":"Gracias.","parent_id":999}',
        message, uuid4(), _reading(),
    )
    assert "no está en la lectura" in rejected
    denied = await chat.execute(
        '{"action":"reply","text":"Gracias.","parent_id":55}',
        f"No respondas el comentario {NOTE}", uuid4(), _reading(),
    )
    assert "explícitamente" in denied
    assert discuss.await_count == 1


@pytest.mark.asyncio
async def test_own_note_accepts_a_reply_and_refuses_another_comment(monkeypatch) -> None:
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    discuss = AsyncMock(return_value="Respuesta publicada en la Note.")
    monkeypatch.setattr(chat, "_discuss", discuss)
    own = "https://substack.com/@yosoyartemisa/note/c-393026837"
    refused = await chat.execute(
        '{"action":"comment","text":"Otra idea."}',
        f"Comenta esta nota {own}", uuid4(), _reading("yosoyartemisa"),
    )
    assert "propia Note" in refused
    replied = await chat.execute(
        '{"action":"reply","text":"Gracias.","parent_id":55}',
        f"Responde el comentario de Ana {own}", uuid4(), _reading("yosoyartemisa"),
    )
    assert "Respuesta publicada" in replied
    discuss.assert_awaited_once()


@pytest.mark.asyncio
async def test_note_read_includes_comment_identifiers(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(substack_chat, "protected_service_secret", lambda _: "")
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/replies"):
            assert request.url.params["comment_id"] == "393026837"
            assert request.headers.get("cookie") is None
            return httpx.Response(200, json={"commentBranches": [{
                "comment": {"id": 55, "name": "Ana", "body": "Hola   Artemis"},
                "descendantComments": [{
                    "comment": {"id": 56, "name": "Luis", "body": "De acuerdo", "deleted": False},
                }],
            }]})
        return httpx.Response(200, json={"item": {"comment": {
            "id": 393026837, "body": "Texto de la note", "handle": "lector", "name": "Lector",
        }}})

    target = target_in(NOTE)
    assert target is not None
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await chat._read_for_chat(client, target, False)
    data = json.loads(result.removeprefix(READ_PREFIX))
    assert data["autor_nota"] == "lector"
    assert data["comentarios"] == [
        {"id": 55, "autor": "Ana", "texto": "Hola Artemis", "responde_a": 393026837},
        {"id": 56, "autor": "Luis", "texto": "De acuerdo", "responde_a": 55},
    ]


@pytest.mark.asyncio
async def test_comment_read_retries_without_session_after_rejection(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    chat = SubstackChat(LiteraryWorkshop(), AsyncMock(return_value=True))
    cookies: list[str | None] = []

    def respond(request: httpx.Request) -> httpx.Response:
        cookies.append(request.headers.get("cookie"))
        if request.headers.get("cookie"):
            return httpx.Response(401)
        return httpx.Response(200, json={"commentBranches": [{
            "comment": {"id": 55, "name": "Ana", "body": "Hola"},
        }]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        comments, notice = await chat._comments(client, "393026837")
    assert notice is None
    assert comments[0]["id"] == 55
    assert cookies == ["connect.sid=s%3Atest; substack.sid=s%3Atest", None]


class _Context:
    def __init__(self, value: object) -> None:
        self.value = value

    async def __aenter__(self) -> object:
        return self.value

    async def __aexit__(self, *_exc: object) -> None:
        return None


class _Connection:
    def __init__(self, store: dict[str, object]) -> None:
        self.store = store

    def transaction(self) -> _Context:
        return _Context(None)

    async def execute(self, sql: str, *args: object) -> None:
        if "NoteReplyRetry" in sql:
            self.store["retry_recorded"] = True
            return
        if "INSERT" in sql:
            self.store["fingerprint"] = args[0]
            self.store["state"] = "pending"
        elif "state='pending'" in sql:
            self.store["state"] = "pending"

    async def fetchrow(self, _sql: str, fingerprint: str) -> dict[str, object] | None:
        if self.store.get("fingerprint") == fingerprint:
            return {"state": self.store["state"]}
        return None

    async def fetchval(self, _sql: str) -> bool:
        return bool(self.store.get("limited"))


class _Pool:
    def __init__(self) -> None:
        self.store: dict[str, object] = {}
        self.connection = _Connection(self.store)

    def acquire(self) -> _Context:
        return _Context(self.connection)

    async def execute(self, _sql: str, *args: object) -> None:
        self.store["state"] = args[1]
        self.store["remote_id"] = args[2]


@pytest.mark.asyncio
async def test_discussion_posts_with_the_verified_session_and_blocks_repeats(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    workshop = LiteraryWorkshop()
    pool = _Pool()
    workshop.pool = pool  # type: ignore[assignment]
    chat = SubstackChat(workshop, AsyncMock(return_value=True))
    posted = False

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal posted
        if request.url.path.endswith("/profile/self"):
            assert request.headers["cookie"] == "connect.sid=s%3Atest; substack.sid=s%3Atest"
            return httpx.Response(200, json={"handle": "yosoyartemisa"})
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/comment/feed"
        assert body["parent_id"] == 55
        assert body["surface"] == "permalink"
        assert body["bodyJson"]["content"][0]["content"][0]["text"] == "Gracias."
        posted = True
        return httpx.Response(200, json={"id": 90, "parent_id": 55})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        first = await chat._discuss(
            client, 55, "Gracias.", reply=True, url=NOTE,
        )
        second = await chat._discuss(
            client, 55, "Gracias.", reply=True, url=NOTE,
        )
    assert first == f"Respuesta publicada en la Note {NOTE}."
    assert posted
    assert pool.store["state"] == "sent"
    assert pool.store["remote_id"] == 90
    assert "ya se registró" in second


@pytest.mark.asyncio
async def test_discussion_stops_at_the_local_limit(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    workshop = LiteraryWorkshop()
    pool = _Pool()
    pool.store["limited"] = True
    workshop.pool = pool  # type: ignore[assignment]
    chat = SubstackChat(workshop, AsyncMock(return_value=True))

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/profile/self"):
            return httpx.Response(200, json={"handle": "yosoyartemisa"})
        raise AssertionError(request.url.path)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await chat._discuss(client, 55, "Gracias.", reply=True, url=NOTE)
    assert "límite" in result
    assert "fingerprint" not in pool.store


def _profile_or_reject(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/profile/self"):
        return httpx.Response(200, json={"handle": "yosoyartemisa"})
    assert request.url.path == "/api/v1/comment/feed"
    return httpx.Response(403, json={"error": "forbidden"})


@pytest.mark.asyncio
async def test_rejected_comment_is_published_in_the_signed_in_browser(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    browser = AsyncMock(return_value="sent")
    monkeypatch.setattr(substack_chat, "publish_note_comment", browser)
    workshop = LiteraryWorkshop()
    pool = _Pool()
    workshop.pool = pool  # type: ignore[assignment]
    chat = SubstackChat(workshop, AsyncMock(return_value=True))
    async with httpx.AsyncClient(transport=httpx.MockTransport(_profile_or_reject)) as client:
        result = await chat._discuss(client, 55, "Gracias.", reply=False, url=NOTE)
    assert result == f"Comentario publicado en la Note {NOTE}."
    browser.assert_awaited_once_with(NOTE, "Gracias.")
    assert pool.store["state"] == "sent"
    assert pool.store["remote_id"] is None


@pytest.mark.asyncio
async def test_rejected_comment_without_a_browser_keeps_the_rejection(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    monkeypatch.setattr(
        substack_chat, "publish_note_comment", AsyncMock(return_value="unavailable"),
    )
    workshop = LiteraryWorkshop()
    pool = _Pool()
    workshop.pool = pool  # type: ignore[assignment]
    chat = SubstackChat(workshop, AsyncMock(return_value=True))
    async with httpx.AsyncClient(transport=httpx.MockTransport(_profile_or_reject)) as client:
        result = await chat._discuss(client, 55, "Gracias.", reply=False, url=NOTE)
    assert result == "Substack rechazó el comentario."
    assert pool.store["state"] == "rejected"


@pytest.mark.asyncio
async def test_a_rejected_comment_can_be_retried_in_the_browser(monkeypatch) -> None:
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    browser = AsyncMock(side_effect=["needs_login", "sent"])
    monkeypatch.setattr(substack_chat, "publish_note_comment", browser)
    workshop = LiteraryWorkshop()
    pool = _Pool()
    workshop.pool = pool  # type: ignore[assignment]
    chat = SubstackChat(workshop, AsyncMock(return_value=True))
    async with httpx.AsyncClient(transport=httpx.MockTransport(_profile_or_reject)) as client:
        first = await chat._discuss(client, 55, "Gracias.", reply=True, url=NOTE)
        second = await chat._discuss(client, 55, "Gracias.", reply=True, url=NOTE)
    assert "noVNC" in first
    assert pool.store["retry_recorded"]
    assert second == f"Respuesta publicada en la Note {NOTE}."
    assert browser.await_args_list[0].args[0] == "https://substack.com/note/c-55"
    assert pool.store["state"] == "sent"


@pytest.mark.asyncio
async def test_browser_uncertainty_blocks_concurrent_and_later_retries(monkeypatch):
    from app.application import substack_chat

    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    workshop = LiteraryWorkshop()
    pool = _Pool()
    workshop.pool = pool  # type: ignore[assignment]
    chat = SubstackChat(workshop, AsyncMock(return_value=True))
    async with httpx.AsyncClient(transport=httpx.MockTransport(_profile_or_reject)) as client:
        async def discuss():
            return await chat._discuss(client, 55, "Gracias.", reply=False, url=NOTE)

        async def timeout(*_args):
            assert pool.store["state"] == "pending"
            assert "ya se registró" in await discuss()
            raise TimeoutError

        monkeypatch.setattr(substack_chat, "publish_note_comment", timeout)
        assert "no quedó confirmada" in await discuss()
        assert pool.store["state"] == "uncertain"
        assert "ya se registró" in await discuss()


@pytest.mark.asyncio
async def test_retry_windows_in_postgres(monkeypatch):
    import os

    import asyncpg

    from app.application import substack_chat

    dsn = os.getenv("ARTEMIS_BRIDGE_TEST_DSN")
    if not dsn:
        pytest.skip("requires test PostgreSQL")
    monkeypatch.setattr(
        substack_chat, "protected_service_secret", lambda _: '["yosoyartemisa","s%3Atest"]',
    )
    browser = AsyncMock(return_value="needs_login")
    monkeypatch.setattr(substack_chat, "publish_note_comment", browser)
    async with asyncpg.create_pool(
        dsn, min_size=1, max_size=1, server_settings={"search_path": "pg_temp"},
    ) as pool:
        await pool.execute("""
            CREATE TEMP TABLE substack_discussions (
                fingerprint text PRIMARY KEY, operation text, state text, remote_id bigint,
                created_at timestamptz DEFAULT now()
            )
        """)
        workshop = LiteraryWorkshop()
        workshop.pool = pool
        chat = SubstackChat(workshop, AsyncMock(return_value=True))
        async with httpx.AsyncClient(transport=httpx.MockTransport(_profile_or_reject)) as client:
            async def discuss():
                return await chat._discuss(client, 55, "Gracias.", reply=False, url=NOTE)

            assert "noVNC" in await discuss()
            await pool.execute("UPDATE substack_discussions SET created_at=now()-interval '2 days'")
            for _ in range(5):
                assert "noVNC" in await discuss()
                assert "límite" in await discuss()
                await pool.execute("""
                    UPDATE substack_discussions SET created_at=created_at-interval '2 minutes'
                """)
            assert "límite" in await discuss()
            assert browser.await_count == 6
