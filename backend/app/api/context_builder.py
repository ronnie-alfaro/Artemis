"""Admin configuration and read-only simulation through the live Rust engine."""
import re
from typing import Any, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from app.api.conversation_bridge import ProviderId, bridge_for, current_bot
from app.api.operator_auth import require_persona_owner
from app.application.context_builder import ContextSource, recall_allowed
from app.application.rust_bridge import INSTRUCTIONS, RustBridge
from app.application.whatsapp import WhatsAppAgentRuntime
from app.domain import introspection
from app.domain.context_builder import ContextSettings
from app.domain.models import Channel, IncomingMessage
from app.domain.skills import MEMORY_CAPABILITY
from app.domain.whatsapp import DEFAULT_PERSONA
from app.infrastructure.service_secrets import service_secret

router = APIRouter(prefix="/api/v1/context-builder", tags=["context-builder"])
AgentChannel = Literal["whatsapp", "telegram"]


def admin(request: Request) -> RustBridge:
    identity = getattr(request.state, "user", None)
    if not service_secret("ARTEMIS_ADMIN_TOKEN").strip() and not (
        identity and identity["role"] == "admin"
    ):
        raise HTTPException(503, "Configura acceso administrativo para administrar el contexto.")
    return bridge_for(request)


def context_source(bridge: RustBridge) -> ContextSource:
    if bridge.context_source is None:
        raise HTTPException(503, "El almacén del Context Builder no está disponible.")
    return bridge.context_source


def active_agent(bridge: RustBridge, channel: AgentChannel) -> tuple[str, WhatsAppAgentRuntime]:
    bot = current_bot(bridge, channel)
    runtime = bridge.controllers[channel].runtime
    if runtime is None:
        raise HTTPException(409, "Inicia el canal para consultar su perfil.")
    return bot, runtime


class Simulation(BaseModel):
    channel: AgentChannel
    provider: ProviderId
    message: str = Field(min_length=1, max_length=10000)
    conversation: UUID | None = None


class RevisionInput(BaseModel):
    revision: int = Field(ge=1)


def check_scope(scope: str, bridge: RustBridge) -> str:
    if scope == "global" or re.fullmatch(r"provider:[a-z][a-z0-9-]{0,31}", scope):
        return scope
    for channel in ("whatsapp", "telegram"):
        connection = bridge.controllers[channel].connection
        if connection and scope == f"agent:{channel}:{connection.agent_name}":
            return scope
    raise HTTPException(422, "Ámbito de configuración inválido.")


@router.get("/settings")
async def settings(request: Request, scope: str = "global") -> dict[str, Any]:
    bridge = admin(request)
    check_scope(scope, bridge)
    store = context_source(bridge).store
    revisions = await store.revisions(scope)
    config = revisions[0]["config"] if revisions else {}
    return {"config": config, "defaults": ContextSettings(), "revisions": revisions,
            "internal_auth_configured": len(bridge.context_token) >= 32,
            "bridge_enabled": await bridge.enabled(),
            "agents": {channel: controller.connection.agent_name
                       for channel, controller in bridge.controllers.items()
                       if controller.connection},
            "providers": await bridge.store.catalog()}


@router.put("/settings")
async def save_settings(
    value: dict[str, Any], request: Request, scope: str = "global",
) -> dict[str, int]:
    bridge = admin(request)
    check_scope(scope, bridge)
    if len(str(value)) > 20000:
        raise HTTPException(422, "Configuración demasiado extensa.")
    try:
        revision = await context_source(bridge).store.save(scope, value)
    except (ValidationError, TypeError, AttributeError, ValueError) as error:
        raise HTTPException(422, "La configuración o sus reservas son incompatibles.") from error
    return {"revision": revision}


@router.post("/settings/restore")
async def restore_settings(
    value: RevisionInput, request: Request, scope: str = "global",
) -> dict[str, int]:
    bridge = admin(request)
    check_scope(scope, bridge)
    store = context_source(bridge).store
    selected = next((item for item in await store.revisions(scope)
                     if item["revision"] == value.revision), None)
    if selected is None:
        raise HTTPException(404, "Revisión no disponible.")
    try:
        revision = await store.save(scope, selected["config"], value.revision)
    except ValidationError as error:
        raise HTTPException(
            422, "La revisión no es compatible con los ajustes actuales.",
        ) from error
    return {"revision": revision}


