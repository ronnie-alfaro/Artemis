from __future__ import annotations

import asyncio
import os
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import Counter, make_asgi_app
from pydantic import SecretStr
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.agents.antigravity import AntigravityAgent
from app.agents.browser import BrowserAgent
from app.agents.codex import CodexAgent
from app.agents.curiosity import CuriosityAgent
from app.agents.github import GitHubAgent
from app.agents.google_workspace import GoogleWorkspaceAgent
from app.agents.karakeep import KarakeepAgent
from app.agents.memory import MemoryAgent
from app.agents.monitor import MonitorAgent
from app.agents.reminders import RemindersAgent
from app.agents.rtorrent import TorrentAgent
from app.agents.seerr import SeerrAgent
from app.agents.status import StatusAgent
from app.agents.terraquake import TerraQuakeAgent
from app.agents.tmdb import TmdbAgent
from app.agents.usenet import UsenetAgent
from app.agents.usgs import UsgsAgent
from app.api.agent_directory import install_agent_directory
from app.api.antigravity import install_antigravity_routes
from app.api.codex import install_codex_routes
from app.api.context_builder import router as context_builder_router
from app.api.conversation_bridge import router as conversation_bridge_router
from app.api.curiosity import router as curiosity_router
from app.api.literary import router as literary_router
from app.api.memory import install_memory_routes
from app.api.minions import install_minion_routes
from app.api.notifications import install_notification_routes
from app.api.olympus import install_olympus
from app.api.operator_auth import (
    LOGIN,
    LOGOUT,
    SIGNUP,
    SIGNUP_COUNTRY,
    STATUS,
    get_store,
    install_operator_auth,
    operator_auth_lifespan,
    require_api_auth,
    require_persona_owner,
    session_identity,
)
from app.api.reminders import install_reminder_routes
from app.api.skills import install_skill_routes
from app.api.speech import router as speech_router
from app.api.usenet import install_usenet_routes
from app.api.webhooks import install_webhook_routes, is_webhook_ingest
from app.application.action_policy import ActionPolicy
from app.application.agent_channels import AgentChannels
from app.application.antigravity import AntigravityDeliveryWorker, AntigravityQueue
from app.application.approvals import ApprovalStore
from app.application.autonomy import Autonomy
from app.application.channels import ChannelController
from app.application.codex import CodexDeliveryWorker, CodexQueue
from app.application.conversation import ConversationAgent, ConversationSkillWorker
from app.application.identity import IdentityEngine
from app.application.image_ingestion import ImageIngestion
from app.application.interaction_memory import InteractionMemory
from app.application.literary import LiteraryWorkshop, ProjectQuery, SaveManuscript
from app.application.minions import LocalExecutor, MinionDispatcher
from app.application.native_tools import NativeTools
from app.application.notifications import NotificationService
from app.application.orchestrator import (
    CapabilityPlanner,
    CompositeCapabilitySelector,
    DAGExecutor,
    Orchestrator,
    PlanningError,
)
from app.application.persona_portrait import MAX_UPLOAD_BYTES, normalize_portrait
from app.application.registry import AgentRegistry
from app.application.reminder_chat import ReminderChat
from app.application.reminders import ReminderService, ReminderWorker
from app.application.rust_bridge import RustBridge
from app.application.skill_sessions import SkillSessionRouter
from app.application.substack_chat import SKILL as SUBSTACK_SKILL
from app.application.substack_chat import SUBSTACK_CAPABILITY, SubstackChat
from app.application.webhook_notifications import WebhookNotificationWorker
from app.application.whatsapp import WhatsAppAgentRuntime
from app.domain.channels import (
    ChannelConfigurationInput,
    ChannelConfigurationStatus,
    ChannelConnection,
    Provider,
)
from app.domain.curiosity import CAPABILITY as CURIOSITY_CAPABILITY
from app.domain.karakeep import (
    KarakeepClient,
    KarakeepClientError,
    KarakeepConfigurationInput,
    KarakeepConfigurationStatus,
    KarakeepSettings,
)
from app.domain.models import (
    APIError,
    ApprovalRequest,
    Channel,
    ChatRequest,
    ChatResponse,
    IncomingMessage,
    Tool,
)
from app.domain.notifications import NotificationSettings
from app.domain.seerr import (
    SeerrClient,
    SeerrClientError,
    SeerrConfigurationInput,
    SeerrConfigurationStatus,
    SeerrSettings,
)
from app.domain.skills import (
    BROWSER_CAPABILITY,
    MEMORY_CAPABILITY,
    MONITOR_CAPABILITY,
    REMINDERS_CAPABILITY,
    TERRAQUAKE_CAPABILITY,
    TMDB_CAPABILITY,
    USGS_CAPABILITY,
)
from app.domain.usenet import UsenetClient, UsenetClientError
from app.domain.whatsapp import (
    AgentPersona,
    PersonaUpdate,
    WhatsAppAgentProfile,
    WhatsAppAgentProfileUpdate,
    WhatsAppChannelStatus,
    WhatsAppSettings,
    WhatsAppSkillBinding,
    WhatsAppSkillSelection,
)
from app.infrastructure.agent_directory import PostgresAgentDirectory
from app.infrastructure.approval_state import PostgresApprovalStore
from app.infrastructure.buffer_http import BUFFER_API_KEY
from app.infrastructure.channel_config import PostgresChannelConfigurationStore
from app.infrastructure.config_cipher import ConfigurationEncryptionError, configured_cipher
from app.infrastructure.conversation_bridge import BridgeStore
from app.infrastructure.curiosity import PostgresExplorationStore
from app.infrastructure.database_config import configured_database_url
from app.infrastructure.identity import Identities
from app.infrastructure.karakeep_config import PostgresKarakeepConfigurationStore
from app.infrastructure.karakeep_http import HttpKarakeepClient
from app.infrastructure.karakeep_unconfigured import UnconfiguredKarakeepClient
from app.infrastructure.memory_manager import MemoryManager
from app.infrastructure.persona_migration import migrate_personas
from app.infrastructure.reminders import PostgresReminderStore
from app.infrastructure.seerr_config import PostgresSeerrConfigurationStore
from app.infrastructure.seerr_http import HttpSeerrClient
from app.infrastructure.seerr_unconfigured import UnconfiguredSeerrClient
from app.infrastructure.service_secrets import (
    clear_service_secrets,
    load_service_secrets,
    protected_service_secret,
    service_secret,
    service_secret_source,
)
from app.infrastructure.skill_presentations import PostgresSkillPresentationStore
from app.infrastructure.skill_sessions import PostgresSkillSessionStore
from app.infrastructure.substack_http import SESSION_KEY
from app.infrastructure.telegram_http import HttpTelegramClient
from app.infrastructure.tmdb import TmdbClient
from app.infrastructure.usenet_config import PostgresUsenetConfigurationStore
from app.infrastructure.usenet_http import HttpUsenetClient
from app.infrastructure.webhook_events import PostgresWebhookEventStore
from app.infrastructure.whatsapp_http import HttpWhatsAppClient
from app.infrastructure.whatsapp_state import PostgresWhatsAppStateStore
from app.tools.antigravity import AntigravityTool
from app.tools.codex import CodexTool
from app.tools.curiosity import CuriosityTool
from app.tools.github import GitHubTool
from app.tools.karakeep import KarakeepBookmarkTool
from app.tools.literary import CAPABILITY as LITERARY_CAPABILITY
from app.tools.literary import LiteraryTool
from app.tools.memory_contracts import register_memory_contracts
from app.tools.notifications import SendNotificationTool
from app.tools.registry import ToolRegistry
from app.tools.reminders import CreateReminderTool
from app.tools.seerr import SeerrRequestTool
from app.tools.substack import CAPABILITY as SUBSTACK_DISCUSSION
from app.tools.substack import OPERATIONS as SUBSTACK_OPERATIONS
from app.tools.substack import DiscussionTool
from app.tools.terraquake import Query as TerraQuakeQuery
from app.tools.terraquake import TerraQuakeTool
from app.tools.tools_memory import MemoryTool
from app.tools.usgs import Query as UsgsQuery
from app.tools.usgs import UsgsTool

