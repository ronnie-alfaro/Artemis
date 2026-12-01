import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from app.application.rust_bridge import RustBridge
from app.domain.image_reply import IMAGE_REPLY_CAPABILITY, ImageReply
from app.domain.whatsapp import WhatsAppSettings
from app.infrastructure.whatsapp_http import HttpWhatsAppClient, WhatsAppTransportError

SOURCE = "https://upload.wikimedia.org/example.png"


@pytest.mark.parametrize("url", [
    "http://upload.wikimedia.org/x",
    "https://upload.wikimedia.org@127.0.0.1/x",
    "https://upload.wikimedia.org:8443/x",
    "https://upload.wikimedia.org.example.com/x",
])
def test_image_source_must_be_trusted(url):
    with pytest.raises(ValidationError):
        ImageReply(url=url)


@pytest.mark.asyncio
@pytest.mark.parametrize("public_response", ["image", "html", "redirect"])
async def test_uploads_valid_photos_and_sends_a_native_image(monkeypatch, public_response):
    image = ImageReply(url=SOURCE, caption="Una foto")
    buffer = BytesIO()
    Image.new("RGB", (2, 2)).save(buffer, format="PNG")
    provider_requests = []

    def provider(request):
        provider_requests.append(request)
        return httpx.Response(200, json={"id": "media-id"})

    def source(request):
        assert str(request.url) == SOURCE
        assert "authorization" not in request.headers
        assert request.headers["user-agent"].startswith("ArtemisWhatsApp/")
        if public_response == "redirect":
            return httpx.Response(302, headers={"Location": "https://localhost/image"})
        content = buffer.getvalue() if public_response == "image" else b"<html>"
        return httpx.Response(200, content=content)

    async_client = httpx.AsyncClient
    async with async_client(
        base_url="https://api.whatsapp.com/agent/v1",
        transport=httpx.MockTransport(provider),
    ) as client:
        monkeypatch.setattr(
            httpx, "AsyncClient",
            lambda **kwargs: async_client(transport=httpx.MockTransport(source), **kwargs),
        )
        settings = WhatsAppSettings(token="test", agent_name="artemis")
        whatsapp = HttpWhatsAppClient(settings, client=client)
        if public_response != "image":
            with pytest.raises(WhatsAppTransportError):
                await whatsapp.send_image("recipient", image)
            assert not provider_requests
            return
        await whatsapp.send_image("recipient", image)

    upload, send = provider_requests
    assert upload.url.path == "/agent/v1/media"
    assert b'filename="image.png"' in upload.content
    assert b"image/png" in upload.content
    assert buffer.getvalue() in upload.content
    assert send.url.path == "/agent/v1/messages"
    assert json.loads(send.content) == {
        "messaging_product": "whatsapp", "to": "recipient", "type": "image",
        "image": {"id": "media-id", "caption": "Una foto"},
    }


@pytest.mark.asyncio
async def test_whatsapp_meta_skill_queues_photo_and_delivers_it():
    image = ImageReply(url=SOURCE, caption="Una foto")
    runtime = SimpleNamespace(
        recipient_for_conversation=AsyncMock(return_value="recipient"),
        capabilities=AsyncMock(return_value=[]),
        send_image_notification=AsyncMock(),
        send_notification=AsyncMock(),
    )
    row = {
        "channel": "whatsapp", "bot": "artemis", "conversation": "conversation",
        "provider": "codex",
        "decision": json.dumps({
            "capability": IMAGE_REPLY_CAPABILITY, "command": image.model_dump_json(),
        }),
    }
    outbox = {**row, "image": image.model_dump_json(), "reply": image.caption}
    store = SimpleNamespace(
        finish=AsyncMock(),
        claim_delivery=AsyncMock(return_value=outbox),
        delivery_progress=AsyncMock(),
    )
    bridge = RustBridge(
        store, "http://bridge", {}, AsyncMock(), lambda *_: [],
        runtime_for=lambda *_: runtime,
    )
    try:
        await bridge._skill(row, {"skills": []}, [])
        store.finish.assert_awaited_once_with(row, "Una foto", "codex", image=image)
        assert await bridge.deliver()
        runtime.send_image_notification.assert_awaited_once_with("recipient", image)
        runtime.send_notification.assert_not_awaited()
        store.delivery_progress.assert_awaited_once_with(outbox, 1, True)
    finally:
        await bridge.client.aclose()
