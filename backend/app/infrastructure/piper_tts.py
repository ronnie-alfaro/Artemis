"""CPU-only Piper synthesis with a shared model and bounded asynchronous admission."""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import resource
import shutil
import subprocess  # nosec B404
import tempfile
import threading
import time
import unicodedata
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from piper import PiperVoice

DEFAULT_VOICE = "es_AR-daniela-high"
VOICE_INSTRUCTIONS = (
    "Si y solo si el mensaje actual pide explícitamente una respuesta hablada, "
    "inicia el campo reply con [ARTEMIS_VOICE] y un salto de línea. Si pide voz y texto, "
    "usa [ARTEMIS_VOICE_AND_TEXT]. Interpreta la intención, incluso si pide leer tu respuesta "
    "anterior. La recepción de una nota de voz por sí sola no pide una respuesta hablada. "
    "Decide el formato independientemente de la personalidad y escribe el contenido normal "
    "de la respuesta. Utiliza estos prefijos exclusivamente en la respuesta final."
)
VOICE_FAILURE = "No pude preparar el audio. Te lo dejo por escrito.\n\n"
logger = logging.getLogger(__name__)
AudioFormat = Literal["ogg", "wav"]
ReplyMode = Literal["text", "voice", "both"]
StoredReplyMode = Literal["text", "voice", "both", "text_only"]


def voice_reply(reply: str) -> tuple[str, ReplyMode]:
    markers: tuple[tuple[str, ReplyMode], ...] = (
        ("[ARTEMIS_VOICE_AND_TEXT]", "both"), ("[ARTEMIS_VOICE]", "voice"),
    )
    for marker, mode in markers:
        first, _, rest = reply.lstrip().partition("\n")
        if first.strip() == marker and rest.strip():
            return rest.strip(), mode
    return reply, "text"


