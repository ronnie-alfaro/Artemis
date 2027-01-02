from __future__ import annotations

import json
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from app.domain.identity import PILLARS, Identity, Record
from app.domain.models import utcnow
from app.infrastructure.agent_directory import PostgresAgentDirectory
from app.infrastructure.judgments import Judgments, append_event


class Edit(Record):
    version: int = Field(ge=1)
    action: Literal["save", "restore", "approve", "reject"]
    config: Identity | None = None
    target: int | None = None
    event: str | None = None


class Identities:
    def __init__(self, directory: PostgresAgentDirectory):
        self.directory = directory
        self.pool = directory._connection_pool
        self.judgments = Judgments(self.pool)

    async def get(self, agent: UUID) -> Any:
        row = await self.pool.fetchrow("SELECT * FROM agent_identity WHERE agent_id=$1", agent)
        if not row:
            profile = await self.directory.persona_for(self.directory.key(agent))
            seed = Identity.seed(profile.persona).model_dump_json()
            row = await self.pool.fetchrow("""
                INSERT INTO agent_identity(agent_id, config, initial) VALUES($1,$2,$2)
                ON CONFLICT(agent_id) DO UPDATE SET agent_id=excluded.agent_id RETURNING *
            """, agent, seed)
        return row

    async def view(self, agent: UUID) -> dict[str, Any]:
        row = await self.get(agent)
        config = Identity.model_validate_json(row["config"])
        profile = await self.directory.persona_for(self.directory.key(agent))
        initial = Identity.model_validate_json(row["initial"])
        return dict(
            judgments=await self.judgments.summary(agent), changes=config.changes(initial),
            pillars={k: list(v) for k, v in PILLARS.items()}, version=row["version"],
            config=config, portrait=config.portrait(), seed=Identity.seed(profile.persona),
            initial=initial.model_dump(), journal=json.loads(row["journal"]),
            history=[{k: v for k, v in item.items() if k != "config"}
                     for item in json.loads(row["history"])],
        )

    async def edit(self, agent: UUID, edit: Edit) -> None:
        row = await self.get(agent)
        config = Identity.model_validate_json(row["config"])
        journal = json.loads(row["journal"])
        reason = "Configuración manual"
        if edit.action == "save" and edit.config:
            config = edit.config
            for event in journal:
                if event.get("pending"):
                    event["pending"] = False
                    event["result"] = "Superada por configuración manual"
        elif edit.action == "restore":
            history = json.loads(row["history"])
            item = next((h for h in history if h["version"] == edit.target), None)
            if not item:
                raise HTTPException(409, "Versión no disponible")
            config = Identity.model_validate(item["config"])
            reason = f"Restaurada versión {edit.target}"
            for event in journal:
                event["pending"] = False
        elif edit.action in ("approve", "reject"):
            event = next((e for e in journal if e["id"] == edit.event and e["pending"]), None)
            if not event:
                raise HTTPException(409, "La propuesta ya no está pendiente")
            trait = config.traits[event["trait"]]
            if edit.action == "approve" and trait.mode == "supervisada":
                trait.value = trait.adjusted(event["direction"])
                reason = f"Cambio aprobado · {event['trait']}"
            else:
                reason = "Cambio descartado"
            event.update(pending=False, result=reason)
        else:
            raise HTTPException(422, "Operación incompleta")
        if row["version"] != edit.version or not await self.commit(
            row, config, journal, {} if edit.action in ("save", "restore")
            else json.loads(row["signals"]), reason,
        ):
            raise HTTPException(409, "La identidad cambió. Recarga antes de editar.")

    async def commit(self, row: Any, config: Identity, journal: list[Any],
                     signals: dict[str, int], reason: str,
                     judgment: dict[str, Any] | None = None) -> bool:
        history = json.loads(row["history"])
        history.insert(0, dict(version=row["version"], config=json.loads(row["config"]),
                               reason=reason, at=utcnow().isoformat()))
        sql = """
            UPDATE agent_identity SET version=version+1, config=$3, history=$4,
                journal=$5, signals=$6, pending=CASE WHEN $7 THEN pending ELSE NULL END
            WHERE agent_id=$1 AND version=$2 RETURNING true
        """
        async with self.pool.acquire() as connection, connection.transaction():
            changed = await connection.fetchval(
                sql, row["agent_id"], row["version"], config.model_dump_json(),
                json.dumps(history[:30]), json.dumps(journal[:40]), json.dumps(signals),
                config.enabled and bool(config.daily),
            )
            if changed and judgment:
                await append_event(connection, row["agent_id"], judgment)
            return bool(changed)
