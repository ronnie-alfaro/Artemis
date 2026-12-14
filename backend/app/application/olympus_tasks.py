"""Read-only operational view of queues owned by the installation administrator."""
from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

import asyncpg

from app.application.antigravity import AntigravityQueue
from app.application.codex import CodexQueue
from app.application.context_builder import redact
from app.application.rust_bridge import BASIC, UNCERTAIN

Source = Literal["codex", "antigravity", "conversation", "reminders"]
PAGE_SIZE = 50

BRIDGE_ROWS = """
    SELECT t.id, t.channel, t.bot AS agent, t.conversation AS conversation_id,
        t.created_at, t.phase AS state, t.provider, (o.delivered_at IS NOT NULL) AS delivered,
        CASE WHEN t.phase <> 'done' THEN 'pending'
             WHEN t.reply = $3 OR right(t.reply, char_length($4)) = $4 THEN 'error'
             ELSE 'completed' END AS category,
        t.payload->>'text' AS request, t.reply AS result
    FROM bridge_turns t LEFT JOIN bridge_outbox o ON t.id = o.turn_id
    WHERE ($1::uuid IS NULL OR t.id = $1) AND ($2 = '' OR t.id::text LIKE $2 || '%')
"""

REMINDER_ROWS = """
    SELECT id, scope->>'channel' AS channel, scope->>'agent' AS agent,
        scope->>'conversation' AS conversation_id, created_at, updated_at,
        next_check_at, status AS state, last_error AS error,
        CASE WHEN last_error IS NOT NULL OR action_result LIKE 'La ejecución quedó sin verificar.%'
             THEN 'error'
             WHEN status IN ('completed', 'cancelled') THEN 'completed'
             ELSE 'pending' END AS category,
        message AS request, action_result AS result,
        jsonb_strip_nulls(jsonb_build_object(
            'kind', trigger->'kind', 'at', trigger->'at', 'tool_name', trigger->'tool_name',
            'job_id', trigger->'job_id', 'skill', trigger->'skill', 'status', trigger->'status',
            'interval_seconds', trigger->'interval_seconds'
        )) AS trigger, action
    FROM reminders
    WHERE ($1::uuid IS NULL OR id = $1) AND ($2 = '' OR id::text LIKE $2 || '%')
"""


def worker_tasks(
    queue: CodexQueue | AntigravityQueue, source: Source, prefix: str, identifier: UUID | None,
) -> tuple[list[dict[str, Any]], bool]:
    if queue.directory is None:
        return [], False
    files = [queue.path(identifier)] if identifier else queue.directory.glob(f"{prefix}*.json")
    tasks = []
    incomplete = False
    for path in files:
        try:
            job = queue.load(UUID(path.stem))
            if job is None:
                continue
            created = datetime.fromtimestamp(job.created_at, UTC).isoformat()
            updated = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
        except (OSError, ValueError, OverflowError):
            incomplete = True
            continue
        status = job.status
        tasks.append({
            "source": source, "id": str(job.id), "channel": job.channel,
            "agent": getattr(job, "agent_name", None), "conversation_id": str(job.conversation_id),
            "created_at": created,
            "updated_at": updated,
            "state": status, "mode": job.mode, "delivered": job.delivered,
            "category": {"completed": "completed", "failed": "error"}.get(status, "pending"),
            "request": job.prompt, "result": job.answer,
            "log_reference": (
                f"workspaces/{job.id}.{'log' if source == 'codex' else 'stderr'}"
                if status == "failed" else None
            ),
        })
    tasks.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    return tasks, incomplete


def task_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        key: item.get(key) for key in (
            "id", "source", "category", "state", "channel", "agent", "created_at",
        )
    } | {"request": redact(item.get("request") or "")[:180]}


def task_detail(item: dict[str, Any]) -> dict[str, Any]:
    for key in ("trigger", "action"):
        if isinstance(item.get(key), str):
            item[key] = json.loads(item[key])
    result: dict[str, Any] = redact({
        key: value.isoformat() if isinstance(value, datetime)
        else str(value) if isinstance(value, UUID) else value
        for key, value in item.items() if key != "total"
    })
    return result


class OlympusTasks:
    def __init__(
        self, pool: asyncpg.Pool, codex: CodexQueue, antigravity: AntigravityQueue,
    ) -> None:
        self.pool = pool
        self.queues: dict[Source, CodexQueue | AntigravityQueue] = {
            "codex": codex, "antigravity": antigravity,
        }

    async def database_tasks(
        self, source: Source, prefix: str, identifier: UUID | None = None,
    ) -> list[dict[str, Any]]:
        query = BRIDGE_ROWS if source == "conversation" else REMINDER_ROWS
        args: tuple[Any, ...] = (identifier, prefix)
        if source == "conversation":
            args += (UNCERTAIN, BASIC)
        if identifier is None:
            # The inner query is selected from the fixed module templates above.
            page_parameter = str(len(args) + 1)
            args += (PAGE_SIZE,)
            query = "".join((
                "WITH rows AS (", query, """), ranked AS (
                    SELECT id, channel, agent, created_at, state, category,
                        left(request, 2048) AS request,
                        count(*) OVER (PARTITION BY category) AS total,
                        row_number() OVER (
                            PARTITION BY category ORDER BY created_at DESC, id DESC
                        ) AS position
                    FROM rows
                )
                SELECT * FROM ranked WHERE position <= $""", page_parameter,
                " ORDER BY created_at DESC, id DESC",
            ))
        return [{"source": source, **dict(row)} for row in await self.pool.fetch(query, *args)]

    async def snapshot(self, prefix: str) -> dict[str, Any]:
        codex, agy, conversation, reminders = await asyncio.gather(
            asyncio.to_thread(worker_tasks, self.queues["codex"], "codex", prefix, None),
            asyncio.to_thread(
                worker_tasks, self.queues["antigravity"], "antigravity", prefix, None,
            ),
            self.database_tasks("conversation", prefix),
            self.database_tasks("reminders", prefix),
        )
        groups = []
        incomplete = []
        for source, (items, skipped) in zip(("codex", "antigravity"), (codex, agy), strict=True):
            totals = Counter(item["category"] for item in items)
            visible: Counter[str] = Counter()
            summaries = []
            for item in items:
                category = item["category"]
                if visible[category] < PAGE_SIZE:
                    summaries.append(task_summary(item))
                    visible[category] += 1
            groups.append({"source": source, "totals": totals, "tasks": summaries})
            if skipped:
                incomplete.append(source)
        for source, items in (("conversation", conversation), ("reminders", reminders)):
            groups.append({
                "source": source, "totals": {item["category"]: item["total"] for item in items},
                "tasks": [task_summary(task_detail(item)) for item in items],
            })
        return {"groups": groups, "incomplete": incomplete, "limit": PAGE_SIZE}

    async def detail(self, source: Source, identifier: UUID) -> dict[str, Any] | None:
        if source in self.queues:
            items, _ = await asyncio.to_thread(
                worker_tasks, self.queues[source], source, "", identifier,
            )
        else:
            items = await self.database_tasks(source, "", identifier)
        if not items:
            return None
        item = items[0]
        if source == "conversation":
            attempts = await self.pool.fetch("""
                SELECT provider, created_at, values->>'status' AS status,
                    values->>'latency_ms' AS latency_ms
                FROM bridge_context_metrics WHERE turn_id=$1 ORDER BY id DESC LIMIT 25
            """, identifier)
            item["attempts"] = [
                {**dict(row), "created_at": row["created_at"].isoformat()} for row in attempts
            ]
        return task_detail(item)
