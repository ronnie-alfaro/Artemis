from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from uuid import UUID, uuid4

import asyncpg

from app.application.channels import ChannelController
from app.application.whatsapp import WhatsAppAgentRuntime
from app.domain.channels import (
    ChannelConfigurationInput,
    ChannelConfigurationStatus,
    ChannelConnection,
    Provider,
)
from app.infrastructure.agent_directory import PostgresAgentDirectory
from app.infrastructure.config_cipher import ConfigurationCipher


class AgentChannels:
    def __init__(
        self, defaults: dict[Provider, ChannelController],
        directory: PostgresAgentDirectory | None, cipher: ConfigurationCipher | None,
        factory: Callable[[Provider, ChannelConnection], WhatsAppAgentRuntime],
        validate_telegram: Callable[[ChannelConnection], Awaitable[None]],
    ) -> None:
        self.defaults, self.directory, self.cipher = defaults, directory, cipher
        self.factory, self.validate_telegram = factory, validate_telegram
        self.additional: dict[tuple[Provider, str], ChannelController] = {}
        self.lock = asyncio.Lock()

    def controllers(self) -> Iterator[ChannelController]:
        yield from self.defaults.values()
        yield from self.additional.values()

    def find(self, provider: str, name: str | None) -> ChannelController | None:
        if name is None:
            return None
        return next(
            (controller for controller in self.controllers() if controller.provider == provider
             and controller.connection and controller.connection.agent_name == name), None,
        )

    def runtime(self, provider: str, name: str | None) -> WhatsAppAgentRuntime | None:
        controller = self.find(provider, name)
        return controller.runtime if controller else None

    def check_duplicate(
        self, provider: Provider, settings: ChannelConnection,
        *, exclude: ChannelController | None = None,
    ) -> None:
        for controller in self.controllers():
            if controller is exclude or controller.provider != provider:
                continue
            existing = controller.connection
            if existing and (
                existing.agent_name == settings.agent_name or existing.token == settings.token
            ):
                raise ValueError("Este bot o clave ya está registrado como conexión.")

    async def _start(self, provider: Provider, settings: ChannelConnection) -> ChannelController:
        controller = ChannelController(
            provider, None, settings, lambda connection: self.factory(provider, connection),
        )
        try:
            await controller.start()
        except BaseException:
            await controller.stop()
            raise
        self.additional[(provider, settings.agent_name)] = controller
        return controller

    async def start(self) -> None:
        if self.directory and self.cipher:
            for provider, settings in await self.directory.saved_connections(self.cipher):
                self.check_duplicate(provider, settings)
                await self._start(provider, settings)

    async def stop(self) -> None:
        for controller in self.additional.values():
            await controller.stop()

    async def create(
        self, agent_id: UUID, provider: Provider, settings: ChannelConnection,
    ) -> ChannelController:
        if self.directory is None or self.cipher is None:
            raise RuntimeError("El almacenamiento cifrado de canales no está disponible.")
        settings.agent_name = f"wa-{uuid4().hex}" if provider == "whatsapp" else settings.agent_name
        settings.validate_for(provider)
        async with self.lock:
            self.check_duplicate(provider, settings)
            if provider == "telegram":
                await self.validate_telegram(settings)
            try:
                await self.directory.create_connection(agent_id, provider, settings, self.cipher)
            except asyncpg.UniqueViolationError:
                raise ValueError("Este bot ya está registrado como conexión.") from None
            try:
                return await self._start(provider, settings)
            except BaseException:
                await self.directory.remove_created_connection(provider, settings.agent_name)
                raise

    async def configure_default(
        self, controller: ChannelController, payload: ChannelConfigurationInput,
    ) -> ChannelConfigurationStatus:
        async with self.lock:
            previous = controller.connection
            token = payload.token or (previous.token if previous else None)
            if token and token.get_secret_value():
                candidate = ChannelConnection(
                    token=token, agent_name=payload.agent_name or (
                        previous.agent_name if previous else "primary"
                    ), allowed_user_ids=payload.allowed_user_ids,
                )
                candidate.validate_for(controller.provider)
                self.check_duplicate(controller.provider, candidate, exclude=controller)
            return await controller.configure(payload)

    async def recipient_for_conversation(self, conversation_id: UUID) -> str | None:
        target = await self._destination(conversation_id)
        return str(conversation_id) if target else None

    async def send_notification(self, recipient_id: str, content: str) -> None:
        target = await self._destination(UUID(recipient_id))
        if target is None:
            raise RuntimeError("La conversación de origen no está disponible.")
        controller, recipient = target
        await controller.send_notification(recipient, content)

    async def send_voice_reply(self, recipient_id: str, content: str) -> None:
        target = await self._destination(UUID(recipient_id))
        if target is None:
            raise RuntimeError("La conversación de origen no está disponible.")
        controller, recipient = target
        if controller.provider != "whatsapp" or controller.runtime is None:
            raise RuntimeError("El canal de origen no admite voz.")
        await controller.runtime.send_voice_reply(recipient, content)

    async def _destination(self, conversation: UUID) -> tuple[ChannelController, str] | None:
        for controller in tuple(self.controllers()):
            recipient = await controller.recipient_for_conversation(conversation)
            if recipient:
                return controller, recipient
        return None
