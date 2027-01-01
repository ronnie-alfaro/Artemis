import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import asyncpg
import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request
from pydantic import ValidationError

from app.api.agent_directory import install_agent_directory
from app.application.identity import IdentityEngine, eligible, evolve, ideas, self_question
from app.domain.identity import Identity, Reflection, Trait
from app.domain.skills import MEMORY_CAPABILITY
from app.infrastructure.agent_directory import PostgresAgentDirectory
from app.infrastructure.identity import Edit, Identities
from app.infrastructure.memory_manager import MemoryManager


def sample():
    return Reflection(kind="pregunta", note="¿Cómo puedo verificar mejor mis ideas?",
                      evidence="investigar", trait="Iniciativa", direction=1, action="investigar")


def test_origin_limits_and_review():
    config = Identity.seed("Soy curiosa y analítica, poco prudente")
    assert config.score("Curiosidad", "Pensamiento crítico") == 85
    assert config.score("Prudencia") == 35
    assert len(config.traits) == 24
    assert sample().warrants_review(config)
    assert Trait(value=94).adjusted(1) == 95
    assert Trait(value=92, mode="fija").adjusted(-1) == 92
    with pytest.raises(ValidationError):
        Trait(value=98)
    with pytest.raises(ValidationError):
        Identity(traits={})
    with pytest.raises(ValidationError):
        Identity.model_validate({**config.model_dump(), "permissions": ["admin"]})
    assert eligible("Quiero investigar", "Vale", config)
    assert not eligible("No guardes esto, quiero investigar", "Vale", config)
    config.enabled = False
    assert not config.core()
    assert not eligible("Quiero investigar", "Vale", config)


def test_self_perception_prioritizes_question_and_separates_chats():
    journal = [
        {"scope": "other", "kind": "motivación", "note": "privada"},
        {"scope": "here", "kind": "opinión", "note": "actual"},
        {"scope": "here", "kind": "opinión", "note": "anterior"},
        {"scope": "here", "kind": "pregunta", "note": "duda"},
        {"scope": "here", "kind": "motivación", "note": "comprender"},
    ]
    assert ideas(journal, "here", self_question("¿Qué te motiva?")) == [
        "motivación: comprender",
    ]
    assert ideas(journal, "here", self_question("¿QUIEN ERES?")) == [
        "opinión: actual", "pregunta: duda", "motivación: comprender",
    ]
    assert ideas(journal, "here", self_question("¿Qué te interesa?")) == []
    assert self_question("¿Qué hora es?") == ""
    assert eligible("Me motiva aprender", "Vale", Identity.seed(""))
    assert Reflection.model_validate({**sample().model_dump(), "kind": "motivación"})


def test_changes_are_relative_to_the_original_identity():
    initial = Identity.seed("Soy curiosa")
    config = initial.model_copy(deep=True)
    assert not config.changes(initial)
    config.traits["Iniciativa"].value += 2
    config.traits["Curiosidad"].value -= 12
    assert list(config.changes(initial).items()) == [("Curiosidad", -12), ("Iniciativa", 2)]


def test_evidence_must_accumulate():
    config = Identity.seed("")
    signals = {}
    trait = config.traits["Iniciativa"]
    evolve(config, signals, sample())
    assert trait.value == 65
    evolve(config, signals, sample())
    assert trait.value == 67
    trait.mode = "supervisada"
    evolve(config, signals, sample())
    assert evolve(config, signals, sample())[1]
    assert trait.value == 67


@pytest.mark.asyncio
async def test_topic_filters_semantic_recall_and_respects_memory():
    chat = uuid4()
    config = Identity.seed("")
    journal = [{"scope": f"telegram:bot:{chat}", "kind": "opinión", "note": f"Idea {n}"}
               for n in range(4)]
    recall = Mock(return_value=[
        {"distance": 0.1, "text": "opinión: otra idea"},
        {"distance": 0.2, "text": "interés: astronomía"},
    ])
    engine = IdentityEngine(Mock(), Mock())
    engine.bridge.interaction_memory.memory.context_memories = recall
    engine.lookup = AsyncMock(return_value=dict(
        config=config.model_dump_json(), initial=config.model_dump_json(),
        journal=json.dumps(journal), agent_id="agent",
    ))
    question = "¿Qué te interesa?"
    assert await engine.context("telegram", "bot", chat, question, False) == config.core()
    recall.assert_not_called()
    answer = await engine.context("telegram", "bot", chat, question, True)
    assert "astronomía" in answer and "otra idea" not in answer and "Idea 0" not in answer
    recall.assert_called_once_with("identity:agent:bot", "telegram", str(chat), question, 2)


