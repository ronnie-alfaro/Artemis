from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, Field

from app.application.whatsapp_formatting import whatsapp_chunks
from app.infrastructure.piper_tts import VOICE_FAILURE, engine, voice_reply

logger = logging.getLogger(__name__)


class AntigravityJob(BaseModel):
    id: UUID
    conversation_id: UUID
    channel: str
    prompt: str = Field(min_length=1, max_length=20000)
    mode: Literal["chat", "tool", "assistant"] = "chat"
    status: Literal["queued", "running", "waiting_skill", "completed", "failed"] = "queued"
    persona: str = Field(default="", max_length=13000)
    greeting: str = Field(default="", max_length=1024)
    agent_name: str | None = None
    skills: list[dict[str, str]] = Field(default_factory=list)
    observations: list[dict[str, str]] = Field(default_factory=list)
    decision: dict[str, str] = Field(default_factory=dict)
    approval_ids: list[str] = Field(default_factory=list)
    created_at: float
    answer: str = ""
    has_patch: bool = False
    delivered: bool = False
    audio_input: bool = False
    voice_delivery: Literal["attempted", "sent"] | None = None


class AntigravityQueue:
    def __init__(self, directory: str | None = None) -> None:
        self.directory = Path(directory) if directory else None

    @property
    def available(self) -> bool:
        if not self.directory:
            return False
        try:
            return time.time() - (self.directory / "heartbeat").stat().st_mtime < 45
        except OSError:
            return False

    @property
    def conversation_available(self) -> bool:
        if not self.available or self.directory is None:
            return False
        try:
            return time.time() - (self.directory / "conversation-v1").stat().st_mtime < 45
        except OSError:
            return False

    def path(self, job_id: UUID, suffix: str = ".json") -> Path:
        if self.directory is None:
            raise ValueError("El servicio Antigravity no está configurado.")
        return self.directory / f"{job_id}{suffix}"

    def load(self, job_id: UUID) -> AntigravityJob | None:
        try:
            return AntigravityJob.model_validate_json(self.path(job_id).read_text())
        except FileNotFoundError:
            return None

    def save(self, job: AntigravityJob) -> None:
        target = self.path(job.id)
        temporary = target.with_suffix(".api.tmp")
        temporary.write_text(job.model_dump_json())
        temporary.chmod(0o660)
        os.replace(temporary, target)

    def recent(self, limit: int = 30) -> list[AntigravityJob]:
        if self.directory is None:
            return []
        jobs = [
            AntigravityJob.model_validate_json(path.read_text())
            for path in self.directory.glob("*.json")
        ]
        return sorted(jobs, key=lambda job: job.created_at, reverse=True)[:limit]

    def submit(
        self,
        message_id: UUID,
        conversation_id: UUID,
        channel: str,
        prompt: str,
        mode: Literal["chat", "tool", "assistant"],
        *,
        persona: str = "",
        agent_name: str | None = None,
        skills: list[dict[str, str]] | None = None,
        approval_ids: list[str] | None = None,
        greeting: str = "",
        audio_input: bool = False,
    ) -> AntigravityJob:
        job_id = uuid5(
            NAMESPACE_URL, f"artemis-antigravity:{channel}:{conversation_id}:{message_id}"
        )
        previous = self.load(job_id)
        if previous:
            return previous
        if mode == "assistant" and not self.conversation_available:
            raise ValueError("El trabajador AGY necesita la versión de conversación natural.")
        if not self.available:
            raise ValueError("Antigravity no está conectado. Revisa su servicio en Habilidades.")
        pending = [
            job for job in self.recent(1000) if job.status in {"queued", "running", "waiting_skill"}
        ]
        if len(pending) >= 10:
            raise ValueError("Antigravity tiene diez peticiones pendientes. Espera un momento.")
        job = AntigravityJob(
            id=job_id,
            conversation_id=conversation_id,
            channel=channel,
            prompt=prompt,
            mode=mode,
            persona=persona,
            agent_name=agent_name,
            skills=skills or [],
            approval_ids=approval_ids or [],
            greeting=greeting,
            audio_input=audio_input,
            created_at=time.time(),
        )
        self.save(job)
        return job


class AntigravityChannel(Protocol):
    async def recipient_for_conversation(self, conversation_id: UUID) -> str | None: ...
    async def send_notification(self, recipient_id: str, content: str) -> None: ...
    async def send_voice_reply(self, recipient_id: str, content: str) -> None: ...


class AntigravityDeliveryWorker:
    """Return each result to its originating conversation, never a global recipient."""

    def __init__(self, queue: AntigravityQueue, channel: AntigravityChannel) -> None:
        self.queue, self.channel = queue, channel
        self.task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self.task = asyncio.create_task(self.run(), name="antigravity-results")

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def run_once(self) -> None:
        for job in reversed(self.queue.recent(1000)):
            if (
                job.channel not in {"whatsapp", "telegram"}
                or job.delivered
                or job.status not in {"completed", "failed"}
            ):
                continue
            recipient = await self.channel.recipient_for_conversation(job.conversation_id)
            if not recipient:
                continue
            # Persist progress per chunk, so a later chunk failing does not resend earlier ones.
            progress = self.queue.path(job.id, ".delivery")
            sent = int(progress.read_text()) if progress.exists() else 0
            text = (
                job.answer
                if job.mode == "assistant"
                else f"*Antigravity* · `{str(job.id)[:8]}`\n\n{job.answer}"
            )
            if job.mode == "assistant":
                text, requested = voice_reply(text)
                mode = engine.options.mode(
                    job.channel,
                    "text_only" if job.audio_input and requested == "text" else requested,
                )
                if job.channel == "whatsapp" and job.status == "completed" and text and not sent:
                    if mode != "text" and job.voice_delivery is None:
                        job.voice_delivery = "attempted"
                        self.queue.save(job)
                        try:
                            await self.channel.send_voice_reply(recipient, text)
                        except Exception:
                            logger.warning("No se pudo verificar la voz de Antigravity")
                        else:
                            job.voice_delivery = "sent"
                            self.queue.save(job)
                    if job.voice_delivery == "sent" and mode == "voice":
                        job.delivered = True
                        job.answer = text
                        self.queue.save(job)
                        continue
                    if job.voice_delivery == "attempted":
                        text = VOICE_FAILURE + text
                job.answer = voice_reply(job.answer)[0]
            if job.has_patch:
                text += "\n\nParche disponible en Habilidades → Antigravity."
            chunks = whatsapp_chunks(text, 3400)
            for index in range(sent, len(chunks)):
                await self.channel.send_notification(recipient, chunks[index])
                progress.write_text(str(index + 1))
            job.delivered = True
            self.queue.save(job)

    async def run(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("No se pudo entregar un resultado de Antigravity; se reintentará")
            await asyncio.sleep(3)
