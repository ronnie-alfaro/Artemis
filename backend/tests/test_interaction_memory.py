from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_memory import Encoder

from app.application.interaction_memory import InteractionMemory
from app.domain.models import Channel, IncomingMessage
from app.infrastructure.memory_manager import MemoryManager


def message(content):
    return IncomingMessage(
        conversation_id=uuid4(), channel=Channel(name="whatsapp", agent_name="alice"),
        content=content,
    )


def test_explicit_memory_retries_idempotently_and_uses_first_person(tmp_path, monkeypatch):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    recorder = InteractionMemory(memory)
    request = message("Artemis, recuerda que me gusta el café.")
    assert recorder.enqueue(request)
    original = memory.remember_event

    def unavailable(**kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(memory, "remember_event", unavailable)
    recorder.flush()
    assert len(list(recorder.directory.glob("*.json"))) == 1
    monkeypatch.setattr(memory, "remember_event", original)
    reopened = InteractionMemory(memory)
    reopened.flush()
    recorder.enqueue(request)
    reopened.flush()
    items = memory.recent_memories()
    assert len(items) == 1
    assert items[0]["text"] == "Quiero recordar lo que me dijo el usuario: «me gusta el café.»"
    assert items[0]["metadata"]["kind"] == "requested"
    assert memory.browse("agent_memory", agent="alice")["total"] == 1
    assert memory.browse("agent_memory", agent="bob")["total"] == 0
    assert not list(recorder.directory.glob("*.json"))


def test_only_milestones_and_feedback_become_memories(tmp_path):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    recorder = InteractionMemory(memory)
    recorder.enqueue(message("¿Qué hora es?"))
    synthetic = message("Recuerda una prueba")
    synthetic.required_capabilities = ["seerr.search"]
    recorder.enqueue(synthetic)
    recorder.enqueue(message("Buen trabajo, Artemis"))
    recorder.enqueue(message("Ahora tienes un mapa de recuerdos."))
    outcome = SimpleNamespace(executions=[
        SimpleNamespace(result=SimpleNamespace(metadata={"learned_integration": "biblioteca"})),
    ])
    recorder.enqueue(message("Aprende esta API https://example.org/openapi.json"), outcome)
    recorder.flush()
    assert {item["text"] for item in memory.recent_memories()} == {
        "El usuario me felicitó por mi trabajo.",
        "Ahora cuento con un mapa de recuerdos.",
        "Aprendí a consultar la integración biblioteca con Curiosidad.",
    }


def test_legacy_memory_is_outside_the_active_collection(tmp_path):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    assert memory.recent_memories() == []
    legacy = memory._client.get_or_create_collection("agent_memory", embedding_function=None)
    legacy.add(ids=["old"], documents=["Transcripción anterior"], embeddings=[[1.0, 0.0]])
    assert memory.browse("agent_memory")["total"] == 0
    assert legacy.count() == 1


def test_automatic_memories_keep_corrections_and_isolate_participants(tmp_path):
    from datetime import timedelta

    from app.domain.skills import MEMORY_CAPABILITY

    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    recorder = InteractionMemory(memory)
    intro = message("Me llamo Ronnie. No me digas jefe y prefiero respuestas breves.")
    intro.channel.allowed_capabilities = [MEMORY_CAPABILITY]
    correction = intro.model_copy(update={
        "id": uuid4(), "content": "Mejor dime Ron.",
        "received_at": intro.received_at + timedelta(seconds=1),
    })
    recorder.enqueue(correction)
    recorder.flush()
    recorder.enqueue(intro)
    recorder.enqueue(intro.model_copy(update={
        "id": uuid4(), "content": "Así, con un resumen y tres opciones, quedó perfecto.",
    }))
    recorder.flush()

    scope = ("alice", "whatsapp", str(intro.conversation_id))
    profile = memory.profile_memories(*scope)
    assert len(profile) == 3
    assert any("«Ron»" in note for note in profile)
    assert any("jefe" in note for note in profile)
    assert any("breves" in note for note in profile)
    assert memory.profile_memories("alice", "telegram", scope[2]) == []
    assert memory.profile_memories("alice", "whatsapp", str(uuid4())) == []
    assert any(
        item["metadata"].get("origin") == "automatic" and "tres opciones" in item["text"]
        for item in memory.recent_memories()
    )


def test_agent_proposal_requires_the_users_exact_words_and_assigned_memory(tmp_path):
    from app.domain.skills import MEMORY_CAPABILITY

    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    recorder = InteractionMemory(memory)
    detail = "El proyecto principal se llama Halcón."
    turn = message(detail)
    assert not recorder.propose(turn, detail)
    turn.channel.allowed_capabilities = [MEMORY_CAPABILITY]
    assert not recorder.propose(turn, "El proyecto principal se llama otro.")
    assert recorder.propose(turn, detail)
    assert recorder.propose(turn.model_copy(update={"id": uuid4()}), detail)
    recorder.flush()
    assert len(memory.recent_memories()) == 1


@pytest.mark.asyncio
async def test_bridge_routes_agent_proposal_to_memory_without_manual_approval(tmp_path):
    import json
    from unittest.mock import AsyncMock

    from app.application.rust_bridge import RustBridge
    from app.domain.skills import MEMORY_CAPABILITY

    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    runtime = SimpleNamespace(
        status=lambda: SimpleNamespace(agent_name="alice"),
        capabilities=AsyncMock(return_value=[MEMORY_CAPABILITY]),
        recipient_for_conversation=AsyncMock(return_value="participant"),
    )
    store = SimpleNamespace(checkpoint=AsyncMock())
    handler = AsyncMock()
    bridge = RustBridge(
        store, "http://test", {"whatsapp": SimpleNamespace(runtime=runtime)}, handler, lambda: [],
    )
    bridge.interaction_memory = InteractionMemory(memory)
    quote = "El proyecto principal se llama Halcón."
    turn = {
        "id": uuid4(), "conversation": uuid4(), "channel": "whatsapp", "bot": "alice",
        "decision": json.dumps({
            "capability": MEMORY_CAPABILITY, "command": f"recordar automáticamente {quote}",
        }),
    }
    observations = []
    payload = {"text": quote, "image_context": "", "skills": [{"capability": MEMORY_CAPABILITY}]}
    try:
        await bridge._skill(turn, payload, observations)
        assert observations == [{"capability": MEMORY_CAPABILITY, "result": "Recuerdo en cola."}]
        # Resume from the same shape persisted by the bridge between model decisions.
        observations = json.loads(json.dumps(observations))
        await bridge._skill(turn, payload, observations)
    finally:
        await bridge.client.aclose()
    bridge.interaction_memory.flush()
    assert observations[-1]["result"] == "No se añadió un recuerdo automático."
    assert store.checkpoint.await_count == 2
    assert quote in memory.recent_memories()[0]["text"]
    handler.assert_not_awaited()
