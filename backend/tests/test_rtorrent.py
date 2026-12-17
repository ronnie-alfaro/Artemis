import asyncio
import json
import xmlrpc.client
from uuid import uuid4

import httpx
import pytest

from app.api.main import build_orchestrator
from app.domain.models import Channel, IncomingMessage
from app.infrastructure import service_secrets

DIGEST = "AB" * 20


@pytest.fixture
def server(monkeypatch):
    calls = []
    monkeypatch.setitem(
        service_secrets._values,
        "ARTEMIS_RTORRENT",
        json.dumps(["https://example.invalid/RPC2", "operator", "dummy-password", "revision"]),
    )

    async def send(self, request, **kwargs):
        assert request.url.path == "/RPC2"
        assert request.headers["authorization"].startswith("Basic ")
        params, method = xmlrpc.client.loads(request.content)
        calls.append((method, params))
        result = [[DIGEST, "Ubuntu", 1, 0, 25, 100]] if method == "d.multicall2" else 0
        return httpx.Response(
            200, request=request, content=xmlrpc.client.dumps((result,), methodresponse=True)
        )

    monkeypatch.setattr(httpx.AsyncClient, "_send_single_request", send)
    return calls


def chat(app, conversation, text):
    return asyncio.run(
        app.handle(
            IncomingMessage(
                conversation_id=conversation,
                channel=Channel(
                    name="whatsapp", allowed_capabilities=["assistant.status", "rtorrent.downloads"]
                ),
                content=text,
            )
        )
    ).message.content


@pytest.mark.parametrize(("verb", "method"), [("pausa", "d.stop"), ("reanuda", "d.start")])
def test_flow(server, verb, method):
    app, cid = build_orchestrator(), uuid4()
    result = chat(app, cid, "torrents ubuntu")
    assert "25.0%" in result and DIGEST in result and "descargando" in result
    assert server[0][0] == "d.multicall2"
    assert "confirmo torrent" in chat(app, cid, f"{verb} torrent {DIGEST}")
    chat(app, uuid4(), "confirmo torrent")
    assert len(server) == 1
    assert "aceptó" in chat(app, cid, "confirmo torrent")
    chat(app, cid, "confirmo torrent")
    assert server[1:] == [(method, (DIGEST,))]


def test_cancel_and_rotation(server, monkeypatch):
    app, cid = build_orchestrator(), uuid4()
    chat(app, cid, f"pausa torrent {DIGEST}")
    assert "cancelada" in chat(app, cid, "cancelar torrent")
    chat(app, cid, "confirmo torrent")
    chat(app, cid, f"reanuda torrent {DIGEST}")
    monkeypatch.setitem(
        service_secrets._values,
        "ARTEMIS_RTORRENT",
        json.dumps(["https://example.invalid/RPC2", "new", "dummy-password", "changed"]),
    )
    chat(app, cid, "confirmo torrent")
    assert not server


def test_fault(server, monkeypatch, caplog):
    async def fault(self, request, **kwargs):
        return httpx.Response(
            200,
            request=request,
            content=xmlrpc.client.dumps(xmlrpc.client.Fault(1, "dummy-password")),
        )

    monkeypatch.setattr(httpx.AsyncClient, "_send_single_request", fault)
    result = chat(build_orchestrator(), uuid4(), "torrents")
    assert "No pude" in result
    assert "dummy-password" not in result + caplog.text


def test_missing_configuration(monkeypatch):
    monkeypatch.delitem(service_secrets._values, "ARTEMIS_RTORRENT", raising=False)
    monkeypatch.setenv("ARTEMIS_RTORRENT", "ignored")
    assert "Falta configurar" in chat(build_orchestrator(), uuid4(), "torrents")