@router.get("/metrics")
async def metrics(request: Request) -> list[dict[str, Any]]:
    return await context_source(admin(request)).store.metrics()


@router.get("/conversations/{channel}")
async def conversations(channel: AgentChannel, request: Request) -> list[dict[str, Any]]:
    bridge = admin(request)
    bot, _ = active_agent(bridge, channel)
    rows = await bridge.store.pool.fetch("""
        SELECT conversation,max(created_at) AS updated_at FROM bridge_turns
        WHERE channel=$1 AND bot=$2 GROUP BY conversation ORDER BY updated_at DESC LIMIT 50
    """, channel, bot)
    return [dict(row) for row in rows]


@router.post("/simulate")
async def simulate(value: Simulation, request: Request) -> dict[str, Any]:
    require_persona_owner(request)
    bridge = admin(request)
    bot, runtime = active_agent(bridge, value.channel)
    if len(bridge.context_token) < 32:
        raise HTTPException(503, "Configura la conexión autenticada con Rust.")
    if value.provider not in await bridge.store.catalog():
        raise HTTPException(422, "Proveedor no registrado.")
    source = context_source(bridge)
    if value.conversation:
        saved = await source.store.turn(value.channel, bot, value.conversation)
        if not saved:
            raise HTTPException(404, "Conversación no encontrada para este agente.")
        row = {**dict(saved), "ordinal": saved["ordinal"] + 1}
    else:
        row = {"channel": value.channel, "bot": bot, "conversation": UUID(int=0), "ordinal": 0}

    conversation_agent = request.app.state.orchestrator.registry.get("conversation")
    message = IncomingMessage(channel=Channel(name=value.channel),
                              conversation_id=row["conversation"], content=value.message)
    allowed = await runtime.capabilities()
    catalog = await conversation_agent.catalog_for(message, allowed)
    profile = await runtime.persona_profile()
    context = {
        "persona": profile.persona or DEFAULT_PERSONA, "persona_core": profile.core,
        "greeting": await runtime.greeting(),
        "message": value.message, "image_context": "", "skills": catalog, "observations": [],
        "actions_remaining": 4,
    }
    if value.conversation:
        context["approvals"] = [
            {"id": str(item.id), "agent": item.agent_name}
            for item in bridge.pending_approvals(value.conversation)
        ]
    settings = await source.store.effective(f"agent:{value.channel}:{bot}", [value.provider])
    context["allowed"] = allowed
    if bridge.schedule_lookup:
        context["daily"] = await bridge.schedule_lookup(value.channel, bot, row["conversation"])
    if bridge.identity:
        context["identity"] = await bridge.identity.context(
            value.channel, bot, row["conversation"], value.message,
            MEMORY_CAPABILITY in allowed and recall_allowed(settings),
        )
        if introspection.automatic_query(value.message):
            context["assigned_skills"] = [s["capability"] for s in catalog]
            context["skills"] = []
            context["actions_remaining"] = 0
            if not context["identity"]:
                context["identity"] = "Introspección no disponible. No inventes datos de identidad."
        elif context["identity"]:
            catalog.append(introspection.SKILL)
    payload, revision, _ = await source.prepare(row, context, INSTRUCTIONS, settings, persist=False)
    try:
        response = await bridge.request(
            "POST", "/v1/context/preview", timeout=5, context_auth=True,
            payload={"provider": value.provider, "context": payload},
        )
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 422:
            raise HTTPException(422, "El contexto protegido excede el presupuesto.") from error
        raise HTTPException(503, "El bridge no aceptó la simulación.") from error
    except httpx.HTTPError as error:
        raise HTTPException(503, "El bridge no está disponible.") from error
    return {**response.json(), "persona_revision": revision, "runtime_enabled":
            settings[value.provider].enabled}
