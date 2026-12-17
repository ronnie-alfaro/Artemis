from __future__ import annotations

import json
from datetime import timedelta
from uuid import UUID

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.application.conversation import _COMMAND_CONFIRM
from app.application.github_sync import is_sync_command
from app.application.iteration import _normalize, is_iteration_command
from app.application.reminders import CHAT_CONDITION_TOOLS, ReminderService, RemindersUnavailable
from app.domain.models import (
    Agent,
    AgentCapability,
    AgentRequest,
    AgentResponse,
    AgentResult,
    utcnow,
)
from app.domain.reminders import (
    CANCEL_SCHEDULE,
    RELATIVE_NOTICE,
    ChatReminderCreate,
    JobTrigger,
    ReminderScope,
    ReminderTrigger,
    ScheduledAction,
    TimeTrigger,
    ToolTrigger,
)
from app.domain.skills import MONITOR_CAPABILITY, REMINDERS_CAPABILITY


class DelayTrigger(BaseModel):
    kind: str
    seconds: int = Field(strict=True, gt=0, le=315360000)


_TRIGGER: TypeAdapter[ReminderTrigger] = TypeAdapter(ReminderTrigger)
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_STATES = {
    "active": "Pendiente",
    "paused": "Pausada",
    "firing": "Aviso pendiente",
    "executing": "En ejecución",
    "completed": "Aviso enviado",
    "cancelled": "Cancelada",
}


def validate_action(action: ScheduledAction, allowed: list[str]) -> None:
    command = action.command.strip()
    if (action.capability not in allowed or action.capability.startswith("assistant.")
            or action.capability in {MONITOR_CAPABILITY, REMINDERS_CAPABILITY}):
        raise ValueError("La acción debe usar otra habilidad asignada a este bot.")
    if (not command or _COMMAND_CONFIRM.match(_normalize(command.lstrip("/")))
            or is_sync_command(command) or is_iteration_command(command)):
        raise ValueError("Las confirmaciones y comandos especiales requieren un mensaje directo.")


