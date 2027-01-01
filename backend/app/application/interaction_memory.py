"""Durable queue for selected first-person memories."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import NAMESPACE_URL, uuid5

from app.application.context_builder import redact
from app.domain.models import ChatResponse, IncomingMessage
from app.domain.skills import MEMORY_CAPABILITY
from app.infrastructure.memory_manager import MemoryManager

logger = logging.getLogger(__name__)

_SAVE = re.compile(
    r"^(?:artemis[, ]+)?/?(?:recuerda|memoriza|guarda en (?:tu )?memoria|"
    r"guarda esto en (?:tu )?memoria|quiero que recuerdes)\s*(?:[:—]\s*|\s+)(.+)$",
    re.I | re.S,
)
_PRAISE = re.compile(
    r"(?:artemis[, ]+)?(?:muy buen trabajo|buen trabajo|bien hecho)(?:[, ]+artemis)?[.!¡ ]*",
    re.I,
)
_MILESTONE = re.compile(
    r"(?:artemis[, ]+)?(?:aprendiste a (.+)|ahora (?:tienes|cuentas con) (.+))",
    re.I,
)

_NAME = re.compile(
    r"^(?:artemis[, ]+)?(?:(?:hola|oye)[, ]+)?(?:me llamo|mi nombre es|"
    r"(?:mejor dime|(?:mejor )?llámame))\s+"
    r"(?P<name>[^\W\d_][\w'’–-]*(?:\s+[^\W\d_][\w'’–-]*){0,3})"
    r"(?=\s*(?:[.,!;]|$))", re.I,
)
_STYLE = re.compile(
    r"^(?:por favor,?\s+)?(?:(?:prefiero(?: que)?|quiero que|no me gusta que)\s+(?:me\s+)?"
    r"(?:respondas|respuestas|contestes|contestaciones|hables)|"
    r"(?:respóndeme|contéstame|háblame)|no (?:me )?(?:respondas|contestes|hables))\b",
    re.I,
)
_ADDRESS = re.compile(r"^no (?:me gusta que )?(?:me )?(?:digas|llames|llamés)\s+\S", re.I)
_PREFERENCE = re.compile(
    r"^(?:siempre )?(?:prefiero|(?:no )?me (?:gustan?|encantan?|interesan?)|"
    r"mi (?:\w+ ){1,3}favorit[oa] es|suelo usar|uso habitualmente)\b", re.I,
)
_FACT = re.compile(
    r"^(?:yo |nosotros )?(?:trabajo (?:en|como|con)|me dedico a|estudio|"
    r"estoy (?:aprendiendo|estudiando|desarrollando|construyendo|trabajando en)|"
    r"estamos (?:desarrollando|construyendo|trabajando en)|"
    r"tengo (?:un proyecto|una empresa|un blog|un perro|un gato)|"
    r"nuestra herramienta favorita es|"
    r"mi (?:proyecto|empresa|negocio|equipo|canal|blog|aplicación|app|mascota|gato|perro) "
    r"(?:se llama|es|usa|utiliza|consiste en)|"
    r"(?:mi|nuestro) (?:objetivo|plan|propósito) es|mi meta es|"
    r"quiero (?:aprender|desarrollar|construir|crear|mejorar)|"
    r"tengo pendiente|me queda pendiente|nos falta|queda por|mi prioridad es|"
    r"necesito terminar|estamos preparando|estoy preparando|mi próximo paso es|"
    r"he decidido|decidí|decidimos|acordamos|quedamos en|elegimos|"
    r"(?:ya )?(?:terminé|terminamos|completé|completamos|migramos a|implementamos)|"
    r"(?:en|para) (?:mi |nuestro |el )?[^,.!?]{2,60} (?:usamos|uso|elegimos|decidimos))"
    r"\s+\S", re.I,
)
_PRIVATE = re.compile(
    r"\b(?:no (?:lo |la |me )?(?:guardes|recuerdes|memorices|registres)|"
    r"no quiero que (?:lo |la )?(?:guardes|recuerdes|memorices)|"
    r"no (?:almacenes|anotes)|fuera de registro|entre nosotros|confidencial|"
    r"contraseñas?|claves?|password|"
    r"secreto|tokens?|api[ _-]?key|pin|tarjeta|cuenta bancaria|iban|pasaporte|"
    r"cédula|domicilio|dirección|diagnóstico|medicación|salario)\b|"
    r"@|(?:\d[ .()+-]*){7}|\x60\x60\x60", re.I,
)
_TRANSIENT = re.compile(
    r"\b(?:por ahora|esta vez|en este momento|"
    r"temporalmente|para esta respuesta|si pudiera|tal vez|quizás?|ahora mismo|hoy|mañana)\b", re.I,
)


def _private(content: str) -> bool:
    return bool(_PRIVATE.search(content)) or "://" in content or redact(content) != content


_FEEDBACK = re.compile(
    r"^(?:(?:me (?:gustó|encantó)|genial|perfecto) (?:cómo|que|lo de)|"
    r"así(?:,|\s)|(?:buen trabajo|bien hecho)[,:])", re.I,
)
_FEEDBACK_RESULT = re.compile(r"\b(?:bien|perfect[oa]|funcionó|sirvió|gustó|encantó)\b", re.I)


_NOT_NAMES = ("que ", "si ", "qué ", "cómo ", "el ", "la ", "los ", "las ", "mañana")


class InteractionMemory:
    def __init__(self, memory: MemoryManager) -> None:
        self.memory = memory
        self.directory = Path(memory.path) / "pending-selected-memories"
        self.task: asyncio.Task[None] | None = None

    @staticmethod
    def is_explicit(message: IncomingMessage) -> bool:
        return not (message.required_capabilities or message.ephemeral_image_context) and bool(
            _SAVE.fullmatch(message.content.strip())
        )

    def enqueue(self, message: IncomingMessage, response: ChatResponse | None = None) -> bool:
        if message.required_capabilities or message.ephemeral_image_context:
            return False
        content = message.content.strip()
        explicit = _SAVE.fullmatch(content)
        learned = _MILESTONE.fullmatch(content)
        executions = response.executions if response else []
        integration = next(
            (item.result.metadata["learned_integration"] for item in executions
             if item.result and "learned_integration" in item.result.metadata),
            None,
        )
        if message.channel.name == "web" and (not self.enabled_for(message) or _private(content)):
            return False
        if explicit:
            detail = re.sub(r"^que\s+", "", explicit[1].strip(), flags=re.I).strip()
            if not detail:
                return False
            kind, note = "requested", f"Quiero recordar lo que me dijo el usuario: «{detail}»"
        elif _PRAISE.fullmatch(content):
            kind, note = "feedback", "El usuario me felicitó por mi trabajo."
        elif integration:
            kind = "learning"
            note = f"Aprendí a consultar la integración {integration} con Curiosidad."
        elif learned and not _private(content):
            kind = "learning"
            note = f"Aprendí a {learned[1]}" if learned[1] else f"Ahora cuento con {learned[2]}"
        else:
            for kind, note, slot in self.selected(message):
                self._queue(message, kind, note, slot=slot, automatic=True)
            return False
        automatic = kind == "feedback" and self.enabled_for(message)
        return self._queue(message, kind, note, automatic=automatic) and explicit is not None

    @staticmethod
    def enabled_for(message: IncomingMessage) -> bool:
        channel = message.channel
        return (channel.name in {"whatsapp", "telegram", "web"} and bool(channel.agent_name)
                and MEMORY_CAPABILITY in channel.allowed_capabilities
                and not message.required_capabilities and not message.ephemeral_image_context)

    @classmethod
    def selected(cls, message: IncomingMessage) -> list[tuple[str, str, str]]:
        if not cls.enabled_for(message) or _private(message.content):
            return []
        items: list[tuple[str, str, str]] = []
        # Split sentences and coordinated preferences while keeping the user's own wording.
        parts = re.split(
            r"(?<=[.!?;])\s+|\n+|(?:,\s*| y +)(?=(?:no me |prefiero |mejor dime |"
            r"me gusta|me encanta|mi proyecto |estoy |trabajo |"
            r"tengo pendiente |mi prioridad es |decidimos ))",
            message.content.strip(), flags=re.I,
        )
        for part in parts:
            if len(items) >= 5:
                break
            detail = re.sub(
                r"^(?:(?:hola|oye|artemis|por cierto|además|te cuento que|para que sepas)"
                r"[, :]+)+", "", part.strip(), flags=re.I,
            )
            if (not 3 <= len(detail) <= 300 or "?" in detail or "¿" in detail
                    or _TRANSIENT.search(detail) or len(detail.split()) < 2):
                continue
            name = _NAME.match(detail)
            if name and (len(value := name["name"]) <= 64
                         and not value.casefold().startswith(_NOT_NAMES)):
                items.append(("profile", f"El usuario quiere que lo llame «{value}».", "name"))
            elif _ADDRESS.match(detail):
                items.append(("profile", f"Trato que el usuario pidió evitar: «{detail}»",
                              "address"))
            elif _STYLE.match(detail):
                items.append(("profile", f"Preferencia de respuesta del usuario: «{detail}»",
                              "style"))
            elif _PREFERENCE.match(detail):
                items.append(("preference", f"Preferencia del usuario: «{detail}»", ""))
            elif len(detail) >= 12 and _FACT.match(detail):
                items.append(("learning", f"El usuario comentó: «{detail}»", ""))
            elif _FEEDBACK.match(detail) and _FEEDBACK_RESULT.search(detail):
                items.append(("feedback", f"Comentarios sobre mi respuesta: «{detail}»", ""))
        return items

    def propose(self, message: IncomingMessage, quote: str) -> bool:
        quote = quote.strip()
        if (not self.enabled_for(message) or not 12 <= len(quote) <= 300
                or quote not in message.content or _private(message.content)
                or "?" in quote or "¿" in quote or _TRANSIENT.search(quote)
                or self.is_explicit(message)
                or self.selected(message.model_copy(update={"content": quote}))):
            return False
        return self._queue(message, "learning", f"El usuario comentó: «{quote}»", automatic=True)

    def _queue(self, message: IncomingMessage, kind: str, note: str, *,
               slot: str = "", automatic: bool = False) -> bool:
        if redact(note) != note:
            return False
        agent = message.channel.agent_name or "primary"
        scope = f"{message.channel.name}:{message.conversation_id}"
        identity = f"{scope}:{message.id}"
        if automatic:
            normalized = " ".join(note.casefold().split())
            normalized = re.sub(r"[.!]+(?=»$)", "", normalized)
            identity = f"{scope}:{kind}:{normalized}"
            if slot:
                identity = f"{scope}:{slot}:{message.id}"
        event_id = str(uuid5(NAMESPACE_URL, identity))
        metadata = {
            "created_at": message.received_at.isoformat(), "kind": kind,
            "channel": message.channel.name, "conversation_id": str(message.conversation_id),
        }
        if automatic:
            metadata["origin"] = "automatic"
        if slot:
            metadata["profile_slot"] = slot
        payload = {
            "agent": agent, "event_id": event_id,
            "text": note[:16000], "metadata": metadata,
        }
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        # The same conversation UUID can be supplied by two different web accounts.
        filename = uuid5(NAMESPACE_URL, f"{agent}:{event_id}")
        target = self.directory / f"{filename}.json"
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.directory, suffix=".tmp", delete=False,
        ) as temporary:
            path = Path(temporary.name)
            try:
                json.dump(payload, temporary, ensure_ascii=False)
                temporary.flush()
                path.replace(target)
            finally:
                path.unlink(missing_ok=True)
        return True

    def flush(self) -> None:
        for path in sorted(self.directory.glob("*.json"))[:100]:
            try:
                self.memory.remember_event(**json.loads(path.read_text()))
                path.unlink()
            except Exception:
                logger.warning("Recuerdo pendiente; se reintentará sin registrar su contenido")

    async def start(self) -> None:
        self.task = asyncio.create_task(self.run(), name="selected-memory")

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def run(self) -> None:
        while True:
            await asyncio.to_thread(self.flush)
            await asyncio.sleep(5)