REQUESTS = Counter("artemis_requests_total", "Artemis requests", ["path", "status"])


def build_orchestrator(
    seerr_client: SeerrClient | None = None,
    karakeep_client: KarakeepClient | None = None,
    usenet_client: UsenetClient | None = None,
) -> Orchestrator:
    approvals = ApprovalStore()
    memory = MemoryManager()
    tools = ToolRegistry(approvals, policy=ActionPolicy(memory))
    for action in ("search", "remember", "update", "forget"):
        tools.register(MemoryTool(memory, action))
    agents = AgentRegistry()
    browser_agent = BrowserAgent()
    agents.register(browser_agent)
    memory_agent = MemoryAgent(tools, approvals)
    agents.register(memory_agent)
    client = seerr_client or UnconfiguredSeerrClient()
    tools.register(SeerrRequestTool(client), authorized_agents={"seerr"})
    seerr_agent = SeerrAgent(client, tools, approvals)
    agents.register(seerr_agent)
    tmdb_agent = TmdbAgent(configured_tmdb_client())
    agents.register(tmdb_agent)
    karakeep = karakeep_client or UnconfiguredKarakeepClient()
    tools.register(KarakeepBookmarkTool(karakeep), authorized_agents={"karakeep"})
    karakeep_agent = KarakeepAgent(karakeep, tools, approvals)
    torrent_agent = TorrentAgent(tools, approvals)
    agents.register(torrent_agent)
    usenet_agent = UsenetAgent(usenet_client, tools, approvals)
    agents.register(usenet_agent)
    codex_queue = CodexQueue(os.getenv("ARTEMIS_CODEX_QUEUE_DIR"))
    codex_agent = CodexAgent(codex_queue, tools)
    agents.register(codex_agent)
    antigravity_queue = AntigravityQueue(os.getenv("ARTEMIS_ANTIGRAVITY_QUEUE_DIR"))
    antigravity_agent = AntigravityAgent(antigravity_queue, tools)
    agents.register(antigravity_agent)
    tools.register(GitHubTool(), authorized_agents={"github", "control-plane"})
    github_agent = GitHubAgent(tools)
    agents.register(github_agent)
    google_agent = GoogleWorkspaceAgent(approvals)
    agents.register(google_agent)
    tools.register(TerraQuakeTool(), authorized_agents={"terraquake", "control-plane"})
    terraquake_agent = TerraQuakeAgent(tools)
    agents.register(terraquake_agent)
    tools.register(UsgsTool(), authorized_agents={"usgs", "control-plane"})
    usgs_agent = UsgsAgent(tools)
    agents.register(usgs_agent)
    curiosity_tool = CuriosityTool()
    tools.register(curiosity_tool, authorized_agents={"curiosity"})
    curiosity_agent = CuriosityAgent(tools, curiosity_tool)
    agents.register(curiosity_agent)
    skill_agents = (
        github_agent, seerr_agent, karakeep_agent, usenet_agent, codex_agent, antigravity_agent,
    )
    for create_tool in (False, True):
        tools.register(CodexTool(codex_queue, create_tool), authorized_agents={
            *(agent.definition.name for agent in skill_agents), "control-plane",
        })
    for create_tool in (False, True):
        tools.register(AntigravityTool(antigravity_queue, create_tool), authorized_agents={
            *(agent.definition.name for agent in skill_agents), "control-plane",
        })
    reminders = ReminderService(tools)
    reminders_agent = RemindersAgent(reminders)
    agents.register(reminders_agent)
    monitor_agent = MonitorAgent(reminders)
    agents.register(monitor_agent)
    skill_help = {
        capability.name: capability.help_text or capability.description
        for agent in (
            *skill_agents, torrent_agent, curiosity_agent, terraquake_agent, memory_agent,
            tmdb_agent, google_agent, monitor_agent, reminders_agent, usgs_agent, browser_agent,
        )
        for capability in agent.definition.capabilities
    }
    skill_help[SUBSTACK_CAPABILITY] = SUBSTACK_SKILL["help"]
    status_agent = StatusAgent(skill_help)
    agents.register(status_agent)
    conversation_agent = ConversationAgent(antigravity_queue, agents, approvals)
    conversation_agent.learned_queries = curiosity_tool.learned_queries
    agents.register(conversation_agent)

    def reset_conversation(conversation_id: UUID) -> None:
        seerr_agent.reset_conversation(conversation_id)
        usenet_agent.reset_conversation(conversation_id)

    sessions = SkillSessionRouter(status_agent.presentations, approvals, reset_conversation)
    agents.register(karakeep_agent)
    notifications = NotificationService()
    tools.register(
        SendNotificationTool(notifications),
        authorized_agents={
            *(agent.definition.name for agent in skill_agents),
            "control-plane",
            "reminders",
        },
    )
    tools.register(
        CreateReminderTool(reminders),
        authorized_agents={
            *(agent.definition.name for agent in skill_agents),
            "control-plane",
        },
    )
    selectors = CompositeCapabilitySelector(
        usgs_agent, terraquake_agent, torrent_agent, karakeep_agent, usenet_agent, tmdb_agent,
        seerr_agent,
    )
    orchestrator = Orchestrator(
        CapabilityPlanner(agents, selectors), DAGExecutor(agents), sessions,
        interaction_memory=InteractionMemory(memory),
    )
    orchestrator.curiosity_tool = curiosity_tool  # type: ignore[attr-defined]
    orchestrator.reminders = reminders  # type: ignore[attr-defined]
    orchestrator.notifications = notifications  # type: ignore[attr-defined]
    orchestrator.approvals = approvals  # type: ignore[attr-defined]
    orchestrator.tools = tools  # type: ignore[attr-defined]
    orchestrator.seerr_agent = seerr_agent  # type: ignore[attr-defined]
    orchestrator.karakeep_agent = karakeep_agent  # type: ignore[attr-defined]
    orchestrator.usenet_agent = usenet_agent  # type: ignore[attr-defined]
    orchestrator.codex_queue = codex_queue  # type: ignore[attr-defined]
    orchestrator.antigravity_queue = antigravity_queue  # type: ignore[attr-defined]
    orchestrator.registry = agents  # type: ignore[attr-defined]
    return orchestrator


def configured_tmdb_client() -> TmdbClient:
    return TmdbClient(service_secret("TMDB_RAT"), service_secret("TMDB_API"))


def configured_seerr_client() -> SeerrClient | None:
    base_url, api_key = os.getenv("SEERR_BASE_URL"), os.getenv("SEERR_API_KEY")
    if not base_url or not api_key:
        return None
    return HttpSeerrClient(SeerrSettings.model_validate({"base_url": base_url, "api_key": api_key}))


