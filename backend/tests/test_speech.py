import asyncio
import io
import json
import os
import shutil
import threading
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import speech
from app.application.rust_bridge import RustBridge
from app.domain.whatsapp import WhatsAppSettings
from app.infrastructure.piper_tts import (
    PiperTTS,
    VoiceBusy,
    VoiceOptions,
    prepare_text,
    voice_reply,
)
from app.infrastructure.whatsapp_http import HttpWhatsAppClient


class TestVoice:
    __test__ = False
    config = SimpleNamespace(sample_rate=22050)

    def synthesize(self, text, syn_config):
        assert text == "Hola. Soy Artemis."
        assert syn_config.length_scale == 0.95
        for _ in range(2):
            yield SimpleNamespace(audio_int16_bytes=b"\x10\x00" * 2205)


def make_engine(tmp_path, monkeypatch):
    model = tmp_path / "test.onnx"
    model.touch()
    model.with_suffix(".onnx.json").write_text("{}")
    engine = PiperTTS(str(model), tmp_path / "options.json")
    monkeypatch.setattr(engine, "_load", lambda _: TestVoice())
    return engine


def test_options_clean_text_and_inference(tmp_path, monkeypatch):
    engine = make_engine(tmp_path, monkeypatch)
    text = "**Hola.**\nSoy Artemis."
    assert prepare_text(text) == "Hola. Soy Artemis."
    assert prepare_text("Hoy: 8 kg, p. ej. [ver](https://site.invalid). 😀") == (
        "Hoy: 8 kilogramos, por ejemplo ver."
    )
    assert "Bloque de código" in prepare_text("Ejemplo\n```py\nprint(1)\n```")
    data = engine.synthesize(text, "wav")
    with wave.open(io.BytesIO(data)) as audio:
        assert audio.getnframes() == 8820
        assert audio.getnchannels() == 1
    assert engine.metrics["audio_seconds"] == 0.4
    config = engine.options.model_copy(update={"enabled": False})
    engine.reload_voice(config)
    assert json.loads(engine.settings_path.read_text())["enabled"] is False
    assert PiperTTS(str(engine.override), engine.settings_path).options == config
    with pytest.raises(RuntimeError, match="deshabilitado"):
        engine.synthesize(text)


def test_voice_intent_does_not_change_reply_or_read_embedded_markers():
    assert voice_reply("Hola, soy Artemis.") == ("Hola, soy Artemis.", "text")
    assert voice_reply("[ARTEMIS_VOICE]\nHola, soy Artemis.") == ("Hola, soy Artemis.", "voice")
    assert voice_reply("[ARTEMIS_VOICE_AND_TEXT]\nHola.") == ("Hola.", "both")
    assert voice_reply("Viste [ARTEMIS_VOICE]\nHola.")[1] == "text"
    assert VoiceOptions(whatsapp=False).mode("whatsapp", "voice") == "text"
    assert VoiceOptions(response_mode="always").mode("telegram", "text") == "text"


def test_speech_status_generation_and_validation(tmp_path, monkeypatch):
    engine = make_engine(tmp_path, monkeypatch)
    monkeypatch.setattr(speech, "engine", engine)
    app = FastAPI()
    app.include_router(speech.router)
    with TestClient(app) as client:
        status = client.get("/api/v1/speech/status").json()
        assert status["configured"] and status["voices"] == ["test"]
        assert client.post("/api/v1/speech/synthesize", json={"text": " "}).status_code == 422
        response = client.post("/api/v1/speech/synthesize",
                               json={"text": "Hola. Soy Artemis.", "format": "wav"})
        assert response.status_code == 200
        assert response.content.startswith(b"RIFF")
        assert response.headers["cache-control"] == "no-store"
        options = status["options"]
        invalid = client.put("/api/v1/speech/configuration", json={**options, "pitch": 99})
        assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_bounded_concurrency_and_timeout(tmp_path, monkeypatch):
    engine = make_engine(tmp_path, monkeypatch)
    started, release = threading.Event(), threading.Event()

    def synthesize(*args, **kwargs):
        started.set()
        assert release.wait(4)
        return b"audio"

    monkeypatch.setattr(engine, "synthesize", synthesize)
    engine.options = engine.options.model_copy(update={"timeout_seconds": 0.1})
    pending = asyncio.create_task(engine.generate("Hola"))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        with pytest.raises(TimeoutError):
            await pending
        with pytest.raises(VoiceBusy):
            await engine.generate("Segunda solicitud")
    finally:
        release.set()


