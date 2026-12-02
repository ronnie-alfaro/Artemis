import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from app.application.rust_bridge import RustBridge
from app.domain.chart_reply import CHART_CAPABILITY, ChartReply
from app.domain.skills import USGS_CAPABILITY
from app.domain.whatsapp import WhatsAppSettings
from app.infrastructure.chart_renderer import render_chart
from app.infrastructure.whatsapp_http import HttpWhatsAppClient

SPEC = {
    "title": "Actividad por día en $US",
    "labels": ["Lunes", "Martes", "Miércoles"],
    "series": [
        {"label": "Norte", "values": [3, 5, 2]},
        {"label": "Sur", "values": [1, 4, 8]},
    ],
    "y_label": "Eventos",
    "caption": "Datos ficticios de prueba.",
}


@pytest.mark.parametrize("kind", ["bar", "line"])
def test_chart_renders_readable_png(kind):
    chart = ChartReply(kind=kind, **SPEC)
    with Image.open(BytesIO(render_chart(chart))) as image:
        assert image.format == "PNG"
        assert image.size == (1080, 720)
        image.verify()


@pytest.mark.parametrize("values", [[1, 2], [1, 2, float("nan")], [1, "sin dato", 3]])
def test_chart_rejects_invalid_series(values):
    with pytest.raises(ValidationError):
        ChartReply(kind="bar", **{**SPEC, "series": [{"label": "Datos", "values": values}]})


@pytest.mark.asyncio
async def test_generated_chart_uploads_bytes_directly_to_whatsapp():
    chart = ChartReply(kind="bar", **SPEC)
    calls = []

    def provider(request):
        calls.append(request)
        return httpx.Response(200, json={"id": "upload"})

    settings = WhatsAppSettings(token="test", agent_name="artemis")
    async with httpx.AsyncClient(
        base_url=settings.base_url, transport=httpx.MockTransport(provider),
    ) as http:
        await HttpWhatsAppClient(settings, client=http).send_image("recipient", chart)

    upload, send = calls
    assert upload.url.path == "/agent/v1/media"
    assert b'filename="image.png"' in upload.content
    assert b"\x89PNG\r\n\x1a\n" in upload.content
    assert json.loads(send.content)["image"] == {"id": "upload", "caption": chart.caption}


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [CHART_CAPABILITY, ""])
async def test_skill_results_feed_chart_in_the_same_whatsapp_turn(reply):
    chart = ChartReply(kind="line", **SPEC)
    observation = "• M 3 · Lunes\n• M 5 · Martes\n• M 2 · Miércoles"
    runtime = SimpleNamespace(
        recipient_for_conversation=AsyncMock(return_value="recipient"),
        capabilities=AsyncMock(return_value=[USGS_CAPABILITY]),
        send_image_notification=AsyncMock(),
    )
    store = SimpleNamespace(
        finish=AsyncMock(),
        checkpoint=AsyncMock(return_value=True),
        history=AsyncMock(return_value=[{"message": "Haz un gráfico dual de sismos"}]),
        claim_delivery=AsyncMock(),
        delivery_progress=AsyncMock(),
    )
    handle = AsyncMock(return_value=SimpleNamespace(
        message=SimpleNamespace(content=observation),
    ))
    bridge = RustBridge(
        store, "http://bridge", {}, handle, lambda *_: [],
        runtime_for=lambda *_: runtime,
    )
    row = {
        "id": uuid4(), "channel": "whatsapp", "bot": "artemis", "conversation": uuid4(),
        "provider": "codex",
        "decision": json.dumps({
            "capability": USGS_CAPABILITY, "command": "sismos", "reply": reply,
        }),
    }
    payload = {
        "skills": [{"capability": USGS_CAPABILITY}], "image_context": "",
        "text": "dame solo el de la magnitud entonces",
    }
    observations = []
    try:
        await bridge._skill(row, payload, observations)
        store.checkpoint.assert_awaited_with(row, "model", observations=[
            {"capability": USGS_CAPABILITY, "result": observation},
        ])
        store.finish.assert_not_awaited()

        row["decision"] = json.dumps({
            "capability": CHART_CAPABILITY, "command": chart.model_dump_json(), "reply": "",
        })
        await bridge._skill(row, payload, observations)
        store.finish.assert_awaited_once_with(row, chart.caption, "codex", image=chart)

        outbox = {**row, "image": chart.model_dump_json(), "reply": chart.caption}
        store.claim_delivery.return_value = outbox
        assert await bridge.deliver()
        runtime.send_image_notification.assert_awaited_once_with("recipient", chart)
        store.delivery_progress.assert_awaited_once_with(outbox, 1, True)
    finally:
        await bridge.client.aclose()
