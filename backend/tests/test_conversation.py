import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from test_usenet import FakeDownloads

from app.api.main import build_orchestrator
from app.application.antigravity import AntigravityDeliveryWorker
from app.application.conversation import ConversationSkillWorker
from app.application.rust_bridge import Outcome, RustBridge
from app.application.skill_sessions import SKILL_CAPABILITIES
from app.domain.models import Channel, IncomingMessage


class Bot:
    def __init__(self, conversation, allowed):
        self.conversation, self.allowed, self.sent = conversation, allowed, []

    def status(self):
        return SimpleNamespace(agent_name="primary")

    async def capabilities(self):
        return self.allowed

    async def recipient_for_conversation(self, identifier):
        return "42" if identifier == self.conversation else None

    async def send_notification(self, recipient, text):
        self.sent.append((recipient, text))


def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTEMIS_ANTIGRAVITY_QUEUE_DIR", str(tmp_path))
    (tmp_path / "heartbeat").touch()
    (tmp_path / "conversation-v1").touch()
    downloads = FakeDownloads()
    orchestrator = build_orchestrator(usenet_client=downloads)
    conversation = uuid4()
    bot = Bot(conversation, ["assistant.status", "usenet.downloads"])
    channel = Channel(
        name="telegram",
        natural_conversation=True,
        agent_name="primary",
        assistant_persona="Hablas como un pirata amable.",
        allowed_capabilities=bot.allowed,
    )
    bridge = ConversationSkillWorker(
        orchestrator.antigravity_queue,
        lambda name: SimpleNamespace(runtime=bot),
        orchestrator.handle,
        orchestrator.approvals,
    )
    return orchestrator, bot, channel, bridge, downloads


def test_conversation_with_persona_and_only_assigned_skills(tmp_path, monkeypatch):
    async def run():
        orchestrator, bot, channel, bridge, downloads = setup(tmp_path, monkeypatch)
        response = await orchestrator.handle(
            IncomingMessage(
                conversation_id=bot.conversation,
                channel=channel,
                content="¿Me buscas Matrix para bajar?",
            )
        )
        assert response.message.deferred
        assert response.plan.nodes[0].capability == "assistant.conversation"
        job = orchestrator.antigravity_queue.recent()[0]
        assert job.mode == "assistant" and "pirata" in job.persona
        assert [skill["capability"] for skill in job.skills] == ["usenet.downloads"]
        assert not downloads.searches
        job.status, job.decision = (
            "waiting_skill",
            {
                "reply": "",
                "capability": "usenet.downloads",
                "command": "busca Matrix",
            },
        )
        orchestrator.antigravity_queue.save(job)
        await bridge.run_once()
        updated = orchestrator.antigravity_queue.load(job.id)
        assert downloads.searches == [("Matrix", "")]
        assert updated.status == "queued"
        assert "result" in updated.observations[0]
        updated.status, updated.answer = "completed", "¡Arrr! Encontré Matrix. ¿Cuál prefieres?"
        orchestrator.antigravity_queue.save(updated)
        delivery = AntigravityDeliveryWorker(orchestrator.antigravity_queue, bot)
        await delivery.run_once()
        await delivery.run_once()
        assert bot.sent == [("42", updated.answer)]

    asyncio.run(run())


def test_help_and_former_menus_also_go_to_conversation(tmp_path, monkeypatch):
    async def run():
        orchestrator, bot, channel, _, _ = setup(tmp_path, monkeypatch)
        for content in ["hola", "ayuda", "¿Qué puedes hacer?", "busca algo", "utiliza usenet"]:
            response = await orchestrator.handle(
                IncomingMessage(
                    conversation_id=bot.conversation,
                    channel=channel,
                    content=content,
                )
            )
            assert response.message.deferred
            assert response.executions[0].agent_name == "conversation"

    asyncio.run(run())