@pytest.mark.asyncio
async def test_whatsapp_audio_uses_existing_transport_and_recipient():
    requests = []

    def provider(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.url.path.endswith("/media"):
            assert b"audio/ogg" in request.content
            return httpx.Response(200, json={"id": "fixture"})
        assert json.loads(request.content) == {
            "messaging_product": "whatsapp", "to": "origin", "type": "audio",
            "audio": {"id": "fixture"},
        }
        return httpx.Response(200, json={"messages": [{"id": "sent"}]})

    settings = WhatsAppSettings(agent_name="test", token="test-token")
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider),
                                 base_url=settings.base_url,
                                 headers={"Authorization": "Bearer test-token"}) as client:
        await HttpWhatsAppClient(settings, client).send_voice_attachment("origin", b"audio")
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_voice_outbox_sends_in_origin_and_does_not_replay():
    conversation, turn = uuid4(), uuid4()
    row = {"channel": "whatsapp", "bot": "test", "conversation": conversation,
           "reply": "Hola.", "voice_mode": "voice", "next_chunk": 0, "turn_id": turn}
    store = SimpleNamespace(claim_delivery=AsyncMock(return_value=row),
                            reserve_voice_delivery=AsyncMock(return_value=True),
                            record_voice_delivery=AsyncMock(return_value=True),
                            delivery_progress=AsyncMock())
    runtime = SimpleNamespace(recipient_for_conversation=AsyncMock(return_value="origin"),
                              send_notification=AsyncMock(), send_voice_reply=AsyncMock())
    bridge = RustBridge(store, "http://localhost", {}, AsyncMock(), lambda *_: [],
                        runtime_for=lambda *_: runtime)
    try:
        assert await bridge.deliver()
        runtime.send_voice_reply.assert_awaited_once_with("origin", "Hola.")
        runtime.send_notification.assert_not_called()
        store.record_voice_delivery.assert_awaited_once_with(row, voice_only=True)
        # If a previous send crashed after reserving, only the text fallback can run.
        row["voice_delivery"] = "attempted"
        assert await bridge.deliver()
        runtime.send_voice_reply.assert_awaited_once()
        runtime.send_notification.assert_awaited_once()
        assert "Hola." in runtime.send_notification.await_args.args[1]
    finally:
        await bridge.client.aclose()


def test_daniela_real_cpu_inference():
    path = os.getenv("ARTEMIS_TEST_DANIELA")
    if not path or not shutil.which("ffmpeg"):
        pytest.skip("requires the Daniela model and FFmpeg")
    model = Path(path)
    assert model.name == "es_AR-daniela-high.onnx"
    assert json.loads(model.with_suffix(".onnx.json").read_text())["language"]["code"] == "es_AR"
    engine = PiperTTS(path)
    engine.initialize()
    loaded = engine._voice
    text = "Hola, soy Artemis. Esta es mi voz en castellano."
    assert b"OpusHead" in engine.synthesize(text, "ogg")[:80]
    assert engine._voice is loaded
    assert engine.get_status()["loaded"]
    assert 0.5 < engine.metrics["audio_seconds"] < 15


