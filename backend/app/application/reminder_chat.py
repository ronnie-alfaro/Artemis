from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from uuid import NAMESPACE_URL, UUID, uuid5

from app.agents.reminders import validate_action
from app.application.antigravity import AntigravityQueue
from app.application.channels import ChannelController
from app.application.codex import CodexQueue
from app.application.reminders import ReminderService, RemindersUnavailable
from app.application.skill_sessions import SKILL_CAPABILITIES
from app.application.whatsapp import WhatsAppAgentRuntime
from app.domain.models import Channel, ChatResponse, IncomingMessage
from app.domain.reminders import JobTrigger, Reminder, ReminderScope, ScheduledAction
from app.domain.skills import REMINDERS_CAPABILITY


class ReminderChat:
    def __init__(
        self,
        controllers: Mapping[str, ChannelController],
        queues: Mapping[str, AntigravityQueue | CodexQueue],
        dispatch: Callable[[IncomingMessage], Awaitable[ChatResponse]],
        runtime_for: Callable[[str, str | None], WhatsAppAgentRuntime | None] | None = None,
    ) -> None:
        self.controllers = controllers
        self.queues = queues
        self.dispatch = dispatch
        self.runtime_for = runtime_for

    def bind(self, service: ReminderService) -> None:
        service.chat_capabilities = self.capabilities
        service.chat_delivery = self.deliver
        service.chat_action = self.run
        service.job_lookup = self.lookup_job
        service.skill_capabilities = SKILL_CAPABILITIES

    async def destination(self, scope: ReminderScope) -> tuple[WhatsAppAgentRuntime, str]:
        controller = self.controllers.get(scope.channel)
        runtime = (self.runtime_for(scope.channel, scope.agent) if self.runtime_for
                   else controller.runtime if controller else None)
        if runtime and runtime.status().agent_name == scope.agent:
            recipient = await runtime.recipient_for_conversation(scope.conversation)
            if recipient:
                return runtime, recipient
        raise RemindersUnavailable("El bot o la conversación de origen no están disponibles.")

    async def capabilities(self, scope: ReminderScope) -> list[str]:
        runtime, _ = await self.destination(scope)
        return await runtime.capabilities()

    async def deliver(self, scope: ReminderScope, text: str) -> None:
        runtime, recipient = await self.destination(scope)
        await runtime.send_notification(recipient, text)

    async def run(self, reminder: Reminder) -> str:
        scope, action = reminder.scope, reminder.action
        if not scope or not action:
            raise ValueError("Falta la acción o su chat de origen.")
        try:
            allowed = await self.capabilities(scope)
            if REMINDERS_CAPABILITY not in allowed:
                raise ValueError("Tareas programadas ya no está asignada a este bot.")
            validate_action(action, allowed)
        except (ValueError, RemindersUnavailable) as error:
            return str(error)
        return await self.execute(scope, action, allowed, f"artemis-reminder:{reminder.id}")

    async def execute(
        self, scope: ReminderScope, action: ScheduledAction, allowed: list[str], key: str,
    ) -> str:
        response = await self.dispatch(IncomingMessage(
            id=uuid5(NAMESPACE_URL, key),
            channel=Channel(
                name=scope.channel, agent_name=scope.agent, allowed_capabilities=allowed,
            ),
            conversation_id=scope.conversation,
            content=action.command.strip(),
            required_capabilities=[action.capability],
        ))
        return response.message.content[:4000]

    def lookup_job(self, scope: ReminderScope, trigger: JobTrigger) -> tuple[str, str] | None:
        queue = self.queues[trigger.skill]
        prefix = trigger.job_id.lower()
        jobs = [queue.load(UUID(prefix))] if len(prefix) == 36 else queue.recent(1000)
        matches = [
            job for job in jobs
            if job and str(job.id).startswith(prefix)
            and job.channel == scope.channel and job.conversation_id == scope.conversation
        ]
        if len(matches) == 1:
            return str(matches[0].id), matches[0].status
        return None