@pytest.mark.asyncio
@pytest.mark.parametrize("channel_name", ["whatsapp", "telegram"])
async def test_every_assigned_skill_can_be_selected_directly(tmp_path, monkeypatch, channel_name):
    orchestrator, bot, channel, _, _ = setup(tmp_path, monkeypatch)
    sessions = orchestrator.skill_sessions
    sessions.bridge_commands = AsyncMock(return_value=True)
    channel = channel.model_copy(update={
        "name": channel_name,
        "allowed_capabilities": ["assistant.status", *SKILL_CAPABILITIES.values()],
    })
    message = IncomingMessage(
        conversation_id=bot.conversation, channel=channel, content="consulta de prueba",
    )
    for skill, capability in SKILL_CAPABILITIES.items():
        selection = message.model_copy(update={"content": f"utiliza {skill}"})
        switch = await orchestrator.handle(selection)
        assert "activo." in switch.message.content
        routed, _ = await sessions.route(message)
        assert routed.required_capabilities == [capability]


@pytest.mark.asyncio
@pytest.mark.parametrize("skill", ["antigravity", "codex"])
async def test_bridge_exposes_all_assigned_skills_and_dispatches_workers(
    tmp_path, monkeypatch, skill,
):
    codex_dir = tmp_path / "codex"
    codex_dir.mkdir()
    (codex_dir / "heartbeat").touch()
    monkeypatch.setenv("ARTEMIS_CODEX_QUEUE_DIR", str(codex_dir))
    orchestrator, bot, channel, _, _ = setup(tmp_path, monkeypatch)
    bot.allowed = ["assistant.status", *SKILL_CAPABILITIES.values()]
    channel = channel.model_copy(update={"allowed_capabilities": bot.allowed})
    store = SimpleNamespace(
        enqueue=AsyncMock(), providers=AsyncMock(return_value=["codex"]),
        history=AsyncMock(return_value=[]), finish=AsyncMock(),
        checkpoint=AsyncMock(return_value=True),
    )
    agent = orchestrator.registry.get("conversation")
    agent.bridge_store = store
    agent.bridge_enabled = AsyncMock(return_value=True)
    command = "Revisa la configuración de Docker Compose del proyecto sin modificarla."
    turn = IncomingMessage(
        conversation_id=bot.conversation, channel=channel,
        content=f"Pídele a {skill} esta tarea: {command}",
    )
    await orchestrator.handle(turn)
    payload = store.enqueue.await_args.args[-1]
    assigned = set(SKILL_CAPABILITIES.values())
    capability = SKILL_CAPABILITIES[skill]
    assert {item["capability"] for item in payload["skills"]} == assigned

    bridge = RustBridge(
        store, "http://bridge", {"telegram": SimpleNamespace(runtime=bot)},
        orchestrator.handle, lambda *_: [],
    )
    decision = {"capability": capability, "command": command, "reply": ""}
    decide = AsyncMock(return_value=Outcome.model_validate({"decision": decision}))
    bot.recipient_for_conversation = AsyncMock(return_value="42")
    monkeypatch.setattr(bridge, "_decide", decide)
    try:
        row = {
            "id": turn.id, "conversation": bot.conversation,
            "channel": "telegram", "bot": "primary", "provider": None,
            "decision": json.dumps(decision),
        }
        await bridge._model(row, payload, [])
        request = decide.await_args.args[0]
        context = json.loads(request["prompt"].split("\n\n", 1)[1])
        assert set(context["assigned_skills"]) == assigned
        assert set(request["capabilities"]) == assigned
        await bridge._skill(row, payload, [])
        queue = getattr(orchestrator, f"{skill}_queue")
        [job] = queue.recent()
        assert job.prompt == command and job.mode == "chat"
        assert str(job.id)[:8] in store.finish.await_args.args[1]

        if skill == "codex":
            for command in ("sincronizate", "iteracion"):
                await bridge._skill({
                    **row, "id": uuid4(), "decision": json.dumps({**decision, "command": command}),
                }, payload, [])
                assert queue.recent() == [job]
                assert "directamente" in store.finish.await_args.args[1]

        bot.allowed.remove(capability)
        decide.return_value = Outcome()
        await bridge._model(row, payload, [])
        request = decide.await_args.args[0]
        assert set(request["capabilities"]) == assigned - {capability}
        await bridge._skill({**row, "id": uuid4()}, payload, [])
        assert queue.recent() == [job]
        assert "no está disponible" in store.finish.await_args.args[1]
    finally:
        await bridge.client.aclose()


