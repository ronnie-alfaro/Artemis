from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.main import build_orchestrator
from app.domain.models import Channel, IncomingMessage
from app.domain.skills import GOOGLE_CAPABILITY


@pytest.mark.asyncio
async def test_google_mutation_requires_direct_confirmation(monkeypatch):
    orchestrator = build_orchestrator()
    google = orchestrator.registry.get("google").google
    monkeypatch.setattr(google, "load", AsyncMock(return_value={"refresh_token": "test"}))
    execute = AsyncMock(return_value={"id": "file"})
    monkeypatch.setattr(google, "upload_text", execute)
    chat = uuid4()
    channel = Channel(
        name="whatsapp", natural_conversation=True, allowed_capabilities=[GOOGLE_CAPABILITY],
    )

    async def send(text, **kwargs):
        response = await orchestrator._handle(IncomingMessage(
            conversation_id=chat, channel=channel, content=text, **kwargs,
        ))
        return response.message.content

    assert str(chat) in await send("google vincular")
    command = '{"action":"file_create","title":"Lista.txt","text":"Contenido"}'
    assert "Cambio preparado" in await send(command, required_capabilities=[GOOGLE_CAPABILITY])
    assert "directamente" in await send("confirmo", required_capabilities=[GOOGLE_CAPABILITY])
    execute.assert_not_awaited()
    assert '"id": "file"' in await send("confirmo")
    execute.assert_awaited_once_with(chat, {"name": "Lista.txt"}, "Contenido", None)


@pytest.mark.asyncio
async def test_google_chat_reads_its_own_calendar(monkeypatch):
    orchestrator = build_orchestrator()
    google = orchestrator.registry.get("google").google
    fetch = AsyncMock(return_value={"items": [{"id": "id1", "summary": "Cita"}]})
    monkeypatch.setattr(google, "request", fetch)
    chat = uuid4()
    response = await orchestrator._handle(IncomingMessage(
        conversation_id=chat,
        channel=Channel(name="whatsapp", allowed_capabilities=[GOOGLE_CAPABILITY]),
        content='google {"action":"events"}',
    ))
    assert "Cita" in response.message.content
    assert fetch.await_args.args == (chat, "GET", "/calendar/v3/calendars/primary/events")


@pytest.mark.asyncio
async def test_calendar_all_day_create_and_update_preserve_confirmation(monkeypatch):
    orchestrator = build_orchestrator()
    google = orchestrator.registry.get("google").google
    monkeypatch.setattr(google, "load", AsyncMock(return_value={"refresh_token": "test"}))
    request = AsyncMock(return_value={"id": "event1", "summary": "Cita"})
    monkeypatch.setattr(google, "request", request)
    chat = uuid4()
    channel = Channel(name="whatsapp", allowed_capabilities=[GOOGLE_CAPABILITY])

    async def send(text):
        return await orchestrator._handle(IncomingMessage(
            conversation_id=chat, channel=channel, content=text,
        ))

    await send(
        'google {"action":"event_create","title":"Cita","start_date":"2027-02-10",'
        '"end_date":"2027-02-11"}'
    )
    request.assert_not_awaited()
    await send("confirmo")
    assert request.await_args.args == (chat, "POST", "/calendar/v3/calendars/primary/events")
    assert request.await_args.kwargs["body"]["start"] == {"date": "2027-02-10"}
    assert request.await_args.kwargs["body"]["end"] == {"date": "2027-02-11"}

    await send('google {"action":"event_update","id":"event1","location":"Oficina"}')
    assert request.await_count == 1
    await send("confirmo")
    assert request.await_args.args == (
        chat, "PATCH", "/calendar/v3/calendars/primary/events/event1",
    )
    assert request.await_args.kwargs["body"] == {"location": "Oficina"}
