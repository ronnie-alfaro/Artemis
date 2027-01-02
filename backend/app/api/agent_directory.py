from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

import asyncpg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr, StringConstraints

from app.api.operator_auth import require_persona_owner
from app.application.agent_channels import AgentChannels
from app.application.autonomy import Autonomy, Schedule
from app.application.persona_portrait import MAX_UPLOAD_BYTES, normalize_portrait
from app.domain.channels import ChannelConnection, Provider
from app.domain.whatsapp import AgentPersona, PersonaUpdate
from app.infrastructure.agent_directory import PostgresAgentDirectory
from app.infrastructure.identity import Edit, Identities


class CreateAgent(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class AgentSkills(BaseModel):
    capabilities: list[str] = Field(max_length=100)


class ChannelAssignment(BaseModel):
    connection_name: str = Field(min_length=1, max_length=64)


class ChannelCredentials(BaseModel):
    token: SecretStr
    allowed_user_ids: list[int] = Field(default_factory=list)


def install_agent_directory(app: FastAPI, available_capabilities: Callable[[], list[str]]) -> None:
    def directory(request: Request) -> PostgresAgentDirectory:
        require_persona_owner(request)
        store: PostgresAgentDirectory | None = getattr(request.app.state, "agent_directory", None)
        if store is None:
            raise HTTPException(503, "El directorio de agentes no está disponible.")
        return store

    async def owned(request: Request, agent_id: UUID) -> PostgresAgentDirectory:
        store = directory(request)
        if not await store.owns(agent_id):
            raise HTTPException(404, "Agente no encontrado.")
        return store

    async def persona_response(store: PostgresAgentDirectory, agent_id: UUID) -> AgentPersona:
        profile = await store.persona_for(store.key(agent_id))
        return AgentPersona(
            agent_name=str(agent_id), persona=profile.persona, display_name=profile.display_name,
            confirm_memory_changes=profile.confirm_memory_changes,
        )

    @app.get("/api/v1/agent-directory")
    async def list_agents(request: Request) -> dict[str, Any]:
        store = directory(request)
        connections = []
        registry: AgentChannels = request.app.state.agent_channels
        for controller in registry.controllers():
            provider = controller.provider
            connection = controller.connection
            if connection:
                identifier = await store.resolve(provider, connection.agent_name)
                connections.append({
                    "provider": provider, "connection_name": connection.agent_name,
                    "agent_id": str(identifier), "enabled": connection.enabled,
                    "running": controller.status().running,
                })
        return {"agents": await store.list_agents(), "connections": connections,
                "available_capabilities": available_capabilities()}

    @app.post("/api/v1/agent-directory", status_code=201)
    async def create_agent(request: Request, payload: CreateAgent) -> dict[str, Any]:
        identifier = await directory(request).create(payload.name)
        return {"id": str(identifier), "name": payload.name}

    @app.delete("/api/v1/agent-directory/{agent_id}", status_code=204)
    async def delete_agent(request: Request, agent_id: UUID) -> Response:
        store = directory(request)
        try:
            deleted = await store.delete(agent_id)
        except asyncpg.ForeignKeyViolationError as error:
            raise HTTPException(
                409, "Reasigna los canales a otro agente antes de eliminarlo.",
            ) from error
        if not deleted:
            raise HTTPException(404, "Agente no encontrado.")
        return Response(status_code=204)

    @app.get("/api/v1/agent-directory/{agent_id}/autonomy")
    async def autonomy(request: Request, agent_id: UUID) -> dict[str, Any]:
        await owned(request, agent_id)
        service: Autonomy = request.app.state.autonomy
        row = await service.pool.fetchrow("""
            SELECT daily,conversation,due,status,reviews::text FROM agent_autonomy WHERE agent_id=$1
        """, agent_id)
        data: dict[str, Any] = dict(row) if row else {"daily": 0}
        data["reviews"] = json.loads(data.get("reviews", "[]"))
        return {"targets": await service.targets(agent_id), **data}

    @app.put("/api/v1/agent-directory/{agent_id}/autonomy")
    async def update_autonomy(
        request: Request, agent_id: UUID, payload: Schedule,
    ) -> dict[str, Any]:
        await owned(request, agent_id)
        service: Autonomy = request.app.state.autonomy
        await service.configure(agent_id, payload)
        return await autonomy(request, agent_id)

    @app.get("/api/v1/agent-directory/{agent_id}/skills", response_model=AgentSkills)
    async def skills(request: Request, agent_id: UUID) -> AgentSkills:
        store = await owned(request, agent_id)
        return AgentSkills(capabilities=await store.capabilities_for(store.key(agent_id)))

    @app.put("/api/v1/agent-directory/{agent_id}/skills", response_model=AgentSkills)
    async def update_skills(request: Request, agent_id: UUID, payload: AgentSkills) -> AgentSkills:
        store = await owned(request, agent_id)
        key = store.key(agent_id)
        previous = await store.capabilities_for(key)
        requested = set(payload.capabilities)
        if requested - set(available_capabilities()) - set(previous):
            raise HTTPException(422, "Hay habilidades que no están disponibles para este usuario.")
        await store.set_capabilities(key, sorted(requested))
        return AgentSkills(capabilities=await store.capabilities_for(key))

    @app.put("/api/v1/agent-directory/{agent_id}/channels/{provider}", status_code=204)
    async def assign_channel(
        request: Request, agent_id: UUID, provider: Provider, payload: ChannelAssignment,
    ) -> Response:
        store = await owned(request, agent_id)
        registry: AgentChannels = request.app.state.agent_channels
        controller = registry.find(provider, payload.connection_name)
        if controller is None:
            raise HTTPException(409, "La conexión cambió. Actualiza el directorio.")
        await store.resolve(provider, payload.connection_name)
        try:
            await store.assign(provider, payload.connection_name, agent_id)
        except asyncpg.ForeignKeyViolationError as error:
            raise HTTPException(404, "Agente no encontrado.") from error
        return Response(status_code=204)

    @app.post("/api/v1/agent-directory/{agent_id}/channels/{provider}", status_code=201)
    async def create_channel(
        request: Request, agent_id: UUID, provider: Provider, payload: ChannelCredentials,
    ) -> dict[str, Any]:
        await owned(request, agent_id)
        registry: AgentChannels = request.app.state.agent_channels
        settings = ChannelConnection(token=payload.token, allowed_user_ids=payload.allowed_user_ids)
        try:
            controller = await registry.create(agent_id, provider, settings)
        except asyncpg.ForeignKeyViolationError as error:
            raise HTTPException(404, "Agente no encontrado.") from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, "No se pudo activar o guardar la conexión cifrada.") from error
        return {"provider": provider, "connection_name": settings.agent_name,
                "agent_id": str(agent_id), "enabled": settings.enabled,
                "running": controller.status().running}

    @app.get("/api/v1/agent-directory/{agent_id}/identity")
    async def identity(request: Request, agent_id: UUID) -> dict[str, Any]:
        return await Identities(await owned(request, agent_id)).view(agent_id)

    @app.get("/api/v1/agent-directory/{agent_id}/identity/judgments")
    async def judgments(
        request: Request, agent_id: UUID, offset: Annotated[int, Query(ge=0)] = 0,
        status: Annotated[str, Query(max_length=40)] = "",
        search: Annotated[str, Query(max_length=90)] = "",
        kind: Annotated[str, Query(max_length=30)] = "",
    ) -> dict[str, Any]:
        store = Identities(await owned(request, agent_id))
        return await store.judgments.page(agent_id, offset, status, search, kind)

    @app.put("/api/v1/agent-directory/{agent_id}/identity")
    async def update_identity(request: Request, agent_id: UUID, payload: Edit) -> dict[str, Any]:
        identities = Identities(await owned(request, agent_id))
        await identities.edit(agent_id, payload)
        return await identities.view(agent_id)

    @app.get("/api/v1/agent-directory/{agent_id}/persona", response_model=AgentPersona)
    async def get_persona(request: Request, agent_id: UUID) -> AgentPersona:
        return await persona_response(await owned(request, agent_id), agent_id)

    @app.put("/api/v1/agent-directory/{agent_id}/persona", response_model=AgentPersona)
    async def update_persona(
        request: Request, agent_id: UUID, payload: PersonaUpdate,
    ) -> AgentPersona:
        store = await owned(request, agent_id)
        if not payload.persona.strip():
            raise HTTPException(422, "La PERSONA no puede estar vacía.")
        await store.set_persona(
            store.key(agent_id), payload.persona.strip(),
            payload.display_name, payload.confirm_memory_changes,
        )
        return await persona_response(store, agent_id)

    @app.get("/api/v1/agent-directory/{agent_id}/persona/portrait")
    async def get_portrait(request: Request, agent_id: UUID) -> Response:
        store = await owned(request, agent_id)
        portrait = await store.portrait_for(store.key(agent_id))
        if not portrait:
            raise HTTPException(404, "El agente no tiene un retrato personalizado.")
        return Response(portrait, media_type="image/webp")

    @app.put("/api/v1/agent-directory/{agent_id}/persona/portrait")
    async def upload_portrait(request: Request, agent_id: UUID) -> Response:
        store = await owned(request, agent_id)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "La imagen debe pesar como máximo 5 MB.")
            data.extend(chunk)
        try:
            portrait = await asyncio.to_thread(normalize_portrait, bytes(data))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if not await store.set_portrait(store.key(agent_id), portrait):
            raise HTTPException(409, "No se pudo guardar el retrato.")
        return Response(portrait, media_type="image/webp")
