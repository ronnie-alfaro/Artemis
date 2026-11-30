from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import timedelta
from uuid import UUID

from app.application.notifications import NotificationsDisabled
from app.application.reminder_conditions import (
    ConditionResult,
    evaluate_condition,
    normalize_output,
    validate_condition,
)
from app.domain.models import RiskLevel, Tool, ToolInvocation, utcnow
from app.domain.reminders import (
    ChatReminderCreate,
    JobTrigger,
    Reminder,
    ReminderCreate,
    ReminderPreview,
    ReminderScope,
    TimeTrigger,
    ToolTrigger,
)
from app.domain.skills import REMINDERS_CAPABILITY
from app.infrastructure.reminders import PostgresReminderStore
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)
CHAT_CONDITION_TOOLS = frozenset({
    "github.read", "terraquake.query", "usenet.queue", "usenet.status", "usenet.history",
})


class RemindersUnavailable(RuntimeError):
    pass


class ReminderService:
    def __init__(self, tools: ToolRegistry) -> None:
        self.tools = tools
        self.store: PostgresReminderStore | None = None
        self.chat_capabilities: Callable[[ReminderScope], Awaitable[list[str]]] | None = None
        self.chat_delivery: Callable[[ReminderScope, str], Awaitable[None]] | None = None
        self.chat_action: Callable[[Reminder], Awaitable[str]] | None = None
        self.job_lookup: (
            Callable[[ReminderScope, JobTrigger], tuple[str, str] | None] | None
        ) = None
        self.skill_capabilities: Mapping[str, str] = {}

    def storage(self) -> PostgresReminderStore:
        if self.store is None:
            raise RemindersUnavailable("El almacenamiento de recordatorios no está disponible.")
        return self.store

    def catalog(self) -> list[Tool]:
        return [
            tool
            for tool in self.tools.list_tools()
            if tool.risk_level is RiskLevel.READ and self.tools.can_invoke(tool.name, "reminders")
        ]

    def validate_tool(self, trigger: ToolTrigger) -> Tool:
        available = {tool.name: tool for tool in self.catalog()}
        if trigger.tool_name not in available:
            raise ValueError("Elige una herramienta de consulta disponible para recordatorios.")
        validate_condition(trigger.condition)
        return available[trigger.tool_name]

    async def create(self, payload: ReminderCreate) -> Reminder:
        scope = payload.scope if isinstance(payload, ChatReminderCreate) else None
        action = payload.action if isinstance(payload, ChatReminderCreate) else None
        if payload.request_id:
            existing = await self.storage().get(payload.request_id)
            if existing and (
                existing.message == payload.message and existing.trigger == payload.trigger
                and existing.scope == scope and existing.action == action
            ):
                return existing
        if isinstance(payload.trigger, TimeTrigger):
            if payload.trigger.at <= utcnow():
                raise ValueError("La fecha del recordatorio debe estar en el futuro.")
        elif isinstance(payload.trigger, ToolTrigger):
            self.validate_tool(payload.trigger)
        elif scope is None:
            raise ValueError("El seguimiento de trabajos se programa desde el chat de origen.")
        return await self.storage().create(payload)

    async def check_access(self, scope: ReminderScope, skill: str) -> None:
        allowed = await self.chat_capabilities(scope) if self.chat_capabilities else []
        if REMINDERS_CAPABILITY not in allowed or self.skill_capabilities.get(skill) not in allowed:
            raise ValueError("La habilidad necesaria no está asignada a este chat.")

    async def evaluate(
        self,
        trigger: ToolTrigger,
        previous_hash: str | None = None,
    ) -> tuple[ReminderPreview, ConditionResult]:
        definition = self.validate_tool(trigger)
        result = await asyncio.wait_for(
            self.tools.invoke(
                ToolInvocation(
                    tool_name=trigger.tool_name,
                    agent_name="reminders",
                    risk_level=RiskLevel.READ,
                    input=dict(trigger.input),
                )
            ),
            timeout=definition.timeout_seconds,
        )
        output = normalize_output(result.output)
        condition = evaluate_condition(output, trigger.condition, previous_hash)
        return ReminderPreview(
            matched=condition.matched,
            values=condition.values,
            output=output,
        ), condition


