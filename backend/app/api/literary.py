from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from app.application.literary import LiteraryWorkshop

router = APIRouter(prefix="/api/v1/substack")


@router.get("")
async def status(request: Request) -> dict[str, object]:
    workshop: LiteraryWorkshop = request.app.state.literary_workshop
    return {
        "connection": "unconfigured",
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
