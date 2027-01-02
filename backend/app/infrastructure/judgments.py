"""PostgreSQL is authoritative. Vector hits only influence the order of scoped candidates."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from app.domain.judgments import assess, current_position
from app.domain.models import utcnow


def unpack(row: Any, now: datetime) -> dict[str, Any]:
    events = json.loads(row["events"])
    return dict(id=str(row["id"]), topic=row["topic"], scope=row["scope"],
                events=events, **assess(events, now))


class Judgments:
    def __init__(self, pool: Any):
        self.pool = pool

    async def candidates(self, agent: UUID, scope: str, hits: list[str], *,
                         audit: bool = False, focus: str = "") -> list[dict[str, Any]]:
        rows = await self.pool.fetch("""
            SELECT * FROM agent_judgments
            WHERE agent_id=$1 AND scope=$2 AND ($3 OR status NOT IN ('Retirado','Propuesta'))
            ORDER BY CASE
              WHEN $4='cambios' AND (events @> '[{"event":"corrección"}]'
                                   OR status='Retirado') THEN 0
              WHEN $4='dudas' AND events @> '[{"event":"contradicción"}]' THEN 0
              WHEN $4='seguimiento' AND (status='Consolidado' OR reviews <> '[]') THEN 0
              WHEN $4='propuestas' AND status='Propuesta' THEN 0
              ELSE 1 END,
              array_position($5::text[],id::text) NULLS LAST,
              updated_at DESC, id LIMIT 5
        """, agent, scope, audit, focus, hits)
        now = utcnow()
        return [unpack(row, now) for row in rows]

    async def positions(self, agent: UUID, scope: str, ids: list[str]) -> dict[str, str]:
        # Never present an obsolete vector hit as an opinion that is still held.
        rows = await self.pool.fetch("""
            SELECT id,topic,status,events FROM agent_judgments
            WHERE agent_id=$1 AND scope=$2 AND id::text=ANY($3::text[])
        """, agent, scope, ids)
        result = {}
        for row in rows:
            statement = current_position(json.loads(row["events"]))
            if row["status"] == "Retirado":
                statement = "Postura retirada. No utilizar como criterio vigente."
            result[str(row["id"])] = f"{row['topic']} ({row['status']}): {statement}"
        return result

    async def summary(self, agent: UUID) -> dict[str, int]:
        row = await self.pool.fetchrow("""
            SELECT count(*) AS total,
                count(*) FILTER (WHERE status='En revisión') AS disputed,
                count(*) FILTER (WHERE status='Consolidado') AS consolidated,
                count(*) FILTER (WHERE events @> '[{"event":"corrección"}]') AS corrected,
                count(*) FILTER (WHERE status='Propuesta') AS proposals
            FROM agent_judgments WHERE agent_id=$1
        """, agent)
        return dict(row)

    async def page(self, agent: UUID, offset: int, status: str, search: str,
                   kind: str) -> dict[str, Any]:
        rows = await self.pool.fetch("""
            SELECT *, count(*) OVER() AS total FROM agent_judgments
            WHERE agent_id=$1 AND ($2='' OR status=$2)
              AND ($3='' OR strpos(lower(topic),lower($3))>0)
              AND ($4::text='' OR events @> jsonb_build_array(jsonb_build_object('event',$4)))
            ORDER BY updated_at DESC,id LIMIT 10 OFFSET $5
        """, agent, status, search.strip(), kind, offset)
        now = utcnow()
        return dict(items=[unpack(row, now) for row in rows],
                    total=rows[0]["total"] if rows else 0)

    async def refresh(self, owner: UUID) -> int:
        """Materialize elapsed checkpoints without a model call or an identity revision."""
        now = utcnow()
        rows = await self.pool.fetch("""
            SELECT j.* FROM agent_judgments j JOIN artemis_agents a ON j.agent_id=a.id
            JOIN agent_identity i ON i.agent_id=j.agent_id
            WHERE a.owner_id=$1 AND j.due <= $2 AND (i.config->>'enabled')::bool
            ORDER BY j.due LIMIT 100
        """, owner, now)
        for row in rows:
            state = assess(json.loads(row["events"]), now)
            await self.pool.execute("""
                UPDATE agent_judgments SET status=$2, reviews=$3, due=$4
                WHERE id=$1 AND updated_at=$5 AND due=$6
            """, row["id"], state["status"], json.dumps(state["reviews"]), state["due"],
                row["updated_at"], row["due"])
        return len(rows)


async def append_event(connection: Any, agent: UUID, thread: dict[str, Any]) -> None:
    """Called under the same identity version lock as the trait update."""
    events = thread["events"]
    event = events[-1]
    at = datetime.fromisoformat(event["at"])
    state = assess(events, at)
    key = UUID(thread["id"])
    if len(events) == 1:
        await connection.execute("""
            INSERT INTO agent_judgments(
                id,agent_id,scope,topic,events,status,reviews,due,updated_at)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)
        """, key, agent, thread["scope"], thread["topic"], json.dumps(events),
            state["status"], json.dumps(state["reviews"]), state["due"], at)
    else:
        changed = await connection.fetchval("""
            UPDATE agent_judgments SET events=events || $4::jsonb, status=$5, reviews=$6,
                due=$7, updated_at=$8
            WHERE id=$1 AND agent_id=$2 AND scope=$3 AND events -> -1 ->> 'id' = $9
            RETURNING true
        """, key, agent, thread["scope"], json.dumps([event]), state["status"],
            json.dumps(state["reviews"]), state["due"], at, events[-2]["id"])
        if not changed:
            raise ValueError("La posición de referencia ha cambiado")