def test_old_worker_does_not_receive_conversational_jobs(tmp_path, monkeypatch):
    async def run():
        orchestrator, bot, channel, _, _ = setup(tmp_path, monkeypatch)
        (tmp_path / "conversation-v1").unlink()
        response = await orchestrator.handle(
            IncomingMessage(
                conversation_id=bot.conversation,
                channel=channel,
                content="Hola",
            )
        )
        assert not response.message.deferred
        assert "No puedo conversar" in response.message.content
        assert orchestrator.antigravity_queue.recent() == []

    asyncio.run(run())


@pytest.mark.parametrize("revoked", [False, True])
def test_bridge_blocks_unassigned_skills_and_rechecks_live_permissions(
    tmp_path, monkeypatch, revoked
):
    async def run():
        orchestrator, bot, channel, bridge, downloads = setup(tmp_path, monkeypatch)
        await orchestrator.handle(
            IncomingMessage(
                conversation_id=bot.conversation, channel=channel, content="Busca Matrix"
            )
        )
        job = orchestrator.antigravity_queue.recent()[0]
        job.status = "waiting_skill"
        job.decision = {
            "capability": "usenet.downloads" if revoked else "seerr.media",
            "command": "busca Matrix",
        }
        orchestrator.antigravity_queue.save(job)
        if revoked:
            bot.allowed = ["assistant.status"]
        await bridge.run_once()
        assert downloads.searches == []
        assert (
            "no está asignada"
            in orchestrator.antigravity_queue.load(job.id).observations[0]["result"]
        )

    asyncio.run(run())


@pytest.mark.parametrize("user_confirmed", [False, True])
def test_model_cannot_grant_itself_approval(tmp_path, monkeypatch, user_confirmed):
    async def run():
        orchestrator, bot, channel, bridge, _ = setup(tmp_path, monkeypatch)
        approval = orchestrator.approvals.create(
            conversation_id=bot.conversation,
            agent_name="usenet",
            tool_name="usenet.enqueue",
            parameters={},
            reason="Download selected item",
            idempotency_key="pending",
        )
        await orchestrator.handle(
            IncomingMessage(
                conversation_id=bot.conversation,
                channel=channel,
                content="sí, dale" if user_confirmed else "¿qué está pendiente?",
            )
        )
        job = orchestrator.antigravity_queue.recent()[0]
        assert str(approval.id) in job.approval_ids
        job.status, job.decision = (
            "waiting_skill",
            {"capability": "usenet.downloads", "command": "confirmo"},
        )
        orchestrator.antigravity_queue.save(job)
        called = []

        async def handle(message):
            called.append(message)
            return SimpleNamespace(message=SimpleNamespace(content="Done"))

        bridge.handle = handle
        await bridge.run_once()
        assert bool(called) == user_confirmed

    asyncio.run(run())


@pytest.mark.parametrize("skill", ["codex", "antigravity"])
def test_bridge_dispatches_explicit_capability_before_session_commands(
    tmp_path, monkeypatch, skill
):
    async def run():
        codex_directory = tmp_path / "codex"
        codex_directory.mkdir()
        (codex_directory / "heartbeat").touch()
        monkeypatch.setenv("ARTEMIS_CODEX_QUEUE_DIR", str(codex_directory))
        orchestrator, bot, channel, bridge, _ = setup(tmp_path, monkeypatch)
        capability = f"{skill}.assistant"
        bot.allowed.append(capability)
        channel.allowed_capabilities.append(capability)
        await orchestrator.handle(
            IncomingMessage(
                conversation_id=bot.conversation, channel=channel, content="Revisa Artemis"
            )
        )
        job = orchestrator.antigravity_queue.recent()[0]
        command = f"utiliza {skill} revisa los logs del servicio"
        job.status = "waiting_skill"
        job.decision = {"capability": capability, "command": command}
        orchestrator.antigravity_queue.save(job)
        await bridge.run_once()
        updated = orchestrator.antigravity_queue.load(job.id)
        assert "no está disponible" not in updated.observations[0]["result"]
        queue = getattr(orchestrator, f"{skill}_queue")
        dispatched = [item for item in queue.recent() if item.mode == "chat"]
        assert len(dispatched) == 1
        assert dispatched[0].prompt == command
        assert dispatched[0].channel == channel.name
        assert dispatched[0].conversation_id == bot.conversation
        assert await orchestrator.skill_sessions.store.get(channel.name, bot.conversation) is None

    asyncio.run(run())


