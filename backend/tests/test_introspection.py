import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.application.identity import IdentityEngine
from app.application.rust_bridge import Decision, Outcome, RustBridge
from app.domain import introspection
from app.domain.identity import Identity
from app.domain.skills import MEMORY_CAPABILITY


@pytest.mark.parametrize(("text", "expected"), [
    ("¿Puedes consultar tu módulo de identidad?", "resumen"),
    ("puedes VER TU MODULO?", "resumen"),
    ("¿Qué características tuyas han evolucionado más?", "evolucion"),
    ("¿Estás conforme con tu personalidad actual?", "balance"),
    ("¿Qué te gustaría cambiar de ti misma y por qué?", "balance"),
    ("¿Qué experiencias han influido en tu forma de pensar?", "experiencias"),
    ("¿Tienes propuestas pendientes de identidad?", "pendientes"),
    ("¿Qué muestra tu historial de identidad?", "historial"),
    ("¿Qué rasgos tienes fijos?", "limites"),
    ("¿Cuáles son tus límites de evolución?", "limites"),
    ("¿Cómo ha cambiado el precio?", ""),
    ("Revisa los cambios pendientes del proyecto", ""),
])
def test_direct_questions(text, expected):
    assert introspection.automatic_query(text) == expected
    assert all(key in introspection.SKILL["help"] for key in introspection.QUERIES)


def test_reports_describe_actual_limits_and_do_not_edit():
    initial = Identity.seed("")
    current = initial.model_copy(deep=True)
    current.traits["Prudencia"].mode = "fija"
    current.traits["Curiosidad"].mode = "supervisada"
    current.traits["Iniciativa"].value += 3
    saved = current.model_dump_json()
    snapshot = introspection.Snapshot(current, initial, None, [])
    limits = introspection.limits(snapshot)["rasgos"]
    assert len(limits) == 24
    assert limits["Prudencia"]["paso"] == 0
    assert limits["Prudencia"]["minimo"] == limits["Prudencia"]["maximo"] == 65
    assert limits["Curiosidad"]["modo"] == "supervisada"
    assert limits["Iniciativa"]["maximo"] == 95
    assert introspection.summary(snapshot)["pilares"]["Agencia"] == current.score(
        *list(current.traits)[:8],
    )
    assert introspection.balance(snapshot)["desde_el_origen_incluye_ediciones_manuales"] == {
        "Iniciativa": {"inicial": 65, "actual": 68, "diferencia": 3},
    }
    for query in introspection.QUERIES.values():
        query.project(snapshot)
    assert current.model_dump_json() == saved


def identity_row(channel, bot, chat):
    config = Identity.seed("Soy curiosa").model_dump_json()
    event = dict(at="2027-01-01", trait="Curiosidad", result="Sin ajuste", pending=True,
                 evidence="cita privada", kind="interés", id=str(uuid4()))
    return dict(agent_id=uuid4(), config=config, initial=config, version=3, journal=json.dumps([
        dict(event, scope=f"{channel}:{bot}:{chat}", note="Explorar astronomía"),
        dict(event, scope=f"{channel}:{bot}:{uuid4()}", note="otro chat"),
        dict(event, scope=f"{channel}:other:{chat}", note="otra conexión"),
        dict(event, scope=f"other:{bot}:{chat}", note="otro canal"),
    ]))


@pytest.mark.asyncio
async def test_diary_excludes_quotes_identifiers_and_other_chats():
    chat = uuid4()
    row = identity_row("telegram", "bot", chat)
    engine = IdentityEngine(None, None)
    engine.lookup = AsyncMock(return_value=row)
    for command in ("experiencias", "pendientes", "balance"):
        result = await engine.context("telegram", "bot", chat, "Explica", True, inspection=command)
        assert "astronomía" in result
        for secret in ("otro chat", "otra conexión", "otro canal", "cita privada", str(chat)):
            assert secret not in result
        for memory, text in ((True, "No guardes esto"), (False, "Explica")):
            result = await engine.context("telegram", "bot", chat, text, memory, inspection=command)
            assert "astronomía" not in result and "Memoria no disponible" in result
    config = Identity.seed("")
    config.enabled = False
    row["config"] = config.model_dump_json()
    assert not await engine.context("telegram", "bot", chat, "Explica", True, inspection="balance")


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["web", "telegram", "whatsapp"])
async def test_bridge_inspection_rechecks_access_and_cannot_chain_tools(channel):
    chat = uuid4()
    runtime = SimpleNamespace(status=lambda: SimpleNamespace(agent_name="primary"),
                              capabilities=AsyncMock(return_value=[MEMORY_CAPABILITY]))
    controller = SimpleNamespace(runtime=runtime, connection=SimpleNamespace(agent_name="primary"))
    store = SimpleNamespace(providers=AsyncMock(return_value=["test"]), history=AsyncMock(
        return_value=[]), checkpoint=AsyncMock(), finish=AsyncMock())
    bridge = RustBridge(store, "http://bridge", {"whatsapp": controller, "telegram": controller},
                        AsyncMock(), lambda *_: [])
    bot = "account" if channel == "web" else "primary"
    row = dict(channel=channel, bot=bot, conversation=chat, provider=None)
    engine = IdentityEngine(None, bridge)
    bridge.identity = engine
    engine.lookup = AsyncMock(return_value=identity_row(channel, bot, chat))
    engine.observe = AsyncMock()
    turn = dict(text="¿Cómo lo ves?", persona="Soy Artemis", greeting="", image_context="",
                skills=[], approval_ids=[])
    action = Decision(capability=introspection.CAPABILITY, command="Pendientes", reply="")
    answer = Decision(capability="", command="", reply="No tengo acceso al diario.")
    bridge._decide = AsyncMock(side_effect=[
        Outcome(decision=action), Outcome(decision=answer), Outcome(decision=action),
        Outcome(decision=action.model_copy(update={"command": "aprobar 1"})),
    ])
    try:
        await bridge._model(row, turn, [])
        assert introspection.CAPABILITY in bridge._decide.await_args.args[0]["capabilities"]
        marker = store.checkpoint.await_args.kwargs["observations"]
        assert marker == [{"capability": introspection.CAPABILITY, "result": "pendientes"}]
        assert store.checkpoint.await_args.args[1] == "model"
        runtime.capabilities.return_value = []
        await bridge._model(row, turn, marker)
        request = bridge._decide.await_args.args[0]
        assert "Memoria no disponible" in request["prompt"]
        assert "astronomía" not in request["prompt"]
        assert request["actions_remaining"] == 0 and not request["capabilities"]
        assert store.finish.await_args.kwargs["context_results"] == []
        await bridge._model(row, {**turn, "text": "¿Puedes ver tu módulo?"}, [])
        request = bridge._decide.await_args.args[0]
        assert '"consulta":"resumen"' in request["prompt"]
        assert not request["capabilities"]
        await bridge._model(row, turn, [])
        assert store.checkpoint.await_count == 1
        assert store.finish.await_count == 3
        engine.observe.assert_not_awaited()
        bridge.handle.assert_not_awaited()
    finally:
        await bridge.client.aclose()
