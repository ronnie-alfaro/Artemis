"""Local editorial projects and immutable revisions."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

import asyncpg
from pydantic import Field

from app.domain.tool_calling import Arguments


class Manuscript(Arguments):
    title: str = Field(min_length=1, max_length=200)
    premise: str = Field(default="", max_length=4000)
    genre: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=12000)
    references: list[Annotated[str, Field(max_length=2000)]] = Field(
        default_factory=list, max_length=30,
    )
    draft: str = Field(default="", max_length=120000)
    state: Literal["idea", "drafting", "revision", "ready", "abandoned"] = "idea"
    substack_post_id: str | None = Field(default=None, max_length=200)


class ProjectQuery(Arguments):
    project_id: UUID | None = Field(default=None, strict=False)
    revision: int | None = Field(default=None, ge=1)


class SaveManuscript(Manuscript):
    project_id: UUID | None = Field(default=None, strict=False)
    expected_revision: int = Field(default=0, ge=0)


class RevisionConflict(Exception):
    pass


class LiteraryWorkshop:
    def __init__(self) -> None:
        self.pool: asyncpg.Pool | None = None

    async def start(self, pool: asyncpg.Pool) -> None:
        await pool.execute("""
            CREATE TABLE IF NOT EXISTS literary_revisions (
                project_id UUID NOT NULL,
                revision INTEGER NOT NULL,
                saved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                manuscript JSONB NOT NULL,
                PRIMARY KEY (project_id, revision)
            )
        """)
        await pool.execute("""
            CREATE TABLE IF NOT EXISTS substack_discussions (
                fingerprint TEXT PRIMARY KEY,
                operation TEXT NOT NULL,
                state TEXT NOT NULL,
                remote_id BIGINT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        self.pool = pool

    async def query(
        self, project_id: UUID | None = None, revision: int | None = None,
    ) -> list[dict[str, object]]:
        if self.pool is None:
            raise RuntimeError("El taller literario requiere PostgreSQL.")
        if revision is not None:
            if project_id is None:
                raise ValueError("Indica el proyecto al consultar una revisión concreta.")
            rows = await self.pool.fetch("""
                SELECT project_id, revision, saved_at, manuscript::text AS document
                FROM literary_revisions WHERE project_id = $1 AND revision = $2
            """, project_id, revision)
        elif project_id is not None:
            rows = await self.pool.fetch("""
                SELECT project_id, revision, saved_at,
                       CASE WHEN revision = max(revision) OVER () THEN manuscript
                            ELSE manuscript - 'draft' - 'notes' - 'references' END
                       ::text AS document
                FROM literary_revisions WHERE project_id = $1
                ORDER BY revision DESC LIMIT 20
            """, project_id)
        else:
            rows = await self.pool.fetch("""
                SELECT project_id, revision, saved_at,
                       (manuscript - 'draft' - 'notes' - 'references')::text AS document
                FROM (
                    SELECT DISTINCT ON (project_id) *
                    FROM literary_revisions ORDER BY project_id, revision DESC
                ) latest ORDER BY saved_at DESC, project_id LIMIT 50
            """)
        return [{
            "project_id": str(row["project_id"]),
            "revision": row["revision"],
            "saved_at": row["saved_at"].isoformat(),
            **Manuscript.model_validate_json(row["document"]).model_dump(
                exclude_unset=True,
            ),
        } for row in rows]

    async def save(self, change: SaveManuscript) -> dict[str, object]:
        if self.pool is None:
            raise RuntimeError("El taller literario requiere PostgreSQL.")
        if (change.project_id is None) != (change.expected_revision == 0):
            raise RevisionConflict("Indica el proyecto y su revisión actual para modificarlo.")
        project_id = change.project_id or uuid4()
        revision = change.expected_revision + 1
        document = change.model_dump_json(exclude={"project_id", "expected_revision"})
        saved = await self.pool.fetchval("""
            INSERT INTO literary_revisions (project_id, revision, manuscript)
            SELECT $1, $2, $3::jsonb
            WHERE $2 = 1 OR EXISTS (
                SELECT 1 FROM literary_revisions WHERE project_id = $1 AND revision = $2 - 1
            )
            ON CONFLICT DO NOTHING
            RETURNING revision
        """, project_id, revision, document)
        if saved is None:
            raise RevisionConflict("La revisión cambió. Consulta el proyecto antes de guardarlo.")
        return {"project_id": str(project_id), "revision": saved}