def configured_seerr_settings() -> SeerrSettings | None:
    base_url, api_key = os.getenv("SEERR_BASE_URL"), os.getenv("SEERR_API_KEY")
    if not base_url or not api_key:
        return None
    return SeerrSettings.model_validate({"base_url": base_url, "api_key": api_key})


def configured_karakeep_client() -> KarakeepClient | None:
    settings = configured_karakeep_settings()
    return HttpKarakeepClient(settings) if settings else None


def configured_karakeep_settings() -> KarakeepSettings | None:
    base_url, api_key = os.getenv("KARAKEEP_BASE_URL"), os.getenv("KARAKEEP_API_KEY")
    if not base_url or not api_key:
        return None
    return KarakeepSettings.model_validate({"base_url": base_url, "api_key": api_key})


def create_app() -> FastAPI:
    orchestrator = build_orchestrator(configured_seerr_client(), configured_karakeep_client())
    workshop = LiteraryWorkshop()
    for save in (False, True):
        orchestrator.tools.register(LiteraryTool(workshop, save=save))  # type: ignore[attr-defined]
    google_agent = orchestrator.registry.get("google")  # type: ignore[attr-defined]

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(ActionPolicy(MemoryManager()).initialize)
        seerr_store: PostgresSeerrConfigurationStore | None = None
        karakeep_store: PostgresKarakeepConfigurationStore | None = None
        usenet_store: PostgresUsenetConfigurationStore | None = None
        usenet_client: HttpUsenetClient | None = None
        approval_store: PostgresApprovalStore | None = None
        saved_settings: SeerrSettings | None = None
        saved_karakeep_settings: KarakeepSettings | None = None
        database_url, encryption_key = configured_database_url(), configured_cipher()
        if database_url and encryption_key:
            seerr_store = PostgresSeerrConfigurationStore(database_url, encryption_key)
            await seerr_store.start()
            saved_settings = await seerr_store.load()
            if saved_settings:
                orchestrator.seerr_agent.set_client(HttpSeerrClient(saved_settings))  # type: ignore[attr-defined]
            karakeep_store = PostgresKarakeepConfigurationStore(database_url, encryption_key)
            await karakeep_store.start()
            saved_karakeep_settings = await karakeep_store.load()
            if saved_karakeep_settings:
                orchestrator.karakeep_agent.set_client(  # type: ignore[attr-defined]
                    HttpKarakeepClient(saved_karakeep_settings)
                )
            usenet_store = PostgresUsenetConfigurationStore(database_url, encryption_key)
            await usenet_store.start()
            saved_usenet = await usenet_store.load()
            if saved_usenet:
                usenet_client = HttpUsenetClient(saved_usenet)
                orchestrator.usenet_agent.set_client(usenet_client)  # type: ignore[attr-defined]
        webhook_store = None
        if database_url:
            webhook_store = PostgresWebhookEventStore(database_url)
            await webhook_store.start()
        app.state.webhook_events = webhook_store
        notifications: NotificationService = orchestrator.notifications  # type: ignore[attr-defined]
        notifications.store = webhook_store
        saved_notifications = (
            await webhook_store.load_notification_settings() if webhook_store else None
        )
        notifications.settings = saved_notifications or NotificationSettings(
            recipient_id=os.getenv("ARTEMIS_WEBHOOK_WHATSAPP_RECIPIENT") or None,
        )
        session_store = None
        if database_url:
            session_store = PostgresSkillSessionStore(database_url)
            await session_store.start()
            if orchestrator.skill_sessions:
                orchestrator.skill_sessions.store = session_store
        presentation_store = None
        if database_url:
            presentation_store = PostgresSkillPresentationStore(database_url)
            await presentation_store.start()
            orchestrator.registry.get("status").presentations.update(  # type: ignore[attr-defined]
                await presentation_store.load()
            )
        app.state.skill_presentations = presentation_store
        curiosity_store = PostgresExplorationStore(database_url) if database_url else None
        if curiosity_store:
            await curiosity_store.start()
            await workshop.start(curiosity_store.pool)
        orchestrator.curiosity_tool.store = curiosity_store  # type: ignore[attr-defined]
        app.state.curiosity = curiosity_store
        if database_url:
            approval_store = PostgresApprovalStore(database_url)
            await approval_store.start()
            orchestrator.approvals.hydrate(await approval_store.load())  # type: ignore[attr-defined]
            orchestrator.approvals.bind_persistence(approval_store.save)  # type: ignore[attr-defined]
        app.state.usenet_configuration = usenet_store
        app.state.usenet_client = usenet_client
        app.state.usenet_configured = usenet_client is not None
        app.state.seerr_configuration = seerr_store
        app.state.seerr_configured = bool(saved_settings or configured_seerr_settings())
        app.state.karakeep_configuration = karakeep_store
        app.state.karakeep_configured = bool(
            saved_karakeep_settings or configured_karakeep_settings()
        )
        channel_store = None
        if database_url and encryption_key:
            channel_store = await PostgresChannelConfigurationStore.for_installation(
                database_url, encryption_key,
            )

        owner = await migrate_personas(database_url, MemoryManager()) if database_url else None
        app.state.persona_owner = owner
        directory = PostgresAgentDirectory(database_url, owner) if database_url and owner else None
        if directory:
            await directory.start()
        app.state.agent_directory = directory

        images = (ImageIngestion(orchestrator.interaction_memory.memory)
                  if orchestrator.interaction_memory else None)
        if images:
            await images.start()

        editorial_capabilities: dict[
            str, Callable[[str, UUID], Awaitable[list[str]]]
        ] = {}

        def channel_factory(
            provider: Provider, connection: ChannelConnection,
        ) -> WhatsAppAgentRuntime:
            if not database_url:
                raise RuntimeError("DATABASE_URL is required for messaging channels")
            settings = WhatsAppSettings(agent_name=connection.agent_name, token=connection.token)
            client = (HttpTelegramClient(settings, set(connection.allowed_user_ids))
                      if provider == "telegram" else HttpWhatsAppClient(settings))

            async def profile_key() -> str:
                if directory is None:
                    raise RuntimeError("El directorio de agentes no está disponible.")
                return directory.key(await directory.resolve(provider, connection.agent_name))

            async def editorial(conversation_id: UUID) -> list[str]:
                resolve = editorial_capabilities.get("resolve")
                if provider != "whatsapp" or resolve is None:
                    return []
                return await resolve(connection.agent_name, conversation_id)

            return WhatsAppAgentRuntime(
                settings, client, PostgresWhatsAppStateStore(database_url, owner_id=owner),
                orchestrator.handle,
                channel_name=provider, images=images,
                allowed_recipient_ids=(
                    frozenset(str(value) for value in connection.allowed_user_ids)
                    if provider == "telegram" else None
                ),
                profile_key=profile_key if directory else None,
                editorial_capabilities=editorial,
            )

        async def validate_telegram(connection: ChannelConnection) -> None:
            client = HttpTelegramClient(
                WhatsAppSettings(agent_name=connection.agent_name, token=connection.token),
                set(connection.allowed_user_ids),
            )
            try:
                await client.test_connection()
            except Exception:
                raise ValueError("No se pudo verificar la conexión con Telegram.") from None
            finally:
                await client.aclose()

        def whatsapp_environment() -> ChannelConnection | None:
            token = os.getenv("WHATSAPP_AGENT_TOKEN")
            if not token:
                return None
            return ChannelConnection(
                token=SecretStr(token), agent_name=os.getenv("WHATSAPP_AGENT_NAME", "primary"),
            )

        def telegram_environment() -> ChannelConnection | None:
            token = os.getenv("TELEGRAM_BOT_TOKEN")
            if not token:
                return None
            return ChannelConnection(
                token=SecretStr(token), agent_name=token.split(":", 1)[0],
                allowed_user_ids=[int(value.strip()) for value in
                                  os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").split(",")
                                  if value.strip()],
            )

        runtime = ChannelController(
            "whatsapp", channel_store, whatsapp_environment,
            lambda connection: channel_factory("whatsapp", connection),
        )
        telegram = ChannelController(
            "telegram", channel_store, telegram_environment,
            lambda connection: channel_factory("telegram", connection),
            validate=validate_telegram,
        )
        app.state.whatsapp, app.state.telegram = runtime, telegram
        agent_channels = AgentChannels(
            {"whatsapp": runtime, "telegram": telegram}, directory, encryption_key,
            channel_factory, validate_telegram,
        )
        app.state.agent_channels = agent_channels
        conversation_worker = ConversationSkillWorker(
            orchestrator.antigravity_queue,  # type: ignore[attr-defined]
            lambda channel: {"whatsapp": runtime, "telegram": telegram}.get(channel),
            orchestrator.handle,
            orchestrator.approvals,  # type: ignore[attr-defined]
            runtime_for=agent_channels.runtime,
        )
        async def editorial_recipient(channel: str, bot: str, conversation: UUID) -> bool:
            primary = runtime.runtime
            if channel != "whatsapp" or primary is None or primary.status().agent_name != bot:
                return False
            preferred = notifications.settings.recipient_id
            expected = await primary.notification_recipient(preferred)
            return bool(expected and await primary.recipient_for_conversation(conversation)
                        == expected)

        substack_chat = SubstackChat(workshop, editorial_recipient)

        async def resolve_editorial(bot: str, conversation: UUID) -> list[str]:
            if await substack_chat.available("whatsapp", bot, conversation):
                return [SUBSTACK_CAPABILITY]
            return []

        editorial_capabilities["resolve"] = resolve_editorial
        conversation_worker.substack_chat = substack_chat
        conversation_adapter = orchestrator.registry.get("conversation")  # type: ignore[attr-defined]
        if isinstance(conversation_adapter, ConversationAgent):
            conversation_adapter.substack_chat = substack_chat

        bridge_url = os.getenv("ARTEMIS_BRIDGE_URL", "").strip().rstrip("/")
        allowed_bridge_urls = tuple(dict.fromkeys(
            url.strip().rstrip("/") for url in
            os.getenv("ARTEMIS_BRIDGE_ALLOWED_URLS", "").split(",") if url.strip()
        ))
        bridge = None
        if database_url:
            bridge_store = BridgeStore(database_url)
            await bridge_store.start()
            registry: AgentRegistry = orchestrator.registry  # type: ignore[attr-defined]
            registered_agent = registry.get("conversation")
            if not isinstance(registered_agent, ConversationAgent):
                raise RuntimeError("El agente de conversación configurado no es válido.")
            conversation_agent = registered_agent
            conversation_agent.bridge_store = bridge_store
            bridge = RustBridge(
                bridge_store, bridge_url or "http://artemis-bridge:8091",
                {"whatsapp": runtime, "telegram": telegram},
                orchestrator.handle,
                orchestrator.approvals.pending_for_conversation,  # type: ignore[attr-defined]
                allowed_urls=allowed_bridge_urls, initially_enabled=bool(bridge_url),
                runtime_for=agent_channels.runtime,
                interaction_memory=orchestrator.interaction_memory,
            )
            conversation_agent.bridge_enabled = bridge.enabled
            bridge.substack_chat = substack_chat
            bridge.execute_prepared = orchestrator.execute_prepared
            orchestrator.defer_skill = bridge_store.enqueue_skill
            if orchestrator.skill_sessions:
                orchestrator.skill_sessions.bridge_commands = bridge.enabled
        identity_worker = None
        if directory:
            identity = IdentityEngine(Identities(directory), bridge)
            conversation_agent.identity = identity
            if bridge:
                bridge.identity = identity
                identity_worker = asyncio.create_task(identity.run())
        app.state.conversation_bridge = bridge
        for controller in (runtime, telegram):
            await controller.start()
            if directory and controller.connection:
                await directory.resolve(controller.provider, controller.connection.agent_name)
        await agent_channels.start()
        if bridge:
            bridge.start()
        await conversation_worker.start()
        if orchestrator.interaction_memory:
            await orchestrator.interaction_memory.start()
        deliveries = []
        for queue, worker_type in (
            (orchestrator.codex_queue, CodexDeliveryWorker),  # type: ignore[attr-defined]
            (orchestrator.antigravity_queue, AntigravityDeliveryWorker),  # type: ignore[attr-defined]
        ):
            if queue.directory:
                worker = worker_type(queue, agent_channels)
                await worker.start()
                deliveries.append(worker)

        notifier: WebhookNotificationWorker | None = None
        app.state.webhook_notifier = None

        async def refresh_whatsapp_notifier() -> None:
            nonlocal notifier
            if notifier:
                await notifier.stop()
            notifier = None
            if runtime.runtime and webhook_store:
                notifier = WebhookNotificationWorker(
                    webhook_store, runtime,
                    os.getenv("ARTEMIS_WEBHOOK_WHATSAPP_RECIPIENT") or None,
                )
                notifier.configure(notifications.settings)
                await notifier.start()
            notifications.recipients = runtime.notification_recipients
            notifications.notifier = notifier
            app.state.webhook_notifier = notifier

        app.state.refresh_whatsapp_notifier = refresh_whatsapp_notifier
        await refresh_whatsapp_notifier()
        reminder_service: ReminderService = orchestrator.reminders  # type: ignore[attr-defined]
        reminder_store = None
        reminder_worker = None
        monitor_task = None
        if database_url:
            reminder_store = PostgresReminderStore(database_url)
            await reminder_store.start()
            reminder_service.store = reminder_store
            chat = ReminderChat(
                {"whatsapp": runtime, "telegram": telegram},
                {"codex": orchestrator.codex_queue,  # type: ignore[attr-defined]
                 "antigravity": orchestrator.antigravity_queue},  # type: ignore[attr-defined]
                orchestrator.handle,
                runtime_for=agent_channels.runtime,
            )
            chat.bind(reminder_service)
            monitor = orchestrator.registry.get("monitor")  # type: ignore[attr-defined]
            if isinstance(monitor, MonitorAgent):
                monitor_task = asyncio.create_task(monitor.worker(chat))
            reminder_worker = ReminderWorker(reminder_service)
            await reminder_worker.start()
        autonomy_worker = None
        if directory and bridge:
            app.state.autonomy = Autonomy(
                directory, agent_channels, bridge, conversation_agent.learned_queries,
                bridge.identity,
            )
            bridge.schedule_lookup = app.state.autonomy.daily_for_chat
            if orchestrator.skill_sessions:
                orchestrator.skill_sessions.schedule_lookup = bridge.schedule_lookup
            autonomy_worker = asyncio.create_task(app.state.autonomy.run())
        try:
            yield
        finally:
            if identity_worker:
                identity_worker.cancel()
                await asyncio.gather(identity_worker, return_exceptions=True)
            if autonomy_worker:
                autonomy_worker.cancel()
                await asyncio.gather(autonomy_worker, return_exceptions=True)
            if bridge:
                await bridge.close()
                orchestrator.defer_skill = None
                conversation_agent.bridge_store = None
                conversation_agent.bridge_enabled = None
                if orchestrator.skill_sessions:
                    orchestrator.skill_sessions.bridge_commands = None
            await conversation_worker.stop()
            await app.state.minions.close()
            if images:
                await images.stop()
            if orchestrator.interaction_memory:
                await orchestrator.interaction_memory.stop()
            for worker in deliveries:
                await worker.stop()
            if telegram:
                await telegram.stop()
            if monitor_task:
                monitor_task.cancel()
                await asyncio.gather(monitor_task, return_exceptions=True)
            if reminder_worker:
                await reminder_worker.stop()
            if reminder_store:
                await reminder_store.aclose()
            if notifier:
                await notifier.stop()
            if channel_store:
                await channel_store.aclose()
            if runtime:
                await runtime.stop()
            await agent_channels.stop()
            if directory:
                await directory.aclose()
            if seerr_store:
                await seerr_store.aclose()
            if karakeep_store:
                await karakeep_store.aclose()
            if app.state.usenet_client:
                await app.state.usenet_client.aclose()
            if usenet_store:
                await usenet_store.aclose()
            if curiosity_store:
                await curiosity_store.aclose()
            if approval_store:
                await approval_store.aclose()
            if presentation_store:
                await presentation_store.aclose()
            if session_store:
                await session_store.aclose()
            if webhook_store:
                await webhook_store.aclose()

    @asynccontextmanager
    async def combined_lifespan(app: FastAPI) -> AsyncIterator[None]:
        await load_service_secrets()
        try:
            async with operator_auth_lifespan(app), lifespan(app):
                yield
        finally:
            clear_service_secrets()

    app = FastAPI(
        title="Artemis API", version="0.1.0", openapi_url="/api/v1/openapi.json",
        lifespan=combined_lifespan,
        docs_url=None if require_api_auth() else "/docs",
        redoc_url=None if require_api_auth() else "/redoc",
    )
    install_operator_auth(app)
    install_olympus(app)
    app.include_router(curiosity_router)
    app.include_router(literary_router)
    app.state.literary_workshop = workshop
    app.include_router(speech_router)
    app.include_router(conversation_bridge_router)
    app.include_router(context_builder_router)
    app.state.orchestrator = orchestrator
    native = NativeTools(
        orchestrator.tools, orchestrator.approvals,  # type: ignore[attr-defined]
        lambda capability, context: capability in context.capabilities
        and (
            capability not in {LITERARY_CAPABILITY, SUBSTACK_DISCUSSION}
            or workshop.pool is not None
        ),
    )
    register_memory_contracts(native)
    native.register("literary.query", LITERARY_CAPABILITY, ProjectQuery)
    native.register("literary.save", LITERARY_CAPABILITY, SaveManuscript)
    native.register("terraquake.query", TERRAQUAKE_CAPABILITY, TerraQuakeQuery)
    native.register("usgs.query", USGS_CAPABILITY, UsgsQuery)
    for name, description, model in SUBSTACK_OPERATIONS:
        native.tools.register(DiscussionTool(workshop, name, description, model))
        native.register(name, SUBSTACK_DISCUSSION, model)
    app.state.native_tools = native
    minions = MinionDispatcher({"local": LocalExecutor(native)})
    app.state.minions = minions
    orchestrator.bind_minions(minions)
    install_minion_routes(app, minions, native)
    install_memory_routes(app, MemoryManager())
    install_usenet_routes(app, orchestrator)
    install_skill_routes(app, orchestrator)
    install_codex_routes(app, orchestrator.codex_queue)  # type: ignore[attr-defined]
    install_antigravity_routes(app, orchestrator.antigravity_queue)  # type: ignore[attr-defined]
    app.state.reminders = orchestrator.reminders  # type: ignore[attr-defined]
    install_reminder_routes(app, app.state.reminders)
    app.state.notifications = orchestrator.notifications  # type: ignore[attr-defined]
    install_notification_routes(app, app.state.notifications, orchestrator.tools)  # type: ignore[attr-defined]
    install_webhook_routes(app)
    app.mount("/metrics", make_asgi_app())

    @app.middleware("http")
    async def correlation_id(request: Request, call_next: RequestResponseEndpoint) -> Response:
        supplied_id = request.headers.get("x-request-id", "")
        valid_id = re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", supplied_id)
        request_id = supplied_id if valid_id else str(uuid4())
        admin_token = service_secret("ARTEMIS_ADMIN_TOKEN").strip()
        store = get_store(request)
        path = request.url.path
        metrics_path = path == "/metrics" or path.startswith("/metrics/")
        controlled = path.startswith("/api/v1/") or metrics_path
        headers = {"x-request-id": request_id}
        if controlled:
            headers["Cache-Control"] = "no-store"
        public_paths = {"/api/v1/health", "/api/v1/ready", STATUS, LOGIN, LOGOUT,
                        SIGNUP, SIGNUP_COUNTRY}
        if (
            controlled
            and (require_api_auth() or store is not None or admin_token)
            and path not in public_paths
            and not is_webhook_ingest(request.method, path)
        ):
            legacy_authorized = bool(admin_token) and secrets.compare_digest(
                request.headers.get("authorization", "").encode(), f"Bearer {admin_token}".encode(),
            )
            if not legacy_authorized:
                try:
                    identity = await session_identity(request, store) if store else None
                except HTTPException as exc:
                    return JSONResponse({"detail": exc.detail}, exc.status_code, headers=headers)
                web_conversation = (
                    (path == "/api/v1/speech/turns" and request.method == "POST")
                    or (request.method == "GET" and bool(re.fullmatch(
                        r"/api/v1/speech/chats(?:/[0-9a-f-]{36})?", path,
                    )))
                    or bool(re.fullmatch(r"/api/v1/speech/turns/[0-9a-f-]{36}(?:/audio)?", path))
                )
                if identity is None or (identity["role"] != "admin" and not web_conversation):
                    return JSONResponse(
                        status_code=401 if identity is None else 403,
                        content={
                            "code": "unauthorized" if identity is None else "forbidden",
                            "message": "Se requiere acceso de administrador",
                            "request_id": request_id,
                        },
                        headers=headers,
                    )
                request.state.user = identity
        response = await call_next(request)
        response.headers.update(headers)
        route = request.scope.get("route")
        route_path = getattr(route, "path", None) or ("/metrics" if metrics_path else "unmatched")
        REQUESTS.labels(path=route_path, status=str(response.status_code)).inc()
        return response

    @app.exception_handler(RequestValidationError)
    async def configuration_validation_error(
        request: Request, exc: RequestValidationError,
    ) -> Response:
        if request.url.path.startswith("/api/v1/channels/") or (
            request.url.path.startswith("/api/v1/agent-directory/")
            and "/channels/" in request.url.path
        ):
            return JSONResponse(
                status_code=422, content={"detail": "Configuración del canal inválida."},
            )
        if request.url.path in {
            "/api/v1/skills/seerr/configuration", "/api/v1/skills/karakeep/configuration",
            "/api/v1/skills/usenet/configuration",
        }:
            return JSONResponse(
                status_code=422, content={"detail": "Configuración de la conexión inválida."},
            )
        if request.url.path.startswith("/api/v1/curiosity/"):
            return JSONResponse(
                status_code=422, content={"detail": "Solicitud de exploración inválida."},
            )
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(ConfigurationEncryptionError)
    async def encryption_error(request: Request, exc: ConfigurationEncryptionError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(UsenetClientError)
    async def usenet_error(request: Request, exc: UsenetClientError) -> JSONResponse:
        return JSONResponse(
            status_code=502, content={"code": exc.code, "message": exc.safe_message}
        )

    @app.exception_handler(PlanningError)
    async def planning_error(request: Request, exc: PlanningError) -> JSONResponse:
        error = APIError(
            code="planning_error",
            message=str(exc),
            request_id=request.headers.get("x-request-id", "unknown"),
        )
        return JSONResponse(status_code=422, content=error.model_dump())

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/ready")
    async def ready() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/api/v1/skills/github/configuration")
    async def github_configuration() -> dict[str, object]:
        return {"configured": bool(service_secret("GITHUB_TOKEN")),
                "credential_source": service_secret_source("GITHUB_TOKEN"),
                "base_url": "https://api.github.com"}

    @app.get("/api/v1/channels/whatsapp", response_model=WhatsAppChannelStatus)
    async def whatsapp_status() -> WhatsAppChannelStatus:
        runtime: WhatsAppAgentRuntime | None = app.state.whatsapp
        return runtime.status() if runtime else WhatsAppChannelStatus(configured=False)

    def configured_whatsapp_runtime_for(agent_name: str) -> WhatsAppAgentRuntime:
        channel = app.state.whatsapp
        runtime: WhatsAppAgentRuntime | None = (
            channel.runtime if isinstance(channel, ChannelController) else channel
        )
        if not runtime or runtime.status().agent_name != agent_name:
            raise HTTPException(status_code=404, detail="El agente de WhatsApp no está configurado")
        return runtime

    @app.get("/api/v1/channels/telegram", response_model=WhatsAppChannelStatus)
    async def telegram_status() -> WhatsAppChannelStatus:
        runtime: WhatsAppAgentRuntime | None = app.state.telegram
        return runtime.status() if runtime else WhatsAppChannelStatus(configured=False)

    def configured_telegram_runtime_for(agent_name: str) -> WhatsAppAgentRuntime:
        channel = app.state.telegram
        runtime: WhatsAppAgentRuntime | None = (
            channel.runtime if isinstance(channel, ChannelController) else channel
        )
        if not runtime or runtime.status().agent_name != agent_name:
            raise HTTPException(status_code=404, detail="El bot de Telegram no está configurado")
        return runtime

    @app.get("/api/v1/channels/{provider}/configuration", response_model=ChannelConfigurationStatus)
    async def channel_configuration(provider: Provider) -> ChannelConfigurationStatus:
        controller: ChannelController = getattr(app.state, provider)
        return controller.configuration()

    @app.put("/api/v1/channels/{provider}/configuration", response_model=ChannelConfigurationStatus)
    async def update_channel_configuration(
        provider: Provider, payload: ChannelConfigurationInput,
    ) -> ChannelConfigurationStatus:
        controller: ChannelController = getattr(app.state, provider)
        if controller.store is None:
            raise HTTPException(503, "Configura el cifrado y PostgreSQL para guardar los canales.")
        try:
            channel_manager: AgentChannels = app.state.agent_channels
            result = await channel_manager.configure_default(controller, payload)
        except ValueError:
            raise HTTPException(422, "Revisa el token y los identificadores de usuarios.") from None
        except ConfigurationEncryptionError:
            raise
        except RuntimeError:
            raise HTTPException(503, "No se pudo aplicar la configuración del canal.") from None
        if provider == "whatsapp":
            await app.state.refresh_whatsapp_notifier()
        return result

    def available_capabilities() -> list[str]:
        registry: AgentRegistry = orchestrator.registry  # type: ignore[attr-defined]
        return sorted(
            capability.name for agent in registry.list_agents() for capability in agent.capabilities
        )

    def whatsapp_assignable_capabilities() -> list[str]:
        configured_capabilities = {
            MONITOR_CAPABILITY: app.state.reminders.store is not None,
            REMINDERS_CAPABILITY: app.state.reminders.store is not None,
            CURIOSITY_CAPABILITY: getattr(app.state, "curiosity", None) is not None,
            TERRAQUAKE_CAPABILITY: True,
            USGS_CAPABILITY: True,
            BROWSER_CAPABILITY: BrowserAgent().available,
            MEMORY_CAPABILITY: True,
            "github.repositories": bool(service_secret("GITHUB_TOKEN")),
            "seerr.media": app.state.seerr_configured,
            "google.workspace": isinstance(google_agent, GoogleWorkspaceAgent)
            and (google_agent.google.directory / "client").is_file(),
            TMDB_CAPABILITY: configured_tmdb_client().configured,
            "karakeep.bookmarks": app.state.karakeep_configured,
            "rtorrent.downloads": bool(protected_service_secret("ARTEMIS_RTORRENT")),
            "usenet.downloads": app.state.usenet_configured,
            "antigravity.assistant": orchestrator.antigravity_queue.available,  # type: ignore[attr-defined]
            "codex.assistant": orchestrator.codex_queue.available,  # type: ignore[attr-defined]
        }
        return [
            capability
            for capability in available_capabilities()
            if configured_capabilities.get(capability, False)
        ]

    def seerr_store() -> PostgresSeerrConfigurationStore:
        store: PostgresSeerrConfigurationStore | None = app.state.seerr_configuration
        if not store:
            raise HTTPException(
                status_code=503,
                detail=(
                    "La configuración cifrada de habilidades no está disponible en este despliegue"
                ),
            )
        return store

    def karakeep_store() -> PostgresKarakeepConfigurationStore:
        store: PostgresKarakeepConfigurationStore | None = app.state.karakeep_configuration
        if not store:
            raise HTTPException(
                status_code=503,
                detail=(
                    "La configuración cifrada de habilidades no está disponible en este despliegue"
                ),
            )
        return store

    @app.get("/api/v1/skills/seerr/configuration", response_model=SeerrConfigurationStatus)
    async def seerr_configuration() -> SeerrConfigurationStatus:
        saved = await seerr_store().load()
        if saved:
            return SeerrConfigurationStatus(
                configured=True,
                base_url=str(saved.base_url).rstrip("/"),
                credential_source="control plane",
            )
        environment = configured_seerr_settings()
        if environment:
            return SeerrConfigurationStatus(
                configured=True,
                base_url=str(environment.base_url).rstrip("/"),
                credential_source="environment",
            )
        return SeerrConfigurationStatus(configured=False)

    @app.put("/api/v1/skills/seerr/configuration", response_model=SeerrConfigurationStatus)
    async def update_seerr_configuration(
        payload: SeerrConfigurationInput,
    ) -> SeerrConfigurationStatus:
        saved = await seerr_store().save(payload)
        orchestrator.seerr_agent.set_client(HttpSeerrClient(saved))  # type: ignore[attr-defined]
        app.state.seerr_configured = True
        return SeerrConfigurationStatus(
            configured=True,
            base_url=str(saved.base_url).rstrip("/"),
            credential_source="control plane",
        )

    @app.post("/api/v1/skills/seerr/configuration/test", response_model=SeerrConfigurationStatus)
    async def test_seerr_configuration() -> SeerrConfigurationStatus:
        saved = await seerr_store().load()
        settings = saved or configured_seerr_settings()
        if not settings:
            return SeerrConfigurationStatus(configured=False, last_test="Configura Seerr primero")
        client = HttpSeerrClient(settings)
        try:
            await client.test_connection()
        except SeerrClientError as error:
            return SeerrConfigurationStatus(
                configured=True,
                base_url=str(settings.base_url).rstrip("/"),
                credential_source="control plane" if saved else "environment",
                last_test=f"Error de conexión: {error.safe_message}",
            )
        finally:
            await client.aclose()
        return SeerrConfigurationStatus(
            configured=True,
            base_url=str(settings.base_url).rstrip("/"),
            credential_source="control plane" if saved else "environment",
            last_test="Conexión verificada",
        )

    @app.get("/api/v1/skills/karakeep/configuration", response_model=KarakeepConfigurationStatus)
    async def karakeep_configuration() -> KarakeepConfigurationStatus:
        saved = await karakeep_store().load()
        if saved:
            return KarakeepConfigurationStatus(
                configured=True,
                base_url=str(saved.base_url).rstrip("/"),
                credential_source="control plane",
            )
        environment = configured_karakeep_settings()
        if environment:
            return KarakeepConfigurationStatus(
                configured=True,
                base_url=str(environment.base_url).rstrip("/"),
                credential_source="environment",
            )
        return KarakeepConfigurationStatus(configured=False)

    @app.put("/api/v1/skills/karakeep/configuration", response_model=KarakeepConfigurationStatus)
    async def update_karakeep_configuration(
        payload: KarakeepConfigurationInput,
    ) -> KarakeepConfigurationStatus:
        saved = await karakeep_store().save(payload)
        orchestrator.karakeep_agent.set_client(HttpKarakeepClient(saved))  # type: ignore[attr-defined]
        app.state.karakeep_configured = True
        return KarakeepConfigurationStatus(
            configured=True,
            base_url=str(saved.base_url).rstrip("/"),
            credential_source="control plane",
        )

    @app.post(
        "/api/v1/skills/karakeep/configuration/test", response_model=KarakeepConfigurationStatus
    )
    async def test_karakeep_configuration() -> KarakeepConfigurationStatus:
        saved = await karakeep_store().load()
        settings = saved or configured_karakeep_settings()
        if not settings:
            return KarakeepConfigurationStatus(
                configured=False, last_test="Configura Karakeep primero"
            )
        client = HttpKarakeepClient(settings)
        try:
            await client.list_lists()
        except KarakeepClientError as error:
            return KarakeepConfigurationStatus(
                configured=True,
                base_url=str(settings.base_url).rstrip("/"),
                credential_source="control plane" if saved else "environment",
                last_test=f"Error de conexión: {error.safe_message}",
            )
        return KarakeepConfigurationStatus(
            configured=True,
            base_url=str(settings.base_url).rstrip("/"),
            credential_source="control plane" if saved else "environment",
            last_test="Conexión verificada",
        )

    def editorial_skill_enabled() -> bool:
        return bool(
            protected_service_secret(BUFFER_API_KEY) or protected_service_secret(SESSION_KEY)
        )

    def with_editorial(capabilities: list[str]) -> list[str]:
        if not editorial_skill_enabled() or SUBSTACK_CAPABILITY in capabilities:
            return capabilities
        return [*capabilities, SUBSTACK_CAPABILITY]

    @app.get("/api/v1/agents/whatsapp/{agent_name}/skills", response_model=WhatsAppSkillBinding)
    async def whatsapp_skills(agent_name: str) -> WhatsAppSkillBinding:
        runtime = configured_whatsapp_runtime_for(agent_name)
        return WhatsAppSkillBinding(
            agent_name=agent_name,
            capabilities=with_editorial(await runtime.capabilities()),
            available_capabilities=whatsapp_assignable_capabilities(),
        )

    @app.put("/api/v1/agents/whatsapp/{agent_name}/skills", response_model=WhatsAppSkillBinding)
    async def update_whatsapp_skills(
        agent_name: str, payload: WhatsAppSkillSelection
    ) -> WhatsAppSkillBinding:
        runtime = configured_whatsapp_runtime_for(agent_name)
        available = whatsapp_assignable_capabilities()
        # Status and the editorial skill are fixed. Accept them on round trips,
        # but persist only optional skill selections.
        optional_capabilities = set(payload.capabilities) - {
            "assistant.status", SUBSTACK_CAPABILITY,
        }
        unknown = sorted(optional_capabilities - set(available))
        if unknown:
            raise HTTPException(
                status_code=422, detail=f"Habilidades desconocidas o inactivas: {unknown}"
            )
        await runtime.set_capabilities(sorted(optional_capabilities))
        return WhatsAppSkillBinding(
            agent_name=agent_name,
            capabilities=with_editorial(await runtime.capabilities()),
            available_capabilities=available,
        )

    @app.get("/api/v1/agents/whatsapp/{agent_name}/profile", response_model=WhatsAppAgentProfile)
    async def whatsapp_profile(agent_name: str) -> WhatsAppAgentProfile:
        runtime = configured_whatsapp_runtime_for(agent_name)
        return WhatsAppAgentProfile(
            agent_name=agent_name, greeting=await runtime.greeting(),
        )

    @app.put("/api/v1/agents/whatsapp/{agent_name}/profile", response_model=WhatsAppAgentProfile)
    async def update_whatsapp_profile(
        agent_name: str, payload: WhatsAppAgentProfileUpdate
    ) -> WhatsAppAgentProfile:
        runtime = configured_whatsapp_runtime_for(agent_name)
        if payload.greeting is not None:
            if not payload.greeting.strip():
                raise HTTPException(422, "El saludo no puede estar vacío.")
            await runtime.set_greeting(payload.greeting.strip())
        return WhatsAppAgentProfile(
            agent_name=agent_name, greeting=await runtime.greeting(),
        )

    @app.get("/api/v1/agents/telegram/{agent_name}/skills", response_model=WhatsAppSkillBinding)
    async def telegram_skills(agent_name: str) -> WhatsAppSkillBinding:
        runtime = configured_telegram_runtime_for(agent_name)
        return WhatsAppSkillBinding(
            agent_name=agent_name,
            capabilities=await runtime.capabilities(),
            available_capabilities=whatsapp_assignable_capabilities(),
        )

    @app.put("/api/v1/agents/telegram/{agent_name}/skills", response_model=WhatsAppSkillBinding)
    async def update_telegram_skills(
        agent_name: str, payload: WhatsAppSkillSelection
    ) -> WhatsAppSkillBinding:
        runtime = configured_telegram_runtime_for(agent_name)
        available = whatsapp_assignable_capabilities()
        # The status capability is mandatory and returned by GET. Accept it on
        # round trips from clients, but persist only optional skill selections.
        optional_capabilities = set(payload.capabilities) - {"assistant.status"}
        unknown = sorted(optional_capabilities - set(available))
        if unknown:
            raise HTTPException(
                status_code=422, detail=f"Habilidades desconocidas o inactivas: {unknown}"
            )
        await runtime.set_capabilities(sorted(optional_capabilities))
        return WhatsAppSkillBinding(
            agent_name=agent_name,
            capabilities=await runtime.capabilities(),
            available_capabilities=available,
        )

    @app.get("/api/v1/agents/telegram/{agent_name}/profile", response_model=WhatsAppAgentProfile)
    async def telegram_profile(agent_name: str) -> WhatsAppAgentProfile:
        runtime = configured_telegram_runtime_for(agent_name)
        return WhatsAppAgentProfile(
            agent_name=agent_name, greeting=await runtime.greeting(),
        )

    @app.put("/api/v1/agents/telegram/{agent_name}/profile", response_model=WhatsAppAgentProfile)
    async def update_telegram_profile(
        agent_name: str, payload: WhatsAppAgentProfileUpdate
    ) -> WhatsAppAgentProfile:
        runtime = configured_telegram_runtime_for(agent_name)
        if payload.greeting is not None:
            if not payload.greeting.strip():
                raise HTTPException(422, "El saludo no puede estar vacío.")
            await runtime.set_greeting(payload.greeting.strip())
        return WhatsAppAgentProfile(
            agent_name=agent_name, greeting=await runtime.greeting(),
        )

    @app.get("/api/v1/persona/{provider}", response_model=AgentPersona)
    async def agent_persona(provider: Provider, request: Request) -> AgentPersona:
        require_persona_owner(request)
        status = getattr(app.state, provider).status()
        if not status.agent_name:
            raise HTTPException(404, "Agente sin configurar.")
        runtime = persona_runtime(provider, status.agent_name)
        return await persona_response(status.agent_name, runtime)

    def persona_runtime(provider: Provider, agent_name: str) -> WhatsAppAgentRuntime:
        lookup = (configured_whatsapp_runtime_for if provider == "whatsapp"
                  else configured_telegram_runtime_for)
        return lookup(agent_name)

    async def persona_response(agent_name: str, runtime: WhatsAppAgentRuntime) -> AgentPersona:
        profile = await runtime.persona_profile()
        return AgentPersona(
            agent_name=agent_name, persona=profile.persona, display_name=profile.display_name,
            confirm_memory_changes=profile.confirm_memory_changes,
        )

    @app.put("/api/v1/persona/{provider}/{agent_name}", response_model=AgentPersona)
    async def update_agent_persona(
        provider: Provider, agent_name: str, payload: PersonaUpdate, request: Request,
    ) -> AgentPersona:
        require_persona_owner(request)
        runtime = persona_runtime(provider, agent_name)
        persona = payload.persona.strip()
        if not persona:
            raise HTTPException(422, "La PERSONA no puede estar vacía.")
        await runtime.set_persona(persona, payload.display_name, payload.confirm_memory_changes)
        return await persona_response(agent_name, runtime)

    @app.get("/api/v1/persona/{provider}/{agent_name}/portrait")
    async def get_agent_portrait(provider: Provider, agent_name: str, request: Request) -> Response:
        require_persona_owner(request)
        portrait = await persona_runtime(provider, agent_name).portrait()
        if portrait is None:
            raise HTTPException(404, "El agente no tiene un retrato personalizado.")
        return Response(portrait, media_type="image/webp")

    @app.put("/api/v1/persona/{provider}/{agent_name}/portrait")
    async def upload_agent_portrait(
        provider: Provider, agent_name: str, request: Request,
    ) -> Response:
        require_persona_owner(request)
        runtime = persona_runtime(provider, agent_name)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "La imagen debe pesar como máximo 5 MB.")
            data.extend(chunk)
        try:
            portrait = await asyncio.to_thread(normalize_portrait, bytes(data))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if not await runtime.set_portrait(portrait):
            raise HTTPException(409, "No se pudo actualizar el retrato de este agente.")
        return Response(portrait, media_type="image/webp")

    @app.post("/api/v1/chat", response_model=ChatResponse)
    async def chat(payload: ChatRequest) -> ChatResponse:
        conversation_id = payload.conversation_id or uuid4()
        message = IncomingMessage(
            conversation_id=conversation_id,
            channel=Channel(name="rest"),
            content=payload.content,
            required_capabilities=payload.required_capabilities,
        )
        orchestrator: Orchestrator = app.state.orchestrator
        return await orchestrator.handle(message)

    @app.get("/api/v1/tools", response_model=list[Tool])
    async def list_tools() -> list[Tool]:
        orchestrator: Orchestrator = app.state.orchestrator
        return orchestrator.tools.list_tools()  # type: ignore[attr-defined,no-any-return]

    @app.get("/api/v1/approvals", response_model=list[ApprovalRequest])
    async def list_approvals() -> list[ApprovalRequest]:
        orchestrator: Orchestrator = app.state.orchestrator
        return orchestrator.approvals.all_approvals()  # type: ignore[attr-defined,no-any-return]

    @app.get("/api/v1/approvals/{approval_id}", response_model=ApprovalRequest)
    async def get_approval(approval_id: UUID) -> ApprovalRequest:
        orchestrator: Orchestrator = app.state.orchestrator
        return orchestrator.approvals.get(approval_id)  # type: ignore[attr-defined,no-any-return]

    @app.post("/api/v1/approvals/{approval_id}/approve", response_model=ApprovalRequest)
    async def approve(approval_id: UUID) -> ApprovalRequest:
        orchestrator: Orchestrator = app.state.orchestrator
        approval = orchestrator.approvals.approve(approval_id)  # type: ignore[attr-defined]
        await orchestrator.approvals.flush()  # type: ignore[attr-defined]

        async def execute_approved() -> dict[str, object]:
            if (
                approval.tool_name in {"seerr.create_request", "seerr.api_write"}
                and orchestrator.seerr_agent  # type: ignore[attr-defined]
            ):
                await orchestrator.seerr_agent.approve_operation(approval)  # type: ignore[attr-defined]
            if approval.tool_name == "karakeep.create_bookmark" and orchestrator.karakeep_agent:  # type: ignore[attr-defined]
                await orchestrator.karakeep_agent.approve_operation(approval)  # type: ignore[attr-defined]
            if approval.agent_name == "google" and isinstance(google_agent, GoogleWorkspaceAgent):
                await google_agent.approve_operation(approval)
            if approval.agent_name == "rtorrent":
                torrent = orchestrator.registry.get("rtorrent")  # type: ignore[attr-defined]
                if isinstance(torrent, TorrentAgent):
                    await torrent.approve_operation(approval)
            if approval.agent_name == "usenet" and approval.tool_name.startswith("usenet."):
                await orchestrator.usenet_agent.approve_operation(approval)  # type: ignore[attr-defined]
            if approval.agent_name == "memory" and approval.tool_name in {
                "memory.remember", "memory.update",
            } and "_conversation" in approval.parameters:
                memory_agent = orchestrator.registry.get("memory")  # type: ignore[attr-defined]
                if isinstance(memory_agent, MemoryAgent):
                    await memory_agent.approve_operation(approval)
            return {}

        if approval.agent_name in {"seerr", "karakeep", "google", "usenet", "rtorrent", "memory"}:
            await minions.run_skill(approval.tool_name, execute_approved)
        return orchestrator.approvals.get(approval_id)  # type: ignore[attr-defined,no-any-return]

    @app.post("/api/v1/approvals/{approval_id}/reject", response_model=ApprovalRequest)
    async def reject(approval_id: UUID) -> ApprovalRequest:
        orchestrator: Orchestrator = app.state.orchestrator
        rejected = orchestrator.approvals.reject(approval_id)  # type: ignore[attr-defined]
        await orchestrator.approvals.flush()  # type: ignore[attr-defined]
        return rejected  # type: ignore[no-any-return]

    install_agent_directory(app, whatsapp_assignable_capabilities)
    return app


app = create_app()
