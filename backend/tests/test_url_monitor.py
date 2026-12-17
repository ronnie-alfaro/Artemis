from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.agents.monitor import MonitorAgent
from app.application import url_monitor
from app.application.url_monitor import Monitor, probe
from app.domain.models import AgentRequest, Channel, IncomingMessage
from app.domain.skills import MONITOR_CAPABILITY

URL = "https://example.org/test"


@pytest.mark.parametrize("hours", [0, -1, 1.5, True, "1"])
def test_frequency(hours):
    with pytest.raises(ValidationError):
        Monitor(url=URL, hours=hours)


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, "bien", None), (200, "Hay ERROR", "Se encontró «error»"),
    (503, "", "HTTP 503"), (0, "", "Sin respuesta"),
])
async def test_probe(monkeypatch, status, body, expected):
    async def send(request):
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == "example.org"
        if not status:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(status, text=body)

    monkeypatch.setattr(url_monitor, "public_address",
                        AsyncMock(return_value=("example.org", "93.184.216.34")))
    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        assert await probe(Monitor(url=URL, hours=1, word="error"), client) == expected


@pytest.mark.asyncio
async def test_private_redirect():
    async def send(request):
        assert request.url.host == "1.1.1.1"
        return httpx.Response(302, headers={"location": "https://127.0.0.1/private"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        with pytest.raises(ValueError):
            await probe(Monitor(url="https://1.1.1.1", hours=1), client)


@pytest.mark.asyncio
async def test_chat_scope_and_dispatch(monkeypatch):
    pool = AsyncMock()
    service = Mock()
    service.storage.return_value.pool = pool
    agent = MonitorAgent(service)
    allowed = [MONITOR_CAPABILITY, "rtorrent.downloads"]
    config = Monitor(url=URL, hours=2, action={
        "capability": "rtorrent.downloads", "command": "torrents",
    })
    request = AgentRequest(execution_id=uuid4(), node_id="test", message=IncomingMessage(
        channel=Channel(name="telegram", agent_name="bot", allowed_capabilities=allowed),
        conversation_id=uuid4(), content=config.model_dump_json(),
    ))
    monkeypatch.setattr("app.agents.monitor.public_address", AsyncMock())
    assert "cada 2 h" in await agent.command(request)
    args = pool.execute.await_args.args
    row = dict(zip(("channel", "agent", "conversation", "id", "config", "hours"),
                   args[1:], strict=True), due="next")
    chat = AsyncMock()
    chat.capabilities.return_value = allowed
    check = AsyncMock(return_value=None)
    monkeypatch.setattr("app.agents.monitor.probe", check)
    await agent.check(chat, row)
    chat.deliver.assert_not_awaited()
    chat.execute.assert_not_awaited()
    check.return_value = "Sin respuesta"
    chat.execute.return_value = "resultado"
    await agent.check(chat, row)
    chat.execute.assert_awaited_once()
    assert "resultado" in chat.deliver.await_args.args[1]
    chat.capabilities.return_value = []
    await agent.check(chat, row)
    assert check.await_count == 2
    chat.execute.assert_awaited_once()
    request.message.content = f"cancelar monitor {row['id']}"
    assert "cancelado" in await agent.command(request)
    assert pool.fetchval.await_args.args[1:] == args[1:5]
