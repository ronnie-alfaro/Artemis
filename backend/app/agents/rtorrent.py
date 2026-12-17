import asyncio
import re

from app.application.approvals import ApprovalStore
from app.domain.models import (
    Agent,
    AgentCapability,
    AgentRequest,
    AgentResponse,
    AgentResult,
    ApprovalRequest,
    ApprovalStatus,
    IncomingMessage,
    Permission,
    RiskLevel,
    ToolInvocation,
)
from app.tools.registry import ToolRegistry
from app.tools.rtorrent import HASH, TorrentError, TorrentTool, connection

CAPABILITY = "rtorrent.downloads"
HELP = (
    "Usa «torrents», «torrents ubuntu», «pausa torrent HASH» o «reanuda torrent HASH». "
    "Copia el hash completo del listado. Confirma con «confirmo torrent» o «cancelar torrent»."
)
LIST = re.compile(
    r"(?:(?:lista|estado de|progreso de|muestra)(?: mis| los)? )?r?u?torrents?(?: (.+))?"
)
CONTROL = re.compile(rf"(pausa|reanuda) (?:el )?torrent ({HASH.pattern})")
DECISIONS = {"confirmo torrent", "cancelar torrent"}


class TorrentAgent:
    definition = Agent(
        name="rtorrent",
        version="0.1.0",
        purpose="Gestiona torrents de ruTorrent.",
        capabilities=[
            AgentCapability(
                name=CAPABILITY, description="Consulta y controla torrents", help_text=HELP
            )
        ],
        permissions=[
            Permission(name=f"rtorrent.{action}", description=description)
            for action, description in (
                ("list", "Listar"),
                ("pause", "Pausar"),
                ("resume", "Reanudar"),
            )
        ],
        risk_level=RiskLevel.WRITE,
        timeout_seconds=30,
    )

    def __init__(self, tools: ToolRegistry, approvals: ApprovalStore) -> None:
        self.tools, self.approvals = tools, approvals
        self.lock = asyncio.Lock()
        for action in ("list", "pause", "resume"):
            tools.register(TorrentTool(action, approvals), authorized_agents={"rtorrent"})

    def select(self, message: IncomingMessage) -> str | None:
        text = message.content.strip().casefold()
        if LIST.fullmatch(text) or CONTROL.fullmatch(text) or text in DECISIONS:
            return CAPABILITY
        return None

    async def approve_operation(self, approval: ApprovalRequest) -> str:
        async with self.lock:
            if approval.status != ApprovalStatus.APPROVED or approval.agent_name != "rtorrent":
                raise PermissionError
            try:
                result = await self.tools.invoke(
                    ToolInvocation(
                        agent_name="rtorrent",
                        tool_name=approval.tool_name,
                        input=dict(approval.parameters),
                        risk_level=RiskLevel.WRITE,
                        approval_id=approval.id,
                    )
                )
            except (PermissionError, TorrentError):
                self.approvals.mark_failed(approval.id, {"error": "rtorrent"})
                await self.approvals.flush()
                return "No pude verificar el cambio. Consulta el estado antes de repetirlo."
            self.approvals.mark_executed(approval.id, result.output)
            await self.approvals.flush()
            return result.output["content"]

    async def run(self, request: AgentRequest) -> AgentResponse:
        message = request.message
        text = message.content.strip().casefold()
        metadata = {"execution_id": str(request.execution_id)}
        pending = self.approvals.pending_for_conversation(
            message.conversation_id, agent_name="rtorrent"
        )
        content = HELP
        try:
            if CAPABILITY not in message.channel.allowed_capabilities:
                content = "Asigna rTorrent a este agente para usarlo."
            elif text in DECISIONS:
                if len(pending) != 1 or pending[0].parameters["channel"] != message.channel.name:
                    content = "No hay una operación de rTorrent pendiente en este chat."
                elif text == "cancelar torrent":
                    self.approvals.reject(pending[0].id)
                    await self.approvals.flush()
                    content = "Operación cancelada."
                else:
                    approved = self.approvals.approve(pending[0].id)
                    await self.approvals.flush()
                    content = await self.approve_operation(approved)
            elif match := CONTROL.fullmatch(text):
                revision = connection()[3]
                action = "pause" if match[1] == "pausa" else "resume"
                digest = match[2].upper()
                reason = ("Pausar" if action == "pause" else "Reanudar") + f" torrent {digest}"
                for old in pending:
                    self.approvals.reject(old.id)
                proposal = self.approvals.create(
                    conversation_id=message.conversation_id,
                    agent_name="rtorrent",
                    tool_name=f"rtorrent.{action}",
                    reason=reason,
                    parameters={
                        "hash": digest,
                        "revision": revision,
                        "channel": message.channel.name,
                    },
                    idempotency_key=f"rtorrent:{message.id}",
                )
                await self.approvals.flush()
                metadata["approval_id"] = str(proposal.id)
                content = (
                    f"{reason}. Responde «confirmo torrent» o «cancelar torrent» en 5 minutos."
                )
            elif listing := LIST.fullmatch(text):
                result = await self.tools.invoke(
                    ToolInvocation(
                        agent_name="rtorrent",
                        tool_name="rtorrent.list",
                        risk_level=RiskLevel.READ,
                        input={"query": listing[1] or ""},
                    )
                )
                content = result.output["content"]
        except TorrentError as error:
            content = str(error)
        return AgentResponse(
            result=AgentResult(agent_name="rtorrent", content=content, metadata=metadata)
        )
