"""Move the active Core into PostgreSQL before retiring Chroma's persona collection."""
import asyncio
import re
from collections import defaultdict
from hashlib import sha256
from typing import Any
from uuid import UUID

import asyncpg

from app.domain.whatsapp import DEFAULT_PERSONA
from app.infrastructure.memory_manager import MemoryManager
from app.infrastructure.operator_auth import USERNAME

PERSONA_SCHEMA = """
CREATE TABLE IF NOT EXISTS whatsapp_agent_personas (
    agent_name TEXT PRIMARY KEY,
    persona TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE whatsapp_agent_personas ADD COLUMN IF NOT EXISTS owner_id UUID;
ALTER TABLE whatsapp_agent_personas ADD COLUMN IF NOT EXISTS core TEXT;
ALTER TABLE whatsapp_agent_personas ADD COLUMN IF NOT EXISTS portrait BYTEA;
ALTER TABLE whatsapp_agent_personas
    ADD COLUMN IF NOT EXISTS confirm_memory_changes BOOLEAN NOT NULL DEFAULT TRUE;
DO $$ BEGIN
    ALTER TABLE whatsapp_agent_personas ADD COLUMN display_name TEXT;
    UPDATE whatsapp_agent_personas SET display_name = 'Artemis'
    WHERE persona ~* '^[[:space:][:punct:]]*(eres|soy|tu nombre es)'
                     '[[:space:]]+artemis([^[:alnum:]_]|$)';
EXCEPTION WHEN duplicate_column THEN NULL;
END $$;
"""


def matching_cores(memory: MemoryManager) -> dict[tuple[str, str], str]:
    revisions: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in memory.legacy_personas():
        agent, source_hash = item.get("agent_id"), item.get("source_hash")
        if isinstance(agent, str) and isinstance(source_hash, str):
            revisions[agent, source_hash].append(item)

    result: dict[tuple[str, str], str] = {}
    for key, items in revisions.items():
        cores = [
            item for item in items if item.get("persona_type") == "core"
            and item.get("revision") and item.get("updated_at") and 0 < len(item["text"]) <= 2000
        ]
        if cores:
            active = max(cores, key=lambda item: item["updated_at"])
            if any(
                item.get("persona_type") == "extended"
                and item.get("revision") == active["revision"] for item in items
            ):
                result[key] = active["text"]
    return result


async def migrate_personas(database_url: str, memory: MemoryManager) -> UUID | None:
    dsn = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    connection = await asyncpg.connect(dsn)
    try:
        # Serialize migration and retirement across API processes.
        await connection.execute("SELECT pg_advisory_lock(21754, 1)")
        cores = await asyncio.to_thread(matching_cores, memory)
        async with connection.transaction():
            await connection.execute(PERSONA_SCHEMA)
            owner = None
            if await connection.fetchval("SELECT to_regclass('artemis_users')"):
                await connection.execute("""
                    DO $$ BEGIN
                        ALTER TABLE whatsapp_agent_personas
                            ADD CONSTRAINT whatsapp_agent_personas_owner_fkey
                            FOREIGN KEY (owner_id) REFERENCES artemis_users(id);
                    EXCEPTION WHEN duplicate_object THEN NULL;
                    END $$;
                """)
                owner = await connection.fetchval(
                    "SELECT id FROM artemis_users WHERE username=$1 AND role='admin'", USERNAME,
                )
                if owner is not None:
                    await connection.execute(
                        "UPDATE whatsapp_agent_personas SET owner_id=$1 WHERE owner_id IS NULL",
                        owner,
                    )
            if cores:
                rows = await connection.fetch(
                    "SELECT agent_name, persona FROM whatsapp_agent_personas "
                    "WHERE owner_id IS NOT DISTINCT FROM $1 AND core IS NULL", owner,
                )
                for row in rows:
                    agent = row["agent_name"]
                    scope = agent if agent.startswith("telegram:") else f"whatsapp:{agent}"
                    source_hash = sha256(row["persona"].encode()).hexdigest()
                    if core := cores.get((scope, source_hash)):
                        await connection.execute(
                            "UPDATE whatsapp_agent_personas SET core=$1 "
                            "WHERE agent_name=$2 AND persona=$3 AND core IS NULL "
                            "AND owner_id IS NOT DISTINCT FROM $4",
                            core, agent, row["persona"], owner,
                        )
                # A Core saved against the built-in default may have no PostgreSQL row.
                default_hash = sha256(DEFAULT_PERSONA.encode()).hexdigest()
                for (scope, source_hash), core in cores.items():
                    if source_hash == default_hash and re.fullmatch(
                        r"(?:whatsapp|telegram):[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", scope,
                    ):
                        await connection.execute(
                            "INSERT INTO whatsapp_agent_personas"
                            "(agent_name, persona, owner_id, core) "
                            "VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING",
                            scope.removeprefix("whatsapp:"), DEFAULT_PERSONA, owner, core,
                        )
        await asyncio.to_thread(memory.retire_legacy_personas)
        return owner
    finally:
        await connection.close()
