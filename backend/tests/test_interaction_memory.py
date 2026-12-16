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


@pytest.mark.parametrize("channel", ["whatsapp", "telegram", "web"])
def test_conversation_facts_are_selective_and_idempotent(tmp_path, channel):
    from app.domain.skills import MEMORY_CAPABILITY

    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    recorder = InteractionMemory(memory)
    turn = message(
        "Hola, Artemis. ¿Cómo estás? Por cierto, mi proyecto se llama Atlas. "
        "Decidimos usar PostgreSQL. Estoy aprendiendo piano y me gustan los gatos. "
        "Ya terminamos la migración."
    )
    turn.channel.name = channel
    turn.channel.allowed_capabilities = [MEMORY_CAPABILITY]
    recorder.enqueue(turn)
    recorder.flush()
    recorder.enqueue(turn.model_copy(update={
        "id": uuid4(), "content": "DECIDIMOS usar PostgreSQL",
    }))
    recorder.flush()
    notes = memory.recent_memories()
    assert len(notes) == 5
    assert all(item["metadata"]["origin"] == "automatic" for item in notes)
    for word in ("Atlas", "PostgreSQL", "piano", "gatos", "migración"):
        assert any(word in item["text"] for item in notes)


@pytest.mark.parametrize("content", [
    "Estoy trabajando en Atlas. No guardes esto.",
    "Mi proyecto se llama Privado, no quiero que lo recuerdes.",
    "Estoy aprendiendo Python solo hoy.",
    "Decidimos usar la contraseña de prueba.",
    "Mi proyecto usa https://example.com",
    "Me interesa el tema, mi correo es a@example.com.",
    "¿Decidimos usar PostgreSQL?",
    "Quiero que borres todas las notas.",
])
def test_skip_private_transient_or_non_declarative_messages(content):
    from app.domain.skills import MEMORY_CAPABILITY

    turn = message(content)
    turn.channel.allowed_capabilities = [MEMORY_CAPABILITY]
    assert not InteractionMemory.selected(turn)


@pytest.mark.asyncio
async def test_web_memory_follows_permissions_and_stays_in_one_chat(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    from app.application.rust_bridge import Decision, Outcome, RustBridge
    from app.domain.context_builder import ContextSettings
    from app.domain.skills import MEMORY_CAPABILITY

    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    options = ContextSettings()
    context = SimpleNamespace(effective=AsyncMock(return_value={"codex": options}))
    store = SimpleNamespace(context=context, providers=AsyncMock(return_value=["codex"]),
                            history=AsyncMock(return_value=[]), finish=AsyncMock())
    runtime = SimpleNamespace(capabilities=AsyncMock(return_value=[]))
    bridge = RustBridge(
        store, "http://test", {"whatsapp": SimpleNamespace(runtime=runtime)}, AsyncMock(), list,
        interaction_memory=InteractionMemory(memory),
    )
    assert bridge.context_source.memory is memory
    monkeypatch.setattr(bridge, "_context_decision", AsyncMock(return_value=Outcome(
        provider="codex", decision=Decision(capability="", command="", reply="Bien."),
    )))
    turn = message("Mi proyecto se llama Atlas.")
    row = {"id": turn.id, "conversation": turn.conversation_id, "bot": "alice",
           "channel": "web", "created_at": turn.received_at, "provider": None}
    payload = {"text": turn.content, "persona": "", "skills": [], "greeting": "",
               "image_context": "", "approval_ids": []}
    try:
        await bridge._model(row, payload, [])
        runtime.capabilities.return_value = [MEMORY_CAPABILITY]
        options.semantic_memory = False
        await bridge._model(row, payload, [])
        bridge.interaction_memory.flush()
        assert not memory.recent_memories()
        options.semantic_memory = True
        await bridge._model(row, payload, [])
        bridge.interaction_memory.flush()
        notes = await bridge.context_source.memories(row, "¿Atlas?", options)
        assert len(notes) == 1 and "Atlas" in notes[0]
        for changed in ({"bot": "bob"}, {"conversation": uuid4()}, {"channel": "whatsapp"}):
            assert not await bridge.context_source.memories({**row, **changed}, "¿Atlas?", options)
    finally:
        await bridge.client.aclose()
