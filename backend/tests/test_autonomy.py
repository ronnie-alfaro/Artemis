from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.autonomy import Autonomy, Schedule
from app.application.interaction_memory import InteractionMemory
from app.domain.models import Channel, IncomingMessage, utcnow
from app.domain.skills import BROWSER_CAPABILITY, MEMORY_CAPABILITY


def test_schedule_and_pending_memory():
    for invalid in (-1, 25, 1.5):
        with pytest.raises(ValidationError):
            Schedule(daily=invalid)
    message = IncomingMessage(
        conversation_id=uuid4(),
        channel=Channel(name="telegram", agent_name="bot",
                        allowed_capabilities=[MEMORY_CAPABILITY]),
        content="Tengo pendiente redactar el informe. Mi prioridad es la entrega.",
    )
    assert len(InteractionMemory.selected(message)) == 2
    message.content = "Tengo pendiente cambiar mi contraseña."
    assert not InteractionMemory.selected(message)


@pytest.mark.asyncio
@pytest.mark.parametrize(("reply", "cursor", "valid", "sent"), [
    ("Plan de entrega", 0, True, True),
    ("OMITIR", 0, True, False),
    ("Plan de entrega", 1, True, True),
    ("Plan de entrega", 0, False, False),
])
async def test_review(reply, cursor, valid, sent):
    runtime = Mock(capabilities=AsyncMock(return_value=[]),
                   recipient_for_conversation=AsyncMock(return_value="user"),
                   send_notification=AsyncMock())
    pool = AsyncMock()
    pool.fetch.return_value = [
        dict(ordinal=1, message="Tengo pendiente redactar el informe", reply="Bien"),
        dict(ordinal=0, message="confidencial", reply="privado"),
    ]
    pool.fetchval.return_value = valid
    decision = SimpleNamespace(capability="", command="", reply=reply)
    bridge = SimpleNamespace(
        store=SimpleNamespace(pool=pool, providers=AsyncMock(return_value=["provider"])),
        enabled=AsyncMock(return_value=True), interaction_memory=None,
        _decide=AsyncMock(return_value=SimpleNamespace(decision=decision)),
    )
    directory = Mock(persona_for=AsyncMock(return_value=SimpleNamespace(persona="Artemis")))
    service = Autonomy(directory, Mock(runtime=Mock(return_value=runtime)), bridge)
    row = dict(provider="telegram", bot="bot", conversation=uuid4(), agent_id=uuid4(),
               previous="", cursor_turn=cursor, due=None)
    await service.review(row)
    assert pool.fetch.await_args.args[1:] == ("telegram", "bot", row["conversation"])
    assert runtime.send_notification.await_count == int(sent)
    if sent:
        runtime.send_notification.assert_awaited_once_with("user", "Autonomía · " + reply)
    payload = bridge._decide.await_args.args[0]
    assert not payload["capabilities"]
    assert "privado" not in payload["prompt"]
    row.update(cursor_turn=1, last_sent=utcnow())
    assert "24 h" in await service.review(row)
    assert bridge._decide.await_count == (2 if reply == "OMITIR" else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("permitted", [True, False])
async def test_research_is_limited_to_catalog(permitted):
    url = "https://docs.python.org/3/"
    runtime = Mock(capabilities=AsyncMock(return_value=[BROWSER_CAPABILITY]),
                   recipient_for_conversation=AsyncMock(return_value="user"),
                   send_notification=AsyncMock())
    pool = AsyncMock()
    pool.fetch.return_value = [dict(ordinal=3, message="Estudio " + url, reply="Bien")]
    request = SimpleNamespace(capability=BROWSER_CAPABILITY, reply="",
                              command=url if permitted else "https://example.org/")
    final = SimpleNamespace(capability="", command="", reply="OMITIR: Proyecto cerrado")
    bridge = Mock(store=Mock(pool=pool, providers=AsyncMock(return_value=["p"])),
                  enabled=AsyncMock(return_value=True), interaction_memory=None,
                  handle=AsyncMock(return_value=Mock(message=Mock(content="documentación"))),
                  _decide=AsyncMock(side_effect=[
                      Mock(decision=request), Mock(decision=final), Mock(decision=final),
                  ]))
    directory = Mock(persona_for=AsyncMock(return_value=Mock(persona="Artemis")))
    service = Autonomy(directory, Mock(runtime=Mock(return_value=runtime)), bridge)
    row = dict(provider="telegram", bot="bot", conversation=uuid4(), agent_id=uuid4(),
               previous="", cursor_turn=3, due=None)
    activity = {}
    status = await service.review(row, activity)
    runtime.send_notification.assert_not_awaited()
    if permitted:
        assert activity["tool"] == BROWSER_CAPABILITY
        assert "Proyecto cerrado" in status
        assert bridge.handle.await_args.args[0].channel.allowed_capabilities == [BROWSER_CAPABILITY]
        assert bridge._decide.await_args.args[0]["actions_remaining"] == 0
    else:
        bridge.handle.assert_not_awaited()
        assert "fuera del catálogo" in status


@pytest.mark.asyncio
async def test_idea_from_previous_work_without_new_turns():
    runtime = Mock(capabilities=AsyncMock(return_value=[]),
                   recipient_for_conversation=AsyncMock(return_value="user"),
                   send_notification=AsyncMock())
    pool = AsyncMock()
    pool.fetch.return_value = []
    pool.fetchval.return_value = True
    idea = "Idea · Convierte el informe mensual en una plantilla reutilizable."
    bridge = Mock(store=Mock(pool=pool, providers=AsyncMock(return_value=["p"])),
                  enabled=AsyncMock(return_value=True), interaction_memory=None,
                  _decide=AsyncMock(side_effect=[
                      Mock(decision=Mock(capability="", command="", reply=reply))
                      for reply in ("OMITIR", idea)
                  ]))
    directory = Mock(persona_for=AsyncMock(return_value=Mock(persona="Artemis")))
    service = Autonomy(directory, Mock(runtime=Mock(return_value=runtime)), bridge)
    row = dict(provider="telegram", bot="bot", conversation=uuid4(), agent_id=uuid4(),
               previous="Informe mensual terminado", cursor_turn=3, due=None)
    assert await service.review(row) == "Idea enviada"
    payload = bridge._decide.await_args.args[0]
    assert row["previous"] in payload["prompt"]
    assert payload["actions_remaining"] == 0
    runtime.send_notification.assert_awaited_once_with("user", "Autonomía · " + idea)
