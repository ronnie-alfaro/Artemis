"""Voice administration and authenticated web conversation delivery."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.application.rust_bridge import RustBridge
from app.domain.models import MAX_MESSAGE_LENGTH
from app.domain.whatsapp import DEFAULT_PERSONA
from app.infrastructure.piper_tts import AudioFormat, VoiceBusy, VoiceOptions, engine

router = APIRouter(prefix="/api/v1/speech", tags=["speech"])
logger = logging.getLogger(__name__)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    format: AudioFormat = "ogg"


class WebTurn(BaseModel):
    id: UUID
    conversation_id: UUID
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)


@router.get("/status")
def status() -> dict[str, object]:
    return engine.get_status()


@router.put("/configuration")
def configure(options: VoiceOptions) -> dict[str, object]:
    try:
        engine.reload_voice(options)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError:
        logger.exception("No se pudo guardar la configuración de voz")
        raise HTTPException(503, "No pude guardar la configuración.") from None
    return engine.get_status()


async def audio_response(text: str, audio_format: AudioFormat) -> Response:
    if not text.strip():
        raise HTTPException(422, "El texto no puede estar vacío.")
    try:
        audio = await engine.generate(text, audio_format)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except VoiceBusy as error:
        raise HTTPException(429, str(error)) from error
    except Exception:
        logger.exception("Falló la prueba de voz local")
        raise HTTPException(503, "No pude generar el audio local.") from None
    mime = {"ogg": "audio/ogg", "wav": "audio/wav"}
    return Response(audio, media_type=mime[audio_format], headers={
        "Content-Disposition": f'inline; filename="artemis.{audio_format}"',
        "Cache-Control": "no-store",
    })


@router.post("/synthesize")
async def synthesize(payload: SpeechRequest) -> Response:
    return await audio_response(payload.text, payload.format)


def _web_access(request: Request) -> tuple[RustBridge, str]:
    bridge = getattr(request.app.state, "conversation_bridge", None)
    if not isinstance(bridge, RustBridge):
        raise HTTPException(503, "El puente conversacional no está disponible.")
    identity = getattr(request.state, "user", None)
    return bridge, identity["id"] if identity else "local-operator"


@router.get("/chats")
async def chats(request: Request) -> list[dict[str, object]]:
    bridge, owner = _web_access(request)
    return [dict(row) for row in await bridge.store.web_chats(owner)]


@router.get("/chats/{conversation}")
async def messages(
    request: Request, conversation: UUID, before: int | None = None,
) -> dict[str, object]:
    bridge, owner = _web_access(request)
    rows = await bridge.store.web_messages(owner, conversation, before)
    items = []
    for row in reversed(rows[:50]):
        item = dict(row)
        item["mode"] = engine.options.mode("web", item.pop("voice_mode"))
        items.append(item)
    return {"items": items, "more": len(rows) > 50}


@router.post("/turns", status_code=202)
async def submit_turn(payload: WebTurn, request: Request) -> None:
    bridge, owner = _web_access(request)
    if not await bridge.enabled():
        raise HTTPException(503, "El puente conversacional está deshabilitado.")
    if not payload.content.strip():
        raise HTTPException(422, "Escribe un mensaje para Artemis.")
    directory = getattr(request.app.state, "agent_channels", None)
    controller = directory.defaults["whatsapp"] if directory else None
    runtime = controller.runtime if controller else None
    persona = await runtime.persona_profile() if runtime else None
    await bridge.store.enqueue(payload.id, "web", owner, payload.conversation_id, {
        "text": payload.content, "image_context": "", "greeting": "", "skills": [],
        "approval_ids": [], "persona": persona.persona if persona else DEFAULT_PERSONA,
        "persona_core": persona.core if persona else None,
    })


@router.get("/turns/{turn_id}")
async def get_turn(turn_id: UUID, request: Request) -> dict[str, object]:
    bridge, owner = _web_access(request)
    row = await bridge.store.web_turn(owner, turn_id)
    if row is None:
        raise HTTPException(404, "No encuentro ese mensaje.")
    if row["phase"] != "done":
        return {"pending": True}
    return {
        "pending": False, "text": row["reply"],
        "mode": engine.options.mode("web", row["voice_mode"]),
        "autoplay": engine.options.autoplay,
    }


@router.post("/turns/{turn_id}/audio")
async def web_audio(turn_id: UUID, request: Request) -> Response:
    bridge, owner = _web_access(request)
    row = await bridge.store.web_turn(owner, turn_id)
    if (row is None or row["phase"] != "done"
            or engine.options.mode("web", row["voice_mode"]) == "text"):
        raise HTTPException(404, "No encuentro audio para ese mensaje.")
    # WAV has native playback support in browsers that do not support Ogg.
    return await audio_response(row["reply"], "wav")
