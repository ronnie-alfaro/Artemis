from uuid import uuid4

import chromadb
import pytest
from chromadb.config import Settings
from pydantic import ValidationError
from test_memory import Encoder

from app.application.context_builder import ContextSource, digest, propose_core, redact
from app.domain.context_builder import merge_settings
from app.infrastructure.memory_manager import MemoryManager
from app.infrastructure.persona_migration import matching_cores


def test_overrides_cannot_remove_protected_sections():
    effective = merge_settings({"budget": 8000}, {"max_tools": 2}, {"budget": 7000})
    assert effective.budget == 7000
    assert effective.max_tools == 2
    with pytest.raises(ValidationError):
        merge_settings({"components": {"operations": {"enabled": False}}})
    with pytest.raises(ValidationError):
        merge_settings({"budget": 1024})


def test_legacy_core_is_scoped_and_collection_is_retired(tmp_path):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    original = "Soy Artemis. Respondo en español. " + ("Ejemplos narrativos. " * 80)
    core = propose_core(original)
    assert "Soy Artemis" in core and "español" in core
    client = chromadb.PersistentClient(
        path=str(tmp_path), settings=Settings(anonymized_telemetry=False),
    )
    legacy = client.create_collection("agent_persona", embedding_function=None)
    scope = {
        "agent_id": "whatsapp:primary", "source_hash": digest(original),
        "revision": "one", "updated_at": "2026-10-01T00:00:00",
    }
    legacy.add(
        ids=["core", "extended"],
        documents=[core, original],
        metadatas=[{**scope, "persona_type": kind} for kind in ("core", "extended")],
        embeddings=[[1.0, 0.0], [1.0, 0.0]],
    )
    assert matching_cores(memory) == {("whatsapp:primary", digest(original)): core}
    memory.retire_legacy_personas()
    memory.retire_legacy_personas()
    assert matching_cores(memory) == {}
    assert "agent_persona" not in {item.name for item in client.list_collections()}


@pytest.mark.asyncio
async def test_semantic_memory_requires_channel_agent_and_conversation(tmp_path):
    memory = MemoryManager(str(tmp_path), encoder=Encoder())
    source = ContextSource(None, memory)
    conversation = uuid4()
    metadata = {"conversation_id": str(conversation), "channel": "telegram", "kind": "requested"}
    memory.remember_event("alice", "one", "cat preference", metadata)
    memory.remember_event("bob", "two", "cat preference hidden", metadata)
    memory.remember_event("alice", "three", "cat secret", {**metadata, "channel": "whatsapp"})
    settings = merge_settings({"memory_threshold": 0})
    row = {"bot": "alice", "channel": "telegram", "conversation": conversation}
    assert await source.memories(row, "cat preference", settings) == ["cat preference"]
    memory.remember_event("alice", "name", "El usuario prefiere Ron.", {
        **metadata, "kind": "profile", "profile_slot": "name", "created_at": "2026-11-30",
    })
    assert await source.memories(row, "Hola", settings) == ["El usuario prefiere Ron."]
    assert await source.memories(row, "cat preference", settings) == [
        "El usuario prefiere Ron.", "cat preference",
    ]
    assert await source.memories(row, "cat preference", merge_settings({
        "semantic_memory": False,
    })) == []


def test_redacts_known_secret_patterns_in_nested_data():
    result = redact({"observations": ["password=example1234", "BearEr some-long-test-token"]})
    assert result == {"observations": ["[credencial omitida]", "[credencial omitida]"]}


@pytest.mark.asyncio
async def test_context_preserves_full_skill_inventory_even_with_dynamic_selection(monkeypatch):
    from unittest.mock import AsyncMock

    store = AsyncMock()
    store.history.return_value = ([], None, False)
    source = ContextSource(store, None)
    monkeypatch.setattr(source, "memories", AsyncMock(return_value=[]))
    skills = [
        {"capability": name} for name in ("karakeep.bookmarks", "tmdb.catalog", "curiosity.api")
    ]
    context = {
        "persona": "Texto completo", "persona_core": "Core", "greeting": "",
        "message": "Busca en Karakeep",
        "image_context": "", "skills": skills, "observations": [], "actions_remaining": 4,
        "assigned_skills": [*(skill["capability"] for skill in skills), "codex.assistant"],
    }
    payload, _, _ = await source.prepare(
        {"bot": "primary", "channel": "whatsapp"}, context, "Instructions",
        {"codex": merge_settings({"dynamic_tools": True, "adaptive_calibration": False})},
        persist=False,
    )

    assert payload["settings"]["codex"]["dynamic_tools"] is True
    assert payload["core"] == "Core"
    assert payload["extended"] == "Texto completo"
    assert payload["skills"] == skills
    assert all(skill["capability"] in payload["instructions"] for skill in skills)
    assert "codex.assistant" in payload["instructions"]
    defaults = merge_settings()
    assert defaults.enabled is True
    assert defaults.dynamic_tools is True
    assert defaults.full_catalog_fallback is False
    assert merge_settings({"enabled": True}).runtime()["dynamic_tools"] is True
    assert merge_settings({"mode": "conservador"}).runtime()["dynamic_tools"] is False
