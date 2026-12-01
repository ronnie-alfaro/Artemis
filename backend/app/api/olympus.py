"""Administration for the installation and its pending account directory."""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.operator_auth import COOKIE, auth_response, get_store, session_identity
from app.application.olympus_tasks import PAGE_SIZE, OlympusTasks, Source
from app.infrastructure.operator_auth import SESSION_SECONDS, USERNAME, OperatorAuth, token_hash


class PendingUser(BaseModel):
    username: str = Field(pattern=r"^[a-z][a-z0-9_-]{2,31}$", max_length=32)


class PendingStatus(BaseModel):
    status: Literal["pending", "suspended"]


async def administrator(request: Request, *, recent: bool = False) -> OperatorAuth:
    store = get_store(request)
    if store is None:
        raise HTTPException(404)
    identity = await session_identity(request, store)
    if not identity or identity["role"] != "admin":
        raise HTTPException(403, "Olympus requiere una sesión de administrador.")
    if recent and not await store.pool.fetchval(
        """SELECT EXISTS (SELECT 1 FROM artemis_user_sessions
           WHERE token_hash = $1 AND expires_at > now() + $2 * interval '1 second')""",
        token_hash(request.cookies[COOKIE]), float(SESSION_SECONDS - 600),
    ):
        raise HTTPException(403, "Vuelve a iniciar sesión para confirmar esta operación.")
    return store


def install_olympus(app: FastAPI) -> None:
    async def user_tasks(request: Request, user_id: UUID) -> OlympusTasks | None:
        store = await administrator(request)
        # Legacy queues belong to the installation owner. Pending directory accounts
        # have no execution scope and never inherit that owner's rows.
        if await store.pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM artemis_users "
            "WHERE id=$1 AND username=$2 AND role='admin')",
            user_id, USERNAME,
        ):
            orchestrator = request.app.state.orchestrator
            return OlympusTasks(
                store.pool, orchestrator.codex_queue, orchestrator.antigravity_queue,
            )
        if await store.pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM artemis_pending_users WHERE id=$1)", user_id,
        ):
            return None
        raise HTTPException(404, "Usuario no encontrado.")

    @app.get("/api/v1/olympus/users/{user_id}/tasks")
    async def tasks(
        request: Request, user_id: UUID,
        prefix: str = Query("", pattern=r"^[0-9a-fA-F-]{0,36}$"),
    ) -> JSONResponse:
        viewer = await user_tasks(request, user_id)
        return auth_response(await viewer.snapshot(prefix.lower()) if viewer else {
            "groups": [], "incomplete": [], "limit": PAGE_SIZE,
        })

    @app.get("/api/v1/olympus/users/{user_id}/tasks/{source}/{task_id}")
    async def task(request: Request, user_id: UUID, source: Source, task_id: UUID) -> JSONResponse:
        viewer = await user_tasks(request, user_id)
        item = await viewer.detail(source, task_id) if viewer else None
        if item is None:
            raise HTTPException(404, "Tarea no encontrada para este usuario.")
        return auth_response(item)

    @app.get("/api/v1/olympus/users")
    async def users(request: Request) -> JSONResponse:
        store = await administrator(request)
        users = await store.pool.fetch(
            """SELECT id, username, role, 'active' AS status, NULL::text AS display_name,
                      NULL::text AS email, NULL::text AS country FROM artemis_users
               UNION ALL SELECT id, username, 'user', status, display_name, email, country::text
               FROM artemis_pending_users
               ORDER BY role, username"""
        )
        events = await store.pool.fetch(
            """SELECT actor, subject, action, occurred_at FROM artemis_user_admin_audit
               ORDER BY id DESC LIMIT 20"""
        )
        return auth_response({
            "users": [
                {**dict(row), "id": str(row["id"])} for row in users
            ],
            "events": [
                {**dict(row), "occurred_at": row["occurred_at"].isoformat()} for row in events
            ],
        })

    @app.post("/api/v1/olympus/users")
    async def create_user(request: Request, body: PendingUser) -> JSONResponse:
        store = await administrator(request, recent=True)
        async with store.pool.acquire() as connection, connection.transaction():
            created = await connection.fetchval(
                """INSERT INTO artemis_pending_users (username)
                   SELECT $1 WHERE NOT EXISTS (SELECT 1 FROM artemis_users WHERE username = $1)
                   ON CONFLICT (username) DO NOTHING RETURNING username""", body.username,
            )
            if created is None:
                raise HTTPException(409, "Ese nombre ya está reservado.")
            await connection.execute(
                """INSERT INTO artemis_user_admin_audit (actor, subject, action)
                   VALUES ($1, $2, 'created')""", USERNAME, created,
            )
        return auth_response({"status": "pending"}, 201)

    @app.patch("/api/v1/olympus/users/{user_id}")
    async def update_user(request: Request, user_id: UUID, body: PendingStatus) -> JSONResponse:
        store = await administrator(request, recent=True)
        async with store.pool.acquire() as connection, connection.transaction():
            user = await connection.fetchrow(
                """SELECT username, status FROM artemis_pending_users
                   WHERE id = $1 FOR UPDATE""", user_id,
            )
            if user is None:
                raise HTTPException(404, "Cuenta pendiente no encontrada.")
            if user["status"] != body.status:
                await connection.execute(
                    "UPDATE artemis_pending_users SET status = $2 WHERE id = $1",
                    user_id, body.status,
                )
                await connection.execute(
                    """INSERT INTO artemis_user_admin_audit (actor, subject, action)
                       VALUES ($1, $2, $3)""", USERNAME, user["username"], body.status,
                )
        return auth_response({"status": body.status})

    @app.post("/api/v1/olympus/sessions/revoke-others")
    async def revoke_sessions(request: Request) -> JSONResponse:
        store = await administrator(request, recent=True)
        current = token_hash(request.cookies[COOKIE])
        async with store.pool.acquire() as connection, connection.transaction():
            await connection.execute(
                """DELETE FROM artemis_user_sessions WHERE token_hash <> $1 AND user_id =
                   (SELECT id FROM artemis_users WHERE username = $2)""", current, USERNAME,
            )
            await connection.execute(
                """INSERT INTO artemis_user_admin_audit (actor, subject, action)
                   VALUES ($1, $1, 'sessions_revoked')""", USERNAME,
            )
        return auth_response({"status": "revoked"})
