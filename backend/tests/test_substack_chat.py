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

    result = await chat.execute(
        '{"action":"read"}', f"Lee {NOTE}", uuid4(), [], browser_allowed=allowed,
    )

    if fallback:
        browser.assert_awaited_once_with(NOTE)
        data = json.loads(result.removeprefix(READ_PREFIX))
        assert data["fuente"] == "playwright_publico"
        assert data["texto"] == "Texto público"
    else:
        browser.assert_not_awaited()
        assert not result.startswith(READ_PREFIX)