class ReminderWorker:
    def __init__(self, service: ReminderService) -> None:
        self.service = service
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="reminders-scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _deliver(self, reminder: Reminder, claim: UUID) -> None:
        try:
            if reminder.scope:
                if self.service.chat_delivery is None:
                    raise RemindersUnavailable("No se puede entregar al chat de origen.")
                text = reminder.message
                if reminder.action_result:
                    text += "\n\n" + reminder.action_result
                await asyncio.wait_for(self.service.chat_delivery(reminder.scope, text), timeout=45)
                await self.service.storage().completed(reminder.id, claim, None)
                return
            result = await self.service.tools.invoke(
                ToolInvocation(
                    tool_name="notifications.send",
                    agent_name="reminders",
                    risk_level=RiskLevel.WRITE,
                    input={
                        "title": "Recordatorio",
                        "message": reminder.message,
                        "event": "reminder.triggered",
                        "event_id": str(reminder.id),
                    },
                )
            )
        except Exception as error:
            message = (
                "Notificaciones está desactivado; se reintentará."
                if isinstance(error, NotificationsDisabled)
                else "No se pudo entregar el aviso. Se reintentará."
            )
            await self.service.storage().checked(
                reminder.id,
                claim,
                utcnow() + timedelta(seconds=60),
                None,
                None,
                message,
            )
        else:
            await self.service.storage().completed(reminder.id, claim, UUID(result.output["id"]))

    async def _fire(self, reminder: Reminder, claim: UUID) -> None:
        store = self.service.storage()
        result = reminder.action_result
        if reminder.status == "executing":
            result = "La ejecución quedó sin verificar. Revisa el resultado antes de repetirla."
        elif reminder.action and result is None:
            if not await store.begin_action(reminder.id, claim):
                return
            try:
                if self.service.chat_action is None:
                    raise RemindersUnavailable("No se puede ejecutar la tarea programada.")
                result = await asyncio.wait_for(self.service.chat_action(reminder), timeout=105)
            except Exception:
                result = "La ejecución quedó sin verificar. Revisa el resultado antes de repetirla."
        if result is not None and reminder.action_result is None:
            if not await store.finish_action(reminder.id, claim, result):
                return
            reminder = reminder.model_copy(update={"action_result": result})
        await self._deliver(reminder, claim)

    async def run_once(self) -> bool:
        work = await self.service.storage().claim_due()
        if work is None:
            return False
        reminder, claim = work
        if reminder.status in {"firing", "executing"}:
            await self._fire(reminder, claim)
            return True
        try:
            if isinstance(reminder.trigger, ToolTrigger):
                if reminder.scope:
                    if reminder.trigger.tool_name not in CHAT_CONDITION_TOOLS:
                        raise ValueError("Esa consulta no está disponible desde el chat.")
                    await self.service.check_access(
                        reminder.scope, reminder.trigger.tool_name.split(".", 1)[0],
                    )
                _, result = await self.service.evaluate(reminder.trigger, reminder.last_hash)
                matched, preview, fingerprint = result.matched, result.preview, result.fingerprint
            elif isinstance(reminder.trigger, JobTrigger):
                if not reminder.scope or self.service.job_lookup is None:
                    raise RemindersUnavailable("No se puede consultar el trabajo.")
                await self.service.check_access(reminder.scope, reminder.trigger.skill)
                job = self.service.job_lookup(reminder.scope, reminder.trigger)
                if job is None:
                    raise ValueError("No se encuentra el trabajo.")
                status = job[1]
                expected = reminder.trigger.status
                matched = status in {"completed", "failed"} if expected == "finished" else (
                    status == expected
                )
                preview, fingerprint = f"Estado del trabajo: {status}", None
            else:
                matched, preview, fingerprint = True, "Fecha y hora alcanzadas.", None
        except Exception:
            interval = (
                reminder.trigger.interval_seconds
                if isinstance(reminder.trigger, ToolTrigger)
                else 60
            )
            await self.service.storage().checked(
                reminder.id,
                claim,
                utcnow() + timedelta(seconds=interval),
                None,
                None,
                (
                    "No se pudo comprobar la herramienta. "
                    "Revisa sus parámetros y conexión; se reintentará."
                ),
            )
            return True
        if matched:
            if await self.service.storage().begin_fire(reminder.id, claim, preview, fingerprint):
                await self._fire(reminder, claim)
        else:
            interval = (
                reminder.trigger.interval_seconds
                if isinstance(reminder.trigger, ToolTrigger)
                else 60
            )
            await self.service.storage().checked(
                reminder.id,
                claim,
                utcnow() + timedelta(seconds=interval),
                preview,
                fingerprint,
            )
        return True

    async def _run(self) -> None:
        while True:
            try:
                worked = await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Reminder scheduling failed; retrying")
                worked = False
            await asyncio.sleep(0.1 if worked else 1)
