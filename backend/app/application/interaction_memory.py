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
_PREFERENCE = re.compile(r"^(?:siempre )?(?:prefiero|me gusta|no me gusta)\b", re.I)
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
        elif learned:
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
        return (channel.name in {"whatsapp", "telegram"} and bool(channel.agent_name)
                and MEMORY_CAPABILITY in channel.allowed_capabilities
                and not message.required_capabilities and not message.ephemeral_image_context)

    @classmethod
    def selected(cls, message: IncomingMessage) -> list[tuple[str, str, str]]:
        if not cls.enabled_for(message):
            return []
        items = []
        # Split sentences and coordinated preferences while keeping the user's own wording.
        parts = re.split(r"(?<=[.!;])\s+|\s+y\s+(?=(?:no |prefiero |mejor dime ))",
                         message.content.strip(), flags=re.I)
        for detail in parts[:5]:
            if not 3 <= len(detail) <= 300 or "?" in detail or redact(detail) != detail:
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
            elif _FEEDBACK.match(detail) and _FEEDBACK_RESULT.search(detail):
                items.append(("feedback", f"Comentarios sobre mi respuesta: «{detail}»", ""))
        return items

    def propose(self, message: IncomingMessage, quote: str) -> bool:
        quote = quote.strip()
        if (not self.enabled_for(message) or not 12 <= len(quote) <= 300
                or quote not in message.content or redact(quote) != quote or "?" in quote
                or self.is_explicit(message)
                or self.selected(message.model_copy(update={"content": quote}))):
            return False
        return self._queue(message, "learning", f"El usuario comentó: «{quote}»", automatic=True)

    def _queue(self, message: IncomingMessage, kind: str, note: str, *,
               slot: str = "", automatic: bool = False) -> bool:
        if redact(note) != note:
            return False
        scope = f"{message.channel.name}:{message.conversation_id}"
        identity = f"{scope}:{message.id}"
        if automatic:
            identity = f"{scope}:{kind}:{' '.join(note.casefold().split())}"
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
            "agent": message.channel.agent_name or "primary", "event_id": event_id,
            "text": note[:16000], "metadata": metadata,
        }
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = self.directory / f"{event_id}.json"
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