class RemindersAgent:
    definition = Agent(
        name="reminders",
        version="0.1.0",
        purpose="Programa avisos y acciones para el chat de origen.",
        capabilities=[AgentCapability(
            name=REMINDERS_CAPABILITY,
            description="Programa tareas y recordatorios para una fecha, en segundos, minutos, "
                        "horas o días, o cuando termine un trabajo o se cumpla una condición. "
                        "Lista y cancela tareas.",
            help_text=(
                'Envía "listar", "cancelar UUID" o un objeto JSON '
                '{"message":"aviso o resumen de la tarea","trigger":{...},"action":{...}}. '
                'Disparadores: {"kind":"delay","seconds":300}, '
                '{"kind":"time","at":"fecha ISO 8601 con zona horaria"}, '
                '{"kind":"job","skill":"codex o antigravity","job_id":"ID del trabajo",'
                '"status":"finished, completed o failed"}, '
                'o {"kind":"tool","tool_name":"usenet.history","input":{},'
                '"condition":{"path":"items[id=42].status","operator":"contains",'
                '"value":"SUCCESS"},"interval_seconds":60}. '
                'Consultas admitidas: github.read, terraquake.query, usenet.queue, '
                'usenet.status y usenet.history, si sus habilidades están asignadas. '
                'Omite action si solo quiere un aviso. Para hacer algo, usa '
                '{"capability":"ID exacto de la habilidad asignada","command":"orden concreta"}. '
                'Pide los datos que falten, como el trabajo, la condición o la zona horaria. '
                'Usa el disparador y la acción solicitados por el usuario.'
            ),
        )],
    )

    def __init__(self, service: ReminderService) -> None:
        self.service = service

    async def run(self, request: AgentRequest) -> AgentResponse:
        message = request.message
        channel = message.channel
        try:
            name = channel.name
            if ((name != "whatsapp" and name != "telegram") or not channel.agent_name
                    or REMINDERS_CAPABILITY not in channel.allowed_capabilities):
                raise ValueError("Activa Tareas programadas en la configuración de este bot.")
            scope = ReminderScope(
                channel="whatsapp" if name == "whatsapp" else "telegram",
                agent=channel.agent_name,
                conversation=message.conversation_id,
            )
            content = await self.command(scope, request)
        except ValidationError:
            content = "Revisa el disparador y la acción. Faltan datos válidos para programarla."
        except (ValueError, RemindersUnavailable) as error:
            content = str(error)
        return AgentResponse(result=AgentResult(
            agent_name="reminders", content=content,
            metadata={"execution_id": str(request.execution_id)},
        ))

    async def command(self, scope: ReminderScope, request: AgentRequest) -> str:
        message = request.message
        text = message.content.strip()
        normalized = text.casefold().strip("¿?¡! ")
        store = self.service.storage()
        if normalized in {
            "listar", "estado", "mis tareas", "mis tareas programadas", "tareas programadas",
            "muéstrame mis tareas programadas", "muestrame mis tareas programadas",
        }:
            reminders = await store.list_for_chat(scope)
            return "\n".join(
                f"{item.id} · {_STATES[item.status]} · {item.message[:100]}"
                for item in reminders[:15]
            ) or "Este chat no tiene tareas programadas."
        cancel = CANCEL_SCHEDULE.fullmatch(text)
        if cancel:
            try:
                identifier = UUID(cancel[1])
            except ValueError as error:
                raise ValueError("Usa «cancelar» seguido del ID completo de la tarea.") from error
            cancelled = await store.set_state(identifier, "cancelled", scope)
            return "Tarea cancelada." if cancelled else (
                "No encontré una tarea pendiente con ese ID en este chat."
            )
        existing = await store.get(message.id)
        if existing and existing.scope == scope:
            return f"Tarea {existing.id} · {_STATES[existing.status]}."
        match = RELATIVE_NOTICE.fullmatch(text)
        if match:
            amount, unit, notice = match.groups()
            data = {"message": notice, "trigger": {
                "kind": "delay", "seconds": int(amount) * _UNITS[unit.casefold()[0]],
            }}
        else:
            try:
                data = json.loads(text)
            except ValueError as error:
                raise ValueError(
                    "Indica cuándo y qué hacer. Por ejemplo «En 10 minutos avísame de la reunión»."
                ) from error
        if not isinstance(data, dict):
            raise ValueError("La tarea necesita un disparador y un aviso o una acción.")
        raw_trigger = data.get("trigger")
        trigger: ReminderTrigger
        if isinstance(raw_trigger, dict) and raw_trigger.get("kind") == "delay":
            delay = DelayTrigger.model_validate(raw_trigger)
            due = message.received_at + timedelta(seconds=delay.seconds)
            trigger = TimeTrigger(at=max(due, utcnow() + timedelta(seconds=1)))
        else:
            trigger = _TRIGGER.validate_python(raw_trigger)
        allowed = message.channel.allowed_capabilities
        if isinstance(trigger, ToolTrigger) and trigger.tool_name not in CHAT_CONDITION_TOOLS:
            raise ValueError("Esa consulta no está disponible para condiciones desde el chat.")
        if isinstance(trigger, (ToolTrigger, JobTrigger)):
            skill = trigger.skill if isinstance(trigger, JobTrigger) else (
                trigger.tool_name.split(".", 1)[0]
            )
            if self.service.skill_capabilities.get(skill) not in allowed:
                raise ValueError("Asigna al bot la habilidad que consulta la condición.")
            if isinstance(trigger, JobTrigger):
                job = self.service.job_lookup(scope, trigger) if self.service.job_lookup else None
                if not job:
                    raise ValueError("Indica un ID de trabajo que identifique uno de este chat.")
                trigger = trigger.model_copy(update={"job_id": job[0]})
        action = ScheduledAction.model_validate(data["action"]) if data.get("action") else None
        if action:
            validate_action(action, allowed)
        notice = data.get("message")
        if not isinstance(notice, str):
            raise ValueError("La tarea necesita un aviso de texto.")
        reminder = await self.service.create(ChatReminderCreate(
            scope=scope, action=action, trigger=trigger, message=notice,
            request_id=message.id,
        ))
        when = (
            f" para {trigger.at.isoformat(timespec='seconds')}"
            if isinstance(trigger, TimeTrigger) else " al cumplirse la condición"
        )
        return f"Tarea programada{when}. ID {reminder.id}."