@pytest.mark.asyncio
async def test_identity_postgres_and_memory():
    dsn = os.getenv("ARTEMIS_IDENTITY_TEST_DSN")
    if not dsn:
        pytest.skip("Requires isolated PostgreSQL")
    owner, chat = uuid4(), uuid4()
    schema = "test_" + owner.hex
    connection = await asyncpg.connect(dsn)
    await connection.execute(f"CREATE SCHEMA {schema}")
    directory = PostgresAgentDirectory(dsn, owner)
    try:
        # A disposable schema keeps the directory and the turn queue isolated.
        sep = "&" if "?" in dsn else "?"
        directory = PostgresAgentDirectory(f"{dsn}{sep}search_path={schema}", owner)
        await connection.execute(f"CREATE TABLE {schema}.artemis_users(id uuid PRIMARY KEY)")
        await connection.execute(f"INSERT INTO {schema}.artemis_users VALUES ($1)", owner)
        await directory.start()
        pool = directory._connection_pool
        await pool.execute("""
            CREATE TABLE bridge_turns(id uuid,channel text,bot text,conversation uuid,
                                      payload jsonb,reply text,phase text)
        """)
        agent = await directory.create("Artemis")
        await directory.assign("telegram", "test", agent)
        store = Identities(directory)
        app = FastAPI()
        app.state.agent_directory = directory
        app.state.persona_owner = owner
        install_agent_directory(app, list)

        @app.middleware("http")
        async def user(request: Request, call_next):
            request.state.user = {"id": request.headers.get("test-user")}
            return await call_next(request)

        path = f"/api/v1/agent-directory/{agent}/identity"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test") as client:
            assert (await client.get(path)).status_code == 403
            client.headers["test-user"] = str(owner)
            assert (await client.get(path.replace(str(agent), str(uuid4())))).status_code == 404
            body = (await client.get(path)).json()
            assert body["version"] == 1
            assert len(body["config"]["traits"]) == 24
            invalid = {"action": "save", "version": 1, "config": {"enabled": False}}
            assert (await client.put(path, json=invalid)).status_code == 422
        view = await store.view(agent)
        config = view["config"]
        config.traits["Iniciativa"].mode = "supervisada"
        config.initiative = "actuar"
        await store.edit(agent, Edit(action="save", version=1, config=config))
        with pytest.raises(HTTPException):
            await store.edit(agent, Edit(action="save", version=1, config=config))
        await pool.execute("""
            INSERT INTO agent_autonomy(agent_id,daily,provider,bot,conversation,due)
            VALUES ($1,3,'telegram','test',$2,now()+interval '3 hours')
        """, agent, chat)
        runtime = SimpleNamespace(capabilities=AsyncMock(return_value=[MEMORY_CAPABILITY]))
        decision = SimpleNamespace(command="", capability="", reply="")
        memory = MemoryManager()
        bridge = SimpleNamespace(
            runtime=lambda t: runtime, enabled=AsyncMock(return_value=True),
            store=SimpleNamespace(providers=AsyncMock(return_value=["test"])),
            _decide=AsyncMock(return_value=SimpleNamespace(decision=decision)),
            interaction_memory=SimpleNamespace(memory=memory),
        )
        engine = IdentityEngine(store, bridge)
        for index in range(2):
            event = uuid4()
            text = f"Quiero investigar el tema {index}"
            decision.reply = sample().model_copy(update={
                "evidence": text, "note": f"¿Cómo puedo verificar mi hipótesis {index}?",
            }).model_dump_json()
            await pool.execute("""
                INSERT INTO bridge_turns VALUES ($1,'telegram','test',$2,$3,'Vale','done')
            """, event, chat, json.dumps({"text": text}))
            await pool.execute("UPDATE agent_identity SET last_attempt=NULL")
            await engine.observe(dict(id=event, channel="telegram", bot="test"), text, "Vale")
            await engine.process(agent, event)
        view = await store.view(agent)
        assert view["journal"][0]["source"] == "mensaje"
        assert not view["changes"]
        assert len(view["journal"]) == 2 and view["journal"][0]["pending"]
        assert await pool.fetchval("SELECT due<=now() FROM agent_autonomy")
        assert "hipótesis" in await engine.context("telegram", "test", chat, text, True)
        assert "hipótesis" not in await engine.context("telegram", "test", uuid4(), text, True)
        assert "hipótesis" not in await engine.context("telegram", "test", chat, text, False)
        assert memory.context_memories(f"identity:{agent}:test", "telegram", str(chat), text, 1)
        pending = await engine.context("telegram", "test", chat, "¿Tus propuestas pendientes?",
                                       True)
        assert "hipótesis 1" in pending and "hipótesis 0" not in pending
        assert "Quiero investigar" not in pending
        assert (await store.view(agent))["version"] == 4
        await store.edit(agent, Edit(action="approve", version=4, event=str(event)))
        history = await engine.context("telegram", "test", chat, "Historial de tu identidad")
        report = json.loads(history.rsplit("\n", 1)[-1])
        assert report["consulta"] == "historial"
        versions = report["últimas_versiones"]
        assert versions[0]["origen"] == "aprobación"
        assert versions[0]["mayores_variaciones"] == {"Iniciativa": 2}
        assert versions[-1]["origen"] == "manual"
        # Instructions mention hypotheses. No diary text belongs in the history data.
        serialized = json.dumps(report, ensure_ascii=False)
        for entry in view["journal"]:
            assert entry["note"] not in serialized
            assert entry["evidence"] not in serialized
        assert (await store.view(agent))["changes"] == {"Iniciativa": 2}
        portrait = await engine.context("telegram", "test", chat, "¿Cómo has cambiado?", True)
        assert "Iniciativa 65 → 67" in portrait
        assert "hipótesis 1" in portrait and "hipótesis 0" not in portrait
        interests = await engine.context("telegram", "test", chat, "¿Qué te interesa?", True)
        assert "No se recuperaron" in interests and "hipótesis" not in interests
        private = await engine.context("telegram", "test", chat, "No guardes esto, ¿quién eres?",
                                       True)
        assert "hipótesis" not in private and "Autopercepción" not in private
        assert (await store.view(agent))["config"].score("Iniciativa") == 67
        await store.edit(agent, Edit(action="restore", version=5, target=1))
        assert not (await store.view(agent))["changes"]
        assert (await store.view(agent))["config"].score("Iniciativa") == 65
    finally:
        if directory._pool:
            await directory._pool.close()
        await connection.execute(f"DROP SCHEMA {schema} CASCADE")
        await connection.close()