@pytest.mark.asyncio
async def test_meta_help_reads_only_current_schedule(tmp_path, monkeypatch):
    orchestrator, bot, channel, _, _ = setup(tmp_path, monkeypatch)

    async def lookup(provider, name, chat):
        assert (provider, name) == ("telegram", "primary")
        return 5 if chat == bot.conversation else 0

    orchestrator.skill_sessions.schedule_lookup = lookup
    for text in ("ayuda autonomía", "meta-habilidades", "utiliza autonomia",
                 "ayuda introspección"):
        response = await orchestrator.handle(IncomingMessage(
            conversation_id=bot.conversation, channel=channel, content=text,
        ))
        assert "5 revisiones diarias" in response.message.content
        assert "Introspección" in response.message.content
        assert "Curiosidad está sin permiso" in response.message.content
        assert not response.message.deferred
    other = await orchestrator.handle(IncomingMessage(
        conversation_id=uuid4(), channel=channel, content="ayuda meta-habilidades",
    ))
    assert "No hay revisiones programadas" in other.message.content


@pytest.mark.asyncio
@pytest.mark.parametrize("optimized", [False, True])
async def test_meta_skills_are_context_only(tmp_path, monkeypatch, optimized):
    from app.domain.context_builder import ContextSettings

    orchestrator, bot, _, _, _ = setup(tmp_path, monkeypatch)
    store = SimpleNamespace(providers=AsyncMock(return_value=["codex"]),
                            history=AsyncMock(return_value=[]), finish=AsyncMock())
    bridge = RustBridge(store, "http://bridge", {"telegram": SimpleNamespace(runtime=bot)},
                        orchestrator.handle, lambda *_: [])
    bridge.schedule_lookup = AsyncMock(return_value=5)
    bridge._decide = AsyncMock(return_value=Outcome())
    if optimized:
        bridge.context_token = "x" * 32
        bridge.context_source = SimpleNamespace(
            store=SimpleNamespace(effective=AsyncMock(return_value={"codex": ContextSettings()})),
            prepare=AsyncMock(return_value=({}, {}, False)),
        )
    try:
        row = dict(channel="telegram", bot="primary", conversation=bot.conversation, provider=None)
        turn = dict(text="¿Tienes autonomía?", greeting="", image_context="", persona="Artemis",
                    skills=[], approval_ids=[])
        await bridge._model(row, turn, [])
        request = bridge._decide.await_args.args[0]
        prompt = (bridge.context_source.prepare.await_args.args[2] if optimized
                  else request["prompt"])
        assert "Autonomía está integrada" in prompt
        assert "5 revisiones diarias" in prompt
        assert request["capabilities"] == []
    finally:
        await bridge.client.aclose()


@pytest.mark.asyncio
async def test_introspection_in_alternative_queue_disables_other_skills(tmp_path, monkeypatch):
    orchestrator, bot, channel, _, _ = setup(tmp_path, monkeypatch)
    conversation = orchestrator.registry.get("conversation")
    conversation.identity = SimpleNamespace(context=AsyncMock(return_value="Perfil consultado"))
    response = await orchestrator.handle(IncomingMessage(
        conversation_id=bot.conversation, channel=channel,
        content="¿Estás conforme con tu personalidad actual?",
    ))
    assert response.message.deferred
    job = orchestrator.antigravity_queue.recent()[0]
    assert "Perfil consultado" in job.persona and not job.skills
    assert conversation.identity.context.await_args.kwargs["inspection"] == "balance"