def prepare_text(text: str) -> str:
    text = re.sub(r"(?ms)^[ \t]*```[^\n]*\n.*?(?:^[ \t]*```[^\n]*$|\Z)",
                  "\n. Bloque de código.\n", text)
    text = re.sub(r"!?\[([^\]\n]+)\]\(https?://[^\s)]+\)", r"\1", text)
    text = re.sub(r"https?://[^\s<>]*[^\s<>.,!?;:)]", "enlace", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s+|>\s*|[-*•]\s+)", "", text)
    text = re.sub(r"(?m)^\s*\d+[.)]\s+", "", text)
    text = re.sub(r"\*\*([^*\n]+)\*\*|(?<!\w)\*([^*\n]+)\*(?!\w)",
                  lambda match: match[1] or match[2], text)
    text = re.sub(r"(?<=\d)\s*\*\s*(?=\d)", " por ", text)
    text = text.replace("`", "").replace("~~", "")
    text = re.sub(r"(?<=\w)__(?=\W|$)|(?<!\w)__(?=\w)", "", text)
    units = {"kg": "kilogramos", "km": "kilómetros", "cm": "centímetros",
             "GB": "gigabytes", "MB": "megabytes", "%": "por ciento", "°C": "grados Celsius"}
    text = re.sub(r"(?<=\d)\s*(kg|km|cm|GB|MB|%|°C)(?!\w)",
                  lambda m: " " + units[m[1]], text)
    text = re.sub(r"(?i)\bp\.\s*ej\.", "por ejemplo", text)
    text = re.sub(r"(?i)\betc\.", "etcétera.", text)
    text = re.sub(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", r"\1 del \2 de \3", text)
    # eSpeak handles numbers in Spanish. Remove decorative Unicode pictographs and joiners.
    text = "".join(ch for ch in text
                   if unicodedata.category(ch) not in {"So", "Cf"} and ch != "\ufe0f")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " ".join(line + ("." if line[-1].isalnum() and i < len(lines) - 1 else "")
                    for i, line in enumerate(lines))


class VoiceOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    enabled: bool = True
    voice: str = Field(default=DEFAULT_VOICE, pattern=r"^[A-Za-z0-9_-]{1,80}$")
    length_scale: float = Field(default=0.95, ge=0.5, le=2)
    noise_scale: float = Field(default=0.667, ge=0, le=1.5)
    noise_w: float = Field(default=0.8, ge=0, le=1.5)
    sentence_silence: float = Field(default=0.2, ge=0, le=2)
    volume: float = Field(default=1, ge=0.05, le=2)
    pitch: float = Field(default=0, ge=-6, le=6)
    autoplay: bool = False
    web: bool = True
    whatsapp: bool = True
    response_mode: Literal["on_request", "always"] = "on_request"
    max_chars: int = Field(default=4000, ge=100, le=8000)
    timeout_seconds: int = Field(default=45, ge=5, le=120)

    def mode(self, channel: str, requested: StoredReplyMode) -> ReplyMode:
        if requested == "text_only" or not self.enabled or not ((channel == "web" and self.web) or
                                    (channel == "whatsapp" and self.whatsapp)):
            return "text"
        return "voice" if requested == "text" and self.response_mode == "always" else requested


class VoiceEngine(Protocol):
    def initialize(self) -> None: ...
    def get_available_voices(self) -> list[str]: ...
    def get_status(self) -> dict[str, object]: ...
    def reload_voice(self, options: VoiceOptions) -> None: ...
    def synthesize(self, text: str, audio_format: AudioFormat = "ogg",
                   *, options: VoiceOptions | None = None) -> bytes: ...


class VoiceBusy(RuntimeError):
    pass


class PiperTTS:
    def __init__(self, model: str | None = None, settings_path: Path | None = None) -> None:
        override = model or os.getenv("ARTEMIS_TTS_MODEL")
        self.override = Path(override) if override else None
        self.directory = Path(os.getenv("ARTEMIS_TTS_MODEL_DIR", "/opt/models/piper"))
        self.settings_path = settings_path
        self.options = VoiceOptions(voice=self.override.stem) if self.override else VoiceOptions()
        if settings_path and settings_path.is_file():
            try:
                self.options = VoiceOptions.model_validate_json(settings_path.read_text())
            except (OSError, ValueError):
                logger.warning("No se pudo cargar la configuración de voz")
        self._voice: PiperVoice | None = None
        self._loaded_model: Path | None = None
        self._lock = threading.Lock()
        self._configuration = threading.Lock()
        self._slot = threading.Lock()
        self.metrics: dict[str, float] = {}

    def _model(self, name: str) -> Path:
        if self.override and self.override.stem == name:
            return self.override
        return self.directory / (name + ".onnx")

    @staticmethod
    def _available(model: Path) -> bool:
        return model.is_file() and model.with_suffix(".onnx.json").is_file()

    def get_available_voices(self) -> list[str]:
        models = list(self.directory.glob("*.onnx"))
        if self.override:
            models.append(self.override)
        return sorted({model.stem for model in models if self._available(model)})

    def get_status(self) -> dict[str, object]:
        return {"engine": "piper", "local": True,
                "capability": "voice.synthesize",
                "configured": self._available(self._model(self.options.voice)),
                "loaded": self._loaded_model == self._model(self.options.voice),
                "formats": ["ogg", "wav"], "ffmpeg": bool(shutil.which("ffmpeg")),
                "voices": self.get_available_voices(), "options": self.options,
                "metrics": self.metrics}

    def reload_voice(self, options: VoiceOptions) -> None:
        with self._configuration:
            if options.enabled and options.voice not in self.get_available_voices():
                raise ValueError("Ese modelo de voz no está instalado.")
            if self.settings_path:
                with tempfile.NamedTemporaryFile(mode="w", dir=self.settings_path.parent,
                                                 delete=False) as temporary:
                    path = Path(temporary.name)
                    try:
                        temporary.write(options.model_dump_json())
                        temporary.close()
                        path.replace(self.settings_path)
                    finally:
                        path.unlink(missing_ok=True)
            self.options = options

    def initialize(self) -> None:
        with self._lock:
            self._load(self.options.voice)

    def _load(self, name: str) -> PiperVoice:
        model = self._model(name)
        if not self._available(model):
            raise RuntimeError("Modelo local de Piper no disponible.")
        if self._voice is None or self._loaded_model != model:
            from piper import PiperVoice

            self._voice = PiperVoice.load(model, use_cuda=False)
            self._voice.use_tashkeel = False
            self._loaded_model = model
        return self._voice

    async def generate(self, text: str, audio_format: AudioFormat = "ogg") -> bytes:
        options = self.options
        if len(text) > options.max_chars:
            raise ValueError("El texto supera el límite de voz configurado.")
        if not self._slot.acquire(blocking=False):
            raise VoiceBusy("Estoy usando la voz en otra respuesta.")
        loop = asyncio.get_running_loop()

        def run() -> bytes:
            try:
                return self.synthesize(text, audio_format, options=options)
            finally:
                self._slot.release()

        future = loop.run_in_executor(None, run)
        try:
            return await asyncio.wait_for(asyncio.shield(future), options.timeout_seconds)
        finally:
            if not future.done():
                future.add_done_callback(lambda pending: pending.exception())

    def synthesize(self, text: str, audio_format: AudioFormat = "ogg",
                   *, options: VoiceOptions | None = None) -> bytes:
        options = options or self.options
        if not options.enabled:
            raise RuntimeError("El motor de voz está deshabilitado.")
        if len(text) > options.max_chars:
            raise ValueError("La respuesta supera el límite de voz configurado.")
        text = prepare_text(text)
        if not text.strip():
            raise ValueError("El texto para voz está vacío.")
        if audio_format not in {"wav", "ogg"}:
            raise ValueError("Formato de audio no admitido.")

        from piper.config import SynthesisConfig

        started = time.perf_counter()
        with self._lock:
            voice = self._load(options.voice)
            config = SynthesisConfig(length_scale=options.length_scale, volume=options.volume,
                                     noise_scale=options.noise_scale, noise_w_scale=options.noise_w)
            output = io.BytesIO()
            with wave.open(output, "wb") as wav:
                rate = voice.config.sample_rate
                wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                silence = b"\0\0" * round(rate * options.sentence_silence)
                # Limit the size of a single ONNX call even for unpunctuated input.
                words = re.findall(r"\S{1,300}", text)
                pending = ""
                fragments = []
                for word in words:
                    if pending and len(pending) + len(word) >= 450:
                        fragments.append(pending)
                        pending = ""
                    pending = f"{pending} {word}".strip()
                fragments.append(pending)
                for fragment in fragments:
                    for chunk in voice.synthesize(fragment, syn_config=config):
                        if wav.tell():
                            wav.writeframesraw(silence)
                        wav.writeframesraw(chunk.audio_int16_bytes)
                    if time.perf_counter() - started >= options.timeout_seconds:
                        raise TimeoutError("La síntesis excedió el tiempo permitido.")
                duration = wav.tell() / rate
        elapsed = time.perf_counter() - started
        if not duration:
            raise RuntimeError("Piper no produjo muestras de audio.")
        self.metrics = {"inference_seconds": round(elapsed, 4),
                        "audio_seconds": round(duration, 4), "rtf": round(elapsed / duration, 4),
                        "process_peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF)
                                                      .ru_maxrss / 1024, 2)}
        logger.info("Síntesis Piper (%s) %s", options.voice, self.metrics)
        data = output.getvalue()
        if audio_format == "wav" and not options.pitch:
            return data
        command = ["ffmpeg", "-nostdin", "-v", "error", "-i", "pipe:0", "-ac", "1"]
        if options.pitch:
            factor = 2 ** (options.pitch / 12)
            filters = f"asetrate={round(rate * factor)},aresample={rate},atempo={1/factor:.7f}"
            command += ["-af", filters]
        if audio_format == "ogg":
            command += ["-ar", "48000", "-c:a", "libopus", "-b:a", "32k"]
        # FFmpeg receives a closed set of flags and numeric filters, never text or a shell.
        result = subprocess.run(  # nosec B603
            command + ["-f", audio_format, "pipe:1"], input=data, capture_output=True,
            check=True, timeout=15,
        )
        return result.stdout


engine = PiperTTS(settings_path=Path(os.getenv("ARTEMIS_MEMORY_DIR", "/data/memory")) /
                  "voice-engine.json")
