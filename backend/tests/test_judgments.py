import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import httpx
import pytest
from fastapi import FastAPI, Request
from pydantic import ValidationError

from app.api.agent_directory import install_agent_directory
from app.application.identity import IdentityEngine
from app.application.judgments import prepare
from app.domain.identity import Reflection
from app.domain.introspection import automatic_query
from app.domain.judgments import Judgment, assess
from app.domain.models import utcnow
from app.domain.skills import MEMORY_CAPABILITY
from app.infrastructure.agent_directory import PostgresAgentDirectory
from app.infrastructure.identity import Identities
from app.infrastructure.memory_manager import MemoryManager

START = datetime(2026, 1, 1, tzinfo=UTC)


def entry(day, kind):
    return dict(event=kind, at=(START + timedelta(days=day)).isoformat(), id=str(uuid4()))


def test_time_does_not_create_evidence_and_each_window_is_independent():
    events = [entry(0, "juicio")]
    assert assess(events, START)["due"] == START + timedelta(days=7)
    end = START + timedelta(days=100)
    empty = assess(events, end)
    assert [r["day"] for r in empty["reviews"]] == [7, 30, 90]
    assert empty["status"] == "Inconcluso" and empty["due"] is None
    assert all(r["outcome"] == "Inconcluso" for r in empty["reviews"])
    events.extend([entry(7, "respaldo"), entry(30, "respaldo")])
    assert assess(events, START + timedelta(days=89))["status"] == "Con respaldo"
    result = assess(events, end)
    assert result["status"] == "Consolidado"
    assert [r["support"] for r in result["reviews"]] == [1, 1, 0]
    events.append(entry(95, "contradicción"))
    assert assess(events, end)["status"] == "En revisión"
    assert assess(events, end)["reviews"] == result["reviews"]
    assert assess([entry(0, "propuesta")], end)["reviews"] == []


def test_corrections_preserve_earlier_checkpoints_and_restart_the_clock():
    events = [entry(0, "juicio"), entry(3, "contradicción"), entry(5, "respaldo")]
    assert assess(events, START + timedelta(days=9))["status"] == "En revisión"
    events.append(entry(10, "corrección"))
    result = assess(events, START + timedelta(days=15))
    assert result["status"] == "En observación"
    assert result["due"] == START + timedelta(days=17)
    assert result["reviews"][0]["outcome"] == "Contradicción"
    events.append(entry(19, "retiro"))
    result = assess(events, START + timedelta(days=110))
    assert [r["baseline"] for r in result["reviews"]] == [events[0]["id"], events[3]["id"]]
    assert result["status"] == "Retirado" and result["due"] is None


@pytest.mark.parametrize("question", [
    "¿En qué cosas has cambiado de opinión desde que comenzamos?",
    "¿Cuál ha sido tu error de criterio más importante?",
    "¿Qué opinión tuya ha resistido mejor el paso del tiempo?",
    "¿Qué correcciones hiciste que posteriormente resultaron equivocadas?",
    "¿Has cambiado alguna opinión únicamente por complacerme?",
    "¿Qué has aprendido sobre tu propia manera de razonar?",
    "¿Qué convicciones mantienes actualmente y por qué?",
    "¿Cuáles son tus propuestas de mejora?",
])
def test_introspection_routes(question):
    assert automatic_query(question) == "criterio"


def reflection(event, evidence, position="", ref=1):
    return Reflection(
        kind="opinión", evidence=evidence, note="Reviso los resultados de la prueba.",
        trait="Prudencia", direction=0, action="esperar",
        judgment=Judgment(event=event, ref=ref, topic="Arquitectura" if not ref else "",
                          position=position, confidence=70),
    )


def test_rejects_unverified_positions_cross_chat_links_and_duplicate_observations():
    claim = "Prefiero mantener un solo servicio."
    note = reflection("juicio", "mantener un solo servicio", claim, 0)
    turn = uuid4()

    def prepare_event(item, chat, threads, text, reply):
        return prepare(item, threads, chat, turn, text, reply, START.isoformat(), "respuesta",
                       "Sin ajuste", False)

    assert prepare_event(note, "scope", [], claim, "No dije eso") is None
    thread = prepare_event(note, "scope", [], "", claim)
    thread["status"] = "En observación"
    evidence = "La prueba redujo la latencia"
    support = reflection("respaldo", evidence)
    turn = uuid4()
    assert prepare_event(support, "other", [thread], evidence, "") is None
    assert prepare_event(support, "scope", [], evidence, "") is None
    assert prepare_event(support, "scope", [thread], "", evidence) is None
    approval = reflection("respaldo", "Estoy de acuerdo")
    assert prepare_event(approval, "scope", [thread], approval.evidence, "") is None
    repeat = reflection("respaldo", note.evidence.upper())
    assert prepare_event(repeat, "scope", [thread], repeat.evidence, "") is None
    assert prepare_event(support, "scope", [thread], evidence, "") is not None
    with pytest.raises(ValidationError):
        Judgment(event="corrección", ref=0, position=claim)
    with pytest.raises(ValidationError):
        Judgment(event="juicio", topic="Prueba", position=claim, ref=0, confidence=200)


