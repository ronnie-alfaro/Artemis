from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.application.minions import MinionDispatcher
from app.application.orchestrator import CapabilityPlanner, DAGExecutor, Orchestrator
from app.application.registry import AgentRegistry
from app.application.rust_bridge import UNCERTAIN, Decision, Outcome, RustBridge
from app.domain.models import (
    Agent,
    AgentCapability,
    AgentRequest,
    AgentResponse,
    AgentResult,
    Channel,
    IncomingMessage,
)
from app.infrastructure.conversation_bridge import BridgeStore, TurnPayload

DSN = os.getenv("ARTEMIS_BRIDGE_TEST_DSN")


class ExampleSkill:
    def __init__(self, name: str, gate: asyncio.Event | None = None) -> None:
        self.definition = Agent(
            name=name,
            version="1",
            purpose="Prueba",
            capabilities=[AgentCapability(name=f"{name}.test", description="Prueba")],
        )
        self.gate = gate
        self.started = asyncio.Event()

    async def run(self, request: AgentRequest) -> AgentResponse:
        self.started.set()
        if self.gate:
            await self.gate.wait()
        return AgentResponse(
            result=AgentResult(
                agent_name=self.definition.name,
                content=self.definition.name,
                metadata={"execution_id": str(request.execution_id)},
            )
        )


@pytest.mark.asyncio
@pytest.mark.skipif(not DSN, reason="requires isolated PostgreSQL")
async def test_skill_jobs_release_the_chat_and_report_results_through_minions() -> None:
    assert DSN
    store = BridgeStore(DSN)
    await store.start()
    registry = AgentRegistry()
    release = asyncio.Event()
    slow = ExampleSkill("slow", release)
    fast = ExampleSkill("future")
    registry.register(slow)
    registry.register(fast)
    orchestrator = Orchestrator(CapabilityPlanner(registry), DAGExecutor(registry))
    dispatcher = MinionDispatcher({})
    orchestrator.bind_minions(dispatcher)
    orchestrator.defer_skill = store.enqueue_skill

    conversation = uuid4()
    bot = f"test-{conversation}"
    allowed = ["slow.test", "future.test"]
    runtime = SimpleNamespace(
        status=lambda: SimpleNamespace(agent_name=bot),
        capabilities=AsyncMock(return_value=allowed),
        recipient_for_conversation=AsyncMock(return_value="recipient"),
        send_notification=AsyncMock(),
        send_result_part=AsyncMock(return_value=True),
    )
    bridge = RustBridge(
        store,
        "http://unused",
        {"whatsapp": SimpleNamespace(runtime=runtime)},
        orchestrator.handle,
        lambda *_: [],
    )
    bridge.context_source = None
    bridge.execute_prepared = orchestrator.execute_prepared
    bridge._decide = AsyncMock(
        return_value=Outcome(decision=Decision(reply="Sigo disponible.", capability="", command=""))
    )
    channel = Channel(
        name="whatsapp",
        agent_name=bot,
        natural_conversation=True,
        allowed_capabilities=allowed,
    )
    first = IncomingMessage(
        conversation_id=conversation,
        channel=channel,
        content="Secreto de prueba",
        required_capabilities=["slow.test"],
        provider_message_id="provider-1",
    )
    active: asyncio.Task[bool] | None = None
    try:
        deferred = await orchestrator.handle(first)
        assert deferred.message.deferred
        assert not slow.started.is_set()
        active = asyncio.create_task(bridge.process_skill())
        await asyncio.wait_for(slow.started.wait(), 3)

        payload: TurnPayload = {
            "text": "¿Sigues ahí?",
            "image_context": "",
            "persona": "Prueba",
            "greeting": "",
            "skills": [],
            "approval_ids": [],
        }
        await store.enqueue(uuid4(), "whatsapp", bot, conversation, payload)
        assert await asyncio.wait_for(bridge.process_model(), 3)
        assert await bridge.deliver()
        runtime.send_notification.assert_awaited_once_with("recipient", "Sigo disponible.")

        payload["skills"] = [{"capability": "future.test", "description": "Prueba", "help": ""}]
        bridge._decide.side_effect = [
            Outcome(
                decision=Decision(reply="", capability="future.test", command="Otra habilidad")
            ),
            Outcome(decision=Decision(reply="La otra tarea terminó.", capability="", command="")),
        ]
        await store.enqueue(uuid4(), "whatsapp", bot, conversation, payload)
        assert await asyncio.wait_for(bridge.process_model(), 3)
        assert await asyncio.wait_for(bridge.process_skill(), 3)
        assert fast.started.is_set()
        assert await asyncio.wait_for(bridge.process_model(), 3)
        assert await bridge.deliver()
        runtime.send_notification.assert_awaited_with("recipient", "La otra tarea terminó.")
        assert not active.done()

        release.set()
        assert await asyncio.wait_for(active, 3)
        assert await bridge.deliver()
        _, outgoing, part, reply_to = runtime.send_result_part.await_args.args
        assert (outgoing.content, part, reply_to) == ("slow", 0, "provider-1")
        jobs = {job.task: job.state for job in dispatcher.jobs.values()}
        assert jobs == {"slow.test": "completed", "future.test": "completed"}
        assert all("Secreto de prueba" not in str(event.minion) for event in dispatcher.events)
        interrupted = first.model_copy(update={"id": uuid4()})
        assert (await orchestrator.handle(interrupted)).message.deferred
        row = await store.claim("skill")
        assert row and row["id"] == interrupted.id
        assert await store.checkpoint(row, "executing", decision={"capability": "slow.test"})
        await store.pool.execute(
            "UPDATE bridge_turns SET lease_until=now() WHERE id=$1",
            interrupted.id,
        )
        assert await bridge.process_skill()
        assert await bridge.deliver()
        runtime.send_notification.assert_awaited_with("recipient", UNCERTAIN)
        assert len(dispatcher.jobs) == 2
    finally:
        release.set()
        if active and not active.done():
            await active
        await dispatcher.close()
        await store.pool.execute("DELETE FROM bridge_turns WHERE bot=$1", bot)
        await bridge.close()
