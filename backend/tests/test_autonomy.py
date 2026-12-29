from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.autonomy import Autonomy, Schedule
from app.application.interaction_memory import InteractionMemory
from app.domain.models import Channel, IncomingMessage
from app.domain.skills import MEMORY_CAPABILITY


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
    ("Plan de entrega", 1, True, False),
    ("Plan de entrega", 0, False, False),
])
async def test_review(reply, cursor, valid, sent):
    runtime = Mock(recipient_for_conversation=AsyncMock(return_value="user"),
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
    if cursor:
        bridge._decide.assert_not_awaited()
    else:
        payload = bridge._decide.await_args.args[0]
        assert not payload["capabilities"]
        assert "privado" not in payload["prompt"]
