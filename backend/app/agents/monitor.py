import asyncio
import logging
from uuid import UUID

import asyncpg
import httpx
from pydantic import ValidationError

from app.agents.browser import public_address
from app.agents.reminders import validate_action
from app.application.reminder_chat import ReminderChat
from app.application.reminders import ReminderService, RemindersUnavailable
from app.application.url_monitor import Monitor, probe
from app.domain.models import Agent, AgentCapability, AgentRequest, AgentResponse, AgentResult
from app.domain.reminders import ReminderScope
from app.domain.skills import MONITOR_CAPABILITY

logger = logging.getLogger(__name__)


class MonitorAgent:
    definition = Agent(
        name="monitor", version="0.1.0",
        purpose="Vigila periódicamente una URL pública.",
        capabilities=[AgentCapability(
            name=MONITOR_CAPABILITY,
            description="Vigila una URL HTTPS cada una o más horas y avisa o ejecuta una "
                        "acción si falla o contiene un texto.",
            help_text=(
                'Usa {"url":"https://example.org","hours":1,"word":"mantenimiento"}. '
                'hours es un entero desde 1. Omite word para vigilar solo caídas. '
                'Se comprueba al crear y en cada intervalo. Se avisa en este chat en cada '
                'coincidencia. Solo si se pidió otra acción añade '
                '"action":{"capability":"ID asignado","command":"orden exacta"}. '
                'Usa "listar" o "cancelar monitor UUID".'
            ),
        )],
    )

    def __init__(self, service: ReminderService) -> None:
        self.service = service

    async def run(self, request: AgentRequest) -> AgentResponse:
        try:
            content = await self.command(request)
        except ValidationError:
            content = "Indica url HTTPS, hours entero desde 1 y opcionalmente word y action."
        except (ValueError, OSError, TimeoutError):
            content = "Revisa la URL HTTPS pública, el identificador o los permisos de la acción."
        except RemindersUnavailable as exc:
            content = str(exc)
        return AgentResponse(result=AgentResult(
            agent_name="monitor", content=content,
            metadata={"execution_id": str(request.execution_id)},
        ))

    async def command(self, request: AgentRequest) -> str:
        message = request.message
        channel = message.channel
        if (channel.name not in ("whatsapp", "telegram") or not channel.agent_name
                or MONITOR_CAPABILITY not in channel.allowed_capabilities):
            return "Asigna Monitor de URL al bot de WhatsApp o Telegram."
        pool = self.service.storage().pool
        args = (channel.name, channel.agent_name, message.conversation_id)
        text = message.content.strip()
        if text.casefold() == "listar":
            rows = await pool.fetch("""
                SELECT id, config, due FROM url_monitors
                WHERE channel=$1 AND agent=$2 AND conversation=$3 ORDER BY due
            """, *args)
            lines = []
            for row in rows:
                config = Monitor.model_validate_json(row["config"])
                lines.append(f"{row['id']} · {config.url} · cada {config.hours} h · "
                             f"{config.word or 'solo caídas'} · próxima {row['due']:%F %R UTC}")
            return "\n".join(lines) or "No hay monitores en este chat."
        if text.casefold().startswith("cancelar monitor "):
            deleted = await pool.fetchval("""
                DELETE FROM url_monitors WHERE channel=$1 AND agent=$2 AND conversation=$3
                AND id=$4 RETURNING id
            """, *args, UUID(text.split()[-1]))
            return "Monitor cancelado." if deleted else "No encontré ese monitor en este chat."
        config = Monitor.model_validate_json(text)
        if config.action:
            validate_action(config.action, channel.allowed_capabilities)
        try:
            await asyncio.wait_for(public_address(config.url), 6)
        except OSError:
            # DNS failures are themselves an outage. Each probe validates the address again.
            pass
        await pool.execute("""
            INSERT INTO url_monitors(channel, agent, conversation, id, config, hours)
            VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (id) DO NOTHING
        """, *args, message.id, config.model_dump_json(), config.hours)
        return (f"Monitor {message.id} creado. Primera revisión ahora y luego cada "
                f"{config.hours} h. Avisa por caída"
                + (f" o si aparece «{config.word}»" if config.word else "") + ".")

    async def check(self, chat: ReminderChat, row: asyncpg.Record) -> None:
        scope = ReminderScope(channel=row["channel"], agent=row["agent"],
                              conversation=row["conversation"])
        if MONITOR_CAPABILITY not in await chat.capabilities(scope):
            return
        config = Monitor.model_validate_json(row["config"])
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            reason = await probe(config, client)
        if reason is None:
            return
        if not await self.service.storage().pool.fetchval(
            "SELECT 1 FROM url_monitors WHERE id=$1", row["id"]
        ):
            return
        allowed = await chat.capabilities(scope)
        if MONITOR_CAPABILITY not in allowed:
            return
        notice = f"{reason} · {config.url}"
        if config.action:
            try:
                validate_action(config.action, allowed)
            except ValueError as exc:
                notice += f"\n{exc}"
            else:
                result = await chat.execute(
                    scope, config.action, allowed, f"monitor:{row['id']}:{row['due']}",
                )
                notice += f"\n{result}"
        await chat.deliver(scope, notice)

    async def worker(self, chat: ReminderChat) -> None:
        pool = self.service.storage().pool
        while True:
            try:
                row = await pool.fetchrow("""
                    UPDATE url_monitors SET due=now()+make_interval(hours => hours)
                    WHERE id=(SELECT id FROM url_monitors WHERE due<=now()
                              ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED)
                    RETURNING *
                """)
                if row:
                    await asyncio.wait_for(self.check(chat, row), 180)
                    continue
            except Exception as exc:
                logger.warning("Error al revisar monitor de URL (%s)", type(exc).__name__)
            await asyncio.sleep(10)
