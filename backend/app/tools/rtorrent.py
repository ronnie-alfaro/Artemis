import json
import re
import xmlrpc.client  # nosec B411
from typing import Any

import httpx
from defusedxml.xmlrpc import monkey_patch

from app.application.approvals import ApprovalStore
from app.domain.models import ApprovalStatus, RiskLevel, Tool, ToolInvocation, ToolResult
from app.infrastructure.service_secrets import protected_service_secret

monkey_patch()
CONFIG_KEY = "ARTEMIS_RTORRENT"
HASH = re.compile("[A-Fa-f0-9]{40}")
METHODS = {"pause": "d.stop", "resume": "d.start"}
FIELDS = (
    "d.hash=",
    "d.name=",
    "d.is_active=",
    "d.complete=",
    "d.completed_bytes=",
    "d.size_bytes=",
)


class TorrentError(Exception):
    pass


def connection() -> tuple[str, str, str, str]:
    raw = protected_service_secret(CONFIG_KEY)
    if not raw:
        raise TorrentError("Falta configurar rTorrent en OpenBao.")
    endpoint, user, password, revision = json.loads(raw)
    url = httpx.URL(endpoint)
    if url.scheme != "https" or not url.host or url.userinfo or url.query or url.fragment:
        raise TorrentError("Revisa la conexión de rTorrent en OpenBao.")
    return endpoint, user, password, revision


async def rpc(method: str, *args: str) -> Any:
    endpoint, user, password, _ = connection()
    body = xmlrpc.client.dumps(args, methodname=method).encode()
    async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
        async with client.stream(
            "POST",
            endpoint,
            auth=httpx.BasicAuth(user, password),
            headers={"Content-Type": "text/xml"},
            content=body,
        ) as response:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes(65536):
                data.extend(chunk)
                if len(data) > 4_000_000:
                    raise TorrentError("La lista de torrents supera el límite de 4 MB.")
    values, _ = xmlrpc.client.loads(bytes(data))
    return values[0]


def summarize(rows: list[list[Any]], query: str) -> str:
    lines = []
    for digest, name, active, complete, done, size in rows:
        if not HASH.fullmatch(digest):
            raise ValueError
        if query not in name.casefold() and query != digest.casefold():
            continue
        state = (
            ("compartiendo" if complete else "descargando")
            if active
            else ("completado y detenido" if complete else "detenido")
        )
        percent = 100 if complete else min(99.9, max(0, 100 * int(done) / max(1, int(size))))
        title = " ".join(name.split())[:90]
        lines.append(f"{title} · {state} · {percent:.1f}%\n{digest}")
    if not lines:
        return "No encontré torrents."
    return f"Torrents · {min(10, len(lines))} de {len(lines)}\n" + "\n".join(lines[:10])


class TorrentTool:
    def __init__(self, action: str, approvals: ApprovalStore) -> None:
        self.action = action
        self.approvals = approvals
        self.definition = Tool(
            name=f"rtorrent.{action}",
            description={
                "list": "Lista torrents y progreso",
                "pause": "Detiene un torrent",
                "resume": "Inicia un torrent",
            }[action],
            risk_level=RiskLevel.READ if action == "list" else RiskLevel.WRITE,
            requires_approval=action != "list",
        )

    async def invoke(self, invocation: ToolInvocation) -> ToolResult:
        params = invocation.input
        if self.action != "list":
            if not invocation.approval_id:
                raise PermissionError
            approval = self.approvals.get(invocation.approval_id)
            if (
                approval.agent_name != "rtorrent"
                or approval.status != ApprovalStatus.APPROVED
                or approval.tool_name != self.definition.name
                or params != approval.parameters
                or not HASH.fullmatch(str(params["hash"]))
                or params["revision"] != connection()[3]
            ):
                raise PermissionError
        try:
            if self.action == "list":
                rows = await rpc("d.multicall2", "", "main", *FIELDS)
                content = summarize(rows, str(params.get("query", "")).casefold())
            else:
                await rpc(METHODS[self.action], str(params["hash"]))
                content = "rTorrent aceptó la orden. Consulta «torrents» para ver el estado."
        except TorrentError:
            raise
        except Exception:
            # XML-RPC faults and transport exceptions can contain private server data.
            raise TorrentError(
                "No pude verificar la operación en rTorrent. Revisa la conexión y el estado."
            ) from None
        return ToolResult(invocation_id=invocation.id, output={"content": content})
