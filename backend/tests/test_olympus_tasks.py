from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.olympus import install_olympus
from app.api.operator_auth import COOKIE
from app.application.antigravity import AntigravityJob, AntigravityQueue
from app.application.codex import CodexQueue


def test_olympus_task_routes_require_admin_session_and_scope_results_to_owner(tmp_path):
    owner, pending, missing = uuid4(), uuid4(), uuid4()
    queue = AntigravityQueue(str(tmp_path))
    job = AntigravityJob(
        id=uuid4(), conversation_id=uuid4(), channel="telegram", agent_name="primary",
        created_at=datetime.now(UTC).timestamp(), prompt="Revisa el servicio",
        status="failed", answer="Salida del trabajador. token=secret123456", delivered=True,
    )
    queue.save(job)
    (tmp_path / f"{uuid4()}.json").write_text("{invalid")

    async def exists(sql, identifier, *_):
        return identifier == (pending if "artemis_pending_users" in sql else owner)

    async def identity(cookie):
        return {"role": "admin"} if cookie == "session" else None

    app = FastAPI()
    app.state.operator_auth = SimpleNamespace(
        pool=SimpleNamespace(fetchval=exists, fetch=AsyncMock(return_value=[])), identity=identity,
    )
    app.state.orchestrator = SimpleNamespace(codex_queue=CodexQueue(), antigravity_queue=queue)
    install_olympus(app)
    with TestClient(app) as client:
        path = f"/api/v1/olympus/users/{owner}/tasks"
        detail = f"/antigravity/{job.id}"
        assert client.get(path, headers={"Authorization": "Bearer api-token"}).status_code == 403
        assert client.get(path + detail).status_code == 403

        client.cookies.set(COOKIE, "session")
        assert client.get(f"/api/v1/olympus/users/{missing}/tasks").status_code == 404
        pending_path = f"/api/v1/olympus/users/{pending}/tasks"
        assert client.get(pending_path).json()["groups"] == []
        assert client.get(pending_path + detail).status_code == 404
        assert client.get(path, params={"prefix": "*"}).status_code == 422

        snapshot = client.get(path).json()
        assert snapshot["incomplete"] == ["antigravity"]
        filtered = client.get(path, params={"prefix": str(job.id)[:8]}).json()
        agy = next(group for group in filtered["groups"] if group["source"] == "antigravity")
        assert agy["totals"] == {"error": 1}
        assert agy["tasks"][0]["id"] == str(job.id)
        assert "result" not in agy["tasks"][0]
        reply = client.get(path + detail)
        assert reply.headers["cache-control"] == "no-store"
        assert "secret123456" not in reply.text
        assert reply.json()["log_reference"] == f"workspaces/{job.id}.stderr"
        assert reply.json()["delivered"] is True