@pytest.mark.asyncio
async def test_web_model_keeps_personality_and_history(monkeypatch):
    store: Any = SimpleNamespace(
        providers=AsyncMock(return_value=["codex"]),
        history=AsyncMock(return_value=[{"message": "Cuéntame algo", "reply": "Hola."}]),
        finish=AsyncMock(),
    )
    bridge = RustBridge(store, "http://localhost", {}, AsyncMock(), lambda *_: [])
    from app.application.rust_bridge import Decision, Outcome

    async def decide(request):
        assert "[ARTEMIS_VOICE]" in request["prompt"]
        assert "Irreverente y clara" in request["prompt"]
        assert "Cuéntame algo" in request["prompt"]
        assert "Quiero escucharte decir eso" in request["prompt"]
        return Outcome(provider="codex", decision=Decision(
            capability="", command="", reply="[ARTEMIS_VOICE]\nHola.",
        ))

    monkeypatch.setattr(bridge, "_decide", decide)
    row = {"channel": "web", "bot": "owner", "conversation": uuid4(), "provider": None}
    try:
        await bridge._model(row, {
            "text": "Quiero escucharte decir eso", "persona": "Irreverente y clara",
            "skills": [], "greeting": "", "image_context": "", "approval_ids": [],
        }, [])
        store.finish.assert_awaited_once_with(row, "Hola.", "codex", voice_mode="voice",
                                                   context_results=[])
    finally:
        await bridge.client.aclose()


@pytest.mark.asyncio
async def test_web_turns_with_postgres_and_account_isolation(tmp_path, monkeypatch):
    dsn = os.getenv("ARTEMIS_BRIDGE_TEST_DSN")
    if not dsn:
        pytest.skip("requires test PostgreSQL")
    from app.application.rust_bridge import Decision, Outcome
    from app.infrastructure.conversation_bridge import BridgeStore

    store = BridgeStore(dsn)
    await store.start()
    bridge = RustBridge(store, "http://localhost", {}, AsyncMock(), lambda *_: [],
                        initially_enabled=True)
    app = FastAPI()
    app.state.conversation_bridge = bridge
    app.include_router(speech.router)
    turn, conversation, owner, other = uuid4(), uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(speech, "engine", make_engine(tmp_path, monkeypatch))

    @app.middleware("http")
    async def identity(request, call_next):
        # Supply the identity that would normally be resolved by the session middleware.
        request.state.user = {"id": request.headers["x-account"]}
        return await call_next(request)

    decide = AsyncMock(return_value=Outcome(provider="codex", decision=Decision(
        reply="[ARTEMIS_VOICE]\nHola. Soy Artemis.", capability="", command="",
    )))
    monkeypatch.setattr(bridge, "_decide", decide)
    try:
        # The test database is isolated from operational configuration.
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                     headers={"x-account": str(owner)}) as client:
            created = await client.post("/api/v1/speech/turns", json={
                "id": str(turn), "conversation_id": str(conversation),
                "content": "Respóndeme con tu voz",
            })
            assert created.status_code == 202
            assert (await client.get(f"/api/v1/speech/turns/{turn}")).json()["pending"]
            assert await bridge.process_turn()
            assert (await client.get(f"/api/v1/speech/turns/{turn}")).json() == {
                "pending": False, "text": "Hola. Soy Artemis.", "mode": "voice", "autoplay": False,
            }
            assert (await client.post(f"/api/v1/speech/turns/{turn}/audio")).content.startswith(
                b"RIFF"
            )
            for path, method in (("", "GET"), ("/audio", "POST")):
                response = await client.request(method, f"/api/v1/speech/turns/{turn}{path}",
                                                headers={"x-account": str(other)})
                assert response.status_code == 404
            next_id = uuid4()
            await store.enqueue(next_id, "web", str(owner), conversation, {
                "text": "¿Qué dijiste?", "persona": "Artemis", "greeting": "",
                "image_context": "", "skills": [], "approval_ids": [],
            })
            assert await bridge.process_turn()
            request = decide.await_args.args[0]
            if request["prompt"]:
                assert '"reply": "Hola. Soy Artemis."' in request["prompt"]
                assert '"reply": "[ARTEMIS_VOICE]' not in request["prompt"]
            else:
                assert request["contexts"]
                for context in request["contexts"].values():
                    assert context["history"][-1]["reply"] == "Hola. Soy Artemis."
            assert not await bridge.deliver()
    finally:
        await store.pool.execute("DELETE FROM bridge_turns WHERE bot=$1", str(owner))
        await bridge.close()