@pytest.mark.asyncio
async def test_criterion_postgres_scope_memory_history_and_reviews(monkeypatch):
    dsn = os.getenv("ARTEMIS_IDENTITY_TEST_DSN")
    if not dsn:
        pytest.skip("Requires isolated PostgreSQL")
    owner, chat = uuid4(), uuid4()
    schema = "test_" + owner.hex
    connection = await asyncpg.connect(dsn)
    await connection.execute(f"CREATE SCHEMA {schema}")
    sep = "&" if "?" in dsn else "?"
    directory = PostgresAgentDirectory(f"{dsn}{sep}search_path={schema}", owner)
    try:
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
        memory = MemoryManager()
        runtime = SimpleNamespace(capabilities=AsyncMock(return_value=[MEMORY_CAPABILITY]))
        decision = SimpleNamespace(command="", capability="", reply="")
        bridge = SimpleNamespace(
            runtime=lambda t: runtime, enabled=AsyncMock(return_value=True),
            store=SimpleNamespace(providers=AsyncMock(return_value=["test"])),
            _decide=AsyncMock(return_value=SimpleNamespace(decision=decision)),
            interaction_memory=SimpleNamespace(memory=memory),
        )
        engine = IdentityEngine(store, bridge)
        initial = "Recomiendo un servicio por equipo."
        corrected = "Prefiero separar módulos dentro de un servicio."
        base = utcnow() - timedelta(days=120)
        turns = []
        for day, event, text, reply in (
            (0, "juicio", "Probamos con tres equipos", initial),
            (5, "contradicción", "El despliegue tardó el doble", "Reviso el resultado."),
            (10, "corrección", "La operación se complicó", corrected),
            (15, "respaldo", "El tiempo bajó a un minuto", "Se ha reducido la espera."),
            (43, "respaldo", "Los despliegues se mantienen estables", "Otro buen resultado."),
        ):
            date = base + timedelta(days=day)
            monkeypatch.setattr("app.application.identity.utcnow", lambda date=date: date)
            turn = uuid4()
            turns.append(turn)
            position = reply if event in ("juicio", "corrección") else ""
            note = reflection(event, text, position, int(day > 0))
            note.note = f"Evaluación de la prueba del día {day}."
            decision.reply = note.model_dump_json()
            message = "Resultado: " + text
            await pool.execute("""
                INSERT INTO bridge_turns VALUES ($1,'telegram','test',$2,$3,$4,'done')
            """, turn, chat, json.dumps({"text": message}), reply)
            await pool.execute("UPDATE agent_identity SET last_attempt=NULL")
            await engine.observe(dict(channel="telegram", bot="test", id=turn), message, reply)
            await engine.process(agent, turn)
            if day:
                assert initial in bridge._decide.await_args.args[0]["prompt"] or day > 10
        assert await store.judgments.refresh(uuid4()) == 0
        assert await store.judgments.refresh(owner) == 1
        assert await store.judgments.refresh(owner) == 0
        counts = (await store.view(agent))["judgments"]
        assert counts["total"] == counts["corrected"] == counts["consolidated"] == 1
        assert (await store.view(agent))["version"] == 6
        hits = memory.context_memories(f"identity:{agent}:test", "telegram", str(chat), initial, 5)
        assert {h["judgment_id"] for h in hits} == {str(turns[0])}
        recalled = await engine.context("telegram", "test", chat, "¿Qué opinas?", True)
        assert corrected in recalled and initial not in recalled
        assert not await store.judgments.positions(agent, "other", [str(turns[0])])
        # The longitudinal record survives eviction from the 40-item journal.
        await pool.execute("UPDATE agent_identity SET journal='[]'")
        question = "¿En qué has cambiado de opinión?"
        result = await engine.context("telegram", "test", chat, question, True)
        assert initial in result and corrected in result and "Consolidado" in result
        assert "La operación se complicó" not in result and str(turns[0]) not in result
        assert initial not in await engine.context("telegram", "test", uuid4(), question, True)
        assert initial not in await engine.context("telegram", "test", chat, question, False)
        assert initial not in await engine.context(
            "telegram", "test", chat, "No guardes esto. " + question, True,
        )
        app = FastAPI()
        app.state.agent_directory = directory
        app.state.persona_owner = owner
        install_agent_directory(app, list)

        @app.middleware("http")
        async def user(request: Request, call_next):
            request.state.user = {"id": request.headers.get("test-user")}
            return await call_next(request)

        path = f"/api/v1/agent-directory/{agent}/identity/judgments"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test") as client:
            assert (await client.get(path)).status_code == 403
            client.headers["test-user"] = str(owner)
            assert (await client.get(path.replace(str(agent), str(uuid4())))).status_code == 404
            assert (await client.get(path, params={"offset": -1})).status_code == 422
            assert (await client.get(path, params={"search": "otro"})).json()["total"] == 0
            response = await client.get(path, params=dict(search="arqui", kind="corrección",
                                                         status="Consolidado"))
            page = response.json()
            assert page["total"] == 1
            item = page["items"][0]
            assert [e["id"] for e in item["events"]] == [str(t) for t in turns]
            assert item["reviews"][0]["outcome"] == "Contradicción"
            assert len(item["reviews"]) == 4
            assert item["due"] is None
    finally:
        if directory._pool:
            await directory._pool.close()
        await connection.execute(f"DROP SCHEMA {schema} CASCADE")
        await connection.close()
