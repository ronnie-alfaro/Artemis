import secrets
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

from app.application.literary import LiteraryWorkshop
from app.application.substack import submit_discussion
from app.infrastructure.buffer_http import BUFFER_API_KEY, verify_buffer_channel
from app.infrastructure.service_secrets import protected_service_secret, service_secret
from app.infrastructure.substack_http import (
    SESSION_SECRET,
    ArticleComment,
    CommentReply,
    Discussion,
    NoteReply,
    verify_substack_session,
)

router = APIRouter(prefix="/api/v1/substack")


@router.get("")
async def status(request: Request) -> dict[str, object]:
    workshop: LiteraryWorkshop = request.app.state.literary_workshop
    return {
        "connection": "configured" if protected_service_secret(SESSION_SECRET) else "unconfigured",
        "workshop_available": workshop.pool is not None,
        "projects": await workshop.query() if workshop.pool is not None else [],
    }


@router.get("/projects/{project_id}")
async def project(
    request: Request, project_id: UUID, revision: int | None = Query(default=None, ge=1),
) -> list[dict[str, object]]:
    workshop: LiteraryWorkshop = request.app.state.literary_workshop
    if workshop.pool is None:
        raise HTTPException(503, "El taller literario requiere PostgreSQL.")
    revisions = await workshop.query(project_id, revision)
    if not revisions:
        raise HTTPException(404, "Proyecto literario no encontrado.")
    return revisions


def require_admin(request: Request) -> None:
    identity = getattr(request.state, "user", {})
    token = service_secret("ARTEMIS_ADMIN_TOKEN").strip()
    if identity.get("role") != "admin" and not (
        token and secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode(),
        )
    ):
        raise HTTPException(403, "Se requiere acceso de administrador.")


@router.post("/verify")
async def verify(request: Request) -> dict[str, str | None]:
    require_admin(request)
    session = protected_service_secret(SESSION_SECRET)
    if not session:
        return {"state": "unconfigured", "handle": None}
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        state, handle = await verify_substack_session(client, session)
    return {"state": state, "handle": handle}


async def submit(request: Request, action: Discussion) -> dict[str, object]:
    require_admin(request)
    workshop: LiteraryWorkshop = request.app.state.literary_workshop
    if workshop.pool is None:
        raise HTTPException(503, "No se puede registrar la operación en PostgreSQL.")
    return await submit_discussion(workshop.pool, protected_service_secret(SESSION_SECRET), action)


@router.post("/comments")
async def comment(request: Request, action: ArticleComment) -> dict[str, object]:
    return await submit(request, action)


@router.post("/comment-replies")
async def reply_to_comment(request: Request, action: CommentReply) -> dict[str, object]:
    return await submit(request, action)


@router.post("/note-replies")
async def reply_to_note(request: Request, action: NoteReply) -> dict[str, object]:
    return await submit(request, action)


@router.post("/buffer/verify")
async def verify_buffer(request: Request) -> dict[str, str]:
    require_admin(request)
    key = protected_service_secret(BUFFER_API_KEY)
    if not key:
        return {"state": "unconfigured"}
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        return await verify_buffer_channel(client, key, "yosoyartemisa", "578443704")
