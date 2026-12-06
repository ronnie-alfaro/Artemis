"""Verify the owner and reserve each external write before contacting Substack."""

import hashlib

import asyncpg
import httpx

from app.infrastructure.substack_http import (
    Discussion,
    send_discussion,
    verify_substack_session,
)


async def submit_discussion(
    pool: asyncpg.Pool,
    configuration: str,
    action: Discussion,
    *,
    require_live_verification: bool = False,
) -> dict[str, object]:
    if not configuration:
        return {"state": "unconfigured"}
    operation = type(action).__name__
    if require_live_verification and not await pool.fetchval("""
        SELECT EXISTS (
            SELECT 1 FROM substack_discussions WHERE operation=$1 AND state='sent'
        )
    """, operation):
        return {"state": "requires_live_verification"}
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        state, handle = await verify_substack_session(client, configuration)
        if state != "verified" or handle is None:
            return {"state": state}
        fingerprint = hashlib.sha256(
            f"{handle.casefold()}:{action.model_dump_json()}".encode(),
        ).hexdigest()
        async with pool.acquire() as connection, connection.transaction():
            await connection.execute("SELECT pg_advisory_xact_lock(715692014)")
            previous = await connection.fetchrow(
                "SELECT state, remote_id FROM substack_discussions WHERE fingerprint=$1",
                fingerprint,
            )
            if previous:
                return {
                    "state": "duplicate",
                    "previous_state": previous["state"],
                    "remote_id": previous["remote_id"],
                }
            limited = await connection.fetchval("""
                SELECT count(*) >= 5
                       OR coalesce(max(created_at) > now() - interval '1 minute', false)
                FROM substack_discussions WHERE created_at > now() - interval '1 day'
            """)
            if limited:
                return {"state": "local_limit"}
            await connection.execute("""
                INSERT INTO substack_discussions (fingerprint, operation, state)
                VALUES ($1, $2, 'pending')
            """, fingerprint, operation)
        outcome, remote_id = await send_discussion(client, configuration, action)
        await pool.execute("""
            UPDATE substack_discussions SET state=$2, remote_id=$3 WHERE fingerprint=$1
        """, fingerprint, outcome, remote_id)
        return {"state": outcome, "remote_id": remote_id}
